"""`dkd.cli._replace_marker` must not drop fields a hand-listed `Task(...)` rebuild forgets.

Folded in from DK-OS PR 4 task 2's review: `_replace_marker` (the `--model` walk-override
helper) rebuilt `Task(...)` by hand-listing fields, which silently dropped
`model_recommendation` and `kind_source` — the same bug `dkd.escalation._replace_marker`
already had, and already fixed with `dataclasses.replace`.
"""

from __future__ import annotations

from dkd.cli import _replace_marker
from dkd.tasks import Task


def test_replace_marker_preserves_kind_source_and_model_recommendation() -> None:
    task = Task(
        task_id="T001",
        feature="x",
        kind="docs",
        phase_label="Phase 1",
        parallelizable=False,
        description="Document the setup",
        file_paths=("docs/setup.md",),
        model_recommendation="docs",
        kind_source="paths",
    )

    replaced = _replace_marker(task, "opus")

    assert replaced.model_marker == "opus"
    # Everything else survives the copy untouched — a hand-listed `Task(...)` rebuild
    # dropped these two because it was written before they existed on the dataclass.
    assert replaced.kind_source == "paths"
    assert replaced.model_recommendation == "docs"
    assert replaced.task_id == task.task_id
    assert replaced.kind == task.kind
    assert replaced.file_paths == task.file_paths
