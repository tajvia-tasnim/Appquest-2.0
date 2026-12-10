import json
from datetime import date, timedelta

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts import services as acc_sv
from accounts.plans import can_use
from . import services as sv
from .models import StudySession


def err(msg, status=400, code=None):
    d = {"error": msg}
    if code:
        d["code"] = code
    return JsonResponse(d, status=status)


def body(request):
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def need_login(request):
    if not request.user.is_authenticated:
        return err("Please log in first.", 401, "login_required")
    if acc_sv.wrong_account(request):
        return err("You are signed in as a different account in another tab. The page will reload.",
                   409, "account_changed")
    return None


def own_open_session(request, d):
    try:
        sid = int(d.get("id"))
    except (TypeError, ValueError):
        return None
    return StudySession.objects.filter(pk=sid, user=request.user, ended_at__isnull=True).first()


@require_GET
def status(request):
    bad = need_login(request)
    if bad:
        return bad
    now = timezone.now()
    sv.close_stale(request.user, now)
    running = StudySession.objects.filter(user=request.user, ended_at__isnull=True).order_by("-id").first()
    return JsonResponse({
        "subscribed": request.user.is_subscribed,
        "locked": sv.is_locked(request.user),
        "free": sv.free_usage(request.user),
        "today_seconds": sv.day_total(request.user, timezone.localdate(now)),
        "running": sv.session_dict(running) if running else None,
    })


@require_POST
def start(request):
    bad = need_login(request)
    if bad:
        return bad
    subject = str(body(request).get("subject") or "").strip()
    if not subject:
        return err("Choose a subject first.")
    if len(subject) > 60:
        return err("Subject name is too long (max 60 characters).")
    try:
        s = sv.start_session(request.user, subject)
    except sv.FreeLimitReached:
        return err("You have used your free timer time. Subscribe to keep studying.", 403, "free_limit")
    return JsonResponse({"session": sv.session_dict(s)}, status=201)


@require_POST
def heartbeat(request):
    bad = need_login(request)
    if bad:
        return bad
    d = body(request)
    s = own_open_session(request, d)
    if not s:
        return err("This session is not running.", 404, "not_running")
    ended = sv.heartbeat(s, bool(d.get("active", True)))
    return JsonResponse({"seconds": s.seconds, "ended": ended})


@require_POST
def stop(request):
    bad = need_login(request)
    if bad:
        return bad
    d = body(request)
    s = own_open_session(request, d)
    if not s:
        return err("This session is not running.", 404, "not_running")
    sv.stop_session(s)
    return JsonResponse({"session": sv.session_dict(s), "free": sv.free_usage(request.user),
                         "locked": sv.is_locked(request.user)})


@require_GET
def summary(request):
    bad = need_login(request)
    if bad:
        return bad
    raw = request.GET.get("date")
    try:
        day = date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        return err("date must look like 2026-12-02")
    premium = can_use(request.user, "weekly_stats")
    if day != timezone.localdate() and not premium:
        return err("Study history is for subscribers.", 403, "premium_required")
    data = sv.summary(request.user, day)
    if not premium:
        data["week"] = []          # the weekly chart is a subscriber feature
    return JsonResponse(data)


@require_GET
def history(request):
    """Sessions with counted time in the last 7 days, for the weekly chart and today's totals."""
    bad = need_login(request)
    if bad:
        return bad
    sv.close_stale(request.user, timezone.now())
    premium = can_use(request.user, "weekly_stats")
    since = timezone.localdate() - timedelta(days=6 if premium else 0)   # free accounts: today only
    rows = (StudySession.objects.filter(user=request.user, started_on__gte=since, seconds__gt=0)
            .order_by("started_at"))
    return JsonResponse({"sessions": [
        {"n": r.subject, "sec": r.seconds, "day": r.started_on.isoformat()} for r in rows]})