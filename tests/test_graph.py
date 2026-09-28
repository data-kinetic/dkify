"""`dk-graph` — the dependency model that replaces pattern-matching prose.

Every ordering decision in this harness used to be made by reading text: `dk-swarm`
grepped `tasks.md` for the word "schema" and read the rest of its order out of a prose
paragraph; `dk-stage` grouped by heuristic; `stage-status.md` was parsed by eyeball. None
of those can be checked. These tests pin a model that can.
"""

import hashlib
import json
import subprocess

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.graph import build_graph, load_graph, save_graph, staleness
from dkify.graph.build import declared_paths, parse_tasks
from dkify.graph.model import Diagnostic, Edge, Graph, Node
from dkify.graph.render import to_dot, to_mermaid

runner = CliRunner()


def _graph(text: str, feature: str = "001-x") -> Graph:
    nodes, edges, diags = parse_tasks(text, feature=feature)
    return Graph(nodes=nodes, edges=edges, diagnostics=diags)


def _s(node_ids):
    return [n.split("/")[-1] for n in node_ids]


def _project(tmp_path, monkeypatch, tasks: str, feature: str = "001-x"):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "g", "--ai", "claude", "--no-git", "--profile", "dev"]
    ).exit_code == 0
    d = tmp_path / ".dk" / "specs" / feature
    d.mkdir(parents=True, exist_ok=True)
    (d / "tasks.md").write_text(tasks)
    return tmp_path


# ---------- parsing ----------

def test_declared_and_inferred_edges_are_distinguishable():
    """A user has to be able to see which constraints are theirs and which dkify deduced."""
    g = _graph(
        "- [ ] T001 Base — `a.ts`\n"
        "- [ ] T002 [needs:T001] Next — `b.ts`\n"
        "- [ ] T003 Other — `b.ts`\n"
    )
    declared = [e for e in g.edges if e.type == "depends-on"]
    inferred = [e for e in g.edges if e.type == "conflicts-with"]
    assert all(e.source == "declared" for e in declared)
    assert all(e.source == "inferred" for e in inferred)
    assert inferred and "both write b.ts" in inferred[0].why


def test_two_tasks_writing_one_file_conflict_however_confident_the_P_marker_is():
    """THE POINT. `[P]` is a claim by whoever wrote the row. Two `[P]` tasks touching one
    file corrupt each other in parallel worktrees no matter how it is marked."""
    g = _graph(
        "- [ ] T001 [P] Schema — `src/db.ts`\n"
        "- [ ] T002 [P] Types — `src/db.ts`\n"
    )
    assert _s(g.conflicts("task:001-x/T001")) == ["T002"]
    waves = g.waves()
    assert len(waves) == 2, "two writers of one file shared a wave"


def test_markers_inside_backticks_are_not_read_as_structure():
    """A body documenting its own format must not be parsed as a dependency."""
    g = _graph("- [ ] T001 Document `[needs:T999]` in the guide — `docs/format.md`\n")
    assert g.dependencies("task:001-x/T001") == set()


def test_a_backtick_span_that_is_a_command_is_not_treated_as_a_file():
    """Templates quote commands as well as paths; `make test` as a written file invents
    conflicts that do not exist."""
    g = _graph("- [ ] T001 Run `make test` then edit — `src/a.ts`\n")
    touched = [e.to for e in g.out("task:001-x/T001", "touches-file")]
    assert touched == ["file:src/a.ts"]


def test_the_label_keeps_inline_code():
    """`Add \\`work_item\\` table` loses its subject if inline code is stripped, and the
    label is the only thing a human reads in a wave plan."""
    g = _graph("- [ ] T001 Add `work_item` table (content-addressed) — `src/db.ts`\n")
    assert g.node("task:001-x/T001").label == "Add `work_item` table (content-addressed)"


def test_a_row_without_an_id_is_prose_not_an_error():
    """The shipped template's own Task Format example is exactly such a row."""
    g = _graph("- [ ] [ID] [P?] Description — `file/path.ext`\n- [ ] T001 Real — `a.ts`\n")
    assert [n.id for n in g.of_type("task")] == ["task:001-x/T001"]


def test_a_duplicate_task_id_is_an_error():
    g = _graph("- [ ] T001 One — `a.ts`\n- [ ] T001 Two — `b.ts`\n")
    assert any(d.code == "GRAPH-DUP-ID" for d in g.diagnostics)


def test_a_dependency_on_a_task_that_does_not_exist_is_an_error():
    """The prose section could say anything. A declared edge can be checked."""
    g = _graph("- [ ] T001 [needs:T999] Thing — `a.ts`\n")
    assert any(d.code == "GRAPH-MISSING-DEP" for d in g.diagnostics)


def test_a_suffixed_task_id_is_called_out_not_misattributed():
    """Issue #33. A suffixed id (T033a) is skipped silently today, so a later
    `[needs:T033a]` fails with GRAPH-MISSING-DEP pointing at a task that is visibly in the
    file. It should instead produce a distinct diagnostic naming the offending row."""
    g = _graph(
        "- [ ] T900 A — `x.ts`\n"
        "- [ ] T900a Another — `y.ts`\n"
        "- [ ] T901 [needs:T900a] Third — `z.ts`\n"
    )
    suffixes = [d for d in g.diagnostics if d.code == "GRAPH-TASK-ID-SUFFIX"]
    assert any("T900a" in d.message for d in suffixes), \
        "the suffix diagnostic names the offending id"


# ---------- the queries ----------

def test_waves_respect_declared_order():
    g = _graph(
        "- [ ] T001 Base — `a.ts`\n"
        "- [ ] T002 [needs:T001] Mid — `b.ts`\n"
        "- [ ] T003 [needs:T002] Top — `c.ts`\n"
    )
    assert [_s(w) for w in g.waves()] == [["T001"], ["T002"], ["T003"]]


def test_independent_tasks_share_a_wave():
    g = _graph("- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n- [ ] T003 C — `c.ts`\n")
    assert [_s(w) for w in g.waves()] == [["T001", "T002", "T003"]]


def test_completed_tasks_are_not_scheduled():
    g = _graph("- [x] T001 Done — `a.ts`\n- [ ] T002 [needs:T001] Next — `b.ts`\n")
    assert [_s(w) for w in g.waves()] == [["T002"]]


def test_max_size_caps_a_wave():
    g = _graph("".join(f"- [ ] T00{i} T{i} — `f{i}.ts`\n" for i in range(1, 6)))
    assert all(len(w) <= 2 for w in g.waves(max_size=2))


# ---------- G6: declared edges constrain waves (009 field notes) ----------

def test_declared_edge_lands_the_dependency_in_an_earlier_wave():
    """G6/FR-011, the 009 case. `graph waves` scheduled verify-before-trigger and
    test-before-code WRONG for 009 (T008/T009 in wave 1, T007 in wave 2; T013 in wave 1,
    T012 in wave 2) because file conflicts were the only ordering signal. A declared
    `[needs:]` edge must pull the dependency into an earlier wave — whatever the files
    alone would have done."""
    g = _graph(
        "- [ ] T007 Trigger — `trig.ts`\n"
        "- [ ] T008 [needs:T007] Verify — `verify.ts`\n"
    )
    waves = [_s(w) for w in g.waves()]
    assert waves == [["T007"], ["T008"]], f"verify-before-trigger: {waves}"

    g2 = _graph(
        "- [ ] T012 Ship — `ship.ts`\n"
        "- [ ] T013 [needs:T012] Test — `test.ts`\n"
    )
    assert [_s(w) for w in g2.waves()] == [["T012"], ["T013"]], \
        "test-before-code must follow the declared edge"


def test_absent_declarations_leave_waves_unchanged():
    """G6. Without `[needs:]` the wave planner must behave exactly as before — the
    declared-edge support is additive, never a rewrite of the file-conflict heuristic."""
    g = _graph("- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n- [ ] T003 C — `c.ts`\n")
    assert [_s(w) for w in g.waves()] == [["T001", "T002", "T003"]]

    # Same-file writers still conflict without any declaration (the inferred half).
    g2 = _graph("- [ ] T001 A — `a.ts`\n- [ ] T002 A too — `a.ts`\n")
    assert [_s(w) for w in g2.waves()] == [["T001"], ["T002"]]


def test_declared_edge_to_a_missing_task_is_a_diagnostic():
    """G6. A declared edge to a task that is not in the feature is checked, not trusted —
    the graph says so at build time rather than mid-wave."""
    g = _graph("- [ ] T001 [needs:T999] A — `a.ts`\n")
    assert any(d.code == "GRAPH-MISSING-DEP" for d in g.diagnostics)
    assert g.waves() == [], "unknown prerequisites cannot be scheduled as a final wave"


def test_a_declared_cycle_yields_no_wave_plan_and_a_diagnostic(tmp_path, monkeypatch):
    """G6. A declared cycle is the one ordering that cannot be satisfied; `waves()`
    returns [] and the diagnostic names the loop."""
    g = _graph(
        "- [ ] T001 [needs:T002] A — `a.ts`\n"
        "- [ ] T002 [needs:T001] B — `b.ts`\n"
    )
    assert g.waves() == []
    # parse_tasks carries the edges; the GRAPH-CYCLE diagnostic is raised at the
    # project-level build, where the cycle detector runs over the assembled graph.
    root = _project(
        tmp_path, monkeypatch,
        "- [ ] T001 [needs:T002] A — `a.ts`\n"
        "- [ ] T002 [needs:T001] B — `b.ts`\n",
    )
    full = build_graph(root, feature="001-x")
    cycle = [d for d in full.diagnostics if d.code == "GRAPH-CYCLE"]
    assert cycle, "a declared cycle must be diagnosed"
    assert set(_s(cycle[0].nodes)) == {"T001", "T002"}


def test_a_cycle_produces_no_wave_plan_rather_than_a_guess():
    """Guessing an order out of a contradictory graph would be worse than refusing."""
    g = _graph(
        "- [ ] T001 [needs:T002] A — `a.ts`\n"
        "- [ ] T002 [needs:T001] B — `b.ts`\n"
    )
    assert g.cycles()
    assert g.waves() == []


def test_cycles_are_found_and_reported_once():
    g = _graph(
        "- [ ] T001 [needs:T003] A — `a.ts`\n"
        "- [ ] T002 [needs:T001] B — `b.ts`\n"
        "- [ ] T003 [needs:T002] C — `c.ts`\n"
    )
    cycles = g.cycles()
    assert len(cycles) == 1
    assert set(_s(cycles[0])) == {"T001", "T002", "T003"}


def test_blast_radius_reaches_downstream_tasks():
    """What breaks if I touch this file — the question nothing in the harness could answer."""
    g = _graph(
        "- [ ] T001 Edit it — `src/core.ts`\n"
        "- [ ] T002 [needs:T001] Uses it — `src/a.ts`\n"
        "- [ ] T003 [needs:T002] Uses that — `src/b.ts`\n"
        "- [ ] T004 Unrelated — `src/z.ts`\n"
    )
    assert _s(g.blast_radius("src/core.ts")) == ["T001", "T002", "T003"]


def test_critical_path_is_the_longest_chain():
    g = _graph(
        "- [ ] T001 A — `a.ts`\n"
        "- [ ] T002 [needs:T001] B — `b.ts`\n"
        "- [ ] T003 [needs:T002] C — `c.ts`\n"
        "- [ ] T004 Short — `d.ts`\n"
    )
    assert _s(g.critical_path()) == ["T003", "T002", "T001"]


def test_orphans_are_tasks_the_graph_knows_nothing_about():
    g = _graph("- [ ] T001 Read the docs\n- [ ] T002 Edit — `a.ts`\n")
    assert _s(g.orphans()) == ["T001"]


def test_a_mostly_unconstrained_task_list_says_so(tmp_path, monkeypatch):
    """A wave plan built from a graph that knows almost nothing is a guess wearing a
    topological sort's clothes, and it should not pass silently."""
    root = _project(tmp_path, monkeypatch, "".join(f"- [ ] T00{i} Some work\n" for i in range(1, 6)))
    g = build_graph(root)
    assert any(d.code == "GRAPH-SPARSE" for d in g.diagnostics)


# ---------- persistence ----------

def test_the_graph_file_is_deterministic(tmp_path, monkeypatch):
    """Committed, so it must not churn. Sorted keys, no timestamps in the body."""
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")
    a = json.dumps(build_graph(root).to_dict(), indent=2)
    b = json.dumps(build_graph(root).to_dict(), indent=2)
    assert a == b


def test_staleness_is_detected_by_content_not_mtime(tmp_path, monkeypatch):
    """git does not preserve mtimes across a clone, and a graph that silently answers
    from stale input is exactly how the heuristics it replaces fail."""
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    g = build_graph(root)
    save_graph(root, g)
    assert staleness(root, g) == []

    (root / ".dk" / "specs" / "001-x" / "tasks.md").write_text("- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")
    assert staleness(root, g) == [".dk/specs/001-x/tasks.md"]


def test_a_new_feature_makes_the_graph_stale(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    g = build_graph(root)
    save_graph(root, g)
    d = root / ".dk" / "specs" / "002-y"
    d.mkdir(parents=True)
    (d / "tasks.md").write_text("- [ ] T001 B — `b.ts`\n")
    assert ".dk/specs/002-y/tasks.md" in staleness(root, g)


def test_the_graph_round_trips(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    save_graph(root, build_graph(root))
    loaded = load_graph(root)
    assert _s(loaded.dependencies("task:001-x/T001-x") or loaded.dependencies("task:001-x/T002")) == ["T001"]


# ---------- rendering ----------

def test_mermaid_arrows_point_the_way_work_flows():
    """A reader follows arrows to read an order, which is the opposite of the way a
    dependency points."""
    g = _graph("- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    out = to_mermaid(g)
    assert "task_001_x_T001 --> task_001_x_T002" in out


def test_mermaid_hides_files_by_default():
    """A real feature touches dozens; a node per file is unreadable exactly where a
    diagram is meant to help."""
    g = _graph("- [ ] T001 A — `src/a.ts`\n")
    assert "src/a.ts" not in to_mermaid(g)
    assert "src/a.ts" in to_mermaid(g, show_files=True)


def test_dot_renders():
    g = _graph("- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    assert to_dot(g).startswith("digraph dk {")


# ---------- the CLI ----------

def test_build_then_waves(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch,
             "- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    result = runner.invoke(app, ["graph", "waves", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output.strip()) == [["T001"], ["T002"]]


def test_cycles_exits_non_zero(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch,
             "- [ ] T001 [needs:T002] A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    runner.invoke(app, ["graph", "build"])
    result = runner.invoke(app, ["graph", "cycles"])
    assert result.exit_code == 1
    assert "cycle" in result.output.lower()


def test_strict_refuses_a_stale_graph(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    runner.invoke(app, ["graph", "build"])
    (root / ".dk" / "specs" / "001-x" / "tasks.md").write_text("- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")

    warned = runner.invoke(app, ["graph", "waves"])
    assert warned.exit_code == 0
    assert "stale" in warned.output.lower()

    strict = runner.invoke(app, ["graph", "waves", "--strict"])
    assert strict.exit_code == 1


def test_build_check_fails_when_the_committed_graph_is_out_of_date(tmp_path, monkeypatch):
    """The CI gate: a PR that changes dependency structure must show it."""
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    runner.invoke(app, ["graph", "build"])
    assert runner.invoke(app, ["graph", "build", "--check"]).exit_code == 0

    (root / ".dk" / "specs" / "001-x" / "tasks.md").write_text("- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")
    result = runner.invoke(app, ["graph", "build", "--check"])
    assert result.exit_code == 1
    assert "out of date" in result.output


def test_why_names_the_source_of_each_edge(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch,
             "- [ ] T001 A — `shared.ts`\n"
             "- [ ] T002 [needs:T001] B — `shared.ts`\n")
    runner.invoke(app, ["graph", "build"])
    result = runner.invoke(app, ["graph", "why", "T002"])
    assert result.exit_code == 0, result.output
    assert "declared" in result.output
    assert "both write shared.ts" in result.output


def test_blast_radius_cli(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch,
             "- [ ] T001 A — `core.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    runner.invoke(app, ["graph", "build"])
    result = runner.invoke(app, ["graph", "blast-radius", "core.ts"])
    assert result.exit_code == 0
    assert "T001" in result.output and "T002" in result.output


def test_a_command_refuses_before_the_graph_is_built(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    result = runner.invoke(app, ["graph", "waves"])
    assert result.exit_code == 1
    assert "graph build" in result.output


# ---------- what the consumers were told ----------

def test_dk_swarm_no_longer_tells_the_agent_to_grep_for_the_word_schema(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    from dkify.command_bodies import body as command_body
    body = command_body(root, "dk-swarm").text
    assert "dkify graph waves" in body
    assert 'schema-related keywords' not in body


def test_dk_analyze_runs_the_decidable_checks_first(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    from dkify.command_bodies import body as command_body
    body = command_body(root, "dk-analyze").text
    assert "dkify graph cycles" in body


def test_dk_graph_is_installed_on_a_dev_profile(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    from dkify.command_bodies import body as command_body
    body_command = command_body(root, "dk-graph")
    assert body_command.text
    assert body_command.source == "wheel"
    assert (root / ".claude" / "skills" / "dk-graph" / "SKILL.md").is_file()


# ---------- held rows (⏸ deferred, ⛔ blocked) ----------

def test_a_deferred_row_is_a_held_node_and_its_dependents_wait():
    """`/dk-stage defer` writes `- [ ] ⏸ T001 (deferred — …)`. The row used to vanish, so
    T002's `[needs:T001]` became GRAPH-MISSING-DEP and every planner refused the feature."""
    g = _graph(
        "- [ ] ⏸ T001 (deferred — operator-sign-off) Base — `a.ts`\n"
        "- [ ] T002 [needs:T001] Next — `b.ts`\n"
        "- [ ] T003 Other — `c.ts`\n"
    )
    t1 = g.node("task:001-x/T001")
    assert t1.label == "Base"
    assert t1.attrs["status"] == "deferred"
    assert not [d for d in g.diagnostics if d.code == "GRAPH-MISSING-DEP"]
    assert [_s(w) for w in g.waves()] == [["T003"]]


def test_a_ticked_deferral_is_done_not_held():
    g = _graph("- [x] ⏸ T001 Base — `a.ts`\n- [ ] T002 [needs:T001] Next — `b.ts`\n")
    assert "status" not in g.node("task:001-x/T001").attrs
    assert [_s(w) for w in g.waves()] == [["T002"]]


def test_waves_says_the_remaining_work_is_held_rather_than_done(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch,
             "- [x] T001 A — `a.ts`\n- [ ] ⏸ T002 (deferred — hw) B — `b.ts`\n")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    result = runner.invoke(app, ["graph", "waves"])
    assert result.exit_code == 0, result.output
    assert "held" in result.output and "T002" in result.output
    assert "every task is done" not in result.output


def test_waves_counts_the_tasks_waiting_behind_held_rows(tmp_path, monkeypatch):
    """Parked-but-cheap: the wave table omits tasks behind a held row, so it says so."""
    _project(tmp_path, monkeypatch, (
        "- [ ] ⏸ T005 (deferred — hw) Held — `e.ts`\n"
        "- [ ] T006 Free — `f.ts`\n"
        "- [ ] T008 [needs:T005] Behind — `h.ts`\n"
        "- [ ] T009 [needs:T008] Further — `i.ts`\n"
    ))
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    result = runner.invoke(app, ["graph", "waves"])
    assert result.exit_code == 0, result.output
    assert "2 task(s) wait on held rows: T005 ⏸" in " ".join(result.output.split())


def test_waves_with_only_held_blocked_work_left_is_not_an_error(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, (
        "- [ ] ⛔ T005 Blocked — `e.ts`\n"
        "- [ ] T008 [needs:T005] Behind — `h.ts`\n"
    ))
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    result = runner.invoke(app, ["graph", "waves"])
    assert result.exit_code == 0, result.output
    assert "1 task(s) wait on held rows: T005 ⛔" in " ".join(result.output.split())


def test_waves_without_held_rows_prints_no_held_note(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    assert "wait on held" not in runner.invoke(app, ["graph", "waves"]).output


def test_an_in_progress_row_is_pending_and_dispatchable_in_a_wave():
    """`⏳` is decoration, not a hold: only ⏸/⛔ take a row out of the wave plan."""
    g = _graph("- [ ] ⏳ T001 Base — `a.ts`\n")
    assert "status" not in g.node("task:001-x/T001").attrs
    assert [_s(w) for w in g.waves()] == [["T001"]]


# ---------- declared writes: dotfiles are files (DK-OS-v3 T002 `.gitignore`, T024 `.gitattributes`) ----------

@pytest.mark.parametrize("path", [
    ".gitignore", ".gitattributes", ".github/workflows/x.yml", ".env", ".pre-commit-config.yaml",
    "Makefile", "Dockerfile", "LICENSE",
    "Pipfile", "Vagrantfile", "README", "CHANGELOG", "NOTICE", "AUTHORS",
])
def test_dotfiles_and_well_known_bare_files_are_declared_writes(path):
    assert declared_paths(f"T001 Add it — `{path}`") == [path]


@pytest.mark.parametrize("span", ["./run.sh", "make test", "-x", "T001", ".", "..", "...", "$HOME", "pytest"])
def test_commands_ids_and_dots_are_still_not_paths(span):
    assert declared_paths(f"T001 Run it — `{span}`") == []


def test_two_tasks_writing_gitignore_conflict_and_every_dotfile_is_a_node():
    g = _graph(
        "- [ ] T002 [P] Ignore build output — `.gitignore`\n"
        "- [ ] T024 [P] Ignore caches and pin eol — `.gitignore`, `.gitattributes`\n"
    )
    assert _s(g.conflicts("task:001-x/T002")) == ["T024"]
    assert {e.to for e in g.out("task:001-x/T024", "touches-file")} == {
        "file:.gitignore", "file:.gitattributes"}
    assert len(g.waves()) == 2, "two writers of .gitignore shared a wave"


# ---------- fingerprinted staleness + live state (DK-OS item 19) ----------

TICKABLE = "- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n- [ ] T003 [needs:T001] C — `c.ts`\n"


def test_a_tick_does_not_stale_the_graph_and_the_tick_is_read_live(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, TICKABLE)
    save_graph(root, build_graph(root))
    path = root / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace("- [ ] T001", "- [x] T001"))
    g = load_graph(root)
    assert staleness(root, g) == []
    assert g.node("task:001-x/T001").attrs["done"] is True
    assert [_s(w) for w in g.waves()] == [["T002", "T003"]]


def test_swarm_plan_still_answers_after_a_tick(tmp_path, monkeypatch):
    from dkify.pipeline.swarm import plan_waves
    root = _project(tmp_path, monkeypatch, TICKABLE)
    save_graph(root, build_graph(root))
    path = root / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace("- [ ] T001", "- [x] T001"))
    assert plan_waves(root, feature="001-x", max_workers=4) == [["T002", "T003"]]


def test_graph_check_passes_after_a_tick(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, TICKABLE)
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    path = root / ".dk/specs/001-x/tasks.md"
    path.write_text(path.read_text().replace("- [ ] T002", "- [x] T002"))
    result = runner.invoke(app, ["graph", "build", "--check"])
    assert result.exit_code == 0, result.output


def test_a_needs_edit_still_stales_the_graph(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")
    save_graph(root, build_graph(root))
    (root / ".dk/specs/001-x/tasks.md").write_text(
        "- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    assert staleness(root, load_graph(root)) == [".dk/specs/001-x/tasks.md"]


def test_a_graph_built_by_the_old_parser_is_stale_once_then_fresh(tmp_path, monkeypatch):
    """A pre-PR5 graph recorded a raw sha and missed `.gitignore` writes and held rows.
    Identical tasks.md, different graph: it must read as stale, not fresh."""
    root = _project(tmp_path, monkeypatch, "- [ ] T001 Ignore build output — `.gitignore`\n")
    g = build_graph(root)
    rel = ".dk/specs/001-x/tasks.md"
    g.built_from[rel] = hashlib.sha256((root / rel).read_text().encode()).hexdigest()
    save_graph(root, g)
    assert staleness(root, load_graph(root)) == [rel]
    save_graph(root, build_graph(root))
    assert staleness(root, load_graph(root)) == []


def test_a_deferral_is_state_the_overlay_reads_and_check_agrees(tmp_path, monkeypatch):
    text = "- [ ] T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n- [ ] T003 C — `c.ts`\n"
    root = _project(tmp_path, monkeypatch, text)
    save_graph(root, build_graph(root))
    (root / ".dk/specs/001-x/tasks.md").write_text(
        text.replace("- [ ] T001 A", "- [ ] ⏸ T001 (deferred — operator-sign-off) A"))
    g = load_graph(root)
    assert staleness(root, g) == []
    assert g.node("task:001-x/T001").attrs["status"] == "deferred"
    assert [_s(w) for w in g.waves()] == [["T003"]]
    assert g.to_dict() == build_graph(root).to_dict()  # what `graph build --check` compares


def test_the_live_overlay_treats_a_ticked_deferral_as_done(tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "- [ ] ⏸ T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    save_graph(root, build_graph(root))
    (root / ".dk/specs/001-x/tasks.md").write_text(
        "- [x] ⏸ T001 A — `a.ts`\n- [ ] T002 [needs:T001] B — `b.ts`\n")
    g = load_graph(root)
    assert "status" not in g.node("task:001-x/T001").attrs
    assert [_s(w) for w in g.waves()] == [["T002"]]


# ---------- BOM (controller ruling B) ----------

def test_a_bom_prefixed_tasks_file_does_not_lose_its_first_row():
    """`fingerprint.parse_rows` already strips a leading BOM; `parse_tasks` called
    `match_row` per line directly and missed it, so a BOM-prefixed T001 vanished."""
    g = _graph("﻿- [ ] T001 A — `a.ts`\n- [ ] T002 B — `b.ts`\n")
    assert _s([n.id for n in g.of_type("task")]) == ["T001", "T002"]


# ---------- routing markers stripped from labels (controller ruling C) ----------

def test_kind_model_auto_and_reviewer_markers_are_stripped_from_the_label():
    g = _graph("- [ ] T001 [kind:docs] [reviewer:judge] Write docs — `README.md`\n")
    assert g.node("task:001-x/T001").label == "Write docs"


def test_a_routing_marker_inside_backticks_in_the_description_is_preserved():
    g = _graph("- [ ] T001 Show `[kind:docs]` example — `README.md`\n")
    assert g.node("task:001-x/T001").label == "Show `[kind:docs]` example"


# ---------- PR5 final wave: overlay robustness and label edges ----------

def test_the_overlay_takes_the_first_row_of_a_duplicated_id(tmp_path, monkeypatch):
    """F3(a). `parse_tasks` built the node from the FIRST row (the rest are GRAPH-DUP-ID);
    the live overlay must read that same row, not whichever came last."""
    from dkify.graph import build_graph, load_graph, save_graph

    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n- [x] T001 Again — `b.ts`\n")
    save_graph(root, build_graph(root))
    assert load_graph(root).node("task:001-x/T001").attrs["done"] is False


def test_an_undecodable_tasks_md_is_stale_not_a_crash(tmp_path, monkeypatch):
    """F3(b). A tasks.md that is no longer UTF-8 reads as unreadable: the overlay skips it,
    `staleness` reports it, and `plan_waves` refuses through its RuntimeError path."""
    from dkify.graph import build_graph, load_graph, save_graph, staleness
    from dkify.pipeline.swarm import plan_waves

    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    save_graph(root, build_graph(root))
    (root / ".dk/specs/001-x/tasks.md").write_bytes(b"- [ ] T001 A \xff\xfe\n")
    graph = load_graph(root)
    assert graph is not None
    assert staleness(root, graph) == [".dk/specs/001-x/tasks.md"]
    with pytest.raises(RuntimeError, match="stale"):
        plan_waves(root, feature="001-x", max_workers=2)


def test_an_undecodable_graph_file_is_no_graph(tmp_path, monkeypatch):
    from dkify.graph import load_graph

    root = _project(tmp_path, monkeypatch, "- [ ] T001 A — `a.ts`\n")
    (root / ".dk/graph").mkdir(parents=True, exist_ok=True)
    (root / ".dk/graph/graph.json").write_bytes(b"\xff\xfe{}")
    assert load_graph(root) is None


def test_a_label_that_starts_with_code_keeps_its_opening_backtick():
    """F3(d). Stripping backticks from the label's ends turned "`foo` does x" into
    "foo` does x"."""
    g = _graph("- [ ] T001 `parse_rows` learns glyphs — `src/a.py`\n")
    assert g.node("task:001-x/T001").label == "`parse_rows` learns glyphs"
