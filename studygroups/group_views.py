from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from .limits import throttle
from .api import body, err, need_group_access, need_study_profile
from .models import LEVELS, GroupMember, Institution, StudyGroup, make_key

LEVEL_VALUES = [value for value, _ in LEVELS]
MAX_OPTIONS = [10, 20, 30, 40, 50]
PAGE_SIZE = 30
DEFAULT_HOUR_GOAL = 2


def groups_with_counts():
    """Groups with the number of ACTIVE members (pending and left do not count)."""
    return (StudyGroup.objects.select_related("institution")
            .annotate(active_count=Count("members", filter=Q(members__status="active"))))


def group_dict(g):
    return {
        "id": g.id, "name": g.name, "description": g.description,
        "institution": g.institution.name, "institution_id": g.institution_id,
        "level": g.level, "category": g.category, "needs_approval": g.needs_approval,
        "max_members": g.max_members, "members": g.active_count,
    }


def get_institution(name):
    """Find the saved institution with this name (ignoring case/extra spaces) or save a new one."""
    key = make_key(name)
    inst = Institution.objects.filter(name_key=key).first()
    if inst:
        return inst
    try:
        with transaction.atomic():
            return Institution.objects.create(name=name)
    except IntegrityError:          # someone saved the same name a split second ago
        return Institution.objects.get(name_key=key)


def clean_text(value):
    return " ".join(str(value or "").split())


def to_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


@require_POST
@throttle("create", 30, 3600)
def create_group(request):
    bad = need_group_access(request) or need_study_profile(request)
    if bad:
        return bad
    d = body(request)

    name = clean_text(d.get("name"))
    description = clean_text(d.get("description"))
    institution = clean_text(d.get("institution"))
    level = d.get("level")
    category = d.get("category")
    max_members = to_int(d.get("max_members"))
    password = d.get("password") if isinstance(d.get("password"), str) else ""

    if not 3 <= len(name) <= 25:
        return err("Group name must be 3 to 25 characters.", 400, "bad_name")
    if len(description) > 100:
        return err("The description can be at most 100 characters.", 400, "bad_description")
    if not 2 <= len(institution) <= 60:
        return err("Institution name must be 2 to 60 characters.", 400, "bad_institution")
    if level not in LEVEL_VALUES:
        return err("Please choose a level.", 400, "bad_level")
    if category not in ("public", "private"):
        return err("Choose public or private.", 400, "bad_category")
    if max_members not in MAX_OPTIONS:
        return err("Maximum members must be 10, 20, 30, 40 or 50.", 400, "bad_max_members")

    private = category == "private"
    if private and not 4 <= len(password) <= 30:
        return err("A private group needs a password of 4 to 30 characters.", 400, "bad_password")
    # A private group always asks the admin to approve new members.
    needs_approval = True if private else bool(d.get("needs_approval"))

    if private and StudyGroup.objects.filter(category="private", name__iexact=name).exists():
        return err("A private group with this name already exists.", 409, "name_taken")

    try:
        with transaction.atomic():
            inst = get_institution(institution)
            g = StudyGroup.objects.create(
                name=name, description=description, institution=inst, level=level,
                category=category, needs_approval=needs_approval, max_members=max_members,
                password_hash=make_password(password) if private else "",
                hour_goal=DEFAULT_HOUR_GOAL, owner=request.user)
            GroupMember.objects.create(group=g, user=request.user, role="owner", status="active",
                                       joined_at=timezone.now())
    except IntegrityError:
        return err("A private group with this name already exists.", 409, "name_taken")

    g = groups_with_counts().get(pk=g.pk)
    out = group_dict(g)
    out.update({"my_status": "active", "role": "owner"})
    return JsonResponse({"group": out}, status=201)


@require_GET
@throttle("inst", 300, 60)
def institution_suggest(request):
    """?q=dha -> saved institutions that contain the text. ?public=1 -> only ones with a public group
    (open to everyone, it feeds the Public groups search box). Without public=1 it is for subscribers."""
    if request.GET.get("public") != "1":
        bad = need_group_access(request)
        if bad:
            return bad
    key = make_key(request.GET.get("q", ""))[:60]
    qs = Institution.objects.annotate(public_groups=Count("groups", filter=Q(groups__category="public")))
    if request.GET.get("public") == "1":
        qs = qs.filter(public_groups__gt=0)
    if key:
        qs = qs.filter(name_key__contains=key)
    items = qs.order_by("-public_groups", "name")[:8]
    return JsonResponse({"institutions": [{"id": i.id, "name": i.name, "public_groups": i.public_groups}
                                          for i in items]})


def my_statuses(user, group_ids):
    rows = GroupMember.objects.filter(user=user, group_id__in=group_ids).values_list("group_id", "status")
    return dict(rows)


@require_GET
@throttle("pub", 120, 60)
def public_groups(request):
    """?level=College&q=text&institution=<id>&offset=30 -> public groups, newest first.
    Anyone can look at the cards (even logged out); joining and entering stay for subscribers."""
    qs = groups_with_counts().filter(category="public")

    level = request.GET.get("level", "")
    if level in LEVEL_VALUES:
        qs = qs.filter(level=level)
    q = request.GET.get("q", "").strip()[:60]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(institution__name_key__contains=make_key(q)))
    inst = request.GET.get("institution", "")
    if inst.isdecimal() and len(inst) < 15:
        qs = qs.filter(institution_id=int(inst))

    raw = request.GET.get("offset", "")
    offset = min(int(raw), 10000) if raw.isdecimal() else 0
    page = list(qs.order_by("-created_at", "-id")[offset:offset + PAGE_SIZE + 1])
    has_more = len(page) > PAGE_SIZE
    page = page[:PAGE_SIZE]

    mine = my_statuses(request.user, [g.id for g in page]) if request.user.is_authenticated else {}
    out = []
    for g in page:
        row = group_dict(g)
        row["my_status"] = mine.get(g.id)
        out.append(row)
    return JsonResponse({"groups": out, "has_more": has_more})


@require_GET
def my_groups(request):
    """Every group I have a row in: active, pending (waiting for approval) or left (past groups)."""
    bad = need_group_access(request)
    if bad:
        return bad
    rows = {m.group_id: m for m in GroupMember.objects.filter(user=request.user)}
    groups = groups_with_counts().filter(pk__in=rows.keys()).order_by("-created_at", "-id")
    out = []
    for g in groups:
        m = rows[g.id]
        row = group_dict(g)
        row.update({
            "my_status": m.status, "role": m.role, "pinned": m.pinned,
            "joined_at": m.joined_at.isoformat() if m.joined_at else None,
            "left_at": m.left_at.isoformat() if m.left_at else None,
        })
        out.append(row)
    return JsonResponse({"groups": out})
