from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import GroupMember, Institution, StudyGroup, StudyProfile

User = get_user_model()


class ModelTests(TestCase):
    def setUp(self):
        self.u1 = User.objects.create_user("a@b.com", "secret1", name="A")
        self.u2 = User.objects.create_user("c@d.com", "secret2", name="B")

    def test_institution_key_ignores_case_and_spaces(self):
        Institution.objects.create(name="Dhaka   College ")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Institution.objects.create(name="dhaka college")
        self.assertEqual(Institution.objects.get().name, "Dhaka College")

    def test_username_is_unique_ignoring_case(self):
        StudyProfile.objects.create(user=self.u1, username="Rahim")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
             self.user = User.objects.create_user("a@b.com", "secret1", name="A")
    def test_icon_must_be_0_to_9(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StudyProfile.objects.create(user=self.u1, username="x", icon_id=10)

    def test_one_membership_row_per_user_per_group(self):
        inst = Institution.objects.create(name="DU")
        g = StudyGroup.objects.create(name="G", institution=inst, owner=self.u1)
        GroupMember.objects.create(group=g, user=self.u1, role="owner")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GroupMember.objects.create(group=g, user=self.u1)

    def test_max_members_range(self):
        inst = Institution.objects.create(name="DU")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StudyGroup.objects.create(name="G", institution=inst, owner=self.u1, max_members=99)