"""enrich_ci.py — live acquisition that fills the snapshot's commercial-intelligence GAPs (006).

CRITICAL distinction (do NOT conflate): a COMPANY's total revenue is NOT a DRUG's revenue.
This pulls them from DIFFERENT sources and writes them to DIFFERENT, explicitly-named artifacts:

  1. financials.json[ticker]    — COMPANY total revenue, SEC XBRL companyfacts (whole company).
                                   Used ONLY for the Company card + the concentration DENOMINATOR.
  2. drug_revenue.json[tid]      — DRUG product revenue, the 10-K MD&A PRODUCT table (revtable.py).
                                   Used for the per-drug revenue trajectory + erosion anchor.
  3. labels.json[tid]            — first-approval date / drug age, openFDA Drugs@FDA (per drug).

Concentration is the ONE place they meet: drug_revenue ÷ company_total — a ratio of two different
things, labelled as such. Keyless (SEC_USER_AGENT only). GAP-safe: anything unfetchable stays absent
(the stage GAPs it) — never fabricated. Writes .ci/run/enrichment/*.json (pinned, netcache-backed).

  CI_LIVE_UNIVERSE=1 python3 .ci/bin/enrich_ci.py
"""
from __future__ import annotations
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from . import ci_lib as L

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"
AS_OF_YEAR = int(L.as_of(L.load_config())[:4])           # drug-age reference year = the run's as_of (advances)
REVENUE_CONCEPTS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                    "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                    "RevenuesNetOfInterestExpense", "HealthCareOrganizationRevenue")
ANNUAL_FORMS = ("10-K", "10-K/A", "20-F", "20-F/A", "40-F")
_NUM = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{3,6})")
_MAX_DRUG_MUSD = 100_000        # no single product is $100B+/yr — a larger "$M" figure is reported in thousands


def _get(url, headers=None, timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {"User-Agent": UA}),
                                  timeout=timeout).read()


def _cik_map():
    rows = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
    return {r["ticker"].upper(): str(r["cik_str"]).zfill(10) for r in rows.values()}


# us-gaap (10-K) + ifrs-full (20-F foreign filers: AZN/GSK/NVS) revenue concepts.
# Novartis tags net sales as ifrs-full/RevenueFromSaleOfGoods; GSK as ifrs-full/Revenue (GBP).
TAXONOMIES = (("us-gaap", REVENUE_CONCEPTS),
              ("ifrs-full", ("Revenue", "RevenueFromContractsWithCustomers", "RevenueFromSaleOfGoods")))


def company_revenue(cik):
    """COMPANY total-revenue series (annual), most-recent-first, in the filer's NATIVE currency.
    Returns (series, currency) or None. Currency stays native (USD/GBP/CHF/EUR) — concentration is a
    ratio computed against same-currency drug revenue, so no FX (and none is fabricated)."""
    for taxo, concepts in TAXONOMIES:
        for concept in concepts:
            try:
                d = json.loads(_get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{taxo}/{concept}.json"))
            except Exception:
                continue
            # prefer USD reporting where present, else the single native currency unit
            units = [u for u in d.get("units", {}) if len(u) == 3 and u.isalpha()]
            cur = "USD" if "USD" in units else (units[0] if units else None)
            if not cur:
                continue
            fy = {}
            for u in d["units"][cur]:
                if u.get("form") in ANNUAL_FORMS and u.get("start") and u.get("end"):
                    months = (int(u["end"][:4]) * 12 + int(u["end"][5:7])) - (int(u["start"][:4]) * 12 + int(u["start"][5:7]))
                    if 11 <= months <= 13:
                        fy[u["end"][:4]] = u["val"]
            if fy:
                years = sorted(fy, reverse=True)[:3]
                return ([{"fy": int(y), "musd": round(fy[y] / 1e6, 1)} for y in years], cur)
    return None


def drug_revenue(ticker, brand, anchor):
    """DRUG product revenue multi-year series from the 10-K MD&A PRODUCT table (revtable.py).
    Returns {series:[…most-recent-first], quote, source} or None. Substring-grounded by the quote."""
    from . import revtable
    try:
        latest, quote = revtable.revenue_for(ticker, brand)
    except Exception:
        return None
    if not quote:
        return None
    # Drop the interleaved year-over-year %-change tokens ("(4) %", "11 %") before reading the figures —
    # else a 3-digit YoY like "120 %" is mistaken for a revenue value. Then SCALE the raw cells to $M with
    # the same per-row rule revtable uses (a drug figure >= $100k-as-millions is reported in THOUSANDS, so
    # Jazz's "307,309" is $307.3M, not $307B). Without this the raw thousands figures don't match the $M
    # anchor's scale and the whole series was silently dropped (jazz/cprx came back empty).
    deyoy = re.sub(r"\(?\b\d{1,3}(?:\.\d+)?\b\)?\s*%", " ", quote)
    raw = [int(n.replace(",", "")) for n in _NUM.findall(deyoy)]
    if not raw:
        return None
    row_scale = 0.001 if max(raw) >= _MAX_DRUG_MUSD else 1.0
    nums = [round(n * row_scale) if row_scale == 1.0 else round(n * row_scale, 1) for n in raw]
    # multi-year series, most-recent-first (US 10-K convention → current year first). Keep figures within a
    # plausible intra-series ratio of the newest (drop a stray non-revenue number); cap at 3 years.
    base = nums[0]
    series, seen = [], set()
    for v in nums:
        if base and 0.2 * base <= v <= 5 * base and v not in seen:
            series.append(v); seen.add(v)
        if len(series) >= 3:
            break
    if not series:
        return None
    # Cross-validate the parse against the INDEPENDENT discovery anchor. A single product row's UNIT
    # (whole-dollars vs thousands vs millions vs ¥-millions) can't be read reliably in isolation, so a
    # series that disagrees with the cited anchor by >3x means the unit was misread — Cumberland's
    # "$ 7,583,531" is $7.58M not $7.58B; Takeda's "NINLARO 92,691" is ¥92.7bn ($618M) not $92.7B;
    # Exelixis "COMETRIQ 9,435" is $9.4M (anchor $13.9M) not $9.4B. GAP beats a 100x-wrong revenue, and
    # with NO anchor to validate against the unit is untrustworthy → GAP (the drug stays as the snapshot had it).
    if not anchor or not (0.33 <= series[0] / anchor <= 3.0):
        return None
    return {"drug_revenue_series": series, "quote": quote,
            "source": f"{ticker} 10-K MD&A product table", "label": "CONFIRMED"}


def drug_label(brand):
    """openFDA Drugs@FDA: earliest ORIGINAL approval (drug age) + approved-supplement count. Per drug."""
    try:
        url = f'https://api.fda.gov/drug/drugsfda.json?search=openfda.brand_name:"{urllib.parse.quote(brand)}"&limit=20'
        d = json.loads(_get(url))
    except Exception:
        return None
    first, suppl = None, 0
    for r in d.get("results", []):
        for s in r.get("submissions", []):
            if s.get("submission_status") != "AP":
                continue
            dt = s.get("submission_status_date")
            if s.get("submission_type") == "ORIG" and dt and (first is None or dt < first):
                first = dt
            if s.get("submission_type") == "SUPPL":
                suppl += 1
    if not first:
        return None
    return {"first_approval_date": f"{first[:4]}-{first[4:6]}",
            "drug_age_years": AS_OF_YEAR - int(first[:4]),
            "approved_supplements": suppl, "source": "openFDA Drugs@FDA", "label": "CONFIRMED"}


def main():
    from . import stages
    cfg = L.load_config()
    uni = [m for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])]
    out = L.PROJECT / ".ci" / "run" / "enrichment"
    cikm = _cik_map()

    # 1. COMPANY financials by ticker — SEC XBRL (incl. foreign 20-F filers in native currency),
    #    then merge the cited European-annual-report reference for non-SEC filers (Bayer/BI/Roche).
    eu_ref = L.read_json(L.PROJECT / ".ci" / "data" / "eu_financials.json") if (L.PROJECT / ".ci" / "data" / "eu_financials.json").exists() else {}
    financials, tickers = {}, sorted({m["ticker"] for m in uni})
    for i, tkr in enumerate(tickers):
        cik = cikm.get(tkr.upper())
        res = company_revenue(cik) if cik else None
        if res:
            series, cur = res
            financials[tkr] = {"company_revenue_series": series, "total_company_revenue_musd": series[0]["musd"],
                               "currency": cur, "source": f"SEC XBRL companyfacts CIK{cik} ({cur})", "label": "CONFIRMED"}
        elif tkr in eu_ref:                                   # non-SEC EU filer → cited annual report
            financials[tkr] = eu_ref[tkr]
        time.sleep(0.15)
        if (i + 1) % 10 == 0:
            print(f"  financials {i+1}/{len(tickers)} … {len(financials)} filled", flush=True)
    L.write_json(out / "financials.json", financials)
    print(f"financials (COMPANY total): {len(financials)}/{len(tickers)} companies", flush=True)

    # 2. DRUG product revenue + 3. labels, per drug
    drugrev, labels = {}, {}
    for i, m in enumerate(uni):
        tid = stages._tid(m)
        if (dr := drug_revenue(m["ticker"], m["brand"], stages._rev_of(m))):
            drugrev[tid] = dr
        if (lab := drug_label(m["brand"])):
            labels[tid] = lab
        time.sleep(0.05)
        if (i + 1) % 20 == 0:
            print(f"  drugs {i+1}/{len(uni)} … rev {len(drugrev)} · labels {len(labels)}", flush=True)
    L.write_json(out / "drug_revenue.json", drugrev)
    L.write_json(out / "labels.json", labels)
    print(f"drug_revenue (DRUG product): {len(drugrev)}/{len(uni)} · labels: {len(labels)}/{len(uni)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
