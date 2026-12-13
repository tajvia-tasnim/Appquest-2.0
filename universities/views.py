from decimal import Decimal, InvalidOperation
from django.db import DatabaseError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET
from .models import Circular, EligibilityRule, UnitFee

GROUPS = {"science", "commerce", "arts"}
RULE_FIELDS = ["min_ssc", "min_hsc", "min_combined", "min_pcm_total",
               "min_each_pcm", "min_english", "min_pcme_total", "min_biology"]


def at_least(minimum, value):
    # no minimum = pass; a minimum but no student value = fail
    return minimum is None or (value is not None and value >= minimum)


def meets(r, s):
    pcm = [s["math"], s["physics"], s["chemistry"]]
    has_pcm = all(v is not None for v in pcm)
    has_pcme = has_pcm and s["english"] is not None
    return (
        at_least(r.min_ssc, s["ssc"])
        and at_least(r.min_hsc, s["hsc"])
        and at_least(r.min_combined, s["ssc"] + s["hsc"])
        and at_least(r.min_pcm_total, sum(pcm) if has_pcm else None)
        and at_least(r.min_each_pcm, min(pcm) if has_pcm else None)
        and at_least(r.min_english, s["english"])
        and at_least(r.min_pcme_total, sum(pcm) + s["english"] if has_pcme else None)
        and at_least(r.min_biology, s["biology"])
    )


def taka(x):
    return "৳" + format(int(x), ",")


def fee_text(rows):
    """Short text for the card. Centre fees show a range, stage fees show 'now + later'."""
    if not rows:
        return None
    amounts = [r.fee_bdt for r in rows]
    if len(rows) > 1 and rows[0].kind == "stage":
        return f"{taka(amounts[0])} now + {taka(sum(amounts[1:]))} later"
    lo, hi = min(amounts), max(amounts)
    return taka(lo) if lo == hi else f"{taka(lo)}–{format(int(hi), ',')}"


def iso(d):
    return d.isoformat() if d else None


def nice(d):
    # 12 Dec 2026 (built by hand so it also works on Windows)
    return f"{d.day} {d.strftime('%b %Y')}" if d else None


def apply_text(start, end):
    if start and end:
        return f"{nice(start)} – {nice(end)}"
    return nice(start or end)


def eligible(request):
    group = request.GET.get("group")
    if group not in GROUPS:
        return JsonResponse({"error": "group must be science, commerce or arts"}, status=400)

    s = {}
    for k in ["ssc", "hsc", "math", "physics", "chemistry", "english", "biology"]:
        raw = request.GET.get(k)
        try:
            s[k] = Decimal(raw) if raw not in (None, "") else None
        except InvalidOperation:
            return JsonResponse({"error": k + " must be a number"}, status=400)
        if s[k] is not None and not s[k].is_finite():                              # new
            return JsonResponse({"error": k + " must be a number"}, status=400)
    if s["ssc"] is None or s["hsc"] is None:
        return JsonResponse({"error": "ssc and hsc are required"}, status=400)

    rules = EligibilityRule.objects.filter(group_name=group).select_related("unit__university")
    good = [r for r in rules if meets(r, s)]

    groups_by_unit = {}
    for gr in EligibilityRule.objects.filter(unit_id__in=[r.unit_id for r in good]):
        groups_by_unit.setdefault(gr.unit_id, []).append(gr.group_name)

    fees_by_unit = {}
    try:
        for f in UnitFee.objects.filter(unit_id__in=[r.unit_id for r in good]).order_by("sort_order", "id"):
            fees_by_unit.setdefault(f.unit_id, []).append(f)
    except DatabaseError:
        fees_by_unit = {}      # the unit_fees table is not created yet (05_fixes.sql not run): show the plain fee

    unis = {}
    for r in sorted(good, key=lambda r: r.unit_id):
        u, uni = r.unit, r.unit.university
        entry = unis.setdefault(uni.id, {
            "short_name": uni.short_name,
            "full_name": uni.full_name,
            "type": uni.type,
            "website": uni.website,
            "status": uni.status,
            "order": uni.display_order,
            "units": [],
            "circulars": [],
        })
        entry["units"].append({
            "id": u.id,
            "name": u.name,
            "session_year": u.session_year,
            "fee": float(u.fee_bdt) if u.fee_bdt is not None else None,
            # fee lines per centre or per payment stage (empty for most units)
            "fees": [{"label": f.label, "fee": float(f.fee_bdt), "kind": f.kind} for f in fees_by_unit.get(u.id, [])],
            "fee_display": fee_text(fees_by_unit.get(u.id, [])),
            # ready-to-show text (null when empty, so the front end shows a dash)
            "apply_display": apply_text(u.application_start, u.application_end),
            "admit_card_display": nice(u.admit_card_date),
            "exam_display": u.exam_date_text or nice(u.exam_date),
            # real dates, for sorting and the calendar
            "application_start": iso(u.application_start),
            "application_end": iso(u.application_end),
            "admit_card_date": iso(u.admit_card_date),
            "exam_date": iso(u.exam_date),
            "requirements": u.requirements,
            "groups": sorted(groups_by_unit.get(u.id, [])),
            "minimums": {f: float(getattr(r, f)) for f in RULE_FIELDS if getattr(r, f) is not None},
        })

    # circular PDFs (the file itself is never loaded here, only its details)
    for c in Circular.objects.filter(university_id__in=list(unis)).defer("pdf"):
        unis[c.university_id]["circulars"].append({
            "id": c.id, "title": c.title, "year": c.session_year,
            "size_bytes": c.size_bytes, "uploaded": iso(c.uploaded_at.date()),
        })

    ordered = sorted(unis.values(), key=lambda x: x["order"])
    return JsonResponse({
        "published": [x for x in ordered if x["status"] == "published"],
        "coming_soon": [x for x in ordered if x["status"] == "coming_soon"],
    })


def _circular_response(pk, as_attachment):
    c = get_object_or_404(Circular, pk=pk)
    resp = HttpResponse(bytes(c.pdf), content_type="application/pdf")
    resp["Content-Disposition"] = content_disposition_header(as_attachment, c.filename or f"circular-{c.pk}.pdf")
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=300"
    return resp


@require_GET
def circular_download(request, pk):
    # saves the file to the computer
    return _circular_response(pk, True)


@require_GET
def circular_open(request, pk):
    # shows the PDF inside the browser tab
    return _circular_response(pk, False)
