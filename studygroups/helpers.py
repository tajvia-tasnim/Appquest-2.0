from datetime import timedelta

from django.utils import timezone

from study.models import StudySession
from study.services import STALE_AFTER

from .api import err
from .models import GroupMember, StudyProfile


def member_error(request, gid):
    """None if the user is an ACTIVE member of the group, otherwise a 403 response."""
    if not GroupMember.objects.filter(group_id=gid, user=request.user, status="active").exists():
        return err("You are not a member of this group.", 403, "not_member")
    return None


def active_member_ids(gid):
    return list(GroupMember.objects.filter(group_id=gid, status="active").values_list("user_id", flat=True))


def profile_map(user_ids):
    return {p.user_id: p for p in StudyProfile.objects.filter(user_id__in=list(user_ids))}


def studying_ids(user_ids, now=None):
    """Same rule the dashboard uses: a counting timer that was heard from recently."""
    now = now or timezone.now()
    return set(StudySession.objects.filter(
        user_id__in=list(user_ids), ended_at__isnull=True, counting=True,
        last_heartbeat__gte=now - timedelta(seconds=STALE_AFTER),
    ).values_list("user_id", flat=True))