"""All the timer rules live here, so they are easy to change.

How time is counted: while the timer screen is open the browser sends a heartbeat every
30 to 60 seconds. Each heartbeat says whether the student is actively studying. The server adds
the time since the previous heartbeat, but only if that previous heartbeat also said "studying",
and never more than HEARTBEAT_MAX_GAP seconds at once. Closing the tab simply stops the
heartbeats, so nothing extra is ever counted.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from .models import StudySession

# ---- free allowance (registered, not subscribed) ----
FREE_MAX_SESSIONS = 3          # sessions that reached FREE_QUALIFY_SECONDS
FREE_QUALIFY_SECONDS = 10 * 60
FREE_MAX_SECONDS = 60 * 60     # total free study time, every session counts

# ---- timer rules ----
HEARTBEAT_MAX_GAP = 90         # most seconds one heartbeat can add
STALE_AFTER = 120              # no heartbeat for this long = session is over
MAX_SESSION_SECONDS = 4 * 3600
DAILY_CAP_SECONDS = 16 * 3600


class FreeLimitReached(Exception):
    pass


def close_stale(user, now):
    """End sessions that stopped sending heartbeats, at the time of their last heartbeat."""
    cutoff = now - timedelta(seconds=STALE_AFTER)
    StudySession.objects.filter(user=user, ended_at__isnull=True, last_heartbeat__lt=cutoff).update(
        ended_at=F("last_heartbeat"))


def free_usage(user):
    qs = StudySession.objects.filter(user=user, free_trial=True)
    return {
        "sessions_used": qs.filter(seconds__gte=FREE_QUALIFY_SECONDS).count(),
        "sessions_max": FREE_MAX_SESSIONS,
        "seconds_used": qs.aggregate(t=Sum("seconds"))["t"] or 0,
        "seconds_max": FREE_MAX_SECONDS,
    }


def is_locked(user):
    if user.is_subscribed:
        return False
    u = free_usage(user)
    return u["sessions_used"] >= u["sessions_max"] or u["seconds_used"] >= u["seconds_max"]


def day_total(user, day, exclude_id=None):
    qs = StudySession.objects.filter(user=user, started_on=day)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return qs.aggregate(t=Sum("seconds"))["t"] or 0


def start_session(user, subject, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        # lock the user row so two tabs cannot start two sessions at once
        get_user_model().objects.select_for_update().get(pk=user.pk)
        close_stale(user, now)
        StudySession.objects.filter(user=user, ended_at__isnull=True).update(ended_at=F("last_heartbeat"))
        if is_locked(user):
            raise FreeLimitReached()
        return StudySession.objects.create(
            user=user, subject=subject, started_at=now, started_on=timezone.localdate(now),
            last_heartbeat=now, seconds=0, counting=True, free_trial=not user.is_subscribed,
        )


def _credit(s, now):
    """Add the time since the last heartbeat, if the last heartbeat said the student was studying.

    Only whole seconds are stored. The leftover fraction of a second is NOT thrown away: it is kept
    by moving last_heartbeat forward only by the seconds actually counted, so it is added at the next
    heartbeat. (Before, every heartbeat dropped up to one second, about 4 to 10 seconds in 10 minutes.)
    Returns the time to store as the new last_heartbeat."""
    if not s.counting:
        return now
    delta = max(0.0, (now - s.last_heartbeat).total_seconds())
    add = min(delta, HEARTBEAT_MAX_GAP)
    add = min(add, MAX_SESSION_SECONDS - s.seconds)
    add = min(add, DAILY_CAP_SECONDS - day_total(s.user, s.started_on, exclude_id=s.pk) - s.seconds)
    whole = max(0, int(add))
    s.seconds += whole
    if add == delta:      # nothing was cut off, so the fraction is still owed to the student
        return s.last_heartbeat + timedelta(seconds=whole)
    return now            # a long gap or a cap: do not carry a leftover


def heartbeat(s, active, now=None):
    now = now or timezone.now()
    new_last = _credit(s, now)
    s.counting = bool(active)
    s.last_heartbeat = new_last
    done = s.seconds >= MAX_SESSION_SECONDS
    if done:
        s.ended_at = now
    s.save(update_fields=["seconds", "counting", "last_heartbeat", "ended_at"])
    return done


def stop_session(s, now=None):
    now = now or timezone.now()
    _credit(s, now)
    s.counting = False
    s.last_heartbeat = now
    s.ended_at = now
    s.save(update_fields=["seconds", "counting", "last_heartbeat", "ended_at"])
    return s


def session_dict(s):
    return {"id": s.id, "subject": s.subject, "seconds": s.seconds, "ended": s.ended_at is not None}


def summary(user, day):
    rows = (StudySession.objects.filter(user=user, started_on=day)
            .values("subject").annotate(t=Sum("seconds")).order_by("-t"))
    subjects = [{"subject": r["subject"], "seconds": r["t"] or 0} for r in rows]
    week = []
    for i in range(6, -1, -1):
        d = day - timedelta(days=i)
        week.append({"date": d.isoformat(), "seconds": day_total(user, d)})
    return {"date": day.isoformat(), "total_seconds": sum(x["seconds"] for x in subjects),
            "subjects": subjects, "week": week}
