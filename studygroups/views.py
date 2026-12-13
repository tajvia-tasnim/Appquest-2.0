from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_http_methods
from .limits import throttle
from .api import body, err, need_login
from .icons import icon_urls, valid_icon
from .models import LEVELS, StudyProfile
import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.]{3,20}$")
LEVEL_VALUES = [value for value, _ in LEVELS]
USERNAME_HELP = "Username must be 3 to 20 characters: letters, numbers, _ or ."


def profile_dict(p):
    return {"username": p.username, "level": p.level, "icon_id": p.icon_id, "icon": icon_urls(p.icon_id)}


def username_taken(username, me):
    return StudyProfile.objects.filter(username__iexact=username).exclude(user=me).exists()


@require_http_methods(["GET", "POST"])
def profile(request):
    """GET = my study profile (or null). POST = create or update it."""
    bad = need_login(request)
    if bad:
        return bad

    if request.method == "GET":
        p = StudyProfile.objects.filter(user=request.user).first()
        return JsonResponse({"profile": profile_dict(p) if p else None})

    d = body(request)
    username = str(d.get("username", "")).strip()
    level = d.get("level")
    icon_id = d.get("icon_id")

    if not USERNAME_RE.match(username):
        return err(USERNAME_HELP, 400, "bad_username")
    if level not in LEVEL_VALUES:
        return err("Please choose a level.", 400, "bad_level")
    if not valid_icon(icon_id):
        return err("Please choose an icon.", 400, "bad_icon")
    if username_taken(username, request.user):
        return err("That username is already taken.", 409, "username_taken")

    try:
        with transaction.atomic():
            p, _ = StudyProfile.objects.update_or_create(
                user=request.user,
                defaults={"username": username, "level": level, "icon_id": icon_id},
            )
    except IntegrityError:  # someone took the name a split second ago
        return err("That username is already taken.", 409, "username_taken")
    return JsonResponse({"profile": profile_dict(p)})


@require_GET
@throttle("uname", 60, 60)
def username_check(request):
    """?username=abc -> is it free? (lets the page show a green tick while typing)"""
    bad = need_login(request)
    if bad:
        return bad
    username = request.GET.get("username", "").strip()
    if not USERNAME_RE.match(username):
        return JsonResponse({"ok": False, "reason": "invalid", "message": USERNAME_HELP})
    if username_taken(username, request.user):
        return JsonResponse({"ok": False, "reason": "taken", "message": "That username is already taken."})
    return JsonResponse({"ok": True, "reason": "", "message": ""})