"""revfix.py — repair drug revenues corrupted by patent-number / wrong-scale extraction.  [CITED]

The original revtable.extract() read 7-digit patent numbers and thousands-reported figures as
worldwide $millions, so ~25 drugs carried revenues of $100B–$8T (a patent number) or 1000× too
large (a thousands filer). This re-extracts EVERY universe drug that currently has a cited revenue
with the FIXED, patent-+scale-aware revtable, cross-checks each against the company's total revenue
(a single product can never out-earn its whole company — this catches whole-dollar filers too), and
rewrites filing.extraction in place (or clears it to GAP). It NEVER regresses a good value: when the
fixed extractor cannot re-parse a row the original (plausible) value is preserved.

  python3 .ci/bin/revfix.py            # dry-run: print every old→new change, write nothing
  doppler run -p dk-data-applications -c dev -- env SEC_USER_AGENT="dk admin@datakinetic.com" \
      python3 .ci/bin/revfix.py --apply
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L

UNI = L.ROOT / "run" / "discovered" / "universe.pipeline.json"
TRAJ = L.ROOT / "run" / "analysis" / "revenue_trajectory.json"
CEILING = 100_000          # $100B — no single product exceeds ~$32B/yr


def _company_totals():
    """ticker → total company revenue ($M), from the already-computed revenue_trajectory (a distinct XBRL
    fact, not the per-drug product line). Used only as an upper-bound sanity check, never as a value."""
    out = {}
    if TRAJ.exists():
        for d in json.loads(TRAJ.read_text()).values():
            tc, tk = d.get("total_company_revenue_musd"), d.get("ticker")
            # ignore a corrupted total (>= $100B): no real pharma company books that much, so such a value
            # is itself a whole-dollar/scale misparse and must not license an inflated per-drug figure.
            if tc and tk and float(tc) < CEILING:
                out[tk] = max(out.get(tk, 0), float(tc))
    return out


def _decide(old, new, total):
    """Return (action, value). value=None means GAP (clear the extraction)."""
    implausible = (old >= CEILING) or (total and old > total * 1.05)
    if new is not None:
        if total and new > total * 1.05:        # still impossible (e.g. whole-dollar filer) → GAP
            return ("GAP>total", None)
        if new >= 1000 and not total:           # a $1B+ "drug" from a company with no total revenue on record
            return ("GAP?big", None)            # is a whole-dollar/scale misparse (e.g. CPIX Vibativ $7,583M)
        if implausible:
            return ("FIX", new)
        if new < old / 100:                      # old was an unscaled thousands value 1000× too big
            return ("SCALE", new)
        return ("KEEP", old)                     # old already plausible and consistent
    # fixed extractor found nothing
    if implausible:
        return ("GAP", None)
    return ("KEEP", old)                         # preserve a good value revtable cannot re-parse (e.g. EUR spaces)


def run(apply=False):
    from . import revtable
    uni = L.read_json(UNI)
    mols = uni.get("molecules", [])
    totals = _company_totals()
    by_tkr = {}
    for m in mols:
        if (m.get("filing") or {}).get("extraction"):
            by_tkr.setdefault(m["ticker"], []).append(m)
    print(f"revfix: re-extracting {sum(len(v) for v in by_tkr.values())} cited-revenue drugs across "
          f"{len(by_tkr)} companies (dry-run={not apply}).", flush=True)
    changes, n_fix, n_scale, n_gap = [], 0, 0, 0
    for tkr, drugs in sorted(by_tkr.items()):
        total = totals.get(tkr)
        for m in drugs:
            old = float(m["filing"]["extraction"]["value_musd"])
            try:
                v, q = revtable.revenue_for(tkr, m["brand"], m.get("molecule"))
            except Exception:
                v, q = None, None
            # stale-peak fix: the fixed revtable returns the most-recent year. If the OLD pinned value is a
            # LATER cell in the same row (old > new AND old appears in the new quote), the old was the
            # OLDEST/peak year of a DECLINING brand (Humira $12.2B-2022 vs $3.1B-2024) → adopt the corrected
            # most-recent value.
            if v is not None and q and old > v * 1.15 and (f"{int(old):,}" in q or str(int(old)) in q) and v >= 5:
                action, val = "STALE", round(v, 1)
            else:
                action, val = _decide(old, v, total)
            if action == "KEEP":
                continue
            changes.append((tkr, m["brand"], old, val, action, total))
            if action in ("FIX", "SCALE", "STALE"):
                n_fix += action in ("FIX", "STALE")
                n_scale += action == "SCALE"
            else:
                n_gap += 1
            if apply:
                f = m["filing"]
                if val is None:
                    f.pop("extraction", None)
                    f.pop("source_excerpt", None)
                else:
                    f["source_excerpt"] = q
                    f["extraction"] = {"value_musd": round(val, 1), "unit": "USD_millions", "quote": q}
    changes.sort(key=lambda c: -(c[2] or 0))
    print(f"\n{'TICKER/BRAND':<26}{'OLD ($M)':>14}{'NEW ($M)':>13}  ACTION   (company total $M)")
    for tkr, brand, old, val, action, total in changes:
        news = f"{val:,.1f}" if val is not None else "GAP"
        print(f"{tkr+'/'+brand[:20]:<26}{old:>14,.0f}{news:>13}  {action:<9} {('%.0f'%total) if total else '—'}")
    print(f"\nrevfix: {len(changes)} changes — {n_fix} FIX (patent→real), {n_scale} SCALE (thousands→millions), "
          f"{n_gap} GAP (no clean figure). " + ("APPLIED." if apply else "DRY-RUN (use --apply)."))
    if apply:
        L.write_json(UNI, uni)
        print(f"revfix: wrote {UNI.relative_to(L.PROJECT)}")
    return changes


if __name__ == "__main__":
    run(apply="--apply" in sys.argv)
