"""`declared_paths` reads the declaration clause, not the whole row.

The task-row grammar both templates publish is:

    - [ ] [ID] [P?] [Story?] [needs:IDs?] [intent:change|verify] Description — `file/path.ext`

`declared_paths` documented itself as reading "the `path` clauses at the end of its row"
and then scanned the entire row. A description legitimately quotes paths, symbols and
identifiers the task does not write, so every one of them became a file the task had to
create. Two things broke at once, in opposite directions:

  - `pipeline.implement` rejected finished work with "declared output(s) not touched",
    naming a token from the prose;
  - `graph.build` created file nodes for those tokens and inferred conflicts between
    tasks that merely mentioned the same noun, which pushed genuinely parallel rows into
    separate waves.

In one real feature 22 of 93 rows carried 42 such tokens — `robots.txt` in a task about
respecting it, `data-model.md` in a task implementing it, `Citation.id` naming a field.
"""

import pytest

from dkify.graph.build import declared_paths


def test_prose_paths_are_not_declared_outputs():
    row = (
        "- [ ] T038 [US4] [intent:change] Source policy: allowlist by class, respect "
        "`robots.txt` and published terms, log every refusal "
        "— `scripts/snapshot/source-policy.ts`"
    )
    assert declared_paths(row) == ["scripts/snapshot/source-policy.ts"]


def test_em_dash_inside_the_description_is_not_the_separator():
    """The last separator introducing a backtick span wins, not the first."""
    row = (
        "- [ ] T001 [intent:change] Golden harness. List the rules in the file header "
        "— a reader must be able to see what was excluded from the comparison "
        "— `portfolio-dashboard/scripts/route-golden.ts`"
    )
    assert declared_paths(row) == ["portfolio-dashboard/scripts/route-golden.ts"]


def test_several_declared_outputs_are_all_read():
    row = (
        "- [ ] T055 [intent:change] Emit the corpus per `contracts/evidence-corpus.md` "
        "— `src/lib/data/evidence/generated/index.ts`, "
        "`src/lib/data/evidence/generated/changes.ts`"
    )
    assert declared_paths(row) == [
        "src/lib/data/evidence/generated/index.ts",
        "src/lib/data/evidence/generated/changes.ts",
    ]


def test_a_row_with_no_declaration_declares_nothing():
    """`[intent:verify]` rows inspect without writing, and must not be forced to."""
    assert declared_paths("- [ ] T009 Refactor the thing, no declared output") == []


def test_dotted_identifiers_in_prose_are_not_files():
    row = (
        "- [ ] T018 [intent:change] Every `Citation.id` is unique and every span "
        "non-empty — `src/lib/data/evidence/corpus.test.ts`"
    )
    assert declared_paths(row) == ["src/lib/data/evidence/corpus.test.ts"]


def test_scoped_package_names_in_prose_are_not_files():
    row = (
        "- [ ] T004 [intent:change] Add `@aws-sdk/client-s3` as a dependency "
        "— `portfolio-dashboard/package.json`"
    )
    assert declared_paths(row) == ["portfolio-dashboard/package.json"]


def test_ascii_separators_still_parse():
    """Older hand-written task files use `--` and `-` rather than an em dash."""
    assert declared_paths("- [ ] T010 Do a thing -- `src/a.ts`") == ["src/a.ts"]


def test_shell_commands_in_the_clause_are_still_excluded():
    """The `_NOT_A_PATH` guard keeps working inside the declaration clause."""
    row = "- [ ] T020 [intent:verify] Gate A — `npm run test`, `.dk/specs/x/memory/changelog.md`"
    assert declared_paths(row) == [".dk/specs/x/memory/changelog.md"]


# ---------- #267: a wrapped row declares what its continuation line says ----------

WRAPPED = (
    "## Phase 1 — Build\n\n"
    "- [ ] T001 Build the blog index page and move the six existing posts into\n"
    "  their new home under the public tree —\n"
    "  `public/blog/` and `src/blog/index.ts`\n"
    "  - note: the old `legacy/blog.ts` stays for now\n"
    "- [ ] T002 [needs:T001] One-line row — `src/b.ts`\n"
)


def test_a_wrapped_rows_declaration_clause_is_read(tmp_path):
    """#267 (09-24). `declared_paths()` saw only a row's first line, so a row whose output
    clause wrapped declared NOTHING and was held to no output at all. The continuation
    lines are part of the row for the engine and the graph alike; a nested sub-bullet is
    not."""
    from dkify.graph.build import declared_paths, parse_tasks
    from dkify.graph.fingerprint import parse_rows
    from dkify.pipeline.implement import pending_tasks

    rows = parse_rows(WRAPPED)
    assert [r.task_id for r in rows] == ["T001", "T002"]
    assert declared_paths(rows[0].rest) == ["public/blog/", "src/blog/index.ts"]
    assert "legacy/blog.ts" not in rows[0].text

    d = tmp_path / ".dk" / "specs" / "001-x"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text(WRAPPED)
    description = dict(pending_tasks(tmp_path, "001-x"))["T001"]
    assert declared_paths(description) == ["public/blog/", "src/blog/index.ts"]

    nodes, edges, _ = parse_tasks(WRAPPED, feature="001-x")
    writes = sorted(e.to for e in edges if e.frm.endswith("/T001") and e.type == "touches-file")
    assert writes == ["file:public/blog/", "file:src/blog/index.ts"]
    label = next(n.label for n in nodes if n.id.endswith("/T001"))
    assert label.endswith("under the public tree")


def test_the_graph_parser_version_moved_with_the_row_grammar():
    """A graph built by the first-line-only parser must read as stale once."""
    from dkify.graph.fingerprint import GRAPH_PARSER
    assert GRAPH_PARSER == "dk.graph.parser.3"


#: The #427 reviewer's fixture: indented PROSE under a row, with a backticked path.
PROSE_UNDER_A_ROW = (
    "- [ ] T010 Add the index — `src/index.py`\n"
    "  Note: do not touch `src/db.py`; T011 owns it\n"
    "- [ ] T011 Migrate the database — `src/db.py`\n"
)


def test_indented_prose_under_a_row_is_not_a_declared_output():
    """#427 review. Folding every indented line into the row read "do not touch
    `src/db.py`" as a declared output of T010 — the #226 false rejection, back again. A
    continuation counts only when it continues the declaration clause."""
    from dkify.graph.build import declared_paths, parse_tasks
    from dkify.graph.fingerprint import parse_rows

    rows = parse_rows(PROSE_UNDER_A_ROW)
    assert declared_paths(rows[0].rest) == ["src/index.py"]
    assert rows[0].continuation == ""
    _nodes, edges, _ = parse_tasks(PROSE_UNDER_A_ROW, feature="001-x")
    assert not [e for e in edges if e.type == "conflicts-with"]


def test_a_clause_that_continues_with_a_separator_or_path_is_folded():
    from dkify.graph.build import declared_paths
    from dkify.graph.fingerprint import parse_rows

    text = ("- [ ] T001 Write two things — `src/a.py`,\n"
            "  `src/b.py`\n"
            "- [ ] T002 Write a thing\n"
            "  — `src/c.py`\n"
            "- [ ] T003 Write things — `src/d.py` and\n"
            "  `src/e.py`\n")
    assert [declared_paths(r.rest) for r in parse_rows(text)] == [
        ["src/a.py", "src/b.py"], ["src/c.py"], ["src/d.py", "src/e.py"]]


MID_SENTENCE = "- [ ] T001 Move the six posts into\n  their new home — `public/blog/`\n"


def test_a_row_wrapped_mid_sentence_keeps_its_clause():
    """#427 re-review. Round 1 folded only clause continuations, so a row wrapped before
    it reached its ` — ` separator declared nothing again. Until the separator, every
    indented line is the row."""
    from dkify.graph.build import declared_paths
    from dkify.graph.fingerprint import parse_rows

    assert declared_paths(parse_rows(MID_SENTENCE)[0].rest) == ["public/blog/"]


NOTE_UNDER_A_CLAUSELESS_ROW = (
    "- [ ] T010 Refresh the index\n"
    "  Careful — `src/db.py` is owned by T011\n"
    "- [ ] T011 Migrate the database — `src/db.py`\n"
)


@pytest.mark.parametrize("note", [
    "  Careful — `src/db.py` is owned by T011",
    "  Note: `src/db.py` is owned by T011",
    "  keeps `src/db.py` stable — `src/db.py` is owned by T011",
])
def test_a_note_under_a_row_with_no_clause_is_not_its_output(note):
    """#427 re-review round 3. A row with no clause of its own took in the indented note
    below it, so `src/db.py` became T010's declared output — widening path enforcement and
    the swarm conflict sets. A line opening as a note, or carrying its own ` — ` followed
    by more than paths, is not a wrap."""
    from dkify.graph.build import declared_paths, parse_tasks
    from dkify.graph.fingerprint import parse_rows

    text = NOTE_UNDER_A_CLAUSELESS_ROW.replace(
        "  Careful — `src/db.py` is owned by T011", note)
    row = parse_rows(text)[0]
    assert row.continuation == "" and declared_paths(row.rest) == []
    _nodes, edges, _ = parse_tasks(text, feature="001-x")
    assert not [e for e in edges if e.type == "conflicts-with"]
