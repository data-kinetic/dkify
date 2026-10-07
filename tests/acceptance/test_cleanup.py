"""Black-box: tasks clean up after themselves (DKOSPLAT-103).

Core: `[gates] teardown` after every `task verify`, `task abandon` and `gates run`; DK_RUN_ID, DK_TASK_ID and
DK_WORKTREE for the gates and the teardown; the live-run lock while the gates work. Outside core (the 12,000-line
budget): `scripts/dk_clean.py`, a stopgap a project's teardown calls (`reap-run`) and a person runs (`clean`).

Docker is a fake `docker` first on PATH (`tests/fixtures/fake_docker.py`) that keeps containers and volumes in a
JSON file and records every call. One test uses the real daemon, only when one answers and already has an image.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import REPO
from test_task_loop import FEATURE, GEN_TASKS, Repo, make_repo

FAKE = REPO / "tests" / "fixtures" / "fake_docker.py"
SCRIPT = REPO / "scripts" / "dk_clean.py"
REAP = f"{sys.executable} {SCRIPT} reap-run"


class Docker:
    def __init__(self, tmp: Path, repo: Repo):
        bin_dir = tmp / "fakebin"
        bin_dir.mkdir()
        shim = bin_dir / "docker"
        shim.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{FAKE}' \"$@\"\n")
        shim.chmod(0o755)
        self._state, self._log = tmp / "docker-state.json", tmp / "docker-calls.jsonl"
        repo.env |= {"FAKE_DOCKER_STATE": str(self._state), "FAKE_DOCKER_LOG": str(self._log),
                     "PATH": f"{bin_dir}{os.pathsep}{repo.env['PATH']}"}

    def seed(self, containers: dict | None = None, volumes: dict | None = None) -> None:
        self._state.write_text(json.dumps({
            "containers": {cid: {"name": name, "labels": labels} for cid, (name, labels) in (containers or {}).items()},
            "volumes": {name: {"labels": labels} for name, labels in (volumes or {}).items()}}))

    def names(self) -> set[str]:
        state = json.loads(self._state.read_text()) if self._state.exists() else {"containers": {}}
        return {c["name"] for c in state["containers"].values()}

    def volumes(self) -> set[str]:
        return set(json.loads(self._state.read_text())["volumes"]) if self._state.exists() else set()

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self._log.read_text().splitlines()] if self._log.exists() else []


def project(tmp_path: Path, config: str) -> tuple[Repo, Docker]:
    repo = make_repo(tmp_path, GEN_TASKS, config=config)
    return repo, Docker(tmp_path, repo)


def gates(run: str, teardown: str = "") -> str:
    extra = f"teardown = '{teardown}'\n" if teardown else ""
    return f'[gates]\npreset = "none"\nextra = [{{ name = "g", run = "{run}" }}]\n{extra}'


def begin(repo: Repo) -> None:
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")


def script(repo: Repo, *argv: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=cwd or repo.root, env=repo.env,
                          capture_output=True, text=True, timeout=120)


# ---------- core: the exports, the teardown, the lock ----------

def test_gates_get_the_run_the_task_and_the_worktree(tmp_path: Path) -> None:
    out = tmp_path / "env"
    repo, _ = project(tmp_path, gates(f"env | grep '^DK_' > {out}"))
    begin(repo)
    repo.dk("task", "verify", "T001", expect=0)
    env = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert (env["DK_RUN_ID"], env["DK_TASK_ID"]) == (repo.attempts()[-1]["run_id"], "T001")
    assert env["DK_WORKTREE"] == str(repo.root.resolve())


@pytest.mark.parametrize("case", ["green", "red", "env_failed", "abandon", "gates run"])
def test_teardown_runs_after_every_task_and_its_output_is_logged(tmp_path: Path, case: str) -> None:
    marks = tmp_path / "ran"
    run = {"green": "true", "red": "sh -c 'exit 1'", "env_failed": "sh -c 'exit 127'"}.get(case, "true")
    repo, _ = project(tmp_path, gates(run, f"echo $DK_RUN_ID $DK_TASK_ID $DK_WORKTREE >> {marks}; echo teardown says hi"))
    if case == "gates run":
        out = repo.dk("gates", "run", expect=0)
    else:
        begin(repo)
        out = repo.dk("task", "abandon" if case == "abandon" else "verify", "T001",
                      expect=0 if case in ("green", "abandon") else 1)
    run_id, *rest = marks.read_text().split()
    assert rest[-1] == str(repo.root.resolve()) and ("T001" in rest) == (case != "gates run")
    assert "teardown exit 0" in out.stdout
    log = (repo.root / ".dk" / "runs" / run_id / "teardown.log").read_text()
    assert log.startswith("$ echo $DK_RUN_ID") and "teardown says hi" in log
    if case != "gates run":
        expected = {"green": "done", "red": "gate_failed", "env_failed": "env_failed", "abandon": "abandoned"}[case]
        assert (repo.attempts()[-1]["outcome"], repo.attempts()[-1]["run_id"]) == (expected, run_id)


def test_a_teardown_that_hangs_is_stopped_and_the_verdict_stands(tmp_path: Path) -> None:
    repo, _ = project(tmp_path, gates("true", "echo before; sleep 60") + "teardown_timeout_s = 1\n")
    begin(repo)
    out = repo.dk("task", "verify", "T001", expect=0)
    assert "done: T001 committed" in out.stdout and "teardown TIMEOUT" in out.stdout


PROBE = ("import fcntl,os\nfh=open(os.path.join(os.environ['DKIFY_HOME'],'tasks',os.environ['DK_RUN_ID']+'.lock'))\n"
         "try: fcntl.flock(fh,fcntl.LOCK_SH|fcntl.LOCK_NB); print('free')\nexcept BlockingIOError: print('held')\n")


def test_the_run_holds_its_lock_from_its_gates_to_its_teardown(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text(PROBE)
    repo, _ = project(tmp_path, gates(f"{sys.executable} {probe} > {tmp_path}/gate.out",
                                      f"{sys.executable} {probe} > {tmp_path}/teardown.out"))
    begin(repo)
    repo.dk("task", "verify", "T001", expect=0)
    assert (tmp_path / "gate.out").read_text().strip() == "held"
    assert (tmp_path / "teardown.out").read_text().strip() == "held"
    assert list((Path(repo.env["DKIFY_HOME"]) / "tasks").glob("*.lock")) == []


# ---------- out of core: reap-run, called from the teardown ----------

def test_a_teardown_that_calls_reap_run_removes_what_the_run_labelled_and_nothing_else(tmp_path: Path) -> None:
    run = ("docker run -d --name mine --label dk.run=$DK_RUN_ID --label dk.task=$DK_TASK_ID img >/dev/null && "
           "docker run -d --name shared --label dk.run=$DK_RUN_ID --label dkos.test-db=shared img >/dev/null")
    repo, docker = project(tmp_path, gates(run, REAP))
    docker.seed(containers={"c1": ("unlabelled", {}), "c2": ("other-run", {"dk.run": "someone-else"})},
                volumes={"vol-unlabelled": {}})
    begin(repo)
    repo.dk("task", "verify", "T001", expect=0)
    run_id = repo.attempts()[-1]["run_id"]
    assert docker.names() == {"unlabelled", "other-run", "shared"}  # a shared container is never removed
    assert docker.volumes() == {"vol-unlabelled"}
    assert ["ps", "-aq", "--no-trunc", "--filter", f"label=dk.run={run_id}"] in docker.calls()
    log = (repo.root / ".dk" / "runs" / run_id / "teardown.log").read_text()
    assert f"removed 1 Docker resource(s) labelled dk.run={run_id}; kept shared (dkos.test-db=shared)" in log


def test_a_failed_reap_is_an_error_that_names_clean(tmp_path: Path) -> None:
    repo, _ = project(tmp_path, gates("docker run -d --label dk.run=$DK_RUN_ID img >/dev/null", REAP))
    repo.env["FAKE_DOCKER_FAIL"] = "rm"
    begin(repo)
    out = repo.dk("task", "verify", "T001", expect=0)
    assert "teardown exit 1" in out.stdout
    log = (repo.root / ".dk" / "runs" / repo.attempts()[-1]["run_id"] / "teardown.log").read_text()
    assert "ERROR: could not remove the Docker resources labelled dk.run=" in log
    assert "Run `dk_clean.py clean` to remove them" in log


def test_no_docker_or_no_daemon_is_quiet(tmp_path: Path) -> None:
    repo, docker = project(tmp_path, "")
    repo.env["FAKE_DOCKER_DOWN"] = "1"
    assert script(repo, "reap-run", "r1").returncode == 0
    assert "no docker daemon answers" in script(repo, "clean").stdout
    repo.env["PATH"] = os.pathsep.join(p for p in repo.env["PATH"].split(os.pathsep) if "fakebin" not in p)
    if shutil.which("docker", path=repo.env["PATH"]) is None:
        assert script(repo, "reap-run", "r1").returncode == 0


# ---------- out of core: clean ----------

@pytest.fixture
def leftovers(tmp_path: Path):
    existing = tmp_path / "a-worktree"
    existing.mkdir()
    repo, docker = project(tmp_path, '[clean]\nworktree_labels = ["dkos.test-db"]\n'
                           f'command = "echo reaped >> {tmp_path}/reaper; echo reaper says hi"\n'
                           f'dry_run_command = "echo previewed >> {tmp_path}/preview"\n')
    docker.seed(containers={
        "c-finished": ("db-finished", {"dk.run": "run-finished", "dk.task": "T1"}),
        "c-live": ("db-live", {"dk.run": "run-live", "dk.worktree": "/nonexistent/wt/T0"}),
        "c-run-wt-gone": ("db-run-wt-gone", {"dk.run": "run-other", "dk.worktree": "/nonexistent/wt/T5"}),
        "c-wt-only": ("db-wt-only", {"dk.worktree": "/nonexistent/wt/T2"}),
        "c-dkos-gone": ("dkos-test-pg-gone", {"dkos.test-db": "/nonexistent/wt/T3"}),
        "c-dkos-here": ("dkos-test-pg-here", {"dkos.test-db": str(existing)}),
        "c-dkos-shared": ("dkos-test-pg-shared", {"dkos.test-db": "shared"}),
        "c-shared-run": ("db-shared-run", {"dk.run": "run-finished", "dkos.test-db": "shared"}),
        "c-task-only": ("db-task", {"dk.task": "T4"}),
        "c-unlabelled": ("unlabelled-pg", {}),
    }, volumes={"v-finished": {"dk.run": "run-finished"}, "v-unlabelled": {}})
    # A live run holds `<dk home>/tasks/<run_id>.lock`, an flock, as dkify 3.6 and 3.0 both do.
    lock = Path(repo.env["DKIFY_HOME"]) / "tasks" / "run-live.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    held = lock.open("a+")
    fcntl.flock(held, fcntl.LOCK_EX)
    yield repo, docker, tmp_path
    held.close()


KEPT = {"db-live", "db-wt-only", "dkos-test-pg-here", "dkos-test-pg-shared", "db-shared-run", "db-task", "unlabelled-pg"}


def test_clean_dry_run_lists_and_removes_nothing(leftovers) -> None:
    repo, docker, tmp = leftovers
    result = script(repo, "clean", "--dry-run")
    out = result.stdout
    assert result.returncode == 0, out + result.stderr
    assert "would remove container db-finished: run run-finished finished" in out
    assert "keeping container db-live: run run-live is live" in out  # even with its worktree gone
    assert "would remove container db-run-wt-gone: worktree gone (dk.worktree=/nonexistent/wt/T5)" in out
    assert "keeping container db-wt-only: no dk.run label, and no project rule" in out
    assert "would remove container dkos-test-pg-gone: worktree gone (dkos.test-db=/nonexistent/wt/T3)" in out
    assert "keeping container dkos-test-pg-here: worktree exists" in out
    assert "keeping container dkos-test-pg-shared: dkos.test-db=shared: a shared resource is never removed" in out
    assert "keeping container db-shared-run: dkos.test-db=shared: a shared resource is never removed" in out
    assert "would remove volume v-finished: run run-finished finished" in out
    assert "unlabelled" not in out  # never listed
    assert "would remove 4 Docker resource(s)" in out
    assert not any(c[:1] == ["rm"] or c[:2] == ["volume", "rm"] for c in docker.calls())
    assert len(docker.names()) == 10
    assert (tmp / "preview").read_text() == "previewed\n" and not (tmp / "reaper").exists()


def test_clean_removes_what_is_finished_or_orphaned_and_runs_the_projects_reaper(leftovers) -> None:
    repo, docker, tmp = leftovers
    result = script(repo, "clean")
    assert result.returncode == 0, result.stdout + result.stderr
    assert docker.names() == KEPT and docker.volumes() == {"v-unlabelled"}
    assert "removed 4 Docker resource(s)" in result.stdout and "reaper says hi" in result.stdout
    assert (tmp / "reaper").read_text() == "reaped\n"


def test_a_shared_resource_survives_clean_from_anywhere(leftovers) -> None:
    """Outside any project nothing is declared: the `shared` guard and the dk.run rule still hold."""
    repo, docker, tmp = leftovers
    result = script(repo, "clean", cwd=tmp)
    assert result.returncode == 0, result.stdout + result.stderr
    assert {"dkos-test-pg-shared", "db-shared-run", "db-wt-only", "dkos-test-pg-gone"} <= docker.names()
    assert "db-finished" not in docker.names()


def test_a_failing_removal_or_reaper_fails_clean(leftovers) -> None:
    repo, docker, tmp = leftovers
    repo.env["FAKE_DOCKER_FAIL"] = "rm"
    failed = script(repo, "clean")
    assert failed.returncode == 1 and "already in progress" in failed.stderr
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace("echo reaper says hi", "exit 4"))
    del repo.env["FAKE_DOCKER_FAIL"]
    failed = script(repo, "clean")
    assert failed.returncode == 1 and "exited 4" in failed.stderr


def test_dkify_does_not_flag_the_clean_keys_as_unknown(leftovers) -> None:
    repo, _, _ = leftovers
    assert "unknown" not in repo.dk("config", "show", expect=0).stdout.lower()


# ---------- the real daemon, when there is one ----------

def _real_docker_image() -> str | None:
    binary = shutil.which("docker")
    if binary is None:
        return None
    try:
        images = subprocess.run([binary, "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"],
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    names = [n for n in images.stdout.split() if "<none>" not in n] if images.returncode == 0 else []
    return names[0] if names else None


def test_a_real_container_labelled_with_the_run_is_removed_and_a_shared_one_is_not() -> None:
    image = _real_docker_image()
    if image is None:
        pytest.skip("no reachable Docker daemon with a local image (nothing is pulled)")
    run_id = f"dkosplat-103-test-{os.getpid()}-{time.monotonic_ns()}"
    made = [subprocess.run(["docker", "create", "--label", f"dk.run={run_id}", *extra, image, "true"],
                           capture_output=True, text=True, timeout=60).stdout.strip()
            for extra in ([], ["--label", "dkos.test-db=shared"])]
    try:
        assert all(made)
        result = subprocess.run([sys.executable, str(SCRIPT), "reap-run", run_id], capture_output=True, text=True,
                                timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        left = subprocess.run(["docker", "ps", "-aq", "--no-trunc", "--filter", f"label=dk.run={run_id}"],
                              capture_output=True, text=True, timeout=60).stdout.split()
        assert left == [made[1]]  # the shared one stays
    finally:
        subprocess.run(["docker", "rm", "-fv", *made], capture_output=True, timeout=60)
