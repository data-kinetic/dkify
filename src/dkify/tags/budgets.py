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
  CTXBG   SCORED. Hard where an agent has a PreToolUse hook; measured after the fact
          everywhere else, from the transcript the ledger already keeps.
  REREAD  SCORED. Same.
  OFFLD   SCORED. Same.

You cannot hard-block a model mid-turn from a config file. Pretending otherwise would
repeat the mistake; measuring it and putting the number on the leaderboard is what is
actually available.
"""

from __future__ import annotations

from dataclasses import dataclass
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
    duplicate_reads: int = 0
    files_read: int = 0
    tool_calls: int = 0
    notes: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.notes is None:
            self.notes = []


def score_run(project_root: Path, run_id: str, tagfile: TagFile) -> EfficiencyScore:
    """Measure the scored budgets against a finished run's transcript.

    Post-hoc, and honestly so. The transcript already records every tool call, so this
    costs nothing extra — and the numbers become leaderboard columns rather than a claim
    that the model was prevented from doing it.

    Scoped by `applies_to` (FR-010). This is the function the shipped `tags.yaml` was
    written for: CTXBG carries `applies_to: [dk-implement, dk-auto, dk-swarm]`, which
    is a statement about which commands have "tasks" for a per-task file budget to mean
    anything at all. Scoring a `dk-specify` run against it counted files nobody claimed
    a budget over.
    """
    import json

    from dkify.ledger import Ledger

    ledger = Ledger(project_root)
    path = ledger.transcript_path(run_id)
    score = EfficiencyScore()
    if not path.exists():
        return score

    seen_reads: dict[str, int] = {}
    command: str | None = None
    for line in path.read_text().splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "run_start":
            # Which command this run WAS, so `applies_to` can be honoured (FR-010).
            # Taken from the transcript rather than added to this function's signature
            # because the transcript is already open and already authoritative — asking
            # the caller would let the scoring disagree with the record it is scoring.
            command = str((event.get("data") or {}).get("command") or "") or None
            continue
        if event.get("type") != "tool_call":
            continue
        score.tool_calls += 1
        data = event.get("data") or {}
        name = str(data.get("name", "")).lower()
        target = str(data.get("path") or data.get("file_path") or "")
        if "read" in name and target:
            score.files_read += 1
            seen_reads[target] = seen_reads.get(target, 0) + 1

    score.duplicate_reads = sum(n - 1 for n in seen_reads.values() if n > 1)

    reread = tagfile.budget("REREAD", command=command)
    if reread and reread.active and score.duplicate_reads:
        score.notes.append(
            f"[REREAD] {score.duplicate_reads} file(s) read more than once"
        )
    ctxbg = tagfile.budget("CTXBG", command=command)
    if ctxbg and ctxbg.active:
        cap = (ctxbg.limits or {}).get("max_files_read_per_task")
        if cap and score.files_read > int(cap):
            score.notes.append(
                f"[CTXBG] {score.files_read} files read, over the {cap} per-task budget"
            )
    return score
