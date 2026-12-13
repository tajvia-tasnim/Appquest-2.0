from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from . import chat_views as cv
from .models import GroupMember, GroupMessage
from .test_groups import BASE, make_user
from .test_membership import MembershipBase


class ChatTests(MembershipBase):
    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")

    def say(self, text="hi"):
        return self.post(f"{self.gid}/chat/", text=text)

    def get(self, query=""):
        return self.client.get(f"{BASE}{self.gid}/chat/{query}")

    def fill(self, n, user=None):
        """n old messages straight into the database (the 20-a-day limit is only for the API)."""
        GroupMessage.objects.bulk_create(
            [GroupMessage(group_id=self.gid, user=user or self.u2, text=f"m{i}") for i in range(n)])

    def test_send_and_read(self):
        r = self.say("hello")
        self.assertEqual((r.status_code, r.json()["left_today"]), (201, 19))
        self.as_user(self.u1)
        d = self.get().json()
        self.assertEqual([m["text"] for m in d["messages"]], ["hello"])
        self.assertEqual((d["messages"][0]["username"], d["messages"][0]["me"], d["left_today"]), ("user_two", False, 20))

    def test_messages_are_kept_forever_even_if_the_cache_is_wiped(self):
        self.say("remember me")
        cache.clear()                                    # a server restart / cache flush
        self.assertEqual([m["text"] for m in self.get().json()["messages"]], ["remember me"])
        self.assertEqual(GroupMessage.objects.count(), 1)

    def test_empty_and_too_long(self):
        self.assertEqual(self.say("   ").status_code, 400)
        self.assertEqual(self.say("x" * 301).status_code, 400)
        self.assertEqual(self.say("x" * 300).status_code, 201)
        self.assertEqual(self.say("  many    spaces  ").status_code, 201)
        self.assertEqual(GroupMessage.objects.last().text, "many spaces")

    def test_20_messages_a_day_per_user(self):
        for i in range(20):
            self.assertEqual(self.say(f"m{i}").status_code, 201)
        r = self.say("one more")
        self.assertEqual((r.status_code, r.json()["code"]), (429, "chat_limit"))
        self.assertEqual(GroupMessage.objects.count(), 20)
        self.as_user(self.u1)                              # the limit is per user
        self.assertEqual(self.say("x").status_code, 201)

    def test_the_limit_starts_over_at_midnight_dhaka_time(self):
        self.fill(20)
        GroupMessage.objects.update(created_at=cv.day_start() - timedelta(minutes=1))     # yesterday 23:59
        self.assertEqual(self.get().json()["left_today"], 20)
        self.assertEqual(self.say("good morning").status_code, 201)
        GroupMessage.objects.update(created_at=cv.day_start() + timedelta(minutes=1))     # today 00:01
        self.assertEqual(self.get().json()["left_today"], 0)
        self.assertEqual(self.say("too many").status_code, 429)

    def test_the_limit_counts_all_groups_together(self):
        other = self.new_group(name="Chem Club")
        self.post(f"{other}/join/")
        for i in range(10):
            self.say(f"a{i}")
            self.post(f"{other}/chat/", text=f"b{i}")
        self.assertEqual(self.say("21st").status_code, 429)
        self.assertEqual(self.post(f"{other}/chat/", text="21st").status_code, 429)

    def test_first_page_is_the_latest_100_and_older_pages_work(self):
        self.fill(230)
        d = self.get().json()
        texts = [m["text"] for m in d["messages"]]
        self.assertEqual((len(texts), texts[0], texts[-1], d["has_more"]), (100, "m130", "m229", True))
        first_id = d["messages"][0]["id"]
        d = self.get(f"?before={first_id}").json()                         # 50 older ones, oldest first
        texts = [m["text"] for m in d["messages"]]
        self.assertEqual((len(texts), texts[0], texts[-1], d["has_more"]), (50, "m80", "m129", True))
        d = self.get(f"?before={d['messages'][0]['id']}").json()
        self.assertEqual((len(d["messages"]), d["has_more"]), (50, True))
        d = self.get(f"?before={d['messages'][0]['id']}").json()
        self.assertEqual(([m["text"] for m in d["messages"]][0], len(d["messages"]), d["has_more"]), ("m0", 30, False))

    def test_exactly_100_messages_has_no_older_page(self):
        self.fill(100)
        d = self.get().json()
        self.assertEqual((len(d["messages"]), d["has_more"]), (100, False))

    def test_after_returns_only_newer_messages(self):
        self.fill(5)
        ids = [m["id"] for m in self.get().json()["messages"]]
        self.assertEqual([m["id"] for m in self.get(f"?after={ids[2]}").json()["messages"]], ids[3:])
        self.assertEqual(self.get(f"?after={ids[-1]}").json()["messages"], [])
        self.assertEqual(len(self.get("?after=0").json()["messages"]), 5)    # 0 = "no after": the normal first page

    def test_odd_query_values_do_not_crash(self):
        self.fill(3)
        for q in ("?after=abc", "?before=-1", "?after=%C2%B2", "?before=99999999999999999999", "?after=&before="):
            self.assertEqual(self.get(q).status_code, 200, q)

    def test_groups_do_not_share_messages(self):
        other = self.new_group(name="Chem Club")
        self.say("only physics")
        self.assertEqual(self.client.get(f"{BASE}{other}/chat/").json()["messages"], [])

    def test_history_stays_after_a_member_leaves_and_returns(self):
        self.say("before leaving")
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(status="left")
        self.assertEqual(self.get().status_code, 403)                     # a member who left cannot read
        self.as_user(self.u1)
        self.assertEqual([m["text"] for m in self.get().json()["messages"]], ["before leaving"])

    def test_members_only(self):
        self.as_user(self.u3)
        self.assertEqual(self.get().status_code, 403)
        self.assertEqual(self.say().status_code, 403)
        self.as_user(make_user("free@x.com", subscribed=False))
        self.assertEqual(self.get().status_code, 403)

    def test_member_who_left_cannot_read(self):
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(status="left")
        self.assertEqual(self.get().status_code, 403)
