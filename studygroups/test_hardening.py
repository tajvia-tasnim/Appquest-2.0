from .test_groups import BASE
from .test_membership import MembershipBase


class HardeningTests(MembershipBase):
    def test_odd_numbers_in_the_query_do_not_crash(self):
        for q in ("offset=%C2%B2", "institution=%C2%B2", "offset=99999999999999999999999",
                  "institution=99999999999999999999999"):
            self.assertEqual(self.client.get(f"{BASE}public/?{q}").status_code, 200, q)

    def test_huge_private_password_is_just_wrong(self):
        r = self.post("join-private/", name="x", password="a" * 5000)
        self.assertEqual((r.status_code, r.json()["code"]), (400, "wrong_credentials"))

    def test_username_check_is_rate_limited(self):
        for _ in range(60):
            self.assertEqual(self.client.get(f"{BASE}profile/check/?username=abc").status_code, 200)
        self.assertEqual(self.client.get(f"{BASE}profile/check/?username=abc").status_code, 429)

    def test_group_creation_is_rate_limited(self):
        for i in range(30):
            self.assertEqual(self.create(name=f"Group {i}").status_code, 201)
        self.assertEqual(self.create(name="Group 31").status_code, 429)

    def test_logged_out_users_get_401_everywhere(self):
        self.client.logout()
        for path in ("profile/", "mine/", "1/dashboard/", "1/leaderboard/", "1/chat/",
                     "1/cheers/", "1/resources/"):
            self.assertEqual(self.client.get(BASE + path).status_code, 401, path)