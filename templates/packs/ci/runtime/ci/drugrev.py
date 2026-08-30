"""drugrev.py — agentic per-drug worldwide revenue from the 10-K/20-F product-revenue table.  [CITED]

The regex extractor (revtable) misses disclosed figures (it left MRK's Bridion — $1.8B, broken out —
as GAP). This routes to the product-revenue region of the filing and has the Claude cowork harness
(`claude -p`, no API key) extract EACH at-risk drug's worldwide revenue with a verbatim quote, then
substring- + scale-verifies it (US comma / EU space / billions) against the filing. A figure with no
matching quote in the filing is dropped — cited-or-GAP, never fabricated.

Writes into the universe rows' filing.extraction (so ranking → market_usd_m + revenue_trajectory pick
it up), one 10-K fetch per company. Idempotent — skips drugs that already have a cited revenue.

  doppler run -p dk-data-applications -c dev -- env CI_LIVE_UNIVERSE=1 python3 .ci/bin/drugrev.py --all
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys

from . import ci_lib as L

CLAUDE = os.environ.get("CLAUDE_BIN") or "claude"
WINDOW = 46_000
_DOLLAR = re.compile(r"\$\s*[\d,]{2,}")                        # a money figure like "$ 1,234"


def _revenue_window(text, brands):
    """Route to the product-revenue TABLE. A table ROW is a brand IMMEDIATELY followed by a $-figure
    ('Otezla $ 1,234'); an impairment / intangible-asset narrative merely MENTIONS the brands. Score by
    brand→$-adjacency (real rows), not by 'million'/'billion' word density — that density falsely pulled
    the window onto the acquired-intangibles section (which says '$X million' in prose)."""
    low = text.lower()
    bl = [b.lower().strip() for b in brands if b and len(b.strip()) >= 4]
    anchors = ["product revenues", "net product sales", "sales of products", "product sales",
               "revenues by product", "net sales by product", "worldwide net sales", "product revenue performance"]
    positions = [i for a in anchors for i in _find_all(low, a)]
    for b in bl:                                              # every brand occurrence is a candidate
        positions += _find_all(low, b)
    if not positions:
        return text[:WINDOW]

    def score(i):
        w = low[i:i + 9000]
        rows = 0                                              # distinct brands sitting next to a $-figure
        for b in bl:
            j = w.find(b)
            while j >= 0:
                if _DOLLAR.search(w[j + len(b): j + len(b) + 90]):
                    rows += 1
                    break
                j = w.find(b, j + 1)
        dollars = len(_DOLLAR.findall(w))
        anchored = any(a in w[:1500] for a in anchors)        # a revenue-table heading sits right here
        return rows * 50 + dollars + (80 if anchored else 0)

    best = max(set(positions), key=score)
    start = max(0, best - 2500)
    return text[start:start + WINDOW]


def _find_all(low, term):
    out, s = [], 0
    while True:
        i = low.find(term, s)
        if i < 0:
            return out
        out.append(i)
        s = i + len(term)


PROMPT = """You are extracting WORLDWIDE annual PRODUCT revenue for {company} from its latest annual
report (SEC {form}). The TEXT contains a product-revenue TABLE flattened out of HTML: a product name
is followed by its revenue figures. A row commonly lists, FOR EACH YEAR (most-recent year first), the
U.S. amount, the international / ex-U.S. amount, and the WORLDWIDE TOTAL — so a row reading
"Keytruda $ 18,829 $ 12,812 $ 31,641 $ 17,872 $ 11,610 $ 29,482 ..." means US 18,829 + ex-US 12,812 =
WORLDWIDE 31,641 for the most recent year. Some rows give only a single worldwide figure per year.

For EACH drug below, report its MOST-RECENT-year WORLDWIDE revenue (the combined total, in MILLIONS of
the reporting currency). Copy the exact `quote` — a substring lifted CHARACTER-FOR-CHARACTER from the
TEXT — that contains the product name AND the figures you used. If a drug's revenue is NOT in the TEXT,
OMIT it. NEVER invent or estimate.

Output ONLY a JSON object (no prose, no code fence) mapping each drug name EXACTLY as given to
{{"value_musd":<worldwide millions>,"quote":"<verbatim substring>"}}.

DRUGS: {drugs}

TEXT:
{text}
"""


def _verify(value, quote, src_norm):
    """Quote must be in the filing AND the claimed value must match a number written in that quote
    (scale-aware: millions, or 'bn'→×1000). Reuses report_analyze's number parsing."""
    from . import report_analyze as R
    q = R._norm(quote)
    if len(q) < 8 or q not in src_norm:
        return False
    if value is None:
        return False
    if not re.search(r"\$|\busd\b|\beur\b|\bchf\b|\bgbp\b|\bmillion\b|\bbillion\b", quote, re.I):
        return False                                          # must be a money figure, not a bare table cell / % change
    if float(value) < 5:
        return False                                          # revenue floor (reject single-digit/percent confusions)
    if float(value) >= 100_000:
        return False                                          # ceiling: no single product > ~$32B/yr — a patent #/ID misparse
    val = float(value)
    nums = R._qnums(quote)
    tol = max(1.0, 0.02 * abs(val))
    return any(abs(n - val) <= tol or abs(n * 1000 - val) <= max(tol, 50) or abs(n / 1000 - val) <= 1 for n in nums)


_BRAND_SUFFIX = re.compile(
    r"\s+(sprinkle|xr|er|sr|cr|pen|solostar|flexpen|kwikpen|co-?pack(?:aged)?|copackaged|hfa|odt|dpi|"
    r"mdi|spray|gel|cream|patch|depot|xl|ir|dr|la|sodium|potassium|hydrochloride|hcl|maleate|mesylate|"
    r"besylate|sulfate|acetate|citrate|tartrate|fumarate|succinate|phosphate|calcium|meglumine).*$", re.I)


def _base_brand(brand):
    """Reduce an Orange Book formulation / combination brand to its franchise name, whose revenue the
    filing discloses: 'Entresto Sprinkle'→Entresto, 'Kisqali Femara Co-Pack (Copackaged)'→Kisqali,
    'Janumet Xr'→Janumet, 'Lantus Solostar'→Lantus."""
    b = re.sub(r"\(.*?\)", "", brand or "").strip()
    b = _BRAND_SUFFIX.sub("", b).strip()
    parts = b.split()
    return parts[0] if parts else (brand or "").strip()


def extract(ticker, company, drugs):
    """{brand: (value_musd, quote, form, accession)} for the drugs whose revenue is disclosed + verified.
    Routes/matches on the BASE franchise brand so formulation/combination variants recover franchise revenue."""
    from . import revtable
    from . import report_analyze as R
    try:
        acc, form, html = revtable.filing_html(ticker)
    except Exception:
        return {}
    if not html:
        return {}
    text = R._text(html.decode("utf-8", "replace") if isinstance(html, bytes) else html)
    src_norm = R._norm(text)
    triples = [(b, i, _base_brand(b)) for b, i in drugs]      # (original brand, inn, base franchise)
    base_set = list(dict.fromkeys(t[2] for t in triples))
    win = _revenue_window(text, base_set)
    # Fast-fail: if NO target brand sits next to a $-figure, this filing has no product-revenue TABLE for
    # these drugs (typical of a foreign 20-F / annual report) — skip the 2× ~200s Claude calls and GAP it.
    wl = win.lower()

    def _is_revenue_row(b):
        # a REAL product-revenue row is a brand IMMEDIATELY followed by MULTIPLE (multi-year) $-figures,
        # e.g. "Janumet $ 2,544 ... $ 2,268 ... $ 3,366" — a single $ near a brand is a note/license
        # false positive (what made the foreign 20-Fs burn time). Requires >=2 $ within ~140 chars.
        b = b.lower()
        j = wl.find(b)
        while j >= 0:
            if len(_DOLLAR.findall(wl[j + len(b): j + len(b) + 140])) >= 2:
                return True
            j = wl.find(b, j + 1)
        return False

    if not any(_is_revenue_row(b) for b in base_set):       # no genuine multi-year row → GAP, skip Claude
        return {}
    from . import cowork # MIGRATED (D017): the extraction judgment lives in
    out = {}                                                # .ci/agents/drug-revenue-extractor.md, via cowork.run.
    # CHUNK the drugs ~4 per call: a single 12-drug call over a 46K-char window truncated mid-output
    # (AZN/GSK pulled only a couple), so a big 20-F under-extracted. Small chunks finish fast + complete.
    # The deterministic mechanics (filing fetch, window, chunking, the substring _verify) STAY here; only the
    # headless-Claude call + retry/JSON-extraction moves to the one hardened runner.
    for ci in range(0, len(base_set), 4):
        chunk = base_set[ci:ci + 4]
        d = cowork.run("drug-revenue-extractor",
                       {"company": company, "form": form or "10-K", "drugs": chunk, "filing_text": win[:WINDOW]},
                       schema="drug-revenue.schema.json", timeout=120) or {}
        dn = {}                                              # normalize the model's keys to base brand
        for k, vv in d.items():
            dn[_base_brand(k.split(" (")[0])] = vv
        for brand, _inn, base in triples:
            if brand in out or base not in chunk:
                continue
            rec = dn.get(base) or {}
            v, q = rec.get("value_musd"), rec.get("quote", "")
            if v and q and _verify(v, q, src_norm):          # SAME substring verification — cited-or-nothing
                out[brand] = (float(v), q, form or "10-K", acc)
    return out


def enrich_universe_revenue(path, workers=6):
    """Agentic per-drug revenue for every public-ticker drug missing a cited revenue. One filing fetch per
    company; writes filing.extraction into the universe (so ranking + trajectory pick it up). Companies run
    CONCURRENTLY (each extract() is an independent filing fetch + cowork call) — the pin is written from the
    main thread as each company completes, so the on-disk universe is never touched by two threads at once."""
    import concurrent.futures as _cf
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    all_by_tkr, miss_by_tkr = {}, {}
    for m in mols:
        tkr = m["ticker"]
        if len(tkr) <= 5 and tkr.isupper():
            all_by_tkr.setdefault(tkr, []).append(m)
            if not (m.get("filing") or {}).get("extraction"):
                miss_by_tkr.setdefault(tkr, []).append(m)
    items = sorted(miss_by_tkr.items())
    print(f"drugrev: {sum(len(v) for v in miss_by_tkr.values())} public-ticker drugs missing revenue across "
          f"{len(items)} companies (·{workers} concurrent, FULL-table window).", flush=True)
    done = 0

    def _one(item):
        tkr, miss = item
        alld = all_by_tkr[tkr]                                # locate the table with the FULL drug list, not just
        try:                                                  # the missing tail (small products absent from it)
            return tkr, miss, extract(tkr, alld[0]["company"], [(m["brand"], m.get("molecule")) for m in alld])
        except Exception as e:                               # a dead/unfetchable filer must not kill the run
            return tkr, miss, {"__error__": str(e)[:80]}

    with _cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, (tkr, miss, res) in enumerate(ex.map(_one, items)):
            if "__error__" in res:
                print(f"  [{i+1}/{len(items)}] {tkr}: skipped ({res['__error__']})", flush=True)
                continue
            filled = 0
            for m in miss:                                    # harvest only the previously-missing drugs
                r = res.get(m["brand"])
                if r:
                    v, q, form, acc = r
                    m["filing"] = {"form": form, "accession": acc, "fiscal_year": 2025,
                                   "source_excerpt": q, "extraction": {"value_musd": v, "unit": "USD_millions", "quote": q}}
                    done += 1
                    filled += 1
            L.write_json(path, uni)                          # main-thread write as each company completes
            print(f"  [{i+1}/{len(items)}] {tkr}: +{filled}/{len(miss)} missing filled "
                  f"(table disclosed {len(res)} of {len(all_by_tkr[tkr])} drugs)", flush=True)
    have = sum(1 for m in mols if (m.get("filing") or {}).get("extraction"))
    print(f"drugrev: extracted {done} new drug revenues → {have}/{len(mols)} now have cited revenue.")
    return uni


if __name__ == "__main__":
    cfg = L.load_config()
    if "--all" in sys.argv:
        # workers: SEC EDGAR rate-limits bursts → keep concurrency low (2) so filing fetches don't 403/empty.
        w = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 2
        enrich_universe_revenue(L.ROOT / "run" / "discovered" / "universe.pipeline.json", workers=w)
    else:
        tk = sys.argv[1].upper()
        from . import stages as S
        drugs = [(m["brand"], m.get("molecule")) for m in S.load_universe(cfg) if m["ticker"] == tk]
        print(json.dumps({k: (v[0], v[1][:80]) for k, v in extract(tk, tk, drugs).items()}, indent=1))
