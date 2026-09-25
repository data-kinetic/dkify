"""Task rows declare every file their task touches (issue #398).

`dkify graph declarations` warns on a code row with no test and on a new package whose
manifest/tsconfig/`__init__.py` no row declares; `/dk-tasks` asks for those files; and the
longer rows it asks for still parse in all three row parsers.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.graph.build import declared_paths, parse_tasks
from dkify.graph.declarations import check_declarations

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
runner = CliRunner()


def _codes(rows: str, root: Path | None = None) -> list[tuple[str, str]]:
    return [(f.code, f.task) for f in check_declarations(rows, feature="f", root=root)]


# --- the check ---------------------------------------------------------------------


@pytest.mark.parametrize("row", [
    "- [ ] T001 Add the parser — `src/app/parser.py`",
    "- [ ] T001 Add the guard — `apps/api/src/auth/auth.guard.ts`, `apps/api/src/app.module.ts`",
    "- [ ] T001 Add the handler — `internal/handler/handler.go`",
])
def test_code_without_a_test_warns(row, tmp_path):
    (tmp_path / "src/app").mkdir(parents=True)
    (tmp_path / "apps/api/src").mkdir(parents=True)
    assert _codes(row, tmp_path) == [("TASK-NO-TEST", "T001")]


@pytest.mark.parametrize("row", [
    "- [ ] T001 Add the parser — `src/app/parser.py`, `tests/test_parser.py`",
    "- [ ] T001 Add the guard — `apps/api/src/auth/auth.guard.ts`, `apps/api/test/auth/auth.guard.test.ts`",
    "- [ ] T001 Add the view — `web/src/view.tsx`, `web/src/view.spec.tsx`",
    "- [ ] T001 Add the handler — `internal/handler/handler.go`, `internal/handler/handler_test.go`",
])
def test_code_with_its_test_is_ok(row, tmp_path):
    for d in ("src/app", "apps/api/src"):
        (tmp_path / d).mkdir(parents=True)
    assert _codes(row, tmp_path) == []


def test_a_test_declared_by_another_row_for_the_same_file_counts(tmp_path):
    (tmp_path / "src/app").mkdir(parents=True)
    rows = ("- [ ] T001 Write the failing parser tests — `tests/test_parser.py`\n"
            "- [ ] T002 [needs:T001] Implement the parser — `src/app/parser.py`\n")
    assert _codes(rows, tmp_path) == []


def test_a_dependent_kind_test_row_with_a_different_stem_counts(tmp_path):
    """Issue #409: DK-OS-v3's T089 -> T090/T091 — the dependent tests' file names do not
    share the code's stem, so only the `[needs:]` edge shows they belong to it."""
    (tmp_path / "src/app").mkdir(parents=True)
    rows = (
        "- [ ] T089 Add the scheduler — `src/app/scheduler.py`\n"
        "- [ ] T090 [needs:T089] [kind:test] Cover the happy path — `tests/test_scheduler_happy.py`\n"
        "- [ ] T091 [needs:T089] [kind:test] Cover the retry path — `tests/test_scheduler_retry.py`\n"
    )
    assert _codes(rows, tmp_path) == []


def test_several_dependent_test_rows_all_count(tmp_path):
    """Issue #409: T111 -> T112-T114."""
    (tmp_path / "src/app").mkdir(parents=True)
    rows = (
        "- [ ] T111 Add the billing engine — `src/app/billing.py`\n"
        "- [ ] T112 [needs:T111] [kind:test] Cover invoices — `tests/test_billing_invoices.py`\n"
        "- [ ] T113 [needs:T111] [kind:test] Cover refunds — `tests/test_billing_refunds.py`\n"
        "- [ ] T114 [needs:T111] [kind:test] Cover proration — `tests/test_billing_proration.py`\n"
    )
    assert _codes(rows, tmp_path) == []


def test_one_e2e_row_needing_many_code_rows_covers_all_of_them(tmp_path):
    """Issue #409: T131-T139 -> the T141 e2e suite that needs all nine."""
    (tmp_path / "src/app").mkdir(parents=True)
    code_rows = "".join(f"- [ ] T13{n} Add step {n} — `src/app/step{n}.py`\n" for n in range(1, 10))
    needs = ",".join(f"T13{n}" for n in range(1, 10))
    e2e_row = (f"- [ ] T141 [needs:{needs}] [kind:test] Run the end-to-end flow "
               "— `tests/e2e/test_flow.py`\n")
    assert _codes(code_rows + e2e_row, tmp_path) == []


def test_a_test_row_that_does_not_need_the_code_row_still_warns(tmp_path):
    """A `[kind:test]` row elsewhere in the feature grants no coverage unless it directly
    `needs:` the code row."""
    (tmp_path / "src/app").mkdir(parents=True)
    rows = (
        "- [ ] T089 Add the scheduler — `src/app/scheduler.py`\n"
        "- [ ] T090 [kind:test] Cover something unrelated — `tests/test_unrelated.py`\n"
    )
    assert _codes(rows, tmp_path) == [("TASK-NO-TEST", "T089")]


def test_a_dependent_row_declaring_only_test_files_counts_without_the_marker(tmp_path):
    """`[kind:test]` is optional — a row that needs the code and declares only test
    files is read the same way."""
    (tmp_path / "src/app").mkdir(parents=True)
    rows = (
        "- [ ] T089 Add the scheduler — `src/app/scheduler.py`\n"
        "- [ ] T090 [needs:T089] Cover the happy path — `tests/test_scheduler_happy.py`\n"
    )
    assert _codes(rows, tmp_path) == []


@pytest.mark.parametrize("row", [
    "- [ ] T001 Document the API — `docs/api.md`, `README.md`",
    "- [ ] T001 [docs] Explain `src/x.py` in the guide — `docs/guide.md`",
    "- [ ] T001 [kind:docs] Refresh the examples — `examples/demo.py`",
    "- [ ] T001 [intent:verify] Confirm the parser handles BOMs — `src/app/parser.py`",
    "- [ ] T001 Export the parser — `src/app/__init__.py`, `src/app/index.ts`",
    "- [ ] T001 Configure vitest — `vitest.config.ts`, `src/types.d.ts`",
])
def test_docs_verify_and_barrel_rows_do_not_warn(row, tmp_path):
    (tmp_path / "src/app").mkdir(parents=True)
    assert _codes(row, tmp_path) == []


@pytest.mark.parametrize("row", [
    "- [ ] T001 Add the crate — `crates/core/src/lib.rs`",
    "- [ ] T001 Add the service — `services/billing/src/main/java/Billing.java`",
    "- [ ] T001 Add the migration — `db/migrations/0002.sql`, `.github/workflows/ci.yaml`",
])
def test_an_unknown_language_gives_no_warning(row):
    assert _codes(row) == []


def test_a_new_package_without_its_manifest_warns():
    rows = "- [ ] T001 Add the auth package — `packages/auth/src/verify.ts`, `packages/auth/test/verify.test.ts`\n"
    findings = check_declarations(rows, feature="f", root=None)
    assert [(f.code, f.task) for f in findings] == [("TASK-NEW-PKG-NO-MANIFEST", "T001")]
    assert "`packages/auth/package.json`" in findings[0].message


def test_a_manifest_declared_by_any_row_is_enough():
    rows = ("- [ ] T001 Scaffold auth — `packages/auth/package.json`, `packages/auth/tsconfig.json`\n"
            "- [ ] T002 Add verify — `packages/auth/src/verify.ts`, `packages/auth/test/verify.test.ts`\n")
    assert _codes(rows) == []


def test_an_existing_package_is_not_new(tmp_path):
    (tmp_path / "packages/auth").mkdir(parents=True)
    rows = "- [ ] T001 Add verify — `packages/auth/src/verify.ts`, `packages/auth/test/verify.test.ts`\n"
    assert _codes(rows, tmp_path) == []


def test_a_new_python_member_wants_pyproject():
    rows = "- [ ] T001 Add the worker — `services/worker/app/run.py`, `services/worker/tests/test_run.py`\n"
    findings = check_declarations(rows, feature="f", root=None)
    assert [f.code for f in findings] == ["TASK-NEW-PKG-NO-MANIFEST"]
    assert "`services/worker/pyproject.toml`" in findings[0].message


def test_a_new_typescript_package_without_tsconfig_warns():
    """DK-OS-v3 T020: eleven package.json rows, no tsconfig, `.ts` code added later."""
    rows = ("- [ ] T001 Scaffold auth — `packages/auth/package.json`\n"
            "- [ ] T002 Add verify — `packages/auth/src/verify.ts`, `packages/auth/test/verify.test.ts`\n")
    assert _codes(rows) == [("TASK-NEW-PKG-NO-TSCONFIG", "T001")]


def test_a_new_python_package_under_src_wants_init(tmp_path):
    (tmp_path / "src").mkdir()
    rows = "- [ ] T001 Add the store — `src/newpkg/store.py`, `tests/test_store.py`\n"
    assert _codes(rows, tmp_path) == [("TASK-NEW-PKG-NO-INIT", "T001")]
    with_init = "- [ ] T001 Add the store — `src/newpkg/__init__.py`, `src/newpkg/store.py`, `tests/test_store.py`\n"
    assert _codes(with_init, tmp_path) == []


def test_go_has_no_manifest_check():
    """A new Go package is a directory; go.mod is per module."""
    rows = "- [ ] T001 Add billing — `services/billing/handler.go`, `services/billing/handler_test.go`\n"
    assert _codes(rows) == []


def test_scoped_packages_are_each_their_own_member(tmp_path):
    """Bugbot on #408: `packages/@acme/auth` was read as `packages/@acme`, so an existing
    scope dir hid the warning and every package under the scope collapsed into one."""
    (tmp_path / "packages/@acme/existing").mkdir(parents=True)
    rows = ("- [ ] T001 Add auth — `packages/@acme/auth/src/a.ts`, `packages/@acme/auth/test/a.test.ts`\n"
            "- [ ] T002 Add billing — `packages/@acme/billing/src/b.ts`, `packages/@acme/billing/test/b.test.ts`\n")
    findings = check_declarations(rows, feature="f", root=tmp_path)
    assert [(f.code, f.task) for f in findings] == [
        ("TASK-NEW-PKG-NO-MANIFEST", "T001"), ("TASK-NEW-PKG-NO-MANIFEST", "T002")]
    assert "`packages/@acme/auth/package.json`" in findings[0].message


@pytest.mark.parametrize("config", [
    ("pnpm-workspace.yaml", "packages:\n  - 'modules/*'\n  - '!modules/legacy'\n"),
    ("package.json", '{"workspaces": ["modules/*"]}'),
    ("package.json", '{"workspaces": {"packages": ["modules/**"]}}'),
])
def test_members_come_from_the_workspace_globs(config, tmp_path):
    name, body = config
    (tmp_path / name).write_text(body)
    rows = ("- [ ] T001 Add pay — `modules/pay/src/pay.ts`, `modules/pay/test/pay.test.ts`\n"
            "- [ ] T002 Add api — `packages/api/src/api.ts`, `packages/api/test/api.test.ts`\n")
    # `modules/pay` is a member by the globs; `packages/api` is not one, so no warning.
    assert _codes(rows, tmp_path) == [("TASK-NEW-PKG-NO-MANIFEST", "T001")]


@pytest.mark.parametrize("marker", ["[docs]", "[kind:docs]", "[intent:verify]"])
def test_skipped_rows_raise_no_package_warnings(marker):
    """Bugbot on #408: the skip markers only reached the no-test check."""
    rows = (f"- [ ] T001 {marker} Show usage — `packages/new/src/example.ts`, `src/newpkg/demo.py`\n"
            f"- [ ] T002 {marker} Describe it — `packages/web/package.json`, `packages/web/src/w.ts`\n")
    assert _codes(rows) == []


# --- the CLI -----------------------------------------------------------------------


def _project(tmp_path: Path, rows: str) -> None:
    spec = tmp_path / ".dk" / "specs" / "001-x"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text("## Phase 1 — Setup\n\n" + rows)


def test_cli_reports_warnings_and_exits_zero(tmp_path, monkeypatch):
    _project(tmp_path, "- [ ] T001 Add the parser — `src/parser.py`\n")
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["graph", "declarations", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert [(d["code"], d["task"], d["feature"], d["level"]) for d in data] == [
        ("TASK-NO-TEST", "T001", "001-x", "warn")]


def test_cli_clean_project(tmp_path, monkeypatch):
    _project(tmp_path, "- [ ] T001 Add the parser — `src/parser.py`, `tests/test_parser.py`\n")
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["graph", "declarations", "--feature", "001-x"])
    assert result.exit_code == 0
    assert "Every row" in result.output


# --- the /dk-tasks guidance, and the parsers reading what it asks for --------------

TASKS_BODY = (TEMPLATES / "commands" / "dk-tasks.md").read_text(encoding="utf-8")
AFTER = re.search(r"^\s*After:\s+(- \[ \] T\d+ .+)$", TASKS_BODY, re.MULTILINE).group(1)
AFTER_PATHS = [
    "packages/auth/package.json", "packages/auth/tsconfig.json", "packages/auth/src/index.ts",
    "packages/auth/src/verify.ts", "packages/auth/test/verify.test.ts", "pnpm-workspace.yaml",
]


def test_the_worked_example_passes_the_check():
    before = re.search(r"^\s*Before:\s+(- \[ \] T\d+ .+)$", TASKS_BODY, re.MULTILINE).group(1)
    assert {c for c, _ in _codes(before)} == {"TASK-NO-TEST", "TASK-NEW-PKG-NO-MANIFEST"}
    assert _codes(AFTER) == []


def test_the_graph_reads_the_longer_row():
    assert declared_paths(AFTER) == AFTER_PATHS
    _nodes, edges, diags = parse_tasks(AFTER + "\n", feature="f")
    assert not diags
    assert sorted(e.to for e in edges if e.type == "touches-file") == sorted(
        f"file:{p}" for p in AFTER_PATHS)


def test_dkd_reads_the_longer_row():
    src = TEMPLATES / "scaffold-distributor" / "src"
    if importlib.util.find_spec("dkd") is None:
        sys.path.insert(0, str(src))
    dkd_tasks = pytest.importorskip("dkd.tasks")
    (task,) = dkd_tasks.parse_tasks_md(AFTER + "\n", feature="f")
    assert task.task_id == "T020" and task.parallelizable
    assert list(task.file_paths) == AFTER_PATHS
    assert dkd_tasks._declared_spans(AFTER) == tuple(AFTER_PATHS)


def test_jev_reads_the_longer_row():
    vendored = TEMPLATES / "scripts" / "typesafe"
    if str(vendored) not in sys.path:
        sys.path.insert(0, str(vendored))
    import dk_jev

    row = dk_jev.parse_task_row(AFTER + "\n", "T020")
    assert row is not None and row.files == AFTER_PATHS
    assert row.description == "Scaffold the auth package"


def test_the_dkify_graph_cli_reads_the_longer_row(tmp_path, monkeypatch):
    _project(tmp_path, AFTER + "\n")
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    result = runner.invoke(app, ["graph", "blast-radius", "pnpm-workspace.yaml"])
    assert "T020" in result.output


# --- the rendered command bodies ---------------------------------------------------


def test_rendered_commands_carry_the_guidance(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True, check=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "p", "--ai", "claude", "--profile", "full", "--no-git"])
    assert result.exit_code == 0, result.output
    skills = tmp_path / ".claude" / "skills"
    tasks = " ".join((skills / "dk-tasks" / "SKILL.md").read_text().split())
    analyze = " ".join((skills / "dk-analyze" / "SKILL.md").read_text().split())
    template = " ".join((tmp_path / ".dk" / "templates" / "tasks-template.md").read_text().split())

    assert "Declare every file the task will create or modify" in tasks
    for kind in ("package manifest", "build/type config", "module/barrel",
                 "wiring file", "test file(s)", "generated artefacts", ".dk/memory/stack.md"):
        assert kind in tasks, kind
    assert AFTER in (skills / "dk-tasks" / "SKILL.md").read_text()
    assert "dkify graph declarations --feature <feature>" in analyze
    assert "TASK-NO-TEST" in analyze and "TASK-NEW-PKG-NO-MANIFEST" in analyze
    assert "dkify graph declarations" in template
