"""archetype.py — company strategic archetype from cited public signals (004, T020-T022).

Assigns each company an archetype (Innovator / Acquirer / Specialist / Defender / Diversified
Major) that tunes the pitch narrative + the buyer tier to enter through. Driven by the manifest
(capabilities.yaml `archetypes`) over facts derived from public data, each cited:
  - rd_intensity     R&D expense ÷ total revenue (10-K income statement, substring-verified)
  - ma_events        count of M&A 8-Ks (item 2.01 / agreements) in the window
  - cliff_exposure   # at-risk molecules (our rank)
  - ta_concentration top therapeutic-area share of the company's at-risk molecules

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/archetype.py LLY
"""
from __future__ import annotations
import re
import sys

from . import ci_lib as L


def _income_figure(html, label_re):
    """Largest figure in a clean tabular income-statement row matching label_re. (val, quote)|None."""
    from . import revtable
    p = revtable._Rows()
    p.feed(html)
    best = None
    for r in p.rows:
        joined = " ".join(c for c in r if c)
        if len(re.findall(r"[A-Za-z]{3,}", joined)) > 14:    # prose row, not a line item
            continue
        if not re.search(label_re, joined, re.I):
            continue
        for cell in r:
            cl = cell.replace("$", "").replace(",", "").strip()
            if re.fullmatch(r"\d{3,9}", cl):
                v = int(cl)
                if 1990 <= v <= 2099 and "," not in cell:
                    continue
                if v >= 100 and (best is None or v > best[0]):
                    best = (v, re.sub(r"\s+", " ", joined).strip()[:160])
    return best


def rd_intensity(ticker):
    """R&D expense ÷ total revenue from the latest 10-K, cited. GAP-safe (None)."""
    from . import revtable
    _, form, html = revtable.filing_html(ticker)
    if not html:
        return None
    rd = _income_figure(html, r"research and development")
    rev = _income_figure(html, r"total revenue|net revenue|total net sales|total net revenue")
    if not rd or not rev or not rev[0]:
        return None
    return {"rd_musd": rd[0], "revenue_musd": rev[0], "intensity": round(rd[0] / rev[0], 3),
            "source": f"{ticker} {form} income statement",
            "quote_rd": rd[1], "quote_rev": rev[1]}


_REQUIRED_FACTS = ("cliff_exposure", "ta_concentration", "portfolio_breadth", "distinct_tas")


def assign(ticker, facts, cited_signals):
    """Pick the first archetype whose ORDERED manifest rule matches over the company's CITED,
    evidence-derived facts; attach the cited signals. The manifest order is load-bearing (spec):
    Single-Asset Biotech → Defender (before Innovator) → Diversified Major → Innovator →
    Specialist (gated on real in-TA breadth, never a single asset) → Acquirer → catch-all.

    Fail-loud (spec: 'missing rd/ma fail-loud'): the portfolio-evidence facts must be present, or
    we'd silently fall through to a default — exactly the bug that left every target null. R&D/M&A
    are legitimately absent for many private/biotech names, so they default to 0 (absence is
    evidence of 'not R&D-led / no deal posture'), but the structural facts must be supplied."""
    missing = [k for k in _REQUIRED_FACTS if facts.get(k) is None]
    if missing:
        raise ValueError(f"archetype.assign({ticker}): missing evidence facts {missing}; "
                         f"refusing to assign a default archetype (got facts={facts})")
    for a in L.load_capabilities().get("archetypes", []):
        if L.eval_fit(a.get("rule", {}), facts):
            return {"ticker": ticker, "archetype": a["id"], "lead_narrative": a["lead_narrative"],
                    "entry_tier": a.get("entry_tier", "operational"),
                    "signals": cited_signals}
    # The manifest's last rule is always:true, so this is unreachable; keep it loud, not silent.
    raise ValueError(f"archetype.assign({ticker}): no rule matched and no catch-all in manifest")


if __name__ == "__main__":
    import json
    print(json.dumps(rd_intensity(sys.argv[1]), indent=1))
