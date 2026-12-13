from datetime import timedelta

from django.utils import timezone

from study.models import StudySession

from .test_groups import BASE
from .test_membership import MembershipBase


class DashboardTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")

    def dash(self):
        return self.client.get(f"{BASE}{self.gid}/dashboard/")

    def session(self, user, ago=0, **extra):
        t = timezone.now() - timedelta(seconds=ago)
        StudySession.objects.create(user=user, subject="Math", started_at=t,
                                    started_on=timezone.localdate(), last_heartbeat=t,
                                    **extra)

    def test_studying_and_resting(self):
        self.session(self.u1, seconds=60)
        self.session(self.u2, ago=600, seconds=7440)   # old heartbeat = resting
        d = self.dash().json()
        self.assertEqual(d["studying"], 1)
        self.assertEqual(d["my_today_seconds"], 7440)
        self.assertEqual([m["studying"] for m in d["members"]], [True, False])

    def test_members_only(self):
        self.as_user(self.u3)
        self.assertEqual(self.dash().status_code, 403)

    def test_only_admin_changes_goal_and_message(self):
        self.assertEqual(self.post(f"{self.gid}/goal/", hour_goal=5).status_code, 403)
        self.assertEqual(self.post(f"{self.gid}/pinned/", message="Hi").status_code, 403)
        self.as_user(self.u1)
        self.assertEqual(self.post(f"{self.gid}/goal/", hour_goal=5).status_code, 200)
        self.assertEqual(self.post(f"{self.gid}/goal/", hour_goal=25).status_code, 400)
        self.assertEqual(self.post(f"{self.gid}/pinned/", message="Hi").status_code, 200)
        self.assertEqual(self.post(f"{self.gid}/pinned/", message="x" * 301).status_code, 400)
        d = self.dash().json()
        self.assertEqual((d["hour_goal"], d["pinned_message"]), (5, "Hi"))
