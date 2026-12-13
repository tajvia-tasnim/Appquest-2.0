import hashlib
import hmac
import re
import secrets

from django.conf import settings
from django.core.cache import cache
from email.utils import formataddr, parseaddr

from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

PHONE_RE = re.compile(r"^01\d{9}$")
BANGLALINK_PREFIXES = ("014", "019")


# ---------- validation (mirrors the frontend rules) ----------
def clean_name(v):
    v = (v or "").strip()
    if not v:
        raise ValueError("Enter your name.")
    if len(v) > 60:
        raise ValueError("Name is too long (max 60 characters).")
    return v


def clean_email(v):
    v = (v or "").strip().lower()
    try:
        validate_email(v)
    except ValidationError:
        raise ValueError("Enter a valid email address, like name@gmail.com.")
    return v


def clean_phone(v):
    v = (v or "").strip()
    if not PHONE_RE.match(v):
        raise ValueError("Enter an 11-digit number starting with 01.")
    if settings.REQUIRE_BANGLALINK and not v.startswith(BANGLALINK_PREFIXES):
        raise ValueError("Enter a Banglalink number (014 or 019).")
    return v


def clean_password(v):
    if not isinstance(v, str) or len(v) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Use at least {settings.PASSWORD_MIN_LENGTH} characters.")
    if len(v) > 128:
        raise ValueError("Password is too long (max 128 characters).")
    return v


# ---------- OTP / tokens (only hashes are stored) ----------
def _h(*parts):
    return hmac.new(settings.SECRET_KEY.encode(), "|".join(parts).encode(), hashlib.sha256).hexdigest()


def new_otp():
    return settings.DEV_FIXED_OTP or f"{secrets.randbelow(10**6):06d}"


def hash_otp(phone, code):
    return _h("otp", phone, code)


def check_otp(phone, code, stored_hash):
    return bool(stored_hash) and hmac.compare_digest(hash_otp(phone, code), stored_hash)


def new_token():
    t = secrets.token_urlsafe(32)
    return t, hash_token(t)


def hash_token(t):
    return _h("reg", t)


# ---------- rate limiting (cache based) ----------
def allow(key, limit, window):
    """True if this call is within `limit` calls per `window` seconds."""
    if cache.add(key, 1, window):
        return True
    try:
        return cache.incr(key) <= limit
    except ValueError:  # key expired between add and incr
        cache.set(key, 1, window)
        return True


def client_ip(request):
    # Behind Nginx, REMOTE_ADDR is Nginx itself, so every visitor would share one limit.
    # TRUST_PROXY=1 reads the X-Real-IP header that Nginx sets. Keep it off without a proxy.
    if settings.TRUST_PROXY and request.META.get("HTTP_X_REAL_IP"):
        return request.META["HTTP_X_REAL_IP"]
    return request.META.get("REMOTE_ADDR", "unknown")


def wrong_account(request):
    """True when the page says it is account A (header X-QS-Account, sent by script.js) but this
    browser's login cookie belongs to account B, e.g. after logging in as someone else in another tab
    or in /admin, which shares the same login. Such requests must not be saved under account B."""
    claimed = (request.headers.get("X-QS-Account") or "").strip().lower()
    return bool(claimed) and request.user.is_authenticated and claimed != request.user.email


def send_email_otp(email, code):
    send_mail(
        "Your QueStudy sign-up code",
        f"Hello,\n\nYour QueStudy sign-up code is {code}. It expires in {settings.OTP_TTL_SECONDS // 60} minutes.\n\n"
        "If you did not try to create a QueStudy account, you can ignore this email.\n\nQueStudy team",
        formataddr(("QueStudy", parseaddr(settings.DEFAULT_FROM_EMAIL)[1])),
        [email],
        fail_silently=False,
    )


def activate_subscription(user, phone):
    """Hook for billing. Today it only flips the flag. Wire your Banglalink/Applink daily-charge
    request here and only set is_subscribed=True after the operator confirms."""
    from django.utils import timezone
    user.phone = phone
    user.is_subscribed = True
    user.subscribed_at = timezone.now()
    user.save(update_fields=["phone", "is_subscribed", "subscribed_at"])


# ---------- results and subject marks -> real database tables ----------
RESULT_GROUPS = ("science", "commerce", "arts")


def _num(v):
    """A real number sent by the frontend, or None (text, booleans, NaN and infinity are rejected)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def parse_result(p):
    """Check the results object that script.js saves and return clean values, or None if invalid.
    p looks like {"g": "science", "ssc": 5, "hsc": 4.5, "m": [physics, chemistry, math], "en": 170, "bi": 160}.
    In the database, the frontend's Math marks are stored as HIGHER_MATH."""
    from decimal import Decimal

    if not isinstance(p, dict):
        return None
    group = p.get("g")
    ssc, hsc = _num(p.get("ssc")), _num(p.get("hsc"))
    if group not in RESULT_GROUPS or ssc is None or hsc is None:
        return None
    if not (0 <= ssc <= 5 and 0 <= hsc <= 5):
        return None

    marks = {}
    m = p.get("m")
    if m is not None:
        if not isinstance(m, list) or len(m) != 3:
            return None
        for subject, v in zip(("PHYSICS", "CHEMISTRY", "HIGHER_MATH"), m):
            v = _num(v)
            if v is None or not (0 <= v <= 200):
                return None
            marks[subject] = int(round(v))
    for key, subject in (("en", "ENGLISH"), ("bi", "BIOLOGY")):
        if p.get(key) is not None:
            v = _num(p.get(key))
            if v is None or not (0 <= v <= 200):
                return None
            marks[subject] = int(round(v))

    cent = Decimal("0.01")
    return {
        "group": group,
        "ssc": Decimal(str(ssc)).quantize(cent),
        "hsc": Decimal(str(hsc)).quantize(cent),
        "marks": marks,
    }


def sync_result(user, p):
    """Copy the frontend's results into user_results and user_subject_marks.
    p is None (the user pressed Reset) -> delete them. p is invalid -> leave the tables as they are."""
    from django.db import transaction

    from .models import UserResult, UserSubjectMark

    if p is None:
        UserResult.objects.filter(user=user).delete()   # the marks go with it
        return
    clean = parse_result(p)
    if clean is None:
        return
    with transaction.atomic():
        result, _ = UserResult.objects.update_or_create(
            user=user,
            defaults={"group": clean["group"], "ssc_gpa": clean["ssc"], "hsc_gpa": clean["hsc"]},
        )
        result.subject_marks.all().delete()
        UserSubjectMark.objects.bulk_create(
            [UserSubjectMark(result=result, subject=s, marks=v) for s, v in clean["marks"].items()]
        )

def send_email_otp_async(email, code):
    """Send the sign-up code in the background, so the page does not wait for Gmail.
    If sending fails, the reason is printed in the server terminal and the 60 second wait is cleared,
    so the user can ask for a new code straight away."""
    import logging
    import threading

    from django.db import connection

    def work():
        try:
            send_email_otp(email, code)
        except Exception:
            logging.getLogger(__name__).exception("Email send failed for %s", email)
            try:
                from .models import PendingRegistration
                PendingRegistration.objects.filter(email=email).update(last_sent=None)
            except Exception:
                pass
        finally:
            connection.close()

    threading.Thread(target=work, daemon=True).start()


