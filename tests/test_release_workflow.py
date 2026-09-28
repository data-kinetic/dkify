"""Test, then tag: the release workflow's gates, and the PR job that runs the wheel suite.

v3.0.0rc1 and v3.0.0rc2 were burned by tagging first and testing after: the suite was
never run against the non-editable wheel on a PR, and a published tag is never moved.
These tests keep the three repairs from quietly regressing, and run the tag gate's own
shell against a fake `gh` so it is shown to FAIL, not just to exist. [NOLOG]
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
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
    assert check["run"].rstrip().endswith("sha256sum --check SHA256SUMS")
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


def test_nothing_lets_a_failed_shard_or_gate_report_success_to_package():
    """`needs.<job>.result` is only honest if a failing job is allowed to fail.

    `continue-on-error` on build, test or gates would make a failed shard report
    `success`; an `if:` on test or gates could skip them, and `always()` on pilot would
    publish past a failed `package`. [NOLOG]
    """
    jobs = _workflow("release.yml")["jobs"]
    for name in ("build", "test", "gates"):
        assert "continue-on-error" not in jobs[name], name
        assert all("continue-on-error" not in step for step in jobs[name]["steps"]), name
    assert "if" not in jobs["test"] and "if" not in jobs["gates"]
    assert "always()" not in jobs["pilot"]["if"]
    assert jobs["pilot"]["if"] == "startsWith(github.ref, 'refs/tags/v') && contains(github.ref, 'rc')"


def test_every_job_has_a_timeout():
    jobs = _workflow("release.yml")["jobs"]
    assert {name: job.get("timeout-minutes") for name, job in jobs.items()} == {
        "build": "20", "test": "30", "gates": "30", "package": "10", "pilot": "10"}


NEEDS_FILTER = 'to_entries[] | select(.value.result != "success") | "\\(.key)=\\(.value.result)"'

# A Python evaluation of the gate's jq, so the gate's shell is exercised even where jq is
# not installed. It answers only the one filter the gate uses, so a changed filter fails
# the test instead of passing unexamined.
FAKE_JQ = f"""#!{sys.executable}
import json, sys
if sys.argv[1:] != ["-r", {NEEDS_FILTER!r}]:
    sys.exit("fake jq: unexpected arguments %r" % (sys.argv[1:],))
for key, value in json.load(sys.stdin).items():
    if value["result"] != "success":
        print(f"{{key}}={{value['result']}}")
"""

# GNU `sha256sum --check`, as the Ubuntu runner has it. macOS's own sha256sum rejects the
# long option, so where the host's is not GNU this stands in for the one form the
# workflow's checks use: `--check FILE`, or `--check` reading stdin.
FAKE_SHA256SUM = f"""#!{sys.executable}
import hashlib, sys
if sys.argv[1:2] != ["--check"] or len(sys.argv) > 3:
    sys.exit("fake sha256sum: unexpected arguments %r" % (sys.argv[1:],))
lines = (open(sys.argv[2]) if len(sys.argv) == 3 else sys.stdin).read().splitlines()
ok = bool(lines)
for line in lines:
    digest, sep, name = line.partition("  ")
    try:
        ok = ok and bool(sep) and hashlib.sha256(open(name, "rb").read()).hexdigest() == digest
    except OSError:
        ok = False
sys.exit(0 if ok else 1)
"""


def _shim(tmp_path: Path, env: dict, name: str, body: str) -> dict:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / name).write_text(body)
    (bin_dir / name).chmod(0o755)
    return dict(env, PATH=f"{bin_dir}{os.pathsep}{env['PATH']}")


def _gnu_sha256sum() -> bool:
    found = shutil.which("sha256sum")
    return bool(found) and "GNU coreutils" in subprocess.run(
        [found, "--version"], capture_output=True, text=True, check=False).stdout


@pytest.mark.parametrize("jq", [
    "python",
    pytest.param("jq", marks=pytest.mark.skipif(shutil.which("jq") is None,
                                                reason="jq not installed; 'python' covers it")),
])
@pytest.mark.parametrize("results,passes", [
    ({"build": "success", "test": "success", "gates": "success"}, True),
    ({"build": "success", "test": "failure", "gates": "success"}, False),
    ({"build": "success", "test": "cancelled", "gates": "success"}, False),
    ({"build": "success", "test": "skipped", "gates": "success"}, False),
    ({"build": "failure", "test": "skipped", "gates": "skipped"}, False),
    ({"build": "success", "test": "success", "gates": "cancelled"}, False),
])
def test_the_package_check_fails_unless_every_need_succeeded(tmp_path, results, passes, jq):
    step = _workflow("release.yml")["jobs"]["package"]["steps"][0]
    assert NEEDS_FILTER in step["run"]
    script = tmp_path / "needs.sh"
    script.write_text(step["run"])
    env = dict(os.environ)
    if jq == "python":
        env = _shim(tmp_path, env, "jq", FAKE_JQ)
    needs = json.dumps({k: {"result": v, "outputs": {}} for k, v in results.items()})
    result = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
                            env=dict(env, NEEDS=needs),
                            capture_output=True, text=True, check=False)
    assert (result.returncode == 0) is passes, result.stdout + result.stderr


CANDIDATE_SUMS = "${{ needs.build.outputs.candidate_sums }}"
PINNED_CHECK = ('test -n "$CANDIDATE_SUMS"\n'
                'echo "$CANDIDATE_SUMS  SHA256SUMS" | sha256sum --check\n'
                'sha256sum --check SHA256SUMS\n')


def test_build_publishes_the_digest_of_the_candidate_checksums():
    build = _workflow("release.yml")["jobs"]["build"]
    assert build["outputs"] == {"candidate_sums": "${{ steps.candidate.outputs.sums }}"}
    build_at, _ = _step(build, "Build source-identified wheel and source archive")
    record_at, record = _step(build, "Record the candidate's digest")
    upload_at = next(i for i, s in enumerate(build["steps"])
                     if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert build_at < record_at < upload_at
    assert record["id"] == "candidate"
    assert record["run"] == \
        'echo "sums=$(sha256sum SHA256SUMS | cut -d \' \' -f 1)" >> "$GITHUB_OUTPUT"'


def test_every_consumer_checks_the_pinned_digest_before_trusting_the_checksums():
    jobs = _workflow("release.yml")["jobs"]
    for name in ("test", "gates"):
        _, check = _step(jobs[name], "Check the candidate is the bytes build uploaded")
        assert check["env"] == {"CANDIDATE_SUMS": CANDIDATE_SUMS}, name
        assert check["run"] == PINNED_CHECK, name
    _, seal = _step(jobs["package"], "Seal the tested artifacts")
    assert seal["env"] == {"CANDIDATE_SUMS": CANDIDATE_SUMS}
    assert seal["run"].startswith(PINNED_CHECK)
    assert jobs["package"]["outputs"] == {"package_sums": "${{ steps.seal.outputs.sums }}"}
    assert seal["id"] == "seal"
    assert seal["run"].rstrip().endswith(
        'echo "sums=$(sha256sum SHA256SUMS | cut -d \' \' -f 1)" >> "$GITHUB_OUTPUT"')
    _, publish = _step(jobs["pilot"], "Publish only the tested pilot artifacts")
    assert publish["env"]["PACKAGE_SUMS"] == "${{ needs.package.outputs.package_sums }}"
    run = publish["run"]
    assert (run.index('test -n "$PACKAGE_SUMS"')
            < run.index('echo "$PACKAGE_SUMS  SHA256SUMS" | sha256sum --check')
            < run.index("sha256sum --check SHA256SUMS\n")
            < run.index("gh release create"))


@pytest.fixture
def pinned_check(tmp_path):
    """Run the shards' digest check, as Actions runs it, in a fake candidate dir. [NOLOG]"""
    _, check = _step(_workflow("release.yml")["jobs"]["test"],
                     "Check the candidate is the bytes build uploaded")
    script = tmp_path / "check.sh"
    script.write_text(check["run"])
    candidate = tmp_path / "release"
    candidate.mkdir()
    wheel = candidate / "dkify-9.9.9-py3-none-any.whl"
    wheel.write_bytes(b"built once")

    def seal() -> str:
        sums = f"{hashlib.sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}\n"
        (candidate / "SHA256SUMS").write_text(sums)
        return hashlib.sha256(sums.encode()).hexdigest()

    env = dict(os.environ)
    if not _gnu_sha256sum():
        env = _shim(tmp_path, env, "sha256sum", FAKE_SHA256SUM)

    def run(digest: str) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
                              cwd=candidate, env=dict(env, CANDIDATE_SUMS=digest),
                              capture_output=True, text=True, check=False)

    run.seal, run.wheel = seal, wheel
    return run


def test_the_digest_check_passes_the_bytes_build_uploaded(pinned_check):
    result = pinned_check(pinned_check.seal())
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_digest_check_refuses_a_consistent_re_upload(pinned_check):
    digest = pinned_check.seal()
    # A later same-name upload: different wheel, its own internally consistent checksums.
    pinned_check.wheel.write_bytes(b"built again")
    pinned_check.seal()
    assert pinned_check(digest).returncode != 0


def test_the_digest_check_refuses_a_missing_digest(pinned_check):
    pinned_check.seal()
    assert pinned_check("").returncode != 0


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
