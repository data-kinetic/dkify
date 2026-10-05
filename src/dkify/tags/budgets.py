"""Efficiency budgets — constraints on what the harness spends, not on how code looks.

Every principle tag constrains the CODE. Nothing constrained dkify's own spending, and
the gap showed: `policy.budget_usd_per_run` was loaded, printed by `--estimate`, and
never checked at runtime; `dk-swarm`'s "max 2 workers per wave" was a sentence inside a
prompt; `[model:x]` markers could route a docs task to a premium model with nothing to
say otherwise.

WHAT ENFORCES WHAT — stated per budget, because claiming enforcement you do not have is
the exact mistake the old `Enforcement` column made.

  SPEND   WARN.   Measured before each run; breaches printed to stderr as usage
          guidance, never a hard stop. Hard refusal is impossible across the seven
          CLIs (only claude accepts a budget flag) — so we surface the number and
          let the leaderboard carry the truth.
  MDLFL   HARD.   Clamped in model resolution; a marker that breaks the ceiling errors.
  PARLL   HARD.   Read by the swarm's wave sizing.
  CTXBG   SCORED. Measured after the fact (`score_run`, `dkify tag score <run>`) from
          the agent's own record of its tool calls: Claude Code's session log, dkd's
          transcript, and the plain reads in their shell commands. No hook enforces it. An agent with no such record (codex,
          goose) and an interactive run are reported UNMEASURED, never as 0.
  REREAD  SCORED. Same source, same rule.

You cannot hard-block a model mid-turn from a config file. Pretending otherwise would
repeat the mistake; measuring it after the run, and saying when there was nothing to
measure, is what is actually available.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from dkify.tags.model import Budget, TagFile

#: `.dk/models.yaml` tier names, cheapest first.
#: Re-exported from the registry, which declares it for `models.yaml`'s `tier`
#: field. One vocabulary, one place; see the note at its definition.
from dkify.config.registry import TIER_ORDER  # noqa: E402


class BudgetExceeded(RuntimeError):
    """A hard budget refused the spend. Raised, never warned about and continued."""


@dataclass
class Spend:
    usd: float = 0.0
    runs: int = 0


def spend_so_far(project_root: Path, *, feature: str | None = None, since_days: int | None = None) -> Spend:
    """Accumulated cost from the ledger.

    This is the number `policy.budget_usd_per_run` was compared against — except that
    nothing ever computed it, so the comparison never happened.
    """
    from datetime import UTC, datetime, timedelta

    from dkify.ledger import Ledger

    ledger = Ledger(project_root)
    cutoff = None
    if since_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=since_days)

    total = Spend()
    for row in ledger.index():
        record = ledger.load(row["run_id"])
        if record is None:
            continue
        if feature and record.get("feature") != feature:
            continue
        if cutoff is not None:
            stamp = record.get("ended_at") or record.get("started_at")
            try:
                if stamp and datetime.fromisoformat(stamp) < cutoff:
                    continue
            except ValueError:
                pass
        cost = record.get("cost_actual_usd") or record.get("cost_estimate_usd") or 0.0
        total.usd += float(cost)
        total.runs += 1
    return total


def check_spend(
    project_root: Path,
    tagfile: TagFile,
    *,
    estimate_usd: float = 0.0,
    feature: str | None = None,
    command: str | None = None,
) -> None:
    """Report a spend that breaks a ceiling. WARNING-only.

    Intentionally does NOT raise. Budget limits are usage guidance: a ceiling
    that hard-stops a model mid-run gives the runner nothing actionable (and for
    goose/Carbon, only claude even accepts a budget flag — budget cannot be
    delegated). So we measure spend, surface the number and the breach to
    stderr, and let the caller proceed. The leaderboard/cost columns carry the
    real figure regardless."""
    budget = tagfile.budget("SPEND", command=command)
    if budget is None or not budget.active or budget.enforcement != "hard":
        return
    limits = budget.limits or {}

    per_run = limits.get("usd_per_run")
    if per_run is not None and estimate_usd > float(per_run):
        warn_spend(
            f"[SPEND] this run estimated at ${estimate_usd:.2f} exceeds the "
            f"${float(per_run):.2f} per-run ceiling in {'.dk/tags.yaml'} (warning only)"
        )

    per_feature = limits.get("usd_per_feature")
    if per_feature is not None and feature:
        used = spend_so_far(project_root, feature=feature).usd
        if used + estimate_usd > float(per_feature):
            warn_spend(
                f"[SPEND] {feature} has used ${used:.2f}; this run would exceed the "
                f"${float(per_feature):.2f} per-feature ceiling (warning only)"
            )

    per_day = limits.get("usd_per_day")
    if per_day is not None:
        used = spend_so_far(project_root, since_days=1).usd
        if used + estimate_usd > float(per_day):
            warn_spend(
                f"[SPEND] ${used:.2f} spent in the last day; this run would exceed the "
                f"${float(per_day):.2f} daily ceiling (warning only)"
            )


def warn_spend(message: str) -> None:
    """Emit a usage warning to stderr without stopping the run."""
    import sys
    print(f"DKIFY BUDGET WARNING: {message}", file=sys.stderr)


def clamp_model(tagfile: TagFile, kind: str, alias: str, tier: str | None,
                *, command: str | None = None) -> str:
    """Refuse an alias whose tier breaks the floor or ceiling for this task kind. HARD.

    A `[model:x]` marker that breaks the ceiling is an ERROR, not a silent override. The
    marker exists so a human can make a deliberate choice; letting it quietly exceed a
    stated ceiling makes the ceiling meaningless.
    """
    budget = tagfile.budget("MDLFL", command=command)
    if budget is None or not budget.active or tier is None:
        return alias
    rule = (budget.routing or {}).get(kind)
    if not rule:
        return alias

    position = TIER_ORDER.index(tier) if tier in TIER_ORDER else None
    if position is None:
        return alias

    ceiling = rule.get("max_tier")
    if ceiling in TIER_ORDER and position > TIER_ORDER.index(ceiling):
        raise BudgetExceeded(
            f"[MDLFL] {alias!r} is tier {tier}; {kind} tasks are capped at {ceiling}"
        )
    floor = rule.get("min_tier")
    if floor in TIER_ORDER and position < TIER_ORDER.index(floor):
        raise BudgetExceeded(
            f"[MDLFL] {alias!r} is tier {tier}; {kind} tasks require at least {floor}"
        )
    return alias


def max_workers(tagfile: TagFile, requested: int, *, command: str | None = None) -> int:
    """The parallelism ceiling. HARD.

    `dk-swarm` used to carry "Max 2 workers per wave" as a sentence inside a prompt —
    unreadable by anything, unchangeable without editing the command body.
    """
    budget = tagfile.budget("PARLL", command=command)
    if budget is None or not budget.active:
        return requested
    cap = (budget.limits or {}).get("max_workers")
    return min(requested, int(cap)) if cap else requested


@dataclass
class EfficiencyScore:
    """What a finished run read, or why nobody can say.

    Every count is `None` when `unmeasured` is set. A 0 is a measurement, so it must
    never stand in for a missing one: that is how CTXBG and REREAD scored every run 0
    while measuring nothing (DKOSPLAT-87). [LOUD]
    """

    #: Reads of a file and range already read earlier in the run (REREAD).
    duplicate_reads: int | None = None
    #: Distinct files read (CTXBG).
    files_read: int | None = None
    tool_calls: int | None = None
    #: Shell commands among `tool_calls`.
    shell_calls: int | None = None
    #: Reads found in those commands (`cat`, `head`, `tail`, `nl`, `sed -n`), already
    #: included in `files_read` and `duplicate_reads`.
    shell_reads: int | None = None
    #: Shell commands the parser could not account for (`npm test`, `git diff`, a
    #: heredoc). Any file one of them read is not counted, so while this is nonzero the
    #: read counts are lower bounds.
    shell_unclassified: int | None = None
    #: Which record of the agent's the counts came from, e.g. "claude session log".
    source: str | None = None
    #: Why there are no counts.
    unmeasured: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def measured(self) -> bool:
        return self.source is not None

    @property
    def lower_bound(self) -> bool:
        """True when shell commands may have read files the counts do not include."""
        return bool(self.shell_unclassified)


def score_run(project_root: Path, run_id: str, tagfile: TagFile) -> EfficiencyScore:
    """Measure the scored budgets against a finished run's tool calls.

    Post-hoc, and honestly so. The calls come from the AGENT's own record of them, read
    through the run's integration (`tool_calls`): Claude Code's session log, dkd's
    transcript. dkify's ledger transcript records the run's lifecycle (spec 001 SC-013)
    and never a tool call. This function used to count `tool_call` events there, found
    none, and scored every run 0 (DKOSPLAT-87). Where the agent keeps no record, or it
    is gone, the score says `unmeasured` and why.

    A re-read is a second read of the same file AND range. Claude's Read stops at 2000
    lines, so a large file is read in chunks, and none of those chunks was already in
    context. Across 99 real sessions, counting by file alone reported 63 re-reads, and
    38 of them were chunks. CTXBG counts distinct files.

    Reads through the shell count when they are plain: `cat`, `head`, `tail`, `nl` and
    `sed -n '<range>p'` of literal paths, through pipes that only narrow the text
    (`dkify.agents.shell_reads`). A read through `grep` or `cut` counts as a file read,
    but never as a re-read, because nobody can say which part was kept. Anything the
    parser refuses (a redirect, heredoc, variable, glob, `sed -i`) or cannot account for
    (`npm test`) is counted in `shell_unclassified`. While there are any, `lower_bound`
    is true. A breach note is still a breach. A clean score is a clean lower bound.

    Scoped by `applies_to` (FR-010). This is the function the shipped `tags.yaml` was
    written for: CTXBG carries `applies_to: [dk-implement, dk-auto, dk-swarm]`, which
    is a statement about which commands have "tasks" for a per-task file budget to mean
    anything at all. Scoring a `dk-specify` run against it counted files nobody claimed
    a budget over. The command is the run record's own, so the scoring cannot disagree
    with the record it is scoring.
    """
    from collections import Counter

    from dkify.agents.runtime import Unmeasured, UnsupportedInvocation
    from dkify.ledger import Ledger
    from dkify.runtime.invoke import integration_for
    from dkify.store.db import db_path

    root = Path(project_root)
    if not db_path(root).exists():
        # Checked first: reading would create the store, and scoring must not write.
        return EfficiencyScore(unmeasured="this project has no run ledger")
    record = Ledger(root).load(run_id)
    if record is None:
        return EfficiencyScore(unmeasured=f"no run {run_id} in the ledger")
    agent = record.get("agent")
    try:
        log = integration_for(agent).tool_calls(record, root)
    except UnsupportedInvocation:
        return EfficiencyScore(unmeasured=f"the run's agent {agent!r} is not one dkify knows")
    except Unmeasured as exc:
        return EfficiencyScore(unmeasured=str(exc))

    reads = Counter((call.read, call.span) for call in log.calls if call.read)
    reads.update(read for call in log.calls for read in call.shell_reads)
    partial = {path for call in log.calls for path in call.shell_partial}
    shell = [call for call in log.calls if call.shell]
    score = EfficiencyScore(
        source=log.source,
        tool_calls=len(log.calls),
        shell_calls=len(shell),
        shell_reads=sum(len(c.shell_reads) + len(c.shell_partial) for c in shell),
        shell_unclassified=sum(1 for c in shell if not c.classified),
        files_read=len({path for path, _span in reads} | partial),
        duplicate_reads=sum(n - 1 for n in reads.values()),
    )

    command = str(record.get("command") or "") or None
    reread = tagfile.budget("REREAD", command=command)
    if reread and reread.active and score.duplicate_reads:
        score.notes.append(
            f"[REREAD] {score.duplicate_reads} re-read(s) of a file already in context"
        )
    ctxbg = tagfile.budget("CTXBG", command=command)
    if ctxbg and ctxbg.active:
        cap = (ctxbg.limits or {}).get("max_files_read_per_task")
        if cap and score.files_read > int(cap):
            score.notes.append(
                f"[CTXBG] {score.files_read} files read, over the {cap} per-task budget"
            )
    return score
