"""Tests that results and subject marks reach the real tables. Run:  python manage.py test accounts.test_results"""
from decimal import Decimal

from django.core.cache import cache
from django.test import Client, TestCase

from .models import User, UserData, UserResult


class ResultSyncTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("r@gmail.com", "secret1", name="Rae")
        self.c = Client()
        self.c.force_login(self.user)

    def save(self, data, client=None):
        return (client or self.c).put("/api/auth/data/", data, content_type="application/json")

    def marks(self):
        return dict(UserResult.objects.get(user=self.user).subject_marks.values_list("subject", "marks"))

    def test_science_result_with_all_marks(self):
        r = self.save({"p": {"g": "science", "ssc": 4.5, "hsc": 5, "m": [150, 160, 170], "pct": 80,
                             "en": 180, "bi": 140}})
        self.assertEqual(r.status_code, 200, r.content)
        res = UserResult.objects.get(user=self.user)
        self.assertEqual(res.group, "science")
        self.assertEqual(res.ssc_gpa, Decimal("4.50"))
        self.assertEqual(res.hsc_gpa, Decimal("5.00"))
        self.assertEqual(self.marks(), {"PHYSICS": 150, "CHEMISTRY": 160, "HIGHER_MATH": 170,
                                        "ENGLISH": 180, "BIOLOGY": 140})

    def test_commerce_result_has_no_marks(self):
        self.save({"p": {"g": "commerce", "ssc": 5, "hsc": 4.83}})
        res = UserResult.objects.get(user=self.user)
        self.assertEqual(res.group, "commerce")
        self.assertEqual(res.hsc_gpa, Decimal("4.83"))
        self.assertEqual(self.marks(), {})

    def test_saving_again_replaces_not_duplicates(self):
        self.save({"p": {"g": "science", "ssc": 4, "hsc": 4, "m": [100, 110, 120], "en": 130}})
        self.save({"p": {"g": "science", "ssc": 5, "hsc": 5, "bi": 190}})
        self.assertEqual(UserResult.objects.filter(user=self.user).count(), 1)
        self.assertEqual(UserResult.objects.get(user=self.user).ssc_gpa, Decimal("5.00"))
        self.assertEqual(self.marks(), {"BIOLOGY": 190})

    def test_reset_deletes_result_and_marks(self):
        self.save({"p": {"g": "science", "ssc": 4, "hsc": 4, "en": 130}})
        self.save({"p": None})
        self.assertFalse(UserResult.objects.filter(user=self.user).exists())

    def test_invalid_values_leave_tables_unchanged(self):
        self.save({"p": {"g": "science", "ssc": 4, "hsc": 4, "en": 130}})
        for bad in (
            {"g": "science", "ssc": 6, "hsc": 4},                     # GPA above 5
            {"g": "science", "ssc": 4, "hsc": 4, "en": 250},          # marks above 200
            {"g": "science", "ssc": 4, "hsc": 4, "m": [1, 2]},        # not three marks
            {"g": "sports", "ssc": 4, "hsc": 4},                      # unknown group
            {"g": "science", "ssc": "4", "hsc": 4},                   # text instead of a number
        ):
            self.assertEqual(self.save({"p": bad}).status_code, 200)
            res = UserResult.objects.get(user=self.user)
            self.assertEqual(res.ssc_gpa, Decimal("4.00"))
            self.assertEqual(self.marks(), {"ENGLISH": 130})

    def test_request_without_p_does_not_touch_result(self):
        self.save({"p": {"g": "arts", "ssc": 4, "hsc": 4}})
        self.save({"int": []})
        self.assertTrue(UserResult.objects.filter(user=self.user).exists())

    def test_json_copy_is_still_saved(self):
        p = {"g": "science", "ssc": 4.5, "hsc": 5, "m": [150, 160, 170], "pct": 80}
        self.save({"p": p})
        self.assertEqual(UserData.objects.get(user=self.user).data["p"], p)
        self.assertEqual(self.c.get("/api/auth/data/").json()["data"]["p"], p)

    def test_login_required(self):
        self.assertEqual(self.save({"p": None}, client=Client()).status_code, 401)