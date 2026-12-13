"""Step 9: group chat. Every message is saved in the database (table group_messages), so the chat
history of a group is kept forever. Limit: 20 messages per user per day (Asia/Dhaka day)."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .api import body, err, need_group_access
from .helpers import member_error, profile_map
from .limits import throttle
from .models import GroupMessage

FIRST_PAGE = 100            # opening the chat shows the latest 100 messages
OLDER_PAGE = 50             # "Load older messages" adds 50 at a time
NEW_LIMIT = 200             # most new messages sent in one poll
DAILY_LIMIT = 20            # per user per day, across all groups
MAX_LEN = 300


def day_start():
    """Midnight today in Asia/Dhaka (the project's TIME_ZONE)."""
    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def sent_today(uid):
    return GroupMessage.objects.filter(user_id=uid, created_at__gte=day_start()).count()


def message_id(raw):
    """A positive whole number from the query string, or None."""
    return int(raw) if raw.isdecimal() and len(raw) < 15 and int(raw) > 0 else None


def shape(rows, me):
    profiles = profile_map({m.user_id for m in rows})
    return [{"id": m.id, "user_id": m.user_id,
             "username": profiles[m.user_id].username if m.user_id in profiles else "user",
             "icon_id": profiles[m.user_id].icon_id if m.user_id in profiles else 0,
             "text": m.text, "at": m.created_at.isoformat(), "me": m.user_id == me} for m in rows]


@require_http_methods(["GET", "POST"])
@throttle("chat", 180, 60)
def chat(request, gid):
    """Active members only.
    GET            -> the latest 100 messages (+ has_more: are there older ones?)
    GET ?after=ID  -> only messages newer than ID (used for polling)
    GET ?before=ID -> the 50 messages just before ID (+ has_more), for "Load older messages"
    POST {text}    -> send one message."""
    bad = need_group_access(request) or member_error(request, gid)
    if bad:
        return bad
    me = request.user.pk
    group_rows = GroupMessage.objects.filter(group_id=gid)

    if request.method == "GET":
        after, before = message_id(request.GET.get("after", "")), message_id(request.GET.get("before", ""))
        more = False
        if after:
            rows = list(group_rows.filter(id__gt=after).order_by("id")[:NEW_LIMIT])
        elif before:
            rows = list(group_rows.filter(id__lt=before).order_by("-id")[:OLDER_PAGE + 1])
            more, rows = len(rows) > OLDER_PAGE, rows[:OLDER_PAGE][::-1]
        else:
            rows = list(group_rows.order_by("-id")[:FIRST_PAGE + 1])
            more, rows = len(rows) > FIRST_PAGE, rows[:FIRST_PAGE][::-1]
        return JsonResponse({"messages": shape(rows, me), "has_more": more,
                             "left_today": max(0, DAILY_LIMIT - sent_today(me))})

    text = " ".join(str(body(request).get("text") or "").split())
    if not text:
        return err("Write a message first.", 400, "empty")
    if len(text) > MAX_LEN:
        return err(f"A message can be at most {MAX_LEN} characters.", 400, "too_long")
    with transaction.atomic():
        # Lock this user's row so two fast clicks cannot both take the last of the 20 messages.
        get_user_model().objects.select_for_update().filter(pk=me).first()
        used = sent_today(me)
        if used >= DAILY_LIMIT:
            return err(f"You can send {DAILY_LIMIT} messages a day. Try again tomorrow.", 429, "chat_limit")
        msg = GroupMessage.objects.create(group_id=gid, user_id=me, text=text)
    return JsonResponse({"messages": shape([msg], me), "has_more": False,
                         "left_today": DAILY_LIMIT - used - 1}, status=201)