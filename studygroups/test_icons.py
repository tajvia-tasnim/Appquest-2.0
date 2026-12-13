from pathlib import Path

from django.test import SimpleTestCase

from . import icons
from .models import ICON_COUNT as MODEL_ICON_COUNT

ICON_DIR = Path(__file__).resolve().parent / "static" / "studygroups" / "icons"


class IconTests(SimpleTestCase):
    def test_every_icon_has_a_light_and_a_dark_file(self):
        for i in range(icons.ICON_COUNT):
            for kind in ("light", "dark"):
                self.assertTrue((ICON_DIR / f"icon-{i}-{kind}.svg").is_file(), f"missing icon-{i}-{kind}.svg")

    def test_icon_count_matches_the_database_rule(self):
        self.assertEqual(icons.ICON_COUNT, MODEL_ICON_COUNT)

    def test_valid_icon(self):
        self.assertTrue(icons.valid_icon(0))
        self.assertTrue(icons.valid_icon(9))
        self.assertFalse(icons.valid_icon(10))
        self.assertFalse(icons.valid_icon(-1))
        self.assertFalse(icons.valid_icon("3"))
        self.assertFalse(icons.valid_icon(True))

    def test_icon_urls(self):
        u = icons.icon_urls(3)
        self.assertTrue(u["light"].endswith("/studygroups/icons/icon-3-light.svg"))
        self.assertTrue(u["dark"].endswith("/studygroups/icons/icon-3-dark.svg"))
