"""Planning-time model allocator. Classifies tasks and stores separate recommendations.

Reads `tasks.md`, runs the kind/complexity/risk classifier per data-model.md,
applies the rule table from `distributor.yaml > allocator.rules` (first-match
wins), and rewrites only unmarked rows in-place. Idempotent.

The allocator NEVER overwrites existing markers unless `force=True`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dkd.config import Allocator, AllocatorRule, DistributorConfig
from dkd.tasks import Task, parse_tasks_md

Complexity = Literal["low", "medium", "high"]
Risk = Literal["low", "medium", "high"]

# Verbs / phrases that bump complexity to "high".
_HIGH_COMPLEXITY_HINTS = (
    "bulk",
    "large-context",
    "large context",
    "rename across",
    "multi-file",
    "refactor across",
    "migrate",
    "migration",
)

# Path substrings that mark a task as high-risk: these touch the dispatcher's
# safety surface ([NOPSH], [NOMDL], [ATTRB], [FAMLY] enforcement).
_HIGH_RISK_PATHS = (
    "git/",
    "verify/",
    "commit",
    "safety",
    "rollback",
    ".dk/distributor.yaml",
)

# Description verbs that suggest the model needs explicit reasoning headroom.
_THINKING_HINTS = (
    "diagnose",
    "race condition",
    "off-by-one",
    "concurrency",
    "deadlock",
    "non-deterministic",
)


@dataclass(frozen=True)
class Classification:
    task_id: str
    kind: str
    complexity: Complexity
    risk: Risk
    proposed_alias: str | None
    reason: str
    existing_marker: str | None
    would_modify: bool
    #: True when `proposed_alias` came from an explicit `allocator.rules` match (or an
    #: external planner). False when it is a bare fallback to the kind route — the same
    #: alias `resolve()` would pick with no sidecar at all. `write_markers` persists only
    #: `from_rule=True` rows: persisting the fallback would freeze that row's kind route
    #: at allocate-time, so a later edit to `routes.by_task_kind` stopped applying to any
    #: row `/dk-allocate` had already touched.
    from_rule: bool = True


def _classify_complexity(task: Task) -> Complexity:
    desc_lower = task.description.lower()
    if any(h in desc_lower for h in _HIGH_COMPLEXITY_HINTS):
        return "high"
    n_paths = len(task.file_paths)
    if n_paths >= 4:
        return "high"
    if n_paths <= 1 and len(task.description) < 100:
        return "low"
    return "medium"


def _classify_risk(task: Task) -> Risk:
    paths_joined = " ".join(task.file_paths).lower()
    if any(h in paths_joined for h in _HIGH_RISK_PATHS):
        return "high"
    if task.file_paths and all("test" in p.lower() for p in task.file_paths):
        return "low"
    return "medium"


def _description_has_thinking_verb(task: Task) -> bool:
    desc_lower = task.description.lower()
    return any(v in desc_lower for v in _THINKING_HINTS)


def _rule_matches(
    rule: AllocatorRule, task: Task, kind: str, complexity: Complexity, risk: Risk
) -> bool:
    """AND-combine all `when_*` predicates that the rule sets. Empty rule = catch-all."""
    if rule.when_kind is not None and rule.when_kind != kind:
        return False
    if rule.when_complexity is not None and rule.when_complexity != complexity:
        return False
    if rule.when_risk is not None and rule.when_risk != risk:
        return False
    if rule.when_description_contains:
        desc_lower = task.description.lower()
        if not any(s.lower() in desc_lower for s in rule.when_description_contains):
            return False
    if rule.when_path_contains:
        paths_joined = " ".join(task.file_paths).lower()
        if not any(s.lower() in paths_joined for s in rule.when_path_contains):
            return False
    return True


def _kind_route(config: DistributorConfig, kind: str) -> tuple[str, str]:
    """The alias routing would pick with no recommendation at all, and why.

    Every allocator fallback proposes THIS, not `routes.default`. Proposing the default
    is what made `/dk-allocate` a downgrade: with `allocator.rules: []` — every project
    scaffolded before the rules shipped — each row was pinned to the default model, and
    the router honours a recommendation before by_task_kind.
    """
    alias = config.routes.by_task_kind.get(kind)
    if alias:
        return alias, f"by_task_kind[{kind!r}]"
    return config.routes.default, "routes.default"


def classify(
    task: Task,
    config: DistributorConfig,
) -> Classification:
    """Decide which alias should handle `task`. Honors thresholds, rule table,
    and the kind route (`_kind_route`) fallback."""
    existing = task.model_marker
    desc_len = len(task.description)
    allocator: Allocator = config.allocator

    # Description-too-short refusal (FR-001).
    if desc_len < allocator.min_description_chars:
        return Classification(
            task_id=task.task_id,
            kind=task.kind,
            complexity=_classify_complexity(task),
            risk=_classify_risk(task),
            proposed_alias=None,
            reason=(
                f"description below allocator.min_description_chars="
                f"{allocator.min_description_chars}; needs human marker"
            ),
            existing_marker=existing,
            would_modify=False,
        )

    complexity = _classify_complexity(task)
    risk = _classify_risk(task)

    # Description-too-generic: fall back to the kind route (FR-001).
    if desc_len < allocator.fallback_chars and not _description_has_thinking_verb(task):
        proposed, source = _kind_route(config, task.kind)
        return Classification(
            task_id=task.task_id,
            kind=task.kind,
            complexity=complexity,
            risk=risk,
            proposed_alias=proposed,
            reason=(
                f"description below allocator.fallback_chars="
                f"{allocator.fallback_chars} and no kind verb; using {source}"
            ),
            existing_marker=existing,
            would_modify=existing is None,
            from_rule=False,
        )

    # First-matching rule wins (R2).
    for idx, rule in enumerate(allocator.rules):
        if _rule_matches(rule, task, task.kind, complexity, risk):
            return Classification(
                task_id=task.task_id,
                kind=task.kind,
                complexity=complexity,
                risk=risk,
                proposed_alias=rule.alias,
                reason=f"matched allocator.rules[{idx}] -> {rule.alias}",
                existing_marker=existing,
                would_modify=existing is None,
                from_rule=True,
            )

    # No rule matched -> the kind route, exactly what routing does without allocate.
    proposed, source = _kind_route(config, task.kind)
    return Classification(
        task_id=task.task_id,
        kind=task.kind,
        complexity=complexity,
        risk=risk,
        proposed_alias=proposed,
        reason=f"no allocator rule matched; using {source}",
        existing_marker=existing,
        would_modify=existing is None,
        from_rule=False,
    )


# --- writer side ---


def write_markers(
    tasks_path: Path,
    classifications: list[Classification],
    *,
    force: bool = False,
) -> int:
    """Persist recommendations separately; explicit task pins remain untouched. [NOLOG]"""
    import hashlib
    import json
    from dkd.tasks import RECOMMENDATIONS_SCHEMA, recommendation_path
    digest = hashlib.sha256(tasks_path.read_bytes()).hexdigest()
    path = recommendation_path(tasks_path)
    old = {}
    if path.exists():
        try:
            saved = json.loads(path.read_text())
            if saved.get("tasks_sha256") == digest:
                old = saved.get("recommendations", {})
        except (ValueError, OSError):
            pass
    # Only persist proposals that came from an explicit allocator.rules match (or an
    # external planner, which defaults from_rule=True). A bare kind-route fallback is
    # NOT persisted: the router reaches the same alias dynamically via
    # routes.by_task_kind, so a later edit to that map keeps applying to this row
    # instead of being frozen out by a stale sidecar entry.
    recommendations = {c.task_id: c.proposed_alias for c in classifications
                       if c.proposed_alias is not None
                       and c.existing_marker is None
                       and c.from_rule}
    modified = sum(old.get(k) != v for k, v in recommendations.items())
    payload = {"schema": RECOMMENDATIONS_SCHEMA, "tasks_sha256": digest,
               "recommendations": recommendations}
    encoded = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if not path.exists() or path.read_text() != encoded:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(encoded)
        temporary.replace(path)
    return modified


def allocate_feature(
    tasks_path: Path,
    config: DistributorConfig,
    *,
    feature: str,
    force: bool = False,
    dry_run: bool = False,
) -> tuple[list[Classification], int]:
    """End-to-end: load tasks, classify, optionally rewrite. Returns
    (classifications, modified_count). When dry_run=True, modified_count=0.
    """
    text = tasks_path.read_bytes().decode("utf-8")
    tasks = parse_tasks_md(text, feature=feature)
    classifications = [classify(t, config) for t in tasks if not t.done]
    if dry_run:
        return classifications, 0
    n = write_markers(tasks_path, classifications, force=force)
    return classifications, n
