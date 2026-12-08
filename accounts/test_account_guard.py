"""A page that shows account A must never save anything under account B.
Run:  python manage.py test accounts.test_account_guard --noinput"""
from django.test import Client, TestCase

from .models import User


class AccountGuard(TestCase):
    def setUp(self):
        self.irisha = User.objects.create_user("irisha@gmail.com", "secret1", name="Irisha")
        self.other = User.objects.create_user("other@gmail.com", "secret1", name="Other")
        self.c = Client()
        self.c.force_login(self.other)        # the browser cookie says "Other"

    def start(self, header=None):
        extra = {"HTTP_X_QS_ACCOUNT": header} if header is not None else {}
        return self.c.post("/api/study/start/", {"subject": "Math"},
                           content_type="application/json", **extra)

    def test_page_showing_another_account_is_refused_and_nothing_is_saved(self):
        r = self.start("irisha@gmail.com")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "account_changed")
        self.assertEqual(self.other.study_sessions.count(), 0)
        self.assertEqual(self.irisha.study_sessions.count(), 0)

    def test_matching_account_works(self):
        self.assertEqual(self.start("other@gmail.com").status_code, 201)
        self.assertEqual(self.start("OTHER@gmail.com ").status_code, 201)      # case/space safe

    def test_requests_without_the_header_still_work(self):
        self.assertEqual(self.start().status_code, 201)

    def test_account_endpoints_are_guarded_too(self):
        r = self.c.get("/api/auth/data/", HTTP_X_QS_ACCOUNT="irisha@gmail.com")
        self.assertEqual(r.status_code, 409)
        r = self.c.post("/api/auth/subscribe/start/", {"phone": "01912345678"},
                        content_type="application/json", HTTP_X_QS_ACCOUNT="irisha@gmail.com")
        self.assertEqual(r.status_code, 409)
