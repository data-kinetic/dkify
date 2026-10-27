"""`dkify heal` (005 FR-030): a repair is validated with the full `task verify` in a worktree under
.dk/runs/<run_id>/heal-wt; only green writes heal.json (dk.heal.patch.v1), only --apply lands it, red changes nothing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from dkify import heal, usage

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "schemas" / "dk.heal.patch.v1.json").read_text())
FEATURE = "001-demo"
GATE = "import sys; sys.exit(0 if 'FIXED' in open('app.py').read() else (print('AssertionError: app.py is not fixed') or 1))\n"
FIX = """Mark app.py fixed so the test gate passes.
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-value = 'broken'
+value = 'FIXED'
"""
WRONG = FIX.replace("FIXED", "still broken")

# A heal runs `task verify` twice; on a loaded machine that passes any fixed total cap. A hang is silence, so the
# guard is the time without new output, larger than the longest silent phase dkify bounds itself (gate timeout_s = 60).
SILENT_S = 300


def run_bounded(argv, *, silent_s, **kw) -> subprocess.CompletedProcess:
    """Run argv like `subprocess.run(capture_output=True, text=True)`; kill it and raise TimeoutExpired only when its
    stdout+stderr has not grown for `silent_s` seconds."""
    kw.pop("capture_output", None)
    text = kw.pop("text", False)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(argv, stdout=out, stderr=err, **kw)
        size, last = -1, time.monotonic()
        while child.poll() is None:
            now = os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size
            if now != size:
                size, last = now, time.monotonic()
            elif time.monotonic() - last >= silent_s:
                child.kill()
                child.wait()
                raise subprocess.TimeoutExpired(argv, silent_s)
            time.sleep(0.1)
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()
    if text:
        stdout, stderr = stdout.decode(errors="replace"), stderr.decode(errors="replace")
    return subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)


def _git(root: Path, *argv: str) -> str:
    return subprocess.run(["git", *argv], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def red(tmp_path):
    """A project whose `test` gate fails until app.py says FIXED, and one red attempt of T001 (its run id)."""
    root = tmp_path / "proj"
    (root / ".dk" / "specs" / FEATURE).mkdir(parents=True)
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "GIT_CONFIG_NOSYSTEM": "1"}
    for key in ("VIRTUAL_ENV", "PYTHONPATH", "DKIFY_NO_EVENTS", "DKIFY_WAVE", "DKIFY_SWARM_RUN"):
        env.pop(key, None)

    def dk(*argv: str) -> subprocess.CompletedProcess:
        return run_bounded([sys.executable, "-m", "dkify", "--json", *argv], silent_s=SILENT_S, cwd=root, env=env,
                           text=True)

    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    (root / ".dk/config.toml").write_text(f'[gates]\npreset = "none"\n\n[[gates.extra]]\nname = "test"\n'
                                          f'run = "{sys.executable} gate.py"\ntimeout_s = 60\n')
    (root / ".gitignore").write_text(".dk/runs/\n")
    (root / "gate.py").write_text(GATE)
    (root / f".dk/specs/{FEATURE}/tasks.md").write_text("# Tasks\n\n## Phase 1\n\n- [ ] T001 Write app — `app.py`\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "setup")
    assert dk("task", "begin", "T001", "--feature", FEATURE).returncode == 0
    (root / "app.py").write_text("value = 'broken'\n")
    assert dk("task", "verify", "T001").returncode == 1
    [line] = [json.loads(l) for l in (root / ".dk/runs/tasks.jsonl").read_text().splitlines()]
    assert line["outcome"] == "gate_failed" and line["attempt_ref"]
    return root, dk, line["run_id"], _git(root, "rev-parse", "HEAD")


def _result(proc: subprocess.CompletedProcess) -> dict:
    return next(d for d in map(json.loads, reversed(proc.stdout.splitlines())) if d.get("event") in ("result", "error"))


def test_a_correct_patch_heals_writes_a_valid_record_and_leaves_the_checkout(red, tmp_path):
    root, dk, run_id, pre = red
    (tmp_path / "fix.diff").write_text(FIX)
    done = dk("heal", run_id, "--patch", str(tmp_path / "fix.diff"))
    assert done.returncode == 0, done.stdout + done.stderr
    doc = json.loads((root / f".dk/runs/{run_id}/heal.json").read_text())
    assert usage.problems(doc, SCHEMA) == []
    assert doc["healed_from_run_id"] == run_id and doc["run_id"] != run_id and doc["task"] == "T001"
    assert doc["category"] == "test_failure" and doc["failed_gate"] == "test"
    assert doc["validation_proof"]["gates_passed"] == ["test"] and "FIXED" in doc["redacted_patch"]
    assert doc["remediation_summary"] == "Mark app.py fixed so the test gate passes."
    out = _result(done)
    assert out["applied"] is False and _git(root, "rev-parse", out["ref"]) == out["commit"]
    assert _git(root, "show", f"{out['commit']}:app.py") == "value = 'FIXED'"
    assert _git(root, "rev-parse", "HEAD") == pre and not (root / "app.py").exists()  # untouched
    assert not (root / f".dk/runs/{run_id}/heal-wt").exists() and (root / ".dk/runs/current/T001.json").is_file()


def test_a_wrong_patch_is_red_and_writes_nothing(red, tmp_path):
    root, dk, run_id, pre = red
    (tmp_path / "wrong.diff").write_text(WRONG)
    before = _git(root, "status", "--porcelain")
    failed = dk("heal", run_id, "--patch", str(tmp_path / "wrong.diff"), "--apply")
    assert failed.returncode == 1 and _result(failed)["outcome"] == "red"
    assert not (root / f".dk/runs/{run_id}/heal.json").exists()
    assert _git(root, "rev-parse", "HEAD") == pre and _git(root, "status", "--porcelain") == before
    assert not (root / f".dk/runs/{run_id}/heal-wt").exists()
    assert _git(root, "for-each-ref", "refs/dkify/heals/") == ""


def test_a_recipe_from_the_ops_dir_matching_the_signature_heals(red):
    root, dk, run_id, _ = red
    missing = dk("heal", run_id)
    assert missing.returncode == 2 and "no recipe for dk-sig-" in _result(missing)["message"]
    sig = _result(missing)["message"].split("no recipe for ", 1)[1].split()[0]
    (root / ".dk/runs/ops").mkdir(parents=True)
    (root / ".dk/runs/ops/heal-recipes.json").write_text(json.dumps(
        {"recipes": [{"signature": "dk-sig-0000000000000000", "patch": WRONG}, {"signature": sig, "patch": FIX}]}))
    assert dk("heal", run_id).returncode == 0
    doc = json.loads((root / f".dk/runs/{run_id}/heal.json").read_text())
    assert doc["signature"] == sig and doc["remediation_summary"] == f"Applied recipe {sig}."
    assert usage.problems(doc, SCHEMA) == []


def test_apply_lands_the_verified_commit_and_closes_the_open_attempt(red, tmp_path):
    root, dk, run_id, pre = red
    (tmp_path / "fix.diff").write_text(FIX)
    done = dk("heal", run_id, "--patch", str(tmp_path / "fix.diff"), "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    out = _result(done)
    assert out["applied"] is True and _git(root, "rev-parse", "HEAD") == out["head"] == out["commit"]
    assert (root / "app.py").read_text() == "value = 'FIXED'\n" and _git(root, "status", "--porcelain") == ""
    assert "- [x] T001" in (root / f".dk/specs/{FEATURE}/tasks.md").read_text()
    assert not (root / ".dk/runs/current/T001.json").exists()


def test_apply_refuses_a_dirty_checkout_before_anything_runs(red, tmp_path):
    root, dk, run_id, _ = red
    (tmp_path / "fix.diff").write_text(FIX)
    (root / "gate.py").write_text(GATE + "# local edit\n")
    refused = dk("heal", run_id, "--patch", str(tmp_path / "fix.diff"), "--apply")
    assert refused.returncode == 2 and "clean checkout" in _result(refused)["message"]
    assert not (root / f".dk/runs/{run_id}/heal-wt").exists()


def test_an_unknown_run_or_a_missing_attempt_ref_is_exit_2(red):
    root, dk, run_id, _ = red
    assert dk("heal", "20990101T000000-000000").returncode == 2
    _git(root, "update-ref", "-d", f"refs/dkify/attempts/{run_id}/T001")
    gone = dk("heal", run_id, "--patch", "nothing.diff")
    assert gone.returncode == 2 and "is gone" in _result(gone)["message"]


def test_categories_and_redaction():
    assert [heal.category(g) for g in ("tag:MEMHY", "ruff", "mypy", "pytest", "harness", "e2e")] == [
        "tag_violation", "lint_failure", "typecheck_failure", "test_failure", "harness_failure", "dkify_incident"]
    assert heal.scrub("--- /dev/null\n+++ b/x\n+p = '/Users/me/x' or '~/y'") == "--- /dev/null\n+++ b/x\n+p = '<path>' or '<path>'"
    assert heal.gate_name("my gate!") == "my-gate-"


# The heal flake (844 FR-005): a run is bounded by its silence, not its total time. The stubs plant the slowness, so
# the outcome does not depend on machine load.
_EMITTING = "import time\nfor i in range(15):\n    print('tick', i, flush=True)\n    time.sleep(0.2)\n"
_SILENT = "import time\ntime.sleep(5)\n"


def test_a_slow_run_that_keeps_emitting_is_no_failure():
    done = run_bounded([sys.executable, "-c", _EMITTING], silent_s=1, capture_output=True, text=True)
    assert done.returncode == 0 and "tick 14" in done.stdout


def test_a_silent_run_is_still_killed():
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_bounded([sys.executable, "-c", _SILENT], silent_s=1, capture_output=True, text=True)
    assert time.monotonic() - start < 4
