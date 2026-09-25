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
