"""Test runner used only by `python manage.py test`.

The partner's tables (universities, units, eligibility_rules) are created by the SQL files, not by
Django, so their models are "unmanaged" and a brand-new test database would not have them.
This runner lets Django create them for the temporary test database only. Your real database is
never touched."""
from django.apps import apps
from django.test.runner import DiscoverRunner


class ManagedModelsRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._unmanaged = [m for m in apps.get_models() if not m._meta.managed]
        for m in self._unmanaged:
            m._meta.managed = True

    def teardown_test_environment(self, **kwargs):
        for m in getattr(self, "_unmanaged", []):
            m._meta.managed = False
        super().teardown_test_environment(**kwargs)