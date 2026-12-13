import json

from django.core.management.base import BaseCommand, CommandError

from studygroups.results_views import clean, results_path
from universities.models import University


class Command(BaseCommand):
    help = "Check data/results.json and say which entries the site would ignore or hide."

    def handle(self, *args, **opts):
        p = results_path()
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            raise CommandError(f"{p} does not exist.")
        except ValueError as e:
            raise CommandError(f"Not valid JSON: {e}")
        items = raw.get("results") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise CommandError('Expected {"results": [ ... ]}.')
        names = set(University.objects.values_list("short_name", flat=True))
        good = 0
        for i, r in enumerate(items, 1):
            ok = clean([r])
            if not ok:
                self.stdout.write(self.style.ERROR(f"#{i}: ignored (needs university, title and published as YYYY-MM-DD)"))
                continue
            good += 1
            if ok[0]["university"] not in names:
                self.stdout.write(self.style.WARNING(f"#{i}: '{ok[0]['university']}' is not a university short name, so nobody will see it"))
            if isinstance(r.get("url"), str) and r["url"].strip() and not ok[0]["url"]:
                self.stdout.write(self.style.WARNING(f"#{i}: url must start with http:// or https://, so it was dropped"))
        self.stdout.write(f"{good} of {len(items)} entries are valid.")