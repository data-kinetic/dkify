"""Black-box: `dkify task wait` (#666) blocks on the attempt a backgrounded `task verify` records, and says
when there is none; verify leaves `<T>.reported` for a worker woken after its final line."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from test_task_loop import FEATURE, GEN_TASKS, Repo, make_repo


def _repo(tmp_path: Path, run: str) -> Repo:
    gate = json.dumps(run)
    return make_repo(tmp_path, GEN_TASKS, config=f'[gates]\npreset = "none"\nextra = [{{ name = "g", run = {gate} }}]\n')


def _background_verify(repo: Repo) -> subprocess.Popen:
    """`task verify` as an agent's shell tool leaves it once moved to the background: running, unwatched."""
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    verify = subprocess.Popen([sys.executable, "-m", "dkify", "task", "verify", "T001"], cwd=repo.root, env=repo.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mark = repo.root / ".dk/runs/current/T001.verifying"
    for _ in range(200):
        if mark.is_file():
            return verify
        time.sleep(0.05)
    raise AssertionError("verify never marked itself running")


def _wait(repo: Repo, *argv: str, expect: int) -> dict:
    out = repo.dk("--json", "task", "wait", "T001", *argv, expect=expect)
    return [json.loads(line) for line in out.stdout.splitlines() if '"result"' in line][-1]


def test_wait_blocks_until_verify_records_done(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "sleep 2")
    verify = _background_verify(repo)
    got = _wait(repo, expect=0)
    assert got["outcome"] == "done" and got["task"] == "T001" and got["commit"]
    assert verify.wait(30) == 0 and got["commit"] == repo.head()
    assert got["verify_ms"] >= 2000 and repo.attempts()[-1]["run_id"] == got["run_id"]
    reported = json.loads((repo.root / ".dk/runs/current/T001.reported").read_text())
    assert reported["outcome"] == "done"  # what a worker woken after its final line checks
    assert _wait(repo, expect=0)["run_id"] == got["run_id"]  # already recorded: at once, the same attempt


def test_wait_reports_gate_failed_with_exit_1(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "sleep 2; exit 1")
    verify = _background_verify(repo)
    got = _wait(repo, expect=1)
    assert got["outcome"] == "gate_failed" and verify.wait(30) == 1
    repo.write("gen/a.txt", "again\n")  # the next verify clears the old outcome while it runs
    verify = _background_verify(repo)
    assert not (repo.root / ".dk/runs/current/T001.reported").exists()
    assert _wait(repo, expect=1)["run_id"] != got["run_id"]
    verify.wait(30)


def test_wait_times_out_with_exit_4_and_never_says_start_a_second_verify(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "sleep 60")
    verify = _background_verify(repo)
    started = time.monotonic()
    got = _wait(repo, "--timeout", "1", expect=4)
    assert got["waiting"] is True and got["outcome"] is None and time.monotonic() - started < 15
    verify.send_signal(signal.SIGTERM)  # interrupted: nothing recorded
    assert verify.wait(30) == 128 + signal.SIGTERM
    assert not (repo.root / ".dk/runs/current/T001.verifying").exists()  # removed after the teardown
    out = repo.dk("task", "wait", "T001", expect=2)  # after the grace for a marker to appear
    said = out.stdout + out.stderr
    assert "no `task verify T001` is running here" in said and "do not start a second verify" in said


def test_wait_sees_through_a_reused_pid_and_a_stale_or_corrupt_report(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "true")
    current = repo.root / ".dk/runs/current"
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    repo.dk("task", "verify", "T001", expect=0)
    # a live pid that is not the verify that wrote the marker (its start time differs): the verify is gone
    (current / "T001.verifying").write_text(json.dumps({"pid": os.getpid(), "lstart": "Thu Jan  1 00:00:00 1970"}))
    out = repo.dk("task", "wait", "T001", expect=2)
    assert f"(pid {os.getpid()}) died before recording an attempt" in out.stdout + out.stderr
    (current / "T001.reported").write_text("{not json")
    out = repo.dk("task", "wait", "T001", expect=2)
    assert "T001.reported is unreadable; delete it and run `dkify task verify T001` again" in out.stdout + out.stderr
    assert "Traceback" not in out.stderr
    # a report older than the task's begin is the last attempt's, never this one's
    (current / "T001.reported").write_text(json.dumps({"task": "T001", "outcome": "done", "at": 1.0}))
    (current / "T001.json").write_text(json.dumps({"task": "T001", "begun": time.time()}))
    assert _wait(repo, "--timeout", "1", expect=4)["waiting"] is True  # not that stale "done": still waiting


def test_wait_in_the_lead_checkout_names_the_lanes_worktree(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "true")
    lane = repo.root / ".dk/runs/20260101T000000-abcdef/worktrees/T001"
    (lane / ".dk/runs/current").mkdir(parents=True)
    (lane / ".dk/runs/current/T001.json").write_text("{}")
    out = repo.dk("task", "wait", "T001", expect=2)
    assert f"run this in the task's worktree {lane}" in out.stdout + out.stderr


def test_wait_waits_for_a_verify_that_has_not_marked_itself_yet(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "true")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    # wait first: the task is open, so it gives verify its grace instead of saying "nothing running"
    waiter = subprocess.Popen([sys.executable, "-m", "dkify", "--json", "task", "wait", "T001"], cwd=repo.root,
                              env=repo.env, stdout=subprocess.PIPE, text=True)
    time.sleep(1)
    repo.dk("task", "verify", "T001", expect=0)
    out, _ = waiter.communicate(timeout=60)
    assert waiter.returncode == 0 and json.loads(out.splitlines()[-1])["outcome"] == "done"


def test_wait_in_the_same_shell_as_the_verify_it_follows_is_not_stranded(tmp_path: Path) -> None:  # #666
    repo = _repo(tmp_path, "true")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    script = (f"{sys.executable} -m dkify task verify T001 >/dev/null 2>&1; "
              f"{sys.executable} -m dkify --json task wait T001 --timeout 20")
    out = subprocess.run(["sh", "-c", script], cwd=repo.root, env=repo.env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(out.stdout.splitlines()[-1])["outcome"] == "done"
