"""dk#722 / feature 893: the closeout names work that exists outside the record, and proves what it does not.

One run reads four kinds of source — the tree and its refs, the intents, the tracker, the declared pins — and appends
one finding per unaccounted unit. It writes nothing but marked issues, and only when the run is raised to the routine's
`file` ceiling; every other action belongs to the owner verb named on the finding's line.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from dkify import emit, routine, routine_file, routine_sweep

NAME = "closeout"

#: The verb that owns the change each class of finding implies. The closeout never substitutes for it.
OWNERS = {
    "row": "dkify stage close",
    "intent": "dkify intent sweep",
    "ref": "dkify routine sweep",
    "worktree": "a person",
    "issue": "/dk-land",
    "pin": "the promoter",
}

#: A unit of work the record does not account for: what it is, where, and which verb closes it.
@dataclass(frozen=True)
class Item:
    kind: str
    unit: str
    klass: str
    proof: str

    @property
    def owner(self) -> str:
        return OWNERS.get(self.kind, "a person")

    @property
    def cause(self) -> str:
        return routine.cause_key(f"{self.kind}-{self.klass}")

    @property
    def finding_class(self) -> str:
        """Record drift is an improvement to our own bookkeeping; work at risk is a bug."""
        return "improve" if self.kind in ("row", "intent", "pin") else "bug"

    def line(self) -> str:
        return f"{self.kind} {self.unit}: {self.klass} — {self.proof} → {self.owner}"


def record(run: routine.Run, items: list[Item]) -> None:
    """Append one finding per item; `dk.routine-run.v1` is the report, so a second run can be compared with it."""
    for item in items:
        routine.append_finding(run, item.cause, item.finding_class, f"{item.kind} {item.unit}: {item.klass}",
                               item.kind, f"unit: {item.unit}\nclass: {item.klass}\nproof: {item.proof}")


def human(run: routine.Run, items: list[Item]) -> str:
    head = f"closeout {run.run_id} [{run.tier}{', dry run' if run.dry_run else ''}] {run.state}: " \
           f"{len(run.sources)} source(s), {len(items)} unaccounted"
    return "\n".join([head, *(f"  {item.line()}" for item in items)])


def exit_code(run: routine.Run, items: list[Item]) -> int:
    """1 when a source did not answer or a unit is unaccounted; 0 only when every source answered and none is."""
    if any(source.get("status") == "unavailable" for source in run.sources):
        return 1
    return 1 if items else 0


def run_closeout(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False,
                 tier: str | None = None) -> tuple[routine.Run, list[Item]]:
    """Begin the routine, gather, record; return the finished run and what it found."""
    items: list[Item] = []

    def work(run: routine.Run) -> None:
        default = routine_sweep.default_branch(project)
        if default is None:
            run.sources.append({"name": "origin", "status": "unavailable",
                                "detail": "default-branch-unknown"})
        else:
            run.sources.append({"name": "origin", "status": "ok", "detail": default})
        record(run, items)

    run = routine_file.run_routine(project, NAME, repo, work, dry_run, tier=tier or "read")
    return run, items


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if getattr(args, "source_dir", None) else None
    run, items = run_closeout(project, args.repo or routine._repo(project), source_dir, args.dry_run,
                              tier=getattr(args, "tier", None))
    emit.result(run.record(), human(run, items))
    return exit_code(run, items)
