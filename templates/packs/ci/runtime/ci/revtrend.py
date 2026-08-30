"""revtrend.py — 006 revenue trajectory, YoY & concentration (C2).  [CITED]

Is the franchise growing or declining, and how material is it to the company? The anchor revenue is
the substring-verified `extraction.value_musd`; the multi-year context + YoY live in the same filing
excerpt (a table row like "KYPROLIS 1,412 (6) % 1,503 7 % 1,403", or prose "…$13,338 million in 2024,
an increase of 9%"). We parse what is literally there and GAP the rest — never an invented prior year.
Concentration = product ÷ total company revenue (from company.json), both cited.
"""
from __future__ import annotations
import re

from . import ci_lib as L

_PCT = re.compile(r"\(?\s*(\d{1,3}(?:\.\d+)?)\s*\)?\s*%")          # "(6) %" or "9 %"
_NEG = re.compile(r"\(\s*\d{1,3}(?:\.\d+)?\s*\)\s*%")              # parenthesised → negative
_NUM = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{3,6})")
_PROSE = re.compile(r"(increase|decrease|decline|grew|fell)\s+(?:of\s+)?(\d{1,3}(?:\.\d+)?)\s*%", re.I)
# Japanese filings mark a DECLINE with △ / ▲ / ▼ (or 減/減少/マイナス), not a minus sign or an English word —
# "△9.2% CER" is MINUS 9.2%, not +9.2%. Without this the sign flips a decline into growth (Ninlaro).
_JP_NEG = re.compile(r"[△▲▼]\s*(\d{1,3}(?:\.\d+)?)\s*[%％]")
_JP_DOWN = re.compile(r"[△▲▼]|減少|減収|マイナス")
_YEAR = re.compile(r"^(?:19|20)\d{2}$")                           # a 4-digit year token, not a revenue figure


def _fig_in_quote(val, quote) -> bool:
    """Is the figure a LITERAL substring of its quote (the CONFIRMED bar)? Normalize thousands separators —
    a comma OR a space between two digits — so the European 20-F '1 198' and the US '8,400' both match their
    integer, while a narrative-rounded 'USD 6.7 billion' does NOT contain '6700' (→ ATTRIBUTED, not CONFIRMED)."""
    if val is None or not quote:
        return False
    qn = re.sub(r"(?<=\d)[ ,](?=\d)", "", str(quote))         # strip thousands separators between digits only
    return str(int(round(float(val)))) in qn


def _trend(anchor: float, excerpt: str) -> dict:
    """(yoy_growth or None, trajectory, series) from the excerpt. GAP-safe."""
    # Strip HTML entities first: a registered-trademark '&#174;' leaks a phantom '174' into the number scan
    # (REGN Praluent/Inmazeb/Evkeeza series became [262,174,241] etc.); decode them out before parsing.
    excerpt = re.sub(r"&#?\w+;", " ", excerpt or "")
    yoy = None
    jn = _JP_NEG.search(excerpt or "")
    pm = _PROSE.search(excerpt or "")
    if jn:                                                       # Japanese △/▲ decline marker → negative
        yoy = -float(jn.group(1)) / 100.0
    elif pm:
        v = float(pm.group(2)) / 100.0
        yoy = -v if pm.group(1).lower() in ("decrease", "decline", "fell") else v
    else:
        first_pct = _PCT.search(excerpt or "")
        if first_pct:
            v = float(first_pct.group(1)) / 100.0
            neg = (_NEG.match(excerpt[first_pct.start():first_pct.end() + 1] if excerpt else "")
                   or (excerpt and "(" in excerpt[max(0, first_pct.start() - 2):first_pct.start() + 1])
                   or (excerpt and bool(_JP_DOWN.search(excerpt))))
            yoy = -v if neg else v
    # series = revenue-scale numbers near the anchor (most-recent-first), de-duped, capped at 3.
    # Exclude 4-digit year tokens (2024/2025) and Japanese ¥億/円 figures (a different unit than the
    # USD anchor) so the series stays unit-consistent and doesn't manufacture a fake jump.
    series, seen = [], set()
    for mm in _NUM.finditer(excerpt or ""):
        n_str = mm.group(1)
        if _YEAR.match(n_str):
            continue
        nxt = (excerpt or "")[mm.end():mm.end() + 2]
        if nxt and nxt[0] in "億円":                            # a ¥ figure, not the USD anchor's scale
            continue
        n = int(n_str.replace(",", ""))
        if 0.2 * anchor <= n <= 5 * anchor and n not in seen:
            series.append(n); seen.add(n)
        if len(series) >= 3:
            break
    if anchor and (not series or series[0] != round(anchor)):
        series = [round(anchor)] + [n for n in series if n != round(anchor)]
        series = series[:3]
    # GEO-SPLIT guard: a product row like "Dupixent $13,187.0 $4,619.7 $17,806.7" is US + ex-US + worldwide
    # TOTAL for ONE year, not a 3-year series — if two of the figures sum (≈) to a third, it's a geography
    # split. Collapse to the total (the worldwide figure) so we don't manufacture a fake YoY trend from
    # regional columns. Keep only the total → single point, trajectory GAP (no invented trend).
    if len(series) >= 3:
        tot = max(series)
        rest = [n for n in series if n != tot]
        if len(rest) >= 2 and any(abs(rest[i] + rest[j] - tot) <= 0.02 * tot
                                  for i in range(len(rest)) for j in range(i + 1, len(rest))):
            series = [tot]
            yoy = None                                        # a geo split carries no year-over-year signal
    traj = ("growing" if (yoy or 0) > 0.02 else "declining" if (yoy or 0) < -0.02
            else "flat" if yoy is not None else "GAP")
    return {"yoy_growth": (round(yoy, 4) if yoy is not None else None),
            "trajectory": traj, "series": series}


# A gross alliance / co-promotion figure (one partner books the FULL co-promoted product line, e.g.
# BMS books all of Eliquis under its Pfizer alliance) over a SINGLE-filer total revenue denominator is
# a scope mismatch that OVERSTATES concentration. We can't know the exact filer share from here, so we
# DETECT the alliance generically (a flag/field on the revenue record, or alliance/co-promotion wording
# in any cited quote/excerpt) and carry an honest caveat — never fabricate a split.
_ALLIANCE_RX = re.compile(r"\balliance(?:s)?\b|\bco-?promot|\bco-?market|\bcollaboration revenue\b"
                          r"|\bprofit[\s-]*shar|\bjointly\b|\bco-?develop", re.I)


def _alliance_caveat(dr, *texts):
    """Generic alliance/co-promotion detection. Returns a caveat string when the drug revenue looks
    like a GROSS alliance figure (full co-promoted line) booked by a single filer, else None.
    Sources, in order: an explicit flag/field on the drug-revenue record, then alliance wording in any
    cited quote/excerpt. No per-drug hardcoding."""
    if isinstance(dr, dict):
        for k in ("alliance", "is_alliance", "co_promotion", "co_promoted", "gross_alliance"):
            if dr.get(k):
                partner = dr.get("alliance_partner") or dr.get("partner")
                who = f" ({partner})" if partner else ""
                return (f"gross alliance/co-promotion revenue{who} booked in full by the filer; "
                        "filer economic share is a fraction — concentration OVERSTATED vs single-filer total")
        af = dr.get("alliance_note") or dr.get("revenue_basis")
        if isinstance(af, str) and _ALLIANCE_RX.search(af):
            return (f"alliance/co-promotion revenue ({af.strip()[:80]}); booked gross by the filer — "
                    "concentration OVERSTATED vs single-filer total revenue")
    for t in texts:
        if isinstance(t, str) and _ALLIANCE_RX.search(t):
            return ("drug line cited as alliance/co-promotion revenue, booked gross by the filer; "
                    "filer economic share is a fraction — concentration OVERSTATED vs single-filer total")
    return None


def _drug_revenue(cfg):
    """006v2 — DRUG product-revenue enrichment (enrich_ci.py, the 10-K MD&A PRODUCT table). Per target.
    This is the DRUG's revenue — NEVER the company total (that lives in company.json)."""
    p = L.PROJECT / ".ci" / "run" / "enrichment" / "drug_revenue.json"
    return L.read_json(p) if p.exists() else {}


def trajectories(cfg) -> dict:
    from . import stages, successor
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    companies = L.read_json(ao / "company.json") if (ao / "company.json").exists() else {}
    drugrev = _drug_revenue(cfg)
    pinned_succ = successor.load_pinned()                     # for the #24 co-development corroboration
    out = {}
    for m in stages.load_universe(cfg):
        if not stages.geo_allowed(m["hq_country"]):
            continue
        tid = stages._tid(m)
        mid = m["molecule"].replace("/", "_")
        anchor = stages._rev_of(m)
        f = m.get("filing", {})
        quote = (f.get("extraction") or {}).get("quote")
        # An anchor converted from a non-USD native figure (a Japanese EDINET 有価証券報告書 reports ¥, so
        # Rexulti's "¥331.3 billion" became ≈$2,209M at ≈150 JPY/USD) is an FX ESTIMATE, not a CONFIRMED
        # USD disclosure — carry that label + the FX basis through so the deck/page never present an
        # FX-converted figure as exact. jpdrugrev already stamps extraction.label ESTIMATED for ¥ figures.
        _fx, _native = f.get("fx"), f.get("value_native")
        _is_fx_est = bool(anchor) and (f.get("currency") or "USD") != "USD" and bool(_fx or (f.get("extraction") or {}).get("label") == "ESTIMATED")
        _fx_basis = (f"{_native} at {_fx} → ${int(round(anchor)):,}M (ESTIMATED)" if (_is_fx_est and _native and _fx) else None)
        # DRUG multi-year: prefer the dedicated product-table pull; else parse the filing excerpt.
        # A pinned entry is AUTHORITATIVE even when it carries a single year — its quote is the CORRECT product
        # line, whereas the universe filing excerpt may be the wrong row (AZN Lynparza's '$600M sales milestone'
        # / Soliris' '$10,981M intangible asset'). So when a pinned series exists, take its quote + series even
        # at length 1 (trajectory GAP — one year carries no YoY), instead of falling back to the milestone excerpt.
        dr = drugrev.get(tid)
        dr_series = (dr.get("drug_revenue_series") or []) if dr else []
        if dr_series:
            s = dr_series                                     # most-recent-first, DRUG product revenue
            yoy = round((s[0] - s[1]) / s[1], 4) if (len(s) >= 2 and s[1]) else None
            traj = (("growing" if yoy > 0.02 else "declining" if yoy < -0.02 else "flat")
                    if yoy is not None else "GAP")
            series_vals, quote = s, (dr.get("quote") or quote)
        else:
            t = _trend(anchor, f.get("source_excerpt") or "") if anchor else {"yoy_growth": None, "trajectory": "GAP", "series": []}
            yoy, traj, series_vals = t["yoy_growth"], t["trajectory"], t["series"]
        # concentration = DRUG revenue ÷ COMPANY total (two different things; the only place they meet).
        # Both are in the company's native reporting currency, so the ratio needs no FX.
        co = companies.get(m["ticker"]) or {}
        total = co.get("total_company_revenue_musd")
        currency = co.get("currency") or "USD"
        conc = (round(anchor / total, 4) if (anchor and total) else None)
        # A drug whose revenue EXCEEDS its own filer's total company revenue (concentration > 100%) is, by
        # construction, a GROSS GLOBAL / collaboration figure the filer does NOT book in full — e.g. Dupixent
        # global net sales ($17.8B = US $13.2B + ex-US $4.6B, the Sanofi/Regeneron alliance line) against
        # REGN's own $14.3B. A >100% single-filer ratio is nonsensical: GAP the ratio (never show 124%) and
        # carry the scope caveat instead of a fabricated number. The anchor stays (it is the real franchise
        # revenue at risk) but is flagged as a gross/alliance figure.
        conc_over = conc is not None and conc > 1.0
        if conc_over:
            conc = None
        # #24 — alliance/co-promotion scope check: a GROSS alliance numerator over a single-filer
        # denominator overstates concentration. Detect generically and footnote (never fabricate a split).
        # Only attach when there's an actual ratio to qualify (no number → nothing to overstate).
        conc_caveat = (f"{m['molecule']} revenue (${int(anchor):,}M) exceeds {m['ticker']}'s total company "
                       f"revenue (${int(total):,}M) — this is a GROSS GLOBAL / collaboration (alliance) figure "
                       f"the filer books only a fraction of; a single-filer concentration ratio is not "
                       f"meaningful here (filer's booked share needed)") if conc_over else (
                       _alliance_caveat(dr, quote, f.get("source_excerpt") or "") if conc is not None else None)
        # Co-development corroboration: the 10-K product line rarely carries the word "alliance", but a
        # CITED collaborator-role pipeline asset in the same franchise (sponsor_role=='collaborator')
        # signals a partnership structure. When concentration is also material, flag the scope to VERIFY
        # (conditional, never an assertion) — fires on co-promoted lines (Eliquis→milvexian), not on a
        # wholly-owned mega-product (Keytruda). Generic; no per-drug hardcoding.
        if conc_caveat is None and conc is not None and conc >= 0.15:
            codev = any((s.get("sponsor_role") == "collaborator" or s.get("role") == "collaborator")
                        for s in pinned_succ.get(tid, []))
            if codev:
                conc_caveat = (f"this franchise has a CITED co-developed (collaboration) pipeline asset, "
                               f"indicating a partnership structure; if {m['molecule']} revenue is itself "
                               f"co-promoted/alliance revenue booked gross by the filer, the "
                               f"{round(conc * 100, 1)}% single-filer concentration is OVERSTATED — verify "
                               f"the revenue scope (filer share vs gross alliance line)")
        out[tid] = {
            "target_id": tid, "molecule": m["molecule"], "ticker": m["ticker"],
            "anchor_musd": anchor, "anchor_cit": f"rev_{mid}", "anchor_quote": quote,
            "yoy_growth": yoy, "trajectory": (traj if series_vals else "GAP"),
            "series": [{"musd": v, "cit": f"rev_{mid}"} for v in series_vals],
            "concentration_pct": conc,
            "concentration_metric": (f"concentration_{mid}" if conc is not None else None),
            "concentration_unlock": ("filer's BOOKED share of the gross alliance/collaboration revenue (10-K "
                                     "collaboration-revenue note)" if conc_over else
                                     None if conc is not None else "10-K/annual-report total company-revenue line"),
            # when set, concentration_pct (and any SOM anchor read from it) is an OVERSTATED upper bound,
            # not a clean single-filer ratio — present it with this footnote, not as exact.
            "concentration_caveat": conc_caveat,
            "concentration_scope": ("gross-global-alliance > single-filer total (ratio not meaningful)" if conc_over
                                    else "gross-alliance-over-single-filer (overstated)" if conc_caveat
                                    else "single-filer" if conc is not None else None),
            "total_company_revenue_musd": total,             # COMPANY total — the denominator, labelled
            "currency": currency,                            # native reporting currency (drug + company)
            # prefer the rich pinned source (e.g. 'AZN 20-F 0001104659… Item 4 Sales by product, World column')
            # so per-item provenance is surfaced; else a generic form label — 20-F for a foreign filer (AZN/NVS),
            # 10-K for a US filer — never a wrong '10-K' on a 20-F company.
            "source": ((dr.get("source") if (dr and dr.get("source")) else None)
                       or f"{m['ticker']} {f.get('form') or ('20-F' if m.get('hq_country') not in (None, 'US', 'USA') else '10-K')} product table"),
            # an FX-converted anchor (¥→$) is ESTIMATED, with the native figure + rate disclosed; a USD
            # disclosure is CONFIRMED; no anchor is GAP.
            "anchor_basis": _fx_basis,
            # CONFIRMED only when the figure is a LITERAL substring of its quote; a company-stated figure that
            # the filing rounds in prose ('USD 6.7 billion' for $6,700M — Cosentyx/Entresto/Kisqali) is ATTRIBUTED,
            # not CONFIRMED (it's real and cited, but not substring-verifiable). FX-converted anchors stay ESTIMATED.
            "label": ("GAP" if not anchor else "ESTIMATED" if _is_fx_est
                      else "CONFIRMED" if _fig_in_quote(anchor, quote) else "ATTRIBUTED"),
        }
    return out


def stage_revtrend(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "revenue_trajectory.json", trajectories(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for r in list(trajectories(cfg).values())[:10]:
        print(f"  {r['target_id']:22} anchor={r['anchor_musd']!s:>8} yoy={r['yoy_growth']!s:>7} "
              f"{r['trajectory']:9} conc={r['concentration_pct']!s:>7}")
