from datetime import timedelta

from django.utils import timezone

from study.models import StudySession

from .test_groups import BASE
from .test_membership import MembershipBase


class LeaderboardTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")

    def session(self, user, days_ago, seconds):
        t = timezone.now() - timedelta(days=days_ago)
        StudySession.objects.create(user=user, subject="Math", started_at=t,
                                    started_on=timezone.localdate(t), last_heartbeat=t,
                                    ended_at=t, seconds=seconds)

    def board(self, period):
        r = self.client.get(f"{BASE}{self.gid}/leaderboard/?period={period}")
        return [(x["username"], x["seconds"]) for x in r.json()["rows"]]

    def test_day_week_month(self):
        self.session(self.u1, 0, 100)
        self.session(self.u2, 3, 500)
        self.session(self.u1, 20, 1000)
        self.session(self.u2, 40, 9000)   # older than a month: never counted
        self.assertEqual(self.board("d"), [("user_one", 100), ("user_two", 0)])
        self.assertEqual(self.board("w"), [("user_two", 500), ("user_one", 100)])
        self.assertEqual(self.board("m"), [("user_one", 1100), ("user_two", 500)])

    def test_members_only_and_bad_period(self):
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/leaderboard/?period=y").status_code, 400)
        self.as_user(self.u3)
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/leaderboard/").status_code, 403)
