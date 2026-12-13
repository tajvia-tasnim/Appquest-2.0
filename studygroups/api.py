import json

from django.http import JsonResponse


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
    return None


def need_group_access(request):
    """Logged in AND allowed to use study groups (a premium feature in accounts/plans.py)."""
    bad = need_login(request)
    if bad:
        return bad
    from accounts.plans import can_use
    if not can_use(request.user, "study_groups"):
        return err("Study groups are for subscribed members.", 403, "premium_required")
    return None


def need_study_profile(request):
    """Joining or creating a group needs a study profile (username + icon) first."""
    from .models import StudyProfile
    if not StudyProfile.objects.filter(user=request.user).exists():
        return err("Set up your Study Profile first.", 400, "profile_required")
    return None
