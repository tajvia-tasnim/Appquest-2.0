"""Step 11: group resources. Every active member can share and download PDFs. The files live in
MEDIA_ROOT/group_resources/<group id>/, the list lives in study_groups.resources (JSON). Files are
never served by URL, only through download(), which checks membership. A file can be deleted by the
member who uploaded it or by the group admin."""
import os
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .api import err, need_group_access
from .helpers import member_error, profile_map
from .limits import hit, throttle
from .models import StudyGroup

MAX_BYTES = 20 * 1024 * 1024
RID = re.compile(r"[0-9a-f]{32}")


def folder(gid):
    return Path(settings.MEDIA_ROOT) / "group_resources" / str(gid)


def clean_name(raw):
    """'../../my notes.PDF' -> 'my notes.pdf' (only used for display, never for the file path)."""
    name = os.path.basename(str(raw).replace("\\", "/"))
    name = " ".join("".join(ch for ch in name if ch.isprintable()).split())
    stem = name[:-4] if name.lower().endswith(".pdf") else name
    return (stem[:76].strip() or "document") + ".pdf"


@require_http_methods(["GET", "POST"])
def resources(request, gid):
    """GET -> the list. POST multipart `file` -> upload a PDF. Active members only, for both."""
    bad = need_group_access(request) or member_error(request, gid)
    if bad:
        return bad
    me = request.user.pk

    if request.method == "GET":
        g = StudyGroup.objects.only("resources", "owner").get(pk=gid)
        items = g.resources or []
        by = lambda x: x.get("by", g.owner_id)         # files uploaded before this change were the admin's
        names = profile_map({by(x) for x in items})
        return JsonResponse({"resources": [
            {**x, "by": by(x), "uploader": names[by(x)].username if by(x) in names else "user",
             "can_delete": me in (by(x), g.owner_id)} for x in items]})

    if not hit(f"upl:{request.user.pk}", 10, 3600):
        return err("Too many uploads. Please try again later.", 429, "too_many_uploads")

    f = request.FILES.get("file")
    if f is None:
        return err("Choose a PDF file.", 400, "no_file")
    if not str(f.name).lower().endswith(".pdf"):
        return err("Only PDF files are allowed.", 400, "not_pdf")
    if f.size > MAX_BYTES:
        return err("The file is bigger than 20 MB.", 413, "too_big")
    head = f.read(5)
    f.seek(0)
    if head != b"%PDF-":                      # a renamed .exe or .jpg is not a PDF
        return err("This file is not a real PDF.", 400, "not_pdf")

    rid = uuid.uuid4().hex
    path = folder(gid) / f"{rid}.pdf"
    entry = {"id": rid, "name": clean_name(f.name), "size": f.size, "by": me,
             "uploaded": timezone.localdate().isoformat()}
    with transaction.atomic():
        g = StudyGroup.objects.select_for_update().get(pk=gid)
        items = list(g.resources or [])
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "wb") as out:
                for chunk in f.chunks():
                    out.write(chunk)
            items.append(entry)
            g.resources = items
            g.save(update_fields=["resources"])
        except Exception:
            path.unlink(missing_ok=True)
            raise
    return JsonResponse({"resource": entry}, status=201)


@require_GET
@throttle("dl", 60, 60)
def download(request, gid, rid):
    bad = need_group_access(request) or member_error(request, gid)
    if bad:
        return bad
    if not RID.fullmatch(rid):
        return err("File not found.", 404, "not_found")
    g = StudyGroup.objects.only("resources").get(pk=gid)
    entry = next((x for x in (g.resources or []) if x.get("id") == rid), None)
    path = folder(gid) / f"{rid}.pdf"
    if not entry or not path.is_file():
        return err("File not found.", 404, "not_found")
    resp = FileResponse(open(path, "rb"), content_type="application/pdf",
                        as_attachment=request.GET.get("open") != "1", filename=entry["name"])
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=300"
    return resp


@require_POST
def remove(request, gid, rid):
    """The member who uploaded the file, or the group admin."""
    bad = need_group_access(request) or member_error(request, gid)
    if bad:
        return bad
    if not RID.fullmatch(rid):
        return err("File not found.", 404, "not_found")
    with transaction.atomic():
        g = StudyGroup.objects.select_for_update().get(pk=gid)
        items = list(g.resources or [])
        item = next((x for x in items if x.get("id") == rid), None)
        if not item:
            return err("File not found.", 404, "not_found")
        if request.user.pk not in (item.get("by", g.owner_id), g.owner_id):
            return err("Only the member who shared this file or the group admin can delete it.", 403, "not_allowed")
        g.resources = [x for x in items if x.get("id") != rid]
        g.save(update_fields=["resources"])
    (folder(gid) / f"{rid}.pdf").unlink(missing_ok=True)
    return JsonResponse({"ok": True})