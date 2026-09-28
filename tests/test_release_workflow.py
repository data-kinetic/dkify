"""Test, then tag: the release workflow's gates, and the PR job that runs the wheel suite.

v3.0.0rc1 and v3.0.0rc2 were burned by tagging first and testing after: the suite was
never run against the non-editable wheel on a PR, and a published tag is never moved.
These tests keep the three repairs from quietly regressing, and run the tag gate's own
shell against a fake `gh` so it is shown to FAIL, not just to exist. [NOLOG]
"""
from __future__ import annotations

import json
import os
import shutil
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


SHARDS = ["1", "2", "3", "4", "5", "6"]
GATES = ("Require pinned Goose rendering against the installed wheel",
         "Require offline standalone acceptance for the exact installed wheel")


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def _runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in job["steps"])


def _downloads(job: dict) -> list[str]:
    return [s["with"]["name"] for s in job["steps"]
            if s.get("uses", "").startswith("actions/download-artifact@")]


def test_the_release_suite_runs_in_six_shards_against_the_exact_built_wheel():
    jobs = _workflow("release.yml")["jobs"]
    test = jobs["test"]
    assert _needs(test) == ["build"]
    assert test["strategy"]["matrix"]["shard"] == SHARDS
    assert test["strategy"]["fail-fast"] == "false"
    assert _downloads(test) == ["dkify-candidate-${{ github.sha }}"]
    check_at, check = _step(test, "Check the candidate is the bytes build uploaded")
    install_at, install = _step(test, "Install the exact wheel, non-editable")
    run_at, run = _step(test, "Test the exact installed wheel")
    assert check_at < install_at < run_at
    assert check["run"] == "sha256sum --check SHA256SUMS"
    assert '"$RUNNER_TEMP"/release/*.whl pytest pytest-xdist sqlalchemy jsonschema' in install["run"]
    assert "install -e 'templates/scaffold-distributor[dev]'" in install["run"]
    # The dkify wheel itself is never installed editable, only the distributor template.
    assert install["run"].count("install -e") == 1
    assert run["run"].startswith(
        'env -u PYTHONPATH "$RUNNER_TEMP/wheel-env/bin/python" -m pytest tests/ -q')
    assert "-n auto --dist worksteal -p no:cacheprovider" in run["run"]
    assert run["run"].endswith("--shard=${{ matrix.shard }}/6")


def test_every_release_gate_runs_against_the_same_built_candidate():
    gates = _workflow("release.yml")["jobs"]["gates"]
    assert _needs(gates) == ["build"]
    assert _downloads(gates) == ["dkify-candidate-${{ github.sha }}"]
    install_at, install = _step(gates, "Install the exact wheel, non-editable")
    assert '"$RUNNER_TEMP"/release/*.whl' in install["run"]
    goose_at, goose = _step(gates, GATES[0])
    accept_at, accept = _step(gates, GATES[1])
    assert install_at < goose_at < accept_at
    assert goose["env"] == {"DKIFY_REQUIRE_GOOSE_RENDER": "1"}
    assert "goose/releases/download/v1.50.0/" in goose["run"]
    assert "env -u PYTHONPATH" in goose["run"]
    assert 'env -u PYTHONPATH "$RUNNER_TEMP/wheel-env/bin/python" scripts/verify-installed-standalone.py --expected-sha "$GITHUB_SHA"' in accept["run"]


def test_only_the_build_job_builds_anything():
    jobs = _workflow("release.yml")["jobs"]
    assert "scripts/build-release.py" in _runs(jobs["build"])
    for name, job in jobs.items():
        if name == "build":
            continue
        runs = _runs(job)
        assert "build-release.py" not in runs and "-m build" not in runs, name
        assert "pip install build" not in runs, name
    # Nothing downstream uploads a candidate of its own; `package` re-uploads the tested
    # candidate with the acceptance record, and `pilot` publishes only that.
    uploads = {name: [s["with"]["name"] for s in job["steps"]
                      if s.get("uses", "").startswith("actions/upload-artifact@")]
               for name, job in jobs.items()}
    assert uploads == {"build": ["dkify-candidate-${{ github.sha }}"],
                       "test": [],
                       "gates": ["dkify-acceptance-${{ github.sha }}"],
                       "package": ["dkify-package-${{ github.sha }}"],
                       "pilot": []}


def test_the_required_package_check_needs_the_build_every_shard_and_every_gate():
    jobs = _workflow("release.yml")["jobs"]
    package = jobs["package"]
    # Ruleset 24096332 requires a check named exactly `package`: no display name may
    # replace the job id, and no other job may report under that name.
    assert "name" not in package
    assert all(job.get("name") != "package" for job in jobs.values())
    assert sorted(_needs(package)) == ["build", "gates", "test"]
    # Runs whatever its needs did, so it reports failure instead of "skipped".
    assert package["if"] == "always()"
    first = package["steps"][0]
    assert first["name"] == "Require build, every shard and every gate to have succeeded"
    assert first["env"] == {"NEEDS": "${{ toJSON(needs) }}"}
    assert _downloads(package) == ["dkify-candidate-${{ github.sha }}",
                                   "dkify-acceptance-${{ github.sha }}"]
    assert jobs["pilot"]["needs"] == "package"
    assert _downloads(jobs["pilot"]) == ["dkify-package-${{ github.sha }}"]


@pytest.mark.skipif(shutil.which("jq") is None, reason="the needs gate runs jq, as the runner does")
@pytest.mark.parametrize("results,passes", [
    ({"build": "success", "test": "success", "gates": "success"}, True),
    ({"build": "success", "test": "failure", "gates": "success"}, False),
    ({"build": "success", "test": "cancelled", "gates": "success"}, False),
    ({"build": "success", "test": "skipped", "gates": "success"}, False),
    ({"build": "failure", "test": "skipped", "gates": "skipped"}, False),
    ({"build": "success", "test": "success", "gates": "cancelled"}, False),
])
def test_the_package_check_fails_unless_every_need_succeeded(tmp_path, results, passes):
    step = _workflow("release.yml")["jobs"]["package"]["steps"][0]
    script = tmp_path / "needs.sh"
    script.write_text(step["run"])
    needs = json.dumps({k: {"result": v, "outputs": {}} for k, v in results.items()})
    result = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
                            env=dict(os.environ, NEEDS=needs),
                            capture_output=True, text=True, check=False)
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


def test_a_tag_is_refused_before_anything_is_built_unless_a_dispatch_run_passed_it():
    workflow = _workflow("release.yml")
    assert "workflow_dispatch" in workflow["on"]
    build = workflow["jobs"]["build"]
    assert build["permissions"] == {"contents": "read", "actions": "read"}
    version_at, _ = _step(build, "Tag must match the package version")
    gate_at, gate = _step(build, TAG_GATE)
    build_at, _ = _step(build, "Build source-identified wheel and source archive")
    assert version_at < gate_at < build_at
    assert gate["if"] == "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
    # The only publishing job runs after `package`, which needs `build`, so after the gate.
    assert workflow["jobs"]["pilot"]["needs"] == "package"


@pytest.fixture
def run_gate(tmp_path):
    """Run the gate step's own shell, as Actions runs it, with `gh` replaced. [NOLOG]"""
    _, gate = _step(_workflow("release.yml")["jobs"]["build"], TAG_GATE)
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
