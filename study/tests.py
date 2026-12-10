from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from study import services as sv
from study.models import StudySession


class Clock:
    """Lets a test move time forward."""
    def __init__(self):
        self.now = timezone.now()

    def __call__(self):
        return self.now

    def tick(self, seconds):
        self.now += timedelta(seconds=seconds)


class TimerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("a@gmail.com", "secret1", name="A")
        self.client.force_login(self.user)
        self.clock = Clock()
        p = patch("django.utils.timezone.now", self.clock)
        p.start()
        self.addCleanup(p.stop)

    def post(self, url, data=None):
        return self.client.post(f"/api/study/{url}/", data or {}, content_type="application/json")

    def run_session(self, minutes, subject="Math"):
        sid = self.post("start", {"subject": subject}).json()["session"]["id"]
        for _ in range(minutes * 2):  # heartbeat every 30 s
            self.clock.tick(30)
            self.post("heartbeat", {"id": sid, "active": True})
        return self.post("stop", {"id": sid}).json()

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 401)
        self.assertEqual(self.client.get("/api/study/status/").status_code, 401)

    def test_counts_time_from_heartbeats(self):
        r = self.run_session(12)
        self.assertEqual(r["session"]["seconds"], 12 * 60)

    def test_away_time_is_not_counted(self):
        sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        self.clock.tick(30); self.post("heartbeat", {"id": sid, "active": True})      # +30
        self.clock.tick(30); self.post("heartbeat", {"id": sid, "active": False})     # +30, then paused
        self.clock.tick(600); self.post("heartbeat", {"id": sid, "active": True})     # away 10 min: +0
        self.clock.tick(30); r = self.post("heartbeat", {"id": sid, "active": True})  # +30
        self.assertEqual(r.json()["seconds"], 90)

    def test_one_long_gap_is_capped(self):
        sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        self.clock.tick(3600)
        r = self.post("heartbeat", {"id": sid, "active": True})
        self.assertEqual(r.json()["seconds"], sv.HEARTBEAT_MAX_GAP)

    def test_closed_tab_stops_counting(self):
        sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        self.clock.tick(30); self.post("heartbeat", {"id": sid, "active": True})
        self.clock.tick(5 * 3600)  # tab was closed, no more heartbeats
        st = self.client.get("/api/study/status/").json()
        self.assertIsNone(st["running"])
        self.assertEqual(StudySession.objects.get(pk=sid).seconds, 30)

    def test_free_limit_three_sessions_of_ten_minutes(self):
        for _ in range(3):
            self.run_session(11)
        self.assertEqual(sv.free_usage(self.user)["sessions_used"], 3)
        r = self.post("start", {"subject": "Math"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["code"], "free_limit")

    def test_short_sessions_hit_the_sixty_minute_cap(self):
        for _ in range(6):       # six 9-minute sessions never qualify as "used"
            self.run_session(9)
        self.assertEqual(sv.free_usage(self.user)["sessions_used"], 0)
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 201)  # 54 min used, still under 60

    def test_total_time_cap(self):
        for _ in range(7):
            self.run_session(9)  # 63 minutes in total
        self.assertTrue(sv.is_locked(self.user))
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 403)

    def test_running_session_can_finish_after_cap(self):
        sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        for _ in range(130):  # 65 minutes
            self.clock.tick(30)
            r = self.post("heartbeat", {"id": sid, "active": True})
            self.assertEqual(r.status_code, 200)
        self.post("stop", {"id": sid})
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 403)

    def test_subscribed_user_is_not_limited(self):
        self.user.is_subscribed = True
        self.user.save()
        for _ in range(4):
            self.run_session(11)
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 201)
        self.assertFalse(StudySession.objects.filter(free_trial=True).exists())

    def test_sessions_from_subscribed_time_do_not_use_free_allowance(self):
        self.user.is_subscribed = True
        self.user.save()
        for _ in range(4):
            self.run_session(11)
        self.user.is_subscribed = False
        self.user.save()
        self.assertEqual(self.post("start", {"subject": "Math"}).status_code, 201)

    def test_cannot_touch_someone_elses_session(self):
        sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        other = User.objects.create_user("c@gmail.com", "secret2", name="B")
        self.client.force_login(other)
        self.assertEqual(self.post("heartbeat", {"id": sid, "active": True}).status_code, 404)
        self.assertEqual(self.post("stop", {"id": sid}).status_code, 404)

    def test_starting_again_ends_the_previous_session(self):
        a = self.post("start", {"subject": "Math"}).json()["session"]["id"]
        self.clock.tick(30)
        self.post("start", {"subject": "Physics"})
        self.assertEqual(StudySession.objects.filter(user=self.user, ended_at__isnull=True).count(), 1)
        self.assertIsNotNone(StudySession.objects.get(pk=a).ended_at)

    def test_subject_is_required(self):
        self.assertEqual(self.post("start", {"subject": "  "}).status_code, 400)
        self.assertEqual(self.post("start", {"subject": "x" * 61}).status_code, 400)

    def test_summary_groups_by_subject_and_has_a_week(self):
        self.user.is_subscribed = True      # the weekly chart is a subscriber feature
        self.user.save()
        self.run_session(5, "Math")
        self.run_session(3, "Physics")
        s = self.client.get("/api/study/summary/").json()
        self.assertEqual(s["total_seconds"], 8 * 60)
        self.assertEqual([x["subject"] for x in s["subjects"]], ["Math", "Physics"])
        self.assertEqual(len(s["week"]), 7)
        self.assertEqual(s["week"][-1]["seconds"], 8 * 60)

    def test_free_account_gets_no_weekly_chart(self):
        self.run_session(5, "Math")
        s = self.client.get("/api/study/summary/").json()
        self.assertEqual(s["total_seconds"], 5 * 60)
        self.assertEqual(s["week"], [])

    def test_daily_cap(self):
        self.user.is_subscribed = True
        self.user.save()
        with patch.object(sv, "MAX_SESSION_SECONDS", 99999), patch.object(sv, "DAILY_CAP_SECONDS", 600):
            sid = self.post("start", {"subject": "Math"}).json()["session"]["id"]
            for _ in range(40):
                self.clock.tick(30)
                self.post("heartbeat", {"id": sid, "active": True})
            self.assertEqual(StudySession.objects.get(pk=sid).seconds, 600)
