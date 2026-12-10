"""Tests for accounts/applink.py. No network and no database: Applink's reply is faked.
Run:  python manage.py test accounts.test_applink"""
from unittest import mock

from django.test import SimpleTestCase, override_settings

from accounts import applink
from accounts.applink import ApplinkError

LIVE = dict(APPLINK_MODE="live", APPLINK_APP_ID="APP_TEST", APPLINK_PASSWORD="secret-key", DEBUG=False)


def fake(resp):
    return mock.patch("accounts.applink._post", return_value=resp)


class PhoneFormat(SimpleTestCase):
    def test_tel(self):
        self.assertEqual(applink.tel("01712345678"), "tel:8801712345678")
        self.assertEqual(applink.tel("8801712345678"), "tel:8801712345678")
        self.assertEqual(applink.tel("+8801712345678"), "tel:8801712345678")

    def test_bad_phone(self):
        for bad in ("", "1712345678", "0171234567", "abc"):
            with self.assertRaises(ApplinkError):
                applink.tel(bad)

    def test_registered_prefix(self):
        self.assertTrue(applink.is_registered("REGISTERED."))
        self.assertFalse(applink.is_registered("UNREGISTERED."))
        self.assertFalse(applink.is_registered(""))


@override_settings(**LIVE)
class Sms(SimpleTestCase):
    def test_never_sends_source_address(self):
        with fake({"statusCode": "S1000"}) as m:
            applink.send_sms("01712345678", "Hello")
        payload = m.call_args[0][1]
        self.assertNotIn("sourceAddress", payload)
        self.assertEqual(payload["destinationAddresses"], ["tel:8801712345678"])
        self.assertEqual(payload["version"], "1.0")

    def test_failure_code_raises(self):
        with fake({"statusCode": "E1325", "statusDetail": "bad"}):
            with self.assertRaises(ApplinkError) as c:
                applink.send_sms("01712345678", "Hello")
        self.assertEqual(c.exception.code, "E1325")

    def test_partial_failure_raises(self):
        resp = {"statusCode": "S1000", "destinationResponses": [{"statusCode": "E1343"}]}
        with fake(resp):
            with self.assertRaises(ApplinkError):
                applink.send_sms("01712345678", "Hello")

    def test_empty_text(self):
        with self.assertRaises(ApplinkError):
            applink.send_sms("01712345678", "  ")


@override_settings(**LIVE)
class OtpAndSubscription(SimpleTestCase):
    def test_otp_request_returns_reference(self):
        with fake({"statusCode": "S1000", "referenceNo": "12345"}) as m:
            self.assertEqual(applink.otp_request("01712345678"), "12345")
        self.assertEqual(m.call_args[0][1], {"subscriberId": "tel:8801712345678"})

    def test_otp_request_without_reference(self):
        with fake({"statusCode": "S1000"}):
            with self.assertRaises(ApplinkError):
                applink.otp_request("01712345678")

    def test_otp_verify_ok(self):
        with fake({"statusCode": "S1000", "subscriptionStatus": "REGISTERED."}) as m:
            status = applink.otp_verify("12345", "654321")
        self.assertTrue(applink.is_registered(status))
        self.assertEqual(m.call_args[0][1], {"referenceNo": "12345", "otp": "654321"})

    def test_otp_verify_wrong_code(self):
        with fake({"statusCode": "E1850", "statusDetail": "wrong"}):
            with self.assertRaises(ApplinkError) as c:
                applink.otp_verify("12345", "000000")
        self.assertEqual(c.exception.code, "E1850")

    def test_unsubscribe_sends_action_zero(self):
        with fake({"statusCode": "S1000", "subscriptionStatus": "UNREGISTERED."}) as m:
            status = applink.unsubscribe("01712345678")
        self.assertFalse(applink.is_registered(status))
        self.assertEqual(m.call_args[0][1], {"version": "1.0", "subscriberId": "tel:8801712345678", "action": "0"})


class Config(SimpleTestCase):
    @override_settings(APPLINK_MODE="live", APPLINK_APP_ID="", APPLINK_PASSWORD="")
    def test_missing_credentials(self):
        with self.assertRaises(ApplinkError) as c:
            applink.send_sms("01712345678", "Hi")
        self.assertEqual(c.exception.code, "CONFIG")

    @override_settings(APPLINK_MODE="console", DEBUG=False)
    def test_console_refused_in_production(self):
        with self.assertRaises(ApplinkError) as c:
            applink.send_sms("01712345678", "Hi")
        self.assertEqual(c.exception.code, "CONFIG")

    @override_settings(APPLINK_MODE="console", DEBUG=True, DEV_FIXED_OTP="123456")
    def test_console_flow(self):
        with mock.patch("builtins.print"):
            ref = applink.otp_request("01712345678")
            self.assertTrue(applink.is_registered(applink.otp_verify(ref, "123456")))
            with self.assertRaises(ApplinkError):
                applink.otp_verify(ref, "999999")

    @override_settings(**LIVE)
    def test_credentials_added_but_not_logged(self):
        sent = {}

        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return b'{"statusCode":"S1000"}'

        def grab(req, timeout):
            sent["body"] = req.data.decode()
            return R()

        with mock.patch("urllib.request.urlopen", side_effect=grab):
            with self.assertLogs("accounts.applink", level="INFO") as logs:
                applink.send_sms("01712345678", "Hi")
        self.assertIn('"applicationId": "APP_TEST"', sent["body"])
        self.assertIn('"password": "secret-key"', sent["body"])
        self.assertNotIn("secret-key", "\n".join(logs.output))
        self.assertNotIn("01712345678", "\n".join(logs.output))

    @override_settings(**LIVE)
    def test_network_error_becomes_applink_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("boom")):
            with self.assertRaises(ApplinkError) as c:
                applink.send_sms("01712345678", "Hi")
        self.assertEqual(c.exception.code, "TRANSPORT")
