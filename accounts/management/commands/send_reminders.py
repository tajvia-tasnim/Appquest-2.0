"""Send the deadline reminder SMS to subscribed users. Run once a day, in the morning (about 9 am).

    python manage.py send_reminders --dry-run      show what would be sent, send nothing
    python manage.py send_reminders                send for real
    python manage.py send_reminders --dry-run --today 2026-12-09     pretend today is that date

Reminder kinds (edit the KINDS list below to change wording or timing):
    application  morning of the last day to apply          (unit.application_end, 0 days before)
    exam         the morning before the admission test     (unit.exam_date, 1 day before)
    result       the day results are published             (unit.result_date) -- NOT ACTIVE YET:
                 it switches on by itself once Unit has a `result_date` column.

Who gets an SMS: subscribers who pressed Interested on a university that has such a date matching
today. Per kind a person gets ONE SMS, even if several of their universities match, and is never
reminded twice for the same unit and date. Bangla SMS: keep every text at 70 characters or less.
"""
import time
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts import applink
from accounts.applink import ApplinkError
from accounts.models import InterestedUnit, ReminderLog
from universities.models import Unit

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
MAX_FAILS_IN_A_ROW = 3
PAUSE_SECONDS = 0.25   # Applink allows about 5 SMS per second; this keeps us well under it

# `days` = how many days before the date the SMS goes out. It also tells the kinds apart in
# ReminderLog (user + unit + date + days_before), so every kind MUST use a different `days` value.
KINDS = [
    dict(name="application", field="application_end", days=0,
         one=lambda n: f"আজ {n}-এ আবেদনের শেষ দিন। এখনো আবেদন না করে থাকলে এখনই আবেদন করুন।",
         many=lambda c: f"আজ {c}টি বিশ্ববিদ্যালয়ে আবেদনের শেষ দিন। অ্যাপে দেখুন।"),
    dict(name="exam", field="exam_date", days=1,
         one=lambda n: f"Reminder! আগামীকাল {n}-এর ভর্তি পরীক্ষা।",
         many=lambda c: f"Reminder! আগামীকাল {c}টি বিশ্ববিদ্যালয়ের ভর্তি পরীক্ষা।"),
    # Provisional wording; final edit later. Stays off until Unit gets a result_date column.
    dict(name="result", field="result_date", days=2,
         one=lambda n: f"{n} ভর্তি পরীক্ষার ফল প্রকাশিত! অ্যাপে দেখুন।",
         many=lambda c: f"{c}টি বিশ্ববিদ্যালয়ের ফল প্রকাশিত! অ্যাপে দেখুন।"),
]
assert len({k["days"] for k in KINDS}) == len(KINDS), "each reminder kind needs its own `days`"


def sms_text(kind, short_names):
    """One university -> its name. Several -> a count (in Bangla digits)."""
    if len(short_names) == 1:
        return kind["one"](short_names[0])
    return kind["many"](str(len(short_names)).translate(BN_DIGITS))


class Command(BaseCommand):
    help = "Send Bangla SMS reminders: application closing, admission test, results (run once a day)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="show the messages, send nothing")
        parser.add_argument("--today", help="pretend today is this date (YYYY-MM-DD)")

    def handle(self, *args, **opts):
        self.dry = opts["dry_run"]
        today = date.fromisoformat(opts["today"]) if opts["today"] else timezone.localdate()
        self.sent = self.skipped = self.failed = self.in_a_row = 0
        for kind in KINDS:
            if not hasattr(Unit, kind["field"]):
                self.stdout.write(f"Skipping '{kind['name']}': Unit has no {kind['field']} column yet.")
                continue
            self.run_kind(kind, today + timedelta(days=kind["days"]))
        self.stdout.write(f"{'Would send' if self.dry else 'Sent'} {self.sent}, "
                          f"already sent {self.skipped}, failed {self.failed}")

    def run_kind(self, kind, date_wanted):
        units = Unit.objects.filter(**{kind["field"]: date_wanted})
        by_uni = {}
        for unit in units:
            by_uni.setdefault(unit.university_id, []).append(unit)
        self.stdout.write(f"{kind['name']} on {date_wanted}: {len(by_uni)} universities.")
        if not by_uni:
            return
        rows = (InterestedUnit.objects
                .filter(university_id__in=by_uni, user__is_subscribed=True, user__is_active=True)
                .exclude(user__phone__isnull=True).exclude(user__phone="")
                .select_related("user", "university")
                .order_by("user_id", "university__display_order"))
        per_user = {}
        for r in rows:
            per_user.setdefault(r.user, []).append(r.university)

        for user, unis in per_user.items():
            pending = []        # (university, ReminderLog keys of its units still to send)
            for uni in unis:
                keys = [dict(user=user, unit_id=u.id, deadline=date_wanted, days_before=kind["days"])
                        for u in by_uni[uni.id]]
                keys = [k for k in keys if not ReminderLog.objects.filter(**k).exists()]
                if keys:
                    pending.append((uni, keys))
            if not pending:
                self.skipped += 1
                continue

            if self.dry:
                text = sms_text(kind, [u.short_name for u, _ in pending])
                self.stdout.write(f"[dry run] {applink.mask(user.phone)}: {text}")
                self.sent += 1
                continue

            claimed = []        # claim first so a second run can never double-send
            for uni, keys in pending:
                for k in keys:
                    log, created = ReminderLog.objects.get_or_create(**k)
                    if created:
                        claimed.append((log, uni))
            if not claimed:
                self.skipped += 1
                continue
            names, seen = [], set()
            for _, uni in claimed:
                if uni.id not in seen:
                    seen.add(uni.id)
                    names.append(uni.short_name)
            try:
                applink.send_sms(user.phone, sms_text(kind, names))
            except ApplinkError as e:
                for log, _ in claimed:      # give the claim back so the next run tries again
                    log.delete()
                self.failed += 1
                self.in_a_row += 1
                self.stderr.write(f"Could not send to {applink.mask(user.phone)}: {e.code}")
                if self.in_a_row >= MAX_FAILS_IN_A_ROW:
                    raise CommandError(
                        f"Stopped: {MAX_FAILS_IN_A_ROW} failures in a row (last code {e.code}). "
                        "Check the Applink settings, the allowed IP and the numbers.")
                continue
            self.in_a_row = 0
            self.sent += 1
            time.sleep(PAUSE_SECONDS)
