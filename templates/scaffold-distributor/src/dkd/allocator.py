"""Planning-time model allocator. Classifies tasks and writes [model:<alias>] markers.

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


def classify(
    task: Task,
    config: DistributorConfig,
) -> Classification:
    """Decide which alias should handle `task`. Honors thresholds, rule table,
    and the routes.default fallback."""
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

    # Description-too-generic fallback to routes.default (FR-001).
    if desc_len < allocator.fallback_chars and not _description_has_thinking_verb(task):
        proposed = config.routes.default
        return Classification(
            task_id=task.task_id,
            kind=task.kind,
            complexity=complexity,
            risk=risk,
            proposed_alias=proposed,
            reason=(
                f"description below allocator.fallback_chars="
                f"{allocator.fallback_chars} and no kind verb; using routes.default"
            ),
            existing_marker=existing,
            would_modify=existing is None,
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
            )

    # No rule matched -> routes.default.
    return Classification(
        task_id=task.task_id,
        kind=task.kind,
        complexity=complexity,
        risk=risk,
        proposed_alias=config.routes.default,
        reason="no allocator rule matched; using routes.default",
        existing_marker=existing,
        would_modify=existing is None,
    )


# --- writer side ---


# Match a task row (mirrors the parser's _TASK_RE), with the id and the rest
# of the line captured so we can splice the marker in.
_TASK_LINE_RE = re.compile(
    r"^(?P<prefix>-\s+\[(?:[ xX])\]\s+)(?P<id>T\d+)(?P<rest>.*)$"
)


def _insert_marker_into_line(line: str, alias: str) -> str:
    """Insert `[model:<alias>]` after the task id, before any other markers.

    Preserves trailing whitespace / line endings exactly.
    """
    m = _TASK_LINE_RE.match(line.rstrip("\r\n"))
    if not m:
        return line  # Not a task row — leave unchanged.
    prefix, task_id, rest = m.group("prefix"), m.group("id"), m.group("rest")
    # Reconstruct: <prefix><id> [model:<alias>]<rest>
    eol = line[len(line.rstrip("\r\n")) :]
    return f"{prefix}{task_id} [model:{alias}]{rest}{eol}"


def write_markers(
    tasks_path: Path,
    classifications: list[Classification],
    *,
    force: bool = False,
) -> int:
    """Rewrite `tasks_path` in place, inserting [model:<alias>] markers on
    rows whose Classification.would_modify is True (or force=True for any
    that have a proposed_alias). Returns the number of rows modified.

    Uses byte-level read/write to preserve original line endings (CRLF, etc.).
    """
    by_id: dict[str, Classification] = {c.task_id: c for c in classifications}
    raw_bytes = tasks_path.read_bytes()
    text = raw_bytes.decode("utf-8")
    # Split keeping line endings so we can reassemble byte-identical output.
    out_lines: list[str] = []
    modified = 0
    for raw_line in text.splitlines(keepends=True):
        m = _TASK_LINE_RE.match(raw_line.rstrip("\r\n"))
        if not m:
            out_lines.append(raw_line)
            continue
        task_id = m.group("id")
        cls = by_id.get(task_id)
        if cls is None or cls.proposed_alias is None:
            out_lines.append(raw_line)
            continue
        # Skip rows that already carry a marker unless force=True.
        if cls.existing_marker is not None and not force:
            out_lines.append(raw_line)
            continue
        # If forcing on a row with an existing marker, strip the old one first.
        new_line = raw_line
        if cls.existing_marker is not None and force:
            new_line = re.sub(
                r"\s*\[model:" + re.escape(cls.existing_marker) + r"\]",
                "",
                new_line,
                count=1,
            )
        out_lines.append(_insert_marker_into_line(new_line, cls.proposed_alias))
        modified += 1
    tasks_path.write_bytes("".join(out_lines).encode("utf-8"))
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
    classifications = [classify(t, config) for t in tasks]
    if dry_run:
        return classifications, 0
    n = write_markers(tasks_path, classifications, force=force)
    return classifications, n
