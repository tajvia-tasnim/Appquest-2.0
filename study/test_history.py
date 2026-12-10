"""Free and premium study history. Run:  python manage.py test study.test_history --noinput"""
from datetime import timedelta

from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User

from .models import StudySession


class HistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("t@gmail.com", "secret1", name="Tia")
        self.c = Client()
        self.c.force_login(self.user)

    def make(self, user, subject, seconds, days_ago):
        t = timezone.now() - timedelta(days=days_ago)
        return StudySession.objects.create(
            user=user, subject=subject, started_at=t, started_on=timezone.localdate(t),
            last_heartbeat=t, ended_at=t, seconds=seconds, counting=False)

    def subscribe(self):
        self.user.is_subscribed = True
        self.user.save()

    def test_premium_gets_last_7_days_with_time_only(self):
        self.subscribe()
        other = User.objects.create_user("o@gmail.com", "secret1", name="Oz")
        self.make(self.user, "Physics", 600, 0)
        self.make(self.user, "Math", 300, 6)
        self.make(self.user, "TooOld", 900, 7)
        self.make(self.user, "NoTime", 0, 0)
        self.make(other, "Someone else", 500, 0)
        r = self.c.get("/api/study/history/")
        self.assertEqual(r.status_code, 200, r.content)
        rows = r.json()["sessions"]
        self.assertEqual([(x["n"], x["sec"]) for x in rows], [("Math", 300), ("Physics", 600)])
        self.assertEqual(rows[1]["day"], timezone.localdate().isoformat())

    def test_free_account_gets_today_only(self):
        self.make(self.user, "Physics", 600, 0)
        self.make(self.user, "Math", 300, 2)
        rows = self.c.get("/api/study/history/").json()["sessions"]
        self.assertEqual([(x["n"], x["sec"]) for x in rows], [("Physics", 600)])

    def test_free_summary_is_today_without_the_weekly_chart(self):
        self.make(self.user, "Physics", 600, 0)
        data = self.c.get("/api/study/summary/").json()
        self.assertEqual(data["total_seconds"], 600)
        self.assertEqual(data["week"], [])

    def test_free_account_cannot_read_other_days(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        r = self.c.get(f"/api/study/summary/?date={yesterday}")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["code"], "premium_required")

    def test_premium_summary_has_the_week_and_other_days(self):
        self.subscribe()
        self.make(self.user, "Physics", 600, 0)
        self.assertEqual(len(self.c.get("/api/study/summary/").json()["week"]), 7)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertEqual(self.c.get(f"/api/study/summary/?date={yesterday}").status_code, 200)

    def test_login_required(self):
        self.assertEqual(Client().get("/api/study/history/").status_code, 401)
        self.assertEqual(Client().get("/api/study/summary/").status_code, 401)