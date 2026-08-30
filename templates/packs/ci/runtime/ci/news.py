"""news.py — real, cited corporate signals from SEC 8-K material-event filings (T085).

A company's 8-Ks ARE its material news: results (2.02), leadership (5.02), agreements
(1.01), regulatory/other (8.01). Each signal is a real filing — dated, cited by
accession — so it's reproducible and never fabricated (keyless; SEC_USER_AGENT only).
Deterministic stages stay network-free: this runs in the live acquisition path
(discover.py) and attaches signals to the universe; stages.signals just reads them.

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/news.py BMY
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.request

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"

# 8-K item → plain-language event type + signal kind (SEC Form 8-K item taxonomy).
ITEM = {
    "1.01": ("entered a material definitive agreement", "press"),
    "1.02": ("terminated a material agreement", "press"),
    "2.02": ("reported results of operations", "press"),
    "3.02": ("issued unregistered equity", "press"),
    "2.01": ("completed an acquisition or disposition", "press"),
    "5.02": ("announced a leadership/board change", "press"),
    "5.07": ("held a shareholder vote", "press"),
    "7.01": ("disclosed Regulation FD information", "press"),
    "8.01": ("disclosed a material event", "press"),
}


def _get(url):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read().decode("utf-8", "replace")


_NAME = r"[A-Z][a-z]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-z]+){1,2}"


def _doc_text(cik, acc, primary_doc):
    """De-tagged text of the 8-K's actual CONTENT — the EX-99 press-release exhibit (the `primaryDocument`
    is the iXBRL cover page, which de-tags to XBRL element names like '…Member', not real prose). Finds the
    EX-99 via the filing index; else the largest non-cover .htm. '' on any failure (GAP-safe)."""
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"

    def _is_content(name):                                     # a real prose doc, not an XBRL viewer/financial-report file
        n = name.lower()
        return (n.endswith((".htm", ".html", ".txt"))
                and not re.match(r"r\d+\.htm", n) and "filingsummary" not in n and not n.endswith("_htm.xml"))

    doc = None
    try:
        items = json.loads(_get(f"{base}/index.json"))["directory"]["item"]
        ex = [it for it in items if re.search(r"ex-?99", it["name"], re.I) and _is_content(it["name"])]
        # a 2.02 results filing carries the press release as an EX-99; a 5.02/5.07/8.01 carries its narrative
        # IN the primary 8-K document — so prefer EX-99, else the primary doc (never a submission/XBRL wrapper).
        doc = ex[0]["name"] if ex else primary_doc
    except Exception:
        doc = primary_doc
    if not doc:
        return ""
    try:
        html = _get(f"{base}/{doc}")
    except Exception:
        return ""
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)   # drop JS/CSS so the viewer boilerplate never leaks
    text = re.sub(r"&[a-z]+;|&#\d+;", " ", re.sub(r"<[^>]+>", " ", html))
    return re.sub(r"\s+", " ", text).strip()


def _wclip(s, n):
    """Clip a snippet on a WORD boundary (never mid-word or mid-number) so a signal headline never reads
    '$149.' or 'PRINCETON, N.J' — a severed fragment that reads as broken on the dashboard (audit)."""
    s = (s or "").strip()
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(",.;:$-") + "…"


def _specific(text, codes):
    """A CITED, event-specific snippet lifted from the 8-K body for the lead item — the named exec for a
    5.02, the revenue/guidance line for a 2.02, the counterparty for a 1.01/2.01 — so the 'why now' differs
    filing-to-filing instead of restating the SEC item taxonomy. '' when nothing concrete is found."""
    if not text:
        return ""
    # skip the iXBRL cover-page boilerplate (company name, CIK, 'UNITED STATES SECURITIES…') to the actual
    # Item narrative; an EX-99 press release has no 'Item N.NN' header, so it is used whole.
    full = text[:20000]
    mi = re.search(r"\bItem\s+\d\.\d\d\b", full)
    t = full[mi.start():] if mi else full
    if "5.02" in codes:                                        # leadership/board change → the named person + action
        m = (re.search(rf"({_NAME})\s+(?:has been |was |will be |is )?(?:appointed|named|elected|promoted|will serve|joins|joined|resigned|retire\w*|stepped down|will succeed|to succeed)[^.]{{0,70}}", t)
             or re.search(rf"(?:appointed|named|elected|promoted)\s+({_NAME})[^.]{{0,70}}", t))
        if m:
            return _wclip(m.group(0), 140)
    if "2.02" in codes:                                        # results → a cited revenue / EPS / guidance line
        m = (re.search(r"(?:total revenues?|net (?:product )?(?:sales|revenues?)|net income|diluted EPS|earnings per share|full[- ]year guidance)[^.\n]{0,80}\$?\s*[\d.,]+\s*(?:billion|million)?[^.\n]{0,30}", t, re.I)
             or re.search(r"\$\s*[\d.,]+\s*(?:billion|million)[^.\n]{0,55}", t))
        if m:
            return _wclip(re.sub(r"\s+", " ", m.group(0)), 150)
    if "1.01" in codes or "2.01" in codes:                     # agreement / acquisition → the counterparty / asset
        m = re.search(r"(?:agreement|collaboration|license|licensing|merger|acquisition|partnership|asset purchase)\s+(?:with|of|to acquire)\s+([A-Z][\w&.,'\- ]{2,48})", t)
        if m:
            return _wclip(m.group(0), 140)
    for m in re.finditer(r"[A-Z][^.\n]{45,170}\.", t):         # else the first substantive, non-XBRL sentence
        s = re.sub(r"\s+", " ", m.group(0)).strip()
        if not re.search(r"\b(Member|Axis|Domain)\b|XBRL", s) and len(re.findall(r"[a-z][A-Z]", s)) < 3:
            return _wclip(s, 160)
    return ""


def _cik(ticker):
    for row in json.loads(_get("https://www.sec.gov/files/company_tickers.json")).values():
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10)
    return None


def recent_8k(ticker, limit=3):
    """Return up to `limit` recent 8-K signals: {kind, headline, date, source}. GAP-safe ([])."""
    cik = _cik(ticker)
    if not cik:
        return []
    try:
        rec = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]["recent"]
    except Exception:
        return []
    items_col = rec.get("items", [""] * len(rec["form"]))
    prim_col = rec.get("primaryDocument", [""] * len(rec["form"]))
    out = []
    for form, date, acc, items, doc in zip(rec["form"], rec["filingDate"], rec["accessionNumber"], items_col, prim_col):
        if form != "8-K":
            continue
        codes = [c.strip() for c in (items or "").split(",") if c.strip()]
        evt = next((ITEM[c][0] for c in codes if c in ITEM), "filed a current report")
        kind = next((ITEM[c][1] for c in codes if c in ITEM), "press")
        # pull a CITED specific from the filing BODY (the index only carries the item code) so the 'why now'
        # differs filing-to-filing; falls back to the taxonomy phrase when the body yields nothing.
        spec = _specific(_doc_text(cik, acc, doc), codes)
        out.append({"kind": kind,
                    "headline": f"{ticker} {evt} ({date})" + (f": {spec}" if spec else ""),
                    "date": date,
                    "source": f"SEC 8-K {acc}" + (f" item {codes[0]}" if codes else "")})
        if len(out) >= limit:
            break
    return out


if __name__ == "__main__":
    for s in recent_8k(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3):
        print(f"  [{s['kind']}] {s['headline']}  | {s['source']}")
