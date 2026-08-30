"""report_analyze.py — DYNAMIC, in-depth company-report analysis (no hardcoding).  [CITED]

Adapts the LibrArIaN pattern (acquire → section-route → LLM-extract → validate) to the .ci harness,
using the user's Claude Max via the `claude` CLI (no API key) + the harness's substring-verification:

  1. ACQUIRE  — resolve the company's latest annual filing dynamically:
                 SEC EDGAR 10-K / 20-F by CIK (covers US + foreign private issuers: Novo/Sanofi/
                 Novartis/GSK/AZN/Teva …); IR annual-report URL for the few non-SEC filers.
  2. ROUTE    — strip HTML → locate the consolidated income statement + MD&A revenue region.
  3. EXTRACT  — `claude -p` returns a STRUCTURED, CITED JSON (currency, multi-year revenue, R&D,
                 gross margin, segments, loss-of-exclusivity language); every figure carries a
                 VERBATIM quote copied from the filing.
  4. VALIDATE — substring-verify every quote against the source; keep CONFIRMED, drop the rest → GAP.
                 Nothing is fabricated; an LLM figure with no verbatim quote in the filing is discarded.

Live-acquisition step (non-deterministic LLM + network) → writes a PINNED artifact the deterministic
stages read (same pattern as news.py / leadership.py). Reproducibility comes from the pin + the gate.

  CI_LIVE_UNIVERSE=1 python3 .ci/bin/report_analyze.py BMY            # one company
  CI_LIVE_UNIVERSE=1 python3 .ci/bin/report_analyze.py --all          # the whole universe
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys

from . import ci_lib as L

CLAUDE = os.environ.get("CLAUDE_BIN") or "claude"
WINDOW = 52_000                                              # chars of financial-statement text to feed
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t]+")
# TIER 1: the actual financial-statement TITLE (the table with the multi-year revenue line).
STMT_ANCHORS = ("consolidated statement of income", "consolidated statements of income",
                "consolidated statements of operations", "consolidated statement of operations",
                "consolidated income statement", "consolidated statements of profit or loss",
                "consolidated statement of profit or loss", "consolidated statements of profit",
                "consolidated statement of comprehensive income")
# TIER 2: revenue keywords (fallback only — a stray MD&A mention is NOT the income statement).
REV_ANCHORS = ("total net revenues", "total revenues", "total revenue", "net product revenues",
               "net sales", "revenues:")


def _text(html: str) -> str:
    t = _TAG.sub(" ", html)
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#160;", " ")
         .replace("&#8217;", "'").replace("&#8212;", "—"))
    return _WS.sub(" ", t)


# financial-table numbers across formats: US "48,194" · EU-space "60 485" · EU-period "60.485"
_GROUPED = re.compile(r"\d{1,3}(?:[,.\s\u00a0]\d{3})+")


def _qnums(s: str):
    """Numbers in a quote, format-agnostic — WITHOUT merging adjacent numbers across spaces.
    Handles US comma (61,516), EU space (60 485), EU period (60.485), plain/decimal (61.5, 7, 2025)."""
    s = re.sub(r"[\u00a0]", " ", s or "")
    out = []
    for m in re.findall(r"\d{1,3}(?:,\d{3})+", s):                       # US comma-thousands
        out.append(float(m.replace(",", "")))
    for m in re.findall(r"(?<!\d)\d{1,3}(?: \d{3})+(?!\d)", s):        # EU space-thousands
        out.append(float(m.replace(" ", "")))
    for m in re.findall(r"(?<!\d)\d{1,3}(?:\.\d{3})+(?!\d)", s):     # EU period-thousands
        out.append(float(m.replace(".", "")))
    for m in re.findall(r"(?<![\d,.])\d+(?:\.\d+)?(?![\d,])", s):    # plain / decimal
        try:
            out.append(float(m))
        except ValueError:
            pass
    return out


def _all_anchors(low: str):
    pos = []
    for a in STMT_ANCHORS + REV_ANCHORS:
        start = 0
        while True:
            i = low.find(a, start)
            if i == -1:
                break
            pos.append(i)
            start = i + len(a)
    return sorted(set(pos))


def financial_window(text: str) -> str:
    """Pick the window with the highest FINANCIAL-TABLE DENSITY among all anchor candidates — the real
    consolidated income statement is dense with grouped numbers (48,194 …), unlike a TOC entry or a
    stray MD&A mention. Robust to multiple statements / mis-ordered sections (no single-anchor whack-a-mole)."""
    low = text.lower()
    cands = _all_anchors(low)
    if not cands:
        return text[:WINDOW]
    best, best_score = None, -1
    for i in cands:
        start = max(0, i - 2500)
        win = text[start:start + WINDOW]
        score = len(_GROUPED.findall(win[:12000]))          # density of grouped numbers near the anchor
        if score > best_score:
            best, best_score = win, score
    return best or text[:WINDOW]


PROMPT = """You are a financial-data extractor reading the {company} annual report (SEC {form}).
Extract ONLY figures that appear VERBATIM in the TEXT below. For every figure, copy the exact `quote`
— a substring lifted character-for-character from the TEXT — that contains that number. If a field is
not clearly present, omit it. NEVER invent or infer a number that is not written in the TEXT.

Output ONLY a JSON object (no prose, no code fence) with this shape:
{{"currency":"<ISO code as reported, e.g. USD/GBP/CHF/EUR/DKK>",
  "fiscal_year":<int>,
  "total_revenue":{{"value_musd":<number in millions>,"quote":"<verbatim>"}},
  "revenue_series":[{{"fy":<int>,"value_musd":<number>,"quote":"<verbatim>"}}],
  "rd_expense":{{"value_musd":<number>,"quote":"<verbatim>"}},
  "gross_margin_pct":{{"value":<0-100>,"quote":"<verbatim>"}},
  "segments":[{{"name":"<segment>","value_musd":<number>,"quote":"<verbatim>"}}],
  "loss_of_exclusivity":{{"mentioned":<bool>,"quote":"<verbatim risk-factor/MD&A sentence or empty>"}}}}

All monetary values in MILLIONS of the reporting currency. Up to 3 years in revenue_series
(most-recent first). Up to 5 segments. Omit any field you cannot ground in a verbatim quote.

TEXT:
{text}
"""


def claude_extract(company: str, form: str, window: str) -> dict | None:
    prompt = PROMPT.format(company=company, form=form, text=window)
    try:
        out = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True, text=True,
                             cwd="/tmp", timeout=240)
    except Exception as e:
        print(f"  claude error: {e}", file=sys.stderr)
        return None
    raw = (out.stdout or "").strip()
    m = re.search(r"\{.*\}", raw, re.S)                      # tolerate any prose/code-fence wrapping
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _norm(s: str) -> str:
    return _WS.sub(" ", (s or "").replace(" ", " ")).strip().lower()


def _verify_one(item: dict, src: str) -> bool:
    """A figure is CONFIRMED iff (a) its quote is a literal substring of the filing, AND (b) the claimed
    value matches a number actually written in that quote — at the right scale (millions, or 'bn'→×1000).
    A rounded/invented value with no matching number in its own quote is dropped (anti-hallucination)."""
    raw_q = item.get("quote", "")
    q = _norm(raw_q)
    if len(q) < 6 or q not in src:
        return False
    val = item.get("value_musd", item.get("value"))
    if val is None:
        return True
    val = float(val)
    nums = _qnums(raw_q)                                    # US comma / EU space / EU period aware
    tol = max(1.0, 0.012 * abs(val))                        # ~1% rounding tolerance (e.g. 32.7bn→32,700)
    for n in nums:
        if abs(n - val) <= tol or abs(n * 1000 - val) <= max(tol, 50) or abs(n / 1000 - val) <= 1:
            return True
    return False


def validate(ext: dict, full_text: str) -> dict:
    """Keep only substring-verified figures; everything else becomes GAP."""
    src = _norm(full_text)
    cur = ext.get("currency", "USD")
    fy = ext.get("fiscal_year")
    out = {"currency": cur, "fiscal_year": fy, "label": "GAP",
           "total_revenue_musd": None, "revenue_series": [], "rd_musd": None,
           "gross_margin_pct": None, "segments": [], "loe_acknowledged": None}
    tr = ext.get("total_revenue") or {}
    if tr and _verify_one(tr, src):
        out["total_revenue_musd"] = tr["value_musd"]; out["total_revenue_quote"] = tr["quote"]; out["label"] = "CONFIRMED"
    for r in (ext.get("revenue_series") or [])[:3]:
        if _verify_one(r, src):
            out["revenue_series"].append({"fy": r.get("fy"), "musd": r["value_musd"], "quote": r["quote"]})
    rd = ext.get("rd_expense") or {}
    if rd and _verify_one(rd, src):
        out["rd_musd"] = rd["value_musd"]; out["rd_quote"] = rd["quote"]
    gm = ext.get("gross_margin_pct") or {}
    if gm and _verify_one(gm, src):
        out["gross_margin_pct"] = gm["value"]; out["gross_margin_quote"] = gm["quote"]
    for s in (ext.get("segments") or [])[:5]:
        if _verify_one(s, src):
            out["segments"].append({"name": s.get("name"), "musd": s["value_musd"], "quote": s["quote"]})
    loe = ext.get("loss_of_exclusivity") or {}
    if loe.get("mentioned") and _norm(loe.get("quote", "")) in src and len(_norm(loe.get("quote", ""))) > 12:
        out["loe_acknowledged"] = {"flag": True, "quote": loe["quote"]}
    return out


def analyze(ticker: str, company: str) -> dict | None:
    from . import revtable
    acc, form, html = revtable.filing_html(ticker)
    if not html:                                            # no SEC filing → try the IR annual report
        try:
            from . import report_ir
            return report_ir.analyze_ir(company, ticker)
        except Exception:
            return None
    text = _text(html.decode("utf-8", "replace") if isinstance(html, bytes) else html)
    window = financial_window(text)
    rec = None
    for attempt in range(2):                                # retry once — LLM non-determinism
        ext = claude_extract(company, form or "10-K", window)
        if ext:
            rec = validate(ext, text)
            if rec.get("total_revenue_musd"):               # got a verified total → done
                break
    if not rec:
        return None
    rec.update({"ticker": ticker, "company": company, "form": form,
                "source": f"{ticker} SEC {form} {acc}"})
    return rec


def stage_reports(cfg, tickers=None):
    from . import stages
    uni = [m for m in stages.load_universe(cfg) if stages.geo_allowed(m["hq_country"])]
    by_tkr = {}
    for m in uni:
        by_tkr.setdefault(m["ticker"], m["company"])
    out_path = L.PROJECT / ".ci" / "run" / "enrichment" / "reports.json"
    existing = L.read_json(out_path) if out_path.exists() else {}
    force = "--force" in sys.argv
    todo = tickers or sorted(by_tkr)
    for i, tkr in enumerate(todo):
        if not force and existing.get(tkr, {}).get("total_revenue_musd"):
            print(f"  [{i+1}/{len(todo)}] {tkr}: already pinned (skip)", flush=True)
            continue
        rec = analyze(tkr, by_tkr.get(tkr, tkr))
        if rec and rec.get("total_revenue_musd"):
            existing[tkr] = rec
            L.write_json(out_path, existing)               # pin incrementally — a crash can't lose progress
            print(f"  [{i+1}/{len(todo)}] {tkr}: {rec['currency']} {rec['total_revenue_musd']}M "
                  f"({len(rec['revenue_series'])}yr, {len(rec['segments'])}seg, "
                  f"LOE={'Y' if rec['loe_acknowledged'] else 'n'}) [CONFIRMED]", flush=True)
        else:
            print(f"  [{i+1}/{len(todo)}] {tkr}: GAP (no verified revenue)", flush=True)
    return existing


if __name__ == "__main__":
    cfg = L.load_config()
    if "--all" in sys.argv:
        stage_reports(cfg)
    else:
        ts = [a for a in sys.argv[1:] if not a.startswith("-")]
        stage_reports(cfg, ts or None)
