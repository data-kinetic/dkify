"""loesettle.py — settlement-adjusted US generic-entry date from the 10-K/20-F.  [CITED]

The FDA Orange Book gives the earliest PATENT expiry, but it cannot see the patent-litigation
SETTLEMENTS that delay actual generic entry — so the Orange-Book date overstates the cliff's
imminence for any settled drug (e.g. Eliquis: '208 composition patent expires 2026-11, but
settlements push first US generic entry to ~2028-04). Companies DISCLOSE the settled generic-entry
date in their 10-K/20-F. This routes to that disclosure and has the Claude cowork harness extract,
per drug, the earliest date generic/biosimilar competition may begin in the US accounting for
settlements, with a verbatim, substring-verified quote. Pins to enrichment/loe_settlements.json and
writes a cited `generic_entry` into the universe; the effective-LOE stack and timing then use the
LATER of (Orange-Book patent, settled entry). No date is ever fabricated — disclosed-or-GAP.

  doppler run -p dk-data-applications -c dev -- env CI_LIVE_UNIVERSE=1 python3 .ci/bin/loesettle.py --all
"""
from __future__ import annotations
import datetime as _dt
import json
import re
import sys

from . import ci_lib as L
from . import cowork

WINDOW = 46_000
PIN = L.ROOT / "run" / "enrichment" / "loe_settlements.json"


def _find_all(low, term):
    out, s = [], 0
    while True:
        i = low.find(term, s)
        if i < 0:
            return out
        out.append(i)
        s = i + len(term)


def _settlement_window(text, brands):
    """Route to the patent-litigation / generic-entry disclosure by density of settlement language
    near the drug brands (the IP / legal-proceedings / 'loss of exclusivity' discussion)."""
    low = text.lower()
    bl = [b.lower().strip() for b in brands if b and len(b.strip()) >= 4]
    # the exclusivity TABLE title is the strongest, least-ambiguous anchor — center the window on it.
    for title in ("estimated minimum market exclusivity", "minimum market exclusivity date",
                  "market exclusivity date", "minimum market exclusivity"):
        ti = low.find(title)
        if ti >= 0:
            return text[max(0, ti - 600): max(0, ti - 600) + WINDOW]
    # else route by settlement-language + brand density (prose disclosures)
    anchors = ["settlement", "settle", "generic entry", "generic version", "paragraph iv",
               "loss of exclusivity", "patent litigation", "no earlier than", "permitted to launch",
               "generic competition", "patent expiration"]
    positions = [i for a in anchors for i in _find_all(low, a)]
    for b in bl:
        positions += _find_all(low, b)
    if not positions:
        return text[:WINDOW]

    def score(i):
        w = low[i:i + 9000]
        return sum(1 for b in bl if b in w) * 6 + sum(w.count(a) for a in ("settlement", "generic", "permitted to launch", "no earlier than")) * 3

    best = max(set(positions), key=score)
    return text[max(0, best - 2500): max(0, best - 2500) + WINDOW]


# NOTE: the extraction prompt now lives in the agent contract `.ci/agents/loe-settlement-extractor.md`
# (the table-format parsing rules + the batch-map output), loaded by cowork.run — no inline prompt here.

_YEAR = re.compile(r"\b(20[2-4]\d)\b")


def _verify(date, quote, src_norm):
    from . import report_analyze as R
    q = R._norm(quote)
    if len(q) < 10 or q not in src_norm:
        return False
    if not date or not re.match(r"^20[2-4]\d-\d{2}$", str(date)):
        return False
    yr = date[:4]
    return yr in quote or yr in q          # the year must literally appear in the cited quote


def extract(ticker, company, drugs):
    """{brand: (date 'YYYY-MM', quote, form, accession)} for drugs whose settled generic-entry date is disclosed."""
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
    base = list(dict.fromkeys(b for b, _ in drugs if b))
    win = _settlement_window(text, base)
    out = {}
    # The deterministic mechanics (filing fetch, window routing, the substring _verify, the source/label
    # stamp) STAY here; only the headless-Claude call + JSON-extraction/retry move to the one hardened
    # runner, which loads the .ci/agents/loe-settlement-extractor.md contract + validates the batch map.
    for _ in range(2):                                         # a second pass picks up any drug missed the first time
        d = cowork.run("loe-settlement-extractor",
                       {"company": company, "form": form or "10-K", "drugs": base, "filing_text": win[:WINDOW]},
                       schema="loe-settlement.schema.json", timeout=200) or {}
        for brand, _inn in drugs:
            if brand in out:
                continue
            rec = d.get(brand) or d.get(brand.split(" (")[0]) or {}
            dt, q = rec.get("date"), rec.get("quote", "")
            if dt and q and _verify(dt, q, src_norm):
                out[brand] = (dt, q, form or "10-K", acc)
        if len(out) >= len(drugs):
            break
    return out


def load_pinned():
    return L.read_json(PIN) if PIN.exists() else {}


def _months_from(date_ym, ref):
    """Whole months from ref date to YYYY-MM (first of month)."""
    try:
        y, m = int(date_ym[:4]), int(date_ym[5:7])
        target = _dt.date(y, m, 1)
        r = _dt.date(int(ref[:4]), int(ref[5:7]), int(ref[8:10])) if len(ref) >= 10 else _dt.date(int(ref[:4]), int(ref[5:7]), 1)
        return max(0, round((target - r).days / 30.44))
    except Exception:
        return None


def enrich_universe(path, ref=None):
    """Agentic settled generic-entry date for every public-ticker cliff drug. Writes a cited
    `generic_entry` into the universe and, when the settlement is LATER than the Orange-Book patent,
    pushes `loe_months` out to the settled date (with a caveat). Incremental; one 10-K fetch/company."""
    from . import stages
    uni = L.read_json(path)
    mols = uni.get("molecules", [])
    ref = ref or _dt.date.today().isoformat()
    by_tkr = {}
    for m in mols:
        tkr = m.get("ticker", "")
        if len(tkr) <= 5 and tkr.isupper() and m.get("segment", "cliff") == "cliff" and "generic_entry" not in m:
            by_tkr.setdefault(tkr, []).append(m)
    pin = load_pinned()
    print(f"loesettle: {sum(len(v) for v in by_tkr.values())} cliff drugs across {len(by_tkr)} companies.", flush=True)
    done = 0
    for i, (tkr, drugs) in enumerate(sorted(by_tkr.items())):
        company = drugs[0]["company"]
        res = extract(tkr, company, [(m["brand"], m.get("molecule")) for m in drugs])
        for m in drugs:
            r = res.get(m["brand"])
            tid = stages._tid(m)
            if r:
                dt, q, form, acc = r
                rec = {"date": dt, "quote": q, "source": f"{tkr} {form} {acc}", "label": "CONFIRMED"}
                m["generic_entry"] = rec
                pin[tid] = rec
                done += 1
                # if the settled entry is later than the Orange-Book patent LOE, it IS the real cliff
                new_months = _months_from(dt + "-01" if len(dt) == 7 else dt, ref)
                if new_months is not None and new_months > (m.get("loe_months") or 0):
                    m["loe_months_patent"] = m.get("loe_months")
                    m["loe_months"] = new_months
                    m["loe_caveat"] = (f"effective generic entry {dt} per disclosed settlement "
                                       f"(Orange-Book patent expiry was earlier)")
                    m["loe_source"] = (m.get("loe_source", "") + f" · settled US generic entry {dt} ({tkr} {form})")
            else:
                m.setdefault("generic_entry", None)   # probed, none disclosed → skip next run
        L.write_json(path, uni)
        L.write_json(PIN, pin)
        print(f"  [{i+1}/{len(by_tkr)}] {tkr}: +{len(res)}/{len(drugs)} settled dates"
              + (f" (e.g. {next(iter(res))} {list(res.values())[0][0]})" if res else ""), flush=True)
    print(f"loesettle: {done} settled generic-entry dates extracted → pinned + universe updated.")
    return uni


if __name__ == "__main__":
    cfg = L.load_config()
    if "--all" in sys.argv:
        enrich_universe(L.ROOT / "run" / "discovered" / "universe.pipeline.json", L.as_of(cfg))
    else:
        tk = sys.argv[1].upper()
        from . import stages as S
        drugs = [(m["brand"], m.get("molecule")) for m in S.load_universe(cfg) if m["ticker"] == tk]
        print(json.dumps({k: (v[0], v[1][:90]) for k, v in extract(tk, tk, drugs).items()}, indent=1))
