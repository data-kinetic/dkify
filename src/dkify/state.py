"""THE task-state reader. `dkify tasks`, `graph waves`, `stage`, `task begin`, swarm and the
dashboard all ask this one function, so they cannot disagree (#256, #330, #427).

Each row folds to exactly one state:

- landed          ticked; or its latest attempt is done/merged/awaiting_merge and that
                  commit is in HEAD's history (a merged lane whose tick has not landed yet)
- awaiting_merge  latest attempt done, commit not in HEAD, row not ticked (or an
                  `awaiting_merge` attempt that recorded no commit). Not landed
                  (dependents wait) and not runnable (do not redo work waiting to merge)
- held            ⏸ deferred / ⛔ blocked glyph, or a latest attempt that ended `blocked`
- waiting         pending, with reasons: needs X, previous phase, held dependency, cycle
- runnable        pending and every dependency landed: can start now

The latest attempt per task wins. Ticks are checked first with no git at all; the commits
still in question are then answered by ONE `git rev-list HEAD` — never a git call per row
(600 calls for 300 rows took 12 s). Never date filters: skewed committer dates hid lanes.
"""

from __future__ import annotations

import bisect
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from dkify import runlog, tasks
from dkify.graph import Graph, id_key
from dkify.tasks import Row, TaskFile

LANDED, AWAITING, HELD, WAITING, RUNNABLE = "landed", "awaiting_merge", "held", "waiting", "runnable"
STATES = (LANDED, AWAITING, HELD, WAITING, RUNNABLE)
COMMIT_OUTCOMES = ("done", "merged", "awaiting_merge")
ATTEMPT_REF = "refs/dkify/attempts/"  # where a rolled-back attempt's commit lives; it never merges
HOLD_NOTE = re.compile(r"\((?P<kind>deferred|blocked)\b\s*(?:[—\-–:]+\s*)?(?P<note>[^)\n]*)\)")


class StateError(Exception):
    pass


@dataclass
class TaskState:
    id: str
    state: str
    reasons: list[str]
    row: Row
    attempt: dict | None = None

    def as_dict(self) -> dict:
        attempt = None
        if self.attempt:
            attempt = {k: self.attempt.get(k) for k in ("attempt", "outcome", "commit", "run_id", "ts")}
        return {
            "id": self.id, "state": self.state, "reasons": self.reasons,
            "phase": self.row.phase, "description": self.row.description, "files": self.row.files,
            "needs": self.row.needs, "kind": self.row.kind, "done": self.row.done, "held": self.row.held,
            "line": self.row.line, "attempt": attempt,
        }


@dataclass
class View:
    feature: str
    taskfile: TaskFile
    graph: Graph
    tasks: dict[str, TaskState] = field(default_factory=dict)  # file order

    def ids(self, state: str) -> list[str]:
        return sorted((t for t, s in self.tasks.items() if s.state == state), key=id_key)

    @property
    def landed(self) -> set[str]:
        return set(self.ids(LANDED))

    @property
    def pending(self) -> set[str]:
        return {t for t, s in self.tasks.items() if s.state in (RUNNABLE, WAITING)}

    def counts(self) -> dict[str, int]:
        counts = dict.fromkeys(STATES, 0)
        for s in self.tasks.values():
            counts[s.state] += 1
        return counts | {"total": len(self.tasks)}

    def next(self, n: int | None = None, within: Iterable[str] | None = None) -> list[TaskState]:
        """Runnable rows in id order (optionally only those in `within`), at most n."""
        scope = set(within) if within is not None else None
        found = [self.tasks[t] for t in self.ids(RUNNABLE) if scope is None or t in scope]
        return found[:n] if n else found

    def as_dict(self) -> dict:
        return {"feature": self.feature, "counts": self.counts(),
                "tasks": [s.as_dict() for s in self.tasks.values()]}


def hold_reason(row: Row) -> str:
    """`deferred — operator-sign-off: Doppler scope` from `⏸ T043 (deferred — operator-sign-off: …)`."""
    kind = tasks.HELD.get(row.glyph or "", "held")
    found = HOLD_NOTE.search(row.raw)
    if found and found.group("note").strip():
        return f"{found.group('kind')} — {found.group('note').strip()}"
    return kind


def commits_in(project: Path, ref: str, commits: Iterable[str]) -> set[str]:
    """Which of `commits` (full or abbreviated) are in `ref`'s history. ONE git call.

    A ref that does not resolve yields the empty set, so the caller proves the ref exists where emptiness would be
    dangerous (the closeout's default-branch oracle does)."""
    wanted = {c.strip().lower() for c in commits if c and c.strip()}
    if not wanted:
        return set()
    try:
        out = subprocess.run(["git", "rev-list", ref], cwd=project, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StateError(f"git rev-list {ref} failed: {exc}") from exc
    if out.returncode != 0:
        head = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=project, capture_output=True, text=True)
        if head.returncode == 0:
            return set()  # a repo with no commits yet: nothing is in HEAD
        raise StateError(f"git rev-list {ref} failed: {out.stderr.strip()}")
    history = sorted(out.stdout.split())
    exact = set(history)
    found = set()
    for commit in wanted:
        if commit in exact:
            found.add(commit)
            continue
        i = bisect.bisect_left(history, commit)
        if i < len(history) and history[i].startswith(commit):
            found.add(commit)
    return found


def commits_in_head(project: Path, commits: Iterable[str]) -> set[str]:
    """Which of `commits` (full or abbreviated) are in HEAD's history. ONE git call."""
    return commits_in(project, "HEAD", commits)


def commits_unreachable(project: Path, commits: Iterable[str]) -> set[str]:
    """`commits` that are provably unreachable: they resolve here, and no ref outside `refs/dkify/attempts/*` holds
    them. A rebase leaves an attempt's commit on that ref alone, where it can never enter HEAD (#969); a sha this
    repository does not hold is NOT reported — not knowing is not proof, and such a row keeps the old reading."""
    dead: set[str] = set()
    for commit in {c.strip().lower() for c in commits if c and c.strip()}:
        try:
            full = subprocess.run(["git", "rev-parse", "--verify", f"{commit}^{{commit}}"], cwd=project,
                                  capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise StateError(f"git rev-parse {commit} failed: {exc}") from exc
        if full.returncode != 0:  # not a commit in this repository: nothing is proven, so leave the row as it was
            continue
        sha = full.stdout.strip()
        try:
            refs = subprocess.run(["git", "for-each-ref", f"--contains={sha}", "--format=%(refname)"],
                                  cwd=project, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise StateError(f"git for-each-ref --contains {sha} failed: {exc}") from exc
        if refs.returncode != 0:
            raise StateError(f"git for-each-ref --contains {sha} failed: {refs.stderr.strip()}")
        if not any(not ref.startswith(ATTEMPT_REF) for ref in refs.stdout.split()):
            dead.add(commit)
    return dead


def fold(feature: str, taskfile: TaskFile, latest: dict[str, dict],
         in_head: Callable[[list[str]], set[str]],
         unreachable: Callable[[list[str]], set[str]] | None = None) -> View:
    """Pure fold: rows + latest attempt per task + an ancestry oracle → one state per row.
    `in_head` is called at most once, with every commit still in question; `unreachable` once, with the
    commits HEAD does not hold — one that resolves here and on no live ref was rebased away and cannot
    merge (#969). No oracle (or an unproven sha) keeps today's awaiting_merge."""
    graph = Graph(taskfile)
    view = View(feature, taskfile, graph)
    base: dict[str, tuple[str, list[str]]] = {}
    candidates: dict[str, str] = {}
    for row in taskfile.rows:
        attempt = latest.get(row.id)
        if row.done:
            base[row.id] = (LANDED, ["ticked"])
            continue
        outcome = (attempt or {}).get("outcome")
        commit = str((attempt or {}).get("commit") or "").strip().lower()
        if outcome in COMMIT_OUTCOMES and commit:
            candidates[row.id] = commit
        elif outcome == "merged":
            base[row.id] = (LANDED, [f"attempt {attempt.get('attempt', '?')} merged"])
            continue
        elif outcome == "awaiting_merge":  # a lane that recorded no commit still waits to merge
            base[row.id] = (AWAITING, [f"attempt {attempt.get('attempt', '?')} is awaiting merge"])
            continue
        if row.held:
            base[row.id] = (HELD, [hold_reason(row)])
        elif outcome == "blocked":
            blockers = ", ".join(str(b) for b in attempt.get("blockers") or []) or "see blockers.md"
            base[row.id] = (HELD, [f"blocked — attempt {attempt.get('attempt', '?')}: {blockers}"])
    merged = in_head(sorted(set(candidates.values()))) if candidates else set()
    for tid, commit in candidates.items():
        if commit in merged:
            base[tid] = (LANDED, [f"commit {commit[:12]} is in HEAD"])
    superseded: dict[str, str] = {}
    stray = {tid: commit for tid, commit in candidates.items() if commit not in merged and tid not in base}
    if stray:
        dead = (unreachable or (lambda commits: set()))(sorted(set(stray.values())))
        for tid, commit in stray.items():
            if commit not in dead:
                base[tid] = (AWAITING, [f"commit {commit[:12]} is not in HEAD yet; row not ticked"])
            else:
                superseded[tid] = (f"attempt {latest.get(tid, {}).get('attempt', '?')}"
                                   f"'{'' if not latest.get(tid) else 's'} commit {commit[:12]} is unreachable"
                                   " — its base moved (rebase or force-push); the row needs a fresh attempt")

    status: dict[str, str] = {}
    for tid, (state, _) in base.items():
        status[tid] = state if state != HELD else f"held:{base[tid][1][0]}"
    pending = [r.id for r in taskfile.rows if r.id not in base]
    for tid in pending:
        ready = not graph.missing.get(tid) and all(status.get(d) == LANDED for d in graph.deps[tid])
        status[tid] = RUNNABLE if ready else WAITING

    in_cycle: dict[str, list[str]] = {}
    for cycle in graph.cycles():
        for tid in cycle:
            in_cycle.setdefault(tid, cycle)
    held_upstream = _held_upstream(graph, status, pending)

    for row in taskfile.rows:
        tid = row.id
        attempt = latest.get(tid)
        if tid in superseded:
            state, reasons = status[tid], [superseded[tid]]
        elif tid in base:
            state, reasons = base[tid]
        elif status[tid] == RUNNABLE:
            state, reasons = RUNNABLE, []
        else:
            state = WAITING
            reasons = graph.explain_wait(tid, lambda d: status[d])
            direct = {d for d in graph.deps[tid] if status[d].startswith("held")}
            far = sorted(held_upstream.get(tid, set()) - direct, key=id_key)
            if far:
                reasons.append(f"held dependency upstream: {', '.join(far)}")
            if tid in in_cycle:
                reasons.append("dependency cycle: " + " → ".join(in_cycle[tid]))
        view.tasks[tid] = TaskState(tid, state, reasons, row, attempt)
    return view


def _held_upstream(graph: Graph, status: dict[str, str], pending: list[str]) -> dict[str, set[str]]:
    """For each waiting row, the held rows it can reach through unlanded dependencies."""
    memo: dict[str, set[str]] = {}
    for start in pending:
        if start in memo:
            continue
        stack = [start]
        on_stack = {start}
        while stack:
            node = stack[-1]
            todo = [d for d in graph.deps[node]
                    if d not in memo and d not in on_stack and status[d] in (WAITING, RUNNABLE)]
            if todo:
                stack.append(todo[0])
                on_stack.add(todo[0])
                continue
            found: set[str] = set()
            for d in graph.deps[node]:
                if status[d].startswith("held"):
                    found.add(d)
                elif d in memo:
                    found |= memo[d]
            memo[node] = found
            stack.pop()
            on_stack.discard(node)
    return memo


def tasks_path(feature_dir: Path) -> Path:
    return feature_dir / "tasks.md"


def view(project: Path, feature_dir: Path) -> View:
    """Read tasks.md once, the attempt log once, and git at most once."""
    path = tasks_path(feature_dir)
    taskfile = tasks.parse(path)
    latest = runlog.latest_by_task(project, feature_dir.name)
    return fold(feature_dir.name, taskfile, latest,
                lambda commits: commits_in_head(project, commits),
                lambda commits: commits_unreachable(project, commits))
