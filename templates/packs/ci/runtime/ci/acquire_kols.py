"""acquire_kols.py — re-acquire CT.gov KOLs for a set of companies into the kol_named.json pin (D-KOL).

Discovery baked `people` with an older kol.py (sparser intervention matching). This re-pulls the current
finder for every drug of the given tickers and MERGES into enrichment/kol_named.json (injected at the
analysis layer by stages._inject_kol — no universe re-bake). The only judgement is the CT.gov search
CONDITION: classify often returns None or raw label prose ("the treatment of insomnia …"); we clean it,
and for the residual bad ones resolve the drug's PRIMARY FDA indication via a single `claude -p` batch
(Max subscription — NOT the Anthropic API). KOLs themselves are grounded (CT.gov overall-officials).

  CI_LIVE_UNIVERSE=1 doppler run -p 01-data-kinetic-platform -c dev -- python3 .ci/bin/acquire_kols.py BMY JNJ ABBV …
"""
from __future__ import annotations
import json
import re
import subprocess
import sys

from . import ci_lib as L
from . import stages
from . import classify
from . import kol

CLAUDE = "claude"


def _clean(c):
    if not c:
        return None
    c = re.sub(r"^(the treatment of|treatment of|adult patients (with|for the treatment of)|prophylaxis of|for the)\s+", "", c, flags=re.I)
    c = re.split(r"\b(characterized|caused|due to|in adult|in patient|who|that)\b|\(", c, flags=re.I)[0]
    c = c.strip(" ,.;")
    return c[:60] or None


def _looks_bad(c):
    """A condition unusable as a CT.gov term: None, too long, or still prose-like."""
    if not c:
        return True
    return len(c) > 45 or len(c.split()) > 6 or bool(re.search(r"\b(patient|treatment|following|adult)\b", c, re.I))


def _resolve_conditions(items):
    """items=[(tid, molecule, brand, raw_cond)] with a bad condition → {tid: clean_condition} via claude -p
    (Max plan). Grounded: the drug's PRIMARY FDA-approved indication as a short ClinicalTrials.gov condition."""
    if not items:
        return {}
    listing = "\n".join(f"- {tid} | {mol} | brand {brand}" for tid, mol, brand, _ in items)
    prompt = (
        "For each FDA-approved drug below, give its PRIMARY approved indication as a SHORT ClinicalTrials.gov "
        "condition term (the disease, 2-4 words, e.g. 'heart failure', 'renal cell carcinoma', 'HIV', "
        "'plaque psoriasis', 'multiple myeloma'). Use the real label indication; if a combination, use the "
        "shared indication. Output ONLY a JSON object mapping each target_id EXACTLY to its condition string. "
        "DRUGS (target_id | molecule | brand):\n" + listing)
    try:
        r = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True, text=True, cwd="/tmp", timeout=240)
        mt = re.search(r"\{.*\}", r.stdout or "", re.S)
        return {k: v for k, v in (json.loads(mt.group(0)) if mt else {}).items() if isinstance(v, str)}
    except Exception as e:
        print(f"  condition-resolve failed ({str(e)[:80]})", flush=True)
        return {}


def acquire(tickers):
    cfg = L.load_config()
    uni = [m for m in stages.load_universe(cfg) if m.get("ticker") in tickers]
    # 1. derive a condition per drug; collect the bad ones for agentic resolution
    conds, bad = {}, []
    for m in uni:
        tid = stages._tid(m)
        _, c, _, _ = classify.ta_and_condition(m["molecule"])
        c = _clean(c)
        conds[tid] = c
        if _looks_bad(c):
            bad.append((tid, m["molecule"], m.get("brand"), c))
    print(f"acquire_kols: {len(uni)} drugs across {sorted(tickers)} · {len(bad)} need a resolved condition", flush=True)
    resolved = _resolve_conditions(bad)
    for tid, c in resolved.items():
        conds[tid] = _clean(c) or conds.get(tid)
    # 2. grounded CT.gov acquisition per drug
    pin_path = L.ROOT / "run" / "enrichment" / "kol_named.json"
    pin = L.read_json(pin_path) if pin_path.exists() else {}
    filled = 0
    for m in uni:
        tid = stages._tid(m)
        cond = conds.get(tid)
        if not cond:
            print(f"  {tid:50} (no condition) -> skip", flush=True)
            continue
        try:
            ks = kol.kols_for(cond, 5, m.get("company"), m["molecule"]) or []
        except Exception:
            ks = []
        if ks:
            pin[tid] = ks
            filled += 1
        print(f"  {tid:50} cond={repr(cond)[:24]:26} -> {len(ks)} KOLs", flush=True)
    L.write_json(pin_path, pin)
    print(f"acquire_kols: {filled}/{len(uni)} drugs filled this pass · kol_named.json now {len(pin)} drugs "
          f"({sum(len(v) for v in pin.values())} investigators total)", flush=True)
    return pin


if __name__ == "__main__":
    tk = set(t.upper() for t in sys.argv[1:]) or {"VRTX"}
    acquire(tk)
