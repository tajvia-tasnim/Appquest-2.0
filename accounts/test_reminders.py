"""Bangla SMS deadline reminders for subscribed accounts.
Run:  python manage.py test accounts.test_reminders --noinput"""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from universities.models import University, Unit

from . import applink
from .applink import ApplinkError
from .management.commands.send_reminders import KINDS, sms_text
from .models import InterestedUnit, ReminderLog, User


def run(*args):
    out, err = StringIO(), StringIO()
    call_command("send_reminders", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@mock.patch("accounts.management.commands.send_reminders.time.sleep")
class ReminderTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.uni = self.make_uni("DU", 1, days=0)
        self.unit = Unit.objects.get(university=self.uni)
        self.prem = User.objects.create_user("p@gmail.com", "secret1", name="Pia",
                                             phone="01711111111", is_subscribed=True)
        self.free = User.objects.create_user("f@gmail.com", "secret1", name="Fay")
        for u in (self.prem, self.free):
            InterestedUnit.objects.create(user=u, university=self.uni)
        p = mock.patch.object(applink, "send_sms")
        self.send = p.start()
        self.addCleanup(p.stop)

    def make_uni(self, short, order, days=None, exam_days=None):
        uni = University.objects.create(short_name=short, full_name=short, display_order=order,
                                        status="active")
        Unit.objects.create(university=uni, name="Ka Unit", session_year=2026,
                            application_end=self.today + timedelta(days=days) if days is not None else None,
                            exam_date=self.today + timedelta(days=exam_days) if exam_days is not None else None)
        return uni

    def test_only_the_subscribed_account_gets_one_bangla_sms(self, _s):
        out, err = run()
        self.send.assert_called_once()
        phone, text = self.send.call_args[0]
        self.assertEqual(phone, "01711111111")
        self.assertIn("DU", text)
        self.assertIn("আজ DU-এ আবেদনের শেষ দিন", text)
        self.assertEqual(ReminderLog.objects.filter(user=self.prem).count(), 1)
        self.assertEqual(ReminderLog.objects.filter(user=self.free).count(), 0)
        self.assertIn("Sent 1", out)

    def test_running_twice_sends_once(self, _s):
        run()
        out, _ = run()
        self.assertEqual(self.send.call_count, 1)
        self.assertIn("Sent 0, already sent 1", out)

    def test_dry_run_sends_nothing_and_remembers_nothing(self, _s):
        out, _ = run("--dry-run")
        self.send.assert_not_called()
        self.assertEqual(ReminderLog.objects.count(), 0)
        self.assertIn("[dry run]", out)
        self.assertIn("Would send 1", out)
        self.assertNotIn("01711111111", out)          # the number is masked

    def test_application_reminder_goes_out_on_the_last_day_only(self, _s):
        for days, expected in ((0, True), (1, False), (2, False), (-1, False), (7, False)):
            self.send.reset_mock()
            ReminderLog.objects.all().delete()
            Unit.objects.filter(pk=self.unit.pk).update(application_end=self.today + timedelta(days=days))
            run()
            self.assertEqual(self.send.called, expected, days)

    def test_exam_reminder_goes_out_the_day_before(self, _s):
        Unit.objects.filter(pk=self.unit.pk).update(application_end=None,
                                                    exam_date=self.today + timedelta(days=1))
        run()
        self.send.assert_called_once()
        self.assertIn("Reminder! আগামীকাল DU-এর ভর্তি পরীক্ষা", self.send.call_args[0][1])
        self.send.reset_mock()
        Unit.objects.filter(pk=self.unit.pk).update(exam_date=self.today + timedelta(days=2))
        ReminderLog.objects.all().delete()
        run()
        self.send.assert_not_called()

    def test_two_kinds_the_same_morning_give_two_sms(self, _s):
        other = self.make_uni("BUET", 2, exam_days=1)
        InterestedUnit.objects.create(user=self.prem, university=other)
        run()
        self.assertEqual(self.send.call_count, 2)
        texts = " | ".join(c[0][1] for c in self.send.call_args_list)
        self.assertIn("আবেদনের শেষ দিন", texts)
        self.assertIn("ভর্তি পরীক্ষা", texts)
        run()
        self.assertEqual(self.send.call_count, 2)       # nothing more on a second run

    def test_two_universities_of_one_kind_give_one_sms(self, _s):
        other = self.make_uni("BUET", 2, days=0)
        InterestedUnit.objects.create(user=self.prem, university=other)
        run()
        self.send.assert_called_once()
        self.assertIn("২টি", self.send.call_args[0][1])
        self.assertEqual(ReminderLog.objects.filter(user=self.prem).count(), 2)

    def test_result_reminder_is_skipped_until_the_column_exists(self, _s):
        out, _ = run()
        self.assertIn("Skipping 'result'", out)

    def test_only_universities_the_user_pressed_interested_on(self, _s):
        InterestedUnit.objects.filter(user=self.prem).delete()
        run()
        self.send.assert_not_called()

    def test_account_that_unsubscribed_gets_nothing(self, _s):
        self.prem.is_subscribed = False
        self.prem.save()
        run()
        self.send.assert_not_called()

    def test_failed_sms_is_tried_again_next_run(self, _s):
        self.send.side_effect = ApplinkError("down", "TRANSPORT")
        out, err = run()
        self.assertEqual(ReminderLog.objects.count(), 0)
        self.assertIn("Sent 0, already sent 0, failed 1", out)
        self.assertIn("TRANSPORT", err)
        self.send.side_effect = None
        run()
        self.assertEqual(ReminderLog.objects.filter(user=self.prem).count(), 1)

    def test_stops_after_three_failures_in_a_row(self, _s):
        for i in range(4):
            u = User.objects.create_user(f"u{i}@gmail.com", "secret1", name="U",
                                         phone=f"0172000000{i}", is_subscribed=True)
            InterestedUnit.objects.create(user=u, university=self.uni)
        self.send.side_effect = ApplinkError("x", "E1303")
        with self.assertRaises(CommandError):
            run()
        self.assertEqual(self.send.call_count, 3)

    def test_today_option_pretends_another_date(self, _s):
        Unit.objects.filter(pk=self.unit.pk).update(application_end=self.today + timedelta(days=10))
        run()
        self.send.assert_not_called()
        run("--today", (self.today + timedelta(days=10)).isoformat())
        self.send.assert_called_once()

    def test_every_text_fits_in_one_bangla_sms(self, _s):
        for kind in KINDS:
            for names in (["CUET"], ["CUET", "BUET", "RU"]):
                self.assertLessEqual(len(sms_text(kind, names)), 70, (kind["name"], names))
