"""Step 12: admission results. The team edits data/results.json; this serves it. No database table."""
import json
import logging
import re
from datetime import date
from pathlib import Path

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

log = logging.getLogger(__name__)
_cache = {"sig": None, "items": []}
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def results_path():
    return Path(settings.BASE_DIR) / "data" / "results.json"


def clean(raw):
    """Keep only well-formed entries (an entry with a bad date, no title, etc. is dropped)."""
    items = raw.get("results") if isinstance(raw, dict) else raw
    out = []
    if not isinstance(items, list):
        return out
    for r in items:
        if not isinstance(r, dict):
            continue
        uni, title, pub, url = r.get("university"), r.get("title"), r.get("published"), r.get("url") or ""
        if not (isinstance(uni, str) and uni.strip() and isinstance(title, str) and title.strip()):
            continue
        if not (isinstance(pub, str) and DATE.fullmatch(pub)):
            continue
        try:
            date.fromisoformat(pub)
        except ValueError:
            continue
        url = url.strip() if isinstance(url, str) else ""
        if url and not url.startswith(("http://", "https://")):
            url = ""
        out.append({"university": uni.strip(), "title": title.strip()[:150], "published": pub, "url": url})
    return out


def load():
    p = results_path()
    try:
        st = p.stat()
    except FileNotFoundError:
        return []
    sig = (st.st_mtime_ns, st.st_size)
    if _cache["sig"] != sig:                      # read the file again only when it changed
        _cache["sig"] = sig
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))    # utf-8-sig: Notepad's BOM is fine
        except (ValueError, OSError):
            log.exception("data/results.json could not be read; keeping the last good copy")
            return _cache["items"]
        _cache["items"] = sorted(clean(raw), key=lambda r: r["published"], reverse=True)
    return _cache["items"]


@require_GET
def results(request):
    resp = JsonResponse({"results": load()})
    resp["Cache-Control"] = "public, max-age=300"
    return resp