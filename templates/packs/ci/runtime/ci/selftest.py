"""selftest.py — end-to-end smoke + the anti-hallucination assertions.

Proves the harness actually CATCHES fabrication, not just that it runs:
  1. full run gates green
  2. metrics reproduce byte-equal
  3. a fabricated revenue figure FAILS the substring-verification gate
  4. a tampered materialized metric FAILS the reproducibility gate
  5. network=none fetch is denied
  6. out-of-allowlist host is denied
  7. confidence headline == sum(dims)*4
"""
from __future__ import annotations
import copy
import json
import sys

from . import ci_lib as L
from . import net
from . import run
from . import stages
from . import validate


def cwork_guard() -> tuple[bool, list]:
    """011 [CWORK] — the harness data path uses cowork (Max-plan `claude -p`) ONLY: no metered model-API SDK is
    imported and no metered API key is READ anywhere in .ci/bin; and the agentic runner (cowork.py) + the
    add-target orchestrator route through it. Prose/docstring mentions of a key (e.g. 'no ANTHROPIC_API_KEY') are
    NOT usage, so the key check matches os.environ/getenv access only."""
    import re as _re
    bind = L.ROOT / "bin"
    imp = _re.compile(r"^\s*(?:from|import)\s+(?:anthropic|openai|openrouter|cohere|mistralai|google\.generativeai)\b", _re.M)
    key = _re.compile(r"(?:os\.environ|environ|getenv)\s*(?:\.get)?\s*[\[(]\s*['\"](?:ANTHROPIC|OPENAI|OPENROUTER|NVIDIA|COHERE|MISTRAL)_API_KEY")
    offenders = []
    for p in sorted(bind.glob("*.py")):
        txt = p.read_text()
        if imp.search(txt):
            offenders.append(f"{p.name}: metered model-SDK import")
        if key.search(txt):
            offenders.append(f"{p.name}: metered API key read")
    cw = (bind / "cowork.py").read_text()
    if not ("subprocess.run([CLAUDE" in cw and "def run(" in cw):
        offenders.append("cowork.py is not the claude -p runner")
    # runtime enforcement: cowork must hand claude -p an env with the metered auth vars STRIPPED, so an
    # ambient ANTHROPIC_API_KEY (e.g. from `doppler run`) can't hijack it out of the Max-plan session.
    if not ("env=_claude_env()" in cw and "ANTHROPIC_API_KEY" in cw and "env.pop(" in cw):
        offenders.append("cowork.py does not scrub the metered API key from the claude -p env")
    # DKOSPLAT-88: every call is isolated from the developer's personal Claude config, and cowork is
    # the only module that starts claude (a module with its own argv skips the isolation and the floor).
    from . import cowork
    iso = list(cowork._ISOLATION)
    for flag, value in (("--setting-sources", ""), ("--tools", "")):
        if flag not in iso or iso[iso.index(flag) + 1] != value:
            offenders.append(f"cowork claude -p is missing {flag} {value!r}")
    if "--strict-mcp-config" not in iso or "--mcp-config" in iso:
        offenders.append("cowork claude -p may load MCP servers")
    if cowork._claude_env().get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") != "1":
        offenders.append("cowork claude -p runs with auto-memory on")
    spawn = _re.compile(r"\[\s*(?:CLAUDE|['\"]claude['\"])\s*,|^CLAUDE\s*=", _re.M)
    for p in sorted(bind.glob("*.py")):
        if p.name not in ("cowork.py", "selftest.py") and spawn.search(p.read_text()):
            offenders.append(f"{p.name}: starts claude itself instead of cowork.claude_p")
    if "cowork" not in (bind / "target_add.py").read_text():
        offenders.append("target_add.py not routed via cowork")
    return (not offenders), offenders


def add_target_checks() -> tuple[bool, list]:
    """011 — deterministic (no network/DB) add-target assertions: cited-or-GAP admission, idempotent append,
    and that the target gate BITES a mislabelled (gap-with-revenue) admission."""
    from . import discover
    import tempfile
    import os as _os
    fails = []
    if discover.set_admission({"ticker": "BMY", "molecule": "apixaban", "loe_date": "2026-11",
                               "filing": {"extraction": {"value_musd": 13338.0, "quote": "Eliquis $13,338 million"}}})["admission"] != "ranked":
        fails.append("verified revenue not admitted ranked")
    if discover.set_admission({"ticker": "X", "molecule": "x", "filing": {}})["admission"] != "gap_unranked":
        fails.append("no-revenue not admitted gap_unranked")
    tf = tempfile.mktemp(suffix=".json")
    r = discover._pipeline_record(company="BMY", ticker="BMY", hq_country="USA", brand="Eliquis",
                                  molecule="Apixaban", ta=None, loe=None, months=None,
                                  rev=13338.0, quote="Eliquis $13,338 million")
    a1, u1 = discover.add_targets([r], tf)
    a2, u2 = discover.add_targets([r], tf)                       # re-add → update in place, no duplicate
    if not (a1 == 1 and u1 == 0 and a2 == 0 and u2 == 1 and len(json.load(open(tf))["molecules"]) == 1):
        fails.append("admission not idempotent")
    _os.remove(tf)
    save = stages.load_universe
    stages.load_universe = lambda cfg: [{"company": "Z", "ticker": "Z", "molecule": "b", "brand": "B",
                                         "admission": "gap_unranked", "gap_reason": "x",
                                         "filing": {"extraction": {"value_musd": 10.0, "quote": "B $10 million"}}}]
    try:
        ok_gate, _ = validate.run_gate("target", L.load_config())
    finally:
        stages.load_universe = save
    if ok_gate:
        fails.append("target gate did NOT catch a gap_unranked row carrying a revenue figure")
    return (not fails), fails


def main() -> int:
    # --quick: the deterministic add-target checks ONLY (no pipeline/DB/network) — runnable anywhere.
    if "--quick" in sys.argv:
        quick = [("[CWORK] no metered model API in .ci/bin; cowork is the runner", cwork_guard()),
                 ("add-target: cited-or-GAP admission + idempotency + gate bites", add_target_checks())]
        npass = sum(1 for _, (ok, _d) in quick if ok)
        for name, (ok, detail) in quick:
            print(("  PASS" if ok else "  FAIL"), name, ("" if ok else f" — {detail}"))
        print(f"selftest --quick: {npass}/{len(quick)}")
        return 0 if npass == len(quick) else 1

    cfg = L.load_config()
    ao = L.PROJECT / cfg["paths"]["analysis_out"]
    results = []

    # 1. full run green
    results.append(("run all → all gates ✅", run.main(["all"]) == 0))

    # 2. metrics reproduce byte-equal
    ml = L.read_jsonl(ao / "metric-ledger.jsonl")
    fresh = {m["metric_id"]: m for m in stages.market_metrics(cfg)}
    results.append(("metrics reproduce byte-equal",
                    all(fresh[m["metric_id"]]["value"] == m["value"] for m in ml)))

    # 3. fabricated figure FAILS substring gate
    ev = L.read_jsonl(ao / "evidence-ledger.jsonl")
    bak = copy.deepcopy(ev)
    ev[0]["value"] = 99999
    ev[0]["quote"] = "Worldwide Eliquis revenues were $99,999 million in 2024"
    L.write_jsonl(ao / "evidence-ledger.jsonl", ev)
    ok, _ = validate.run_gate("market", cfg)
    results.append(("fabricated figure FAILS substring gate", not ok))
    L.write_jsonl(ao / "evidence-ledger.jsonl", bak)

    # 4. tampered metric FAILS reproducibility gate
    ml2 = L.read_jsonl(ao / "metric-ledger.jsonl")
    mbak = copy.deepcopy(ml2)
    ml2[0]["value"] = ml2[0]["value"] + 1234
    L.write_jsonl(ao / "metric-ledger.jsonl", ml2)
    ok, _ = validate.run_gate("market", cfg)
    results.append(("tampered metric FAILS reproducibility gate", not ok))
    L.write_jsonl(ao / "metric-ledger.jsonl", mbak)

    # 5. network=none denied
    try:
        net.fetch("https://data.sec.gov/x", "none")
        r5 = False
    except net.NetworkDenied:
        r5 = True
    results.append(("network=none fetch denied", r5))

    # 6. out-of-allowlist denied
    try:
        net.fetch("https://evil.example.com/x", "read-allowlist")
        r6 = False
    except net.NetworkDenied:
        r6 = True
    results.append(("out-of-allowlist host denied", r6))

    # 7. confidence invariant
    c = L.confidence({"source_tier": 5, "recency": 4, "corroboration": 4,
                      "specificity": 4, "derivation_strength": 5})
    results.append(("confidence headline == sum*4", c["headline"] == 22 * 4))

    # 8. capability manifest validates; a tampered manifest FAILS the capabilities gate
    ok_good, _ = validate.run_gate("capabilities", cfg)
    bak_caps = L._CAPS[0]
    L._CAPS[0] = {"services": [{"id": "x", "name": "X", "status": "bogus", "fit": {"always": True}}],
                  "geo": {"in_scope": ["USA"]}}
    ok_bad, _ = validate.run_gate("capabilities", cfg)
    L._CAPS[0] = bak_caps
    results.append(("manifest validates; tampered manifest fails gate", ok_good and not ok_bad))

    # 9. a fabricated (uncited) buyer trait FAILS the buyer_profile gate (004)
    bp = ao / "buyers.json"
    orig = bp.read_text()
    data = json.loads(orig)
    k = next(iter(data), None)
    if k is not None:
        data[k] = data[k] + [{"role": "X", "tier": "operational", "primary_priority": "revenue-growth",
                              "background": "commercial", "communication_style": "data-driven",
                              "engagement_angle": "Lead with top-line upside — new-segment capture + share defense, quantified.",
                              "quotes": [], "profile_sources": []}]   # non-GAP priority, UNCITED
        bp.write_text(json.dumps(data))
        ok_bp, _ = validate.run_gate("buyer_profile", cfg)
        bp.write_text(orig)
        results.append(("uncited buyer trait FAILS buyer_profile gate", not ok_bp))

    # 10. a fabricated TAM on a GAP funnel FAILS the market_funnel gate (005)
    tp = ao / "targets.json"
    torig = tp.read_text()
    tg = json.loads(torig)
    gi = next((i for i, t in enumerate(tg) if (t.get("funnel") or {}).get("label") == "GAP"), None)
    if gi is not None:
        tg[gi]["funnel"]["tam_musd"] = 999999      # fabricated TAM where population is GAP
        tp.write_text(json.dumps(tg))
        ok_mf, _ = validate.run_gate("market_funnel", cfg)
        tp.write_text(torig)
        results.append(("fabricated TAM on a GAP funnel FAILS market_funnel gate", not ok_mf))

    # 11. an orphan claim and a mislabelled erosion FAIL the lineage gate (006 [CITED])
    lp = ao / "lineage.json"
    if lp.exists():
        lorig = lp.read_text()
        ld = json.loads(lorig)
        lk = next(iter(ld), None)
        if lk is not None:
            # (a) orphan — a non-GAP number with neither citation nor metric id
            ld[lk]["__orphan__"] = {"source_id": "x", "retrieved_at": "v1", "evidence": "",
                                    "label": "CONFIRMED", "confidence": None}
            lp.write_text(json.dumps(ld))
            ok_orphan, _ = validate.run_gate("lineage", cfg)
            # (b) mislabel — a modelled erosion value labelled CONFIRMED
            ld2 = json.loads(lorig)
            ld2[lk]["erosion_y1"] = {"source_id": "x", "retrieved_at": "v1", "evidence": "[m:erosion_x]",
                                     "label": "CONFIRMED", "confidence": None}
            lp.write_text(json.dumps(ld2))
            ok_mislabel, _ = validate.run_gate("lineage", cfg)
            lp.write_text(lorig)
            results.append(("orphan claim + mislabelled erosion FAIL lineage gate",
                            (not ok_orphan) and (not ok_mislabel)))

    # 12. add-target: [CWORK] no metered API + cited-or-GAP admission + idempotency + gate bites (011)
    results.append(("[CWORK] no metered model API in .ci/bin; cowork is the runner", cwork_guard()[0]))
    results.append(("add-target: cited-or-GAP admission + idempotency + gate bites", add_target_checks()[0]))

    run.main(["all"])      # leave a clean, green state

    npass = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(("  PASS" if ok else "  FAIL"), name)
    print(f"selftest: {npass}/{len(results)}")
    return 0 if npass == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
