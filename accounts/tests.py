"""Sign-up, login, Applink subscribe and unsubscribe. Applink and email are faked: nothing is sent.
Run:  python manage.py test accounts.tests --noinput"""
import re
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase

from .applink import ApplinkError
from .models import PendingSubscription, User


class AuthFlowTests(TestCase):
    """Gmail sign-up with an email code, then login with Gmail + password."""

    def setUp(self):
        cache.clear()
        self.c = Client(enforce_csrf_checks=False)
        self.codes = []
        p = mock.patch("accounts.services.send_email_otp_async",
                       side_effect=lambda email, code: self.codes.append(code))
        p.start()
        self.addCleanup(p.stop)

    def post(self, path, data, client=None):
        return (client or self.c).post(f"/api/auth/{path}/", data, content_type="application/json")

    def register(self, email="a@gmail.com", pw="secret1"):
        r = self.post("register/start", {"name": "Ana", "email": email})
        self.assertEqual(r.status_code, 200, r.content)
        r = self.post("register/verify", {"email": email, "otp": self.codes[-1]})
        self.assertEqual(r.status_code, 200, r.content)
        return self.post("register/complete", {"token": r.json()["token"], "password": pw})

    def test_full_register_then_login(self):
        r = self.register()
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["user"]["subscribed"])          # signing up does not subscribe
        u = User.objects.get(email="a@gmail.com")
        self.assertNotEqual(u.password, "secret1")                # stored hashed
        self.assertEqual(self.c.get("/api/auth/me/").json()["user"]["email"], "a@gmail.com")
        self.post("logout", {})
        self.assertIsNone(self.c.get("/api/auth/me/").json()["user"])
        ok = self.post("login", {"email": "a@gmail.com", "password": "secret1"})
        self.assertEqual(ok.status_code, 200)

    def test_bad_login(self):
        self.register()
        r = self.post("login", {"email": "a@gmail.com", "password": "nope"}, Client())
        self.assertEqual(r.status_code, 401)

    def test_wrong_code_locks_after_the_limit(self):
        self.post("register/start", {"name": "Ana", "email": "a@gmail.com"})
        for _ in range(settings.OTP_MAX_ATTEMPTS):
            r = self.post("register/verify", {"email": "a@gmail.com", "otp": "000000"})
            self.assertEqual(r.status_code, 400)
        r = self.post("register/verify", {"email": "a@gmail.com", "otp": self.codes[-1]})
        self.assertEqual(r.status_code, 429)

    def test_duplicate_email_and_validation(self):
        self.register()
        r = self.post("register/start", {"name": "B", "email": "a@gmail.com"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.post("register/start", {"name": "", "email": "x"}).status_code, 400)

    def test_resend_cooldown(self):
        d = {"name": "Ana", "email": "a@gmail.com"}
        self.assertEqual(self.post("register/start", d).status_code, 200)
        self.assertEqual(self.post("register/start", d).status_code, 429)

    def test_short_password_and_bad_token(self):
        self.assertEqual(self.post("register/complete", {"token": "x", "password": "123456"}).status_code, 400)
        self.assertEqual(self.post("register/complete", {"token": "x", "password": "123"}).status_code, 400)


class SubscriptionTests(TestCase):
    """Banglalink number -> Applink OTP -> subscribed; and cancelling. Applink is faked."""

    PHONE = "01912345678"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("s@gmail.com", "secret1", name="Sam")
        self.c = Client()
        self.c.force_login(self.user)
        for name, kw in (("otp_request", dict(return_value="ref-1")),
                         ("otp_verify", dict(return_value="REGISTERED.")),
                         ("unsubscribe", dict(return_value="UNREGISTERED."))):
            p = mock.patch(f"accounts.applink.{name}", **kw)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)

    def post(self, path, data=None, client=None):
        return (client or self.c).post(f"/api/auth/{path}/", data or {}, content_type="application/json")

    def subscribe(self):
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 200)
        return self.post("subscribe/verify", {"otp": "123456"})

    def test_everything_needs_login(self):
        anon = Client()
        for path in ("subscribe/start", "subscribe/verify", "unsubscribe"):
            self.assertEqual(self.post(path, {}, anon).status_code, 401, path)

    def test_subscribe_with_applink_otp(self):
        r = self.subscribe()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["user"]["subscribed"])
        self.otp_request.assert_called_once_with(self.PHONE)
        self.otp_verify.assert_called_once_with("ref-1", "123456")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_subscribed)
        self.assertEqual(self.user.phone, self.PHONE)
        self.assertFalse(PendingSubscription.objects.filter(user=self.user).exists())

    def test_wrong_code_does_not_subscribe(self):
        self.post("subscribe/start", {"phone": self.PHONE})
        self.otp_verify.side_effect = ApplinkError("wrong", "E1850")
        r = self.post("subscribe/verify", {"otp": "000000"})
        self.assertEqual(r.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_subscribed)

    def test_applink_down_is_a_server_error_not_a_wrong_code(self):
        self.post("subscribe/start", {"phone": self.PHONE})
        self.otp_verify.side_effect = ApplinkError("down", "TRANSPORT")
        self.assertEqual(self.post("subscribe/verify", {"otp": "123456"}).status_code, 502)
        self.assertEqual(PendingSubscription.objects.get(user=self.user).attempts, 0)

    def test_code_request_failure_lets_the_user_retry_at_once(self):
        self.otp_request.side_effect = ApplinkError("down", "E1303")
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 502)
        self.otp_request.side_effect = None
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 200)

    def test_resend_cooldown(self):
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 200)
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 429)

    def test_number_used_by_another_account(self):
        User.objects.create_user("o@gmail.com", "secret1", name="Oz", phone=self.PHONE,
                                 is_subscribed=True)
        self.assertEqual(self.post("subscribe/start", {"phone": self.PHONE}).status_code, 409)

    def test_bad_phone_is_rejected(self):
        self.assertEqual(self.post("subscribe/start", {"phone": "123"}).status_code, 400)
        self.otp_request.assert_not_called()

    def test_unsubscribe_cancels_at_applink_then_clears_the_flag(self):
        self.subscribe()
        r = self.post("unsubscribe")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["user"]["subscribed"])
        self.unsubscribe.assert_called_once_with(self.PHONE)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_subscribed)
        self.assertIsNone(self.user.phone)

    def test_unsubscribe_failure_keeps_the_subscription(self):
        self.subscribe()
        self.unsubscribe.side_effect = ApplinkError("down", "TRANSPORT")
        self.assertEqual(self.post("unsubscribe").status_code, 502)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_subscribed)

    def test_unsubscribe_when_not_subscribed_calls_nothing(self):
        self.assertEqual(self.post("unsubscribe").status_code, 200)
        self.unsubscribe.assert_not_called()
