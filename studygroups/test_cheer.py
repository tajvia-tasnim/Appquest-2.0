from unittest import mock

from django.utils import timezone

from study.models import StudySession

from .test_groups import BASE
from .test_membership import MembershipBase


class CheerTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")
        self.as_user(self.u1)

    def cheer(self, user):
        return self.post(f"{self.gid}/cheers/", user_id=user.pk)

    def study(self, user):
        t = timezone.now()
        StudySession.objects.create(user=user, subject="Math", started_at=t, started_on=timezone.localdate(),
                                    last_heartbeat=t, seconds=60)

    def test_cheer_a_resting_member_once_a_day(self):
        self.assertEqual(self.cheer(self.u2).status_code, 200)
        r = self.cheer(self.u2)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "already_cheered"))
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/cheers/").json()["sent_to"], [self.u2.pk])
        self.as_user(self.u2)
        got = self.client.get(f"{BASE}{self.gid}/cheers/").json()["received"]
        self.assertEqual([g["username"] for g in got], ["user_one"])

    def test_can_cheer_again_next_day(self):
        self.assertEqual(self.cheer(self.u2).status_code, 200)
        with mock.patch("studygroups.cheer_views.today", return_value="2099-01-01"):
            self.assertEqual(self.cheer(self.u2).status_code, 200)

    def test_studying_member_cannot_be_cheered(self):
        self.study(self.u2)
        r = self.cheer(self.u2)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "not_resting"))
        # the failed try did not use up today's cheer
        StudySession.objects.all().delete()
        self.assertEqual(self.cheer(self.u2).status_code, 200)

    def test_bad_targets(self):
        self.assertEqual(self.cheer(self.u1).status_code, 400)       # yourself
        self.assertEqual(self.cheer(self.u3).status_code, 404)       # not in the group
        self.assertEqual(self.post(f"{self.gid}/cheers/", user_id="x").status_code, 400)

    def test_outsiders_cannot_cheer(self):
        self.as_user(self.u3)
        self.assertEqual(self.cheer(self.u2).status_code, 403)
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/cheers/").status_code, 403)