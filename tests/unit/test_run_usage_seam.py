"""The run log seam (FR-003, A-10): only dkify.emit and dkify.runlog write the events.

   Part 1: Prove that every *.py under scripts/, and dkify.usage (where scripts/run_usage moved, #615),
   writes events.jsonl/tasks.jsonl only through dkify.emit.event() and dkify.runlog.record_attempt(), not directly.

   Part 2: Prove that dkify.report and the dashboard read a log holding task.usage
   events and produce the same results as a log without them.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from dkify import emit, report, runlog

REPO = Path(__file__).resolve().parents[2]


_LOG_NAMES = ("events.jsonl", "tasks.jsonl")
#: A naming is the file name itself, at the start of the string or after a path separator: another file whose
#: name merely ends the same way (the replay recorder's `compaction-events.jsonl`) is not a run log.
_LOG_NAMING = re.compile(r"(?:^|[/\\])(?:" + "|".join(re.escape(n) for n in _LOG_NAMES) + ")")
_FORBIDDEN = ("append_line", "_append_event", "record_attempt")
_WRITE_MODE_CHARS = set("wax+")


def _docstring_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _is_read_jsonl_arg(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    """True when node is (part of) an argument expression of a read_jsonl(...) call."""
    child = node
    parent = parents.get(id(child))
    while parent is not None:
        if isinstance(parent, ast.Call) and child is not parent.func:
            f = parent.func
            if (isinstance(f, ast.Name) and f.id == "read_jsonl") or (
                isinstance(f, ast.Attribute) and f.attr == "read_jsonl"
            ):
                return True
        child, parent = parent, parents.get(id(parent))
    return False


def _mode_writes(call: ast.Call, positional: int) -> bool:
    mode: ast.AST | None = None
    if len(call.args) > positional:
        mode = call.args[positional]
    for kw in call.keywords:
        if kw.arg == "mode":
            mode = kw.value
    if mode is None:
        return False
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return bool(_WRITE_MODE_CHARS & set(mode.value))
    return True  # a mode we cannot read statically is treated as a write


def _write_lines(tree: ast.AST) -> list[int]:
    """Line numbers of every call or import that can write a file."""
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name):
            name, owner = f.id, None
        elif isinstance(f, ast.Attribute):
            name = f.attr
            owner = f.value.id if isinstance(f.value, ast.Name) else None
        else:
            continue
        if name == "open" and owner == "os":
            hit = bool(node.args or node.keywords)
        elif name == "open" and owner is None and isinstance(f, ast.Name):
            hit = _mode_writes(node, 1)
        elif name == "open" and owner == "io":
            hit = _mode_writes(node, 1)
        elif name == "open":  # Path.open(mode, ...)
            hit = _mode_writes(node, 0)
        elif name == "fdopen":
            hit = _mode_writes(node, 1)
        elif name in ("write_text", "write_bytes"):
            hit = True
        elif owner == "shutil" and (name.startswith("copy") or name == "move"):
            hit = True
        else:
            hit = False
        if hit:
            lines.append(node.lineno)
    return lines


def _check_scripts_seam(scripts_dir: Path) -> list[tuple[Path, list[int]]]:
    """Module-level one-writer scan of scripts_dir.

    A module that names events.jsonl or tasks.jsonl anywhere other than inside the argument of a
    read_jsonl(...) call, and writes any file by any route, is a violation. So is any call or import
    of append_line, _append_event or record_attempt.

    Returns: [(offending_file, [line numbers of the namings and the writes]), ...].
    """
    if not scripts_dir.exists():
        return []

    violations: list[tuple[Path, list[int]]] = []
    for py_file in [scripts_dir] if scripts_dir.is_file() else sorted(scripts_dir.rglob("*.py")):
        if py_file.name.startswith("."):
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        parents = {id(c): p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        docs = _docstring_ids(tree)

        lines: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                lines.update(node.lineno for a in node.names if a.name in _FORBIDDEN)
            elif isinstance(node, ast.Call):
                f = node.func
                fname = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                if fname in _FORBIDDEN:
                    lines.add(node.lineno)

        namings = [
            n.lineno
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and id(n) not in docs
            and _LOG_NAMING.search(n.value)
            and not _is_read_jsonl_arg(n, parents)
        ]
        writes = _write_lines(tree)
        if namings and writes:
            lines.update(namings)
            lines.update(writes)
        if lines:
            violations.append((py_file, sorted(lines)))
    return violations


def test_scripts_only_write_logs_through_dkify_seam() -> None:
    """Scripts, and the usage capture they moved into (src/dkify/usage.py), must write events.jsonl/tasks.jsonl
    only through dkify.emit.event() or dkify.runlog.record_attempt()."""
    usage = REPO / "src" / "dkify" / "usage.py"
    assert usage.is_file()
    violations = _check_scripts_seam(REPO / "scripts") + _check_scripts_seam(usage)
    assert violations == [], f"Direct writes to events.jsonl/tasks.jsonl found: {violations}"


def test_planted_violation_writes_logs_directly() -> None:
    """Planted test: a fake module that writes events.jsonl directly should be caught."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_scripts = Path(tmpdir) / "scripts"
        tmp_scripts.mkdir()

        # Create a fake module that violates the rule
        fake_module = tmp_scripts / "bad_module.py"
        fake_module.write_text("""
import os
from pathlib import Path

def bad_write():
    project = Path("/tmp")
    with open(project / ".dk" / "runs" / "events.jsonl", "a") as f:
        f.write("bad event\\n")
""")

        violations = _check_scripts_seam(tmp_scripts)
        assert len(violations) > 0, "Planted violation should be caught"
        assert fake_module in [v[0] for v in violations]


def _scan_fake(source: str) -> list[tuple[Path, list[int]]]:
    with tempfile.TemporaryDirectory() as tmpdir:
        scripts = Path(tmpdir) / "scripts"
        scripts.mkdir()
        (scripts / "fake.py").write_text(source, encoding="utf-8")
        return [(p.name, lines) for p, lines in _check_scripts_seam(scripts)]


def test_planted_two_line_write_is_caught() -> None:
    found = _scan_fake(
        "from dkify import runlog\n"
        "target = runlog.runs_dir(project) / 'events.jsonl'\n"
        "with open(target, 'a') as fh: fh.write('{}')\n"
    )
    assert found == [("fake.py", [2, 3])]


def test_planted_write_text_on_variable_is_caught() -> None:
    found = _scan_fake(
        "from pathlib import Path\n"
        "NAME = 'tasks.jsonl'\n"
        "Path('x').write_text(NAME)\n"
    )
    assert [n for n, _ in found] == ["fake.py"]


def test_planted_os_open_append_is_caught() -> None:
    found = _scan_fake(
        "import os\n"
        "log = 'run/events.jsonl'\n"
        "fd = os.open(log, os.O_APPEND | os.O_WRONLY)\n"
    )
    assert [n for n, _ in found] == ["fake.py"]


def test_planted_naming_inside_a_longer_string_is_caught() -> None:
    found = _scan_fake(
        "import shutil\n"
        "TMP = '.dk/runs/events.jsonl.tmp'\n"
        "shutil.move(TMP, 'x')\n"
    )
    assert found == [("fake.py", [2, 3])]


def test_another_file_ending_in_events_jsonl_is_not_a_naming() -> None:
    """The replay's recorder file `compaction-events.jsonl` is not the run log; its module writes other files."""
    found = _scan_fake(
        "from pathlib import Path\n"
        "EVENTS_NAME = 'compaction-events.jsonl'\n"
        "SUBTASKS = 'run/subtasks.jsonl'\n"
        "Path('matrix.json').write_text('{}')\n"
    )
    assert found == []


def test_planted_forbidden_import_is_caught() -> None:
    found = _scan_fake("from dkify.emit import append_line\n")
    assert found == [("fake.py", [1])]


def test_allowed_read_jsonl_with_unrelated_write_is_not_flagged() -> None:
    found = _scan_fake(
        '"""Reads events.jsonl through the seam."""\n'
        "import os\n"
        "from dkify import runlog\n"
        "rows = runlog.read_jsonl(runs / 'events.jsonl')\n"
        "with os.fdopen(fd, 'w') as fh:\n"
        "    fh.write('x')\n"
    )
    assert found == []


def test_readers_ignore_task_usage_events() -> None:
    """A-10: verify that dkify.report and dashboard readers ignore task.usage lines (FR-003, A-10)."""
    fixture_path = REPO / "tests" / "fixtures" / "task-usage.v1.json"
    usage_fixture = json.loads(fixture_path.read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_project = Path(tmpdir)
        tmp_project.joinpath(".dk", "runs").mkdir(parents=True, exist_ok=True)

        # Create a twin project without task.usage
        tmp_project_bare = Path(tmpdir) / "bare"
        tmp_project_bare.joinpath(".dk", "runs").mkdir(parents=True, exist_ok=True)

        # Record one attempt in both projects
        attempt_fields = {
            "feature": "004-context-mode-36",
            "task": "T014",
            "outcome": "done",
            "run_id": "20261006T050044-5ebba2",
            "attempt": 1,
            "agent": "claude",
            "duration_ms": 1000,
            "gates": [{"name": "unit", "exit": 0, "passed": True, "ms": 100, "command": "pytest"}]
        }
        runlog.record_attempt(tmp_project, **attempt_fields)
        runlog.record_attempt(tmp_project_bare, **attempt_fields)

        # Append task.usage event to the first project
        emit.configure(json_mode=False, project=tmp_project)
        emit.event(
            "task.usage",
            "T014 usage: 5.76M input (92 uncached), 38k output, 1 compaction",
            schema="dk.task-usage.v1",
            revision=1,
            run_id=usage_fixture["run_id"],
            feature=usage_fixture["feature"],
            task=usage_fixture["task"],
            attempt=usage_fixture["attempt"],
            agent=usage_fixture["agent"],
            agent_session_id=usage_fixture["agent_session_id"],
            context=usage_fixture["context"],
            claude_version=usage_fixture["claude_version"],
            window=usage_fixture["window"],
            model_id=usage_fixture["model_id"],
            models=usage_fixture["models"],
            messages=usage_fixture["messages"],
            tokens=usage_fixture["tokens"],
            usage_source=usage_fixture["usage_source"],
            usage_basis=usage_fixture["usage_basis"],
            compactions=usage_fixture["compactions"],
            extensions=usage_fixture["extensions"],
            context_mode=usage_fixture["context_mode"],
            unmeasured=usage_fixture["unmeasured"]
        )

        # Call review, log_digest, and build_dashboard_data on both projects
        # They should not error and should have the same attempt counts
        review_with = report.review(tmp_project)
        review_bare = report.review(tmp_project_bare)
        assert review_with["attempts"] == review_bare["attempts"] == 1
        assert review_with["tasks"] == review_bare["tasks"] == 1

        log_digest_with = report.log_digest(tmp_project, None, None)
        log_digest_bare = report.log_digest(tmp_project_bare, None, None)
        assert log_digest_with["attempts"] == log_digest_bare["attempts"] == 1

        dashboard_with = report.build_dashboard_data(tmp_project)
        dashboard_bare = report.build_dashboard_data(tmp_project_bare)
        # Both should exist and be dicts (task.usage lines should be ignored)
        assert isinstance(dashboard_with, dict)
        assert isinstance(dashboard_bare, dict)
        assert dashboard_with["schema"] == dashboard_bare["schema"] == "dk.dashboard.v1"


def test_dashboard_works_with_task_usage_subprocess() -> None:
    """Verify dkify report and dashboard CLI commands work over a log with task.usage events."""
    fixture_path = REPO / "tests" / "fixtures" / "task-usage.v1.json"
    usage_fixture = json.loads(fixture_path.read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_project = Path(tmpdir)
        tmp_project.joinpath(".dk", "runs").mkdir(parents=True, exist_ok=True)
        tmp_home = Path(tmpdir) / "home"
        tmp_home.mkdir()

        # Create a minimal dkify project config
        config_path = tmp_project / ".dk" / "config.toml"
        config_path.write_text("[agents]\ndefault = \"test\"\n")

        # Record one attempt
        attempt_fields = {
            "feature": "004-context-mode-36",
            "task": "T014",
            "outcome": "done",
            "run_id": "20261006T050044-5ebba2",
            "attempt": 1,
            "agent": "claude",
            "duration_ms": 1000,
            "gates": [{"name": "unit", "exit": 0, "passed": True, "ms": 100, "command": "pytest"}]
        }
        runlog.record_attempt(tmp_project, **attempt_fields)

        # Append task.usage event
        emit.configure(json_mode=False, project=tmp_project)
        emit.event(
            "task.usage",
            "T014 usage: 5.76M input (92 uncached), 38k output, 1 compaction",
            schema="dk.task-usage.v1",
            revision=1,
            run_id=usage_fixture["run_id"],
            feature=usage_fixture["feature"],
            task=usage_fixture["task"],
            attempt=usage_fixture["attempt"],
            agent=usage_fixture["agent"],
            agent_session_id=usage_fixture["agent_session_id"],
            context=usage_fixture["context"],
            claude_version=usage_fixture["claude_version"],
            window=usage_fixture["window"],
            model_id=usage_fixture["model_id"],
            models=usage_fixture["models"],
            messages=usage_fixture["messages"],
            tokens=usage_fixture["tokens"],
            usage_source=usage_fixture["usage_source"],
            usage_basis=usage_fixture["usage_basis"],
            compactions=usage_fixture["compactions"],
            extensions=usage_fixture["extensions"],
            context_mode=usage_fixture["context_mode"],
            unmeasured=usage_fixture["unmeasured"]
        )

        env = {"DKIFY_HOME": str(tmp_home)}
        env.update({"PWD": str(tmp_project)})

        # Run dkify report review --json from subprocess
        result = subprocess.run(
            [sys.executable, "-m", "dkify", "report", "review", "--json"],
            cwd=str(tmp_project),
            env=env,
            capture_output=True,
            text=True,
            timeout=10
        )
        assert result.returncode == 0, f"dkify report review failed: {result.stderr}"

        # Run dkify dashboard from subprocess (just test that it runs)
        result = subprocess.run(
            [sys.executable, "-m", "dkify", "dashboard"],
            cwd=str(tmp_project),
            env=env,
            capture_output=True,
            text=True,
            timeout=10
        )
        assert result.returncode == 0, f"dkify dashboard failed: {result.stderr}"
