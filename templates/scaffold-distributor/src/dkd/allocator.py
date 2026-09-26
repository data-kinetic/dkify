"""Planning-time model allocator. Classifies tasks and stores separate recommendations.

Reads `tasks.md`, runs the kind/complexity/risk classifier per data-model.md,
applies the rule table from `distributor.yaml > allocator.rules` (first-match
wins), and rewrites only unmarked rows in-place. Idempotent.

The allocator NEVER overwrites existing markers unless `force=True`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from dkd.config import Allocator, AllocatorRule, DistributorConfig
from dkd.tasks import IMPLEMENTER_KINDS, Task, parse_tasks_md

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
    #: Where `kind` came from: `marker` (the author: `[kind:]`, `[docs]`, `[intent:verify]`),
    #: `jev` (a Jev answer at or above JEV_KIND_MIN_CONFIDENCE) or `regex` (`infer_kind`).
    kind_source: str = "regex"
    #: Jev's confidence in `kind` when kind_source is `jev`.
    kind_confidence: float | None = None
    #: What `infer_kind` said, when Jev's kind replaced it.
    regex_kind: str | None = None
    #: The lane this row retries on first when its first lane fails (#414): the matched
    #: rule's `fallback:`, else one rung above the first lane on the kind's chain, else the
    #: next lane up. None at the top, or when the row names its own `[fallback:]`.
    fallback: str | None = None
    #: The rule's explicit `fallback:`, carried until `with_fallback` resolves it.
    rule_fallback: str | None = None

    @property
    def persisted(self) -> bool:
        """Whether allocate writes this row's proposal to tasks.routing.json.

        A rule match always. A bare kind-route fallback is not — the router reaches it through
        routes.by_task_kind — EXCEPT when the kind came from Jev and differs from the regex:
        the router re-infers the kind by regex, so without the sidecar entry Jev's kind would
        be lost between allocate and run."""
        return self.from_rule or (self.kind_source == "jev" and self.kind != self.regex_kind)


# --- Jev task kinds -----------------------------------------------------------------------
#
# dkd never imports the TypeSafe SDK: the kinds come from the stdlib launcher
# `.dk/scripts/typesafe/jev_run.py kinds`, run as a subprocess, which runs dk_jev.py under
# `uv run --script`. Measured on 46 author-labelled DK-OS-v3 rows: Jev 0.93 accurate overall
# and 0.95-0.97 at confidence >= 0.8 (85-93% of rows), against 0.65 for `infer_kind`.
# Any failure — Jev off, no key, no uv, a timeout, bad JSON — is ONE note and the regex.

#: A Jev kind replaces the regex only at or above this confidence, and never an explicit kind.
JEV_KIND_MIN_CONFIDENCE = 0.8
JEV_LAUNCHER_REL = ".dk/scripts/typesafe/jev_run.py"
#: Above the launcher's own 150s deadline, so the launcher reports its timeout itself.
JEV_KINDS_TIMEOUT_S = 180.0
_EXPLICIT_SOURCES = frozenset({"marker", "intent"})


@dataclass(frozen=True)
class JevKinds:
    #: task id -> (kind, confidence), for every row Jev answered.
    kinds: dict[str, tuple[str, float]] = field(default_factory=dict)
    #: Why there are none, when there are none; None when Jev answered.
    note: str | None = None


def _parse_kinds_output(stdout: str) -> dict:
    """The JSON document `dk_jev.py kinds --json` printed, tolerating stray note lines
    around it. `kinds --json` prints one compact line, last; an older copy pretty-printed.
    So: the last line that is a JSON object, else the text from a line-leading `{` to the
    end (tried from the last such line up), else the whole stdout."""
    lines = stdout.strip().splitlines()
    for line in reversed(lines):
        line = line.strip()
        if line.startswith("{"):
            try:
                doc = json.loads(line)
            except ValueError:
                continue
            if isinstance(doc, dict):
                return doc
    for start in reversed([i for i, line in enumerate(lines) if line.startswith("{")]):
        try:
            doc = json.loads("\n".join(lines[start:]))
        except ValueError:
            continue
        if isinstance(doc, dict):
            return doc
    doc = json.loads(stdout)
    if not isinstance(doc, dict):
        raise ValueError("the launcher's JSON is not an object")
    return doc


def jev_kinds(repo_root: Path | None, feature: str, tasks_path: Path, *,
              runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> JevKinds:
    """Jev's kind for each row without an explicit one, via the launcher. Never raises."""
    if os.environ.get("DK_JEV_MODE", "").strip().lower() in ("off", "false", "no"):
        return JevKinds(note="jev kinds: off (DK_JEV_MODE); regex kinds")
    if repo_root is None:
        return JevKinds(note="jev kinds: no project root; regex kinds")
    launcher = repo_root / JEV_LAUNCHER_REL
    if not launcher.is_file():
        return JevKinds(note=f"jev kinds: {JEV_LAUNCHER_REL} not found; regex kinds")
    try:
        proc = runner([sys.executable, str(launcher), "kinds", "--feature", feature,
                       "--tasks", str(tasks_path), "--json"],
                      cwd=repo_root, capture_output=True, text=True,
                      timeout=JEV_KINDS_TIMEOUT_S, stdin=subprocess.DEVNULL)
        doc = _parse_kinds_output(proc.stdout or "")
        if "skipped" in doc:
            return JevKinds(note=f"{doc.get('note') or 'jev kinds: ' + str(doc['skipped'])}; "
                                 "regex kinds")
        kinds = {}
        for task_id, answer in doc["kinds"].items():
            kind, confidence = answer["kind"], float(answer["confidence"])
            if kind in IMPLEMENTER_KINDS:
                kinds[str(task_id)] = (kind, confidence)
        return JevKinds(kinds=kinds)
    except subprocess.TimeoutExpired:
        return JevKinds(note=f"jev kinds: timed out after {JEV_KINDS_TIMEOUT_S:g}s; regex kinds")
    except Exception as exc:  # bad JSON, a missing key, an OSError: allocation must not fail
        return JevKinds(note=f"jev kinds: unusable answer ({type(exc).__name__}: {exc}); "
                             "regex kinds")


def effective_kind(task: Task, jev: JevKinds) -> tuple[Task, str, float | None, str | None]:
    """(task with its effective kind, source, Jev confidence, regex kind if replaced).

    An explicit kind (`[kind:]`, `[docs]`, `[intent:verify]`) always wins; then a Jev kind
    at >= JEV_KIND_MIN_CONFIDENCE; then `infer_kind`'s regex answer."""
    if task.kind_source in _EXPLICIT_SOURCES:
        return task, "marker", None, None
    answer = jev.kinds.get(task.task_id)
    if answer and answer[1] >= JEV_KIND_MIN_CONFIDENCE:
        kind, confidence = answer
        return (replace(task, kind=kind, kind_source="jev"), "jev", confidence,  # type: ignore[arg-type]
                task.kind)
    return task, "regex", None, None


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
                rule_fallback=rule.fallback,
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


def with_fallback(c: Classification, task: Task, config: DistributorConfig) -> Classification:
    """`c` with its `[fallback:]` lane (#414): ONE rung above the row's first lane — its
    own `[model:]` marker, else the proposal — never down, and never for a row that
    already names its own `[fallback:]`."""
    from dkd.lanes import fallback_for, rank
    from dkd.registry import RegistryError

    if task.fallback_marker:
        return c
    first = c.existing_marker or c.proposed_alias
    if first is None:
        return c
    try:
        first = config.registry.get(first).alias
    except RegistryError:
        return c  # an unknown marker: `dkd route` reports it; no rung to fall back from
    fallback = c.rule_fallback
    if fallback is not None:
        own, theirs = rank(first, config.lane_tiers), rank(fallback, config.lane_tiers)
        if fallback == first or (own is not None and theirs is not None and theirs <= own):
            fallback = None  # never down: the rule's fallback yields to the chain's
    if fallback is None:
        # Ranked by the project's tiers, as runtime escalation ranks them (#414).
        fallback = fallback_for(first, config.escalation_chain.get(c.kind, ()),
                                config.lane_tiers)
    if fallback is None:
        return c
    try:
        fallback = config.registry.get(fallback).alias
    except RegistryError:
        return c  # a lane dkd has no model for cannot be retried on
    return replace(c, fallback=fallback)


# --- writer side ---


def _kind_record(c: Classification) -> dict:
    record: dict = {"kind": c.kind, "source": c.kind_source}
    if c.kind_confidence is not None:
        record["confidence"] = c.kind_confidence
    if c.regex_kind is not None and c.regex_kind != c.kind:
        record["regex_kind"] = c.regex_kind
    return record


def write_markers(
    tasks_path: Path,
    classifications: list[Classification],
    *,
    force: bool = False,
    note: str | None = None,
) -> int:
    """Persist recommendations separately; explicit task pins remain untouched. [NOLOG]"""
    import hashlib
    import json
    from dkd.tasks import (
        RECOMMENDATIONS_SCHEMA,
        live_sidecar,
        recommendation_path,
        row_digests,
    )
    raw = tasks_path.read_bytes()
    text = raw.decode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    digests = row_digests(text)
    path = recommendation_path(tasks_path)
    saved = live_sidecar(tasks_path, text)
    old, saved_fallbacks = saved["recommendations"], saved["fallbacks"]
    # Only persist proposals that came from an explicit allocator.rules match (or an
    # external planner, which defaults from_rule=True). A bare kind-route fallback is
    # NOT persisted: the router reaches the same alias dynamically via
    # routes.by_task_kind, so a later edit to that map keeps applying to this row
    # instead of being frozen out by a stale sidecar entry.
    recommendations = {c.task_id: c.proposed_alias for c in classifications
                       if c.proposed_alias is not None
                       and c.existing_marker is None
                       and c.persisted}
    modified = sum(old.get(k) != v for k, v in recommendations.items())
    # #414: every row's fallback lane, marked rows included — escalation's first rung.
    fallbacks = {c.task_id: c.fallback for c in classifications if c.fallback}
    modified += sum(saved_fallbacks.get(k) != v for k, v in fallbacks.items())
    payload = {"schema": RECOMMENDATIONS_SCHEMA, "tasks_sha256": digest,
               # Each entry is bound to its own row (#414): ticking a row, or editing
               # another, keeps it; editing this row drops it.
               "rows": {c.task_id: digests[c.task_id] for c in classifications
                        if c.task_id in digests},
               "recommendations": recommendations,
               "fallbacks": fallbacks,
               # Where each row's kind came from (marker / jev / regex), so a lane can be
               # audited back to the kind that chose it. The router reads only
               # `recommendations`.
               "kinds": {c.task_id: _kind_record(c) for c in classifications}}
    if note:
        payload["kinds_note"] = note
    encoded = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if not path.exists() or path.read_text() != encoded:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(encoded)
        temporary.replace(path)
    return modified


def _project_root(tasks_path: Path) -> Path | None:
    """`<root>` for `<root>/.dk/specs/<feature>/tasks.md`, else None."""
    parents = tasks_path.resolve().parents
    if len(parents) > 3 and parents[1].name == "specs" and parents[2].name == ".dk":
        return parents[3]
    return None


def allocate_feature(
    tasks_path: Path,
    config: DistributorConfig,
    *,
    feature: str,
    force: bool = False,
    dry_run: bool = False,
    repo_root: Path | None = None,
    kinds: Callable[[Path | None, str, Path], JevKinds] | None = jev_kinds,
    notes: list[str] | None = None,
) -> tuple[list[Classification], int]:
    """End-to-end: load tasks, classify, optionally rewrite. Returns
    (classifications, modified_count). When dry_run=True, modified_count=0.

    Before the rule table, rows without an explicit kind may take Jev's kind (`kinds`, the
    launcher by default; None skips Jev). Its one note, if any, is appended to `notes`.
    """
    text = tasks_path.read_bytes().decode("utf-8")
    tasks = [t for t in parse_tasks_md(text, feature=feature) if not t.done]
    jev = JevKinds()
    if kinds is not None and any(t.kind_source not in _EXPLICIT_SOURCES for t in tasks):
        jev = kinds(repo_root or _project_root(tasks_path), feature, tasks_path)
    if jev.note and notes is not None:
        notes.append(jev.note)
    classifications = []
    for task in tasks:
        effective, source, confidence, regex_kind = effective_kind(task, jev)
        classified = replace(classify(effective, config), kind_source=source,
                             kind_confidence=confidence, regex_kind=regex_kind)
        classifications.append(with_fallback(classified, effective, config))
    if dry_run:
        return classifications, 0
    n = write_markers(tasks_path, classifications, force=force, note=jev.note)
    return classifications, n
