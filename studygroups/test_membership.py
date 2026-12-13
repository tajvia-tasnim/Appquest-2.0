import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from .models import GroupMember, Institution, StudyGroup, StudyProfile
from .test_groups import BASE, GroupApiBase, make_user

User = get_user_model()


class MembershipBase(GroupApiBase):
    """u1 = owner of every group made here. u2 and u3 are people who want to join."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.u3 = make_user("e@f.com")
        StudyProfile.objects.create(user=self.u3, username="user_three")

    def post(self, path, **data):
        return self.client.post(BASE + path, json.dumps(data), content_type="application/json")

    def as_user(self, user):
        self.client.force_login(user)

    def new_group(self, name="Physics Club", **extra):
        r = self.create(name=name, **extra)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["group"]["id"]

    def member(self, gid, user):
        return GroupMember.objects.get(group_id=gid, user=user)


class JoinPublicTests(MembershipBase):
    def test_join_without_approval_is_instant(self):
        gid = self.new_group()
        self.as_user(self.u2)
        r = self.post(f"{gid}/join/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["status"], r.json()["group"]["members"]), ("active", 2))
        self.assertIsNotNone(self.member(gid, self.u2).joined_at)

    def test_join_with_approval_waits(self):
        gid = self.new_group(needs_approval=True)
        self.as_user(self.u2)
        r = self.post(f"{gid}/join/")
        self.assertEqual((r.json()["status"], r.json()["group"]["members"]), ("pending", 1))
        self.assertEqual(self.post(f"{gid}/join/").json()["code"], "already_requested")

    def test_cannot_join_twice_or_join_own_group(self):
        gid = self.new_group()
        self.assertEqual(self.post(f"{gid}/join/").json()["code"], "already_member")

    def test_full_group(self):
        gid = self.new_group(max_members=10)
        g = StudyGroup.objects.get(pk=gid)
        users = User.objects.bulk_create([User(email=f"x{i}@x.com", name="X") for i in range(9)])
        GroupMember.objects.bulk_create([GroupMember(group=g, user=u, status="active") for u in users])
        self.as_user(self.u2)
        r = self.post(f"{gid}/join/")
        self.assertEqual((r.status_code, r.json()["code"]), (409, "group_full"))

    def test_private_group_cannot_be_joined_this_way(self):
        gid = self.new_group(category="private", password="pass1234")
        self.as_user(self.u2)
        self.assertEqual(self.post(f"{gid}/join/").status_code, 404)
        self.assertEqual(self.post("9999/join/").status_code, 404)

    def test_needs_profile_and_subscription(self):
        gid = self.new_group()
        self.as_user(make_user("np@x.com"))
        self.assertEqual(self.post(f"{gid}/join/").json()["code"], "profile_required")
        free = make_user("free@x.com", subscribed=False)
        StudyProfile.objects.create(user=free, username="free_user")
        self.as_user(free)
        self.assertEqual(self.post(f"{gid}/join/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.post(f"{gid}/join/").status_code, 401)


class JoinPrivateTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group(name="Secret Club", category="private", password="pass1234")
        self.as_user(self.u2)

    def test_right_name_and_password_sends_a_request(self):
        r = self.post("join-private/", name="secret  club", password="pass1234")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(r.json()["group"]["members"], 1)
        self.assertEqual(self.post("join-private/", name="Secret Club", password="pass1234").json()["code"],
                         "already_requested")

    def test_wrong_name_and_wrong_password_look_the_same(self):
        a = self.post("join-private/", name="Secret Club", password="nope")
        b = self.post("join-private/", name="No Such Club", password="pass1234")
        self.assertEqual((a.status_code, b.status_code), (400, 400))
        self.assertEqual(a.json(), b.json())
        self.assertEqual(self.post("join-private/").status_code, 400)
        self.assertFalse(GroupMember.objects.filter(user=self.u2).exists())

    def test_locked_after_five_wrong_tries(self):
        for _ in range(5):
            self.assertEqual(self.post("join-private/", name="Secret Club", password="bad").status_code, 400)
        r = self.post("join-private/", name="Secret Club", password="pass1234")   # even the right one
        self.assertEqual((r.status_code, r.json()["code"]), (429, "too_many_attempts"))

    def test_public_group_with_same_name_is_not_found_here(self):
        self.as_user(self.u1)
        self.create(name="Open Group")
        self.as_user(self.u2)
        self.assertEqual(self.post("join-private/", name="Open Group", password="x").status_code, 400)


class RequestsTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group(needs_approval=True, max_members=10)
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")
        self.as_user(self.u1)

    def decide(self, user, action):
        return self.post(f"{self.gid}/requests/", user_id=user.pk, action=action)

    def test_admin_sees_waiting_requests(self):
        r = self.client.get(BASE + f"{self.gid}/requests/").json()["requests"]
        self.assertEqual([(x["user_id"], x["username"]) for x in r], [(self.u2.pk, "user_two")])
        self.assertIn("icon-0-light.svg", r[0]["icon"]["light"])

    def test_only_the_admin_can_see_or_decide(self):
        self.as_user(self.u3)
        self.assertEqual(self.client.get(BASE + f"{self.gid}/requests/").status_code, 403)
        self.assertEqual(self.decide(self.u2, "accept").json()["code"], "not_owner")
        self.assertEqual(self.member(self.gid, self.u2).status, "pending")

    def test_accept(self):
        self.assertEqual(self.decide(self.u2, "accept").status_code, 200)
        m = self.member(self.gid, self.u2)
        self.assertEqual(m.status, "active")
        self.assertIsNotNone(m.joined_at)
        self.assertEqual(self.decide(self.u2, "accept").status_code, 404)    # nothing left to accept

    def test_reject_deletes_a_first_time_request_and_they_can_ask_again(self):
        self.assertEqual(self.decide(self.u2, "reject").status_code, 200)
        self.assertFalse(GroupMember.objects.filter(group_id=self.gid, user=self.u2).exists())
        self.as_user(self.u2)
        self.assertEqual(self.post(f"{self.gid}/join/").json()["status"], "pending")

    def test_reject_keeps_the_past_group_record(self):
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(left_at=timezone.now())
        self.decide(self.u2, "reject")
        m = self.member(self.gid, self.u2)
        self.assertEqual((m.status, m.joined_at), ("left", None))

    def test_accept_when_full_fails(self):
        g = StudyGroup.objects.get(pk=self.gid)
        users = User.objects.bulk_create([User(email=f"x{i}@x.com", name="X") for i in range(9)])
        GroupMember.objects.bulk_create([GroupMember(group=g, user=u, status="active") for u in users])
        r = self.decide(self.u2, "accept")
        self.assertEqual((r.status_code, r.json()["code"]), (409, "group_full"))
        self.assertEqual(self.member(self.gid, self.u2).status, "pending")

    def test_bad_requests(self):
        self.assertEqual(self.post(f"{self.gid}/requests/", user_id="1", action="accept").status_code, 400)
        self.assertEqual(self.post(f"{self.gid}/requests/", user_id=self.u2.pk, action="ban").status_code, 400)
        self.assertEqual(self.post("9999/requests/", user_id=1, action="accept").status_code, 404)


class LeaveAndPinTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")

    def test_cannot_leave_in_the_first_month(self):
        r = self.post(f"{self.gid}/leave/")
        self.assertEqual((r.status_code, r.json()["code"]), (403, "too_early"))
        self.assertIn("can_leave_on", r.json())
        self.assertEqual(self.member(self.gid, self.u2).status, "active")

    def test_can_leave_after_a_month_then_rejoin(self):
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(
            joined_at=timezone.now() - timedelta(days=31), pinned=True)
        self.assertEqual(self.post(f"{self.gid}/leave/").status_code, 200)
        m = self.member(self.gid, self.u2)
        self.assertEqual((m.status, m.pinned), ("left", False))
        self.assertIsNotNone(m.left_at)
        past = [g for g in self.client.get(BASE + "mine/").json()["groups"] if g["my_status"] == "left"]
        self.assertEqual(len(past), 1)

        r = self.post(f"{self.gid}/join/")                      # joining again starts a new month
        self.assertEqual(r.json()["status"], "active")
        m = self.member(self.gid, self.u2)
        self.assertEqual((m.status, m.left_at), ("active", None))
        self.assertEqual(GroupMember.objects.filter(group_id=self.gid, user=self.u2).count(), 1)
        self.assertEqual(self.post(f"{self.gid}/leave/").json()["code"], "too_early")

    def test_admin_cannot_leave_and_strangers_cannot(self):
        self.as_user(self.u1)
        self.assertEqual(self.post(f"{self.gid}/leave/").json()["code"], "owner_cannot_leave")
        self.as_user(self.u3)
        self.assertEqual(self.post(f"{self.gid}/leave/").json()["code"], "not_member")

    def test_leaving_is_allowed_without_a_subscription(self):
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(
            joined_at=timezone.now() - timedelta(days=40))
        User.objects.filter(pk=self.u2.pk).update(is_subscribed=False)
        self.client.force_login(User.objects.get(pk=self.u2.pk))
        self.assertEqual(self.post(f"{self.gid}/leave/").status_code, 200)

    def test_pin_and_unpin(self):
        self.assertEqual(self.post(f"{self.gid}/pin/", pinned=True).json(), {"pinned": True})
        mine = self.client.get(BASE + "mine/").json()["groups"]
        self.assertTrue(mine[0]["pinned"])
        self.assertEqual(self.post(f"{self.gid}/pin/", pinned=False).json(), {"pinned": False})
        self.assertEqual(self.post(f"{self.gid}/pin/", pinned="yes").status_code, 400)
        self.as_user(self.u3)
        self.assertEqual(self.post(f"{self.gid}/pin/", pinned=True).json()["code"], "not_member")
