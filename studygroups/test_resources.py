import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from .models import GroupMember, StudyGroup
from .resource_views import MAX_BYTES
from .test_groups import BASE
from .test_membership import MembershipBase

PDF = b"%PDF-1.4\n%test\n%%EOF\n"
TMP = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP)
class ResourceTests(MembershipBase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.gid = self.new_group()
        self.as_user(self.u2)
        self.post(f"{self.gid}/join/")
        self.as_user(self.u1)

    def upload(self, name="notes.pdf", data=PDF):
        return self.client.post(f"{BASE}{self.gid}/resources/", {"file": SimpleUploadedFile(name, data)})

    def files(self):
        return self.client.get(f"{BASE}{self.gid}/resources/").json()["resources"]

    def test_upload_list_download(self):
        r = self.upload("../../My Notes.PDF")
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.json()["resource"]["id"]
        self.assertEqual(self.files()[0]["name"], "My Notes.pdf")
        self.assertTrue((Path(TMP) / "group_resources" / str(self.gid) / f"{rid}.pdf").is_file())
        self.as_user(self.u2)                                     # an ordinary member can download
        d = self.client.get(f"{BASE}{self.gid}/resources/{rid}/")
        self.assertEqual(d.status_code, 200)
        self.assertEqual(d["Content-Type"], "application/pdf")
        self.assertIn("attachment", d["Content-Disposition"])
        self.assertEqual(b"".join(d.streaming_content), PDF)
        d.close()

    def test_open_shows_the_pdf_in_the_browser(self):
        rid = self.upload().json()["resource"]["id"]
        d = self.client.get(f"{BASE}{self.gid}/resources/{rid}/?open=1")
        self.assertTrue(d["Content-Disposition"].startswith("inline"))
        b"".join(d.streaming_content)

    def test_every_member_can_share_and_everyone_sees_who_shared_it(self):
        self.as_user(self.u2)
        r = self.upload("from member.pdf")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["resource"]["by"], self.u2.pk)
        self.as_user(self.u1)
        self.upload("from admin.pdf")
        self.as_user(self.u2)
        rows = {f["name"]: f for f in self.files()}
        self.assertEqual((rows["from member.pdf"]["uploader"], rows["from admin.pdf"]["uploader"]),
                         ("user_two", "user_one"))
        self.assertEqual((rows["from member.pdf"]["can_delete"], rows["from admin.pdf"]["can_delete"]), (True, False))
        self.as_user(self.u1)                       # the admin may delete everything
        self.assertEqual({f["can_delete"] for f in self.files()}, {True})

    def test_delete_rules(self):
        self.as_user(self.u2)
        mine = self.upload("mine.pdf").json()["resource"]["id"]
        self.as_user(self.u1)
        theirs = self.upload("admins.pdf").json()["resource"]["id"]
        self.as_user(self.u2)                       # a member cannot delete someone else's file
        r = self.post(f"{self.gid}/resources/{theirs}/delete/")
        self.assertEqual((r.status_code, r.json()["code"]), (403, "not_allowed"))
        self.assertEqual(self.post(f"{self.gid}/resources/{mine}/delete/").status_code, 200)   # but can delete their own
        self.as_user(self.u1)                       # the admin can delete anyone's
        self.assertEqual(self.post(f"{self.gid}/resources/{theirs}/delete/").status_code, 200)
        self.assertEqual(self.files(), [])

    def test_files_shared_before_this_change_belong_to_the_admin(self):
        rid = self.upload("old.pdf").json()["resource"]["id"]
        g = StudyGroup.objects.get(pk=self.gid)
        g.resources = [{k: v for k, v in x.items() if k != "by"} for x in g.resources]     # an old entry has no "by"
        g.save()
        self.as_user(self.u2)
        row = self.files()[0]
        self.assertEqual((row["uploader"], row["can_delete"]), ("user_one", False))
        self.assertEqual(self.post(f"{self.gid}/resources/{rid}/delete/").status_code, 403)
        self.as_user(self.u1)
        self.assertEqual(self.post(f"{self.gid}/resources/{rid}/delete/").status_code, 200)

    def test_a_member_who_left_cannot_upload_or_delete(self):
        self.as_user(self.u2)
        rid = self.upload().json()["resource"]["id"]
        GroupMember.objects.filter(group_id=self.gid, user=self.u2).update(status="left")
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.post(f"{self.gid}/resources/{rid}/delete/").status_code, 403)

    def test_outsiders_cannot_upload(self):
        self.as_user(self.u3)
        self.assertEqual(self.upload().status_code, 403)

    def test_type_and_size_checks(self):
        self.assertEqual(self.upload("a.txt").status_code, 400)
        self.assertEqual(self.upload("a.pdf", b"hello").status_code, 400)            # not a real PDF
        self.assertEqual(self.upload("a.pdf", b"").status_code, 400)
        self.assertEqual(self.upload("a.pdf", b"%PDF-" + b"0" * MAX_BYTES).status_code, 413)
        self.assertEqual(self.client.post(f"{BASE}{self.gid}/resources/").status_code, 400)
        self.assertEqual(self.files(), [])

    def test_no_limit_on_number_of_files(self):
        StudyGroup.objects.filter(pk=self.gid).update(resources=[
            {"id": f"{i:032x}", "name": "a.pdf", "size": 1, "uploaded": "2026-12-12"} for i in range(20)])
        r = self.upload()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.files()), 21)

    def test_outsiders_cannot_list_or_download(self):
        rid = self.upload().json()["resource"]["id"]
        self.as_user(self.u3)
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/resources/").status_code, 403)
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/resources/{rid}/").status_code, 403)

    def test_bad_or_unknown_file_ids(self):
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/resources/abc/").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}{self.gid}/resources/{'a' * 32}/").status_code, 404)

    def test_delete_removes_list_entry_and_file(self):
        rid = self.upload().json()["resource"]["id"]
        path = Path(TMP) / "group_resources" / str(self.gid) / f"{rid}.pdf"
        self.assertEqual(self.post(f"{self.gid}/resources/{rid}/delete/").status_code, 200)
        self.assertEqual(self.files(), [])
        self.assertFalse(path.exists())
        self.assertEqual(self.post(f"{self.gid}/resources/{rid}/delete/").status_code, 404)