"""The dependency graph: phase-order edges, conflicts, waves, cycles, blast, critical path,
declaration lint. Built from `tasks.parse_text` on every call."""

from __future__ import annotations

import pytest

from dkify import tasks
from dkify.graph import Graph, overlaps


def graph(text: str) -> Graph:
    return Graph(tasks.parse_text(text))


def codes(g: Graph) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for d in g.check():
        found.setdefault(d.code, []).append(d.severity)
    return found


PHASED = """\
## Phase 1 — Setup
- [ ] T001 Setup — `pyproject.toml`
- [ ] T002 [P] Lint config — `ruff.toml`

## Phase 2 — Core
- [ ] T003 Add a — `src/a.py`
- [ ] T004 [P] Add b — `src/b.py`
- [ ] T005 [needs:T003] Add c — `src/c.py`
"""


def test_phase_order_is_structural():
    g = graph(PHASED)
    assert set(g.deps["T003"]) == {"T001", "T002"}
    assert g.deps["T003"]["T001"].source == "inferred"
    assert "phase order" in g.deps["T003"]["T001"].why
    assert g.deps["T005"]["T003"].source == "declared"
    assert g.deps["T001"] == {}


def test_waves_never_cross_a_phase_and_p_is_decoration():
    waves, stuck = graph(PHASED).waves()
    assert waves == [["T001", "T002"], ["T003", "T004"], ["T005"]]
    assert stuck == []


def test_empty_phase_is_skipped_for_phase_order():
    g = graph("## Phase 1\n- [ ] T001 a — `a.py`\n## Phase 2\n## Phase 3\n- [ ] T002 b — `b.py`\n")
    assert set(g.deps["T002"]) == {"T001"}


def test_conflict_splits_a_wave():
    g = graph("- [ ] T001 a — `src/x.py`\n- [ ] T002 b — `src/x.py`\n- [ ] T003 c — `src/y.py`\n")
    assert g.conflicts["T001"] == {"T002": "src/x.py"}
    waves, _ = g.waves()
    assert waves == [["T001", "T003"], ["T002"]]


def test_directory_prefix_conflicts():
    g = graph("- [ ] T001 a — `src/api/`\n- [ ] T002 b — `src/api/refresh.py`\n- [ ] T003 c — `src/other.py`\n")
    assert "T002" in g.conflicts["T001"] and "T001" in g.conflicts["T002"]
    assert "T003" not in g.conflicts["T001"]
    assert overlaps("./src/api/", "src/api/x.py") and not overlaps("src/api", "src/api.py")


def test_max_size_spills_to_the_next_wave():
    text = "".join(f"- [ ] T00{i} t — `f{i}.py`\n" for i in range(1, 6))
    waves, _ = graph(text).waves(2)
    assert waves == [["T001", "T002"], ["T003", "T004"], ["T005"]]


def test_landed_and_held_rows_are_not_emitted_and_held_never_satisfy():
    g = graph("- [x] T001 done — `a.py`\n- [ ] ⏸ T002 later — `b.py`\n- [ ] T003 [needs:T002] c — `c.py`\n"
              "- [ ] T004 [needs:T001] d — `d.py`\n")
    waves, stuck = g.waves()
    assert waves == [["T004"]]
    assert stuck == ["T003"]


def test_cycle_returns_no_waves_and_is_an_error():
    g = graph("- [ ] T001 [needs:T003] a\n- [ ] T002 [needs:T001] b\n- [ ] T003 [needs:T002] c\n- [ ] T004 d\n")
    assert g.cycles() == [["T001", "T003", "T002", "T001"]]
    assert g.waves() == ([], [])
    assert g.critical_path() == []
    assert codes(g)["GRAPH-CYCLE"] == ["error"]


def test_cycle_across_phases_via_a_backward_need():
    g = graph("## Phase 1\n- [ ] T001 [needs:T002] a\n## Phase 2\n- [ ] T002 b\n")
    assert len(g.cycles()) == 1


def test_long_chain_does_not_recurse():
    text = "- [ ] T00001 first\n" + "".join(f"- [ ] T{i:05d} [needs:T{i - 1:05d}] n\n" for i in range(2, 3001))
    g = graph(text)
    assert g.cycles() == []
    assert len(g.critical_path()) == 3000


def test_parser_diagnostics_flow_through_check():
    g = graph("- [ ] T001 [needs:T099] a — `a.py`\n- [ ] T001 dup — `b.py`\n- [ ] T002a suffix — `c.py`\n")
    found = codes(g)
    assert found["GRAPH-MISSING-DEP"] == ["error"]
    assert found["GRAPH-DUP-ID"] == ["error"]
    assert found["GRAPH-TASK-ID-SUFFIX"] == ["error"]
    assert g.missing == {"T001": ["T099"]}
    assert g.waves() == ([], ["T001"])  # a missing dependency can never be satisfied


def test_sparse_and_orphans():
    g = graph("- [ ] T001 a\n- [ ] T002 b\n- [ ] T003 c — `c.py`\n")
    found = codes(g)
    assert found["GRAPH-SPARSE"] == ["warn"]
    assert found["TASK-ORPHAN"] == ["info", "info"]
    assert "GRAPH-SPARSE" not in codes(graph("- [ ] T001 a — `a.py`\n- [ ] T002 b\n"))


def test_task_no_test_lint_is_low_severity_and_area_based():
    g = graph("## Phase 1\n- [ ] T001 Add refresh — `src/refresh.py`\n- [ ] T002 Add login — `src/login.py`\n"
              "- [ ] T003 Write tests for refresh — `tests/test_refresh.py`\n")
    lint = [d for d in g.check() if d.code == "TASK-NO-TEST"]
    assert [(d.severity, d.message.split()[0]) for d in lint] == [("info", "T002")]


def test_blast_follows_dependents_transitively():
    g = graph(PHASED)
    assert g.blast("src/a.py") == {"path": "src/a.py", "direct": ["T003"], "dependents": ["T005"],
                                   "tasks": ["T003", "T005"]}
    assert g.blast("ruff.toml")["dependents"] == ["T003", "T004", "T005"]
    assert g.blast("src/")["direct"] == ["T003", "T004", "T005"]
    assert g.blast("nowhere.py")["tasks"] == []


def test_critical_path_and_exclude():
    g = graph(PHASED)
    assert g.critical_path() == ["T001", "T003", "T005"]
    assert g.critical_path({"T001", "T002"}) == ["T003", "T005"]


def test_why_explains_edges():
    info = graph(PHASED).why("T005")
    assert [(d["dep"], d["source"]) for d in info["depends_on"]] == [("T001", "inferred"), ("T002", "inferred"),
                                                                     ("T003", "declared")]
    assert info["dependents"] == []
    assert info["files"] == ["src/c.py"]


def test_no_test_lint_accepts_a_row_that_declares_its_own_tests():
    """tilly-tally feedback #2: rows carrying their own test file are covered."""
    from dkify.graph import Graph as build
    from dkify.tasks import parse_text

    tf = parse_text("## Phase 2 — Core\n"
                    "- [ ] T002 Add money parsing — `src/tally/money.py`, `src/tally/currencies.py`, `tests/test_money.py`\n"
                    "- [ ] T003 Write tests for the ledger — `tests/test_ledger.py`\n"
                    "- [ ] T004 [needs:T003] Add the ledger — `src/tally/ledger.py`\n"
                    "- [ ] T005 Add the report — `src/tally/report.py`\n")
    codes = {(d.code, d.message.split()[0]) for d in build(tf).check()}
    assert ("TASK-NO-TEST", "T002") not in codes
    assert ("TASK-NO-TEST", "T004") not in codes
    assert ("TASK-NO-TEST", "T005") in codes


def test_backticked_path_with_spaces_is_a_file_and_a_rejected_span_is_reported():
    ok = tasks.parse_text("- [ ] T001 Notes — `docs/my notes.md`, `src/My Dir/`\n")
    assert ok.rows[0].files == ["docs/my notes.md", "src/My Dir/"]
    bad = graph("- [ ] T001 Notes — `docs/a|b.md`\n")
    found = [d for d in bad.check() if d.code == "TASK-PATH"]
    assert len(found) == 1 and "docs/a|b.md" in found[0].message and found[0].line == 1
    assert not any(d.code == "TASK-PATH" for d in graph("- [ ] T001 Run — `pytest -q`\n").check())


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: NOTICE is not in tasks.BARE_FILES (#838)")
def test_notice_is_a_declared_bare_file():
    rejected: list[str] = []
    _, files = tasks.declared_files("Do x — `NOTICE`", rejected)
    assert files == ["NOTICE"]
    assert rejected == []


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: looks_like_path does not drop a leading ./ (#838)")
def test_a_leading_dot_slash_is_dropped_from_a_declared_path():
    rejected: list[str] = []
    _, files = tasks.declared_files("Do x — `./NOTICE`, `./src/a.py`", rejected)
    assert files == ["NOTICE", "src/a.py"]
    assert rejected == []


def test_commands_options_and_absolute_paths_are_still_not_declared():
    """Control: the ./ and NOTICE changes must not make commands, options, variables or absolute paths declarable."""
    for span in ("./gradlew test", "-v", "$HOME/x", "VAR=1", "/abs/p"):
        _, files = tasks.declared_files(f"Do x — `{span}`", [])
        assert files == [], span
