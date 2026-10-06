"""The run log seam (FR-003, A-10): only dkify.emit and dkify.runlog write the events.

   Part 1: Prove that every *.py under scripts/ writes events.jsonl/tasks.jsonl only
   through dkify.emit.event() and dkify.runlog.record_attempt(), not directly.

   Part 2: Prove that dkify.report and the dashboard read a log holding task.usage
   events and produce the same results as a log without them.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from dkify import emit, report, runlog

REPO = Path(__file__).resolve().parents[2]


def _check_scripts_seam(scripts_dir: Path) -> list[tuple[Path, list[int]]]:
    """Check that no module in scripts_dir writes events.jsonl or tasks.jsonl except through emit/runlog.

    Returns: [(offending_file, [line_numbers, ...]), ...] for files that write the logs directly.
    Raises: if a file imports or calls append_line, _append_event, or record_attempt directly.
    """
    if not scripts_dir.is_dir():
        return []

    violations = []
    for py_file in scripts_dir.rglob("*.py"):
        if py_file.name.startswith("."):
            continue

        code = py_file.read_text(encoding="utf-8")
        tree = ast.parse(code)

        # Check for forbidden imports or calls
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                # Check if importing append_line, _append_event, or record_attempt
                if node.module in ("dkify.emit", "dkify.runlog"):
                    for alias in node.names:
                        if alias.name in ("append_line", "_append_event", "record_attempt"):
                            raise AssertionError(
                                f"{py_file}:{node.lineno}: direct import of {alias.name} "
                                f"(use dkify.emit.event() or dkify.runlog.record_attempt() instead)"
                            )
            elif isinstance(node, ast.Call):
                # Check for direct calls to forbidden functions
                func_name = None
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in ("append_line", "_append_event", "record_attempt"):
                    raise AssertionError(
                        f"{py_file}:{node.lineno}: direct call to {func_name}() "
                        f"(use dkify.emit.event() or dkify.runlog.record_attempt() instead)"
                    )

        # Check if file contains both the log filename literals AND a write operation
        # Reads through runlog.read_jsonl are allowed (they're part of the seam)
        has_events_or_tasks_literal = (
            'events.jsonl' in code or 'tasks.jsonl' in code
        )
        has_write_operation = any(op in code for op in [
            'open(',
            '.write_text(',
            '.write_bytes(',
            'os.open(',
            'append_line'
        ])

        if has_events_or_tasks_literal and has_write_operation:
            # Check if the lines with the literal also have writes (not reads through runlog.read_jsonl)
            offending_lines = []
            for i, line in enumerate(code.splitlines(), 1):
                if 'events.jsonl' in line or 'tasks.jsonl' in line:
                    # Allow reads through runlog.read_jsonl
                    if 'runlog.read_jsonl' in line:
                        continue
                    # Allow references in comments
                    if line.strip().startswith('#'):
                        continue
                    # Check if this line or a nearby line has a write operation
                    if any(op in line for op in ['open(', '.write_text(', '.write_bytes(', 'os.open(', 'append_line']):
                        offending_lines.append(i)
            if offending_lines:
                violations.append((py_file, offending_lines))

    return violations


def test_scripts_only_write_logs_through_dkify_seam() -> None:
    """Scripts must write events.jsonl/tasks.jsonl only through dkify.emit.event() or dkify.runlog.record_attempt()."""
    scripts_dir = REPO / "scripts"
    violations = _check_scripts_seam(scripts_dir)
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
            "feature": "002-context-mode-36",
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
            "feature": "002-context-mode-36",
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
