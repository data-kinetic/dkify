"""epi.py — addressable patient population from the 10-K, substring-verified (T040/T041).

No free drug-indexed epidemiology API exists, but pharma companies state the addressable
population of their indications in the 10-K business section ("X affects approximately N
patients in the United States"). That's the same anti-hallucination contract as revenue:
the figure is a verbatim substring of the filing, anchored to the molecule's condition (so
it isn't a number lifted from an unrelated disease). GAP where the filing doesn't state it —
never fabricated, never a multiplied funnel (D005).

  doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/epi.py LLY "ulcerative colitis"
"""
from __future__ import annotations
import re
import sys

from . import revtable

# "<N> [million] <people-noun>" — the number MUST be qualified by a people word, so a dollar
# figure ("$638.5 million [revenue]") can never be misread as a population. Scale word optional.
_POP = re.compile(
    r"([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*(million|thousand)?\s+"
    r"(?:adults?|people|patients|Americans|individuals|men|women|children|persons)",
    re.I)
_MUL = {"million": 1_000_000, "thousand": 1_000, "": 1}


def _to_count(num, scale):
    n = float(num.replace(",", ""))
    return int(n * _MUL.get((scale or "").lower(), 1))


def population_for(ticker, brand, condition):
    """Return a cited addressable-population datum for the molecule's condition, or None (GAP).

    Requires the condition keyword within ~160 chars of the population phrase so the figure is
    attributable to THIS indication, not a stray number elsewhere in the 10-K."""
    if not condition:
        return None
    _, form, html = revtable.filing_html(ticker)
    if not html:
        return None
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    cond = re.escape(condition)
    best = None
    for m in _POP.finditer(text):
        num, scale = m.group(1), m.group(2)
        if text[max(0, m.start() - 1):m.start()].strip().endswith("$") or "$" in text[max(0, m.start() - 12):m.start()]:
            continue                                          # a dollar figure, not a population
        lo, hi = max(0, m.start() - 160), min(len(text), m.end() + 160)
        window = text[lo:hi]
        if not re.search(cond, window, re.I):                 # condition must be near the figure
            continue
        count = _to_count(num, scale)
        if 1000 <= count <= 2_000_000_000 and (best is None or count > best["value"]):
            quote = window.strip()[:240]
            best = {"metric": "addressable_population", "value": count, "unit": "patients",
                    "geography": "US" if re.search(r"United States|U\.S\.|Americans", window, re.I) else "stated",
                    "indication": condition, "quote": quote,
                    "source": f"{ticker} {form or '10-K'} business section",
                    "label": "CONFIRMED"}
    return best


import json as _json

# MIGRATED (D017): the cited-research judgment now lives in `.ci/agents/epi-researcher.md` (market-aware),
# run through the single `bin/cowork.py` runner — no hand-rolled `claude -p` here anymore.


def population_agentic(brand, molecule, drug_class="", ta="", market="US", timeout=180):
    """Cited addressable population via the cowork runner + the epi-researcher contract. Same return shape
    as before (label 'CONSENSUS'), market-aware (US default; EU/Japan/Israel research that market's source),
    GAP-safe (None). The schema (`epi.schema.json`) enforces the plausible-count + named-source guard."""
    from . import cowork
    d = cowork.run("epi-researcher",
                   {"brand": brand, "molecule": molecule or brand,
                    "drug_class": (drug_class or "")[:120], "ta": ta or "", "market": market},
                   schema="epi.schema.json", timeout=timeout)
    if not d:
        return None
    val, src = d.get("value"), (d.get("source") or "").strip()
    if not isinstance(val, (int, float)) or not (1000 <= val <= 2_000_000_000) or len(src) < 12:
        return None
    return {"metric": "addressable_population", "value": int(val), "unit": "patients",
            "geography": d.get("geography") or market, "basis": d.get("basis") or "prevalence",
            "indication": d.get("indication") or ta, "year": d.get("year"),
            "quote": src[:240], "source": src[:240], "label": d.get("label") or "CONSENSUS"}


def _tid(ticker, molecule):
    return re.sub(r"[^a-z0-9]+", "_", f"{ticker}_{molecule}".lower()).strip("_")


def enrich_epi(workers=6, only=None):
    """Fill the cited addressable-population for every target lacking an epi, via population_agentic (web
    research → named source). Writes .ci/run/enrichment/epi_named.json keyed by target_id (incremental).
    Consumed at the ANALYSIS layer by stages._inject_epi, so it lands on a normal run without re-baking the
    universe. only=[target_ids] restricts the set (for a quick top-N pass)."""
    import concurrent.futures as _cf
    from . import ci_lib as L
    ao = L.PROJECT / L.load_config()["paths"]["analysis_out"]
    T = L.read_json(ao / "targets.json")
    pin_path = L.ROOT / "run" / "enrichment" / "epi_named.json"
    pin = L.read_json(pin_path) if pin_path.exists() else {}
    todo = [t for t in T if (only is None or t["target_id"] in only)
            and t["target_id"] not in pin and not (t.get("epi") and t["epi"] != "GAP")]
    print(f"epi: researching addressable population for {len(todo)} targets (·{workers} concurrent).", flush=True)
    done = 0

    def _one(t):
        try:
            return t, population_agentic(t.get("brand") or t["molecule"], t.get("molecule"),
                                         t.get("drug_class") or "", t.get("therapeutic_area") or "")
        except Exception:
            return t, None

    with _cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, (t, r) in enumerate(ex.map(_one, todo)):
            if r:
                pin[t["target_id"]] = r
                done += 1
                L.write_json(pin_path, pin)
            if (i + 1) % 10 == 0 or r:
                print(f"  [{i+1}/{len(todo)}] {t['target_id']}: "
                      + (f"~{r['value']:,} · {r['indication'][:40]}" if r else "GAP"), flush=True)
    print(f"epi: +{done} cited populations → {len(pin)} targets now have epi.")
    return pin


if __name__ == "__main__":
    if "--enrich-all" in sys.argv:
        w = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 6
        enrich_epi(workers=w)
        raise SystemExit(0)
    if "--agentic" in sys.argv:
        a = [x for x in sys.argv[1:] if x != "--agentic"]
        r = population_agentic(a[0], a[1] if len(a) > 1 else "", a[2] if len(a) > 2 else "", a[3] if len(a) > 3 else "")
        print(_json.dumps(r, indent=1) if r else "  GAP — no authoritative population found")
        raise SystemExit(0)
    r = population_for(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "", sys.argv[3] if len(sys.argv) > 3 else (sys.argv[2] if len(sys.argv) > 2 else ""))
    if r:
        print(f"  {sys.argv[1]} / {r['indication']}: ~{r['value']:,} {r['unit']} ({r['geography']}) [{r['label']}]")
        print(f"  quote: …{r['quote']}…")
    else:
        print("  GAP — no addressable-population statement found near the condition")
