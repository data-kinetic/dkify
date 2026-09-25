"""One reading of a tasks.md row, and the two fingerprints built on it.

The graph must go stale when STRUCTURE changes and not when STATE changes; the refinement
certificate must go stale when task CONTENT changes and not when tools annotate it.
"""

import pytest

from dkify.graph.build import task_rows
from dkify.graph.fingerprint import (
    HELD,
    certificate_fingerprint,
    graph_fingerprint,
    legacy_certificate_digest,
    parse_rows,
)
from dkify.pipeline.implement import pending_tasks

BASE = (
    "## Phase 1 — Setup\n\n"
    "- [ ] T001 [P] Build API — `src/api.py`\n"
    "- [ ] T002 [needs:T001] Use API — `src/client.py`\n"
)


def test_checkbox_state_changes_neither_fingerprint():
    ticked = BASE.replace("- [ ] T001", "- [X] T001")
    assert graph_fingerprint(ticked) == graph_fingerprint(BASE)
    assert certificate_fingerprint(ticked) == certificate_fingerprint(BASE)


def test_deferral_glyph_and_note_change_neither_fingerprint():
    deferred = BASE.replace("- [ ] T002", "- [ ] ⏸ T002 (deferred — operator-sign-off)")
    assert graph_fingerprint(deferred) == graph_fingerprint(BASE)
    assert certificate_fingerprint(deferred) == certificate_fingerprint(BASE)


def test_variation_selector_glyph_is_the_same_deferral():
    rows = parse_rows(BASE.replace("- [ ] T002", "- [ ] ⏸️ T002"))
    assert rows[1].status == "deferred" and rows[1].held
    assert graph_fingerprint(BASE.replace("- [ ] T002", "- [ ] ⏸️ T002")) == graph_fingerprint(BASE)


def test_a_model_marker_voids_the_graph_but_not_the_certificate():
    """`[model:]` is `attrs.model` in the graph body, so it is structure there."""
    leading = BASE.replace("T001 [P]", "T001 [model:impl-premium] [P]")
    trailing = BASE.replace("Build API — ", "Build API [model:impl-premium] — ")
    for marked in (leading, trailing):
        assert graph_fingerprint(marked) != graph_fingerprint(BASE)
        assert certificate_fingerprint(marked) == certificate_fingerprint(BASE)


@pytest.mark.parametrize("marker", ["[kind:code]", "[model-auto:flash]", "[reviewer:judge]"])
def test_markers_the_graph_does_not_carry_void_neither(marker):
    """M2. Labels strip these and no attribute holds them, so an edit changes nothing the
    graph says — it must not stale it either."""
    leading = BASE.replace("T001 [P]", f"T001 {marker} [P]")
    trailing = BASE.replace("Build API — ", f"Build API {marker} — ")
    for marked in (leading, trailing):
        assert graph_fingerprint(marked) == graph_fingerprint(BASE)
        assert certificate_fingerprint(marked) == certificate_fingerprint(BASE)


def test_an_ungraphed_marker_quoted_in_backticks_is_content_to_the_graph():
    quoted = BASE.replace("Build API — ", "Build API about `[kind:code]` — ")
    unquoted = BASE.replace("Build API — ", "Build API about — ")
    assert graph_fingerprint(quoted) != graph_fingerprint(unquoted)


def test_needs_voids_the_graph_but_not_the_certificate():
    rewired = BASE.replace("[needs:T001] ", "")
    assert graph_fingerprint(rewired) != graph_fingerprint(BASE)
    assert certificate_fingerprint(rewired) == certificate_fingerprint(BASE)


@pytest.mark.parametrize("edit", [
    lambda t: t.replace("Use API", "Use the API and cache it"),
    lambda t: t.replace("`src/client.py`", "`src/other.py`"),
    lambda t: t.replace(" [P]", ""),
    lambda t: t + "- [ ] T003 Third — `src/c.py`\n",
])
def test_task_content_changes_void_both(edit):
    edited = edit(BASE)
    assert graph_fingerprint(edited) != graph_fingerprint(BASE)
    assert certificate_fingerprint(edited) != certificate_fingerprint(BASE)


def test_markers_inside_backticks_are_content():
    quoted = "- [ ] T001 Document `[needs:T9]` — `docs/a.md`\n"
    empty = "- [ ] T001 Document `` — `docs/a.md`\n"
    assert certificate_fingerprint(quoted) != certificate_fingerprint(empty)


def test_a_deferred_parenthetical_without_the_glyph_is_content():
    a = "- [ ] T010 (deferred rendering) Lazy images — `a.ts`\n"
    b = "- [ ] T010 (deferred loading) Lazy images — `a.ts`\n"
    assert certificate_fingerprint(a) != certificate_fingerprint(b)
    assert parse_rows(a)[0].rest.startswith("T010 (deferred rendering)")


def test_trailing_whitespace_and_crlf_change_neither():
    windows = BASE.replace("\n", "  \r\n")
    assert graph_fingerprint(windows) == graph_fingerprint(BASE)
    assert certificate_fingerprint(windows) == certificate_fingerprint(BASE)


def test_a_plain_file_keeps_its_legacy_digest():
    """Migration: a certificate taken before fingerprints matches a marker-free file as is."""
    plain = "- [x] T001 Build — `a.py`\n- [ ] T002 Use — `b.py`\n"
    assert certificate_fingerprint(plain) == legacy_certificate_digest(plain)


def test_the_graph_fingerprint_is_salted_with_the_parser_version(monkeypatch):
    """A parser change must stale graphs built from identical text by the old parser."""
    import dkify.graph.fingerprint as fp
    before = fp.graph_fingerprint(BASE)
    monkeypatch.setattr(fp, "GRAPH_PARSER", "dk.graph.parser.test")
    assert fp.graph_fingerprint(BASE) != before


def test_parse_rows_keeps_held_rows_visible_and_says_which_are_held():
    text = (
        "- [ ] ⏸ T001 (deferred — hw) A\n- [ ] ⛔ T002 B\n- [ ] ⏳ T003 C\n"
        "- [x] T004 D\n- [x] ⏸ T006 F\n- [ ] T005a bad\nprose\n"
    )
    rows = parse_rows(text)
    assert [(r.task_id, r.done, r.status, r.held) for r in rows] == [
        ("T001", False, "deferred", True),
        ("T002", False, "blocked", True),
        ("T003", False, "in-progress", False),
        ("T004", True, None, False),
        ("T006", True, "deferred", False),
    ]
    assert rows[0].rest == "T001 A"
    assert HELD == frozenset({"deferred", "blocked"})


def test_task_rows_now_sees_a_deferred_row():
    text = "- [ ] ⏸ T001 (deferred — hw) A\n- [ ] T002 B\n"
    assert [r[0] for r in task_rows(text)] == ["T001", "T002"]


def test_a_leading_bom_does_not_swallow_the_first_row():
    """`str.strip()` does not remove U+FEFF, so a `.md` saved with a BOM had its first row
    fail to match `- [ ]` and T001 silently vanished."""
    bommed_row = "﻿- [ ] T001 [P] Build API — `src/api.py`\n"
    plain_row = "- [ ] T001 [P] Build API — `src/api.py`\n"
    assert parse_rows(bommed_row)[0].task_id == "T001"
    assert parse_rows(bommed_row) == parse_rows(plain_row)
    assert graph_fingerprint(bommed_row) == graph_fingerprint(plain_row)
    assert certificate_fingerprint(bommed_row) == certificate_fingerprint(plain_row)


def test_held_rows_are_never_pending(tmp_path):
    d = tmp_path / ".dk/specs/001-x"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(
        "- [ ] ⏸ T001 (deferred — hw) A\n- [ ] ⛔ T002 B\n- [ ] ⏳ T003 C\n- [x] ⏸ T004 D\n"
    )
    assert [t for t, _ in pending_tasks(tmp_path, "001-x")] == ["T003"]


PHASED = (
    "## Phase 1 — Setup\n\n"
    "- [x] T001 Setup — `src/a.py`\n\n"
    "## Phase 2 — Core\n\n"
    "- [ ] ⏸ T002 (deferred — hardware) Held — `src/b.py`\n"
    "- [ ] T003 Same phase, independent — `src/c.py`\n"
    "- [ ] T004 [needs:T002] Waits on the held row — `src/d.py`\n\n"
    "## Phase 3 — Later\n\n"
    "- [ ] T005 Later phase — `src/e.py`\n\n"
    "## Phase 4 — Latest\n\n"
    "- [ ] T006 Latest phase — `src/f.py`\n"
)


def test_a_held_row_holds_every_later_phase_in_sequential_dispatch(tmp_path):
    """#304. `pending_tasks` withheld only the `[needs:]` dependents of a held row, while
    the graph planners follow build.py's phase-order edges and hold every later phase.
    Sequential `implement run` would have run T005 and T006 while Phase 2 was parked.
    Same-phase rows that do not need the held row still run, as in the graph."""
    from dkify.graph.build import parse_tasks
    from dkify.graph.fingerprint import held_back, refusal_for

    rows = parse_rows(PHASED)
    assert [r.phase for r in rows] == ["Setup", "Core", "Core", "Core", "Later", "Latest"]
    assert held_back(rows) == {"T004": ["T002"], "T005": ["T002"], "T006": ["T002"]}

    d = tmp_path / ".dk" / "specs" / "001-x"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(PHASED)
    assert [t for t, _ in pending_tasks(tmp_path, "001-x")] == ["T003"]

    reason = refusal_for(rows, "T005")
    assert reason is not None and "earlier phase" in reason and "T002 ⏸" in reason
    assert refusal_for(rows, "T003") is None

    # The graph agrees: every Phase 3 row depends on every Phase 2 row, T002 included.
    _nodes, edges, _ = parse_tasks(PHASED, feature="001-x")
    assert any(e.frm.endswith("/T005") and e.to.endswith("/T002") and e.source == "inferred"
               for e in edges)


def test_without_a_held_row_phases_hold_nothing(tmp_path):
    """Phase order holds only behind a held row: a plain unticked row in an earlier phase
    runs first in file order, so a sequential walk needs no hold for it."""
    from dkify.graph.fingerprint import held_back

    released = PHASED.replace("- [ ] ⏸ T002 (deferred — hardware) Held", "- [ ] T002 Free")
    assert held_back(parse_rows(released)) == {}
