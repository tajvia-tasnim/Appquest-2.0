"""The two kinds of account. Run:  python manage.py test accounts.test_plans --noinput"""
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from .models import User
from .plans import PREMIUM_FEATURES, can_use


class PlanTests(TestCase):
    def setUp(self):
        self.free = User.objects.create_user("f@gmail.com", "secret1", name="Fay")
        self.prem = User.objects.create_user("p@gmail.com", "secret1", name="Pia",
                                             phone="01711111111", is_subscribed=True)

    def test_every_account_is_exactly_one_of_two(self):
        self.assertEqual(self.free.plan, "free")
        self.assertEqual(self.prem.plan, "premium")
        self.assertEqual(self.free.as_dict()["plan"], "free")
        self.assertEqual(self.prem.as_dict()["plan"], "premium")

    def test_premium_features_are_only_for_premium(self):
        for feature in PREMIUM_FEATURES:
            self.assertFalse(can_use(self.free, feature), feature)
            self.assertFalse(can_use(AnonymousUser(), feature), feature)
            self.assertTrue(can_use(self.prem, feature), feature)

    def test_free_features_are_for_everyone(self):
        for user in (self.free, self.prem, AnonymousUser()):
            self.assertTrue(can_use(user, "find_universities"))

    def test_unsubscribing_moves_the_account_back_to_free(self):
        self.prem.is_subscribed = False
        self.prem.save()
        self.prem.refresh_from_db()
        self.assertEqual(self.prem.plan, "free")
        self.assertFalse(can_use(self.prem, "weekly_stats"))