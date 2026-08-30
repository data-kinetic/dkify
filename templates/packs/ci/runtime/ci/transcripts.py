"""transcripts.py — agentic earnings/transcript analysis via the Claude cowork harness.  [CITED]

LibrArIaN ingests earnings call transcripts + prepared remarks + press releases (among its doc types)
and runs them through embedding+extraction. We do the same coverage but with AGENTIC Claude analysis
(no API key) + substring-verification: the closest FREE "transcript" is the 8-K item 2.02 earnings
filing — the press release (EX-99.1) and, where filed, prepared remarks (EX-99.2). From those we extract
SALES INTELLIGENCE — what management is actually saying — which is the strongest pitch hook (lead with
their own words):

  guidance · strategic priorities · loss-of-exclusivity commentary · strategic moves (M&A/pipeline/
  restructuring/buyback) · the challenges/pain-points management voices · direct management quotes.

Every field carries a verbatim quote substring-verified against the filing; anything ungrounded is
dropped. Live-acquisition step → pinned to earnings.json (same pattern as report_analyze / news).

  CI_LIVE_UNIVERSE=1 python3 .ci/bin/transcripts.py BMY            # one company
  CI_LIVE_UNIVERSE=1 python3 .ci/bin/transcripts.py --all
"""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.request

from . import ci_lib as L
from . import cowork

UA = os.environ.get("SEC_USER_AGENT") or os.environ.get("CI_USER_AGENT") or "dk admin@datakinetic.com"
WINDOW = 46_000
_EX = re.compile(r"ex.?99|prepared|transcript|remarks", re.I)


def _get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30).read().decode("utf-8", "replace")


def fetch_earnings(ticker):
    """Latest 8-K item 2.02 earnings exhibits (press release + prepared remarks). (date, source, text)."""
    from . import revtable
    cik = revtable._cik(ticker)
    if not cik:
        return None
    try:
        rec = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))["filings"]["recent"]
    except Exception:
        return None
    items = rec.get("items", [""] * len(rec["form"]))
    for form, acc, date, it in zip(rec["form"], rec["accessionNumber"], rec["filingDate"], items):
        if form != "8-K" or "2.02" not in (it or ""):
            continue
        if date < "2025-01-01":                              # recency guard — stale earnings = GAP, not shown
            return None
        accn = acc.replace("-", "")
        try:
            idx = json.loads(_get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn}/index.json"))
            exs = [f["name"] for f in idx["directory"]["item"] if _EX.search(f["name"])]
        except Exception:
            continue
        if not exs:
            continue
        text = ""
        for name in exs[:2]:                                 # press release + prepared remarks
            try:
                body = _get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn}/{name}")
                text += " " + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
            except Exception:
                pass
        if len(text) > 2000:
            return {"date": date, "source": f"{ticker} SEC 8-K {acc} (item 2.02 earnings)", "text": text.strip()}
    return None


# NOTE: the sales-intelligence extraction prompt now lives in the agent contract
# `.ci/agents/transcript-analyzer.md` (the verbatim-quote rules + the extraction shape), loaded by
# cowork.run — no inline prompt here. The deterministic substring-verify (validate()) stays below.


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").replace(" ", " ")).strip().lower()


def claude_extract(company, text):
    """Raw earnings read-out via the one hardened cowork runner, which loads
    `.ci/agents/transcript-analyzer.md` + validates the extraction shape. validate() substring-checks it."""
    return cowork.run("transcript-analyzer", {"company": company, "filing_text": text[:WINDOW]},
                      schema="transcript-extract.schema.json", timeout=240)


def _kept(items, src, key="quote"):
    out = []
    for it in (items or []):
        q = _norm(it.get(key, ""))
        if len(q) >= 10 and q in src:                        # substring-verified
            out.append(it)
    return out


def validate(ext, full_text):
    src = _norm(full_text)
    out = {"period": ext.get("period"), "label": "GAP", "strategic_priorities": [], "strategic_moves": [],
           "challenges": [], "management_quotes": [], "guidance": None, "loe_commentary": None}
    g = ext.get("guidance") or {}
    if g.get("quote") and _norm(g["quote"]) in src:
        out["guidance"] = g; out["label"] = "CONFIRMED"
    out["strategic_priorities"] = _kept(ext.get("strategic_priorities"), src)
    out["strategic_moves"] = _kept(ext.get("strategic_moves"), src)
    out["challenges"] = _kept(ext.get("challenges"), src)
    out["management_quotes"] = _kept(ext.get("management_quotes"), src)
    loe = ext.get("loss_of_exclusivity") or {}
    if loe.get("mentioned") and _norm(loe.get("quote", "")) in src and len(_norm(loe.get("quote", ""))) > 12:
        out["loe_commentary"] = {"flag": True, "quote": loe["quote"]}
    if out["strategic_priorities"] or out["challenges"] or out["guidance"]:
        out["label"] = "CONFIRMED"
    return out


def analyze(ticker, company):
    doc = fetch_earnings(ticker)
    if not doc:
        return None
    rec = None
    for _ in range(2):
        ext = claude_extract(company, doc["text"])
        if ext:
            rec = validate(ext, doc["text"])
            if rec["label"] == "CONFIRMED":
                break
    if not rec:
        return None
    rec.update({"ticker": ticker, "company": company, "date": doc["date"], "source": doc["source"]})
    return rec


def stage_transcripts(cfg, tickers=None):
    from . import stages as S
    uni = [m for m in S.load_universe(cfg) if S.geo_allowed(m["hq_country"])]
    by_tkr = {}
    for m in uni:
        by_tkr.setdefault(m["ticker"], m["company"])
    out_path = L.PROJECT / ".ci" / "run" / "enrichment" / "earnings.json"
    existing = L.read_json(out_path) if out_path.exists() else {}
    force = "--force" in sys.argv
    todo = tickers or sorted(by_tkr)
    for i, tkr in enumerate(todo):
        if not force and existing.get(tkr):
            print(f"  [{i+1}/{len(todo)}] {tkr}: pinned (skip)", flush=True); continue
        rec = analyze(tkr, by_tkr.get(tkr, tkr))
        if rec:
            existing[tkr] = rec
            L.write_json(out_path, existing)
            print(f"  [{i+1}/{len(todo)}] {tkr}: {rec['period']} · {len(rec['strategic_priorities'])} priorities · "
                  f"{len(rec['challenges'])} challenges · LOE={'Y' if rec['loe_commentary'] else 'n'} [CONFIRMED]", flush=True)
        else:
            print(f"  [{i+1}/{len(todo)}] {tkr}: GAP (no earnings 8-K or unverified)", flush=True)
    return existing


def stage_earnings(cfg):
    """Deterministic passthrough: surface the pinned agentic earnings analysis (enrichment, live-acquired)
    into the analysis dir the API serves. GAP-safe (empty if not yet acquired)."""
    src = L.PROJECT / ".ci" / "run" / "enrichment" / "earnings.json"
    L.write_json(L.PROJECT / cfg["paths"]["analysis_out"] / "earnings.json",
                 L.read_json(src) if src.exists() else {})


if __name__ == "__main__":
    cfg = L.load_config()
    if "--all" in sys.argv:
        stage_transcripts(cfg)
    else:
        ts = [a for a in sys.argv[1:] if not a.startswith("-")]
        stage_transcripts(cfg, ts or None)
