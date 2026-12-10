"""Applink client: the ONLY file in QueStudy that talks to Applink.

Everything else (views, reminder job) calls the functions at the bottom of this file:
    otp_request(phone)            -> reference number (Applink texts the OTP to the phone)
    otp_verify(reference, otp)    -> subscription status text, e.g. "REGISTERED"
    unsubscribe(phone)            -> subscription status text, e.g. "UNREGISTERED"
    send_sms(phone, text)         -> None (raises ApplinkError if Applink refuses)

Rules this file enforces so nobody has to remember them:
  * The app ID and API key come from settings (.env) only. They are never logged or hard-coded.
  * sourceAddress is NEVER sent in an SMS (the default sender "QueStudy" is set in the portal).
  * Phone numbers are turned into Applink's format (tel:8801XXXXXXXXX) in ONE place: tel().
  * HTTP 200 does not mean success. We always read statusCode: "S1000" is success.
  * We never log the password, the OTP or the reference number, and phone numbers are masked.

APPLINK_MODE=console (only allowed while DEBUG=1) fakes Applink on your laptop, because the
real Applink only answers from the IP address registered in the portal.
"""
import json
import logging
import re
import urllib.error
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)

OK = "S1000"
PHONE_RE = re.compile(r"^01\d{9}$")


class ApplinkError(Exception):
    """Applink refused, or we could not reach it. `code` is Applink's statusCode when it has one;
    otherwise one of: CONFIG, TRANSPORT, BAD_RESPONSE, BAD_PHONE."""

    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code


# ---------- small helpers ----------
def normalize_phone(phone):
    """'01712345678' or '8801712345678' or '+8801712345678' -> '01712345678'."""
    p = re.sub(r"[\s\-]", "", str(phone or ""))
    if p.startswith("+"):
        p = p[1:]
    if p.startswith("880") and len(p) == 13:
        p = p[2:]
    if not PHONE_RE.match(p):
        raise ApplinkError("Phone number must be 11 digits starting with 01.", "BAD_PHONE")
    return p


def tel(phone):
    """The one place that builds Applink's address format: 01712345678 -> tel:8801712345678."""
    return "tel:88" + normalize_phone(phone)


def address(who):
    """Applink's masked subscriber ID is used as it is; a plain phone number is converted."""
    return who if str(who).startswith("tel:") else tel(who)


class Status(str):
    """The status text, plus the subscriber ID Applink returned at verification."""
    subscriber_id = ""


def mask(phone):
    """For logs only: 01712345678 -> 017******78."""
    p = str(phone or "")
    return p[:3] + "*" * max(len(p) - 5, 0) + p[-2:] if len(p) >= 5 else "***"


def is_registered(status):
    """Applink writes statuses with a trailing dot ("UNREGISTERED."), so compare by prefix."""
    return str(status or "").strip().upper().startswith("REGISTERED")


def _mode():
    mode = getattr(settings, "APPLINK_MODE", "console")
    if mode == "live":
        return mode
    if mode == "console":
        if not settings.DEBUG:
            raise ApplinkError("APPLINK_MODE=console is only allowed when DEBUG=1. "
                               "Set APPLINK_MODE=live on the server.", "CONFIG")
        return mode
    raise ApplinkError(f"Unknown APPLINK_MODE {mode!r} (use 'live' or 'console').", "CONFIG")


def _url(setting_name):
    url = getattr(settings, setting_name, "")
    if not url:
        raise ApplinkError(f"{setting_name} is not set.", "CONFIG")
    return url


def _post(url, payload):
    """POST one JSON body to Applink and return the parsed reply. The app ID and API key are
    added here, so no other code ever touches them."""
    app_id = getattr(settings, "APPLINK_APP_ID", "")
    password = getattr(settings, "APPLINK_PASSWORD", "")
    if not app_id or not password:
        raise ApplinkError("APPLINK_APP_ID and APPLINK_PASSWORD must be set in .env.", "CONFIG")

    body = {"applicationId": app_id, "password": password, **payload}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json;charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=getattr(settings, "APPLINK_TIMEOUT", 15)) as r:
            raw = r.read().decode("utf-8")
    except Exception as e:  # network error, timeout, HTTP error, TLS error
        raise ApplinkError(f"Could not reach Applink: {type(e).__name__}", "TRANSPORT") from e
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise ApplinkError("Applink sent a reply we could not read.", "BAD_RESPONSE") from e
    if not isinstance(data, dict):
        raise ApplinkError("Applink sent an unexpected reply.", "BAD_RESPONSE")
    return data


def _expect_ok(resp, what):
    code = str(resp.get("statusCode", ""))
    if code != OK:
        log.warning("Applink %s failed: %s %s", what, code, resp.get("statusDetail", ""))
        raise ApplinkError(f"{what} failed ({code}): {resp.get('statusDetail', '')}", code)


# ---------- the four things QueStudy needs ----------
def otp_request(phone):
    """Ask Applink to text an OTP to this Banglalink number. Returns the reference number you must
    keep and send back to otp_verify(). (Save it in the database; do not log it.)"""
    p = normalize_phone(phone)
    if _mode() == "console":
        code = getattr(settings, "DEV_FIXED_OTP", "") or "123456"
        print(f"\n[Applink console] OTP for {p}: type {code}\n", flush=True)
        return "console-ref"
    resp = _post(_url("APPLINK_OTP_REQUEST_URL"), {"subscriberId": tel(p)})
    _expect_ok(resp, "OTP request")
    ref = str(resp.get("referenceNo", "") or "")
    if not ref:
        raise ApplinkError("Applink did not return a reference number.", "BAD_RESPONSE")
    log.info("Applink OTP requested for %s", mask(p))
    return ref


def otp_verify(reference_no, otp):
    """Check the OTP the user typed. Returns the subscription status text. Raises ApplinkError when
    the code is wrong/expired or Applink is unreachable (read .code to tell them apart)."""
    if _mode() == "console":
        dev = getattr(settings, "DEV_FIXED_OTP", "") or "123456"
        if str(otp) != dev:
            raise ApplinkError("Wrong code (console mode).", "CONSOLE_BAD_OTP")
        return "REGISTERED"
    resp = _post(_url("APPLINK_OTP_VERIFY_URL"),
                 {"referenceNo": str(reference_no), "otp": str(otp)})
    _expect_ok(resp, "OTP verify")
    status = Status(resp.get("subscriptionStatus", ""))
    status.subscriber_id = str(resp.get("subscriberId", "") or "")
    return status


def unsubscribe(phone):
    """Cancel the daily subscription at Applink. Do this BEFORE clearing the flag in our database,
    otherwise the user keeps being charged while the app says 'unsubscribed'."""
    p = address(phone)
    if _mode() == "console":
        print(f"\n[Applink console] UNSUBSCRIBE {p}\n", flush=True)
        return "UNREGISTERED"
    resp = _post(_url("APPLINK_SUBSCRIPTION_URL"), {"version": "1.0", "subscriberId": p, "action": "0"})
    _expect_ok(resp, "Unsubscribe")
    log.info("Applink unsubscribed %s", mask(p))
    return str(resp.get("subscriptionStatus", ""))


def send_sms(phone, text):
    """Send one SMS to one subscriber. NEVER add sourceAddress here (see the top of this file)."""
    p = address(phone)
    text = str(text or "").strip()
    if not text:
        raise ApplinkError("SMS text is empty.", "BAD_RESPONSE")
    if _mode() == "console":
        print(f"\n[Applink console] SMS -> {p}: {text}\n", flush=True)
        return
    resp = _post(_url("APPLINK_SMS_SEND_URL"),
                 {"version": "1.0", "message": text, "destinationAddresses": [p]})
    _expect_ok(resp, "SMS send")
    # The top-level code can be S1000 while one destination still failed, so check each one.
    for d in resp.get("destinationResponses") or []:
        if isinstance(d, dict) and str(d.get("statusCode", OK)) != OK:
            code = str(d.get("statusCode"))
            log.warning("Applink SMS to %s failed: %s", mask(p), code)
            raise ApplinkError(f"SMS to {mask(p)} failed ({code}).", code)
    log.info("Applink SMS sent to %s", mask(p))
