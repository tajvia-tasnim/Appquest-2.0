"""The server must not lose fractions of a second at every heartbeat.
Run:  python manage.py test study.test_precision --noinput"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import User

from . import services as sv


class Precision(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("p@gmail.com", "secret1", name="P", is_subscribed=True)

    def run_timer(self, minutes, step):
        t0 = timezone.now()
        s = sv.start_session(self.user, "Math", now=t0)
        t = t0
        elapsed = 0.0
        while elapsed + step < minutes * 60:
            elapsed += step
            t = t0 + timedelta(seconds=elapsed)
            sv.heartbeat(s, True, now=t)
        elapsed += 3.4                                   # the student presses Stop a bit later
        sv.stop_session(s, now=t0 + timedelta(seconds=elapsed))
        s.refresh_from_db()
        return s.seconds, elapsed

    def test_ten_minutes_with_slightly_late_heartbeats(self):
        counted, real = self.run_timer(10, 30.27)        # a heartbeat every 30.27 s
        self.assertGreaterEqual(counted, int(real) - 1)  # at most the last partial second is lost
        self.assertLessEqual(counted, real)

    def test_many_different_intervals(self):
        for step in (30.0, 30.01, 30.5, 30.99, 45.3, 59.9):
            counted, real = self.run_timer(10, step)
            self.assertGreaterEqual(counted, int(real) - 1, step)
            self.assertLessEqual(counted, real, step)

    def test_pause_does_not_count_and_a_long_gap_is_capped(self):
        t0 = timezone.now()
        s = sv.start_session(self.user, "Math", now=t0)
        sv.heartbeat(s, False, now=t0 + timedelta(seconds=30))        # paused: that 30 s counted
        sv.heartbeat(s, False, now=t0 + timedelta(seconds=90))        # was paused: nothing added
        s.refresh_from_db()
        self.assertEqual(s.seconds, 30)
        sv.heartbeat(s, True, now=t0 + timedelta(seconds=95))
        sv.heartbeat(s, True, now=t0 + timedelta(seconds=500))        # a 405 s gap: at most 90 counted
        s.refresh_from_db()
        self.assertLessEqual(s.seconds, 30 + 5 + sv.HEARTBEAT_MAX_GAP)
