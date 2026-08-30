"""run.py — the orchestrator.  Stage-table driven, gated, resumable.

  python3 .ci/bin/run.py all        # run every stage
  python3 .ci/bin/run.py 06         # run one stage by id
  python3 .ci/bin/run.py --resume   # continue at the first non-✅ stage

Protocol: run stage → gate → on fail re-run the owning stage once → re-gate →
on pass ✅ + advance, on second fail ⛔ + stop. State in run/state.json.
"""
from __future__ import annotations
import os
import socket
import sys

from . import ci_lib as L
from . import stages
from . import validate

# A dead/slow external socket must NEVER hang the whole gated DAG. The harness has stages + pinned-loaders
# that fetch live (SEC/CT.gov/openFDA via urllib) with no per-call timeout, so a single stalled connection
# blocks run.py indefinitely (observed during a full re-rank over the live universe — feature 011). Set a
# process-wide default socket timeout so every blocking fetch is bounded; the callers are already GAP-safe
# (try/except → GAP), so a timeout degrades to an honest GAP, never an infinite hang. Override via CI_NET_TIMEOUT.
_NET_TIMEOUT = float(os.environ.get("CI_NET_TIMEOUT", "45"))
if _NET_TIMEOUT > 0:
    socket.setdefaulttimeout(_NET_TIMEOUT)


def run_stage(s, cfg):
    stages.STAGE_FUNCS[s["func"]](cfg)


def main(argv) -> int:
    cfg = L.load_config()
    st = L.load_state()
    st.setdefault("stages", {})
    order = cfg["stages"]
    arg = argv[0] if argv else "all"

    if arg == "--resume":
        targets = [s for s in order if st["stages"].get(s["id"], {}).get("status") != "✅"]
    elif arg == "all":
        targets = order
    elif arg == "rerank":
        # The add-target re-rank: run only stages NOT flagged `rerank: false` in config.yaml. Live-acquisition
        # stages (re-fetching KOLs/competitor trials/buyers over the WHOLE universe) are flagged off — a single
        # target's agentic data is already acquired by target_add's enrich step; those stages keep their prior
        # pinned artifacts. Ranking computes from the universe rows, so the new target still ranks correctly.
        targets = [s for s in order if s.get("rerank", True)]
    else:
        targets = [s for s in order if s["id"] == arg]
        if not targets:
            print(f"unknown stage {arg!r}")
            return 2

    for s in targets:
        try:
            run_stage(s, cfg)
        except Exception as e:                       # stage crashed
            st["stages"][s["id"]] = {"status": "⛔", "error": str(e)}
            L.save_state(st)
            print(f"{s['id']} {s['name']}: ERROR {e}")
            return 1
        ok, fails = validate.run_gate(s["gate"], cfg)
        if not ok:                                   # re-run owning stage once
            run_stage(s, cfg)
            ok, fails = validate.run_gate(s["gate"], cfg)
        if ok:
            st["stages"][s["id"]] = {"status": "✅"}
            print(f"{s['id']} {s['name']}: ✅")
        else:
            st["stages"][s["id"]] = {"status": "⛔", "fails": fails}
            L.save_state(st)
            print(f"{s['id']} {s['name']}: ⛔")
            for x in fails:
                print("   -", x)
            return 1
        L.save_state(st)

    # B023 — persist the whole run into Postgres (the durable, append-only store the API serves).
    # No-op without DATABASE_URL. Files remain only as the harness's transient working format.
    if arg in ("all", "--resume") and os.environ.get("DATABASE_URL"):
        try:
            from . import materialize
            materialize.main()
        except Exception as e:
            print(f"materialize: skipped ({str(e)[:80]})")

    print("done.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
