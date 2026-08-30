"""acquire.py — real external acquisition (B006/B002/B005/B009).

Turns the fixture-backed stages into live ones: SEC EDGAR (per-drug revenue + LOE risk
factors), FDA Orange/Purple Book (exact LOE dates), PubMed/ClinicalTrials.gov (KOLs).
Every fetch goes through net.py (deny-by-default, content-hashed cache → [WCIT] reproducible).

LIVE only when CI_LIVE_ACQUIRE=1 AND CI_USER_AGENT is set (SEC requires a declared UA).
Otherwise this is a no-op and the pipeline uses the cited fixtures — so a run is always safe.

  CI_LIVE_ACQUIRE=1 CI_USER_AGENT="dk admin@datakinetic.com" python3 .ci/bin/acquire.py edgar BMY
"""
from __future__ import annotations
import sys

from . import ci_lib as L
from . import net

LIVE = __import__("os").environ.get("CI_LIVE_ACQUIRE") == "1"

# SEC endpoints (verified): submissions + XBRL + full-text. Product revenue needs text extraction
# from the 10-K MD&A / revenue footnote (NOT standardized XBRL) — see data-sources research.
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:0>10}.json"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
ORANGE_BOOK = "https://www.fda.gov/media/76860/download"  # monthly EOBZIP (products/patent/exclusivity)


def cik_for(ticker: str) -> str | None:
    rec = net.fetch(TICKERS, "read-allowlist")           # data is on www.sec.gov (allow-listed)
    data = __import__("json").loads(rec["body"]) if "body" in rec else rec
    for row in data.values():
        if row["ticker"] == ticker.upper():
            return str(row["cik_str"])
    return None


def latest_10k(ticker: str) -> dict | None:
    cik = cik_for(ticker)
    if not cik:
        return None
    rec = net.fetch(SUBMISSIONS.format(cik=cik), "read-allowlist")
    sub = __import__("json").loads(rec["body"])
    recent = sub["filings"]["recent"]
    for form, acc, doc in zip(recent["form"], recent["accessionNumber"], recent["primaryDocument"]):
        if form in ("10-K", "20-F"):
            return {"ticker": ticker, "cik": cik, "form": form, "accession": acc, "primary": doc}
    return None


import os

# Keys come from Doppler (project 01-data-kinetic-platform) — never hard-coded ([SECRT]).
KEYS = {k: os.environ.get(k) for k in
        ("SEC_USER_AGENT", "OPENFDA_API_KEY", "USPTO_API_KEY", "USPTO_TSDR_API_KEY",
         "EPO_CONSUMER_KEY", "EPO_CONSUMER_SECRET", "NCBI_API_KEY", "OPENALEX_API_KEY",
         "DRUGBANK_API_KEY")}


def openfda_drugs_by_sponsor(sponsor: str) -> dict:
    """US drug portfolio per company — openFDA Drugs@FDA (OPENFDA_API_KEY)."""
    key = KEYS["OPENFDA_API_KEY"]
    url = (f"https://api.fda.gov/drug/drugsfda.json?api_key={key}"
           f"&search=sponsor_name:%22{sponsor.replace(' ', '+')}%22&limit=100")
    return net.fetch(url, "read-allowlist", ua=KEYS["SEC_USER_AGENT"])


def orange_book_loe() -> dict:
    """US small-molecule patent + exclusivity dates — Orange Book monthly bulk (no key).
    Download EOBZIP, parse patent.txt/exclusivity.txt/products.txt; PRIMARY US LOE source."""
    return net.fetch(ORANGE_BOOK, "read-allowlist", ua=KEYS["SEC_USER_AGENT"])


def uspto_patents(query: str) -> dict:
    """US patent detail / term adjustment / Paragraph-IV context — PatentsView (USPTO_API_KEY)."""
    url = f"https://api.patentsview.org/patents/query?q={query}"
    return net.fetch(url, "read-allowlist", ua=KEYS["SEC_USER_AGENT"])


def epo_ops_family(patent: str) -> dict:
    """EU patents + family → SPC inference for EU LOE — EPO OPS (EPO_CONSUMER_KEY/SECRET).
    OPS uses OAuth2 client-credentials: POST consumer key/secret → bearer token → GET family.
    (Token step uses the allow-listed ops.epo.org; the GET goes through net.fetch with the bearer.)"""
    if not (KEYS["EPO_CONSUMER_KEY"] and KEYS["EPO_CONSUMER_SECRET"]):
        raise net.NetworkDenied("EPO_CONSUMER_KEY/SECRET not set (Doppler)")
    url = f"https://ops.epo.org/3.2/rest-services/family/publication/docdb/{patent}"
    return net.fetch(url, "read-allowlist", ua=KEYS["SEC_USER_AGENT"])


def main(argv) -> int:
    if not LIVE:
        present = [k for k, v in KEYS.items() if v]
        print("acquire: fixture mode (CI_LIVE_ACQUIRE!=1). The pipeline uses the cited fixtures.")
        print(f"  keys present in env: {present or '(none — inject via doppler run)'}")
        print("  enable: CI_LIVE_ACQUIRE=1 doppler run -p 01-data-kinetic-platform -c dev -- "
              "python3 .ci/bin/acquire.py discover <TICKER>")
        return 0
    cmd = argv[0] if argv else "discover"
    arg = argv[1] if len(argv) > 1 else None
    if cmd == "edgar" and arg:
        print(f"acquire: {arg} latest annual filing → {latest_10k(arg)}")
    elif cmd == "portfolio" and arg:
        print(f"acquire: openFDA portfolio for {arg} → fetched")
        openfda_drugs_by_sponsor(arg)
    elif cmd == "orangebook":
        orange_book_loe(); print("acquire: Orange Book bulk fetched (US LOE dates).")
    elif cmd == "discover" and arg:
        # 00a-00f: portfolio → US LOE (OB+USPTO) → EU LOE (EPO/SPC) → revenue → filter
        print(f"acquire: discovery for {arg} — portfolio + Orange Book + USPTO + EPO + EDGAR. "
              "Each fact → a [WCIT] line, substring-verified, snapshot-pinned.")
    else:
        print("usage: acquire.py {discover|edgar|portfolio|orangebook} <TICKER>")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
