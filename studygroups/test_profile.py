import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import StudyProfile

User = get_user_model()
URL = "/api/groups/profile/"


class ProfileApiTests(TestCase):
    def setUp(self):
        self.u1 = User.objects.create_user("a@b.com", "secret1", name="A")
        self.u2 = User.objects.create_user("c@d.com", "secret2", name="B")
        self.client.force_login(self.u1)

    def save(self, **data):
        base = {"username": "Rahim_1", "level": "College", "icon_id": 2}
        base.update(data)
        return self.client.post(URL, json.dumps(base), content_type="application/json")

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(self.save().status_code, 401)
        self.assertEqual(self.client.get(URL + "check/?username=abc").status_code, 401)

    def test_no_profile_yet(self):
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["profile"])

    def test_create_then_read(self):
        r = self.save()
        self.assertEqual(r.status_code, 200)
        p = r.json()["profile"]
        self.assertEqual((p["username"], p["level"], p["icon_id"]), ("Rahim_1", "College", 2))
        self.assertIn("icon-2-light.svg", p["icon"]["light"])
        self.assertEqual(self.client.get(URL).json()["profile"]["username"], "Rahim_1")

    def test_update_keeps_one_profile_and_allows_own_name(self):
        self.save()
        r = self.save(level="University", icon_id=5)   # same username, other fields
        self.assertEqual(r.status_code, 200)
        self.assertEqual(StudyProfile.objects.filter(user=self.u1).count(), 1)
        self.assertEqual(StudyProfile.objects.get(user=self.u1).icon_id, 5)

    def test_username_taken_ignores_case(self):
        StudyProfile.objects.create(user=self.u2, username="rahim_1")
        r = self.save(username="RAHIM_1")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "username_taken")

    def test_bad_input(self):
        for bad in ({"username": "ab"}, {"username": "x" * 21}, {"username": "bad name!"},
                    {"username": ""}, {"level": "Moon"}, {"level": None},
                    {"icon_id": 10}, {"icon_id": "3"}, {"icon_id": -1}, {"icon_id": None}):
            self.assertEqual(self.save(**bad).status_code, 400, bad)
        self.assertEqual(StudyProfile.objects.count(), 0)

    def test_bad_json_body(self):
        r = self.client.post(URL, "not json", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_username_check(self):
        StudyProfile.objects.create(user=self.u2, username="Taken_Name")
        ok = self.client.get(URL + "check/?username=free_name").json()
        self.assertTrue(ok["ok"])
        taken = self.client.get(URL + "check/?username=taken_name").json()
        self.assertEqual(taken["reason"], "taken")
        bad = self.client.get(URL + "check/?username=a").json()
        self.assertEqual(bad["reason"], "invalid")