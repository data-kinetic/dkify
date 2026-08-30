"""erosion.py — 006 post-LOE revenue erosion projection (C2/C3).  [CITED][EVAL]

The only modelled value in the system: a 3-year post-LOE revenue curve = anchor revenue × the cited
erosion benchmark (FDA Generic Competition & Drug Prices for small molecules; IQVIA Institute
biosimilar data for biologics), keyed to the filer count (more filers ⇒ faster erosion). It is
ALWAYS labelled ESTIMATED, names its benchmark, discloses its assumption, and re-derives byte-equal —
it is NEVER CONFIRMED. No filer signal or no anchor revenue ⇒ GAP (no benchmark applies), no curve.
"""
from __future__ import annotations

from . import ci_lib as L

_BENCH = None


def _bench():
    global _BENCH
    if _BENCH is None:
        _BENCH = L.read_json(L.PROJECT / ".ci" / "data" / "benchmarks" / "erosion.json")
    return _BENCH


def _tier(n: int) -> str:
    return "4_plus" if n >= 4 else "2_3" if n >= 2 else "1"


_CAVEAT = ("modelled decay begins at the cited US effective-LOE (the settlement-adjusted generic-entry "
           "date where the 10-K discloses one, else the earliest patent expiry — patent expiry is not a "
           "guarantee of when generics actually launch); the shape, not the calendar, is the estimate")


def _drug_caveat(molecule, modality, effective_loe, settlement_adjusted, filer_count):
    """A drug-SPECIFIC erosion caveat (was one identical sentence per modality branch on 310/97 drugs):
    names THIS drug's curve-start date, whether it was settlement-adjusted, and the filer count that shapes it."""
    bio = "biosimilar" if modality == "biologic" else "generic"
    book = "Purple" if modality == "biologic" else "Orange"
    basis = ("the settlement-adjusted entry date the 10-K discloses" if settlement_adjusted
             else "the earliest cited patent expiry (not a guarantee of when generics actually launch)")
    fc = f"{filer_count} cited {bio} filer(s)" if filer_count else f"the {bio} benchmark"
    return (f"{molecule}'s curve decays from {effective_loe} — {basis} — shaped by {fc} on the FDA "
            f"{book} Book reference-erosion benchmark; the shape, not the calendar, is the estimate")


# Residual-protection floor: a defended brand (pediatric exclusivity / method-of-use patent still cited
# in the exclusivity basis) does NOT collapse to the most-aggressive 4+-filer shape (16% retention ≈ 84%
# year-1 loss). When the effective-LOE basis still notes residual protection, cap year-1 erosion at this
# floor so the modelled curve stays defensible. Generic + cited (carried in the assumption), no per-drug magic.
_DEFENDED_YEAR1_RETENTION_FLOOR = 0.35    # = the 2-3-filer year-1 retention (next benchmark tier up); a
#                                           method-of-use/pediatric-defended brand keeps at least this much


def project(target_id, molecule, modality, anchor, filer_count, effective_loe, caveat=None,
            settlement_adjusted=False, segment=None, first_biosimilar=None,
            cms_proxy=None, residual_protection=False):
    mid = molecule.replace("/", "_")
    key = "biologic" if modality == "biologic" else "small_molecule"
    # (b) Re-anchor: prefer the disclosed (per-product 10-K) anchor; where it's GAP but a CMS proxy is
    # present, use it as an EXPLICITLY-LABELLED "US public-payer lower bound" so the curve renders instead
    # of going GAP. The CMS number is a lower bound (excludes commercial + ex-US) — labelled, not silent.
    anchor_basis = None
    if anchor:
        anchor_basis = "disclosed_revenue"
    elif cms_proxy:
        anchor = cms_proxy
        anchor_basis = "cms_us_public_payer_lower_bound"
    gap = {"target_id": target_id, "molecule": molecule, "curve": [], "label": "GAP",
           "unlock": "needs a cited filer count + anchor revenue (disclosed 10-K or CMS public-payer proxy)",
           "filer_count": filer_count,
           "effective_loe": effective_loe,
           "caveat": caveat or _drug_caveat(molecule, modality, effective_loe, settlement_adjusted, filer_count)}
    if not anchor or not filer_count:
        return gap
    b = _bench()[key]
    retained = list(b["retained_by_filers"][_tier(filer_count)])
    # (c) Sanity-cap: don't apply the most-aggressive 4+-filer shape to a brand with cited residual
    # (pediatric / method-of-use) protection — lift year-1 retention to a defensible floor (and keep the
    # tail monotone so later years never exceed year 1). Cited via the assumption string; carried, not magic.
    capped = False
    if residual_protection and retained and retained[0] < _DEFENDED_YEAR1_RETENTION_FLOOR:
        retained[0] = _DEFENDED_YEAR1_RETENTION_FLOOR
        for i in range(1, len(retained)):
            retained[i] = min(retained[i], retained[i - 1])    # keep the decay monotone after the cap
        capped = True
    # (a) Curve year-0 = the actual cliff date. For a retention biologic (biosimilars already approved),
    # erosion begins at the cited first_biosimilar date, NOT the as_of (which would render a 0-month cliff).
    curve_start = effective_loe
    if key == "biologic" and segment == "retention" and first_biosimilar:
        curve_start = first_biosimilar[:7]
    curve = [{"year": 0, "musd": round(anchor)}]
    for i, r in enumerate(retained, 1):
        curve.append({"year": i, "musd": round(anchor * r)})
    assumption = (f"{key}: brand revenue retained {retained} of pre-LOE at year 1/2/3 with "
                  f"{_tier(filer_count).replace('_', '-')} filers ({b['source'].split(';')[0]})")
    if anchor_basis == "cms_us_public_payer_lower_bound":
        assumption += "; anchor = CMS US public-payer spend (lower bound — excludes commercial + ex-US)"
    if capped:
        assumption += (f"; year-1 retention floored at {_DEFENDED_YEAR1_RETENTION_FLOOR} — residual cited "
                       f"protection still in force in the LOE basis (a future-dated settlement / pediatric / "
                       f"method-of-use exclusivity), so the 4+-filer shape is not applied")
    return {
        "target_id": target_id, "molecule": molecule,
        "modality": key, "filer_count": filer_count, "effective_loe": effective_loe,
        "curve_start": curve_start,                          # year-0 = the cited cliff date (first_biosimilar for retention)
        "anchor_musd": round(anchor),
        "anchor_basis": anchor_basis,                        # 'disclosed_revenue' | 'cms_us_public_payer_lower_bound'
        "retained_by_year": retained,
        "year1_floored": capped,                             # True when the residual-protection cap was applied
        "curve": curve,
        "benchmark": {"ref": b["citation"], "source": b["source"], "label": b["label"]},
        "assumption": assumption,
        "metric_id": f"erosion_{mid}",
        "caveat": caveat or _CAVEAT,
        "settlement_adjusted": bool(settlement_adjusted),
        "label": "ESTIMATED",
    }


def projections(cfg) -> dict:
    from . import stages
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    threats = L.read_json(ao / "threats.json") if (ao / "threats.json").exists() else {}
    excl = {r["target_id"]: r for r in L.read_jsonl(ao / "exclusivity.jsonl")} \
        if (ao / "exclusivity.jsonl").exists() else {}
    as_of_ym = str(L.as_of(cfg))[:7]                         # pinned reference month (2026-06) for the date gate
    out = {}
    for m in stages.load_universe(cfg):
        if not stages.geo_allowed(m["hq_country"]):
            continue
        tid = stages._tid(m)
        anchor = stages._rev_of(m)
        fc = (threats.get(tid) or {}).get("filer_count", 0)
        ex = excl.get(tid) or {}
        # CMS US public-payer spend proxy (when per-product 10-K revenue is GAP) — a cited lower bound.
        cms_proxy = (m.get("us_payer_spend") or {}).get("us_payer_spend_musd")
        # Residual (post-composition) protection is CITED in the exclusivity basis: a disclosed settlement
        # that DELAYS entry, or a CONFIRMED method-of-use / pediatric protection. Such a defended brand does
        # not collapse to the most-aggressive 4+-filer shape. Generic + cited (read off the basis, no magic).
        # A protection only DEFENDS the brand while it is still in force — date-gated against the pinned as_of.
        # This now gates the SETTLEMENT too: an earlier disclosed settlement whose entry date is already PAST
        # (Entresto: US generics entered Q3 2025) is NOT a defense — the brand is already eroding, so it must
        # not floor year-1 retention up. (Dropped the unconditional settlement_adjusted, which both wrongly
        # floored already-entered drugs and named a non-existent pediatric protection in the rationale.) A
        # FUTURE settlement (Opdivo 2028) is still caught by the date-gated any() below and correctly floors.
        residual = any(
            b.get("label") == "CONFIRMED" and b.get("date") and b["date"] > as_of_ym
            and b.get("type") in ("us_generic_entry_settlement", "us_method_of_use_patent",
                                   "us_pediatric_exclusivity")
            for b in (ex.get("basis") or []))
        out[tid] = project(tid, m["molecule"], m.get("modality"), anchor, fc, ex.get("effective_loe"),
                           caveat=ex.get("caveat"), settlement_adjusted=ex.get("settlement_adjusted"),
                           segment=m.get("segment"), first_biosimilar=m.get("first_biosimilar"),
                           cms_proxy=cms_proxy, residual_protection=residual)
    return out


def stage_erosion(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "erosion.json", projections(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for r in list(projections(cfg).values())[:8]:
        c = r.get("curve")
        tail = f"{c[0]['musd']}→{c[-1]['musd']}" if c else "GAP"
        print(f"  {r['target_id']:22} filers={r['filer_count']!s:>3} {r['label']:9} {tail}")
