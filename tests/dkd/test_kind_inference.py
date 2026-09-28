"""A task's kind comes from explicit markers first, then a word-boundary heuristic
that never guesses `review` (DK-OS A3). [TESTE]"""

from __future__ import annotations

import pytest

from dkd.tasks import TasksParseError, parse_tasks_md
from tests.dkd._roster import SAMPLE_KINDS, SAMPLE_TASKS_PATH


def _one(row: str, phase: str = "## Phase 2 — Foundational") -> object:
    return parse_tasks_md(f"{phase}\n{row}\n", feature="x")[0]


def test_every_sample_row_gets_its_kind() -> None:
    tasks = parse_tasks_md(SAMPLE_TASKS_PATH.read_text(encoding="utf-8"), feature="sample")
    assert {t.task_id: t.kind for t in tasks} == SAMPLE_KINDS


@pytest.mark.parametrize(
    ("row", "kind"),
    [
        ("- [ ] T001 Add code review checklist", "code"),
        ("- [ ] T001 Review the error handling in the loader and fix gaps", "code"),
        ("- [ ] T001 Update docker-compose for Postgres", "code"),
        ("- [ ] T001 Parse docstrings in the loader module", "code"),
        ("- [ ] T001 Implement the parser, then write tests for it", "code"),
        ("- [ ] T001 Write integration tests for the parser — `tests/test_parser.py`", "test"),
        ("- [ ] T001 Add tests for the loader edge cases", "test"),
        ("- [ ] T001 Refactor the loader into two modules", "refactor"),
        ("- [ ] T001 Rename the config module across the package", "refactor"),
        ("- [ ] T001 Document the CLI flags", "docs"),
        ("- [ ] T001 Write documentation for the public API", "docs"),
        ("- [ ] T001 Update the README with install steps", "docs"),
        ("- [ ] T001 Add examples — `docs/guide.md`", "docs"),
        ("- [ ] T001 [docs] Record the decision in the ADR log", "docs"),
        ("- [ ] T001 [needs:T000] Write unit tests for the loader", "test"),
        ("- [ ] T001 [needs:T000] [intent:change] Refactor the loader", "refactor"),
        # Regression: _REFACTOR_RE's unanchored `\brefactor...\b` alternative used to hijack
        # any row that merely mentioned "refactor" anywhere, the same substring-anywhere bug
        # A3 removes elsewhere. Only the leading-verb form should mean `refactor`.
        ("- [ ] T001 Document the refactor", "docs"),
        ("- [ ] T001 Update docs for the refactored loader", "docs"),
        ("- [ ] T001 Fix bug; refactor later", "code"),
        ("- [ ] T001 Add a refactoring helper", "code"),
        ("- [ ] T001 Refactor tests", "refactor"),
        # `set up` / `setup` as a leading verb outside a Setup phase heading.
        ("- [ ] T001 Set up CI", "setup"),
        ("- [ ] T001 Setup the database", "setup"),
    ],
)
def test_heuristic_kinds(row: str, kind: str) -> None:
    assert _one(row).kind == kind


def test_polish_phase_is_not_docs() -> None:
    task = _one("- [ ] T001 Tighten error messages in the loader",
                phase="## Phase 9 — Polish & Cross-Cutting")
    assert task.kind == "code"


def test_setup_phase_is_setup() -> None:
    assert _one("- [ ] T001 Create the package layout", phase="## Phase 1 — Setup").kind == "setup"


def test_review_is_never_inferred() -> None:
    rows = [
        "- [ ] T001 Review the PR checklist",
        "- [ ] T001 review",
        "- [ ] T001 Code review: tighten the parser",
        "- [ ] T001 Add a reviewer field to the model — `src/app/model.py`",
    ]
    assert all(_one(r).kind != "review" for r in rows)


def test_kind_marker_wins_and_is_stripped() -> None:
    task = _one("- [ ] T001 [kind:refactor] Add code review checklist — `src/a.py`")
    assert task.kind == "refactor"
    assert task.kind_source == "marker"
    assert "[kind:" not in task.description


def test_kind_marker_inside_backticks_is_ignored() -> None:
    task = _one("- [ ] T001 Parse the `[kind:docs]` marker in the loader — `src/a.py`")
    assert task.kind == "code"


def test_intent_verify_is_test() -> None:
    task = _one("- [ ] T001 [intent:verify] Check the quickstart on a clean checkout")
    assert task.kind == "test"
    assert task.kind_source == "intent"


@pytest.mark.parametrize("marker", ["[kind:review]", "[kind:bogus]"])
def test_kind_marker_must_name_an_implementer_kind(marker: str) -> None:
    with pytest.raises(TasksParseError, match="kind"):
        _one(f"- [ ] T001 {marker} Do the thing")


def test_two_kind_markers_rejected() -> None:
    with pytest.raises(TasksParseError, match="kind"):
        _one("- [ ] T001 [kind:code] [kind:docs] Do the thing")


def test_kind_marker_is_case_insensitive() -> None:
    assert _one("- [ ] T001 [kind:Docs] Add code review checklist").kind == "docs"
