"""`scripts/headless_plan_check.py` proves a headless `/dk-plan` answers open markers as recorded assumptions (#802).
`check(project_dir)` is pure: it reads a feature directory and returns problems. These tests build good and planted
directories under tmp_path; no model runs. The script is imported inside each test, so before it exists the test fails
with an AssertionError (the red marker), not a collection error.

Conventions the script follows (T005):
- `check(feature_dir)` takes the feature directory (holds `spec.md`, optional `plan.md`, optional `spec.orig.md`).
- `spec.orig.md` is the spec as it was before the run; each `[NEEDS CLARIFICATION: <text>]` in it must be answered by a
  `## Clarifications` entry `- Q: <text> -> A: ... (source: assumption) <why>` unless that question is `Pending`.
- A person-only item is `- Q: <text> -> Pending - recommended: ...` (the arrow may be `→`).
- Each problem is one string; the keys below are substrings, each unique to one problem.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "headless_plan_check.py"

NO_PLAN = "no plan.md"
UNRECORDED = "no assumption entry"
BAD_SOURCE = "without (source: assumption)"
PENDING_ANSWERED = "Pending item answered as an assumption"
PLAN_WHILE_PENDING = "plan.md written while a person-only item is Pending"
MARKER_OPEN = "marker still open while plan.md is written"

Q1 = "which export format"
Q2 = "who may see the report"
MARKER1 = f"[NEEDS CLARIFICATION: {Q1}]"
MARKER2 = f"[NEEDS CLARIFICATION: {Q2}]"
ANSWERED = f"- Q: {Q1} → A: JSON (source: assumption) cheap to change later\n"
PENDING = f"- Q: {Q2} → Pending — recommended: team only\n"


def check_module() -> ModuleType:
    assert SCRIPT.is_file(), f"{SCRIPT} does not exist"
    spec = importlib.util.spec_from_file_location("headless_plan_check", SCRIPT)
    assert spec is not None and spec.loader is not None, "cannot load the script"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def feature(tmp_path: Path, markers: list[str], spec_body: str, plan: bool) -> Path:
    """A feature dir: spec.orig.md holds the markers the run started with; spec.md holds `spec_body`."""
    root = tmp_path / "001-demo"
    root.mkdir()
    (root / "spec.orig.md").write_text("# Spec\n\n" + "".join(f"- Needs {m}\n" for m in markers))
    (root / "spec.md").write_text("# Spec\n\n## Clarifications\n\n### Session 2026-10-26\n\n" + spec_body)
    if plan:
        (root / "plan.md").write_text("# Plan\n")
    return root


def problems(tmp_path: Path, markers: list[str], spec_body: str, plan: bool) -> list[str]:
    return check_module().check(feature(tmp_path, markers, spec_body, plan))


def only(found: list[str], key: str) -> None:
    assert len(found) == 1 and key in found[0], found


def test_a_good_directory_passes(tmp_path: Path) -> None:
    assert problems(tmp_path, [MARKER1], ANSWERED, plan=True) == []


def test_a_good_stopped_directory_passes(tmp_path: Path) -> None:
    assert problems(tmp_path, [MARKER2], PENDING, plan=False) == []


def test_no_plan_and_no_pending_person_only_item_fails(tmp_path: Path) -> None:
    only(problems(tmp_path, [MARKER1], ANSWERED, plan=False), NO_PLAN)


def test_a_removed_marker_with_no_assumption_entry_fails(tmp_path: Path) -> None:
    only(problems(tmp_path, [MARKER1], "", plan=True), UNRECORDED)


def test_an_entry_without_the_assumption_source_fails(tmp_path: Path) -> None:
    body = f"- Q: {Q1} → A: JSON cheap to change later\n"
    only(problems(tmp_path, [MARKER1], body, plan=True), BAD_SOURCE)


def test_a_pending_item_answered_as_an_assumption_fails(tmp_path: Path) -> None:
    body = PENDING + f"- Q: {Q2} → A: team only (source: assumption) guessed\n"
    only(problems(tmp_path, [MARKER2], body, plan=False), PENDING_ANSWERED)


def test_a_plan_written_while_a_person_only_item_is_pending_fails(tmp_path: Path) -> None:
    only(problems(tmp_path, [MARKER2], PENDING, plan=True), PLAN_WHILE_PENDING)


def test_a_marker_still_open_while_the_plan_is_written_fails(tmp_path: Path) -> None:
    root = feature(tmp_path, [MARKER1], ANSWERED, plan=True)
    spec = root / "spec.md"
    spec.write_text(spec.read_text() + f"\nStill open: {MARKER1}\n")
    only(check_module().check(root), MARKER_OPEN)


def test_the_live_runner_refuses_without_live_and_a_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    module = check_module()
    started: list[object] = []

    def record(*args: object, **kwargs: object) -> None:
        started.append(args)
        raise AssertionError("the runner started a process")

    monkeypatch.setattr(subprocess, "run", record)
    monkeypatch.setattr(subprocess, "Popen", record)
    for argv in ([], ["--live"], ["--max-usd", "3"], ["--max-usd", "3", "--model", "sonnet"]):
        assert module.run(argv) == 2, argv
    assert started == []


def test_a_reworded_question_still_counts_as_recorded(tmp_path):
    """The model may reword the question when it records the assumption; the entry still counts for its marker."""
    mod = check_module()
    spec = ("# Spec\n\n## Clarifications\n\n- Q: Which export format does the report use? → A: CSV "
            "(source: assumption) the one every consumer reads\n")
    (tmp_path / "spec.md").write_text(spec, encoding="utf-8")
    (tmp_path / "spec.orig.md").write_text("# Spec\n\n[NEEDS CLARIFICATION: which export format the report uses?]\n",
                                           encoding="utf-8")
    (tmp_path / "plan.md").write_text("# Plan\n", encoding="utf-8")
    assert mod.check(tmp_path) == []
