"""`dk.run.v1` — what one invocation records.

Lifted from the distributor's `Run` dataclass and widened, rather than reinvented. The
fields that were already there earned their place; the ones added here are what the rest
of the harness needs and the distributor did not.
"""

from __future__ import annotations

import hashlib
from uuid import uuid4
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Literal

SCHEMA = "dk.run.v1"

#: What kind of thing this run IS. A flat directory of runs cannot answer "which worker
#: belonged to which wave", which is the question `dk-swarm --resume` has to answer.
RunKind = Literal["command", "phase", "task", "wave", "worker"]

Outcome = Literal[
    "done",
    "done_with_findings",
    "failed",            # historical invocation/provider failure; distinct from blocked or no_result
    "blocked",
    "deferred",          # deliberately stopped on an external gate; work may be half-done
    "interrupted",       # the batch was stopped between tasks (KeyboardInterrupt)
    "discarded",         # the operator discarded the task's retained work (`implement
                         # recover --discard`); not landed, so the task is pending again
                         # (#256). Not in run_sync.WIRE_OUTCOMES: projected onto "cancelled".
    "dependency_unmet",  # `implement run --keep-going` did not launch the task: a declared
                         # dependency had not landed (#252). Not landed and not a failure, so
                         # the next run dispatches it. Projected onto "cancelled" on the wire.
    "rejected",          # "done" with no real implementation — refused before tick/commit
    "gate_failed",
    "gate_unavailable",  # a gate could NOT run (exit 127 / missing tool) — an environment
                         # fault, never a code fault; work is left in the tree (#63)
    "reviewer_rejected",
    "reviewer_unavailable",
    "budget_halt",       # money — see the note on turn_halt
    "turn_halt",         # ran out of turns, which is NOT the same thing
    "timeout",
    "model_error",
    "sandbox_violation",
    "conflict",
    "stuck_loop",
    "no_result",
    "cancelled",
    "config_error",       # Minor 8 (DK-OS PR 3): missing/unset API key — no model on the
                           # chain will authenticate any better. Not in run_sync.WIRE_OUTCOMES
                           # (frozen); project_sync_run projects it onto "failed" instead.
    "auth_error",          # HTTP 401/402/403 — the credential itself was rejected. Same
                           # wire projection as config_error; see project_sync_run.
]


@dataclass
class TokenUsage:
    prompt: int | None = None
    completion: int | None = None
    thinking: int | None = None

    @property
    def total(self) -> int | None:
        values = (self.prompt, self.completion, self.thinking)
        return sum(values) if all(value is not None for value in values) else None


@dataclass
class GateResult:
    name: str
    command: str
    exit_code: int
    elapsed_ms: int = 0
    stdout_tail: str = ""
    stderr_tail: str = ""

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass
class Run:
    """One invocation, start to finish."""

    run_id: str
    command: str
    kind: RunKind = "command"
    #: The run that spawned this one. `None` for a root. This single field is what turns
    #: the runs directory into an execution tree.
    parent_run_id: str | None = None

    agent: str | None = None
    model_alias: str | None = None
    #: Why `model_alias` (#414): override | escalation | marker | routing | default.
    model_source: str | None = None
    model_id: str | None = None
    feature: str | None = None
    task_id: str | None = None
    repository_id: str | None = None
    workspace_id: str | None = None
    agent_session_id: str | None = None
    source_revision: str | None = None
    attempt: int = 1
    revision: int = 1

    started_at: datetime | None = None
    ended_at: datetime | None = None
    outcome: Outcome = "no_result"

    tokens: TokenUsage = field(default_factory=TokenUsage)
    turns: int | None = None
    cost_estimate_usd: float | None = None
    cost_actual_usd: float | None = None
    #: True when the price table used to compute an estimate is older than the staleness
    #: window. The distributor declared this field and never populated it, so every cost
    #: figure read as authoritative whether or not the prices behind it were.
    cost_is_stale: bool = False

    files_touched: list[str] = field(default_factory=list)
    gates: list[GateResult] = field(default_factory=list)
    commit_sha: str | None = None
    #: Human-readable blocker ids/notes (B001, …). Copied from the agent's result at the
    #: end of `run_headless`; the harness persists them to `memory/blockers.md` for a
    #: deferred/blocked outcome (G2). Empty for anything that was not deliberately blocked.
    blockers: list[str] = field(default_factory=list)

    #: Which of the four result channels answered — file | sentinel | artifacts | none.
    #: Recorded so a silent degradation to the sentinel shows up rather than passing for
    #: a clean run.
    result_channel: str = "none"
    result: dict = field(default_factory=dict)

    worktree: str | None = None
    session_token: str | None = None
    budget_usd: float | None = None
    escalation_attempt: int = 0
    superseded_by: str | None = None
    error: str | None = None

    #: True when this record describes a run that PLANNED but did not EXECUTE (dk-auto
    #: --dry-run). The record stays — it is the audit signal — but nothing claiming to
    #: have happened actually did: children are absent and `_completed()` must not treat
    #: the parent's all-skipped phases as real completions (#44).
    dry_run: bool = False

    @property
    def duration_s(self) -> float | None:
        if self.started_at is None or self.ended_at is None:
            return None
        return (self.ended_at - self.started_at).total_seconds()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["schema"] = SCHEMA
        for key in ("started_at", "ended_at"):
            if d[key] is not None:
                d[key] = d[key].isoformat()
        return d


def utc_now() -> datetime:
    return datetime.now(UTC)


def make_run_id(command: str, agent: str = "", *, when: datetime | None = None) -> str:
    """A globally unique, sortable id that names no model.

    The agent is hashed rather than spelled out. `[NOMDL]` forbids model and vendor names
    in git-tracked artifacts, and a run id ends up in commit messages and filenames — so
    the id stays safe to write down while the ledger record itself keeps the real values,
    where they are needed for cost and leaderboards and are not committed.

    THE SUFFIX IS RANDOM, NOT DERIVED. An earlier version was `timestamp + command +
    sha256(agent)[:8]`, which is stable given the same inputs — and the inputs ARE the
    same for a parent run and its own child: `dkify implement` opens a `dk-implement`
    parent and then invokes `dk-implement` for the first task, same agent, same second.
    The two ids were identical, so the child overwrote the parent in the ledger and the
    parent's closing write overwrote the child. Four swarm workers dispatched in one
    second collided the same way. The timestamp still sorts; uniqueness is now actual.
    """
    moment = when or utc_now()
    stamp = moment.strftime("%Y-%m-%dT%H-%M-%SZ")
    agent_hash = hashlib.sha256(agent.encode()).hexdigest()[:6] if agent else "000000"
    safe = command.replace("/", "-").replace(" ", "-")
    return f"{stamp}-{safe}-{agent_hash}{uuid4().hex[:6]}"


#: Local outcomes that exist only in this ledger, and the frozen `dk.run.v1` wire value
#: each is projected onto. The Carbon-certified wire enum (`run_sync.WIRE_OUTCOMES`) never
#: grows; a newer local verdict is sent as the wire value that already means the same
#: thing. EVERY export path — fleet sync and telemetry alike — projects through
#: `wire_outcome`, so neither can send a value a certified sink would reject.
_LOCAL_TO_WIRE = {
    "done_with_findings": "done",
    "config_error": "failed",      # Minor 8: finer-grained local cause of a failure
    "auth_error": "failed",
    "discarded": "cancelled",      # #256: stopped on purpose, nothing landed
    "dependency_unmet": "cancelled",  # #252: not launched, nothing landed
}


def wire_outcome(outcome: str | None) -> str | None:
    """`outcome` as the frozen v1 wire enum spells it (unchanged if already a wire value)."""
    return _LOCAL_TO_WIRE.get(outcome, outcome) if outcome is not None else None
