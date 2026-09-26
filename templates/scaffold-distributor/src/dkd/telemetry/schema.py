"""Dataclasses for telemetry records (Run, GateResult, ReviewerVerdict, BenchCell).

Mirror of contracts/run-record-schema.json and contracts/reviewer-verdict-schema.json.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

Outcome = Literal[
    "done",
    "gate_failed",
    "reviewer_rejected",
    "budget_halt",
    "turn_halt",  # ran out of turns — NOT the same as budget_halt (money); mirrors
                  # dkify.ledger.schema.Outcome
    "timeout",
    "reviewer_unavailable",
    "model_error",
    "sandbox_violation",
    "conflict",
    "stuck_loop",  # 003: streak detector fired before max_turns
]


@dataclass(frozen=True)
class ModelRef:
    alias: str
    id: str
    provider: str


@dataclass
class ToolCallRecord:
    name: str
    ms: int
    ok: bool


@dataclass
class TokenUsage:
    """Token counts in DISJOINT buckets: `completion` excludes `thinking`
    (`agent.streaming._usage_from` subtracts nested reasoning out), so the whole is
    `prompt + completion + thinking`.

    `total` left at 0 is filled in from the buckets. A caller that built this from parts
    (the executor's telemetry record did, from the ledger's prompt/completion/thinking)
    used to write `total: 0` beside a six-figure prompt count. A non-zero `total` — the
    provider's own `total_tokens` — is kept as given.
    """

    prompt: int = 0
    completion: int = 0
    thinking: int = 0
    total: int = 0

    def __post_init__(self) -> None:
        if not self.total:
            self.total = self.prompt + self.completion + self.thinking


@dataclass
class GateResult:
    name: str
    command: str
    exit_code: int
    elapsed_ms: int
    stdout_tail: str = ""
    stderr_tail: str = ""


@dataclass
class ReviewerVerdict:
    model: str
    score: int
    approved: bool
    blockers: list[str] = field(default_factory=list)
    nits: list[str] = field(default_factory=list)
    raw_response_id: str | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.score <= 5:
            raise ValueError(f"score must be 1..5, got {self.score}")
        if self.approved and (self.blockers or self.score <= 2):
            raise ValueError("approved=True requires no blockers and score>=3")


@dataclass
class Run:
    run_id: str
    task_id: str
    feature: str
    model: ModelRef
    started_at: datetime
    ended_at: datetime
    turns: int
    tool_calls: list[ToolCallRecord]
    tokens: TokenUsage
    files_touched: list[str]
    gates: list[GateResult]
    outcome: Outcome
    cost_estimate_usd: float | None = None
    cost_is_stale: bool = False
    reviewer: ReviewerVerdict | None = None
    commit_sha: str | None = None
    # 002-allocator: escalation linkage. Defaults keep 001 records valid.
    escalation_attempt: int = 0  # 0 = first/only attempt; 1+ = retry
    superseded_by: str | None = None  # run_id of the next attempt, if any
    task_kind: str | None = None
    # Why the run failed, as `dkd.errors.describe_error` renders it. None on success.
    error: str | None = None
    # #435: declared outputs a `done` row left unchanged (it touched at least one). The
    # engine records the same list on its run as `untouched_declared`.
    untouched_declared: list[str] = field(default_factory=list)

    def to_json_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["started_at"] = self.started_at.isoformat()
        d["ended_at"] = self.ended_at.isoformat()
        return d


@dataclass
class BenchCell:
    case_id: str
    model_alias: str
    outcome: Literal["pass", "partial", "fail", "error", "unrunnable"]
    latency_s: float
    tokens: TokenUsage
    transcript_path: str
    worktree_path: str
    cost_estimate_usd: float | None = None


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


def make_run_id(task_id: str, alias: str, *, when: datetime | None = None) -> str:
    """Build a slash-safe run_id like '2026-04-29T20-00-11Z-T012-7f3a2c1b'.

    Encodes the alias as a short SHA-256 hash so [NOMDL] holds even when the
    run_id appears in commit messages / filenames. The full alias still lives
    in the `model` field of the run record.
    """
    import hashlib

    ts = (when or utc_now()).strftime("%Y-%m-%dT%H-%M-%SZ")
    alias_hash = hashlib.sha256(alias.encode("utf-8")).hexdigest()[:8]
    return f"{ts}-{task_id}-{alias_hash}"


# --- 003-cheap-success additions ---


@dataclass(frozen=True)
class PriorAttemptSummary:
    """Distilled feedback from one prior escalation attempt, passed forward
    so the next attempt's user prompt can include 'What went wrong'.

    `blockers` carries the reviewer's blocker list when the attempt was
    `reviewer_rejected`; otherwise empty.
    `top_error_pattern` is the most-frequent canonical signature from the
    stuck-loop or model_error path; None when not applicable.
    """

    attempt_index: int  # 1-indexed; chronological
    alias: str
    outcome: Outcome
    blockers: tuple[str, ...] = ()
    top_error_pattern: str | None = None
    #: What the attempt changed (a unified diff against the task's starting revision),
    #: captured before the tree was reset for the next attempt. None when unknown.
    diff: str | None = None
    #: True when the tree was really reset to the task's pre-state after this attempt,
    #: False when the reset was refused (the work is still in the tree), None if unknown.
    tree_reset: bool | None = None
    reset_note: str | None = None
    #: Where the attempt's work was kept (`refs/dkd/attempts/<run_id>`), if it was.
    snapshot_ref: str | None = None
    #: Pre-existing files the in-place reset left alone although they changed.
    unreverted: tuple[str, ...] = ()
