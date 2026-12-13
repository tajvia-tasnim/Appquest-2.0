"""Step 8: day, week and month leaderboard. Reads study_sessions, never writes to them."""
from datetime import timedelta
from .limits import throttle
from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from study.models import StudySession
from study.services import STALE_AFTER

from .api import err, need_group_access
from .models import GroupMember, StudyProfile

PERIOD_DAYS = {"d": 1, "w": 7, "m": 30}   # today, last 7 days, last 30 days (Asia/Dhaka)


@require_GET
@throttle("dash", 120, 60)
def leaderboard(request, gid):
    """Active members only. ?period=d|w|m -> members, most study time first."""
    bad = need_group_access(request)
    if bad:
        return bad
    active = GroupMember.objects.filter(group_id=gid, status="active")
    if not active.filter(user=request.user).exists():
        return err("You are not a member of this group.", 403, "not_member")
    period = request.GET.get("period", "d")
    if period not in PERIOD_DAYS:
        return err("period must be d, w or m.", 400, "bad_period")

    ids = list(active.values_list("user_id", flat=True))
    now = timezone.now()
    today = timezone.localdate(now)
    since = today - timedelta(days=PERIOD_DAYS[period] - 1)
    totals = dict(StudySession.objects.filter(user_id__in=ids, started_on__range=(since, today))
                  .values("user_id").annotate(t=Sum("seconds")).values_list("user_id", "t"))
    studying = set(StudySession.objects.filter(
        user_id__in=ids, ended_at__isnull=True, counting=True,
        last_heartbeat__gte=now - timedelta(seconds=STALE_AFTER),
    ).values_list("user_id", flat=True))
    profiles = {p.user_id: p for p in StudyProfile.objects.filter(user_id__in=ids)}

    rows = []
    for uid in ids:
        p = profiles.get(uid)
        rows.append({
            "user_id": uid, "username": p.username if p else "user",
            "icon_id": p.icon_id if p else 0, "studying": uid in studying,
            "seconds": totals.get(uid) or 0,
        })
    rows.sort(key=lambda r: (-r["seconds"], r["username"].lower()))
    return JsonResponse({"period": period, "rows": rows})
