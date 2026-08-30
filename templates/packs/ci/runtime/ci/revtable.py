"""revtable.py — per-drug revenue from a 10-K/20-F by parsing MD&A TABLES (T085).

The prose regex missed table cells (per-drug revenue lives in tables, not sentences). This
parses the HTML table structure: find the brand's row, take the largest figure (worldwide
total > regional). Substring-grounded: the row text + the figure are literal from the filing.

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/revtable.py BMY Eliquis
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"


def _get(url):
    from . import netcache
    return netcache.get(url, lambda: urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read().decode("utf-8", "replace"))


class _Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self._r, self._c = [], None, None

    def handle_starttag(self, t, a):
        if t == "tr":
            self._r = []
        elif t in ("td", "th"):
            self._c = ""

    def handle_endtag(self, t):
        if t in ("td", "th") and self._c is not None and self._r is not None:
            self._r.append(re.sub(r"\s+", " ", self._c).strip())
            self._c = None
        elif t == "tr" and self._r is not None:
            self.rows.append(self._r)
            self._r = None

    def handle_data(self, d):
        if self._c is not None:
            self._c += d


# A drug's revenue can NEVER be attributed from these rows / cells, even though a brand name and a
# big number coexist in them — they are the intellectual-property (patent) table, not the financials:
#   "SKYCLARYS U.S. 8,124,799 ... (Composition) 2029"  → 8,124,799 is a US PATENT NUMBER, not revenue.
# Patent rows carry a patent-title / claim-type + an expiry year + a jurisdiction, and NO money marker.
_PATENT_MARK = re.compile(
    r"composition of matter|\(composition\)|method(?:s)? of (?:treat|us|mak)|methods of treatment|"
    r"pharmaceutical composition|compositions?\b|formulations?|modulation of|treatment via|compounds and|"
    r"derivativ|\bof matter\b|polymorph|salt form|antibod|\bclaim", re.I)
# rows that are NOT product revenue even when they name the product + carry a big number: the patent/IP
# table (expiry year, no money marker), inventory / balance-sheet asset rows, exclusivity-date tables.
_NONREV_MARK = re.compile(
    r"finished goods|raw material|work[ -]?in[ -]?process|\binventor|intangible|amortiz|"
    r"completed technology|in-process research|goodwill|impairment|exclusivity|estimated minimum|"
    r"deferred|accrued|\bpayable|\breceivable|carrying (?:value|amount)", re.I)
_REV_MARK = re.compile(r"\$|revenue|net sales|product sales|,\s*net\b|sales of|net product|product revenue", re.I)
_EXPIRY_YEAR = re.compile(r"\b20\d{2}\b")
_MAX_DRUG_MUSD = 100_000        # no single product exceeds ~$32B/yr; a larger "revenue" is a misparse


def _scale_musd(html: str) -> float:
    """$-millions per table cell: 1.0 if the filing's statements are in millions, 0.001 if in thousands.
    Big-cap pharma files in millions; many specialty biotechs file in thousands (so a cell '678,455'
    is $678.5M, not $678B). Decided by the unit caption that dominates the filing's financial tables;
    defaults to millions (never rescales a millions filer)."""
    low = html.lower()
    th, mi = low.count("(in thousands"), low.count("(in millions")
    return 0.001 if (th >= 3 and th > mi) else 1.0


def extract(html: str, names):
    """Return (value_musd, row_quote) or (None, None). Scale-aware (millions vs thousands) and
    patent-table aware.

    `names` is a brand and/or INN — a filing may list a product under either (Eliquis vs
    apixaban). Matching both lifts coverage (T081) while staying literal: the returned figure
    is a real cell from the matched row (worldwide total = the largest geo column), so the
    value remains a verbatim substring of the source excerpt (anti-hallucination contract)."""
    if isinstance(names, str):
        names = [names]
    pats = [re.compile(rf"\b{re.escape(n)}\b", re.I) for n in names if n]
    scale = _scale_musd(html)
    p = _Rows()
    p.feed(html)
    best = None
    for r in p.rows:
        joined = " ".join(c for c in r if c)
        # Only clean tabular financial rows may attribute a figure to a product. Prose /
        # pipeline-description mega-rows (where a name and an unrelated number coexist) are
        # rejected — GAP beats a misattributed number (e.g. AZN's pipeline table put Imfinzi's
        # description text and a stray figure in one blob). A financial row is mostly numbers +
        # a short product name; a description is many words. Word-count discriminates the two
        # without dropping legitimately wide multi-year/region revenue rows.
        if len(re.findall(r"[A-Za-z]{3,}", joined)) > 14 or len(r) > 20:
            continue
        if not any(pat.search(joined) for pat in pats):
            continue
        # reject inventory / intangible / exclusivity rows outright — they are never product revenue.
        if _NONREV_MARK.search(joined):
            continue
        # reject the IP / patent table — its big number is a PATENT NUMBER, not revenue. Such a row carries
        # a claim-type and/or a patent-expiry year and NO money marker; a real revenue row has a $/net/sales.
        if not _REV_MARK.search(joined) and (_PATENT_MARK.search(joined) or _EXPIRY_YEAR.search(joined)):
            continue
        cells = []
        for cell in r:
            cl = cell.replace("$", "").replace(",", "").strip()
            if not re.fullmatch(r"\d{3,9}", cl):
                continue
            v = int(cl)
            if 1990 <= v <= 2099 and "," not in cell:        # bare year → skip
                continue
            cells.append((v, cell))
        if not cells:
            continue
        vals = [v for v, _ in cells]
        # a revenue-less row carrying >=2 seven-digit numbers is a PATENT list (e.g. CPIX Vibativ
        # "9,484,874 7,160,125 2,324,749"), not multi-year revenue → drop it (GAP beats a patent number).
        if not _REV_MARK.search(joined) and sum(1 for v in vals if v >= 1_000_000) >= 2:
            continue
        # Per-row unit inference (caption-independent, so exotic / foreign 20-F filings work without an
        # "(in thousands" header): no single product is $100B+, so a brand row whose largest figure is
        # >= $100k-as-millions is reported in THOUSANDS — scale the whole row down by 1000.
        row_scale = 0.001 if (scale == 0.001 or max(vals) >= _MAX_DRUG_MUSD) else 1.0
        pc = [(v * row_scale, cell) for v, cell in cells
              if v * row_scale < _MAX_DRUG_MUSD and ("," in cell or v * row_scale >= 200)]
        if not pc:
            continue
        sv = [x for x, _ in pc]
        # A strictly-MONOTONIC single-geo multi-YEAR series is listed most-recent-first (US 10-K
        # convention) → take the FIRST cell (current year), NOT the largest: the largest is the OLDEST/
        # peak year (the Humira $12.2B-in-2022 vs $3.1B-in-2024 trap, a ~4x overstatement on a declining
        # brand). A NON-monotonic row is a geo triple (US · ex-US · worldwide) → take the largest (worldwide).
        # EXCEPT: a row carrying interleaved year-over-year %-change tokens between the figures
        # ("307,309 (4) % 320,318 11 % 289,533") is a multi-YEAR series with YoY deltas listed most-
        # recent-first — even when non-monotonic (a real dip-then-recovery, e.g. Zepzelca) — so take the
        # FIRST figure (current year), never the max (an older/peak year). The %-tokens are the tell that
        # the columns are YEARS, not geographies.
        has_yoy = len(sv) >= 2 and len(re.findall(r"\(?\b\d{1,3}(?:\.\d+)?\b\)?\s*%", joined)) >= 1
        mono = len(sv) >= 2 and (all(sv[i] < sv[i + 1] for i in range(len(sv) - 1))
                                 or all(sv[i] > sv[i + 1] for i in range(len(sv) - 1)))
        row_val, row_cell = pc[0] if (mono or has_yoy) else max(pc, key=lambda x: x[0])
        if best is None or row_val > best[0]:
            best = (row_val, joined, row_scale)
    if best:
        vm, joined, rs = best
        raw = int(round(vm / rs))                             # the literal cell as written in the filing
        if f"{raw:,}" in joined or str(raw) in joined:
            return (round(vm, 1) if rs != 1.0 else vm, joined)
    return (None, None)


# self-contained CIK + latest-filing lookup (so the CLI takes just TICKER BRAND)
def _cik(ticker):
    for row in json.loads(_get("https://www.sec.gov/files/company_tickers.json")).values():
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10)
    return None


def _latest_doc(cik):
    r = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]["recent"]
    for form, acc, doc in zip(r["form"], r["accessionNumber"], r["primaryDocument"]):
        if form in ("10-K", "20-F"):
            return acc, doc, form
    return None, None, None


_CACHE: dict = {}


def filing_html(ticker):
    """Cached (accession, form, html) for a ticker's latest annual filing."""
    if ticker in _CACHE:
        return _CACHE[ticker]
    cik = _cik(ticker)
    if not cik:
        _CACHE[ticker] = (None, None, None)
        return _CACHE[ticker]
    acc, doc, form = _latest_doc(cik)
    if not doc:
        _CACHE[ticker] = (None, None, None)
        return _CACHE[ticker]
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
    try:
        _CACHE[ticker] = (acc, form, _get(url))
    except Exception:
        _CACHE[ticker] = (None, None, None)
    return _CACHE[ticker]


def revenue_for(ticker, brand, inn=None):
    """Worldwide product revenue from the latest 10-K/20-F, matched by brand OR INN (T081)."""
    acc, form, html = filing_html(ticker)
    return extract(html, [brand, inn]) if html else (None, None)


if __name__ == "__main__":
    tk, brand = sys.argv[1], sys.argv[2]
    inn = sys.argv[3] if len(sys.argv) > 3 else None
    v, q = revenue_for(tk, brand, inn)
    print(f"{tk} {brand}{'/'+inn if inn else ''}: {('$'+format(v, ',')+'M') if v else 'GAP'}  | row: {q or '-'}")
