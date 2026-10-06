"""Tasks clean up after themselves: teardown, run labels, `dkify clean` (DKOSPLAT-103). [NOLOG]

2026-10-06: cleaning a 14-core Mac by hand removed 114 orphaned anonymous Docker volumes
and 7 test containers whose task worktrees were gone. dk-os's `scripts/test-db.sh`
labels each worktree's Postgres `dkos.test-db=<worktree>`, and nothing removed one.

Docker is a fake `docker` on PATH (`tests/fake_docker.py`) that keeps containers and
volumes in a JSON file and records every call. One test uses the real daemon, and only
when one answers and already has an image (nothing is pulled).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger
from dkify.pipeline import gates, task_cleanup
from dkify.pipeline.implement import implement_feature
from dkify.runtime import agent_process
from tests.test_implement_engine import FakeAgent, project  # noqa: F401 — the fixture

runner = CliRunner()
FAKE = Path(__file__).with_name("fake_docker.py")


@pytest.fixture
def docker(tmp_path_factory, monkeypatch):
    """A fake `docker` first on PATH; returns (state, calls) helpers."""
    home = tmp_path_factory.mktemp("docker")
    bin_dir = home / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "docker"
    shim.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{FAKE}' \"$@\"\n")
    shim.chmod(0o755)
    state, log = home / "state.json", home / "calls.jsonl"
    monkeypatch.setenv("FAKE_DOCKER_STATE", str(state))
    monkeypatch.setenv("FAKE_DOCKER_LOG", str(log))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    class Fake:
        def seed(self, containers=None, volumes=None):
            state.write_text(json.dumps({
                "containers": {cid: {"name": name, "labels": labels}
                               for cid, (name, labels) in (containers or {}).items()},
                "volumes": {name: {"labels": labels} for name, labels in (volumes or {}).items()},
            }))

        def state(self):
            return json.loads(state.read_text()) if state.exists() else {"containers": {}, "volumes": {}}

        def calls(self):
            return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    return Fake()


def _write_gates(project: Path, *commands: str, teardown: dict | None = None) -> None:
    body: dict = {"gates": [{"name": f"g{i}", "command": c, "must_exit": 0, "timeout_s": 60}
                            for i, c in enumerate(commands)]}
    if teardown is not None:
        body["teardown"] = teardown
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump(body))
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "gates"], cwd=project, check=True, capture_output=True)


def _events(project: Path, run_id: str, kind: str) -> list[dict]:
    path = Ledger(project).transcript_path(run_id)
    lines = path.read_text().splitlines() if path.exists() else []
    return [e["data"] for e in map(json.loads, lines) if e["type"] == kind]


def _run(project: Path, agent: FakeAgent | None = None):
    _rid, outcomes = implement_feature(project, agent="claude", feature="001-x", only=["T001"],
                                       invoke=agent or FakeAgent(writes={"src/a.txt": "x\n"}))
    (outcome,) = outcomes
    return outcome


# ---------- the declarations ----------

def test_teardown_is_declared_in_the_gates_schema(project):
    path = project / ".dk" / "gates.yaml"
    path.write_text(yaml.safe_dump({"gates": [], "teardown": {"command": "bash x.sh --stop"}}))
    assert gates.load_teardown(project) == task_cleanup.Teardown("bash x.sh --stop", 120)
    path.write_text(yaml.safe_dump({"gates": [], "teardown": {"command": "x", "timeout_s": 5}}))
    assert gates.load_teardown(project).timeout_s == 5
    path.write_text(yaml.safe_dump({"gates": []}))
    assert gates.load_teardown(project) is None
    for bad in ({"timeout_s": 5}, {"command": "x", "timeout_s": 0}, {"command": "x", "when": "always"}):
        path.write_text(yaml.safe_dump({"gates": [], "teardown": bad}))
        with pytest.raises(gates.GateConfigError):
            gates.load_teardown(project)


def test_clean_worktree_labels_are_declared_in_config_yaml(project):
    path = project / ".dk" / "config.yaml"
    config = yaml.safe_load(path.read_text())
    path.write_text(yaml.safe_dump({**config, "clean": {
        "worktree_labels": ["dkos.test-db"], "command": "bash scripts/test-db.sh --reap --yes",
        "dry_run_command": "bash scripts/test-db.sh --reap"}}))
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0
    assert task_cleanup.clean_settings(project) == task_cleanup.CleanSettings(
        ("dkos.test-db",), "bash scripts/test-db.sh --reap --yes", "bash scripts/test-db.sh --reap")
    path.write_text(yaml.safe_dump({**config, "clean": {"labels": ["dkos.test-db"]}}))
    assert runner.invoke(app, ["config", "validate"]).exit_code != 0


# ---------- what a gate is told ----------

def test_gates_get_the_run_the_task_and_the_worktree(project, tmp_path_factory, docker):
    out = tmp_path_factory.mktemp("env") / "env"
    _write_gates(project, f"env | grep '^DK_' > {out}")
    outcome = _run(project)
    assert outcome.status == "done", outcome.detail
    env = dict(line.split("=", 1) for line in out.read_text().splitlines())
    record = Ledger(project).load(outcome.run_id)
    assert env["DK_RUN_ID"] == outcome.run_id
    assert env["DK_TASK_ID"] == "T001"
    assert env["DK_WORKTREE"] == str(Path(record["worktree"]).resolve())


# ---------- teardown after every task ----------

def _teardown_marker(tmp_path_factory) -> tuple[Path, dict]:
    marks = tmp_path_factory.mktemp("teardown") / "ran"
    return marks, {"command": f'echo "$DK_RUN_ID $DK_TASK_ID $DK_WORKTREE" >> {marks}; '
                              'echo "teardown says hello"'}


@pytest.mark.parametrize("case", ["pass", "gate_fail", "agent_fail"])
def test_teardown_runs_after_every_task_and_its_output_is_logged(project, tmp_path_factory,
                                                                docker, case):
    marks, teardown = _teardown_marker(tmp_path_factory)
    _write_gates(project, "false" if case == "gate_fail" else "true", teardown=teardown)
    agent = FakeAgent(writes={"src/a.txt": "x\n"},
                      outcome="failed" if case == "agent_fail" else "done")
    outcome = _run(project, agent)
    assert outcome.status == {"pass": "done", "gate_fail": "gate_failed", "agent_fail": "failed"}[case]
    run_id, task, worktree = marks.read_text().split()
    assert (run_id, task) == (outcome.run_id, "T001")
    assert worktree == str(Path(Ledger(project).load(outcome.run_id)["worktree"]).resolve())
    (event,) = _events(project, outcome.run_id, "teardown")
    assert event["exit_code"] == 0 and "teardown says hello" in event["output"]
    assert event["task_id"] == "T001"


def test_teardown_runs_when_a_stop_takes_the_gate_down(project, tmp_path_factory, docker):
    """The cancel case. A stop refuses new agents (`agent_process.run`); teardown still runs."""
    marks, teardown = _teardown_marker(tmp_path_factory)
    started = tmp_path_factory.mktemp("gate") / "started"
    _write_gates(project, f"touch {started}; sleep 60", teardown=teardown)
    outcomes: list = []
    lane = threading.Thread(target=lambda: outcomes.append(_run(project)))
    lane.start()
    try:
        deadline = time.monotonic() + 60
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        agent_process.terminate_all(grace=0.5)
        lane.join(timeout=60)
    finally:
        agent_process.release()
    (outcome,) = outcomes
    assert (outcome.status, outcome.cause) == ("failed", "interrupted")
    assert marks.read_text().split()[0] == outcome.run_id
    assert _events(project, outcome.run_id, "teardown")[0]["exit_code"] == 0


def test_a_teardown_that_hangs_is_stopped_and_said_loudly(project, docker, capsys, monkeypatch):
    monkeypatch.setattr(agent_process, "GRACE_S", 0.5)
    _write_gates(project, "true", teardown={"command": "echo before; sleep 60", "timeout_s": 1})
    outcome = _run(project)
    assert outcome.status == "done"  # the verdict was already taken
    (event,) = _events(project, outcome.run_id, "teardown")
    assert event["timed_out"] == "after 1s" and "before" in event["output"]
    assert "teardown for T001 timed out after 1s" in capsys.readouterr().err


# ---------- the run's Docker resources ----------

def test_containers_and_volumes_labelled_with_the_run_are_removed_after_the_task(project, docker,
                                                                              capsys):
    docker.seed(containers={"keep-unlabelled": ("pg", {}),
                            "keep-other-run": ("other", {"dk.run": "someone-else"})},
                volumes={"vol-unlabelled": {}})
    _write_gates(project, 'docker run -d --name db --label dk.run="$DK_RUN_ID" '
                          '--label dk.task="$DK_TASK_ID" postgres:16.4 >/dev/null')
    outcome = _run(project)
    assert outcome.status == "done", outcome.detail
    state = docker.state()
    assert set(state["containers"]) == {"keep-unlabelled", "keep-other-run"}
    assert set(state["volumes"]) == {"vol-unlabelled"}
    label = f"label=dk.run={outcome.run_id}"
    calls = docker.calls()
    assert ["ps", "-aq", "--no-trunc", "--filter", label] in calls
    assert any(call[:2] == ["rm", "-fv"] for call in calls)
    assert ["volume", "ls", "-q", "--filter", label] in calls
    (event,) = _events(project, outcome.run_id, "docker_reap")
    assert len(event["containers"]) == 1 and event["error"] is None
    assert "ERROR" not in capsys.readouterr().err


def test_a_tasks_own_reap_never_removes_a_shared_container(project, docker):
    _write_gates(project, 'docker run -d --name shared --label dk.run="$DK_RUN_ID" '
                          '--label dkos.test-db=shared img >/dev/null && '
                          'docker run -d --name mine --label dk.run="$DK_RUN_ID" img >/dev/null')
    outcome = _run(project)
    names = {c["name"] for c in docker.state()["containers"].values()}
    assert names == {"shared"}
    (event,) = _events(project, outcome.run_id, "docker_reap")
    assert event["kept"] == ["shared (dkos.test-db=shared)"] and len(event["containers"]) == 1


def test_a_removal_that_fails_is_an_error_that_names_dkify_clean(project, docker, capsys,
                                                                 monkeypatch):
    _write_gates(project, 'docker run -d --label dk.run="$DK_RUN_ID" img >/dev/null')
    monkeypatch.setenv("FAKE_DOCKER_FAIL", "rm")
    outcome = _run(project)
    err = capsys.readouterr().err
    assert f"ERROR: could not remove the Docker resources labelled dk.run={outcome.run_id}" in err
    assert "Run `dkify clean` to remove them" in err
    (event,) = _events(project, outcome.run_id, "docker_reap")
    assert "removal of container is already in progress" in event["error"]


def test_no_docker_on_path_calls_nothing(docker, monkeypatch):
    monkeypatch.setattr(task_cleanup.shutil, "which", lambda name: None)
    reaped = task_cleanup.reap_run("r1")
    assert reaped.skipped == "no docker on PATH" and reaped.error is None


def test_an_unreachable_daemon_is_not_an_error(docker, monkeypatch):
    monkeypatch.setenv("FAKE_DOCKER_DOWN", "1")
    reaped = task_cleanup.reap_run("r1")
    assert reaped.error is None and reaped.skipped.startswith("docker daemon not reachable")


def test_the_task_is_live_from_its_gates_to_its_cleanup(project, tmp_path_factory, docker):
    marks = tmp_path_factory.mktemp("live")
    _write_gates(project, f'echo "$DK_RUN_ID" > {marks}/run; while [ ! -e {marks}/go ]; do sleep 0.02; done')
    outcomes: list = []
    lane = threading.Thread(target=lambda: outcomes.append(_run(project)))
    lane.start()
    deadline = time.monotonic() + 60
    while not ((marks / "run").exists() and (marks / "run").read_text().strip()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    run_id = (marks / "run").read_text().strip()
    try:
        assert task_cleanup.live(run_id)
    finally:
        (marks / "go").touch()
        lane.join(timeout=60)
    assert outcomes[0].run_id == run_id
    assert not task_cleanup.live(run_id)
    assert not (task_cleanup.task_lock_dir() / f"{run_id}.lock").exists()


def test_a_crashed_task_is_no_longer_live(tmp_path):
    script = ("import sys, time; from dkify.pipeline import task_cleanup as t; "
              "h = t.hold('r-crash', {}); print('held', flush=True); time.sleep(60)")
    holder = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert task_cleanup.live("r-crash")
    finally:
        holder.kill()
        holder.wait()
    assert not task_cleanup.live("r-crash")


# ---------- dkify clean ----------

@pytest.fixture
def leftovers(docker, tmp_path_factory):
    existing = tmp_path_factory.mktemp("worktree")
    docker.seed(
        containers={
            "c-finished": ("db-finished", {"dk.run": "run-finished", "dk.task": "T1"}),
            "c-live": ("db-live", {"dk.run": "run-live", "dk.worktree": "/nonexistent/wt/T0"}),
            "c-run-wt-gone": ("db-run-wt-gone", {"dk.run": "run-other", "dk.worktree": "/nonexistent/wt/T5"}),
            # No dk.run: only a project rule may remove it, and dk.worktree alone is not one.
            "c-wt-only": ("db-wt-only", {"dk.worktree": "/nonexistent/wt/T2"}),
            "c-dkos-gone": ("dkos-test-pg-gone", {"dkos.test-db": "/nonexistent/wt/T3"}),
            "c-dkos-here": ("dkos-test-pg-here", {"dkos.test-db": str(existing)}),
            # dk-os's one shared test container (DKOSPLAT-104): every worktree's database
            # lives in it. Never removed, with or without dk.run, declared or not.
            "c-dkos-shared": ("dkos-test-pg-shared", {"dkos.test-db": "shared"}),
            "c-shared-with-run": ("db-shared-run", {"dk.run": "run-finished", "dkos.test-db": "shared"}),
            "c-task-only": ("db-task", {"dk.task": "T4"}),
            "c-unlabelled": ("dkos-test-pg", {}),
        },
        volumes={"v-finished": {"dk.run": "run-finished"}, "v-unlabelled": {}},
    )
    return docker


def _declare(project: Path, **clean) -> None:
    path = project / ".dk" / "config.yaml"
    config = yaml.safe_load(path.read_text())
    path.write_text(yaml.safe_dump({**config, "clean": clean}))


def _declare_dkos_label(project: Path) -> None:
    _declare(project, worktree_labels=["dkos.test-db"])


def test_clean_dry_run_lists_and_removes_nothing(project, leftovers):
    _declare_dkos_label(project)
    held = task_cleanup.hold("run-live", {})
    try:
        result = runner.invoke(app, ["clean", "--dry-run"])
    finally:
        task_cleanup.release(held, "run-live")
    assert result.exit_code == 0, result.output
    out = result.output
    assert "would remove container db-finished: run run-finished finished" in out
    assert "keeping container db-live: run run-live is live" in out  # even with its worktree gone
    assert "would remove container db-run-wt-gone: worktree gone (dk.worktree=/nonexistent/wt/T5)" in out
    assert ("keeping container db-wt-only: no dk.run label, and no project rule "
            "(clean.worktree_labels) removes it") in out
    assert "would remove container dkos-test-pg-gone: worktree gone (dkos.test-db=" in out
    assert "keeping container dkos-test-pg-here: worktree exists" in out
    assert "keeping container dkos-test-pg-shared: dkos.test-db=shared: a shared resource is never removed" in out
    assert "keeping container db-shared-run: dkos.test-db=shared: a shared resource is never removed" in out
    assert "keeping container db-task: no dk.run label" in out
    assert "would remove volume v-finished: run run-finished finished" in out
    assert "dkos-test-pg:" not in out and "v-unlabelled" not in out  # unlabelled: never listed
    assert "Would remove 3 container(s), 1 volume(s)" in out
    assert not any(c[:1] == ["rm"] or c[:2] == ["volume", "rm"] for c in leftovers.calls())
    assert len(leftovers.state()["containers"]) == 10


def test_clean_removes_what_is_finished_or_orphaned_and_nothing_else(project, leftovers):
    _declare_dkos_label(project)
    held = task_cleanup.hold("run-live", {})
    try:
        result = runner.invoke(app, ["clean"])
    finally:
        task_cleanup.release(held, "run-live")
    assert result.exit_code == 0, result.output
    assert "Removed 3 container(s), 1 volume(s)." in result.output
    state = leftovers.state()
    assert set(state["containers"]) == {"c-live", "c-wt-only", "c-dkos-here", "c-dkos-shared",
                                        "c-shared-with-run", "c-task-only", "c-unlabelled"}
    assert set(state["volumes"]) == {"v-unlabelled"}


def test_a_shared_resource_survives_clean_from_anywhere(tmp_path, leftovers, monkeypatch):
    """Outside any project nothing is declared: the `shared` guard still holds."""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0, result.output
    state = leftovers.state()["containers"]
    assert {"c-dkos-shared", "c-shared-with-run", "c-wt-only", "c-dkos-gone"} <= set(state)
    assert "c-finished" not in state


def test_clean_ignores_a_project_label_the_project_did_not_declare(project, leftovers):
    result = runner.invoke(app, ["clean", "--dry-run"])
    assert result.exit_code == 0
    assert "dkos-test-pg-gone" not in result.output


def test_clean_says_when_removal_fails(project, leftovers, monkeypatch):
    monkeypatch.setenv("FAKE_DOCKER_FAIL", "rm")
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 1
    assert "ERROR" in result.output and "already in progress" in result.output


def test_clean_without_a_daemon_says_so(project, docker, monkeypatch):
    monkeypatch.setenv("FAKE_DOCKER_DOWN", "1")
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0 and "not reachable" in result.output


def test_clean_runs_the_projects_own_reaper(project, docker, tmp_path_factory):
    """dk-os's worktree databases live inside one shared container, which Docker labels
    cannot describe: the project reaps them itself (`test-db.sh --reap --yes`)."""
    marks = tmp_path_factory.mktemp("reaper")
    _declare(project, command=f"echo reaped >> {marks}/real; echo reaper says hi",
             dry_run_command=f"echo previewed >> {marks}/dry")
    dry = runner.invoke(app, ["clean", "--dry-run"])
    assert dry.exit_code == 0 and "running `echo previewed" in dry.output
    assert (marks / "dry").read_text() == "previewed\n" and not (marks / "real").exists()
    real = runner.invoke(app, ["clean"])
    assert real.exit_code == 0 and "reaper says hi" in real.output
    assert (marks / "real").read_text() == "reaped\n"


def test_clean_dry_run_without_a_preview_only_says_what_it_would_run(project, docker):
    _declare(project, command="touch should-not-exist")
    result = runner.invoke(app, ["clean", "--dry-run"])
    assert result.exit_code == 0
    assert "would run `touch should-not-exist` (clean.command)" in result.output
    assert not (project / "should-not-exist").exists()


def test_a_failing_reaper_fails_clean(project, docker):
    _declare(project, command="echo nope >&2; exit 4")
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 1 and "nope" in result.output
    assert "ERROR echo nope >&2; exit 4 exited 4" in result.output


# ---------- task worktrees and branches no run accounts for ----------

RUN = "2026-10-06T04-31-01Z-dk-implement-c857d0ac28ad"  # the run that left T025 behind


def _git(cwd: Path, *args: str) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert out.returncode == 0, f"git {args}: {out.stderr}"
    return out.stdout.strip()


def _orphan(project: Path, task: str, *, prefix: str = "dkify/task/", run: str = RUN) -> tuple[Path, str]:
    """What an interrupt used to leave: a task worktree and its branch, in no ledger record."""
    branch, path = f"{prefix}{run}-{task}", project / ".dk" / "runs" / run / "worktrees" / task
    _git(project, "worktree", "add", "-q", "-b", branch, str(path))
    return path, branch


def _commit(worktree: Path, name: str) -> None:
    (worktree / name).write_text("work\n")
    _git(worktree, "add", name)
    _git(worktree, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", name)


def _dkify_branches(project: Path) -> set[str]:
    return set(_git(project, "branch", "--list", "dkify/*", "--format=%(refname:short)").split())


@pytest.fixture
def orphans(project, docker):
    """Five leftovers and three things that are not: see each assertion below."""
    made = {
        "clean": _orphan(project, "T025"),
        "dirty": _orphan(project, "T026"),
        "unmerged": _orphan(project, "T027"),
        "swarm": _orphan(project, "T028", prefix="dkify/wt/", run="2026-10-06T05-00-00Z-dk-swarm-aaaa"),
    }
    (made["dirty"][0] / "half.txt").write_text("half-written by the agent\n")
    (made["dirty"][0] / ".dk" / "gates.yaml").write_text("gates: []  # the agent edited this\n")
    _commit(made["unmerged"][0], "real-work.txt")
    _git(project, "branch", f"dkify/task/{RUN}-T030")                    # a bare branch, nothing on it
    _git(project, "branch", f"dkify/task/{RUN}-T031", made["unmerged"][1])  # a bare branch with a commit
    _git(project, "branch", "feature/mine")                               # not a task branch
    # Registered since DKOSPLAT-102: named by a registration, so it is `recover`'s, not clean's.
    from dkify.pipeline.implement import register_attempt
    registered = project / ".dk" / "runs" / RUN / "worktrees" / "T040"
    register_attempt(project, parent_run_id=RUN, agent="claude", feature="001-x", task_id="T040",
                     worktree=registered, branch=f"dkify/task/{RUN}-T040")
    _git(project, "worktree", "add", "-q", "-b", f"dkify/task/{RUN}-T040", str(registered))
    return made


def test_clean_dry_run_lists_task_leftovers_and_removes_nothing(project, orphans):
    before = _dkify_branches(project)
    result = runner.invoke(app, ["clean", "--dry-run"])
    assert result.exit_code == 0, result.output
    out = result.output
    assert f"would remove worktree .dk/runs/{RUN}/worktrees/T025 and branch dkify/task/{RUN}-T025: no run accounts for it" in out
    assert (f"would remove worktree .dk/runs/{RUN}/worktrees/T026 and branch dkify/task/{RUN}-T026: no run accounts "
            f"for it; its 2 uncommitted file(s) would be saved at refs/dkify/attempts/{RUN}/T026") in out
    assert f"keeping worktree .dk/runs/{RUN}/worktrees/T027 and branch dkify/task/{RUN}-T027: 1 commit(s)" in out
    assert "T028 and branch dkify/wt/2026-10-06T05-00-00Z-dk-swarm-aaaa-T028: no run accounts for it" in out
    assert f"would remove branch dkify/task/{RUN}-T030: no run accounts for it" in out
    assert f"keeping branch dkify/task/{RUN}-T031: 1 commit(s) are not in HEAD" in out
    assert "T040" not in out and "feature/mine" not in out
    assert all(path.is_dir() for path, _ in orphans.values()) and _dkify_branches(project) == before


def test_clean_removes_only_what_no_run_accounts_for_and_nothing_with_unmerged_commits(project, orphans):
    result = runner.invoke(app, ["clean"])
    assert result.exit_code == 0, result.output
    gone, kept = ("clean", "dirty", "swarm"), ("unmerged",)
    assert not any(orphans[name][0].exists() for name in gone)
    assert all(orphans[name][0].is_dir() for name in kept)
    assert _dkify_branches(project) == {f"dkify/task/{RUN}-T027", f"dkify/task/{RUN}-T031",
                                        f"dkify/task/{RUN}-T040"}
    assert (project / ".dk" / "runs" / RUN / "worktrees" / "T040").is_dir()  # registered: left to `recover`
    assert "feature/mine" in _git(project, "branch", "--list", "feature/*")
    # Nothing was destroyed: the dirty worktree's files are in the saved ref.
    ref = f"refs/dkify/attempts/{RUN}/T026"
    assert _git(project, "show", f"{ref}:half.txt") == "half-written by the agent"
    assert "the agent edited this" in _git(project, "show", f"{ref}:.dk/gates.yaml")
    assert "saved before its unrecorded worktree was removed" in _git(project, "log", "-1", "--format=%s", ref)
    assert "No Docker resource carries a dkify label." in result.output  # the Docker pass still runs


def test_a_worktree_a_ledger_record_names_is_never_a_leftover(project, docker):
    """A retained worktree of a recorded task is `implement recover`'s to adopt or discard."""
    _write_gates(project, "false")
    outcome = _run(project)
    assert outcome.status == "gate_failed"
    retained = Path(Ledger(project).load(outcome.run_id)["worktree"])
    assert retained.is_dir() and task_cleanup.task_orphans(project) == []
    assert "worktree" not in runner.invoke(app, ["clean", "--dry-run"]).output
    assert retained.is_dir()


def test_doctor_lists_task_leftovers_and_fix_removes_them(project, orphans):
    listed = runner.invoke(app, ["doctor", "--verbose"]).output
    assert "DK057" in listed and "6 task worktree(s) or branch(es) that no run accounts for" in listed
    fixed = runner.invoke(app, ["doctor", "--fix"]).output
    assert f"fixed worktree" in fixed and "T025" in fixed
    assert not orphans["clean"][0].exists() and not orphans["dirty"][0].exists()
    assert orphans["unmerged"][0].is_dir()  # commits not in HEAD: never removed
    assert _dkify_branches(project) == {f"dkify/task/{RUN}-T027", f"dkify/task/{RUN}-T031",
                                        f"dkify/task/{RUN}-T040"}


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


@pytest.fixture
def real_docker():
    """Opts a test out of conftest's `_no_real_docker`: it may talk to the real daemon."""


def test_a_real_container_labelled_with_the_run_is_removed(real_docker):
    image = _real_docker_image()
    if image is None:
        pytest.skip("no reachable Docker daemon with a local image (nothing is pulled)")
    run_id = f"dkosplat-103-test-{os.getpid()}-{time.monotonic_ns()}"
    created = subprocess.run(["docker", "create", "--label", f"dk.run={run_id}", image, "true"],
                             capture_output=True, text=True, timeout=60)
    assert created.returncode == 0, created.stderr
    try:
        reaped = task_cleanup.reap_run(run_id)
        assert reaped.error is None and reaped.containers == [created.stdout.strip()]
        left = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=dk.run={run_id}"],
                              capture_output=True, text=True, timeout=60)
        assert left.stdout.strip() == ""
    finally:
        subprocess.run(["docker", "rm", "-fv", created.stdout.strip()], capture_output=True, timeout=60)
