"""Which executor should run this wave — swarm, implement, or interactive. [TESTE] [NOLOG]

`dkify swarm` and `dkify implement` both execute a task list correctly. Choosing between them
was left to whoever typed the command, and the wrong choice is expensive in both directions:

- **swarm on a one-task wave** pays worktree creation, a branch, a merge commit and a worktree
  removal to run exactly one task. Pure overhead, no parallelism to recover it.
- **implement on a wide independent wave** throws away the thing the dependency graph was
  computed for. Ten 4-wide waves run as forty serial tasks.
- **swarm on a wave the graph says collides** is refused by the planner, but the operator only
  finds out after choosing.

The rules below are deterministic and each states its reason, because an oracle that cannot be
argued with is one people route around. Nothing here is a model call.

CALIBRATION. The crossover between "parallel wins" and "serial wins" is not a universal
constant — it depends on how long this project's tasks actually take under each transport, and
that varies by an order of magnitude between a fixture edit and a service implementation. So it
is measured from the ledger rather than hardcoded: median observed duration per transport, for
finished tasks of this project. Defaults apply only until there is history, and the output says
which it used, so a surprising recommendation can be checked rather than believed.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from pathlib import Path

# Used only until the ledger has history. Deliberately conservative: a fresh project has no
# evidence, and the honest default is the transport that cannot be wrong about isolation.
DEFAULT_HEADLESS_S = 420.0
DEFAULT_INTERACTIVE_S = 90.0
MIN_SAMPLES = 3
RECENT_RUNS = 50
# A gated task runs at least one gate subprocess and a git commit. Anything faster than this
# is the CLOCK, not the work — and `> 0` was not enough of a filter: six runs recorded before
# the interactive stamp was fixed came through at sub-millisecond, passed the zero check, and
# dragged the median to nil. A transport that appears to take no time wins every comparison
# it should sometimes lose.
MIN_PLAUSIBLE_S = 1.0


@dataclass
class Rates:
    headless_s: float = DEFAULT_HEADLESS_S
    interactive_s: float = DEFAULT_INTERACTIVE_S
    headless_n: int = 0
    interactive_n: int = 0

    @property
    def measured(self) -> bool:
        return self.headless_n >= MIN_SAMPLES or self.interactive_n >= MIN_SAMPLES

    def source(self) -> str:
        if not self.measured:
            return "defaults (no ledger history yet)"
        parts = []
        if self.headless_n:
            parts.append(f"headless {self.headless_s:.0f}s from {self.headless_n} run(s)")
        if self.interactive_n:
            parts.append(f"interactive {self.interactive_s:.0f}s from {self.interactive_n} run(s)")
        return "measured — " + ", ".join(parts)


@dataclass
class Advice:
    wave: int
    tasks: list[str]
    executor: str            # swarm | implement | interactive
    reason: str
    conflicts: list[str] = field(default_factory=list)
    est_seconds: float | None = None

    @property
    def command(self) -> str:
        if self.executor == "swarm":
            return "dkify swarm run --agent claude --stage"
        if self.executor == "interactive":
            return f"dkify implement begin --task {self.tasks[0]}   (then verify, per task)"
        return "dkify implement run --agent claude --stage"


def observed_rates(project_root: Path) -> Rates:
    """Median finished-task duration per transport, from this project's ledger."""
    from dkify.ledger import Ledger

    buckets: dict[str, list[float]] = {"headless": [], "interactive": []}
    try:
        ledger = Ledger(Path(project_root))
        index = ledger.index()
    except Exception:
        # Advice must never be the thing that breaks a run. No ledger, no measurement.
        return Rates()

    # `index()` returns a SUMMARY row — run_id, command, outcome, ts — and no timestamps or
    # payload. Reading durations off it skipped every row for a missing `started_at` and
    # reported "no ledger history yet" while sitting on a dozen usable runs. The full record
    # needs `load()`, so take the most recent candidates and load those.
    #
    # Bounded on purpose: a long-lived project has thousands of runs and advice is not worth a
    # full-table walk. Recent runs are also the better estimator — task size drifts as a
    # feature moves from fixtures to services, and a six-month-old median describes work that
    # is no longer representative.
    candidates = [r for r in index
                  if r.get("command") in ("dk-implement", "dk.implement")
                  and r.get("outcome") == "done"][-RECENT_RUNS:]
    for summary in candidates:
        try:
            row = ledger.load(summary["run_id"]) or {}
        except Exception:
            continue
        if not row.get("started_at") or not row.get("ended_at"):
            continue
        seconds = _span(row["started_at"], row["ended_at"])
        # A near-zero span is a clock artefact, not a task that took no time.
        if seconds is None or seconds < MIN_PLAUSIBLE_S:
            continue
        transport = ((row.get("result") or {}) or {}).get("transport")
        buckets["interactive" if transport == "interactive" else "headless"].append(seconds)

    rates = Rates()
    if buckets["headless"]:
        rates.headless_n = len(buckets["headless"])
        if rates.headless_n >= MIN_SAMPLES:
            rates.headless_s = statistics.median(buckets["headless"])
    if buckets["interactive"]:
        rates.interactive_n = len(buckets["interactive"])
        if rates.interactive_n >= MIN_SAMPLES:
            rates.interactive_s = statistics.median(buckets["interactive"])
    return rates


def _span(start: str, end: str) -> float | None:
    from datetime import datetime

    try:
        return (datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))).total_seconds()
    except (TypeError, ValueError):
        return None


def advise_waves(waves: list[list[str]], *, conflicts: dict[int, list[str]] | None = None,
                 rates: Rates | None = None, mode: str = "headless",
                 max_workers: int = 4, unattended: bool = False) -> list[Advice]:
    """One recommendation per wave, in wave order. Pure — no I/O, so it is trivially testable."""
    rates = rates or Rates()
    conflicts = conflicts or {}
    out: list[Advice] = []

    for index, tasks in enumerate(waves, 1):
        width = len(tasks)
        wave_conflicts = conflicts.get(index, [])

        if width == 1:
            out.append(Advice(index, tasks, "implement",
                              "one task — a worktree, a branch and a merge commit to run it "
                              "alone is overhead with no parallelism to recover it",
                              est_seconds=rates.headless_s))
            continue

        # NOTE: a wave never contains an internal file conflict. `Graph.waves()` splits on
        # that — "topological levels, split so that no wave contains a file conflict" — so a
        # rule testing for one here could never fire. Conflicts are why a wave is NARROW
        # (the colliding task was pushed to a later wave), which shows up as width, not as a
        # separate case. Recorded because the obvious rule to write here is the wrong one.
        lanes = max(1, min(max_workers, width))
        # A wave's cost is its SLOWEST member, not the sum: integration waits for the whole
        # wave. With more tasks than lanes it is the slowest of ceil(width/lanes) rounds.
        rounds = -(-width // lanes)
        swarm_cost = rates.headless_s * rounds
        serial_cost = rates.interactive_s * width

        if mode == "interactive" and not unattended and serial_cost < swarm_cost:
            # "measured" only when it IS measured. Saying it of a default is the kind of
            # borrowed authority that stops people checking a recommendation — and the whole
            # reason each rule states its reason is so a surprising one can be checked.
            provenance = "measured" if rates.interactive_n >= MIN_SAMPLES else "assumed"
            out.append(Advice(index, tasks, "interactive",
                              f"{width} tasks at {provenance} {rates.interactive_s:.0f}s each "
                              f"({serial_cost / 60:.1f} min) beats {rounds} swarm round(s) at "
                              f"{'measured' if rates.headless_n >= MIN_SAMPLES else 'assumed'} "
                              f"{rates.headless_s:.0f}s ({swarm_cost / 60:.1f} min), and the caller "
                              "already holds the context a cold worker would re-read",
                              est_seconds=serial_cost))
            continue

        why = f"{width} independent tasks across {lanes} lane(s)"
        if unattended:
            why += " — and swarm runs unattended, where interactive occupies the session"
        out.append(Advice(index, tasks, "swarm", why, est_seconds=swarm_cost))

    return out
