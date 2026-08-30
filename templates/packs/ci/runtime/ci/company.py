"""company.py — 006 company commercial & financial profile (C5).  [CITED]

Can the account fund services, and is the cliff material to them? We surface the company's cited
financial depth — total revenue + R&D intensity (substring-verified from the 10-K income statement,
already in the universe as `rd_intensity`) — plus the cliff's share of total revenue (a reproducible
metric) and the at-risk-portfolio rollup. Gross margin and an explicit "LOE acknowledged in filings"
flag need a 10-K Item-1A parse not in the snapshot → honest GAP + named unlock, never assumed.
"""
from __future__ import annotations
import re

from . import ci_lib as L

_NUM = re.compile(r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+)")


def _series(quote: str) -> list:
    """Cited multi-year revenue figures from the income-statement quote (substring; large $ only)."""
    return [int(n.replace(",", "")) for n in _NUM.findall(quote or "") if int(n.replace(",", "")) >= 1000]


def _financials(cfg):
    """006v2 — SEC XBRL COMPANY total-revenue enrichment (enrich_ci.py). Keyed by ticker. GAP-safe."""
    p = L.PROJECT / ".ci" / "run" / "enrichment" / "financials.json"
    return L.read_json(p) if p.exists() else {}


def _reports(cfg):
    """006v3 — DYNAMIC in-depth report analysis (report_analyze.py via Claude Max): cited total
    revenue + R&D + segments + LOE-acknowledged language, substring-verified. Keyed by ticker."""
    p = L.PROJECT / ".ci" / "run" / "enrichment" / "reports.json"
    return L.read_json(p) if p.exists() else {}


# Plausible ceiling for a single company's annual revenue in $M — no pharma company tops ~$120B, so a
# value above this is reported in a SMALLER unit (10-K income statements are in thousands, occasionally
# dollars) that the extractor stored raw. Correct $M values are all well below it, so they are untouched.
_MUSD_CEILING = 150_000


def _to_musd(v):
    """Normalize a WHOLE-COMPANY revenue figure to millions. A figure above the plausible ceiling is in a
    smaller filing unit — scale down by 1000s (thousands→millions, dollars→millions) until it lands in the
    plausible band. Idempotent; leaves a correct $M value and None/0/non-numeric untouched. (Fixes the
    18-ticker units bug — JAZZ $4,267,586K → 4267.6, etc. A lone micro-cap reporting in dollars, e.g. CPIX,
    is only partially corrected by the ×1000 step and has no at-risk drug, so it drives no deck denominator.)"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return v
    if v <= 0:
        return v
    while v > _MUSD_CEILING:
        v /= 1000.0
    return round(v, 1)


def totals(cfg) -> dict:
    """{ticker: total_company_revenue_musd ($M, normalized)} via the SAME source ladder profiles() uses
    (dynamic report → SEC XBRL → rd-intensity quote). Exposed so the company ROLL-UP (stages.companies, an
    EARLIER stage that can't read company.json) sizes 'revenue at risk' on the same denominator cliff_share_pct
    uses, and can detect a gross-alliance drug whose revenue exceeds its whole filer (Dupixent vs REGN)."""
    from . import stages
    fin, rep = _financials(cfg), _reports(cfg)
    rd_by = {}
    for m in stages.load_universe(cfg):
        if m.get("rd_intensity") and m["ticker"] not in rd_by:
            rd_by[m["ticker"]] = m["rd_intensity"]
    out = {}
    for tkr in (set(fin) | set(rep) | set(rd_by)):
        rp, f, rd = rep.get(tkr), fin.get(tkr), rd_by.get(tkr)
        raw = ((rp or {}).get("total_revenue_musd") or (f or {}).get("total_company_revenue_musd")
               or (rd or {}).get("revenue_musd"))
        out[tkr] = _to_musd(raw) if raw else None
    return out


def profiles(cfg) -> dict:
    from . import stages
    uni = [m for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])]
    fin = _financials(cfg)
    rep = _reports(cfg)
    by_tkr = {}
    for m in uni:
        by_tkr.setdefault(m["ticker"], {"company": m["company"], "ticker": m["ticker"],
                                        "at_risk": [], "rd": None, "loe_disclosure": None})
        rev = stages._rev_of(m)
        proxy = (m.get("us_payer_spend") or {}).get("us_payer_spend_musd")
        by_tkr[m["ticker"]]["at_risk"].append({"molecule": m["molecule"], "rev": rev,
                                               "proxy": float(proxy) if proxy else None,
                                               "segment": m.get("segment", "cliff")})
        if not by_tkr[m["ticker"]]["rd"] and m.get("rd_intensity"):
            by_tkr[m["ticker"]]["rd"] = m["rd_intensity"]
        # a CITED, settled generic-entry date on any at-risk drug IS the company disclosing loss of
        # exclusivity in its own filing — capture it as the company-level LOE-acknowledgement fallback.
        ge = m.get("generic_entry")
        if isinstance(ge, dict) and ge.get("date") and ge.get("label") == "CONFIRMED" and not by_tkr[m["ticker"]]["loe_disclosure"]:
            by_tkr[m["ticker"]]["loe_disclosure"] = {"flag": True, "quote": ge.get("quote"), "source": ge.get("source")}
    out = {}
    for tkr, d in by_tkr.items():
        rd = d["rd"]
        f = fin.get(tkr)
        rp = rep.get(tkr)                                     # dynamic in-depth report (richest)
        # roll up over the CLIFF-segment molecules only (the heat-grid / cliff map shows the same set) — an
        # already-off-patent 'retention' molecule is not 'at risk'. And distinguish 0 from UNKNOWN: when no
        # cliff molecule carries a cited revenue, the at-risk total is a GAP (None), never a confident $0M.
        _cliff = [x for x in d["at_risk"] if x.get("segment", "cliff") == "cliff"]
        at_risk_n = len(_cliff)
        # COMPANY total revenue — source ladder, all WHOLE-COMPANY (never a drug):
        #   1. dynamic report analysis (cited + LOE + segments)  2. SEC XBRL  3. rd_intensity quote
        total = ((rp or {}).get("total_revenue_musd") or (f or {}).get("total_company_revenue_musd")
                 or (rd or {}).get("revenue_musd"))
        if rp and rp.get("revenue_series"):
            series = [{"fy": s.get("fy"), "musd": s["musd"]} for s in rp["revenue_series"]]
        elif (f or {}).get("company_revenue_series"):
            series = f["company_revenue_series"]
        else:
            series = [{"musd": v} for v in _series((rd or {}).get("quote_rev", ""))]
        currency = (rp or {}).get("currency") or (f or {}).get("currency") or "USD"
        source = (rp or {}).get("source") or (f or {}).get("source") or (rd or {}).get("source") or "dk universe rollup"
        flabel = (rp or {}).get("label") or (f or {}).get("label") or ("CONFIRMED" if rd else "GAP")
        rd_musd = (rp or {}).get("rd_musd") or (rd or {}).get("rd_musd")
        # Normalize every whole-company figure to $M (the extractor stored raw 10-K thousands/dollars). The
        # at-risk DRUG revenue (at_risk_total) is already in $M from drug extraction — never re-scale it.
        # CRITICAL: total, rd_musd and the series come from the SAME filing in the SAME unit, so they must be
        # scaled by the SAME factor — scaling total ÷1000 while leaving rd_musd (which sat below the ceiling)
        # gave a 1000× R&D-intensity (CPRX: 93,150 thousand → 15,815% of revenue). Carry the total's factor.
        _total_raw = total
        total = _to_musd(total)
        _scale = (total / _total_raw) if (_total_raw and total) else 1
        rd_musd = round(rd_musd * _scale, 1) if rd_musd else rd_musd
        series = [{**s, "musd": (round(s["musd"] * _scale, 1) if s.get("musd") else s.get("musd"))} for s in series]
        rd_int = (round(rd_musd / total, 3) if (rd_musd and total) else (rd or {}).get("intensity"))
        # Size 'revenue at risk' on the SAME basis the roll-up card uses (cited 10-K revenue, else the CMS
        # public-payer PROXY) so cliff_share_pct reconciles with cliff_rollup.revenue_at_risk_musd (they were
        # diverging — share counted CONFIRMED-only, the roll-up added proxies). EXCLUDE a gross-alliance line
        # that exceeds the company's OWN total (Dupixent $17.8B > REGN $14.3B is a Sanofi-collaboration figure
        # the filer books only a fraction of); counting it gross pushed cliff_share over 100%. The drug card
        # keeps the gross anchor with its caveat — it just can't inflate the company ratio.
        _excl_alliance, _cliff_vals = [], []
        for x in _cliff:
            v = x["rev"] if x["rev"] else x.get("proxy")
            if v is None:
                continue
            if total and x["rev"] and x["rev"] > total:
                _excl_alliance.append(x["molecule"])
                continue
            _cliff_vals.append(v)
        at_risk_total = round(sum(_cliff_vals), 1) if _cliff_vals else None
        # LOE acknowledged in the company's own filing — a cited flag (dynamic report), not a GAP. When the
        # prose extractor missed the sentence, fall back to a CITED settled generic-entry disclosure on an
        # at-risk drug (the 10-K naming the dated cliff IS the acknowledgement) — never leave it a false GAP.
        loe = (rp or {}).get("loe_acknowledged")
        if not (loe and loe.get("flag")) and d.get("loe_disclosure"):
            loe = d["loe_disclosure"]
        rec = {
            "ticker": tkr, "company": d["company"],
            "at_risk_molecules": at_risk_n,
            "revenue_at_risk_musd": at_risk_total,
            "revenue_at_risk_excludes": (_excl_alliance or None),   # gross-alliance drug(s) kept off the company ratio
            "total_company_revenue_musd": total,
            "currency": currency,
            "company_revenue_series": series,                 # COMPANY multi-year (NOT a drug series)
            "rd_musd": rd_musd, "rd_intensity": rd_int,
            "segments": (rp or {}).get("segments", []),       # cited business segments (depth)
            "gross_margin_pct": (rp or {}).get("gross_margin_pct"),
            # cliff_share = same-currency ratio (drug revenue ÷ company total) — no FX needed
            "cliff_share_pct": (round(at_risk_total / total, 4) if (total and at_risk_total) else None),
            "loe_acknowledged": (loe if loe else {"flag": None, "quote": None,
                                                  "unlock": "dynamic report analysis (report_analyze.py)"}),
            "form": (rp or {}).get("form"),
            "source": source,
            "label": flabel if total else "GAP",
        }
        if total:
            rec["metric_id"] = f"cliff_share_{tkr.lower()}"
            rec["rev_quote"] = (rp or {}).get("total_revenue_quote") or (rd or {}).get("quote_rev")
        out[tkr] = rec
    return out


def stage_company(cfg):
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "company.json", profiles(cfg))


if __name__ == "__main__":
    cfg = L.load_config()
    for r in list(profiles(cfg).values())[:8]:
        t = r.get("total_company_revenue_musd")
        print(f"  {r['ticker']:6} rev={t!s:>8} rd_int={r['rd_intensity']!s:>6} "
              f"cliff_share={r['cliff_share_pct']!s:>7} [{r['label']}]")
