"""The per-task implement engine: pre_sha → run → gates → commit or roll back.

WHAT THIS REPLACES

`/dk-implement` tracked per-task state as `[ ]` -> `[x]` in markdown and committed with a
`T0XX:` prefix. Its verification was "after implementing a logical group of tasks, run
available validation … if configured", with no consequence attached to the answer. There
was no rollback: a task that broke the build was left in the tree with a tick beside it.

Meanwhile the distributor had exactly the right cycle — `head_sha` before, gates after,
commit on green, `rollback_to(pre_sha)` on red, escalate — and it was off by default and
reachable only from a different command.

So this is not a new mechanism. It is the distributor's cycle made available to the
interactive path, which is the one people actually use.

STATE MOVES TO THE LEDGER. `tasks.md` keeps its checkbox as the HUMAN view, and is
reconciled from the ledger rather than being the source of truth. That also removes the
`T0XX` fragility: matching a task by regex over commit subjects assumes zero-padding the
template never enforced, and live spec 002 already uses `T1..T39`.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dkify.dkd_loader import packaged_dkd_module

from dkify import attribution
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline import gates as gates_mod
from dkify.pipeline import gitops
from dkify.pipeline.retry_policy import declared_outputs as declared_rule


#: Pipeline state that MUST survive a task's rollback. These dirs hold untracked artifacts
#: a prior pipeline phase wrote and did not commit (specs, graph, memory, plans, bugs); a
#: blanket `git clean -fd` deleted them in the feature-002 rollout (SEV-1). `rollback_scoped`
#: keeps anything under these prefixes.
#:
#: THE one definition of "pipeline-owned" — `is_pipeline_path` below is its predicate, and
#: every consumer asks it: the empty-done check (G3), the deferred-work commit (G1), the
#: pre-existing-work conflict check, dkd's between-attempt reset and its preservation
#: commit. It covers `.dk/specs/*/memory/blockers.md`, `.dk/telemetry/` and `.dk/runs/`.
PIPELINE_PATHS = {
    ".dk/runs/",
    ".dk/telemetry/",
    ".dk/specs/",
    ".dk/graph/",
    ".dk/memory/",
    ".dk/plans/",
    ".dk/bugs/",
    ".dk/packs/",
    ".dk/gates.yaml",
}

#: Back-compat alias. The underscore name shipped first; keep it importable so an external
#: caller or a pack that imported it does not break on the rename.
_PIPELINE_ARTIFACT_DIRS = PIPELINE_PATHS


def is_pipeline_path(rel: str) -> bool:
    """True when `rel` is pipeline state a task's rollback must never delete.

    The single shared predicate for "real diff" on BOTH sides: the preserve path (G1
    commits a deferred task's real diff, and pipeline-only edits do not count) and the
    reject path (G3 — a "done" whose only changes are pipeline files is empty).
    """
    r = rel.rstrip("/")
    return any(r == k.rstrip("/") or r.startswith(k.rstrip("/") + "/") for k in PIPELINE_PATHS)


def real_diff(
    root: Path, pre_sha: str | None, preexisting_untracked: set[str] | None = None
) -> list[str]:
    """The task's changes that are NOT pipeline state and NOT pre-existing untracked files.

    `changed_files` includes tasks.md ticks, blockers.md writes, graph rebuilds — the
    harness's own bookkeeping. A deferred task that only edited those has nothing to
    preserve; one that also touched `src/` does. This is the one predicate both G1 (keep)
    and G3 (reject) consult, so they cannot disagree about what "real work" means.

    `preexisting_untracked` closes the #55 hole on BOTH sides of that agreement. Without
    it every untracked file in the tree counted as the task's work, which meant (a) a
    deferred task `git add`-ed unrelated files — on the reporting project, an 8.6GB corpus
    — and (b) G3's empty-`done` rejection could never fire, because a single stray
    untracked file made `real` non-empty no matter what the agent did.
    """
    pre = preexisting_untracked or set()
    return [
        rel for rel in gitops.changed_files(root, pre_sha)
        if not is_pipeline_path(rel) and rel not in pre
    ]


def rollback_limits(project_root: Path) -> dict:
    """D022 thresholds from `.dk/config.yaml`, falling back to the shipped defaults.

    ```yaml
    rollback:
      max_files: 100
      max_bytes: 104857600
      protected_paths: ["_data/"]   # never cleaned, even if this task created them
    ```
    """
    from dkify.config import read_config

    try:
        block = (read_config(project_root) or {}).get("rollback") or {}
    except Exception:  # pragma: no cover — a broken config must not break rollback
        block = {}
    protected = block.get("protected_paths") or []
    return {
        "max_files": int(block.get("max_files", gitops.DEFAULT_MAX_CLEAN_FILES)),
        "max_bytes": int(block.get("max_bytes", gitops.DEFAULT_MAX_CLEAN_BYTES)),
        "protected_paths": {str(p) for p in protected},
    }

#: The tick path's reading of a row. `mid` admits the optional `/dk-stage` glyph (plus a
#: U+FE0F variation selector) the way `fingerprint.TASK_LINE_RE` does: `pending_tasks`
#: dispatches an unticked `⏳` row, and a tick path that could not see past the glyph
#: returned False, so the same task was dispatched again on the next walk. Only the
#: `mark` span is ever rewritten (`store.work.render_mark`), so the glyph stays byte-exact.
_TASK_LINE = re.compile(
    r"^(?P<lead>-\s+\[)(?P<mark>[ xX])(?P<mid>\]\s+(?:[⏸⛔⏳✅]\ufe0f?\s*)?)(?P<id>T\d+)\b"
)


@dataclass
class TaskOutcome:
    task_id: str
    run_id: str | None
    status: str          # done | gate_failed | gate_unavailable | failed | skipped | deferred
                         # | dependency_unmet (#252: --keep-going did not launch it)
    commit_sha: str | None = None
    gates: list = field(default_factory=list)
    detail: str = ""
    #: For status "failed" only: the agent run's own outcome (model_error, timeout,
    #: stuck_loop, no_result, …). `status` stays "failed" for swarm/auto/conductor; an
    #: escalating caller (dkd) reads this to tell a model failure from a task failure.
    cause: str | None = None
    #: For status "dependency_unmet" only: `(dependency, why)` for each dependency that
    #: had not landed, the structured form of `detail` (#252).
    waiting_on: list[tuple[str, str]] = field(default_factory=list)
    #: For status "done" only: declared outputs the row left unchanged (#435). The row
    #: touched at least one of its declared outputs and its gates passed, so it landed;
    #: these are the operator's warning, also recorded as `untouched_declared` on the run.
    untouched_declared: list[str] = field(default_factory=list)
    #: Earlier attempts of this task that escalation superseded, oldest first (their
    #: records carry `superseded_by`). `run_id` is always the LAST attempt, so the ledger's
    #: latest-wins view of the task is that attempt's outcome. Empty without escalation.
    prior_run_ids: list[str] = field(default_factory=list)


def has_task_list(project_root: Path, feature: str) -> bool:
    """Does this feature have a `tasks.md` at all?

    EXISTS BECAUSE `pending_tasks` CANNOT SAY. It returns `[]` both for "every row is
    ticked" and for "there is no file", and those are opposite situations: one means the
    work is finished, the other means it was never broken down. An agent loop told to
    "drive pending rows, else continue plan-driven" read the second as the first for
    roughly 25 consecutive cycles, because the branch it needed was unreachable and
    nothing said so. Reported by a peer session, 2026-09-25.

    Kept as a separate predicate rather than changing `pending_tasks`'s return type: its
    callers are correct to treat both cases as "nothing to dispatch". What they must not
    do is DESCRIBE them with the same words.
    """
    return (Path(project_root) / ".dk" / "specs" / feature / "tasks.md").exists()


def pending_tasks(project_root: Path, feature: str) -> list[tuple[str, str]]:
    """`(task_id, description)` for every dispatchable unchecked row, in file order.

    Held rows (⏸/⛔) are excluded, and so is every unticked row whose `[needs:]` reaches
    one, transitively: a held row never runs, so what needs it waits with it. Every row in
    a LATER phase than a held or waiting row waits too (#304), as the graph's phase-order
    edges make it wait in `graph waves`, swarm and dkd's walk.
    """
    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    if not path.exists():
        return []
    from dkify.graph.fingerprint import held_back, parse_rows
    rows = parse_rows(path.read_text())
    waiting = held_back(rows)
    # The WHOLE row (#267): a declaration clause wrapped onto a continuation line is part
    # of what the task declares.
    return [(r.task_id, r.text) for r in rows
            if not r.done and not r.held and r.task_id not in waiting]


def mark_done(
    project_root: Path,
    feature: str,
    task_id: str,
    *,
    actor: str = "dkify",
    source: str = "run",
    run_id: str | None = None,
    outcome: str | None = None,
) -> bool:
    """Tick the row AND write the work_items row that explains it (T053).

    `actor` defaults to `dkify` because that is the truthful answer for every
    pipeline path — the harness ticked it. A human verdict (T056) passes its own,
    with `source="manual"`, so the two can be told apart afterwards rather than
    both reading as "something happened".

    The HUMAN view — the ledger is the record.

    Matched on the parsed id rather than on a commit-message prefix, so `T7` and `T007`
    both work. The old convention assumed zero-padding the template never enforced.
    """
    from dkify.store.work import record_transition

    return record_transition(
        Path(project_root), feature, task_id,
        done=True, actor=actor, source=source, run_id=run_id, outcome=outcome,
    )


def mark_pending(
    project_root: Path,
    feature: str,
    task_id: str,
    *,
    actor: str = "dkify",
    source: str = "run",
    run_id: str | None = None,
    outcome: str | None = None,
    error: str | None = None,
) -> bool:
    """Un-tick the row — the exact inverse of `mark_done`.

    Now also un-ticks an UPPERCASE `[X]`, which it never could: it matched
    `mark == "x"` while `_TASK_LINE` accepts `[ xX]`, so a task somebody had
    ticked by hand in uppercase survived every rollback. `render_mark` reads the
    mark case-insensitively, which is where that goes away.

    #57.5. The commit that carries the tick can fail (missing identity, disk, hook). When
    it does, the tick must not outlive the failure: the ledger is the record, and a task
    that is visually ticked with no ledger row and no commit is the exact inversion #56
    set out to prevent. Idempotent — un-ticking an already-unchecked row is a no-op.
    """
    from dkify.store.work import record_transition

    return record_transition(
        Path(project_root), feature, task_id,
        done=False, actor=actor, source=source, run_id=run_id, outcome=outcome,
        error=error,
    )


#: The per-row `[docs]` marker: this row is documentation-only, so a pipeline-only diff is
#: a legitimate completion (G3/FR-007). Explicit and per-task — never a global flag.
#: `[docs]`, or `[kind:docs]` — the form `/dk-tasks` writes and dkd routes on. Knowing only
#: `[docs]` rejected every `[kind:docs]` row whose outputs live under `.dk/` (DK-OS-v3 Stage 0).
_DOCS_RE = re.compile(r"\[(?:kind:)?docs\]")

#: A blocker identifier, from an agent's note ("blocked by B001") or a line's own heading.
#: Optionally task-scoped, `T004-B002` (#358): the task prefix is part of the identity.
_BLOCKER_ID_RE = re.compile(r"\b(?:(?P<task>T\d+)-)?B(?P<num>\d+)\b")
#: A note's OWN id: the id it starts with. Anywhere else an id is a reference
#: ("still blocked by B001") and is never rewritten (#427 review). Uppercase only, so
#: "Python 3 b2" is prose.
_OWN_BLOCKER_ID_RE = re.compile(r"^[-#*\s]*(?:(?P<task>T\d+)-)?B(?P<num>\d+)\b")
#: A line of blockers.md that DEFINES a blocker: a list item or heading that starts with
#: its id (`- T004-B001 — …`, `## B001 — …`). An id merely mentioned in prose ("- still
#: blocked by B001") defines nothing (#427 re-review round 3).
_DEFINED_BLOCKER_RE = re.compile(
    r"^\s*(?:[-*+]|#+)\s+(?:(?P<task>T\d+)-)?B(?P<num>\d+)\b(?P<rest>.*)$", re.MULTILINE)


def _blocker_body(text: str) -> str:
    """A blocker's text after its id, for telling a repeat from a new blocker."""
    return " ".join(text.strip(" —–-:").split()).lower()


#: A row's leading checkbox and optional `/dk-stage` glyph.
_ROW_PREFIX_RE = re.compile(r"^-\s+\[[ xX]\]\s+(?:[⏸⛔⏳✅]\ufe0f?\s*)?")
_CODE_SPAN_SPLIT_RE = re.compile(r"(`[^`\n]*`)")
_BRACKET_MARKER_RE = re.compile(r"\s*\[[^\]\n`]*\]")
SUBJECT_MAX = 72


def commit_subject(task_id: str, description: str, *, suffix: str = "") -> str:
    """`<task id>: <description>` for a task's commit, at most `SUBJECT_MAX` characters (#260).

    The row is not the description: its checkbox, glyph, repeated id and markers (`[US1]`,
    `[needs:…]`, `[model:…]`, …) are structure, and its declaration clause is a path list
    the diff already shows. Markers are stripped only outside backtick spans, so quoted
    code keeps its brackets. Cut at a word boundary, never mid-word.
    """
    text = _ROW_PREFIX_RE.sub("", (description or "").strip())
    text = re.sub(rf"^{re.escape(task_id)}\b", "", text)
    # A markdown link keeps its text; only the target goes (#427 review: "and(http://x)").
    text = re.sub(r"\[([^\]\n]+)\]\([^)\s]*\)", r"\1", text)
    parts = _CODE_SPAN_SPLIT_RE.split(text)
    text = "".join(p if i % 2 else _BRACKET_MARKER_RE.sub("", p) for i, p in enumerate(parts))
    text = re.split(r"\s+(?:—|–|--)\s+`", text)[0]
    text = " ".join(text.split()).strip(" —–-") or f"complete {task_id}"
    head = f"{task_id}: "
    room = SUBJECT_MAX - len(head) - len(suffix)
    if len(text) > room:
        cut = text[: room + 1].rsplit(" ", 1)[0].rstrip(" ,;:—–-")
        text = cut if cut and len(cut) <= room else text[:room]
    return head + text + suffix


def task_commit_message(root: Path, task_id: str, description: str, run_id: str,
                        *, suffix: str = "") -> str:
    """A task commit's message: subject, run id, and the project's attribution trailer.

    #260: the task and deferred commits carried the author but no trailer, while the
    checkpoint and record commits had both. Every commit the engine makes ends with
    `attribution.trailer()`.
    """
    return (f"{commit_subject(task_id, description, suffix=suffix)}\n\n"
            f"Run-Id: {run_id}\n\n{attribution.trailer(root)}\n")


#: Serialises every write to pipeline bookkeeping in one process. Parallel dkd tasks all
#: append to the MAIN tree's blockers.md; unserialised, two threads read the same "next
#: number" and wrote duplicate `B###` ids. dkd's merge-back lock IS this lock, so a
#: blockers commit and a blockers append never interleave either. Re-entrant.
BOOKKEEPING_LOCK = threading.RLock()


def record_blockers(project_root: Path, feature: str, blockers: list[str],
                    task_id: str | None = None, ids: list[str] | None = None) -> int:
    """See `_record_blockers`; serialised under `BOOKKEEPING_LOCK`."""
    with BOOKKEEPING_LOCK:
        return _record_blockers(project_root, feature, blockers, task_id, ids)


def _blocker_key(match: re.Match) -> tuple[str | None, int]:
    return match.group("task"), int(match.group("num"))


def _blocker_id(key: tuple[str | None, int]) -> str:
    return f"{key[0]}-B{key[1]:03d}" if key[0] else f"B{key[1]:03d}"


def _record_blockers(project_root: Path, feature: str, blockers: list[str],
                     task_id: str | None = None, ids: list[str] | None = None) -> int:
    """Persist blockers to `memory/blockers.md`, idempotent by identifier. Returns added.

    G2. The agent's notes are the only copy of a blocker (T006 wrote "recorded as B001"
    and the rollback deleted the file), so the harness writes them: an idempotent append
    keyed on the blocker's id — an id already present is skipped, an id-less note gets the
    next number. The file lives under `.dk/specs/<feature>/memory/`, a `PIPELINE_PATHS`
    prefix, so a later red task's scoped rollback never touches it.

    #358: with `task_id`, ids are TASK-SCOPED — `T004-B002`. Numbering per file collided
    across a wave: T003 and T004 each meant a different "B002", the second was skipped as
    "already present" (or, written in parallel worktrees, `merge=union` kept one line and
    dropped the other's meaning). A note's own `B002` becomes `T004-B002`, an id-less note
    gets `T004-B<next for T004>`, and the idempotency key is (task, number), so two lanes
    never share an id and a union merge keeps both lines. Without `task_id` (a caller
    that has no task), ids stay unscoped, as before.
    """
    if not blockers:
        return 0
    path = Path(project_root) / ".dk" / "specs" / feature / "memory" / "blockers.md"
    existing: set[tuple[str | None, int]] = set()
    bodies: dict[tuple[str | None, int], str] = {}
    written: set[str] = set()
    if path.exists():
        body = path.read_text()
        for m in _DEFINED_BLOCKER_RE.finditer(body):
            key = _blocker_key(m)
            existing.add(key)
            bodies.setdefault(key, _blocker_body(m.group("rest")))
        written = {line.strip() for line in body.splitlines()}
    scope = task_id or None
    next_num = max((n for t, n in existing if t == scope), default=0) + 1
    lines: list[str] = []
    seen: set[tuple[str | None, int]] = set()
    # `ids` (optional out-list) gets, per note, the blocker ids it names IN blockers.md:
    # the id it was recorded under, or the recorded blocker(s) it refers to. The ledger
    # quotes these, so it never names an id the file does not hold (#427 re-review).
    found: list[str] = []

    def resolve(key: tuple[str | None, int]) -> tuple[str | None, int] | None:
        """A reference's recorded blocker: as written, or — a bare `B001` inside this
        task's scope — this task's `T004-B001` when that exists."""
        known = existing | seen
        if key[0] is None and scope and (scope, key[1]) in known:
            return (scope, key[1])  # this task's own blocker first
        if key in known:
            return key
        return None

    for note in blockers:
        text = str(note).strip()
        if not text:
            continue
        own = _OWN_BLOCKER_ID_RE.match(text)
        if own:
            key = (own.group("task") or scope, int(own.group("num")))
            # A bare id that repeats a legacy (unscoped) blocker — same id, same text — is
            # that blocker. Anything else is this task's own, new blocker: the agent's
            # note is its only copy, so a matching NUMBER alone never drops it.
            if scope and not own.group("task") and (None, key[1]) in existing and \
                    bodies.get((None, key[1])) == _blocker_body(text[own.end():]):
                found.append(_blocker_id((None, key[1])))
                continue
            if key in seen or key in existing:
                found.append(_blocker_id(key))
                continue
            seen.add(key)
            if scope and not own.group("task"):
                at = own.start("num") - 1  # the `B`
                text = f"{text[:at]}{scope}-{text[at:]}"
            lines.append(f"- {text}")
            found.append(_blocker_id(key))
            continue
        matches = [(m, resolve(_blocker_key(m))) for m in _BLOCKER_ID_RE.finditer(text)]
        refs = [r for _m, r in matches if r]
        if refs:
            # Written with the id each reference resolves to (`still blocked by
            # T004-B001`), never a bare id another task could take for its own.
            for m, r in reversed(matches):
                if r and not m.group("task") and r[0]:
                    text = f"{text[:m.start()]}{_blocker_id(r)}{text[m.end():]}"
            # About a blocker that is already recorded ("still blocked by B001"): kept
            # verbatim, once, and given no new id of its own.
            if f"- {text}" not in written and f"- {text}" not in lines:
                lines.append(f"- {text}")
            found.extend(_blocker_id(r) for r in dict.fromkeys(refs))
            continue
        while (scope, next_num) in seen or (scope, next_num) in existing:
            next_num += 1
        seen.add((scope, next_num))
        prefix = f"{scope}-" if scope else ""
        lines.append(f"- {prefix}B{next_num:03d} — {text}")
        found.append(_blocker_id((scope, next_num)))
    if ids is not None:
        ids.extend(dict.fromkeys(found))
    if not lines:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return len(lines)


#: Requirement / success-criterion / story ids a task row may cite, e.g. `FR-002`, `SC-3`,
#: `US1`. Only rows that cite one get spec lines; a spec is never searched by prose.
_REQ_ID_RE = re.compile(r"\b(?:FR|NFR|SC|AC|US)-?\d+\b")

#: The acceptance block stays small: it is context for a judge, not a second spec.
ACCEPTANCE_MAX_LINES = 20
ACCEPTANCE_MAX_CHARS = 4_000


def acceptance_text(project_root: Path, feature: str, task_id: str, description: str) -> str:
    """The acceptance criteria a reviewer judges against.

    The task row, in full, and the feature; plus every `spec.md` line that names an id the
    row cites (`FR-002`, `SC-3`, …) — cheap, exact, and never a guess. A row that cites
    nothing gets the row and the feature alone. Capped, so a huge spec cannot crowd out the
    diff.
    """
    parts = [f"Feature: {feature}", f"Task row ({task_id}): {description.strip()}"]
    ids = sorted(set(_REQ_ID_RE.findall(description or "")))
    spec = Path(project_root) / ".dk" / "specs" / feature / "spec.md"
    if ids and spec.is_file():
        try:
            lines = spec.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        pattern = re.compile(r"\b(?:" + "|".join(re.escape(i) for i in ids) + r")\b")
        matched = [line.strip() for line in lines if pattern.search(line)]
        if matched:
            parts.append("Matching spec.md lines:")
            parts.extend(matched[:ACCEPTANCE_MAX_LINES])
    text = "\n".join(parts)
    if len(text) > ACCEPTANCE_MAX_CHARS:
        text = text[:ACCEPTANCE_MAX_CHARS] + "\n[acceptance text truncated]"
    return text


#: Outcomes that mean a task has LANDED — the ledger's answer to "did this task finish",
#: tick or no tick. A deferred task is never ticked, so a resume that filtered on `[x]`
#: would re-execute it (G5/Q3); the ledger does not have that blind spot.
#:
#: Read against a task's LATEST record only (#256). Matching any row made a landing
#: permanent: a task later discarded, re-attempted or interrupted still read as landed,
#: with no command that brought it back. Anything not listed here, including an outcome
#: this version has never heard of, reads as "not landed".
LANDED_OUTCOMES = frozenset({"done", "deferred", "blocked"})

#: The landed outcomes that were the AGENT's decision, not finished work. A plain resume
#: skips them (G5); `dkify implement run --task <id> --rerun` re-attempts them.
HELD_OUTCOMES = frozenset({"deferred", "blocked"})

#: The operator threw a task's retained work away (`dkify implement recover --discard`).
#: Not in `LANDED_OUTCOMES`, so the task is pending again.
DISCARDED = "discarded"

#: A `--keep-going` batch did not launch the task because a declared dependency had not
#: landed (#252). Not landed, so the next run that finds the dependency landed dispatches
#: it; not held, so a plain resume does not skip it; not a failure, since nothing ran.
DEPENDENCY_UNMET = "dependency_unmet"


#: A swarm lane (`worker` record) that ended `done` but whose work is not on the target:
#: its commit is not in HEAD's history and its row is not ticked. Not landed — nothing
#: needs it satisfied — and not runnable: re-dispatching it would redo work that is
#: waiting to merge (#427 re-review round 6).
AWAITING_MERGE = "awaiting_merge"


def _ticked_ids(project_root: Path, feature: str) -> set[str]:
    from dkify.graph.fingerprint import parse_rows

    path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
    try:
        return {r.task_id for r in parse_rows(path.read_text()) if r.done}
    except (OSError, UnicodeDecodeError):
        return set()


def _task_rows(project_root: Path, feature: str) -> list[dict]:
    """The ledger rows that decide a task's state: `task` records and swarm lanes'
    `worker` records, oldest to newest (#427 round 6: a lane that deferred was
    invisible, and every planner dispatched it again)."""
    return [row for row in Ledger(project_root).index()
            if row.get("kind") in ("task", "worker") and row.get("feature") == feature
            and row.get("task_id")]


#: At most this many unticked worker `done` rows are checked one `git merge-base
#: --is-ancestor` each; above it, ONE `git rev-list` answers them all.
ANCESTRY_PER_COMMIT_MAX = 4


def _is_ancestor_exact(root: Path, sha: str) -> bool:
    """`git merge-base --is-ancestor`, with a git FAILURE raised, never read as "no"."""
    proc = gitops._git(root, "merge-base", "--is-ancestor", sha, "HEAD", check=False)
    if proc.returncode in (0, 1):
        return proc.returncode == 0
    raise gitops.GitError(
        f"cannot tell whether swarm lane commit {sha[:12]} is merged: git merge-base "
        f"--is-ancestor exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()}")


def merged_commits(project_root: Path, candidates: dict[str, str | None]) -> set[str]:
    """Which of `candidates` (lane commit sha → the lane's BASE sha, the commit its
    worktree started from, or None) are in HEAD's history. EXACT — it agrees with
    `gitops.is_ancestor`, which `recover` uses — and BOUNDED in git calls (#427 rounds
    7-8: one `merge-base` per row cost 600 calls for 300 tasks; a `--since` date filter
    was fast but wrong, because `rev-list` stops at the first commit older than the
    cutoff, and a skewed committer date hid merged lanes). No dates are parsed or
    compared anywhere on this path.

    - Up to `ANCESTRY_PER_COMMIT_MAX` candidates: one `git merge-base --is-ancestor` each.
    - More, every candidate's base known: `git merge-base --octopus <bases…>` (their
      common ancestor), then ONE `git rev-list HEAD --not <that ancestor>`. Every lane
      commit descends from its base, which descends from the common ancestor, so it is
      in that range exactly when HEAD contains it. Excluding the bases themselves was
      wrong: a later wave's base contains the earlier waves' lanes (round 9).
    - More, some base unknown, or no common ancestor: ONE `git rev-list HEAD` (exact).
    - The batched `rev-list` failed: per-row `merge-base --is-ancestor`, exact. A failure
      there RAISES `GitError` naming it: a lane is never silently called unmerged, which
      `recover` (exact) would then refuse as landed.
    """
    shas = [sha for sha in candidates if sha]
    if not shas:
        return set()
    root = Path(project_root)
    if len(shas) > ANCESTRY_PER_COMMIT_MAX:
        bases = sorted({candidates[sha] for sha in shas if candidates[sha]})
        args = ["rev-list", "HEAD"]
        if bases and all(candidates[sha] for sha in shas):
            # Only the common ancestor of ALL bases may be excluded: excluding every base
            # dropped wave-1 lanes that a wave-2 base (HEAD after wave 1) contains (#427
            # round 9). Every lane commit descends from its own base, which descends from
            # this one, so none is reachable from it.
            common = gitops._git(root, "merge-base", "--octopus", *bases, check=False)
            floor = common.stdout.strip() if common.returncode == 0 else ""
            if floor:
                args += ["--not", floor]
        proc = gitops._git(root, *args, check=False)
        if proc.returncode == 0:
            history = set(proc.stdout.split())
            return {sha for sha in shas if sha in history}
    return {sha for sha in shas if _is_ancestor_exact(root, sha)}


def latest_task_outcomes(project_root: Path, feature: str) -> dict[str, str]:
    """Each task's LATEST record outcome in the ledger — the one reading of task state
    that `landed_task_ids`, `runnable_tasks`, `task_view` and `implement status` share
    (#256). `task` and `worker` records both count; the last row for a task wins.

    A `worker` (swarm lane) record holds the task exactly as a `task` record does —
    deferred, blocked and failures alike — with one difference: its `done` lands only
    when the lane's work reached the target (#362's rule): its row is ticked (checked
    FIRST: no git call), or its commit is in HEAD's history (`merged_commits`, a bounded
    number of git calls for all such rows together, exact). Otherwise it reads
    `awaiting_merge`: not landed, and not dispatched again.
    """
    latest: dict[str, dict] = {}
    for row in _task_rows(project_root, feature):
        latest[str(row["task_id"])] = row
    out: dict[str, str] = {}
    pending: dict[str, dict] = {}
    ticked: set[str] | None = None
    for tid, row in latest.items():
        outcome = str(row.get("outcome") or "no_result")
        if row.get("kind") == "worker" and outcome == "done":
            if ticked is None:
                ticked = _ticked_ids(project_root, feature)
            if tid not in ticked:
                pending[tid] = row
        out[tid] = outcome
    if pending:
        ledger = Ledger(project_root)
        records = {tid: ledger.load(str(row["run_id"])) or {} for tid, row in pending.items()}
        shas = {tid: rec.get("commit_sha") for tid, rec in records.items()}
        merged = merged_commits(project_root, {
            sha: (records[tid].get("result") or {}).get("base_sha")
            for tid, sha in shas.items() if sha})
        for tid, sha in shas.items():
            if not (sha and sha in merged):
                out[tid] = AWAITING_MERGE
    return out


def latest_task_run_id(project_root: Path, feature: str, task_id: str) -> str | None:
    """The run id of `task_id`'s latest record — `task` or `worker`, the one
    `latest_task_outcomes` reads — or None. `recover --discard` moves the ledger only
    while its record is still this one: discarding an older run's leftovers must not undo
    what came after."""
    latest: str | None = None
    for row in _task_rows(project_root, feature):
        if str(row.get("task_id")) == task_id:
            latest = str(row.get("run_id"))
    return latest


def landed_task_ids(project_root: Path, feature: str) -> set[str]:
    """Task ids whose latest ledger record says they landed, whatever tasks.md shows."""
    return {tid for tid, outcome in latest_task_outcomes(project_root, feature).items()
            if outcome in LANDED_OUTCOMES}


def runnable_tasks(
    project_root: Path,
    feature: str,
    tasks: list[tuple[str, str]],
    *,
    rerun: set[str] | frozenset[str] = frozenset(),
    latest: dict[str, str] | None = None,
) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """Split `tasks` into what a run dispatches and what the ledger says has landed.

    Returns `(runnable, landed)`, where `landed` maps each skipped task id to its latest
    outcome. The run's filter and `implement status` both call this, so they cannot
    disagree about what is pending (#256). A task in `rerun` whose latest outcome is
    deferred or blocked stays runnable: the operator named it and asked. A `done` task
    is skipped even then; re-running landed work is out of scope. `latest` reuses
    outcomes the caller already read (`task_view` reads them once).
    """
    if latest is None:
        latest = latest_task_outcomes(project_root, feature)
    runnable: list[tuple[str, str]] = []
    landed: dict[str, str] = {}
    for task in tasks:
        outcome = latest.get(task[0])
        if outcome == AWAITING_MERGE or (
                outcome in LANDED_OUTCOMES and not (task[0] in rerun and outcome in HELD_OUTCOMES)):
            landed[task[0]] = outcome
        else:
            runnable.append(task)
    return runnable, landed


@dataclass
class TaskView:
    """What a plain run would do with each open row of a feature — THE reading of
    "runnable" every consumer shares (#330, #427 review).

    `runnable`: pending rows, in file order, that a plain run dispatches. `landed`: rows the
    ledger's latest record says landed (done, deferred, blocked) although tasks.md shows
    `[ ]`. `waiting`: pending rows whose declared dependency cannot land in a plain run —
    it is deferred or blocked, or waits itself — mapped to `(dependency, why)`. A
    dependency that is itself runnable does not make a row wait: the run lands it first.
    `out_of_stage`: runnable rows outside the current `/dk-stage` range, when scoped.
    """
    runnable: list[tuple[str, str]]
    landed: dict[str, str]
    waiting: dict[str, list[tuple[str, str]]]
    out_of_stage: list[str] = field(default_factory=list)

    @property
    def runnable_ids(self) -> list[str]:
        return [t for t, _ in self.runnable]


def task_view(project_root: Path, feature: str, *, rerun: set[str] | frozenset[str] = frozenset(),
              stage_scoped: bool = False) -> TaskView:
    """The shared "runnable tasks" function: `implement status`, `implement next`, the
    conductor, the MCP `tasks` tool (`pending_only`), the sequential planner and the
    graph's wave planner (swarm, dkd's walk) all read it, so they cannot disagree.

    Excluded: ticked rows, held rows and what they hold (`pending_tasks`: glyph, `[needs:]`
    and phase order), rows whose latest ledger record landed them (deferred and blocked
    included; `rerun` re-admits those), and rows whose declared dependency cannot land in
    a plain run. With `stage_scoped`, only the current stage's range, strictly.
    """
    root = Path(project_root)
    latest = latest_task_outcomes(root, feature)  # once per view (#427 round 7)
    candidates, landed = runnable_tasks(root, feature, pending_tasks(root, feature),
                                        rerun=rerun, latest=latest)
    open_ids = {t for t, _ in candidates}
    needs, ticked = declared_dependencies(root, feature)
    memo: dict[str, list[tuple[str, str]]] = {}

    def blockers(task_id: str, trail: frozenset[str]) -> list[tuple[str, str]]:
        if task_id in memo:
            return memo[task_id]
        found: dict[str, str] = {}
        for dep in needs.get(task_id, ()):
            if dep in ticked or latest.get(dep) == "done" or dep in trail:
                continue
            if dep in open_ids:
                for d, why in blockers(dep, trail | {dep}):
                    found.setdefault(d, why)
            else:
                found.setdefault(dep, latest.get(dep) or "not landed")
        memo[task_id] = sorted(found.items(), key=lambda item: _task_number(item[0]))
        return memo[task_id]

    waiting = {t: blockers(t, frozenset({t})) for t in open_ids}
    waiting = {t: w for t, w in waiting.items() if w}
    runnable = [task for task in candidates if task[0] not in waiting]
    # Rows `pending_tasks` withholds behind a ⏸/⛔ row — by `[needs:]` or by PHASE order —
    # are waiting too, and say so. Leaving them out made a feature whose later phases sit
    # behind a held row look finished to status, next, run and the conductor (Bugbot,
    # #427 round 8).
    waiting.update(_held_waiting(root, feature))
    out_of_stage: list[str] = []
    if stage_scoped:
        from dkify.pipeline.stage import read_stage_status

        status = read_stage_status(root / ".dk" / "specs" / feature)
        if status.exists:
            in_stage = set(status.tasks_for(status.current_stage))
            if in_stage:
                out_of_stage = [t for t, _ in runnable if t not in in_stage]
                runnable = [task for task in runnable if task[0] in in_stage]
    return TaskView(runnable, landed, waiting, out_of_stage)


def _held_waiting(root: Path, feature: str) -> dict[str, list[tuple[str, str]]]:
    """Open rows held back behind a ⏸/⛔ row, each mapped to `(held id, reason)`, e.g.
    `("T002", "held ⏸ deferred, earlier phase")`."""
    from dkify.graph.fingerprint import HELD_GLYPHS, held_back, parse_rows, waiting_on_held

    path = root / ".dk" / "specs" / feature / "tasks.md"
    try:
        rows = parse_rows(path.read_text())
    except (OSError, UnicodeDecodeError):
        return {}
    by_id = {r.task_id: r for r in rows}
    by_needs = waiting_on_held(rows)
    out: dict[str, list[tuple[str, str]]] = {}
    for tid, held in held_back(rows).items():
        via = "" if tid in by_needs else ", earlier phase"
        out[tid] = [(h, f"held {HELD_GLYPHS.get(by_id[h].status or '', '')} "
                        f"{by_id[h].status}{via}".replace("  ", " "))
                    for h in held]
    return out


def runnable_pending(project_root: Path, feature: str,
                     ) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """`(task_view.runnable, task_view.landed)`, for callers that want the pair."""
    view = task_view(project_root, feature)
    return view.runnable, view.landed


def declared_dependencies(project_root: Path, feature: str, *, text: str | None = None,
                          ) -> tuple[dict[str, list[str]], set[str]]:
    """`(needs, ticked)`: each task's declared `[needs:]` ids and the ticked task ids.

    Read with `graph.build.parse_tasks`, the parser `dkify graph build` and `graph why` use,
    so a marker quoted in backticks is prose here too. Only DECLARED edges: phase order is
    an inferred edge, and a failure must not hold back every later phase. An id that is not
    a task in the feature is the graph's diagnostic (GRAPH-MISSING-DEP), not a dependency.
    `text` reads that tasks.md content instead of the feature's file (dkd's `run` passes the
    file it resolved).
    """
    from dkify.graph.build import parse_tasks

    if text is None:
        path = Path(project_root) / ".dk" / "specs" / feature / "tasks.md"
        if not path.is_file():
            return {}, set()
        text = path.read_text(encoding="utf-8")
    nodes, edges, _diags = parse_tasks(text, feature=feature)
    known = {str(n.attrs["task_id"]): n for n in nodes if n.type == "task"}
    needs: dict[str, list[str]] = {}
    for edge in edges:
        if edge.type != "depends-on" or edge.source != "declared":
            continue
        frm, to = edge.frm.rsplit("/", 1)[-1], edge.to.rsplit("/", 1)[-1]
        if to in known and to not in needs.get(frm, []):
            needs.setdefault(frm, []).append(to)
    return needs, {tid for tid, n in known.items() if n.attrs.get("done")}


def _task_number(task_id: str) -> tuple[int, str]:
    digits = task_id[1:]
    return (int(digits) if digits.isdigit() else 0, task_id)


unmet_dependencies = packaged_dkd_module("tasks").walk_unmet_dependencies


def named_task_unmet(
    project_root: Path, feature: str, task_id: str, *,
    satisfied: set[str] | frozenset[str] = frozenset(), text: str | None = None,
) -> list[tuple[str, str]]:
    """`(dependency, why)` for each declared dependency of an explicitly named task that has
    not landed, transitively (#335). Landed: the row is ticked or its latest ledger record
    is `done`. A deferred or blocked dependency has NOT landed for what needs it (its work
    is not on HEAD), whatever a plain run does with the dependency itself. `satisfied` are
    ids the caller will run first in the same batch; the engine re-checks them as they
    land."""
    needs, ticked = declared_dependencies(project_root, feature, text=text)
    if not needs.get(task_id):
        return []
    latest = latest_task_outcomes(project_root, feature)

    def not_landed(dep: str) -> str | None:
        if dep in satisfied or dep in ticked or latest.get(dep) == "done":
            return None
        return latest.get(dep) or "not landed"

    return unmet_dependencies(task_id, needs, not_landed)


def dependency_remedy(task_id: str, unmet: list[tuple[str, str]], *,
                      run: str = "dkify implement run") -> list[str]:
    """The refusal for a named task whose dependencies have not landed, and what to run
    instead: each dependency first (`--rerun` for a deferred or blocked one, which a plain
    run never re-attempts), or the dependencies and the task together in one batch."""
    deps = ", ".join(f"{dep} ({why})" for dep, why in unmet)
    lines = [f"{task_id} needs {deps}, which has not landed; its worktree would be cut "
             "from a HEAD without that work."]
    runnable = [(dep, why) for dep, why in unmet if why != AWAITING_MERGE]
    for dep, why in unmet:
        if why == AWAITING_MERGE:
            # Running it again is the refused command: its lane finished, and its work
            # waits to merge (Bugbot, #427 round 7).
            lines.append(f"Merge {dep}'s swarm lane, or adopt it: dkify implement recover "
                         f"<swarm run> --adopt-commit {dep}")
            continue
        rerun = " --rerun" if why in HELD_OUTCOMES else ""
        lines.append(f"Land it first: {run} --task {dep}{rerun}")
    if runnable and len(runnable) == len(unmet):
        ids = " ".join(f"--task {dep}" for dep, _ in runnable)
        rerun = " --rerun" if any(why in HELD_OUTCOMES for _, why in runnable) else ""
        lines.append(f"Or run them together: {run} {ids} --task {task_id}{rerun}")
    lines.append("If its work is already on this branch or a retained attempt: "
                 "`dkify implement recover <run_id> --adopt-commit <task>` records it as "
                 "landed; or reconcile by ticking its row in tasks.md.")
    return lines


def record_dependency_unmet(
    project_root: Path,
    feature: str,
    task_id: str,
    *,
    agent: str,
    parent_run_id: str,
    unmet: list[tuple[str, str]],
    run_context: dict | None = None,
) -> Run:
    """Append the `dependency_unmet` record for a task a `--keep-going` batch did not
    launch (#252), and return it. Written once the decision is made and before anything
    else happens to the task, since the decision is the whole of the state it describes.

    No `error`: the store logs an error event for a record that carries one, and nothing
    failed. Exported like any finished task record; the wire sees it as "cancelled".
    """
    now = utc_now()
    reason = "waiting on " + ", ".join(f"{dep} ({why})" for dep, why in unmet)
    run = Run(
        run_id=make_run_id("dk-implement", agent), command="dk-implement", kind="task",
        parent_run_id=parent_run_id, agent=agent, feature=feature, task_id=task_id,
        started_at=now, ended_at=now, outcome=DEPENDENCY_UNMET,
        result={"dependency_unmet": {
            "reason": reason,
            "waiting_on": [{"task_id": dep, "outcome": why} for dep, why in unmet],
        }},
    )
    if run_context:
        from dkify.runtime.invoke import apply_run_context
        apply_run_context(run, run_context)
    Ledger(project_root).save(run)
    return run


# ---------- attempts are on record before anything is spawned (DKOSPLAT-102) ----------
#
# A task's record used to reach the main ledger only once the task returned. An interrupt
# before that (during `git worktree add`, the worktree setup or the agent) left a worktree
# and a `dkify/task/…` branch the batch had no child for: `dkify implement recover
# --discard` found nothing, `doctor` listed nothing, and they were removed by hand.
#
# So each attempt is REGISTERED first: `.dk/runs/<batch>/attempts/<task>.json` names its
# worktree and branch before either exists. A file, not a ledger row: a row cannot be
# taken back, and a second row per task beside the attempt's own would be read as the
# task's record. The file goes when the attempt's own record lands. If it never does, the
# file becomes the ledger child `recover` reads (`record_unrecorded`): at once when the
# batch is interrupted, or the next time anyone looks if dkify was killed outright.

def _attempts_dir(project_root: Path, parent_run_id: str) -> Path:
    return Ledger(project_root).run_dir(parent_run_id) / "attempts"


def register_attempt(project_root: Path, *, parent_run_id: str, agent: str, feature: str,
                     task_id: str, worktree: Path, branch: str, kind: str = "task") -> Path:
    """Put the attempt's worktree and branch on record BEFORE either exists. Returns the
    registration; `settle_attempt` it once the attempt's own record is in the main ledger."""
    import json
    import socket

    path = _attempts_dir(project_root, parent_run_id) / f"{task_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "task_id": task_id, "feature": feature, "agent": agent, "kind": kind,
        "worktree": str(worktree), "branch": branch,
        "pid": os.getpid(), "host": socket.gethostname(),
    }))
    os.replace(tmp, path)
    return path


def settle_attempt(registration: Path | None) -> None:
    """The attempt's own record reached the main ledger (or it left nothing behind)."""
    if registration is not None:
        registration.unlink(missing_ok=True)


def _owner_alive(entry: dict) -> bool:
    """Whether the dkify process that registered the attempt is still running here."""
    import socket

    pid = entry.get("pid")
    if entry.get("host") != socket.gethostname() or type(pid) is not int:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def record_unrecorded(project_root: Path, parent_run_id: str, *, reason: str,
                      only_dead: bool = False) -> list[str]:
    """Turn every registration of this batch that is still on disk into the ledger child
    `dkify implement recover` reads: outcome `interrupted`, its worktree, its branch.
    Returns the task ids. `only_dead` leaves an attempt whose dkify is still running
    alone (someone inspecting a live run must not close its tasks)."""
    import json
    from datetime import UTC, datetime

    recorded: list[str] = []
    directory = _attempts_dir(project_root, parent_run_id)
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            entry = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if only_dead and _owner_alive(entry):
            continue
        now = datetime.now(UTC)  # its own time: the batch's start and end are the batch's
        Ledger(project_root).save(Run(
            run_id=make_run_id("dk-implement", entry.get("agent")), command="dk-implement",
            kind=entry.get("kind") or "task", parent_run_id=parent_run_id,
            agent=entry.get("agent"), feature=entry.get("feature"), task_id=entry["task_id"],
            started_at=now, ended_at=now, outcome="interrupted", worktree=entry["worktree"],
            error=f"{reason}; its worktree and branch are retained for "
                  "`dkify implement recover`",
            result={"recovery": {"branch": entry["branch"], "worktree": entry["worktree"]}},
        ), export=False)
        path.unlink(missing_ok=True)
        recorded.append(str(entry["task_id"]))
    return recorded


def record_discard(
    project_root: Path,
    feature: str | None,
    task_id: str,
    *,
    actor: str,
    reason: str,
    parent_run_id: str | None = None,
    previous_outcome: str | None = None,
    branch: str | None = None,
    worktree: str | None = None,
    ref: str | None = None,
) -> str:
    """Append a `discarded` record for `task_id`, so its latest outcome is no longer a
    landed one and the task reads as pending again (#256). Returns the new run id.

    A new record, not an edit of the old one: the deferral stays in the history, and the
    discard is a separate, attributed decision. Not exported: it is bookkeeping, not an
    agent run.
    """
    now = utc_now()
    run = Run(
        run_id=make_run_id("dk-implement"), command="dk-implement", kind="task",
        parent_run_id=parent_run_id, feature=feature, task_id=task_id,
        started_at=now, ended_at=now, outcome=DISCARDED,
        # No `error`: a deliberate operator action is not a failure, and the store logs
        # an error event for any record that carries one. The reason is in the result.
        result={"discard": {
            "actor": actor, "reason": reason, "at": now.isoformat(),
            "previous_outcome": previous_outcome, "branch": branch, "worktree": worktree,
            "ref": ref,
        }},
    )
    Ledger(project_root).save(run, export=False)
    return run.run_id


def operator() -> str:
    """Who is at the keyboard, for a ledger record of an operator's decision."""
    import getpass
    try:
        return getpass.getuser() or "operator"
    except Exception:  # noqa: BLE001 — no passwd entry, no env: still record the decision
        return "operator"


def task_state_summary(
    project_root: Path, feature: str, *, exclude: set[str] | None = None
) -> str:
    """Latest ledger outcome per sibling task — the ground truth a deferral consults.

    G4. The agent reads the task text + repo, not the ledger, so a sibling's `done` is
    invisible to it and T019 re-deferred citing work that had already landed. One line
    per task, from `index.jsonl` (or the sqlite view), latest record wins. The running
    task excludes itself so its own pending state is not described back to it.
    """
    exclude = exclude or set()
    latest: dict[str, str] = {}
    for row in Ledger(project_root).index():
        if row.get("kind") not in ("task", "worker") or row.get("feature") != feature:
            continue
        tid = row.get("task_id")
        if not tid or str(tid) in exclude:
            continue
        latest[str(tid)] = str(row.get("outcome") or "no_result")
    if not latest:
        return ""
    return "\n".join(f"{tid} {latest[tid]}" for tid in sorted(latest))


def gate_environment(
    root: Path, gate_root: Path | None = None, *, base: dict[str, str] | None = None,
) -> dict[str, str]:
    """The environment a task's gates run in.

    The venv comes from `gate_root` when set: a task worktree borrows the main checkout's
    `.dk/.venv` rather than building its own — UNLESS the caller already has a `DK_VENV`
    set, in which case that wins (M3b). `check`/`preflight`/`venv_findings` resolve the
    venv through `gates.gate_venv_dir` — `$DK_VENV` if set (a relative value against the
    project root), else `<root>/.dk/.venv` — and the engine uses the exact same rule here
    (against `gate_root or root`) so a user's `DK_VENV` and `dkify check` never disagree
    about which venv a gate resolves through. When `DK_VENV` is unset, behaviour is
    unchanged: `<gate_root or root>/.dk/.venv` if it exists.

    That venv holds the project installed EDITABLE — pointing at the main checkout — so
    `import pkg` in a worktree gate would test the main copy, and a task that broke its
    own module would pass green and merge (C1). So the gate's own `src/` (if present) and
    root go first on PYTHONPATH, and `src/` (only) first on MYPYPATH so the mypy gate
    type-checks that package. Any existing value is kept after them. This applies in EVERY gate, not only a
    worktree's: a greenfield project has no editable install yet (`setup-runtime.sh` skips
    it until a `pyproject.toml` exists), so the very task that creates the package could
    never pass its own `python -m pkg` test. Where an editable install does exist it points
    at this same root, so the prepend changes nothing there.

    First, though, the ENGINE's import paths come out (`gates.project_environment`): under
    `dkify distributor run` the base env carries dkd's `PYTHONPATH` — the engine package
    and its whole `sys.path` — and a gate is the project's toolchain, not the engine's.
    """
    env = gates_mod.project_environment(os.environ if base is None else base)
    venv = gates_mod.gate_venv_dir(gate_root or root, env)
    # A user's DK_VENV is exported resolved even when it does not exist: left relative, the
    # gate's own `${DK_VENV:-...}` would resolve it against its cwd — the worktree — and a
    # same-named directory there would silently stand in for the missing venv.
    if venv.is_dir() or env.get("DK_VENV"):
        env["DK_VENV"] = str(venv)
    if venv.is_dir():
        env["PATH"] = f"{venv / 'bin'}:{env.get('PATH', '')}"
    # AFTER the engine scrub, so the project's own paths are never scrubbed and never
    # follow an engine entry.
    # MYPYPATH gets `src/` only: mypy already searches the gate's cwd, and adding the
    # root there only adds shadowing risk. No `src/` → MYPYPATH is left as the user had it.
    here = Path(root).resolve()
    src = [str(here / "src")] if (here / "src").is_dir() else []
    for var, first in (("PYTHONPATH", [*src, str(here)]), ("MYPYPATH", src)):
        existing = env.get(var)
        if first:
            env[var] = os.pathsep.join(first + ([existing] if existing else []))
    return env


def implement_task(project_root: Path, **kwargs) -> TaskOutcome:
    """One task, gated, then cleaned up after, whatever happened (DKOSPLAT-103).

    `_implement_task` is the task; this owns its cleanup. Once the task has reached its
    agent, `task_cleanup.TaskCleanup.finish` runs on every way out: done, failed, rolled
    back, rejected, an exception, an interrupt. It runs the project's `teardown:` and
    removes the Docker resources labelled with the task's run. Each escalation attempt is
    one call here, so each attempt's resources go before the next attempt starts.
    """
    from dkify.pipeline.task_cleanup import TaskCleanup

    after = TaskCleanup()
    try:
        return _implement_task(project_root, _after=after, **kwargs)
    finally:
        after.finish()


def _implement_task(
    project_root: Path,
    *,
    _after,
    agent: str,
    feature: str,
    task_id: str,
    description: str = "",
    model: str | None = None,
    budget_usd: float | None = None,
    parent_run_id: str | None = None,
    invoke: Callable | None = None,
    commit_on_green: bool = True,
    gate_root: Path | None = None,
    run_id: str | None = None,
    gate_specs: list[gates_mod.GateSpec] | None = None,
    run_context: dict | None = None,
    finalize_export: bool = True,
    reviewer: str | None = None,
    allow_self_review: bool = False,
    no_review: bool = False,
    review_config=None,
    pre_state: dict | None = None,
    review_invoke: Callable | None = None,
    tick: bool = True,
    prior_attempts: str = "",
    escalation_attempt: int = 0,
    on_rejected: Callable[[Run], bool] | None = None,
    retry_marker: str | None = None,
) -> TaskOutcome:
    """One task, gated.

    The envelope is the same one `dkd` uses, and the ordering matters: the pre-sha is
    taken BEFORE the agent runs, so a rollback returns the tree to a state that was
    green, not to whatever the previous task happened to leave behind.

    `review_invoke` runs the independent reviewer and defaults to `invoke`. Interactive
    mode must not share its task invoker with the reviewer: that invoker reports work
    already in the tree and runs nothing, so a review through it is no review.

    The last three are for an escalating caller (`dkify.pipeline.escalation`):
    `prior_attempts` is the "what went wrong" section appended to the agent's arguments,
    `escalation_attempt` is recorded on the run, and `on_rejected(run)` is asked, at the
    moment a reviewer rejects, whether another attempt follows. True saves and rolls back
    the rejected attempt the way a gate failure is (files it created included), so the
    next attempt starts from the task's pre-state; False (or no callback) leaves the
    rejected work in the tree for `dkify implement recover`, as always. `retry_marker`
    routes an escalated retry as if the row's `[model:]` marker named its new rung (#407,
    dkd's `_replace_marker`); tasks.md itself is never rewritten.

    `tick=False` leaves tasks.md alone on success: the caller ticks the row in the MAIN
    tree after merging. dkd's parallel waves need this — every task in a wave branches
    from the same tip, so adjacent ticks inside the task commits conflict under any merge
    or rebase.
    """
    from dkify.graph.build import declared_paths, task_intent
    from dkify.runtime.invoke import apply_run_context, run_headless

    invoke = invoke or run_headless
    review_invoke = review_invoke or invoke
    root = Path(project_root)
    from dkify.pipeline.refinement import require_refinement
    require_refinement(root, feature, evidence_root=gate_root)
    canonical = dict(pending_tasks(root, feature))
    if task_id not in canonical:
        from dkify.pipeline.refinement import RefinementRequired
        raise RefinementRequired("Task is not a pending row in the verified task sequence")
    description = canonical[task_id]
    ledger = Ledger(root)

    # #55: the "before" half of every scoped rollback. Taken here, beside the pre-sha and
    # BEFORE the agent runs, because after the fact nothing can tell a file the task wrote
    # from one that had been sitting untracked in the tree for a year — which is how an
    # unrelated failing task deleted an 8.6GB corpus and a whole `.claude/` tree.
    #
    # INTERACTIVE MODE injects this instead of capturing it, and that is the entire reason
    # the mode is two-phase. There, the calling agent has ALREADY written the work by the
    # time dkify is reached, so capturing here would classify the task's own output as
    # pre-existing, protect it from the scoped rollback, and leave a failed gate reporting
    # red with the work still in the tree. `dkify implement begin` takes this snapshot at
    # the correct instant — before the agent writes anything — and `verify` hands it back.
    if pre_state is not None:
        pre_sha = pre_state.get("pre_sha")
        pre_untracked = set(pre_state.get("pre_untracked") or [])
        pre_tracked = {k: tuple(v) for k, v in (pre_state.get("pre_tracked") or {}).items()}
        pre_content = dict(pre_state.get("pre_content") or {})
    else:
        pre_sha = gitops.head_sha(root)
        pre_untracked = gitops.untracked_files(root)
        pre_tracked = gitops.dirty_tracked_snapshot(root)
        pre_content = gitops.content_fingerprints(
            root, (rel for rel in pre_untracked if not is_pipeline_path(rel)))
    excluded = pre_untracked | set(pre_tracked)
    # Pipeline bookkeeping (blockers.md) goes to the MAIN tree, never the task worktree:
    # written into the worktree it was reverted as noise by the next attempt and then
    # tripped the pre-existing-work conflict check (DK-OS-v3).
    bookkeeping_root = Path(gate_root) if gate_root is not None else root
    # A task in its OWN worktree: nothing untracked in it belongs to the user.
    isolated = gate_root is not None and Path(gate_root).resolve() != root.resolve()
    declared_outputs = declared_paths(description or "")

    def edited_preexisting() -> list[str]:
        """Pre-existing untracked files whose CONTENT changed (still present)."""
        return [rel for rel in gitops.content_changed(root, pre_content) if (root / rel).exists()]

    def counts_as_task_work(rel: str) -> bool:
        """In a task's own worktree, every such edit is the task's. In place (serial,
        interactive) the user may be editing their own untracked file — an autosave must
        not satisfy G3 or be swept into the task's commit (#55 defect 2) — so only a path
        the task row DECLARES counts."""
        return isolated or any(_declared_satisfied(p, [rel]) for p in declared_outputs)

    def uncounted_edits() -> list[str]:
        return [rel for rel in edited_preexisting() if not counts_as_task_work(rel)]

    def task_changes() -> list[str]:
        """What this task changed: git's view minus the pre-existing sets, PLUS any
        pre-existing untracked file whose CONTENT changed and that counts as the task's
        work (`counts_as_task_work`). Content-based, because git's diff cannot see an edit
        to a file that was already untracked at the start — the escalated retry that fixed
        the previous attempt's untracked test was rejected as "no changes outside pipeline
        files ([])". A pre-existing file that disappeared is not listed: an untracked
        deletion has nothing to commit."""
        edited = [rel for rel in edited_preexisting() if counts_as_task_work(rel)]
        base = [r for r in gitops.changed_files(root, pre_sha) if r not in excluded]
        return sorted(set(base) | set(edited))
    limits = rollback_limits(root)
    keep_paths = PIPELINE_PATHS | limits["protected_paths"]

    def _save_attempt(run: Run) -> str:
        """Commit the attempt's work to `refs/dkify/attempts/<run_id>/<task>` and record
        it under `result.recovery`, BEFORE any rollback. Returns text for `run.error`.

        #259: a gate that failed for the environment's reason rolled back finished work,
        and `recover` had nothing to adopt. The rollback guarantee is about the tree, not
        about destroying the attempt; so the attempt is saved first, to a ref, and the
        scoped rollback then runs exactly as before. The ref is written before the record
        that names it. Pipeline state is left out, as in every task commit, and so are
        `rollback.protected_paths`: the rollback never removes them, and a corpus there
        must not be copied into `.git/objects` and pinned by a ref. Nothing changed → no
        commit and no ref, and the record says so.
        """
        recovery: dict = {"commit": None, "ref": None}
        paths = [rel for rel in task_changes() if not is_pipeline_path(rel)
                 and not gitops.under(rel, limits["protected_paths"])]
        ref = f"refs/dkify/attempts/{run.run_id}/{task_id}"
        try:
            sha = gitops.save_attempt(
                root, pre_sha, ref,
                f"{task_id}: preserve {run.outcome} attempt\n\n"
                f"Work retained for `dkify implement recover`; never merged.\n\n"
                f"Run-Id: {run.run_id}\n\n{attribution.trailer(root)}\n",
                identity=attribution.name_email(root), paths=paths,
            ) if paths else None
        except (gitops.GitError, OSError) as exc:
            # OSError too: a git that cannot even be started must not crash the engine
            # before the ledger row is written.
            recovery["error"] = f"attempt not saved: {exc}"
            run.result = {**(run.result or {}), "recovery": recovery}
            return f" — ATTEMPT NOT SAVED ({exc})"
        if sha:
            recovery.update(commit=sha, ref=ref)
        else:
            recovery["note"] = "nothing to save: the attempt changed nothing outside pipeline state"
        run.result = {**(run.result or {}), "recovery": recovery}
        return ""

    def _rollback(reason: str, run: Run) -> str:
        """Save the attempt, then the scoped rollback with the D022 guard. Returns text to
        append to `run.error`. An attempt that could not be saved is NOT rolled back: the
        rollback would destroy its only copy (#259)."""
        if pre_sha is None:
            return ""
        # D022 decides once, for the save and the rollback alike. A rollback that will
        # refuse leaves the work where it is, so there is nothing to save — and saving an
        # oversized tree is the very thing the limits exist to stop.
        refusal = gitops.rollback_would_refuse(
            root, keep=keep_paths, preexisting_untracked=pre_untracked,
            max_files=limits["max_files"], max_bytes=limits["max_bytes"],
        )
        if refusal is not None:
            run.result = {**(run.result or {}), "recovery": {
                "commit": None, "ref": None,
                "note": f"not saved: the rollback refused ({refusal}); the work was left "
                        "in the tree",
            }}
            return _refused(refusal, reason)
        unsaved = _save_attempt(run)
        if unsaved:
            return (
                f"{unsaved}; rollback skipped, the working tree was left as-is. "
                f"Recover or discard by hand, then re-run. Reason: {reason}"
            )
        try:
            gitops.rollback_scoped(
                root, pre_sha,
                keep=keep_paths,
                keep_tracked=limits["protected_paths"] | {
                    f".dk/specs/{feature}/memory/blockers.md",
                },
                preexisting_untracked=pre_untracked,
                preexisting_tracked=set(pre_tracked),
                max_files=limits["max_files"],
                max_bytes=limits["max_bytes"],
                on_warn=lambda msg: print(f"  {msg}"),
            )
            return ""
        except gitops.RollbackRefused as exc:
            return _refused(exc, reason)
        except gitops.GitError as exc:
            return f" — ROLLBACK NOT COMPLETED ({exc}); inspect and reconcile by hand"

    def _refused(exc: gitops.RollbackRefused, reason: str) -> str:
        # The tree is untouched. Say so loudly: the work is still there to recover,
        # which is the entire point of refusing rather than deleting.
        return (
            f" — ROLLBACK REFUSED ({exc}); the working tree was left as-is. "
            f"Recover or discard by hand, add the path to `rollback.protected_paths` "
            f"in .dk/config.yaml or to .gitignore, then re-run. Reason: {reason}"
        )

    # #63: a gate that cannot run is an environment fault, never a code fault. Resolve
    # every gate's tool BEFORE the first dispatch — an agent run spent just to roll its
    # own work back for a missing interpreter is the SC-001 family this engine stopped
    # committing to in #55/#58. The venv env is built here too; the "done" path below
    # reuses it instead of re-deriving it.
    specs = gates_mod.load_gates(root) if gate_specs is None else gate_specs
    teardown = gates_mod.load_teardown(root)
    gate_env = gate_environment(root, gate_root)
    if specs:
        unresolved = gates_mod.preflight(specs, root, env=gate_env)
        if unresolved:
            # No agent was spent and no work was created, so there is nothing to roll
            # back — the task simply never ran. The record says why, with a repair.
            run = Run(
                run_id=run_id or make_run_id("dk-implement", agent), command="dk-implement",
                kind="task", feature=feature, task_id=task_id, agent=agent,
                parent_run_id=parent_run_id,
                started_at=utc_now(), ended_at=utc_now(), outcome="gate_unavailable",
                error="gates cannot run (preflight): " + "; ".join(unresolved),
            )
            if run_context:
                apply_run_context(run, run_context)
            ledger.save(run, export=finalize_export)
            return TaskOutcome(task_id, run.run_id, "gate_unavailable", detail=run.error)

    from dkify.pipeline.reviewer import select_reviewer, review_task

    # #414: the attempt's lane and why — override, escalation, the row's marker, the
    # allocation, routing, or the agent default — one path, with or without routing.yaml.
    from dkify.pipeline.model_choice import choose, require_resolvable, warn_once
    choice = choose(gate_root or root, feature=feature, task_id=task_id, model=model,
                    retry_marker=retry_marker)
    warn_once(choice.warning)
    model, model_source = choice.alias, choice.source
    require_resolvable(model, agent, root, what=f"{task_id} ({model_source})")

    routing_decision = None
    if invoke is run_headless:
        from dkify.routing import project_decision
        from dkify.commands import strip_frontmatter
        from dkify.command_bodies import body as resolve_body
        body = strip_frontmatter(resolve_body(root, "dk-implement").text)[1]
        # The chosen lane is routed as the row's marker (as dkd's `_replace_marker` does),
        # so routing's candidate rules judge THAT lane; tasks.md is never rewritten.
        routing_decision = project_decision(root, "dk-implement", body,
                                            f"{feature} {task_id}", agent, model, budget_usd,
                                            row_marker=model or retry_marker)
        if routing_decision is not None:
            agent, model = routing_decision.selected.agent, routing_decision.selected.alias
            if model_source == "default":
                model_source = "routing"

    # Provider adapters supply their independently resolved reviewer while retaining
    # this engine's review, ownership and commit lifecycle. [NOLOG]
    if review_config is None:
        review_config = select_reviewer(root, agent, reviewer=reviewer,
                                       allow_self_review=allow_self_review, no_review=no_review)
    if review_config.unavailable:
        run = Run(run_id=run_id or make_run_id("dk-implement", agent), command="dk-implement",
                  kind="task", feature=feature, task_id=task_id, agent=agent,
                  parent_run_id=parent_run_id, started_at=utc_now(), ended_at=utc_now(),
                  outcome="reviewer_unavailable", error=review_config.unavailable)
        if run_context:
            apply_run_context(run, run_context)
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "reviewer_unavailable", detail=run.error)

    # G4: the agent decides deferral against ledger ground truth, not the task text.
    # A sibling the ledger shows done must not be re-cited as pending; the running task
    # excludes itself. Rides the `arguments` string — no adapter changes, no scratch file.
    summary = task_state_summary(gate_root or root, feature, exclude={task_id})
    arguments = f"{feature} {task_id}"
    if summary:
        arguments += f"\n\nTask state (ledger):\n{summary}"
    if prior_attempts:
        arguments += "\n\n" + prior_attempts.rstrip("\n")

    # DKOSPLAT-103: from here the task can leave things running; `implement_task` cleans
    # up after it on every exit. The gates and the teardown see where they run and for
    # which run, so what they start can be labelled and removed (`dk.run=$DK_RUN_ID`).
    task_env = {**gate_env, "DK_TASK_ID": task_id, "DK_FEATURE": feature,
                "DK_PRE_SHA": pre_sha or "", "DK_WORKTREE": str(root.resolve())}
    _after.arm(root=root, log_root=bookkeeping_root, task_id=task_id, env=task_env,
               teardown=teardown)
    completed = invoke(
        agent,
        "dk-implement",
        project_root=root,
        arguments=arguments,
        model=model,
        budget_usd=budget_usd,
        parent_run_id=parent_run_id,
        **({"finalize_export": False} if invoke is run_headless else {}),
        **({"run_id": run_id} if run_id else {}),
        **({"run_context": run_context} if run_context else {}),
        **({"routing_decision": routing_decision} if routing_decision is not None else {}),
    )
    run = completed.run
    task_env = {**task_env, "DK_RUN_ID": run.run_id}
    _after.started(run.run_id, task_env)
    # The commit the task started from: a lane's commit descends from it, which is what
    # lets `merged_commits` answer "is this lane on the target?" in one exact git call.
    if pre_sha:
        run.result = {**(run.result or {}), "base_sha": pre_sha}
    run.kind = "task"
    run.task_id = task_id
    run.feature = feature
    if escalation_attempt:
        run.escalation_attempt = escalation_attempt
    if model and not run.model_alias:
        # The alias this attempt was dispatched with; escalation reads its rung from here.
        run.model_alias = model
    run.model_source = model_source

    def conflict_outcome(extra: list[str] | None = None) -> TaskOutcome | None:
        # Pipeline-owned paths are not user work, so a change to one is never a conflict.
        conflicts = sorted(set(gitops.dirty_tracked_conflicts(
            root, pre_tracked, ignore=is_pipeline_path)) | set(extra or []))
        if not conflicts:
            return None
        run.outcome = "failed"
        run.commit_sha = None
        run.error = ("preexisting tracked work conflict: " + ", ".join(conflicts)
                     + " — all work preserved uncommitted; reconcile by hand before retry")
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "failed", detail=run.error)

    task_path = f".dk/specs/{feature}/tasks.md"
    # blockers.md is not guarded here: its append is idempotent and lands in
    # `bookkeeping_root`, so a dirty copy in this tree is never written over.
    pipeline_writes = []
    if run.outcome in ("done", "blocked", "deferred", "gate_unavailable", "reviewer_unavailable"):
        pipeline_writes.append(task_path)
    conflict = conflict_outcome([path for path in pipeline_writes if path in pre_tracked])
    if conflict:
        return conflict

    # G2 + #58: the agent's blockers are persisted for EVERY outcome, not only a deferred
    # one. A blocker the agent resolved itself no longer downgrades the task (D021), so
    # recording only on the deferred branch would silently drop exactly the notes the
    # `/dk-implement` skill asks agents to write and later tasks read for context.
    # `blockers.md` lives under a PIPELINE_PATHS prefix, so no scoped rollback erases it.
    reported_blockers = list(getattr(run, "blockers", []) or [])
    recorded_ids: list[str] = []
    if reported_blockers:
        record_blockers(bookkeeping_root, feature, reported_blockers, task_id, recorded_ids)

    if run.outcome in ("gate_unavailable", "reviewer_unavailable"):
        mark_pending(root, feature, task_id)
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, run.outcome, detail=run.error or run.outcome)

    if run.outcome not in ("done", "blocked", "deferred"):
        refused = _rollback(run.error or run.outcome, run)
        run.error = (run.error or run.outcome) + refused
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "failed", detail=run.error, cause=run.outcome)

    if run.outcome in ("blocked", "deferred"):
        mark_pending(root, feature, task_id)
        # G1 — the work-loss fix. The agent completed the CODE half of its task and then
        # reported deferred because the second half is externally gated (live verify,
        # webhook switchover). The old code rolled that half back — completed work that
        # was done, discarded, and in T019 redone in a later session by a different agent.
        #
        # A real diff (anything outside PIPELINE_PATHS) is COMMITTED: no tick, no gates.
        # Gates are meaningless against an open external blocker, and a tick would tell
        # the ledger the whole task landed. The commit carries the run id so the deferred
        # record and the preserved work stay linked. No real diff → no commit (FR-002).
        real = [rel for rel in task_changes() if not is_pipeline_path(rel)]
        sha = None
        if real:
            try:
                sha = gitops.commit(
                    root,
                    task_commit_message(root, task_id, description, run.run_id,
                                        suffix=" (deferred)"),
                    author=attribution.identity(root),
                    paths=real,
                )
            except gitops.GitError as exc:
                # #57.5: a commit failure must not become a silent no-record. The work
                # stays in the tree (visible and recoverable); the ledger gets a honest
                # row rather than nothing, and the task stays pending for the resume
                # substrate — no tick was written on this path, so nothing to un-tick.
                run.outcome = "failed"
                run.error = f"commit failed ({exc}) — work left uncommitted in the tree"
                ledger.save(run, export=finalize_export)
                return TaskOutcome(task_id, run.run_id, "failed", detail=run.error) 
        run.commit_sha = sha
        run.outcome = "deferred"

        # G2: persist the agent's blockers — the harness writes the file, idempotently,
        # so a scoped rollback of a LATER task cannot erase them (T006's note said
        # "recorded as B001" and the file was empty when the run finished).
        blockers = reported_blockers  # already persisted above, for every outcome
        if blockers:
            # The ids blockers.md holds for these notes, as `record_blockers` resolved
            # or allocated them — never a scoped id the file does not have.
            names_ids = any(_BLOCKER_ID_RE.search(str(b)) for b in blockers)
            refs = ", ".join(recorded_ids) if names_ids else ""
            run.error = f"deferred — {refs}" if refs else "; ".join(blockers)
        else:
            run.error = run.error or "external gate open — work deliberately not attempted"
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "deferred", commit_sha=sha, detail=run.error)

    # ---- done: G3 — reject an empty "done" BEFORE gates/tick/commit (FR-005/006/007).
    # A commit touching only tasks.md — no controller file — passed the old gates
    # vacuously (build/typecheck/lint/test do not fail when nothing was built). The
    # ledger then carried a false done. Rejection happens before any tick or commit so
    # nothing to undo exists (Q5).
    # Markers are read outside backtick spans, as dkd reads them: a code task that
    # merely quotes `[kind:docs]` must not skip the empty-diff check.
    is_docs = bool(_DOCS_RE.search(re.sub(r"`[^`]*`", "", description or "")))
    intent = task_intent(description or "")
    # #55 defect 2: `touched` must exclude files that were already untracked before the
    # run, or a single stray file in the tree makes `real` non-empty and G3 can never fire.
    touched = task_changes()
    real = [rel for rel in touched if not is_pipeline_path(rel)]
    evidence = bool((run.result or {}).get("artifacts")) or bool((run.result or {}).get("payload"))
    # #310: an empty `done` whose agent shows the row is ALREADY satisfied (a sibling task
    # built it) is not the #55 false done. It is judged like `[intent:verify]`: gates run,
    # and the reviewer gets the claim and its evidence and approves or rejects it. The
    # claim is explicit — `payload.already_satisfied` — never inferred from a payload that
    # merely exists; without it, an empty done is still rejected outright.
    claim = already_satisfied_claim(run.result)
    already_satisfied = intent == "change" and not is_docs and not real and claim is not None
    declared = declared_paths(description or "") if not is_docs else []
    # #435: the shared rule (dkd/declared_outputs.py). A change row is rejected only when
    # it touched NONE of its declared outputs (G3); a row that touched some lands on green
    # gates, and the outputs it left alone are recorded and shown as a warning.
    outputs = declared_rule()
    judged = intent == "change" and not already_satisfied
    missing = list(declared) if judged and outputs.rejects(declared, touched) else []
    untouched_declared = outputs.untouched(declared, touched) if judged and not missing else []
    unsafe_untracking = gitops.unignored_cached_deletions(root)
    if unsafe_untracking:
        reason = (
            "rejected: cached removal is not durable without a landed ignore rule: "
            + ", ".join(unsafe_untracking)
        )
        run.outcome = "rejected"
        run.error = reason + "; work retained for `dkify implement recover`"
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "rejected", detail=run.error)
    if already_satisfied and not review_config.enabled:
        # Nobody independent can judge the claim, and the agent's word alone is exactly
        # the empty done G3 exists to refuse.
        run.outcome = "rejected"
        run.error = (
            f"rejected: no changes outside pipeline files ({touched}); the agent reported the "
            "row already satisfied, but no reviewer is configured to confirm it — enable the "
            "reviewer, or mark the row [intent:verify]; work retained for "
            "`dkify implement recover`"
        )
        run.result = {**(run.result or {}), "already_satisfied": claim}
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "rejected", detail=run.error)
    if (intent == "change" and not is_docs and not real and not already_satisfied) or missing \
            or (intent == "verify" and not evidence):
        reason = (
            "rejected: verify task produced no evidence"
            if intent == "verify" and not evidence
            else f"rejected: no changes outside pipeline files ({touched})"
            if intent == "change" and not real
            else f"rejected: declared output(s) not touched: {', '.join(missing)}"
        )
        ignored = uncounted_edits()
        if ignored:
            reason += ("; pre-existing untracked file(s) changed but not counted as this "
                       "task's work (undeclared, outside a task worktree): " + ", ".join(ignored))
        run.outcome = "rejected"
        run.error = reason + "; work retained for `dkify implement recover`"
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "rejected", detail=run.error)

    # Gates were resolved by the #63 preflight above; the agent has run, so run them.
    # They get the task context too, so a gate can check one task (a semantic check, a
    # linter scoped to the task's diff) without reconstructing which task from git state.
    gate_env = task_env  # DK_TASK_ID, DK_FEATURE, DK_PRE_SHA, DK_RUN_ID, DK_WORKTREE
    # DKOSPLAT-101: every gate takes its workers from the machine's one gate budget. A
    # gate that cannot get a slot never ran: like exit 127 below, the tree is left as it
    # is and the row stays pending, rather than rolling back work nobody judged.
    from dkify.pipeline import gate_budget
    slots = gate_budget.Budget.for_project(root, project=bookkeeping_root.name,
                                           task=task_id, run=run.run_id)
    try:
        results = gates_mod.run_all(specs, root, env=gate_env, budget=slots) if specs else []
    except gate_budget.GateBudgetUnavailable as exc:
        run.gates = exc.results
        mark_pending(root, feature, task_id)
        run.outcome = "gate_unavailable"
        run.error = (f"{exc}; the gate never ran and the tree was left as-is; re-run once "
                     "the machine's other gates have finished")
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "gate_unavailable", gates=exc.results,
                           detail=run.error)
    run.gates = results
    if results and gates_mod.cancelled(results[-1]):
        # DKOSPLAT-102: a stop took the gate's process group down mid-run. Not a verdict:
        # nothing is rolled back or ticked, and the attempt reads as interrupted, which
        # also ends any escalation.
        mark_pending(root, feature, task_id)
        run.outcome = "interrupted"
        run.error = (f"{gates_mod.failure_reason(results[-1])}; its processes were stopped "
                     "and the tree was left as-is")
        ledger.save(run, export=finalize_export)
        return TaskOutcome(task_id, run.run_id, "failed", gates=results, detail=run.error,
                           cause="interrupted")
    conflict = conflict_outcome()
    if conflict:
        return conflict

    if specs and not gates_mod.passed(specs, results):
        failed = next((r for r in results if r.exit_code != 0), None)
        # #63 runtime half: a gate that exited 127 ("command not found") NEVER ran. The
        # tree holds unjudged work, not failed work — recording it as gate_failed would
        # roll back a task whose only crime was a missing tool. Leave the tree alone and
        # say what to repair. (The preflight above makes this a rare path — only a tool
        # that vanished between preflight and run, or a gate the preflight cannot see.)
        if failed is not None and failed.exit_code == gates_mod.EXIT_NOT_FOUND:
            mark_pending(root, feature, task_id)
            run.outcome = "gate_unavailable"
            run.error = (
                f"{failed.name}: command not found (exit {gates_mod.EXIT_NOT_FOUND}) — "
                f"the gate never ran and the tree was left as-is; re-run after "
                f"`{gates_mod.SETUP_RUNTIME_REMEDY}` or installing the missing tool"
            )
            ledger.save(run, export=finalize_export)
            return TaskOutcome(
                task_id, run.run_id, "gate_unavailable", gates=results,
                detail=run.error,
            )
        # ROLLBACK. This is the half `/dk-implement` never had: work that fails its gates
        # is removed, rather than left in the tree with a tick beside it in tasks.md.
        # Scoped so pre-existing untracked pipeline state (specs/graph/memory) survives —
        # the blanket `clean -fd` destroyed it in the feature-002 rollout (SEV-1).
        run.outcome = "gate_failed"
        # A timeout reads as one (#364), with the limit and how long it ran: `exit -1`
        # alone looked like a gate that could not run.
        reason = gates_mod.failure_reason(failed) if failed else "gates failed"
        run.error = reason + _rollback(reason, run)
        ledger.save(run, export=finalize_export)
        return TaskOutcome(
            task_id, run.run_id, "gate_failed", gates=results,
            detail=run.error,
        )

    if review_config.enabled:
        acceptance = acceptance_text(bookkeeping_root, feature, task_id, description)
        if already_satisfied:
            run.result = {**(run.result or {}), "already_satisfied": claim}
            acceptance += (
                "\n\nThe implementer changed nothing and reports this row is ALREADY "
                "satisfied by existing code. Approve only if the evidence below, checked "
                "against the repository, shows the row's behaviour exists; otherwise reject.\n"
                + claim
            )
        reviewed = review_task(root, review_config, feature=feature, task_id=task_id,
                               description=description, pre_sha=pre_sha, files=touched,
                               parent_run_id=run.run_id, invoke=review_invoke,
                               budget_usd=budget_usd, gates=results,
                               acceptance=acceptance)
        run.result = {**(run.result or {}), "reviewer": {
            "run_id": reviewed.run_id, "agent": reviewed.agent,
            "outcome": reviewed.status, "verdict": reviewed.verdict,
            # Why a review produced no verdict, and what the reviewer tried (fallback,
            # retry, raw reply path) — visible on the implement run itself.
            "cause": reviewed.cause, "detail": reviewed.detail, "trace": reviewed.trace,
        }}
        conflict = conflict_outcome()
        if conflict:
            return conflict
        if reviewed.status != "done":
            run.outcome = reviewed.status
            run.error = reviewed.detail
            mark_pending(root, feature, task_id)
            if reviewed.status == "reviewer_rejected":
                blockers = (reviewed.verdict or {}).get("blockers") or [reviewed.detail]
                record_blockers(bookkeeping_root, feature, blockers, task_id)
                run.blockers.extend(blockers)
                if on_rejected is not None and on_rejected(run):
                    # Another attempt follows: save this one to its ref and put the tree
                    # back, exactly as a gate failure does.
                    run.error += "; rejected work saved and rolled back for the next " \
                        "attempt" + _rollback(run.error, run)
                else:
                    run.error += "; rejected work retained for `dkify implement recover`"
            ledger.save(run, export=finalize_export)
            return TaskOutcome(task_id, run.run_id, reviewed.status, gates=results, detail=run.error)

    # Tick BEFORE committing so the checkbox rides in its own task's commit.
    # Committing first and ticking after meant task N's tick was swept into task
    # N+1's `git add .`, the last task's tick was never committed (dirty tree),
    # and a rollback of N un-ticked N-1 (issue #37).
    task_path = f".dk/specs/{feature}/tasks.md"
    conflict = conflict_outcome([task_path] if task_path in pre_tracked and tick else [])
    if conflict:
        return conflict
    if tick:
        mark_done(root, feature, task_id)
    sha = None
    if commit_on_green:
        try:
            sha = gitops.commit(
                root,
                task_commit_message(root, task_id, description, run.run_id),
                author=attribution.identity(root),
                paths=task_changes(),
            )
        except gitops.GitError as exc:
            # #57.5: the ORDER was mark_done → commit → ledger.save, so a GitError from
            # the commit left tasks.md ticked, NO ledger record, and the work uncommitted
            # — a task invisible to the resume substrate while visibly done to a human.
            # The tick is reverted, the record is written (failed, not nothing), and the
            # work stays in the tree for recovery. Resume re-runs the task, which is the
            # honest answer to "it was never committed".
            mark_pending(root, feature, task_id)
            run.outcome = "failed"
            run.error = f"commit failed ({exc}) — tick reverted; uncommitted work left in tree"
            ledger.save(run, export=finalize_export)
            return TaskOutcome(task_id, run.run_id, "failed", detail=run.error)
    run.commit_sha = sha
    # `tasks.md` now legitimately appears in files_touched (its tick is in this commit).
    run.files_touched = task_changes() or run.files_touched
    ignored = uncounted_edits()
    if ignored:
        run.result = {**(run.result or {}), "uncounted_preexisting_edits": ignored}
    if untouched_declared:
        run.result = {**(run.result or {}), "untouched_declared": untouched_declared}
    ledger.save(run, export=finalize_export)

    return TaskOutcome(task_id, run.run_id, "done", commit_sha=sha, gates=results,
                       detail=(outputs.warning(task_id, untouched_declared)
                               if untouched_declared else ""),
                       untouched_declared=untouched_declared)


def _import_worktree_run(ledger: Ledger, record: dict, *, source: str) -> None:
    """Commit a worktree record, then project it from SQLite without delivery replay."""
    ledger.import_payload(record, source=source)


def _mirror_attempt(root: Path, worktree: Path, record: dict) -> None:
    """Copy one superseded escalation attempt (and its reviewer children) from a task
    worktree's ledger into the main one, the way the final attempt is copied below."""
    record = {**record, "worktree": str(worktree)}
    ledger = Ledger(root)
    _import_worktree_run(ledger, record, source="implement-worktree")
    worker_ledger = Ledger(worktree)
    for child in worker_ledger.children(record["run_id"]):
        loaded = worker_ledger.load(child["run_id"])
        if loaded is not None:
            _import_worktree_run(ledger, loaded, source="implement-worktree-child")


def already_satisfied_claim(result: dict | None) -> str | None:
    """The agent's claim that a row is already satisfied, as text for the reviewer, or None.

    #310. Read from the result payload's `already_satisfied`: a non-empty string, a list of
    evidence lines, or an object such as `{"by": "T013", "evidence": ["uv run pytest
    tests/test_stats.py -k json: 3 passed", "grep -n -- --json src/stats.py: 42: ..."]}`.
    Anything else (absent, empty, a bare `true`) is no claim.
    """
    import json

    payload = (result or {}).get("payload") if isinstance(result, dict) else None
    value = payload.get("already_satisfied") if isinstance(payload, dict) else None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, list):
        lines = [str(v).strip() for v in value if str(v).strip()]
        return "\n".join(f"- {line}" for line in lines) or None
    if isinstance(value, dict) and any(v not in (None, "", [], {}) for v in value.values()):
        return json.dumps(value, indent=2, sort_keys=True, default=str)
    return None


def _declared_satisfied(declared: str, touched: list[str]) -> bool:
    """Did the run touch what the row said it would? The shared rule's `satisfied`.

    A declared DIRECTORY (`` `src/components/ui/` ``) is satisfied by any file beneath it:
    an exact-match check rejected stryker-apac's T047/T048/T049 forever, whatever they wrote.
    """
    return declared_rule().satisfied(declared, touched)

def _commit_blockers(root: Path, feature: str, task_id: str, run_id: str | None) -> None:
    """Commit `root`'s blockers.md after a task recorded blockers there."""
    memory_path = f".dk/specs/{feature}/memory/blockers.md"
    if not (root / memory_path).exists():
        return
    gitops.commit(
        root,
        # Say what this commit records. It used to read "record <f>/<T> done" — a blocker
        # line titled as the task landing, sitting right before a merge that could fail.
        f"dkify: record blockers for {feature}/{task_id}\n\n"
        f"Run-Id: {run_id}\n\n" + attribution.trailer(root),
        author=attribution.identity(root),
        paths=[memory_path],
    )


def implement_feature(
    project_root: Path,
    *,
    agent: str,
    feature: str,
    only: list[str] | None = None,
    model: str | None = None,
    budget_usd: float | None = None,
    stop_on_failure: bool = True,
    stage_scoped: bool = False,
    invoke: Callable | None = None,
    on_task: Callable[[str, str], None] | None = None,
    skipped: list[str] | None = None,
    reviewer: str | None = None,
    allow_self_review: bool = False,
    no_review: bool = False,
    run_context: dict | None = None,
    parent_run_id: str | None = None,
    rerun: list[str] | None = None,
    waiting: dict[str, list[tuple[str, str]]] | None = None,
    escalate_to: str | None = None,
    no_escalate: bool = False,
) -> tuple[str, list[TaskOutcome]]:
    """Every pending task in the feature, each through the gated cycle.

    `model` is `--force-model` (every task on that lane, pinned); `escalate_to` and
    `no_escalate` are `--escalate-to` / `--no-escalate` (#414, `pipeline/escalation.py`).

    `skipped` is an optional out-list: filled with the task ids the ledger says have
    already landed, so the CLI can print a resume count. Kept out of the return value
    so the `(parent_id, outcomes)` contract is unchanged for existing callers.

    `waiting` is another optional out-dict: the open rows not dispatched because a
    dependency they need will not land in a plain run (deferred, blocked), mapped to
    `(dependency, why)`. They are not attempted, not recorded and not failures.

    `rerun` names tasks the operator explicitly asked to re-attempt although their latest
    outcome is deferred or blocked (#256). The request is recorded on the batch and on
    each re-attempted task's record. It never re-opens a `done` task.
    """
    root = Path(project_root)
    from dkify.pipeline.refinement import require_refinement
    require_refinement(root, feature)
    ledger = Ledger(root)

    # #57.5 pre-flight: `git commit` with no author configured fails AFTER an agent ran
    # and AFTER tasks.md was ticked. Catch it here, before the first dispatch, with the
    # remedy in the error. Raised so the CLI prints it as a clean failure — this is not
    # a run, nothing is recorded.
    identity_problem = gitops.git_identity_ok(root)
    if identity_problem:
        raise gitops.GitError(identity_problem)

    from dkify.runtime.invoke import apply_run_context
    # A batch owns its run ID and kind; shared context contributes identity only.
    context = {key: value for key, value in (run_context or {}).items()
               if key in ("repository_id", "workspace_id", "agent_session_id", "source_revision")}

    def save_parent(run):
        if context:
            apply_run_context(run, context)
        ledger.save(run)

    parent_id = make_run_id("dk-implement", agent)
    parent_run = Run(
        run_id=parent_id, command="dk-implement", kind="command",
        parent_run_id=parent_run_id,
        agent=agent, feature=feature, model_alias=model,
        budget_usd=budget_usd, started_at=utc_now(),
    )
    save_parent(parent_run)

    # The planner reads `task_view`, the reading `status`, `next`, the conductor and the
    # wave planners share (#427 review): ticked, held, landed (deferred and blocked
    # included; `rerun` re-admits those) and out-of-stage rows are not dispatched, and
    # neither is a row waiting on a dependency a plain run will not land. A waiting row is
    # not attempted, gets no ledger row and is not a failure; it is reported to the
    # caller (`waiting`) and on the batch record. Filtered AFTER `only`/`stage`, so the
    # caller's list is honoured and then pruned (G5).
    view = task_view(root, feature, rerun=set(rerun or ()), stage_scoped=stage_scoped)
    wanted = set(only) if only else None
    tasks = [t for t in view.runnable if wanted is None or t[0] in wanted]
    landed_now = {tid: o for tid, o in view.landed.items() if wanted is None or tid in wanted}
    waiting_now = {tid: deps for tid, deps in view.waiting.items()
                   if wanted is None or tid in wanted}
    previous = latest_task_outcomes(root, feature)
    if skipped is not None:
        skipped.extend(landed_now)
    if waiting is not None:
        waiting.update(waiting_now)
    if waiting_now:
        parent_run.result["waiting"] = [
            {"task_id": tid, "waiting_on": [{"task_id": d, "outcome": why} for d, why in deps]}
            for tid, deps in waiting_now.items()]
        save_parent(parent_run)
    runnable_ids = {tid for tid, _ in tasks}
    requested: dict[str, dict] = {}
    for tid in rerun or ():
        if tid in runnable_ids and previous.get(tid) in HELD_OUTCOMES:
            requested[tid] = {"task_id": tid, "previous_outcome": previous[tid],
                              "actor": operator(), "at": utc_now().isoformat()}
    if requested:
        parent_run.result["rerun"] = list(requested.values())
        save_parent(parent_run)

    # #414: every lane this batch runs on must resolve for the agent — refused here, before
    # a checkpoint, a worktree or an agent, never discovered mid-batch.
    from dkify.pipeline.model_choice import ModelResolutionError, preflight
    try:
        preflight(root, feature=feature, task_ids=[tid for tid, _ in tasks], agent=agent,
                  force_model=model, escalate_to=escalate_to)
    except ModelResolutionError as exc:
        parent_run.ended_at, parent_run.outcome, parent_run.error = (
            utc_now(), "config_error", str(exc))
        save_parent(parent_run)
        raise
    # #424: `execution.worktree_setup` runs in each task's fresh worktree below. Read, and
    # refused if malformed, before a checkpoint or a worktree exists.
    from dkify.pipeline import worktree_setup
    try:
        setup = worktree_setup.settings(root)
    except RuntimeError as exc:
        parent_run.ended_at, parent_run.outcome, parent_run.error = (
            utc_now(), "config_error", str(exc))
        save_parent(parent_run)
        raise

    # Pipeline-owned planning artifacts are part of the target revision. Checkpoint
    # those before branching, but refuse unrelated user changes rather than stashing or
    # sweeping them into a task commit.
    dirty = gitops.changed_files(root, gitops.head_sha(root))
    user_dirty = [path for path in dirty if not is_pipeline_path(path)]
    if user_dirty:
        parent_run.ended_at = utc_now()
        parent_run.outcome = "conflict"
        parent_run.error = "pre-existing user changes: " + ", ".join(user_dirty)
        save_parent(parent_run)
        raise gitops.GitError(parent_run.error)
    if dirty:
        gitops.commit(
            root,
            f"dkify: checkpoint {feature} before implementation\n\n"
            f"Run-Id: {parent_id}\n\n" + attribution.trailer(root),
            author=attribution.identity(root),
            paths=dirty,
        )

    # #252/#335: a task whose declared dependencies (transitively) have not landed is not
    # launched: its worktree would be cut from a HEAD without their work. With or without
    # --keep-going, and for a task named with `--task` too — naming it is not evidence that
    # its dependency landed. "Landed" is a `done` in this batch; before it, a ticked row or
    # a latest ledger record of `done`. A deferral counts as landed for the task itself
    # (G5), not for what needs it. The task is skipped and the batch moves on.
    needs, ticked = declared_dependencies(root, feature)
    batch: dict[str, str] = {}

    def not_landed(dep: str) -> str | None:
        if dep in batch:
            return None if batch[dep] == "done" else batch[dep]
        if dep in ticked or previous.get(dep) == "done":
            return None
        return previous.get(dep) or "not landed"

    from dkify.pipeline.escalation import (
        escalation_settings,
        escalation_warnings,
        implement_task_escalating,
    )
    escalation = escalation_settings(root, escalate_to=escalate_to, no_escalate=no_escalate)
    for warning in escalation_warnings(root, escalation):
        import sys
        sys.stderr.write(f"dkify: {warning}\n")

    outcomes: list[TaskOutcome] = []
    try:
        for task_id, description in tasks:
            unmet = unmet_dependencies(task_id, needs, not_landed) if needs else []
            if unmet:
                skip = record_dependency_unmet(
                    root, feature, task_id, agent=agent, parent_run_id=parent_id,
                    unmet=unmet, run_context=context or None)
                outcome = TaskOutcome(task_id, skip.run_id, DEPENDENCY_UNMET,
                                      detail=skip.result["dependency_unmet"]["reason"],
                                      waiting_on=unmet)
                outcomes.append(outcome)
                batch[task_id] = outcome.status
                if on_task:
                    on_task(task_id, outcome.status)
                # A SKIP, not a failure (#427 review): nothing ran, so the run moves on to
                # the next runnable task with or without --keep-going. Stopping here left
                # an independent T003 unrun behind a deferred T001's dependent.
                continue
            if on_task:
                on_task(task_id, "start")
            task_context = context
            if context:
                from dkify.runtime.local_context import reserve_attempt
                task_context = {**context, "attempt": reserve_attempt(root, context["repository_id"], feature, task_id)}
            branch = f"dkify/task/{parent_id}-{task_id}"
            wt_path = root / ".dk" / "runs" / parent_id / "worktrees" / task_id
            # DKOSPLAT-102: on record BEFORE the worktree exists or anything is spawned.
            registration = register_attempt(root, parent_run_id=parent_id, agent=agent,
                                            feature=feature, task_id=task_id,
                                            worktree=wt_path, branch=branch)
            try:
                gitops.worktree_add(root, wt_path, branch, base=gitops.head_sha(root))
            except gitops.GitError as exc:
                settle_attempt(registration)  # no worktree was made: nothing to recover
                outcome = TaskOutcome(task_id, None, "failed", detail=str(exc))
                outcomes.append(outcome)
                batch[task_id] = outcome.cause or outcome.status
                if stop_on_failure:
                    break
                continue
            # #424: every task runs in a FRESH worktree, so the setup runs in each one,
            # before its agent. A failed setup is the task's environment failure.
            prepared = (worktree_setup.run_in_worktree(root, wt_path, setup, run_id=parent_id,
                                                       task_id=task_id)
                        if setup is not None else None)
            if prepared is not None and not prepared.ok:
                outcome = worktree_setup.record_failure(
                    root, prepared, agent=agent, feature=feature, task_id=task_id,
                    parent_run_id=parent_id, worktree=wt_path, branch=branch,
                    run_context=task_context or None)
                _commit_blockers(root, feature, task_id, outcome.run_id)
            else:
                # `execution.escalate`: with it on, a task that fails for a model reason
                # runs again in this same worktree, one rung up its kind's chain. Off, this
                # is the one `implement_task` call it always was.
                outcome = implement_task_escalating(
                    wt_path, agent=agent, feature=feature, task_id=task_id,
                    description=description, model=model, budget_usd=budget_usd,
                    parent_run_id=parent_id, invoke=invoke, gate_root=root,
                    reviewer=reviewer, allow_self_review=allow_self_review,
                    no_review=no_review, settings=escalation,
                    mirror=lambda record, wt=wt_path: _mirror_attempt(root, wt, record),
                    **({"run_context": task_context} if task_context else {}),
                )
            if outcome.run_id:
                worker_ledger = Ledger(wt_path)
                worker = worker_ledger.load(outcome.run_id)
                if worker is not None:
                    worker["worktree"] = str(wt_path)
                    worker["result"] = worker.get("result") or {}
                    # Merged, not replaced: the engine may already have recorded the
                    # attempt it saved before a rollback (#259).
                    worker["result"]["recovery"] = {
                        **(worker["result"].get("recovery") or {}),
                        "branch": branch, "worktree": str(wt_path),
                    }
                    if task_id in requested:
                        worker["result"]["rerun"] = requested[task_id]
                    _import_worktree_run(ledger, worker, source="implement-worktree")
                    # Reviewer and other task-scoped child dispatches are part of the
                    # same recovery history, not private debris in the retained tree.
                    for child_row in worker_ledger.index():
                        child = worker_ledger.load(child_row["run_id"])
                        if child and child.get("parent_run_id") == outcome.run_id:
                            _import_worktree_run(ledger, child, source="implement-worktree-child")
                    # `implement_task` (gate_root=root) wrote the worker's blockers to
                    # THIS tree's blockers.md, never the worktree's; the harness commits
                    # them here. Recording them again would duplicate every id-less note.
                    if worker.get("blockers"):
                        _commit_blockers(root, feature, task_id, outcome.run_id)
            if outcome.run_id and ledger.load(outcome.run_id) is not None:
                settle_attempt(registration)  # the attempt's own record names the worktree
            else:
                record_unrecorded(root, parent_id, reason="the attempt returned no record")
            if outcome.status == "done" and outcome.commit_sha:
                # #260: the merge commit is the project's, like every other commit
                # the engine makes — attributed author, trailer — not the local user's.
                ok, conflicts = gitops.merge(
                    root, branch,
                    f"dkify: merge {feature}/{task_id}\n\nRun-Id: {parent_id}\n\n"
                    + attribution.trailer(root),
                    identity=attribution.name_email(root),
                )
                if ok:
                    gitops.worktree_remove(root, wt_path, force=False)
                else:
                    gitops.merge_abort(root)
                    outcome.status = "conflict"
                    outcome.detail = (
                        f"merge conflicts: {', '.join(conflicts)}; retained {wt_path} on {branch}"
                    )
                    if outcome.run_id:
                        record = Ledger(root).load(outcome.run_id) or {}
                        record["outcome"] = "conflict"
                        record["error"] = outcome.detail
                        _import_worktree_run(ledger, record, source="implement-merge")
            elif not outcome.detail.endswith(str(wt_path)):
                outcome.detail = (outcome.detail + "; " if outcome.detail else "") + \
                    f"worktree retained: {wt_path} ({branch})"
            outcomes.append(outcome)
            # The agent's own outcome (model_error, timeout, …) when there is one: a
            # dependent's reason should say what actually happened, not a generic "failed".
            batch[task_id] = "done" if outcome.status == "done" else (outcome.cause or outcome.status)
            if on_task:
                on_task(task_id, outcome.status)
            if outcome.status != "done" and stop_on_failure:
                break
    except BaseException as exc:
        # DKOSPLAT-102: whatever stopped the batch, the task it stopped in gets a child
        # that names its worktree and branch.
        record_unrecorded(root, parent_id,
                          reason=f"{type(exc).__name__} before the attempt was recorded")
        if not isinstance(exc, KeyboardInterrupt):
            raise
        # G5: an interrupted batch is a real outcome, not a silent no_result. Finalize
        # the parent so a later `dkify auto status` reads "interrupted — re-run to
        # resume" instead of a row that looks like the batch never ran. Re-raise; the
        # CLI prints the resume line (FR-009/FR-010).
        parent_run.ended_at = utc_now()
        parent_run.outcome = "interrupted"
        save_parent(parent_run)
        raise

    # Parent outcome: `done` only if every task landed; `deferred` if every not-done
    # task was deliberately deferred (external gate); `blocked` if anything actually
    # failed or was rejected (an empty "done" is not done).
    parent_outcome = "done"
    if not all(o.status == "done" for o in outcomes):
        parent_outcome = (
            "deferred"
            if all(o.status in ("deferred", "done") for o in outcomes)
            else "blocked"
        )
    # A task the caller NAMED that is still waiting did not happen: the batch is not
    # `done`. The CLI refuses that case up front (exit 2); an engine caller gets the same
    # answer on the batch record (#427 re-review round 3). An unnamed waiting row is not a
    # failure — a plain run was never going to attempt it.
    named_waiting = {tid: deps for tid, deps in waiting_now.items() if only}
    if named_waiting:
        parent_outcome = "blocked"
        parent_run.error = "named task(s) waiting: " + "; ".join(
            f"{tid} needs " + ", ".join(f"{d} ({why})" for d, why in deps)
            for tid, deps in named_waiting.items())
    parent_run.ended_at = utc_now()
    parent_run.outcome = parent_outcome
    save_parent(parent_run)
    return parent_id, outcomes
