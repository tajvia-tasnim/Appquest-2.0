import codecs
import json
import shutil
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from . import results_views as rv

GOOD = {"university": "DU", "title": "A unit result", "published": "2026-12-10", "url": "https://x.com/r.pdf"}


class ResultsApiTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data").mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ov = override_settings(BASE_DIR=self.tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        rv._cache.update(sig=None, items=[])

    def put(self, text):
        (self.tmp / "data" / "results.json").write_text(text, encoding="utf-8")

    def get(self):
        r = self.client.get("/api/results/")           # public: no login needed
        self.assertEqual(r.status_code, 200)
        return r.json()["results"]

    def test_valid_entries_newest_first_and_bad_ones_dropped(self):
        old = dict(GOOD, university="BUET", published="2026-11-01")
        bad = [{"university": "DU", "published": "2026-12-10"},                       # no title
               dict(GOOD, published="10-12-2026"), dict(GOOD, published="2026-02-30"),
               "text", dict(GOOD, university="")]
        self.put(json.dumps({"results": [old, GOOD, dict(GOOD, university="RU", url="javascript:alert(1)")] + bad}))
        got = self.get()
        self.assertEqual([r["university"] for r in got], ["DU", "RU", "BUET"])
        self.assertEqual(got[1]["url"], "")                 # unsafe link removed

    def test_missing_file_is_an_empty_list(self):
        self.assertEqual(self.get(), [])

    def test_broken_json_does_not_crash_and_a_fix_shows_up(self):
        self.put("{ oops")
        self.assertEqual(self.get(), [])
        self.put(json.dumps({"results": [GOOD]}))
        self.assertEqual(len(self.get()), 1)

    def test_file_saved_with_bom_still_works(self):
        (self.tmp / "data" / "results.json").write_bytes(codecs.BOM_UTF8 + json.dumps({"results": [GOOD]}).encode())
        self.assertEqual(len(self.get()), 1)