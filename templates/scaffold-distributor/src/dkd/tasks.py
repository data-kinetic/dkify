"""Parser for dk tasks.md files. Extracts Task rows with markers and metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

TaskKind = Literal["setup", "code", "refactor", "docs", "test", "review"]

_PHASE_RE = re.compile(r"^##\s+Phase\s+\d+", re.IGNORECASE)
_TASK_RE = re.compile(
    r"^-\s+\[(?P<done>[ xX])\]\s+(?P<rest>.+)$",
)
_ID_RE = re.compile(r"^(?P<id>T\d+)\b")
_PARALLEL_RE = re.compile(r"\[P\]")
_STORY_RE = re.compile(r"\[(?P<story>US\d+)\]")
# Markers must reference real aliases (lowercase + digits + . _ -) AND not contain "...".
# Only the *first* such occurrence outside backticks is a marker.
_MODEL_RE = re.compile(r"\[model:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_AUTO_RE = re.compile(r"\[model-auto:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_REVIEWER_RE = re.compile(r"\[reviewer:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_PATH_RE = re.compile(r"`([^`\n]+)`")
_BACKTICK_RE = re.compile(r"`[^`\n]*`")


@dataclass(frozen=True)
class Task:
    task_id: str
    feature: str
    kind: TaskKind
    phase_label: str
    parallelizable: bool
    description: str
    file_paths: tuple[str, ...] = ()
    story_label: str | None = None
    model_marker: str | None = None
    reviewer_marker: str | None = None
    done: bool = False
    model_recommendation: str | None = None


class TasksParseError(ValueError):
    pass


def _infer_kind(phase_label: str, description: str) -> TaskKind:
    label_lower = phase_label.lower()
    desc_lower = description.lower()
    if "setup" in label_lower:
        return "setup"
    if "polish" in label_lower:
        return "docs"
    if "test" in desc_lower and ("write" in desc_lower or "implement" in desc_lower):
        return "test"
    if "refactor" in desc_lower:
        return "refactor"
    if "review" in desc_lower:
        return "review"
    if "doc" in desc_lower or "readme" in desc_lower:
        return "docs"
    return "code"


def parse_tasks_md(text: str, *, feature: str) -> list[Task]:
    """Parse tasks.md text into a list of Task rows, in source order."""
    tasks: list[Task] = []
    current_phase = ""
    seen_ids: set[str] = set()

    for raw_line in text.splitlines():
        if _PHASE_RE.match(raw_line):
            current_phase = raw_line.lstrip("# ").strip()
            continue
        m = _TASK_RE.match(raw_line)
        if not m:
            continue
        rest = m.group("rest")
        id_match = _ID_RE.match(rest)
        if not id_match:
            continue  # row that looks like a task but lacks Tnnn — ignore
        task_id = id_match.group("id")
        if task_id in seen_ids:
            raise TasksParseError(f"duplicate task id {task_id}")
        seen_ids.add(task_id)

        # Strip backtick spans first so doc-strings containing literal "[model:...]"
        # don't get mis-parsed as routing markers.
        outside_backticks = _BACKTICK_RE.sub("", rest)
        story_m = _STORY_RE.search(outside_backticks)
        model_markers = _MODEL_RE.findall(outside_backticks)
        auto_markers = _AUTO_RE.findall(outside_backticks)
        if len(auto_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple automatic recommendations")
        reviewer_markers = _REVIEWER_RE.findall(outside_backticks)
        if len(model_markers) > 1:
            raise TasksParseError(f"{task_id}: ambiguous routing — multiple [model:...] markers")
        if len(reviewer_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple [reviewer:...] markers")

        # Strip markers to get description.
        rest = _AUTO_RE.sub("", rest)
        cleaned = _MODEL_RE.sub("", rest)
        cleaned = _REVIEWER_RE.sub("", cleaned)
        cleaned = _STORY_RE.sub("", cleaned)
        cleaned = _PARALLEL_RE.sub("", cleaned)
        cleaned = _ID_RE.sub("", cleaned, count=1)
        description = cleaned.strip(" -—")

        file_paths = tuple(_PATH_RE.findall(rest))
        kind = _infer_kind(current_phase, description)

        tasks.append(
            Task(
                task_id=task_id,
                feature=feature,
                kind=kind,
                phase_label=current_phase,
                parallelizable=bool(_PARALLEL_RE.search(rest)),
                description=description,
                file_paths=file_paths,
                story_label=story_m.group("story") if story_m else None,
                model_marker=model_markers[0] if model_markers else None,
                reviewer_marker=reviewer_markers[0] if reviewer_markers else None,
                model_recommendation=auto_markers[0] if auto_markers else None,
                done=m.group("done").lower() == "x",
            )
        )
    return tasks


def recommendation_path(path: Path) -> Path:
    return path.with_name(path.stem + ".routing.json")


def load_tasks_md(path: Path | str, *, feature: str) -> list[Task]:
    import hashlib
    import json
    from dataclasses import replace
    path = Path(path)
    tasks = parse_tasks_md(path.read_text(encoding="utf-8"), feature=feature)
    try:
        saved = json.loads(recommendation_path(path).read_text())
        if (saved.get("schema") != "dk.routing.recommendations.v1"
                or saved.get("tasks_sha256") != hashlib.sha256(path.read_bytes()).hexdigest()):
            return tasks
        rows = saved.get("recommendations", {})
        return [replace(t, model_recommendation=rows.get(t.task_id, t.model_recommendation))
                for t in tasks]
    except (OSError, ValueError, AttributeError):
        return tasks


@dataclass
class TasksFile:
    feature: str
    path: Path
    tasks: list[Task] = field(default_factory=list)

    def by_id(self, task_id: str) -> Task:
        for t in self.tasks:
            if t.task_id == task_id:
                return t
        raise KeyError(f"task {task_id!r} not found in {self.path}")


def kind_for_task_id(task_id: str, specs_dir: Path) -> str:
    """Walk .dk/specs/<feature>/tasks.md files looking for `task_id`; return its
    inferred kind, or `"unknown"` if no match.

    Used by the leaderboard score aggregator to back-derive `kind` from a
    historical Run record without storing kind in the run itself (FR-021, R6).
    """
    if not specs_dir.is_dir():
        return "unknown"
    for tasks_path in sorted(specs_dir.glob("*/tasks.md")):
        feature = tasks_path.parent.name
        try:
            tasks = load_tasks_md(tasks_path, feature=feature)
        except (TasksParseError, OSError):
            continue
        for t in tasks:
            if t.task_id == task_id:
                return t.kind
    return "unknown"
