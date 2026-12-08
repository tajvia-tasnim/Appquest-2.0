from django.core.management.base import BaseCommand

from accounts import services as sv
from accounts.models import UserData


class Command(BaseCommand):
    help = "Copy the results and subject marks already saved in user_data into user_results and user_subject_marks."

    def handle(self, *args, **opts):
        copied = skipped = 0
        for row in UserData.objects.select_related("user").iterator():
            p = row.data.get("p") if isinstance(row.data, dict) else None
            if p is None or sv.parse_result(p) is None:
                skipped += 1
                continue
            sv.sync_result(row.user, p)
            copied += 1
        self.stdout.write(f"Copied {copied} result(s), skipped {skipped} account(s) with no valid result")