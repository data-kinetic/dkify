"""dkd duplicates the row grammar itself (checkbox, glyph, deferral note, id) because it
cannot import dkify at runtime (`templates/scaffold-distributor/src/dkd/tasks.py`). This
pins the two copies of `TASK_LINE_RE`/`_TASK_RE` together: a case dkify reads one way must
read the same way in dkd, or a graph and a scheduler built from the same file disagree
about what it says."""

import importlib.util
import sys
from pathlib import Path

import pytest

from dkify.graph.fingerprint import parse_rows

SRC = Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src"
if importlib.util.find_spec("dkd") is None:
    sys.path.insert(0, str(SRC))
dkd_tasks = pytest.importorskip("dkd.tasks")

CASES = [
    pytest.param("- [ ] ⏸️ T001 Deferred with a variation selector", id="glyph-with-vs16"),
    pytest.param("- [ ] ⏸ T002 Deferred without a variation selector", id="glyph-no-vs16"),
    pytest.param("- [x] ⏸ T003 Ticked deferral is done, not held", id="ticked-held-row"),
    pytest.param(
        "- [ ] ⏸ T004 (deferred — waiting on ops) Wire RBAC", id="deferral-note-after-glyph"
    ),
    pytest.param(
        "- [ ] T005 (deferred rendering) Lazy images is content, not a note",
        id="deferral-note-without-glyph",
    ),
    pytest.param("- [ ]\tT006 A tab after the checkbox", id="tab-after-checkbox"),
    pytest.param("  - [ ] ⏸ T007 An indented row", id="indented-row"),
    pytest.param("- [X] T008 Uppercase ticked box", id="uppercase-x"),
    pytest.param("- [ ] ⏳ T009 In progress is not held", id="in-progress-glyph"),
    pytest.param("- [ ] ⛔ T010 Blocked without a note", id="blocked-glyph"),
]


def _dkify_row(line: str):
    rows = parse_rows(line)
    if not rows:
        return None
    r = rows[0]
    return r.task_id, r.done, r.held, r.rest


def _dkd_row(line: str):
    m = dkd_tasks._TASK_RE.match(line.strip())
    if m is None:
        return None
    glyph = m.group("glyph")
    rest = m.group("rest")
    if glyph == "⏸":
        rest = dkd_tasks._DEFERRAL_NOTE_RE.sub(r"\g<id>", rest, count=1)
    done = m.group("done").lower() == "x"
    id_match = dkd_tasks._ID_RE.match(rest)
    if id_match is None:
        return None
    task_id = id_match.group("id")
    held = glyph in dkd_tasks._HELD_GLYPHS and not done
    return task_id, done, held, rest


@pytest.mark.parametrize("line", CASES)
def test_dkd_and_dkify_agree_on_task_id_done_held_and_rest(line):
    assert _dkd_row(line) == _dkify_row(line)


@pytest.mark.parametrize("line", [
    "- [ ] ⏸ T005 (deferred — hw) Held",
    "- [ ] ⏸️ T005 Held with a variation selector",
    "- [ ] ⛔ T005 Blocked",
    "- [x] ⏸ T005 Ticked, so not held",
    "- [ ] ⏳ T005 In progress, not held",
])
def test_dkd_and_dkify_refuse_an_explicit_held_task_in_the_same_words(line):
    """M1 is duplicated (dkd cannot import dkify); the refusal must read the same."""
    from dkify.graph.fingerprint import refusal_for

    task = dkd_tasks.parse_tasks_md(line + "\n", feature="x")[0]
    assert dkd_tasks.held_refusal(task) == refusal_for(parse_rows(line), "T005")


# ---------- #427 review: wrapped rows, [needs:] and phase holds read the same in dkd ----------

WRAPPED_FIXTURES = [
    pytest.param("## Phase 1 — Setup\n\n"
                 "- [ ] T001 Do a long thing that wraps\n"
                 "  [kind:docs] [model:cheap] — `docs/a.md`\n"
                 "- [ ] T002 Second\n  ```\n  `src/fake.py`\n  ```\n", id="reviewer-e6"),
    pytest.param("- [ ] T001 [kind:code] [model:cheap] Write two things — `src/a.py`,\n"
                 "  `src/b.py`\n"
                 "- [ ] T002 [needs:T001] Write a thing\n  — `src/c.py`\n"
                 "- [ ] T003 Write things — `src/d.py` and\n  `src/e.py`\n", id="clauses"),
    pytest.param("- [ ] T010 Add the index — `src/index.py`\n"
                 "  Note: do not touch `src/db.py`; T011 owns it\n"
                 "- [ ] T011 [needs:T010] Migrate — `src/db.py`\n", id="prose-under-row"),
    pytest.param("- [ ] T001 [model:cheap] Move the six posts into\n"
                 "  their new home [needs:T000] — `public/blog/`\n"
                 "  Note: keep `legacy/old.md`\n"
                 "- [ ] T000 Seed — `seed.py`\n", id="mid-sentence-wrap"),
    # Notes under clauseless rows moved to tests/fixtures/row_folding_cases.json.
]


@pytest.mark.parametrize("text", WRAPPED_FIXTURES)
def test_dkd_and_dkify_read_wrapped_rows_the_same(text):
    """Identical fixtures through both parsers: the row text, kind marker, model marker,
    declared paths and `[needs:]` agree (dkd's `file_paths` are every span, dkify's graph
    reads the declaration clause — both come from the same folded row)."""
    from dkify.graph.build import declared_paths, parse_tasks

    rows = parse_rows(text)
    tasks = dkd_tasks.parse_tasks_md(text, feature="x")
    assert [r.task_id for r in rows] == [t.task_id for t in tasks]
    nodes, _edges, _ = parse_tasks(text, feature="x")
    by_id = {n.attrs["task_id"]: n for n in nodes if n.type == "task"}
    for row, task in zip(rows, tasks):
        assert dkd_tasks._declared_spans(row.rest) == tuple(declared_paths(row.rest))
        assert task.model_marker == by_id[row.task_id].attrs.get("model")
        from dkify.graph.fingerprint import row_needs
        assert list(task.needs) == row_needs(row.rest)
        assert set(dkd_tasks._declared_spans(row.rest)) <= set(task.file_paths)
        assert ("[kind:docs]" in row.rest) == (task.kind_source == "marker"
                                               and task.kind == "docs")


PHASED = ("## Phase 1 — Setup\n\n- [x] T001 Setup\n\n## Phase 2 — Core\n\n"
          "- [ ] ⏸ T002 (deferred — hw) Held\n- [ ] T003 Same phase\n"
          "- [ ] T004 [needs:T002] Waits\n\n## Phase 3 — Later\n\n- [ ] T005 Later\n")


@pytest.mark.parametrize("task_id", ["T001", "T002", "T003", "T004", "T005"])
def test_dkd_and_dkify_refuse_phase_and_needs_holds_in_the_same_words(task_id):
    from dkify.graph.fingerprint import refusal_for

    tasks = dkd_tasks.parse_tasks_md(PHASED, feature="x")
    assert dkd_tasks.refusal(tasks, task_id) == refusal_for(parse_rows(PHASED), task_id)


# ---------- #427 round 4: ONE table settles row folding, for both parsers ----------

import json as _json

FOLDING = _json.loads((Path(__file__).parent / "fixtures" / "row_folding_cases.json")
                      .read_text(encoding="utf-8"))["cases"]


def _dkd_declared(text: str) -> dict[str, list[str]]:
    """dkd's own reading: its fold, its row grammar, its declaration clause."""
    out: dict[str, list[str]] = {}
    for line, continuation in dkd_tasks._logical_lines(text):
        m = dkd_tasks._TASK_RE.match(line.strip())
        if not m:
            continue
        rest = m.group("rest") + (f" {continuation}" if continuation else "")
        ident = dkd_tasks._ID_RE.match(rest)
        if ident:
            out[ident.group("id")] = list(dkd_tasks._declared_spans(rest)) \
                if dkd_tasks._DECLARATION_RE.search(rest) else []
    return out


@pytest.mark.parametrize("case", FOLDING, ids=[c["id"] for c in FOLDING])
def test_row_folding_table(case):
    """Every row-folding case from #267 and four rounds of #427 review, with the declared
    paths each row must end up with — the same answer from dkify and from dkd."""
    from dkify.graph.build import declared_paths

    dkify = {r.task_id: declared_paths(r.rest) for r in parse_rows(case["text"])}
    assert dkify == case["declared"], case["origin"]
    assert _dkd_declared(case["text"]) == case["declared"], case["origin"]
