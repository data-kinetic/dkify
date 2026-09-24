"""Phase + parallelism scheduler for `dkd run --feature ... --parallel N`.

Walks tasks.md respecting phase order and the `[P]` marker. Tasks within
a phase are batched into "waves":
  - sequential tasks → wave of size 1 (run alone)
  - consecutive [P] tasks → wave of size <=N (fanned out)
A non-`[P]` task in the middle of a phase is its own wave and serializes the rest.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from dkd.tasks import Task


@dataclass(frozen=True)
class Wave:
    phase_label: str
    tasks: tuple[Task, ...]
    parallel: bool  # True iff len(tasks) > 1


def group_by_phase(tasks: Iterable[Task]) -> list[tuple[str, list[Task]]]:
    """Group tasks by phase_label preserving source order. Skips done and held
    (deferred/blocked) tasks."""
    out: list[tuple[str, list[Task]]] = []
    cur_label: str | None = None
    cur_bucket: list[Task] = []
    for t in tasks:
        if t.done or t.held:
            continue
        if t.phase_label != cur_label:
            if cur_bucket:
                out.append((cur_label or "", cur_bucket))
            cur_label = t.phase_label
            cur_bucket = []
        cur_bucket.append(t)
    if cur_bucket:
        out.append((cur_label or "", cur_bucket))
    return out


def plan_waves(tasks: Iterable[Task], *, max_parallel: int) -> list[Wave]:
    """Return the execution waves for the given tasks.

    A non-[P] task always forms its own wave. Consecutive [P] tasks are
    chunked into groups of at most max_parallel.
    """
    if max_parallel < 1:
        raise ValueError("max_parallel must be >= 1")

    waves: list[Wave] = []
    for label, bucket in group_by_phase(tasks):
        i = 0
        while i < len(bucket):
            t = bucket[i]
            if not t.parallelizable:
                waves.append(Wave(phase_label=label, tasks=(t,), parallel=False))
                i += 1
                continue
            # Greedy run of consecutive [P] tasks, capped at max_parallel.
            j = i
            while j < len(bucket) and bucket[j].parallelizable and (j - i) < max_parallel:
                j += 1
            chunk = tuple(bucket[i:j])
            waves.append(
                Wave(phase_label=label, tasks=chunk, parallel=len(chunk) > 1)
            )
            i = j
    return waves
