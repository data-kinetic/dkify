"""T033 — tasks.md parser coverage."""

from __future__ import annotations

import pytest

from dkd.tasks import TasksParseError, parse_tasks_md


def test_parses_minimal_row() -> None:
    text = "## Phase 1 — Setup\n- [ ] T001 Do a thing — `src/foo.py`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert len(tasks) == 1
    t = tasks[0]
    assert t.task_id == "T001"
    assert "Do a thing" in t.description
    assert "src/foo.py" in t.file_paths
    assert not t.parallelizable
    assert t.kind == "setup"
    assert t.done is False


def test_extracts_all_marker_types() -> None:
    text = (
        "## Phase 3 — US-1 Routing CLI (P1)\n"
        "- [ ] T010 [P] [US1] [model:qwen-coder-480b] [reviewer:gpt-5.4-reviewer] "
        "Implement `src/dkd/foo.py`.\n"
    )
    tasks = parse_tasks_md(text, feature="x")
    t = tasks[0]
    assert t.parallelizable is True
    assert t.story_label == "US1"
    assert t.model_marker == "qwen-coder-480b"
    assert t.reviewer_marker == "gpt-5.4-reviewer"
    assert "src/dkd/foo.py" in t.file_paths


def test_done_checkbox_recognized() -> None:
    text = "## Phase 1 — Setup\n- [x] T001 Already done — `a.py`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert tasks[0].done is True


def test_two_model_markers_rejected() -> None:
    text = "## Phase 1 — Setup\n- [ ] T001 [model:a] [model:b] Ambiguous — `a.py`.\n"
    with pytest.raises(TasksParseError, match="ambiguous"):
        parse_tasks_md(text, feature="x")


def test_duplicate_task_id_rejected() -> None:
    text = (
        "## Phase 1 — Setup\n"
        "- [ ] T001 First — `a.py`.\n"
        "- [ ] T001 Second — `b.py`.\n"
    )
    with pytest.raises(TasksParseError, match="duplicate"):
        parse_tasks_md(text, feature="x")


def test_phase_kind_inference() -> None:
    text = (
        "## Phase 1 — Setup\n"
        "- [ ] T001 Bootstrap — `a.py`.\n"
        "## Phase 10 — Polish & Cross-Cutting\n"
        "- [ ] T010 Author README — `README.md`.\n"
        "## Phase 3 — US-1 Stuff (P1)\n"
        "- [ ] T020 Refactor the parser — `parser.py`.\n"
        "- [ ] T021 Implement tests for foo — `tests/test_foo.py`.\n"
    )
    tasks = {t.task_id: t for t in parse_tasks_md(text, feature="x")}
    assert tasks["T001"].kind == "setup"
    assert tasks["T010"].kind == "docs"
    assert tasks["T020"].kind == "refactor"
    assert tasks["T021"].kind == "test"


def test_lines_without_task_id_ignored() -> None:
    text = (
        "## Phase 1 — Setup\n"
        "- [ ] regular bullet without an id\n"
        "- [ ] T001 Real task — `a.py`.\n"
    )
    tasks = parse_tasks_md(text, feature="x")
    assert [t.task_id for t in tasks] == ["T001"]


def test_phase_title_must_be_setup_not_merely_contain_it() -> None:
    """`\\bset\\s?up\\b` searched the whole label, so "Account setup" phases sent every
    row to the setup (flash) route. Only a phase whose TITLE is Setup counts."""
    text = (
        "## Phase 3 — Account setup (P1)\n"
        "- [ ] T001 Wire up the signup form — `src/signup.py`.\n"
    )
    tasks = parse_tasks_md(text, feature="x")
    assert tasks[0].kind != "setup"


def test_phase_titled_setup_is_still_setup() -> None:
    # A neutral verb, so the phase heading — not the leading-verb rule — decides (#277).
    text = "## Phase 1 — Setup\n- [ ] T001 Wire the package — `pyproject.toml`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert tasks[0].kind == "setup"
    assert tasks[0].kind_source == "phase"


@pytest.mark.parametrize("dash", ["—", "–", "-", ":"])
def test_a_setup_phase_heading_accepts_every_dash(dash) -> None:
    """LLM-written tasks.md often uses an en dash: "Phase 1 – Setup" was routed as code (#277)."""
    text = f"## Phase 1 {dash} Setup\n- [ ] T001 Wire the package — `pyproject.toml`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert (tasks[0].kind, tasks[0].kind_source) == ("setup", "phase")


@pytest.mark.parametrize("row, kind", [
    ("Implement `src/templates/email.md` renderer", "code"),
    ("Build the prompt library in `templates/commands/dk-plan.md`", "code"),
    ("Write tests for `templates/x.md`", "test"),
    ("Update `docs/guide.md` for the new flag", "docs"),
    ("Fix typos in `README.md`", "docs"),
])
def test_an_explicit_implement_or_test_verb_beats_markdown_paths(row, kind) -> None:
    """#276. Where markdown is code (templates, prompt libraries), "Implement … .md" was
    classed docs by its paths and sent to the cheap docs model. An explicit implement or
    test verb now wins; a docs-only path list with no such verb is still docs."""
    tasks = parse_tasks_md(f"## Phase 2 — Core\n- [ ] T001 {row}.\n", feature="x")
    assert tasks[0].kind == kind


def test_kind_marker_with_a_space_is_rejected_not_silently_ignored() -> None:
    text = "## Phase 1 — Setup\n- [ ] T001 [kind: code] Do a thing — `a.py`.\n"
    with pytest.raises(TasksParseError, match=r"\[kind:<kind>\]"):
        parse_tasks_md(text, feature="x")


def test_kind_marker_with_wrong_case_is_rejected_not_silently_ignored() -> None:
    text = "## Phase 1 — Setup\n- [ ] T001 [Kind:code] Do a thing — `a.py`.\n"
    with pytest.raises(TasksParseError, match=r"\[kind:<kind>\]"):
        parse_tasks_md(text, feature="x")


def test_a_deferred_row_is_parsed_held_and_described_without_its_note() -> None:
    text = (
        "## Phase 2 — Core\n"
        "- [ ] ⏸ T043 (deferred — operator-sign-off) Wire RBAC — `deploy/rbac.yaml`.\n"
        "- [ ] ⛔ T044 Rotate keys — `ops/keys.sh`.\n"
        "- [ ] T045 Next — `src/a.py`.\n"
    )
    tasks = parse_tasks_md(text, feature="x")
    assert [(t.task_id, t.held) for t in tasks] == [("T043", True), ("T044", True), ("T045", False)]
    assert "deferred" not in tasks[0].description
    assert "Wire RBAC" in tasks[0].description


def test_the_phase_scheduler_never_schedules_a_held_row() -> None:
    from dkd.agent.scheduler import plan_waves

    text = "## Phase 1 — Core\n- [ ] ⏸ T001 (deferred — hw) A — `a.py`.\n- [ ] T002 B — `b.py`.\n"
    waves = plan_waves(parse_tasks_md(text, feature="x"), max_parallel=2)
    assert [t.task_id for w in waves for t in w.tasks] == ["T002"]


def test_kind_comes_from_declared_paths_not_quoted_commands() -> None:
    """The spans BEFORE the em dash are prose — commands and symbols the row mentions.
    Only the declaration clause names what the task writes (tasks-template convention)."""
    text = (
        "## Phase 3 — Docs\n"
        "- [ ] T010 Write CONTRIBUTING.md: run `setup-runtime.sh`, then `mypy --strict` "
        "— `CONTRIBUTING.md`\n"
    )
    t = parse_tasks_md(text, feature="x")[0]
    assert (t.kind, t.kind_source) == ("docs", "paths")
    assert t.file_paths == ("setup-runtime.sh", "mypy --strict", "CONTRIBUTING.md")


def test_without_a_declaration_every_span_still_counts() -> None:
    text = "## Phase 3 — Core\n- [ ] T011 Refresh `docs/a.md` and `docs/b.md`\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert (t.kind, t.kind_source) == ("docs", "paths")


def test_an_indented_row_is_parsed_not_dropped() -> None:
    """`_TASK_RE` matched `raw_line` without stripping leading whitespace, so a row
    indented under a list item (or pasted with leading spaces) silently vanished."""
    text = "## Phase 1 — Setup\n  - [ ] ⏸ T006 Deferred and indented — `a.py`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert [t.task_id for t in tasks] == ["T006"]
    assert tasks[0].held is True


def test_a_leading_bom_does_not_swallow_the_first_row() -> None:
    text = "﻿## Phase 1 — Setup\n- [ ] T001 Do a thing — `src/foo.py`.\n"
    tasks = parse_tasks_md(text, feature="x")
    assert [t.task_id for t in tasks] == ["T001"]


def test_an_unticked_in_progress_row_is_not_held() -> None:
    """`⏳` is decoration; only ⏸/⛔ hold a row out of scheduling."""
    text = "## Phase 1 — Core\n- [ ] ⏳ T001 In flight — `a.py`.\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert t.held is False


def test_the_phase_scheduler_still_dispatches_an_in_progress_row() -> None:
    from dkd.agent.scheduler import plan_waves

    text = "## Phase 1 — Core\n- [ ] ⏳ T001 A — `a.py`.\n"
    waves = plan_waves(parse_tasks_md(text, feature="x"), max_parallel=2)
    assert [t.task_id for w in waves for t in w.tasks] == ["T001"]


def test_intent_verify_marker_sets_task_intent() -> None:
    """`Task.intent` is how the implementer prompt (`dkd.agent.prompts.system_prompt`)
    decides whether a task may touch code — it must reach `verify`, not just `kind`."""
    text = "## Phase 2 — Foundational\n- [ ] T001 [intent:verify] Check the thing\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert t.intent == "verify"


def test_intent_defaults_to_change() -> None:
    text = "## Phase 2 — Foundational\n- [ ] T001 Do a thing — `a.py`.\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert t.intent == "change"


def test_intent_change_marker_is_change_not_verify() -> None:
    text = "## Phase 2 — Foundational\n- [ ] T001 [intent:change] Refactor the loader\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert t.intent == "change"


def test_both_intent_markers_present_the_first_one_wins() -> None:
    """Mirrors `dkify.graph.build.task_intent`'s `.search()` — FIRST match outside
    backticks wins. A row carrying both markers must resolve the same way here as it
    does for the engine's own G3 rejection check."""
    phase = "## Phase 2 — Foundational\n"
    text = phase + "- [ ] T001 [intent:change] [intent:verify] Refactor and check\n"
    t = parse_tasks_md(text, feature="x")[0]
    assert t.intent == "change"

    text2 = phase + "- [ ] T001 [intent:verify] [intent:change] Check and refactor\n"
    t2 = parse_tasks_md(text2, feature="x")[0]
    assert t2.intent == "verify"
