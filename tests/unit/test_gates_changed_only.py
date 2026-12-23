"""`changed_only` decides *whether* a gate runs, not only what it is given (FR-003, FR-010).

The old behaviour ran the gate with an empty file list and called it a pass, so a run's list could not tell "the gate
judged this" from "the gate had nothing to judge". A skip is now its own outcome, green for the run and honest in the
record.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dkify import gates


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def touch(project: Path, *rels: str) -> None:
    """A changed file exists: `relevant` ignores deletions, because a deleted file is not checkable."""
    for rel in rels:
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")


def run(project: Path, gate: gates.Gate, changed: list[str] | None) -> gates.GateResult:
    results = gates.run_all(project, [gate], run_id="r", changed=changed, context={}, cfg={})
    assert len(results) == 1
    return results[0]


def test_a_gate_whose_scope_matched_nothing_is_skipped_and_does_not_run(project):
    marker = project / "ran"
    gate = gates.Gate("py-only", f"sh -c 'touch {marker}'", changed_only=[".py"])

    touch(project, "docs/readme.md")
    result = run(project, gate, ["docs/readme.md"])

    assert result.outcome == "skipped"
    assert result.reason == "no changed file matches .py"
    assert result.passed, "a skip is green for the run"
    assert not marker.exists(), "a skipped gate must not execute its command"


def test_a_matching_change_runs_the_gate(project):
    marker = project / "ran"
    gate = gates.Gate("py-only", f"sh -c 'touch {marker}'", changed_only=[".py"])

    touch(project, "src/app.py")
    result = run(project, gate, ["src/app.py"])

    assert result.outcome == "pass" and marker.exists()


def test_true_means_any_changed_file(project):
    gate = gates.Gate("any", "true", changed_only=True)

    touch(project, "docs/a.md")
    assert run(project, gate, ["docs/a.md"]).outcome == "pass"
    skipped = run(project, gate, [])
    assert skipped.outcome == "skipped" and skipped.reason == "no changed file matches any changed file"


def test_git_failing_is_a_failure_not_a_skip(project):
    gate = gates.Gate("py-only", "true", changed_only=[".py"])

    result = run(project, gate, None)

    assert result.outcome == "fail" and "refusing green" in result.reason


def test_the_record_keeps_the_skip(project):
    """FR-010: a short gate list must not read as a complete one."""
    touch(project, "docs/a.md")
    record = run(project, gates.Gate("py-only", "true", changed_only=[".py"]), ["docs/a.md"]).record()

    assert record["outcome"] == "skipped"
    assert record["log"] is None and record["command"] == "true", "a skipped gate wrote no log and ran no command"


def test_the_verdict_stays_green_for_skips_and_red_for_a_failure(project):
    skipped = gates.GateResult("a", "skipped", None, 0, None, reason="nothing matched")
    passed = gates.GateResult("b", "pass", 0, 1, None)
    failed = gates.GateResult("c", "fail", 1, 1, None, reason="c: exit 1")

    assert gates.verdict([skipped]) == "pass"
    assert gates.verdict([skipped, passed]) == "pass"
    assert gates.verdict([skipped, failed]) == "fail"


def test_the_line_a_person_reads_says_skipped_and_why(project):
    touch(project, "docs/a.md")
    line = gates._describe(run(project, gates.Gate("py-only", "true", changed_only=[".py"]), ["docs/a.md"]))

    assert "SKIPPED" in line and "no changed file matches .py" in line
