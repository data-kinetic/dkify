"""The execution half of an agent adapter: how to invoke a command headlessly.

WHY THIS EXISTS

Until v1.0 an adapter only knew how to *write* a command file. Nothing knew how to *run*
one. So every caller that needed an agent hardcoded a particular agent:

  * `dk-swarm` shells `claude -p --dangerously-skip-permissions --model sonnet` — and it
    does so from inside the GOOSE recipe too, so a goose user's swarm launches Claude.
  * Carbon's `speckit-runner` shells `goose run --recipe .goose/recipes/dk-<cmd>.yaml`.

Both are the same missing method, written twice, in two languages, in two repositories.

THREE FACTS THAT SHAPE THIS DESIGN, each verified against the installed binaries rather
than taken from documentation:

  1. `/dk-plan` does not resolve in most agents' headless mode. Claude and goose have
     slash/recipe surfaces; codex, gemini, qwen, cursor and opencode take a prompt and
     nothing else. So the unit of invocation is the BODY, which is why v1.0 ships the
     canonical body with a wheel/project-override resolver rather than only per-agent renders.

  2. Only claude has a budget flag (`--max-budget-usd`). goose has turn caps
     (`--max-turns`, `--max-tool-repetitions`, from `execution.goose`); the rest have
     neither. A budget therefore cannot be delegated — the harness owns the ceiling, and
     `Capabilities.budget_flag` records who can also enforce it in-process so that
     `doctor` can say plainly where a budget is advisory. A turn cap is not a budget: it
     is applied to every goose run whether or not `--budget` was given, and a budget
     stays advisory for goose.

  3. Stdout envelopes differ per vendor and per release (goose emitted none before 1.50's
     `--output-format json`). Any result protocol that parses stdout would be hostage to
     all of them. Hence the result FILE is primary and the envelope is telemetry — see
     `dkify.runtime.result`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class Tier(str, Enum):
    """How far an agent is certified for headless execution.

    Emitting for an agent is cheap; certifying a RUNTIME is not — each one needs a
    conformance run, a model-alias map, and a maintained answer to "what changed in their
    CLI this month". Tier is honest about which of those has been done, and `dk-swarm`
    and `dk-auto` consult it before betting a budget on an agent.

    A ⟶ certified: conformance passes and it is covered in CI.
    B ⟶ best effort: it works, conformance is advisory, breakage is expected to surface
        from use rather than from the suite.
    C ⟶ emit only: artifacts are written, headless execution is not claimed.
    """

    A = "A"
    B = "B"
    C = "C"


@dataclass(frozen=True)
class Capabilities:
    """What an agent's CLI can actually do, as opposed to what would be convenient.

    Every field is a fact about a shipped binary. `supports()` reads these to refuse an
    invocation the agent cannot honour, instead of dropping the constraint silently —
    which is what `dk-swarm` does today when it writes `--max-budget-usd 10` into a goose
    recipe that has no such flag.
    """

    tier: Tier
    #: Can run a prompt to completion without a TTY.
    headless: bool = False
    #: Emits parseable JSON/JSONL on stdout (`--output-format json`, `--json`).
    structured_stdout: bool = False
    #: Has a native "write your final message to this file" flag. Only codex does
    #: (`-o/--output-last-message`); everyone else is told the path in-prompt.
    result_file_native: bool = False
    #: Accepts a JSON Schema constraining the final response. Only codex
    #: (`--output-schema`). Elsewhere the schema goes in the prompt and the harness
    #: validates what comes back.
    output_schema: bool = False
    #: Has its own `--worktree`. Otherwise the harness makes one.
    worktree_native: bool = False
    session_resume: bool = False
    #: Enforces a dollar ceiling itself. Claude alone.
    budget_flag: bool = False
    #: Caps turns or tool repetitions — a weaker but real runaway guard. An agent that
    #: declares it must pass the cap on every headless run (goose: `execution.goose`);
    #: `tests/test_agent_runtime.py` holds every declaring agent to that.
    turn_cap: bool = False
    hooks: bool = False
    mcp: bool = True
    #: Can load the pinned context-mode MCP server and its hooks into a headless run
    #: (FR-023). Claude alone; `supports()` refuses a Context Mode spec elsewhere.
    context_mode: bool = False

    @property
    def certified(self) -> bool:
        return self.tier is Tier.A


@dataclass(frozen=True)
class WorktreeSpec:
    name: str
    #: Set when the agent makes the worktree itself; otherwise the harness has already
    #: created `path` and the adapter just needs to run in it.
    path: Path | None = None
    base: str | None = None


@dataclass(frozen=True)
class InvocationSpec:
    """One headless run of one command, described without reference to any agent."""

    command: str
    body: str
    run_id: str
    #: Where the agent is told to write its structured result. ALWAYS set — this is the
    #: only channel that works for every supported target, goose included.
    result_path: Path
    arguments: str = ""
    cwd: Path | None = None
    #: A dkify alias (see `.dk/models.yaml`), never a provider's model id. The adapter
    #: resolves it, because the same alias is a different string for every agent.
    model: str | None = None
    budget_usd: float | None = None
    #: Wall clock and idle limit, in seconds (#373). `0` disables either. An idle limit
    #: of None is the default policy: armed only for an agent with a live signal.
    timeout_s: int = 1800
    idle_timeout_s: int | None = None
    worktree: WorktreeSpec | None = None
    resume_token: str | None = None
    #: A JSON Schema for the `payload` field of the result. Passed natively where the
    #: agent supports it, in-prompt where it does not.
    result_schema: dict | None = None
    #: Skip confirmation prompts. Headless runs are non-interactive by definition, so
    #: this is normally true; it is a field rather than an assumption so a caller can
    #: run an agent in a sandboxed mode deliberately.
    autonomous: bool = True
    #: Root managed run for cross-process metered reservations. [NOLOG]
    budget_scope: str | None = None
    #: Use the supplied resolved body, including wheel bodies, instead of an installed recipe.
    body_override: bool = False
    #: Run with Context Mode loaded. The RESOLVED decision — `build()` turns config, the
    #: caller's request and a dispatched execution into this bool; it is never `None`.
    context_mode: bool = False


@dataclass(frozen=True)
class ArgvSpec:
    """A command line, ready to run. Returned rather than executed so that the argv is
    testable, loggable, and printable by `--dry-run` without spending anything."""

    argv: list[str]
    cwd: Path | None = None
    env: dict[str, str] = field(default_factory=dict)
    #: Content for the process's stdin, where the body is passed that way rather than as
    #: an argument. codex reads its prompt from stdin when given `-`, which avoids the
    #: argv length limit a 12KB command body would otherwise hit.
    stdin: str | None = None
    #: Files the adapter needs on disk before the run (goose needs a provider config).
    prewrite: dict[str, str] = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Envelope:
    """What an agent's own output says about the run. Telemetry, not the result.

    Envelope shapes differ across five vendors and change between releases, so nothing
    load-bearing is read from here — the result comes from `result.json`. What this is
    for is cost, tokens and session ids, which the ledger wants and which no result file
    would know.
    """

    ok: bool
    exit_code: int
    session_id: str | None = None
    #: Every model the agent says it used, the one that carried the run first. Claude Code
    #: runs side tasks on a small model, so one run can name several (DKOSPLAT-85).
    models: tuple[str, ...] = ()
    duration_ms: int | None = None
    prompt_tokens: int | None = None
    #: Excludes `thinking_tokens` whenever those are known: the ledger's buckets are
    #: disjoint (see `TokenUsage`). `None` thinking means the split is unknown.
    completion_tokens: int | None = None
    thinking_tokens: int | None = None
    #: Input served from, and written to, the prompt cache. Disjoint from `prompt_tokens`,
    #: which is the uncached input only. `None` is unknown, never 0 (FR-001, FR-003).
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    #: Which part of the envelope the counts came from: `"modelUsage"` (summed over every
    #: model) or `"usage"` (the main-model summary). `None` for an adapter that reads
    #: neither (FR-002).
    usage_source: str | None = None
    total_cost_usd: float | None = None
    turns: int | None = None
    #: Set when the envelope could not be parsed at all. Not an error by itself: an agent
    #: with no structured stdout is expected to land here.
    note: str = ""

    @property
    def model_id(self) -> str | None:
        """The model that ran, or None when the agent did not say."""
        return self.models[0] if self.models else None


class UnsupportedInvocation(RuntimeError):
    """The agent cannot honour some part of this spec.

    Raised rather than silently dropping the constraint. A budget that is quietly ignored
    is worse than one that is refused, because the caller believes it has a ceiling.
    """


@dataclass(frozen=True)
class ToolCall:
    """One tool call a run made: its name, and the files it read. Nothing else. [PRIVY]

    `read` is the path a call to the agent's read tool named, `None` for every other
    call. A read that failed still counts: 2 of 618 real Claude reads did, which is not
    worth a second pass over the tool results. `span` is the part of that file it asked
    for, as `(first, last)` lines, 1-based and inclusive (`last` None runs to the end, a
    negative `first` counts from the end), and `None` for all of it. One convention for
    every agent and the shell, so `Read(offset=10, limit=11)` and `sed -n '10,20p'` are
    the same read. That is enough to count files and re-reads (CTXBG, REREAD) and no
    more: inputs, outputs and messages are parsed on the way past and never kept. [NOLOG]

    `shell` marks a shell command. `shell_reads` holds the files it plainly read, with
    their ranges, and `shell_partial` the files it read through a filter that keeps no
    nameable range (`cat f | grep x`). `classified` says the parser accounted for the
    whole command (`dkify.agents.shell_reads`). An unclassified one may have read files
    nobody counted, which is what keeps a score a lower bound.
    """

    name: str
    read: str | None = None
    span: tuple[int, int | None] | None = None
    shell: bool = False
    shell_reads: tuple[tuple[str, tuple[int, int | None] | None], ...] = ()
    shell_partial: tuple[str, ...] = ()
    classified: bool = False


@dataclass(frozen=True)
class ToolLog:
    """The tool calls one run made, and which record of the agent's they came from."""

    source: str
    calls: tuple[ToolCall, ...] = ()


def files_read(log: ToolLog) -> frozenset[str]:
    """The distinct files a log's calls read, spans dropped: every read-tool path, every
    plain shell read and every filtered one (`cat f | grep x`).

    The one "files read" set. CTXBG counts it (`score_run`) and the compaction reader
    intersects it across a boundary, so the two cannot disagree on what a read is. [NODUP]
    """
    paths = {call.read for call in log.calls if call.read}
    paths.update(path for call in log.calls for path, _span in call.shell_reads)
    paths.update(path for call in log.calls for path in call.shell_partial)
    return frozenset(paths)


class Unmeasured(LookupError):
    """There is no record of this run's tool calls, and the message says why.

    Raised instead of returning no calls, because no calls reads as "read nothing" and
    turns a missing measurement into a perfect score (DKOSPLAT-87). [LOUD]
    """


def line_span(first, last) -> tuple[int, int | None] | None:
    """A read's range as 1-based inclusive lines, from integers only: a range is not
    content. A missing `first` is line 1, and the whole file is None."""
    first = first if type(first) is int and first >= 1 else None
    last = last if type(last) is int and last >= 1 else None
    if first is None and last is None:
        return None
    span = (first or 1, last)
    return None if span == (1, None) else span


def offset_span(offset, limit) -> tuple[int, int | None] | None:
    """Claude's `Read(offset, limit)` as lines: line `offset` and the `limit` after it."""
    first = offset if type(offset) is int and offset >= 1 else 1
    count = limit if type(limit) is int and limit >= 1 else None
    return line_span(first, None if count is None else first + count - 1)
