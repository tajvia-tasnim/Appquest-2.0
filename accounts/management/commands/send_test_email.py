"""Check the email settings without going through sign-up:

    python manage.py send_test_email yourname@gmail.com

It prints which email backend is active, sends one test email, and explains the usual failures.
It never prints the password.
"""
import smtplib

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send one test email with the current .env email settings."

    def add_arguments(self, parser):
        parser.add_argument("to", help="an address you can read, e.g. your own Gmail")

    def handle(self, *args, **opts):
        backend = settings.EMAIL_BACKEND
        self.stdout.write(f"Email backend: {backend}")
        if "smtp" in backend:
            self.stdout.write(f"Server: {settings.EMAIL_HOST}:{settings.EMAIL_PORT}  "
                              f"login: {settings.EMAIL_HOST_USER or '(not set)'}  "
                              f"password set: {'yes' if settings.EMAIL_HOST_PASSWORD else 'NO'}")
            self.stdout.write(f"From address: {settings.DEFAULT_FROM_EMAIL}")
        elif "console" in backend:
            self.stdout.write(self.style.WARNING(
                "Console backend: emails are only PRINTED below, nothing is really sent. For real "
                "Gmail set EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend in .env."))
        try:
            send_mail("QueStudy test email",
                      "If you can read this, QueStudy can send email.",
                      settings.DEFAULT_FROM_EMAIL, [opts["to"]],
                      connection=get_connection(timeout=15), fail_silently=False)
        except smtplib.SMTPAuthenticationError:
            raise CommandError("Gmail refused the login. Use a 16-letter APP PASSWORD (2-step "
                               "verification must be on), not the normal Gmail password, and check "
                               "EMAIL_HOST_USER is the same account.")
        except (smtplib.SMTPException, OSError) as e:
            raise CommandError(f"Could not send ({type(e).__name__}). Check the internet, "
                               f"EMAIL_HOST/EMAIL_PORT, and that the server does not block port "
                               f"{settings.EMAIL_PORT}.")
        self.stdout.write(self.style.SUCCESS(f"Sent to {opts['to']}. Check the inbox (and spam)."))
