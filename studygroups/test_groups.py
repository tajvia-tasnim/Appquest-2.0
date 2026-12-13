import json

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.test import TestCase
from django.core.cache import cache
from .models import GroupMember, Institution, StudyGroup, StudyProfile

User = get_user_model()
BASE = "/api/groups/"


def make_user(email, subscribed=True):
    return User.objects.create_user(email, "secret1", name=email[0].upper(), is_subscribed=subscribed)


class GroupApiBase(TestCase):
    def setUp(self):
        cache.clear()
        self.u1 = make_user("a@b.com")
        self.u2 = make_user("c@d.com")
        StudyProfile.objects.create(user=self.u1, username="user_one")
        StudyProfile.objects.create(user=self.u2, username="user_two")
        self.client.force_login(self.u1)

    def create(self, **data):
        base = {"name": "Physics Club", "description": "We study", "institution": "Dhaka College",
                "level": "College", "category": "public", "needs_approval": False, "max_members": 20}
        base.update(data)
        return self.client.post(BASE + "create/", json.dumps(base), content_type="application/json")

    def make_group(self, name, inst="DU", level="College", category="public", owner=None):
        i = Institution.objects.filter(name=inst).first() or Institution.objects.create(name=inst)
        g = StudyGroup.objects.create(name=name, institution=i, level=level, category=category,
                                      owner=owner or self.u1)
        return g


class AccessTests(GroupApiBase):
    def test_login_and_subscription_required(self):
        free = make_user("free@x.com", subscribed=False)
        for url in ("mine/", "institutions/"):
            self.client.logout()
            self.assertEqual(self.client.get(BASE + url).status_code, 401, url)
            self.client.force_login(free)
            r = self.client.get(BASE + url)
            self.assertEqual(r.status_code, 403, url)
            self.assertEqual(r.json()["code"], "premium_required")
        self.assertEqual(self.create().status_code, 403)

    def test_public_cards_and_their_search_are_open_to_everyone(self):
        g = self.make_group("Alpha", inst="Dhaka College")
        self.make_group("Secret", inst="Dhaka College", category="private")
        free = make_user("free@x.com", subscribed=False)
        for who in (None, free):
            self.client.logout()
            if who:
                self.client.force_login(who)
            r = self.client.get(BASE + "public/")
            self.assertEqual(r.status_code, 200)
            groups = r.json()["groups"]
            self.assertEqual([x["name"] for x in groups], ["Alpha"])     # private groups never show
            self.assertIsNone(groups[0]["my_status"])
            self.assertEqual(len(self.client.get(BASE + "public/?q=dhaka").json()["groups"]), 1)
            r = self.client.get(BASE + "institutions/?q=dha&public=1")
            self.assertEqual(r.status_code, 200)
            self.assertEqual([i["name"] for i in r.json()["institutions"]], ["Dhaka College"])
        self.assertEqual(g.id, groups[0]["id"])


class CreateTests(GroupApiBase):
    def test_create_public_group(self):
        r = self.create()
        self.assertEqual(r.status_code, 201)
        g = r.json()["group"]
        self.assertEqual((g["name"], g["members"], g["my_status"], g["role"]), ("Physics Club", 1, "active", "owner"))
        obj = StudyGroup.objects.get()
        self.assertEqual(obj.hour_goal, 2)
        self.assertEqual(obj.password_hash, "")
        m = GroupMember.objects.get()
        self.assertEqual((m.user, m.role, m.status), (self.u1, "owner", "active"))
        self.assertIsNotNone(m.joined_at)

    def test_study_profile_is_required(self):
        self.client.force_login(make_user("np@x.com"))
        r = self.create()
        self.assertEqual((r.status_code, r.json()["code"]), (400, "profile_required"))
        self.assertEqual(StudyGroup.objects.count(), 0)

    def test_institution_is_saved_once_ignoring_case_and_spaces(self):
        self.create(name="Group One", institution="Dhaka   College")
        self.create(name="Group Two", institution="dhaka college ")
        self.assertEqual(Institution.objects.count(), 1)
        self.assertEqual(Institution.objects.get().name, "Dhaka College")
        self.assertEqual(StudyGroup.objects.count(), 2)

    def test_private_group_needs_password_and_always_needs_approval(self):
        self.assertEqual(self.create(category="private").status_code, 400)
        self.assertEqual(self.create(category="private", password="abc").status_code, 400)
        r = self.create(category="private", password="pass1234", needs_approval=False)
        self.assertEqual(r.status_code, 201)
        g = StudyGroup.objects.get()
        self.assertTrue(g.needs_approval)
        self.assertNotEqual(g.password_hash, "pass1234")
        self.assertTrue(check_password("pass1234", g.password_hash))

    def test_private_names_are_unique_but_public_names_can_repeat(self):
        self.assertEqual(self.create(name="Secret", category="private", password="pass1234").status_code, 201)
        r = self.create(name="SECRET", category="private", password="pass1234")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "name_taken")
        self.assertEqual(self.create(name="Open", category="public").status_code, 201)
        self.assertEqual(self.create(name="Open", category="public").status_code, 201)

    def test_bad_input(self):
        bad_cases = [{"name": "ab"}, {"name": "x" * 26}, {"name": "   "}, {"description": "d" * 101},
                     {"institution": "x"}, {"institution": "i" * 61}, {"level": "Moon"},
                     {"category": "secret"}, {"max_members": 15}, {"max_members": "20"},
                     {"max_members": True}, {"max_members": None}]
        for bad in bad_cases:
            self.assertEqual(self.create(**bad).status_code, 400, bad)
        self.assertEqual(StudyGroup.objects.count(), 0)
        self.assertEqual(Institution.objects.count(), 0)


class InstitutionTests(GroupApiBase):
    def test_suggestions(self):
        self.create(name="Group1", institution="Dhaka College")
        self.create(name="Group2", institution="Dhaka University")
        self.create(name="Group3", institution="Rajshahi College", category="private", password="pass1234")
        r = self.client.get(BASE + "institutions/?q=DHAKA").json()["institutions"]
        self.assertEqual({i["name"] for i in r}, {"Dhaka College", "Dhaka University"})
        r = self.client.get(BASE + "institutions/?q=college").json()["institutions"]
        self.assertEqual({i["name"] for i in r}, {"Dhaka College", "Rajshahi College"})
        pub = self.client.get(BASE + "institutions/?q=college&public=1").json()["institutions"]
        self.assertEqual([i["name"] for i in pub], ["Dhaka College"])
        self.assertEqual(len(self.client.get(BASE + "institutions/").json()["institutions"]), 3)


class PublicListTests(GroupApiBase):
    def test_only_public_with_filters_and_counts(self):
        g1 = self.make_group("Alpha", "Dhaka College", "College")
        g2 = self.make_group("Beta", "Dhaka University", "University")
        self.make_group("Hidden", "Dhaka College", "College", category="private")
        GroupMember.objects.create(group=g1, user=self.u1, role="owner", status="active")
        GroupMember.objects.create(group=g1, user=self.u2, status="active")
        third = make_user("e@f.com")
        GroupMember.objects.create(group=g1, user=third, status="pending")   # does not count
        fourth = make_user("g@h.com")
        GroupMember.objects.create(group=g1, user=fourth, status="left")     # does not count

        data = self.client.get(BASE + "public/").json()["groups"]
        self.assertEqual({g["name"] for g in data}, {"Alpha", "Beta"})
        alpha = next(g for g in data if g["name"] == "Alpha")
        self.assertEqual((alpha["members"], alpha["my_status"]), (2, "active"))
        self.assertIsNone(next(g for g in data if g["name"] == "Beta")["my_status"])

        by_level = self.client.get(BASE + "public/?level=University").json()["groups"]
        self.assertEqual([g["name"] for g in by_level], ["Beta"])
        by_name = self.client.get(BASE + "public/?q=alp").json()["groups"]
        self.assertEqual([g["name"] for g in by_name], ["Alpha"])
        by_inst_text = self.client.get(BASE + "public/?q=university").json()["groups"]
        self.assertEqual([g["name"] for g in by_inst_text], ["Beta"])
        by_inst_id = self.client.get(BASE + f"public/?institution={g1.institution_id}").json()["groups"]
        self.assertEqual([g["name"] for g in by_inst_id], ["Alpha"])
        self.assertEqual(g2.institution.name, "Dhaka University")

    def test_pagination(self):
        inst = Institution.objects.create(name="DU")
        StudyGroup.objects.bulk_create([StudyGroup(name=f"G{i}", institution=inst, owner=self.u1) for i in range(35)])
        first = self.client.get(BASE + "public/").json()
        self.assertEqual((len(first["groups"]), first["has_more"]), (30, True))
        second = self.client.get(BASE + "public/?offset=30").json()
        self.assertEqual((len(second["groups"]), second["has_more"]), (5, False))
        self.assertEqual(self.client.get(BASE + "public/?offset=abc").status_code, 200)


class MineTests(GroupApiBase):
    def test_mine_lists_every_status(self):
        self.create(name="Mine")
        other = self.make_group("Other", owner=self.u2)
        GroupMember.objects.create(group=other, user=self.u1, status="pending")
        old = self.make_group("Old", owner=self.u2)
        GroupMember.objects.create(group=old, user=self.u1, status="left")
        self.make_group("NotMine", owner=self.u2)
        rows = {g["name"]: g for g in self.client.get(BASE + "mine/").json()["groups"]}
        self.assertEqual(set(rows), {"Mine", "Other", "Old"})
        self.assertEqual((rows["Mine"]["my_status"], rows["Mine"]["role"]), ("active", "owner"))
        self.assertEqual(rows["Other"]["my_status"], "pending")
        self.assertEqual(rows["Old"]["my_status"], "left")
