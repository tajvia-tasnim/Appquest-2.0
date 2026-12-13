"""Step 7: the group dashboard. Reads study_sessions, never writes to them."""
from datetime import timedelta
from .limits import throttle
from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from study.models import StudySession
from study.services import STALE_AFTER

from .api import body, err, need_group_access
from .group_views import to_int
from .membership_views import owner_group
from .models import GroupMember, StudyGroup, StudyProfile


@require_GET
@throttle("dash", 120, 60)
def dashboard(request, gid):
    """Active members only: hour goal, pinned message, and who is studying or resting."""
    bad = need_group_access(request)
    if bad:
        return bad
    active = GroupMember.objects.filter(group_id=gid, status="active")
    if not active.filter(user=request.user).exists():
        return err("You are not a member of this group.", 403, "not_member")
    g = StudyGroup.objects.get(pk=gid)
    ids = list(active.order_by("joined_at", "id").values_list("user_id", flat=True))
    now = timezone.now()
    # "Studying" = a running timer that is counting and was heard from recently.
    studying = set(StudySession.objects.filter(
        user_id__in=ids, ended_at__isnull=True, counting=True,
        last_heartbeat__gte=now - timedelta(seconds=STALE_AFTER),
    ).values_list("user_id", flat=True))
    my_today = StudySession.objects.filter(
        user=request.user, started_on=timezone.localdate(now),
    ).aggregate(t=Sum("seconds"))["t"] or 0
    profiles = {p.user_id: p for p in StudyProfile.objects.filter(user_id__in=ids)}
    members = []
    for uid in ids:
        p = profiles.get(uid)
        members.append({
            "user_id": uid, "username": p.username if p else "user",
            "icon_id": p.icon_id if p else 0, "studying": uid in studying,
            "me": uid == request.user.pk,
        })
    return JsonResponse({
        "hour_goal": g.hour_goal, "pinned_message": g.pinned_message,
        "studying": len(studying), "my_today_seconds": my_today, "members": members,
    })


@require_POST
@throttle("admin", 30, 60)
def set_goal(request, gid):
    """Admin only. POST {hour_goal: 0..24} (0 = no goal)."""
    bad = need_group_access(request)
    if bad:
        return bad
    g, bad = owner_group(request, gid)
    if bad:
        return bad
    goal = to_int(body(request).get("hour_goal"))
    if goal is None or not 0 <= goal <= 24:
        return err("Enter whole hours from 0 to 24.", 400, "bad_goal")
    g.hour_goal = goal
    g.save(update_fields=["hour_goal"])
    return JsonResponse({"hour_goal": goal})


@require_POST
@throttle("admin", 30, 60)
def set_pinned(request, gid):
    """Admin only. POST {message: text}. Empty text removes the pinned message."""
    bad = need_group_access(request)
    if bad:
        return bad
    g, bad = owner_group(request, gid)
    if bad:
        return bad
    message = body(request).get("message")
    if not isinstance(message, str) or len(message.strip()) > 300:
        return err("The pinned message can be at most 300 characters.", 400, "bad_message")
    g.pinned_message = message.strip()
    g.save(update_fields=["pinned_message"])
    return JsonResponse({"pinned_message": g.pinned_message})
