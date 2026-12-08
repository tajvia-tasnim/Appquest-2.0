"""python manage.py test accounts.test_email_check  (nothing is really sent)"""
import smtplib
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings


def run(to="me@gmail.com"):
    out = StringIO()
    call_command("send_test_email", to, stdout=out)
    return out.getvalue()


class SendTestEmail(SimpleTestCase):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_sends_one_email(self):
        run()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["me@gmail.com"])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_console_backend_is_explained(self):
        with mock.patch("sys.stdout", new=StringIO()):
            out = run()
        self.assertIn("nothing is really sent", out)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                       EMAIL_HOST_USER="app@gmail.com", EMAIL_HOST_PASSWORD="topsecret")
    def test_password_is_never_printed_and_bad_login_is_explained(self):
        with mock.patch("accounts.management.commands.send_test_email.send_mail",
                        side_effect=smtplib.SMTPAuthenticationError(535, b"bad")):
            out = StringIO()
            with self.assertRaises(CommandError) as c:
                call_command("send_test_email", "me@gmail.com", stdout=out)
        self.assertIn("APP PASSWORD", str(c.exception))
        self.assertNotIn("topsecret", out.getvalue() + str(c.exception))
        self.assertIn("password set: yes", out.getvalue())

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_network_problem_is_explained(self):
        with mock.patch("accounts.management.commands.send_test_email.send_mail",
                        side_effect=OSError("down")):
            with self.assertRaises(CommandError) as c:
                run()
        self.assertIn("block port", str(c.exception))
