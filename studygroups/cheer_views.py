"""Step 10: cheer. Each member can cheer each RESTING member once a day (Asia/Dhaka). Cache only."""
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .api import body, err, need_group_access
from .group_views import to_int
from .helpers import active_member_ids, member_error, profile_map, studying_ids
from .limits import throttle
from .models import GroupMember

TTL = 26 * 3600


def today():
    return timezone.localdate().isoformat()


def key(gid, frm, to, day):
    return f"cheer:{gid}:{frm}:{to}:{day}"


@require_http_methods(["GET", "POST"])
@throttle("cheer", 60, 60)
def cheers(request, gid):
    """GET -> who I cheered today and who cheered me today. POST {user_id} -> cheer one resting member."""
    bad = need_group_access(request) or member_error(request, gid)
    if bad:
        return bad
    me, day = request.user.pk, today()

    if request.method == "GET":
        others = [i for i in active_member_ids(gid) if i != me]
        sent_k = {i: key(gid, me, i, day) for i in others}
        got_k = {i: key(gid, i, me, day) for i in others}
        sent = cache.get_many(list(sent_k.values()))
        got = cache.get_many(list(got_k.values()))
        from_ids = [i for i, k in got_k.items() if k in got]
        profiles = profile_map(from_ids)
        return JsonResponse({
            "sent_to": [i for i, k in sent_k.items() if k in sent],
            "received": [{"user_id": i, "username": profiles[i].username if i in profiles else "user",
                          "icon_id": profiles[i].icon_id if i in profiles else 0} for i in from_ids],
        })

    target = to_int(body(request).get("user_id"))
    if target is None or target == me:
        return err("Choose another member to cheer.", 400, "bad_request")
    if not GroupMember.objects.filter(group_id=gid, user_id=target, status="active").exists():
        return err("That person is not in this group.", 404, "not_found")
    if target in studying_ids([target]):
        return err("Only resting members can be cheered.", 409, "not_resting")
    if not cache.add(key(gid, me, target, day), timezone.now().isoformat(), TTL):   # add() is atomic
        return err("You already cheered this member today.", 409, "already_cheered")
    return JsonResponse({"ok": True})