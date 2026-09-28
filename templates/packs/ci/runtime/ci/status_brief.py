"""status_brief.py — a one-screen orientation on the `.ci` harness's live state (D017 SessionStart hook).

Prints: the live snapshot, the target count, the GAP counts by field (the operator's first question), and
the last gated-run state. DB-independent — reads the on-disk analysis artifacts (the source of what's
materialized), so it works even when the Docker DB is wedged. Fast + never raises.
"""
from __future__ import annotations
import json

from . import context as _ctx

_RUN = _ctx.run_dir()
AO = _RUN / "analysis"
STATE = _RUN / "state.json"
ENR = _RUN / "enrichment"
DISC = _RUN / "discovered"


def _load(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def main() -> int:
    T = _load(AO / "targets.json") or []
    n = len(T)
    if not n:
        print("· .ci: no materialized targets on disk — run `ci-run all` (then materialize).")
        return 0

    def miss(pred):
        return sum(1 for t in T if pred(t))

    rev_gap = miss(lambda t: not t.get("market_usd_m"))
    epi_pin = _load(ENR / "epi_named.json") or {}
    epi_gap = miss(lambda t: not t.get("epi") and t["target_id"] not in epi_pin)
    arch_gap = miss(lambda t: not t.get("archetype"))

    # archetype distribution (a quick health signal — should be varied, not 1-2 values)
    from collections import Counter
    arch = Counter((t.get("archetype") or "—") for t in T)
    arch_str = ", ".join(f"{k} {v}" for k, v in arch.most_common(6))

    st = _load(STATE) or {}
    stages = st.get("stages", {})
    ok = sum(1 for s in stages.values() if s.get("status") == "✅")
    bad = [k for k, s in stages.items() if s.get("status") == "⛔"]

    decks = len(list((AO / "decks").glob("AGENTIC_*.html"))) if (AO / "decks").exists() else 0

    print(f"· .ci harness · {n} targets · {arch_str}")
    print(f"  gaps: revenue {rev_gap}/{n} · epi {epi_gap}/{n} (pin {len(epi_pin)}) · archetype {arch_gap}/{n}"
          f"  ·  decks {decks}")
    print(f"  run: {ok} stages ✅" + (f" · ⛔ {', '.join(bad)}" if bad else "")
          + "  ·  read `.ci/reference/` + `ci-gaps` / `ci-deck` / `ci-verify`")

    # add-target (011): admitted (ranked / GAP) + staged counts — `ci-target add "<drug|company>"`
    uni = _load(DISC / "universe.pipeline.json") or {}
    admitted = [m for m in uni.get("molecules", []) if "admission" in m]
    if admitted:
        ranked = sum(1 for m in admitted if m.get("admission") == "ranked")
        staged = len((_load(DISC / "staging.json") or {}).get("staged", []))
        print(f"  ci-target: {len(admitted)} added ({ranked} ranked / {len(admitted) - ranked} GAP)"
              + (f" · {staged} staged" if staged else "") + "  ·  `ci-target add \"<drug|company>\"`")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        pass  # a status brief must never break the session
