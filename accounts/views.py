import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import services as sv
from .models import PendingRegistration, PendingSubscription, User, UserData
from . import applink
from .applink import ApplinkError

from django.db import transaction
from universities.models import University
from .models import InterestedUnit

log = logging.getLogger(__name__)
BACKEND = "django.contrib.auth.backends.ModelBackend"
DATA_KEYS = {"p", "d", "int", "subs", "ses", "f", "so"}  # what script.js may save (sub and ph come from the User row)
MAX_DATA_BYTES = 200_000


def err(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


def body(request):
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def need_login(request):
    if not request.user.is_authenticated:
        return err("Please log in first.", 401)
    if sv.wrong_account(request):
        return JsonResponse({"error": "You are signed in as a different account in another tab. "
                                       "The page will reload.", "code": "account_changed"}, status=409)
    return None


# ---------- Register step 1: name + Gmail -> email code ----------
@require_POST
def register_start(request):
    d = body(request)
    try:
        name = sv.clean_name(d.get("name"))
        email = sv.clean_email(d.get("email"))
    except ValueError as e:
        return err(str(e))

    ip = sv.client_ip(request)
    if not sv.allow(f"rs:ip:{ip}", 10, 3600) or not sv.allow(f"rs:em:{email}", 5, 3600):
        return err("Too many attempts. Please try again later.", 429)
    if User.objects.filter(email=email).exists():
        return err("This Gmail already has an account. Log in instead.", 409)

    now = timezone.now()
    with transaction.atomic():
        pend, _ = PendingRegistration.objects.select_for_update().get_or_create(
            email=email, defaults={"name": name})
        if pend.last_sent:
            wait = settings.OTP_RESEND_SECONDS - int((now - pend.last_sent).total_seconds())
            if wait > 0:
                return err(f"Please wait {wait} seconds before asking for a new code.", 429)
        code = sv.new_otp()
        pend.name = name
        pend.otp_hash = sv.hash_otp(email, code)
        pend.otp_expires = now + timedelta(seconds=settings.OTP_TTL_SECONDS)
        pend.attempts = 0
        pend.last_sent = now
        pend.token_hash, pend.token_expires = "", None
        pend.save()
        sv.send_email_otp_async(email, code)
    return JsonResponse({"ok": True})


# ---------- Register step 2: verify email code -> short-lived token ----------
@require_POST
def register_verify(request):
    d = body(request)
    email = str(d.get("email") or "").strip().lower()
    code = str(d.get("otp") or "").strip()
    bad = "Wrong or expired code. Check the code and try again."

    if not sv.allow(f"rv:ip:{sv.client_ip(request)}", 30, 3600):
        return err("Too many attempts. Please try again later.", 429)

    with transaction.atomic():
        pend = PendingRegistration.objects.select_for_update().filter(email=email).first()
        if not pend or not pend.otp_hash or not pend.otp_expires or pend.otp_expires < timezone.now():
            return err(bad)
        if pend.attempts >= settings.OTP_MAX_ATTEMPTS:
            return err("Too many wrong codes. Go back and ask for a new code.", 429)
        if not sv.check_otp(email, code, pend.otp_hash):
            pend.attempts += 1
            pend.save(update_fields=["attempts"])
            return err(bad)
        token, token_hash = sv.new_token()
        pend.otp_hash, pend.otp_expires = "", None  # one-time use
        pend.token_hash = token_hash
        pend.token_expires = timezone.now() + timedelta(seconds=settings.REG_TOKEN_TTL_SECONDS)
        pend.save()
    return JsonResponse({"token": token})


# ---------- Register step 3: password -> create account + log in (NOT subscribed) ----------
@require_POST
def register_complete(request):
    d = body(request)
    try:
        password = sv.clean_password(d.get("password"))
    except ValueError as e:
        return err(str(e))
    token = str(d.get("token") or "")
    if not token:
        return err("Your sign-up session expired. Please start again.")

    with transaction.atomic():
        pend = (PendingRegistration.objects.select_for_update()
                .filter(token_hash=sv.hash_token(token), token_expires__gt=timezone.now()).first())
        if not pend:
            return err("Your sign-up session expired. Please start again.")
        try:
            with transaction.atomic():
                user = User.objects.create_user(pend.email, password, name=pend.name)
        except IntegrityError:
            return err("This Gmail already has an account. Log in instead.", 409)
        pend.delete()
    login(request, user, backend=BACKEND)
    return JsonResponse({"user": user.as_dict()})


# ---------- Login (Gmail + password) ----------
@require_POST
def login_view(request):
    d = body(request)
    email = str(d.get("email") or "").strip().lower()
    password = d.get("password")
    ip = sv.client_ip(request)
    if not sv.allow(f"li:ip:{ip}", 30, 900) or not sv.allow(f"li:em:{email}", 8, 900):
        return err("Too many attempts. Please try again in a few minutes.", 429)
    if not isinstance(password, str) or not password:
        return err("Gmail or password is wrong.", 401)

    user = authenticate(request, username=email, password=password)
    if user is None:
        return err("Gmail or password is wrong.", 401)
    login(request, user)
    return JsonResponse({"user": user.as_dict()})


@require_POST
def logout_view(request):
    logout(request)
    return JsonResponse({"ok": True})


@require_GET
def me(request):
    if request.user.is_authenticated:
        return JsonResponse({"user": request.user.as_dict()})
    return JsonResponse({"user": None})

# Applink error codes that mean "our side or the network failed", not "the user typed a wrong code".
APPLINK_SYSTEM_CODES = {"CONFIG", "TRANSPORT", "BAD_RESPONSE", "BAD_PHONE"}


# ---------- Subscribe step 1: Banglalink number -> Applink texts an OTP ----------
@require_POST
def subscribe_start(request):
    bad = need_login(request)
    if bad:
        return bad
    user = request.user
    try:
        phone = sv.clean_phone(body(request).get("phone"))
    except ValueError as e:
        return err(str(e))
    if not sv.allow(f"ss:u:{user.pk}", 5, 3600):
        return err("Too many attempts. Please try again later.", 429)
    if User.objects.filter(phone=phone).exclude(pk=user.pk).exists():
        return err("This number is already used by another account.", 409)

    now = timezone.now()
    with transaction.atomic():
        pend, _ = PendingSubscription.objects.select_for_update().get_or_create(
            user=user, defaults={"phone": phone})
        if pend.last_sent:
            wait = settings.OTP_RESEND_SECONDS - int((now - pend.last_sent).total_seconds())
            if wait > 0:
                return err(f"Please wait {wait} seconds before asking for a new code.", 429)
        # Reserve the slot now so a double click cannot ask Applink twice.
        pend.phone = phone
        pend.reference_no = ""
        pend.otp_expires = None
        pend.attempts = 0
        pend.last_sent = now
        pend.save()

    try:
        reference_no = applink.otp_request(phone)
    except ApplinkError as e:
        log.warning("Applink OTP request failed (%s)", e.code)
        PendingSubscription.objects.filter(user=user).update(last_sent=None)  # let them retry
        if e.code == "BAD_PHONE":
            return err(str(e))
        return err("We could not send the code. Please try again.", 502)

    PendingSubscription.objects.filter(user=user).update(
        reference_no=reference_no,
        otp_expires=now + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    return JsonResponse({"ok": True})


# ---------- Subscribe step 2: Applink checks the OTP -> subscribed ----------
@require_POST
def subscribe_verify(request):
    bad = need_login(request)
    if bad:
        return bad
    user = request.user
    code = str(body(request).get("otp") or "").strip()
    wrong = "Wrong or expired code. Check the number and try again."

    with transaction.atomic():
        pend = PendingSubscription.objects.select_for_update().filter(user=user).first()
        if not pend or not pend.reference_no or not pend.otp_expires or pend.otp_expires < timezone.now():
            return err(wrong)
        if pend.attempts >= settings.OTP_MAX_ATTEMPTS:
            return err("Too many wrong codes. Go back and ask for a new code.", 429)
        try:
            status = applink.otp_verify(pend.reference_no, code)
        except ApplinkError as e:
            if e.code in APPLINK_SYSTEM_CODES:
                log.warning("Applink OTP verify could not run (%s)", e.code)
                return err("We could not check the code. Please try again.", 502)
            pend.attempts += 1
            pend.save(update_fields=["attempts"])
            return err(wrong)
        if not applink.is_registered(status):
            log.warning("Applink OTP verify returned status %r", status)
            return err("The subscription was not confirmed. Please try again.", 502)
        phone = pend.phone
        pend.delete()
        try:
            with transaction.atomic():
                sv.activate_subscription(user, phone)
                user.applink_id = getattr(status, "subscriber_id", "")
                user.save(update_fields=["applink_id"])
        except IntegrityError:
            # Applink already subscribed this number; undo it so nobody is charged for nothing.
            try:
                applink.unsubscribe(getattr(status, "subscriber_id", "") or phone)
            except ApplinkError:
                log.error("Could not undo the Applink subscription after a duplicate phone")
            return err("This number is already used by another account.", 409)
    return JsonResponse({"user": user.as_dict()})


# ---------- Unsubscribe: cancel at Applink FIRST, then clear our flag ----------
@require_POST
def unsubscribe(request):
    bad = need_login(request)
    if bad:
        return bad
    user = request.user
    if user.is_subscribed and user.phone:
        try:
            status = applink.unsubscribe(user.applink_id or user.phone)
        except ApplinkError as e:
            log.warning("Applink unsubscribe failed (%s)", e.code)
            if not (e.code == "E1951" and user.applink_id):
                return err("We could not cancel your subscription right now. Please try again.", 502)
            status = "UNREGISTERED"
        if applink.is_registered(status):
            log.warning("Applink unsubscribe returned status %r", status)
            return err("We could not cancel your subscription right now. Please try again.", 502)
    user.is_subscribed = False
    user.phone = None
    user.applink_id = ""
    user.save(update_fields=["is_subscribed", "phone", "applink_id"])
    return JsonResponse({"user": user.as_dict()})

# ---------- Saved data: GET returns it, PUT replaces it ----------
@require_http_methods(["GET", "PUT"])
def user_data(request):
    bad = need_login(request)
    if bad:
        return bad
    user = request.user
    if request.method == "PUT":
        if len(request.body) > MAX_DATA_BYTES:
            return err("Too much data.", 413)
        clean = {k: v for k, v in body(request).items() if k in DATA_KEYS}
        with transaction.atomic():
            UserData.objects.update_or_create(user=user, defaults={"data": clean})
            names = [x for x in clean.get("int", []) if isinstance(x, str)][:200]
            unis = list(University.objects.filter(short_name__in=names))
            InterestedUnit.objects.filter(user=user).exclude(university__in=unis).delete()
            for u in unis:
                InterestedUnit.objects.get_or_create(user=user, university=u)
            if "p" in clean:
                sv.sync_result(user, clean["p"])
        return JsonResponse({"ok": True})
    row = UserData.objects.filter(user=user).first()
    data = dict(row.data) if row else {}
    data["sub"] = user.is_subscribed       # the server is the source of truth for these two
    data["ph"] = user.phone or ""
    return JsonResponse({"data": data})