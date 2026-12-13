from datetime import timedelta
from .limits import throttle
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .api import body, err, need_group_access, need_login, need_study_profile
from .group_views import group_dict, groups_with_counts, to_int
from .icons import icon_urls
from .models import GroupMember, StudyGroup, StudyProfile

MIN_STAY_DAYS = 30        # a member can leave only after this many days
MAX_PRIVATE_TRIES = 5     # wrong private-group passwords allowed ...
LOCK_SECONDS = 600        # ... per 10 minutes


def active_count(group):
    return GroupMember.objects.filter(group=group, status="active").count()


def group_response(group_id, user):
    out = group_dict(groups_with_counts().get(pk=group_id))
    m = GroupMember.objects.filter(group_id=group_id, user=user).first()
    out["my_status"] = m.status if m else None
    return out


def join_group(user, group, pending):
    """Add the user to the group (or send a request). Call inside transaction.atomic() with the
    group row locked, so two people cannot take the last seat at the same moment.
    Returns (status, None) or (None, error_response)."""
    m = GroupMember.objects.filter(group=group, user=user).first()
    if m and m.status == "active":
        return None, err("You are already in this group.", 409, "already_member")
    if m and m.status == "pending":
        return None, err("You already requested this group.", 409, "already_requested")
    if active_count(group) >= group.max_members:
        return None, err("This group is full.", 409, "group_full")
    now = timezone.now()
    if m is None:
        m = GroupMember(group=group, user=user)      # first time in this group
    m.role = "member"
    m.pinned = False
    if pending:
        m.status, m.joined_at = "pending", None      # left_at (if any) is kept: it is the past-group record
        m.requested_at = now
    else:
        m.status, m.joined_at, m.left_at = "active", now, None
    m.save()
    return m.status, None


@require_POST
@throttle("join", 30, 600)
def join_public(request, gid):
    bad = need_group_access(request) or need_study_profile(request)
    if bad:
        return bad
    with transaction.atomic():
        g = StudyGroup.objects.select_for_update().filter(pk=gid, category="public").first()
        if not g:
            return err("Group not found.", 404, "not_found")
        status, bad = join_group(request.user, g, pending=g.needs_approval)
        if bad:
            return bad
    return JsonResponse({"status": status, "group": group_response(gid, request.user)})


@require_POST
def join_private(request):
    """Private groups are joined by group name + password. The admin still has to approve."""
    bad = need_group_access(request) or need_study_profile(request)
    if bad:
        return bad
    d = body(request)
    name = " ".join(str(d.get("name", "")).split())
    password = d.get("password") if isinstance(d.get("password"), str) else ""
    if len(password) > 30:
        password = ""

    key = f"pjfail:{request.user.pk}"
    fails = cache.get(key, 0)
    if fails >= MAX_PRIVATE_TRIES:
        return err("Too many wrong attempts. Please try again in 10 minutes.", 429, "too_many_attempts")

    with transaction.atomic():
        g = None
        if name:
            g = StudyGroup.objects.select_for_update().filter(category="private", name__iexact=name).first()
        if not g or not check_password(password, g.password_hash):
            cache.set(key, fails + 1, LOCK_SECONDS)
            return err("Group name or password is wrong.", 400, "wrong_credentials")
        cache.delete(key)
        status, bad = join_group(request.user, g, pending=True)
        if bad:
            return bad
    return JsonResponse({"status": status, "group": group_response(g.pk, request.user)})


def owner_group(request, gid):
    g = StudyGroup.objects.filter(pk=gid).first()
    if not g:
        return None, err("Group not found.", 404, "not_found")
    if g.owner_id != request.user.pk:
        return None, err("Only the group admin can do this.", 403, "not_owner")
    return g, None


@require_http_methods(["GET", "POST"])
def requests_view(request, gid):
    """Admin only. GET = waiting join requests. POST {user_id, action: accept|reject}."""
    bad = need_group_access(request)
    if bad:
        return bad
    g, bad = owner_group(request, gid)
    if bad:
        return bad

    if request.method == "GET":
        rows = list(GroupMember.objects.filter(group=g, status="pending").order_by("requested_at"))
        profiles = {p.user_id: p for p in StudyProfile.objects.filter(user_id__in=[r.user_id for r in rows])}
        out = []
        for r in rows:
            p = profiles.get(r.user_id)
            icon_id = p.icon_id if p else 0
            out.append({"user_id": r.user_id, "username": p.username if p else "user",
                        "icon_id": icon_id, "icon": icon_urls(icon_id),
                        "requested_at": r.requested_at.isoformat()})
        return JsonResponse({"requests": out})

    d = body(request)
    user_id, action = to_int(d.get("user_id")), d.get("action")
    if user_id is None or action not in ("accept", "reject"):
        return err("Send user_id and action (accept or reject).", 400, "bad_request")
    with transaction.atomic():
        g = StudyGroup.objects.select_for_update().get(pk=gid)
        m = GroupMember.objects.filter(group=g, user_id=user_id, status="pending").first()
        if not m:
            return err("No such request.", 404, "not_found")
        if action == "accept":
            if active_count(g) >= g.max_members:
                return err("The group is full.", 409, "group_full")
            m.status, m.joined_at, m.left_at = "active", timezone.now(), None
            m.save()
        elif m.left_at:                       # had been a member before: back to "past group"
            m.status, m.joined_at = "left", None
            m.save()
        else:
            m.delete()
    return JsonResponse({"ok": True, "action": action})


@require_POST
def leave(request, gid):
    bad = need_login(request)     # leaving is always allowed, even if the subscription ended
    if bad:
        return bad
    with transaction.atomic():
        m = GroupMember.objects.select_for_update().filter(group_id=gid, user=request.user,
                                                           status="active").first()
        if not m:
            return err("You are not a member of this group.", 403, "not_member")
        if m.role == "owner":
            return err("You are the admin of this group, so you cannot leave it.", 403, "owner_cannot_leave")
        now = timezone.now()
        can_leave_on = (m.joined_at or now) + timedelta(days=MIN_STAY_DAYS)
        if now < can_leave_on:
            day = timezone.localtime(can_leave_on)
            return JsonResponse({
                "error": f"You can leave this group after {day.day} {day:%b %Y}.",
                "code": "too_early", "can_leave_on": can_leave_on.isoformat()}, status=403)
        m.status, m.left_at, m.pinned = "left", now, False
        m.save()
    return JsonResponse({"ok": True})


@require_POST
def pin(request, gid):
    bad = need_group_access(request)
    if bad:
        return bad
    pinned = body(request).get("pinned")
    if not isinstance(pinned, bool):
        return err("Send pinned: true or false.", 400, "bad_request")
    changed = GroupMember.objects.filter(group_id=gid, user=request.user, status="active").update(pinned=pinned)
    if not changed:
        return err("You are not a member of this group.", 403, "not_member")
    return JsonResponse({"pinned": pinned})
