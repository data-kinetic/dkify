"""acquire_run.py — the agentic-acquisition orchestrator (D017).

Runs the `.ci` enrichment steps in DEPENDENCY ORDER, each writing its pinned artifact, each resumable
(skip a step whose pin is already present unless --force). Post-migration each step's enrichment routes
through `cowork.run(agent, …)` reading its `.ci/agents/<name>.md` contract; this orchestrator is agnostic
to that — it owns the ORDER + the resume/gate, the cowork runner owns the SEC-safe concurrency.

  ci enrich              # the full agentic-enrichment DAG, resumable
  ci enrich classify     # one step
  ci enrich --force      # re-run even where a pin exists

Dependency DAG:
  classify ─▶ (epi ∥ drug-revenue ∥ biologics ∥ loe-settlement) ─▶ (buyers ∥ transcripts ∥ successor) ─▶ (kol ∥ triggers)
"""
from __future__ import annotations
import subprocess
import sys

from . import ci_lib as L

ENR = L.ROOT / "run" / "enrichment"

# step → (pin file that means "done", the command to run it). Each step runs the corresponding package
# module in MODULE form (`python -m ci.<mod>`) so its relative imports + PackContext resolve correctly;
# the module routes its cowork through ci.cowork.
def _step(mod, *flags):
    return [sys.executable, "-m", f"ci.{mod}", *flags]


STEPS = [
    ("classify",      None,                          _step("run", "24")),                 # classify stage
    ("epi",           ENR / "epi_named.json",        _step("epi", "--enrich-all", "--workers", "6")),
    ("drug-revenue",  None,                          _step("drugrev", "--all", "--workers", "2")),
    ("biologics",     None,                          _step("biologics", "--enrich-universe")),
    ("biosim-dev",    ENR / "biosim_pipeline.json",  _step("biosim_dev", "--all", "--workers", "8")),
    ("reimbursement", ENR / "reimbursement.json",    _step("hta_ingest", "--nice", "--gba", "--has")),
    ("ob-exclusivity", ENR / "ob_exclusivity.json",  _step("ob_exclusivity")),
    ("transcripts",   ENR / "earnings.json",         _step("transcripts", "--all")),
    ("buyers",        ENR / "buyers_named.json",      _step("buyer", "--all")),
    ("successor",     ENR / "successors.json",        _step("successor", "--all")),
    ("kol",           ENR / "people.json",            _step("kol", "--all")),
]


def run_step(name, pin, cmd, force=False) -> bool:
    if pin is not None and pin.exists() and not force:
        print(f"· {name}: pin present ({pin.name}) — skip (use --force to re-run)", flush=True)
        return True
    print(f"▶ {name}: {' '.join(cmd[1:])}", flush=True)
    try:
        r = subprocess.run(cmd, cwd=str(L.PROJECT))
        ok = r.returncode == 0
        print(f"{'✓' if ok else '⛔'} {name}: exit {r.returncode}", flush=True)
        return ok
    except Exception as e:
        print(f"⛔ {name}: {str(e)[:120]}", flush=True)
        return False


def main(argv) -> int:
    force = "--force" in argv
    only = [a for a in argv if not a.startswith("--")]
    steps = [s for s in STEPS if (not only or s[0] in only)]
    print(f"acquire_run: {len(steps)} step(s){' (force)' if force else ''}. "
          f"Cited-or-GAP; SEC concurrency bounded by cowork._SEM.", flush=True)
    failed = []
    for name, pin, cmd in steps:
        if not run_step(name, pin, cmd, force):
            failed.append(name)                       # continue — a blocked step must not stop the DAG
    print(f"acquire_run: done. {len(steps) - len(failed)}/{len(steps)} ok"
          + (f" · failed: {', '.join(failed)}" if failed else ""))
    print("Next: `ci.materialize` to re-run dependents + materialize + verify in the API.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
