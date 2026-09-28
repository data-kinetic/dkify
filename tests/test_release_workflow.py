"""Test, then tag: the release workflow's gates, and the PR job that runs the wheel suite.

v3.0.0rc1 and v3.0.0rc2 were burned by tagging first and testing after: the suite was
never run against the non-editable wheel on a PR, and a published tag is never moved.
These tests keep the three repairs from quietly regressing, and run the tag gate's own
shell against a fake `gh` so it is shown to FAIL, not just to exist. [NOLOG]
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
TAG_GATE = "Tag must name a commit a dispatched release run already passed"


def _workflow(name: str) -> dict:
    # BaseLoader keeps the YAML key "on" and every scalar as the literal string.
    return yaml.load((WORKFLOWS / name).read_text(), Loader=yaml.BaseLoader)


def _step(job: dict, name: str) -> tuple[int, dict]:
    return next((i, s) for i, s in enumerate(job["steps"]) if s.get("name") == name)


def test_the_release_wheel_suite_runs_in_parallel_against_the_exact_wheel():
    package = _workflow("release.yml")["jobs"]["package"]
    _, step = _step(package, "Test the exact installed wheel")
    run = step["run"]
    assert '"$RUNNER_TEMP"/release/*.whl pytest pytest-xdist' in run
    assert "install -e 'templates/scaffold-distributor[dev]'" in run
    assert ('env -u PYTHONPATH "$RUNNER_TEMP/wheel-env/bin/python" -m pytest tests/ -q '
            "-n auto --dist worksteal -p no:cacheprovider") in run


def test_a_tag_is_refused_before_anything_is_built_unless_a_dispatch_run_passed_it():
    workflow = _workflow("release.yml")
    assert "workflow_dispatch" in workflow["on"]
    package = workflow["jobs"]["package"]
    assert package["permissions"] == {"contents": "read", "actions": "read"}
    version_at, _ = _step(package, "Tag must match the package version")
    gate_at, gate = _step(package, TAG_GATE)
    build_at, _ = _step(package, "Build source-identified wheel and source archive")
    assert version_at < gate_at < build_at
    assert gate["if"] == "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
    # The only publishing job runs after the package job, so after the gate.
    assert workflow["jobs"]["pilot"]["needs"] == "package"


@pytest.fixture
def run_gate(tmp_path):
    """Run the gate step's own shell, as Actions runs it, with `gh` replaced. [NOLOG]"""
    _, gate = _step(_workflow("release.yml")["jobs"]["package"], TAG_GATE)
    script = tmp_path / "gate.sh"
    script.write_text(gate["run"])
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gh"
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$GH_ARGS"\n'
                    'printf "%s" "$GH_OUT"\nexit "$GH_RC"\n')
    fake.chmod(0o755)

    def run(out: str, rc: int = 0) -> subprocess.CompletedProcess:
        env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                   GH_ARGS=str(tmp_path / "args"), GH_OUT=out, GH_RC=str(rc),
                   GH_REPO="data-kinetic/dkify", RELEASE_TAG="v9.9.9rc1", TAGGED_SHA="a" * 40)
        return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
                              env=env, capture_output=True, text=True, check=False)

    run.args = tmp_path / "args"
    return run


def test_the_tag_gate_fails_when_no_dispatch_run_tested_the_sha(run_gate):
    result = run_gate("")
    assert result.returncode != 0
    assert "gh workflow run release.yml --ref main" in result.stdout
    assert "Never move a published tag" in result.stdout
    query = run_gate.args.read_text()
    assert f"head_sha={'a' * 40}" in query
    assert "event=workflow_dispatch" in query and "status=success" in query
    assert "repos/data-kinetic/dkify/actions/workflows/release.yml/runs" in query


def test_the_tag_gate_fails_closed_when_the_run_history_cannot_be_read(run_gate):
    assert run_gate("https://example.test/run/1", rc=1).returncode != 0


def test_the_tag_gate_passes_a_sha_a_dispatch_run_tested(run_gate):
    result = run_gate("https://github.com/data-kinetic/dkify/actions/runs/1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "was tested by https://github.com/data-kinetic/dkify/actions/runs/1" in result.stdout


def test_pull_requests_run_the_whole_suite_against_the_installed_wheel():
    workflow = _workflow("ci.yml")
    assert "pull_request" in workflow["on"]
    build = workflow["jobs"]["wheel-build"]
    assert "scripts/build-release.py" in _step(build, "Build the release wheel")[1]["run"]
    wheel = workflow["jobs"]["wheel"]
    assert wheel["needs"] == "wheel-build" and "if" not in wheel
    assert wheel["strategy"]["matrix"]["shard"] == ["1", "2", "3", "4", "5", "6"]
    install = _step(wheel, "Install the exact wheel, non-editable")[1]["run"]
    assert '"$RUNNER_TEMP"/release/*.whl pytest pytest-xdist' in install
    assert "install -e 'templates/scaffold-distributor[dev]'" in install
    test = _step(wheel, "Test against the installed wheel")[1]["run"]
    assert test.startswith('env -u PYTHONPATH "$RUNNER_TEMP/wheel-env/bin/python" -m pytest tests/')
    assert "--shard=${{ matrix.shard }}/6" in test
