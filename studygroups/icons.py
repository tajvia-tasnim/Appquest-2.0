"""The 10 study-profile icons. icon_id (0-9) is what we store in study_profiles.

Every icon has two pictures in studygroups/static/studygroups/icons/:
  icon-<id>-light.svg  -> shown while the member is studying
  icon-<id>-dark.svg   -> shown while the member is resting / offline
"""
from django.templatetags.static import static

ICON_NAMES = [
    "Student boy", "Coder boy", "Scientist boy", "Teacher boy", "Bearded man",
    "Student girl", "Coder girl", "Scientist girl", "Teacher girl", "Girl in hijab",
]
ICON_COUNT = len(ICON_NAMES)


def valid_icon(icon_id):
    return isinstance(icon_id, int) and not isinstance(icon_id, bool) and 0 <= icon_id < ICON_COUNT


def icon_urls(icon_id):
    """{'light': '/static/...', 'dark': '/static/...'} for one icon id."""
    return {
        "light": static(f"studygroups/icons/icon-{icon_id}-light.svg"),
        "dark": static(f"studygroups/icons/icon-{icon_id}-dark.svg"),
    }
