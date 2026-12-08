from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import PendingRegistration


class Command(BaseCommand):
    help = "Delete unfinished sign-ups older than 1 day. Run daily from cron."

    def handle(self, *args, **opts):
        n, _ = PendingRegistration.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()
        self.stdout.write(f"Deleted {n} pending registrations")
