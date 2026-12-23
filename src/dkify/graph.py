"""The feature's dependency graph, computed from `tasks.parse()` rows on every call.

Nothing is stored between calls: parsing 300 rows takes milliseconds, so there is no
graph.json, no fingerprint and no staleness to manage.

Edges:
- depends-on: declared (`[needs:T004]`) or inferred from phase order — every task
  depends on every task of the nearest preceding non-empty `## Phase`. Waves therefore
  never cross a phase heading; `[P]` is decoration and waves do not read it.
- touches-file: the row's declaration clause. A trailing `/` means "any file beneath".
- conflicts-with: two rows touching the same file, or one touching a directory prefix
  of the other's file. Conflicting rows never share a wave.

Queries: check, waves, blast, critical_path, why, cycles (iterative DFS: long chains
used to hit the recursion limit).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

from dkify.tasks import Diagnostic, Row, TaskFile

DECLARED, INFERRED = "declared", "inferred"


def id_key(task_id: str) -> int:
    return int(task_id[1:])


def _norm(path: str) -> str:
    path = path.strip()
    while path.startswith("./"):
        path = path[2:]
    return path


def overlaps(a: str, b: str) -> bool:
    """Same file, or one is a directory (trailing `/`) containing the other."""
    a, b = _norm(a), _norm(b)
    if a == b:
        return True
    return (a.endswith("/") and b.startswith(a)) or (b.endswith("/") and a.startswith(b))


@dataclass(frozen=True)
class Edge:
    task: str      # the dependent
    dep: str       # what it depends on
    source: str    # declared | inferred
    why: str

    def as_dict(self) -> dict:
        return {"task": self.task, "dep": self.dep, "source": self.source, "why": self.why}


def _is_test_path(path: str) -> bool:
    name = PurePosixPath(path.rstrip("/")).name.lower()
    parts = {p.lower() for p in PurePosixPath(path).parts}
    return bool(parts & {"tests", "test", "__tests__", "spec", "specs"}) or name.startswith("test_") \
        or any(t in name for t in ("_test.", ".test.", ".spec."))


def _phase_name(row: Row) -> str:
    if row.phase is None:
        return "(before any phase)"
    return f"Phase {row.phase}" + (f" — {row.phase_label}" if row.phase_label else "")


class Graph:
    def __init__(self, taskfile: TaskFile):
        self.taskfile = taskfile
        self.rows = taskfile.rows
        self.by_id: dict[str, Row] = {r.id: r for r in self.rows}
        self.ids = sorted(self.by_id, key=id_key)
        self.deps: dict[str, dict[str, Edge]] = {i: {} for i in self.by_id}
        self.dependents: dict[str, set[str]] = {i: set() for i in self.by_id}
        self.missing: dict[str, list[str]] = {}
        self._conflicts: dict[str, dict[str, str]] | None = None
        self._cycles: list[list[str]] | None = None
        self._build()

    # ------------------------------------------------------------------ construction

    def _add(self, edge: Edge) -> None:
        if edge.dep == edge.task or edge.dep in self.deps[edge.task]:
            return
        self.deps[edge.task][edge.dep] = edge
        self.dependents[edge.dep].add(edge.task)

    def _build(self) -> None:
        for row in self.rows:
            for dep in row.needs:
                if dep in self.by_id:
                    self._add(Edge(row.id, dep, DECLARED, f"[needs:{dep}]"))
                else:
                    self.missing.setdefault(row.id, []).append(dep)
        # phase order: contiguous groups of rows under one heading, in file order
        groups: list[list[Row]] = []
        for row in self.rows:
            if groups and (groups[-1][0].phase, groups[-1][0].phase_label) == (row.phase, row.phase_label):
                groups[-1].append(row)
            else:
                groups.append([row])
        for previous, current in zip(groups, groups[1:]):
            why = f"phase order: {_phase_name(previous[0])} precedes {_phase_name(current[0])}"
            for row in current:
                for dep in previous:  # a row deferred by scope-split into a later stage holds no phase back (#771)
                    if not (dep.held == "deferred" and "scope-split" in dep.raw):
                        self._add(Edge(row.id, dep.id, INFERRED, why))

    @property
    def conflicts(self) -> dict[str, dict[str, str]]:
        """task -> {other task: the file they both touch}. Computed on first use."""
        if self._conflicts is None:
            found: dict[str, dict[str, str]] = {i: {} for i in self.by_id}
            exact: dict[str, list[str]] = {}
            dirs: list[tuple[str, str]] = []
            everything: list[tuple[str, str]] = []
            for row in self.rows:
                for f in dict.fromkeys(_norm(x) for x in row.files):
                    everything.append((row.id, f))
                    (dirs.append((row.id, f)) if f.endswith("/") else exact.setdefault(f, []).append(row.id))
            for f, owners in exact.items():
                for a in owners:
                    for b in owners:
                        if a != b:
                            found[a].setdefault(b, f)
            for owner, d in dirs:
                for other, f in everything:
                    if other != owner and (f.startswith(d) or d.startswith(f) and f.endswith("/")):
                        found[owner].setdefault(other, f)
                        found[other].setdefault(owner, f)
            self._conflicts = found
        return self._conflicts

    # ------------------------------------------------------------------ queries

    def cycles(self) -> list[list[str]]:
        """Every depends-on cycle as [a, b, c, a], deduplicated by node set."""
        if self._cycles is not None:
            return self._cycles
        white, grey, black = 0, 1, 2
        colour = dict.fromkeys(self.ids, white)
        found: list[list[str]] = []
        seen: set[frozenset[str]] = set()
        adjacency = {i: sorted(self.deps[i], key=id_key) for i in self.ids}
        for start in self.ids:
            if colour[start] != white:
                continue
            colour[start] = grey
            path = [start]
            stack = [iter(adjacency[start])]
            while stack:
                nxt = next(stack[-1], None)
                if nxt is None:
                    colour[path.pop()] = black
                    stack.pop()
                elif colour[nxt] == white:
                    colour[nxt] = grey
                    path.append(nxt)
                    stack.append(iter(adjacency[nxt]))
                elif colour[nxt] == grey:
                    cycle = path[path.index(nxt):] + [nxt]
                    key = frozenset(cycle)
                    if key not in seen:
                        seen.add(key)
                        found.append(cycle)
        self._cycles = found
        return found

    def orphans(self) -> list[str]:
        """Rows that declare no files and no [needs:] (phase order does not count)."""
        return [r.id for r in self.rows if not r.files and not r.needs]

    def check(self) -> list[Diagnostic]:
        diagnostics = list(self.taskfile.diagnostics)
        for cycle in self.cycles():
            first = self.by_id[cycle[0]]
            diagnostics.append(Diagnostic("GRAPH-CYCLE", "error",
                                          "dependency cycle: " + " → ".join(cycle), first.line))
        orphans = self.orphans()
        if self.rows and len(orphans) * 2 > len(self.rows):
            diagnostics.append(Diagnostic(
                "GRAPH-SPARSE", "warn",
                f"{len(orphans)} of {len(self.rows)} rows declare no files and no [needs:]; "
                "waves and blast radius cannot see what they touch"))
        diagnostics.extend(self._no_test_lint())
        for tid in orphans:
            diagnostics.append(Diagnostic("TASK-ORPHAN", "info",
                                          f"{tid} declares no files and no [needs:]", self.by_id[tid].line))
        return diagnostics

    def _no_test_lint(self) -> list[Diagnostic]:
        """A code row whose phase has no test row touching its area. Deliberately simple:
        the area is the file stem (`src/api/refresh.py` → `refresh`); a test row with no
        declared files is taken to cover its whole phase."""
        found = []
        by_phase: dict[object, list[Row]] = {}
        for row in self.rows:
            by_phase.setdefault((row.phase, row.phase_label), []).append(row)
        for rows in by_phase.values():
            tests = [r for r in rows if r.kind == "test"]
            if any(not t.files for t in tests):
                continue
            test_files = [f.lower() for t in tests for f in t.files]
            for row in rows:
                if row.kind != "code" or not row.files:
                    continue
                if all(f.startswith(("docs/", ".dk/")) for f in row.files):
                    continue  # documentation or operational evidence artifacts carry no unit tests
                if any(_is_test_path(f) for f in row.files):
                    continue  # the row carries its own tests (/dk-tasks: same row or a [needs:] row)
                if any(self.by_id[d].kind == "test" for d in row.needs if d in self.by_id):
                    continue
                stems = {PurePosixPath(f.rstrip("/")).stem.lower() for f in row.files} - {"", "__init__", "index", "mod", "main"}
                if stems and not any(s in f for s in stems for f in test_files):
                    found.append(Diagnostic("TASK-NO-TEST", "info",
                                            f"{row.id} changes code but no test row in its phase touches "
                                            f"{', '.join(sorted(stems))}", row.line))
        return found

    def _depths(self, landed: set[str]) -> dict[str, int]:
        """Length of each remaining dependency chain, even when selecting just the ready frontier."""
        live = {r.id for r in self.rows if not r.held and r.id not in landed}
        counts = {t: sum(child in live for child in self.dependents[t]) for t in live}
        leaves = deque(t for t in live if not counts[t])
        depth = dict.fromkeys(live, 1)
        while leaves:
            child = leaves.popleft()
            for parent in self.deps[child]:
                if parent in live:
                    depth[parent] = max(depth[parent], depth[child] + 1)
                    counts[parent] -= 1
                    if not counts[parent]:
                        leaves.append(parent)
        return depth

    def waves(self, max_size: int | None = None, *, landed: set[str] | None = None,
              pending: set[str] | None = None) -> tuple[list[list[str]], list[str]]:
        """(waves, stuck). Returns ([], []) on a cycle.

        `landed` defaults to ticked rows; `pending` to unticked, non-held rows. A pending
        row enters the first wave after all its dependencies are landed or scheduled.
        Longest remaining chains first under a cap, then id order, skipping a row that conflicts with one already in the wave
        (it spills to a later wave). Rows that can never become ready are returned as
        `stuck` — never emitted as a final wave.
        """
        if self.cycles():
            return [], []
        landed = {r.id for r in self.rows if r.done} if landed is None else set(landed)
        if pending is None:
            pending = {r.id for r in self.rows if not r.done and not r.held}
        remaining = set(pending) - landed
        unmet = {t: sum(1 for d in self.deps[t] if d not in landed) + len(self.missing.get(t, ()))
                 for t in remaining}
        ready = {t for t, n in unmet.items() if n == 0}
        depth = self._depths(landed) if max_size else {}
        waves: list[list[str]] = []
        while ready:
            wave: list[str] = []
            for tid in sorted(ready, key=lambda task: (-depth.get(task, 0), id_key(task))):
                if max_size and len(wave) >= max_size:
                    break
                if any(other in self.conflicts[tid] for other in wave):
                    continue
                wave.append(tid)
            waves.append(sorted(wave, key=id_key))
            for tid in wave:
                ready.discard(tid)
                remaining.discard(tid)
                for dependent in self.dependents[tid]:
                    if dependent in unmet:
                        unmet[dependent] -= 1
                        if unmet[dependent] == 0 and dependent in remaining:
                            ready.add(dependent)
        return waves, sorted(remaining, key=id_key)

    def blast(self, path: str) -> dict:
        """Rows touching `path` (or a directory containing it, or beneath it when `path`
        ends in `/`), plus every row that transitively depends on them."""
        direct = sorted((r.id for r in self.rows if any(overlaps(path, f) for f in r.files)), key=id_key)
        seen = set(direct)
        queue = deque(direct)
        while queue:
            for dependent in self.dependents[queue.popleft()]:
                if dependent not in seen:
                    seen.add(dependent)
                    queue.append(dependent)
        dependents = sorted(seen - set(direct), key=id_key)
        return {"path": path, "direct": direct, "dependents": dependents,
                "tasks": sorted(seen, key=id_key)}

    def critical_path(self, exclude: set[str] | frozenset[str] = frozenset()) -> list[str]:
        """The longest depends-on chain, in execution order. [] on a cycle."""
        if self.cycles():
            return []
        nodes = [i for i in self.ids if i not in exclude]
        live = set(nodes)
        indegree = {i: sum(1 for d in self.deps[i] if d in live) for i in nodes}
        queue = deque(i for i in nodes if indegree[i] == 0)
        length: dict[str, int] = {}
        best_dep: dict[str, str | None] = {}
        while queue:
            tid = queue.popleft()
            deps = sorted((d for d in self.deps[tid] if d in live), key=id_key)
            pick = max(deps, key=lambda d: length[d], default=None)  # first (lowest id) wins ties
            length[tid] = 1 + (length[pick] if pick else 0)
            best_dep[tid] = pick
            for dependent in sorted(self.dependents[tid], key=id_key):
                if dependent in live:
                    indegree[dependent] -= 1
                    if indegree[dependent] == 0:
                        queue.append(dependent)
        if not length:
            return []
        end = max(sorted(length, key=id_key), key=lambda t: length[t])
        chain = []
        node: str | None = end
        while node:
            chain.append(node)
            node = best_dep[node]
        return list(reversed(chain))

    def explain_wait(self, task: str, status: Callable[[str], str]) -> list[str]:
        """Why `task` is not ready, given `status(dep)` → landed | awaiting_merge | runnable
        | waiting | held:<reason>. Declared deps are named one by one; unlanded rows of the
        previous phase are collapsed into one reason, except held ones, which are named."""
        reasons = [f"needs {d}, which is not a task" for d in self.missing.get(task, ())]
        phase: list[str] = []
        phase_why = ""
        for dep, edge in sorted(self.deps[task].items(), key=lambda kv: id_key(kv[0])):
            state = status(dep)
            if state == "landed":
                continue
            if edge.source == DECLARED or state.startswith("held"):
                reasons.append(_describe(dep, state))
            else:
                phase.append(dep)
                phase_why = _phase_name(self.by_id[dep])
        if phase:
            shown = ", ".join(phase[:5]) + (f", … (+{len(phase) - 5})" if len(phase) > 5 else "")
            reasons.append(f"previous phase ({phase_why}): {len(phase)} not landed — {shown}")
        return reasons

    def why(self, task: str) -> dict:
        row = self.by_id[task]
        return {
            "task": task,
            "phase": _phase_name(row),
            "files": row.files,
            "depends_on": [e.as_dict() for _, e in sorted(self.deps[task].items(), key=lambda kv: id_key(kv[0]))],
            "missing": self.missing.get(task, []),
            "dependents": sorted(self.dependents[task], key=id_key),
            "conflicts": [{"task": o, "file": f} for o, f in sorted(self.conflicts[task].items(), key=lambda kv: id_key(kv[0]))],
            "cycles": [c for c in self.cycles() if task in c],
        }


def _describe(dep: str, state: str) -> str:
    if state.startswith("held"):
        reason = state.partition(":")[2] or "held"
        return f"held dependency {dep} ({reason})"
    if state == "awaiting_merge":
        return f"needs {dep} (awaiting merge)"
    if state == "runnable":
        return f"needs {dep}"
    return f"needs {dep} ({state})"


def check(project: Path, feature: str) -> list[Diagnostic]:
    """The CI entry (`dkify check`): every diagnostic for one feature's tasks.md."""
    from dkify import tasks as tasks_mod

    path = project / ".dk" / "specs" / feature / "tasks.md"
    return Graph(tasks_mod.parse(path)).check() if path.is_file() else []
