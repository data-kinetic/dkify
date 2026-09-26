"""#424: `execution.worktree_setup` gives a fresh task worktree the project's gitignored
build outputs before its agent runs — on the engine's paths (swarm lanes, `implement run`).

The dkd side (waves, and the in-place walk) is `templates/scaffold-distributor/tests/
test_worktree_setup.py`; the rules both run are the one file `dkd/worktree_setup.py`.
Real git, real worktrees; the agent is scripted. [NOLOG]
"""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.implement import implement_feature
from dkify.pipeline.swarm import run_swarm

runner = CliRunner()
FEATURE = "001-x"
ARTEFACT = "build/generated.txt"
MAKE_ARTEFACT = f"mkdir -p build && echo generated > {ARTEFACT}"


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=True).stdout


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], capture_output=True,
                   check=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "impl", "--ai", "claude", "--no-git", "--profile", "dev"]).exit_code == 0
    d = tmp_path / ".dk" / "specs" / FEATURE
    d.mkdir(parents=True, exist_ok=True)
    (d / "tasks.md").write_text("## Phase 1\n\n- [ ] T001 First thing — `src/a.txt`\n")
    (d / "spec.md").write_text("# Feature\n## Clarifications\nAccepted.\n")
    (d / "plan.md").write_text("# Plan\nImplement it.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(tmp_path, FEATURE, adopted=True)
    (tmp_path / ".dk" / "gates.yaml").write_text(yaml.safe_dump(
        {"gates": [{"name": "g", "command": "true", "must_exit": 0, "timeout_s": 30}]}))
    with (tmp_path / ".gitignore").open("a") as fh:
        fh.write("\nbuild/\n")
    (tmp_path / "README.md").write_text("readme\n")
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=tmp_path, capture_output=True,
                       check=True)
    _commit(tmp_path, "base")
    assert runner.invoke(app, ["graph", "build"]).exit_code == 0
    _commit(tmp_path, "graph")
    return tmp_path


def _commit(root, message):
    subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-qm", message], cwd=root, capture_output=True,
                   check=False)  # nothing to commit is fine


def _configure(project, **execution):
    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    data.setdefault("execution", {}).update(execution)
    path.write_text(yaml.safe_dump(data))
    _commit(project, "config")


@dataclass
class _Completed:
    run: Run


class Agent:
    """Records what the checkout held when it started, then writes its task's file."""

    def __init__(self):
        self.saw: list[bool] = []

    def __call__(self, agent, command, *, project_root, parent_run_id=None, **kwargs):
        root = Path(project_root)
        self.saw.append((root / ARTEFACT).is_file())
        (root / "src").mkdir(exist_ok=True)
        (root / "src/a.txt").write_text("work\n")
        run = Run(run_id=make_run_id(command, agent), command=command, kind="task",
                  parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
                  ended_at=utc_now(), outcome="done")
        Ledger(root).save(run)
        return _Completed(run=run)


def _run(project, path, agent):
    """(outcome of T001, the batch's run id) on `path`: `swarm` or `implement`."""
    if path == "swarm":
        parent, waves = run_swarm(project, agent="claude", feature=FEATURE, invoke=agent,
                                  no_review=True)
        return waves[0].workers[0], parent
    parent, outcomes = implement_feature(project, agent="claude", feature=FEATURE,
                                         invoke=agent, no_review=True)
    return outcomes[0], parent


def _events(project, run_id, kind="worktree_setup"):
    path = Ledger(project).transcript_path(run_id)
    if not path.exists():
        return []
    return [e["data"] for e in map(json.loads, path.read_text().splitlines())
            if e["type"] == kind]


PATHS = ["swarm", "implement"]


@pytest.mark.parametrize("path", PATHS)
def test_the_setup_output_is_there_before_the_agent_and_never_in_the_task_diff(project, path):
    _configure(project, worktree_setup=MAKE_ARTEFACT)
    agent = Agent()

    outcome, parent = _run(project, path, agent)

    assert agent.saw == [True], "the agent started without the setup's build output"
    assert outcome.status in ("done", "merged"), outcome.detail
    record = Ledger(project).load(outcome.run_id)
    # `implement run` ticks tasks.md in the lane; swarm ticks it on the target.
    assert [f for f in record["files_touched"] if not f.startswith(".dk/")] == ["src/a.txt"]
    assert ARTEFACT not in _git(project, "log", "--all", "--name-only", "--format=")
    assert (project / "src/a.txt").read_text() == "work\n"
    [event] = _events(project, parent)
    assert event["ok"] is True and event["task_id"] == "T001"
    assert event["commands"] == [MAKE_ARTEFACT]
    # A worktree holding only ignored output is still clean enough to remove after merge.
    assert _git(project, "worktree", "list", "--porcelain").count("worktree ") == 1


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("command, named", [
    ("echo changed > README.md", "README.md"),        # a tracked file
    ("echo stray > stray.txt", "stray.txt"),          # untracked and not ignored
    ("git commit -q --allow-empty -m setup", "HEAD"),  # it moved HEAD
])
def test_a_setup_that_changes_tracked_state_fails_the_lane_naming_it(project, path, command,
                                                                     named):
    _configure(project, worktree_setup=[MAKE_ARTEFACT, command])
    agent = Agent()

    outcome, _parent = _run(project, path, agent)

    assert agent.saw == [], "an agent ran on top of the setup's changes"
    assert outcome.status == "failed"
    assert "worktree setup changed tracked files" in outcome.detail
    assert named in outcome.detail
    assert "gitignored" in outcome.detail
    record = Ledger(project).load(outcome.run_id)
    assert record["result"]["environment"]["category"] == "worktree_setup"
    assert any(named in c for c in record["result"]["worktree_setup"]["changed"])


@pytest.mark.parametrize("path", PATHS)
def test_a_failing_setup_is_an_environment_failure_with_a_blocker_and_no_escalation(
        project, path):
    _configure(project, escalate="on", escalation_chain={"code": ["mid", "premium"]},
               worktree_setup="echo 'ERR_PNPM_FETCH_404 @repo/database' >&2; exit 3")
    agent = Agent()

    outcome, parent = _run(project, path, agent)

    assert agent.saw == [], "no agent may run on a checkout whose setup failed"
    assert outcome.status == "failed"
    record = Ledger(project).load(outcome.run_id)
    assert record["outcome"] == "failed"
    env = record["result"]["environment"]
    assert env["category"] == "worktree_setup"
    assert "exited 3" in env["reason"]
    assert "err_pnpm_fetch_404" in env["signature"].lower()
    assert "escalation" not in record["result"]
    rows = [r for r in Ledger(project).index() if r.get("task_id") == "T001"]
    assert [r["run_id"] for r in rows] == [outcome.run_id], "exactly one record, no retry"
    assert record["blockers"] and "not escalated" in record["blockers"][0]
    blockers = (project / ".dk/specs" / FEATURE / "memory/blockers.md").read_text()
    assert "environment failure (worktree_setup)" in blockers
    # The lane's output is in the batch's transcript, and the checkout is kept.
    [event] = _events(project, parent)
    assert event["ok"] is False and "ERR_PNPM_FETCH_404" in event["output"]
    assert Path(record["result"]["recovery"]["worktree"]).is_dir()
    # Not landed: a plain re-run dispatches it again once the environment is fixed.
    from dkify.pipeline.implement import task_view
    assert task_view(project, FEATURE).runnable_ids == ["T001"]


@pytest.mark.parametrize("path", PATHS)
def test_a_setup_that_runs_out_of_time_is_stopped_and_fails_the_lane(project, path):
    _configure(project, worktree_setup="sleep 30", worktree_setup_timeout_s=1)
    agent = Agent()

    outcome, _parent = _run(project, path, agent)

    assert agent.saw == []
    record = Ledger(project).load(outcome.run_id)
    setup = record["result"]["worktree_setup"]
    assert setup["timed_out"] is True and setup["elapsed_ms"] < 15_000
    assert "did not finish within 1s" in record["result"]["environment"]["reason"]


@pytest.mark.parametrize("path", PATHS)
def test_no_key_is_todays_behaviour(project, path):
    from dkify.pipeline.retry_policy import worktree_setup
    assert worktree_setup().settings(yaml.safe_load(
        (project / ".dk/config.yaml").read_text()).get("execution")) is None
    agent = Agent()

    outcome, parent = _run(project, path, agent)

    assert agent.saw == [False]
    assert outcome.status in ("done", "merged"), outcome.detail
    assert _events(project, parent) == []


def test_implement_run_sets_up_every_tasks_own_fresh_worktree(project, tmp_path_factory):
    """`implement run` gives each task a FRESH worktree from HEAD, so a build output made in
    one is not in the next: the setup runs in each, not once in the main checkout."""
    log = tmp_path_factory.mktemp("log") / "setup.log"
    (project / ".dk/specs" / FEATURE / "tasks.md").write_text(
        "## Phase 1\n\n- [ ] T001 First — `src/a.txt`\n- [ ] T002 Second — `src/b.txt`\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, FEATURE, adopted=True)
    _configure(project, worktree_setup=[MAKE_ARTEFACT, f"pwd >> {log}"])
    saw = []

    def agent(agent, command, *, project_root, parent_run_id=None, arguments="", **kw):
        root = Path(project_root)
        task = arguments.split()[1]
        saw.append((task, (root / ARTEFACT).is_file()))
        (root / "src").mkdir(exist_ok=True)
        (root / f"src/{'a' if task == 'T001' else 'b'}.txt").write_text(task)
        run = Run(run_id=make_run_id(command, agent), command=command, kind="task",
                  parent_run_id=parent_run_id, agent=agent, started_at=utc_now(),
                  ended_at=utc_now(), outcome="done")
        Ledger(root).save(run)
        return _Completed(run=run)

    _parent, outcomes = implement_feature(project, agent="claude", feature=FEATURE,
                                          invoke=agent, no_review=True)
    assert [o.status for o in outcomes] == ["done", "done"], [o.detail for o in outcomes]
    assert saw == [("T001", True), ("T002", True)]
    ran_in = log.read_text().split()
    assert len(ran_in) == 2 and all("/worktrees/T00" in p for p in ran_in)


def test_a_malformed_key_is_refused_before_anything_runs(project):
    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    data.setdefault("execution", {})["worktree_setup"] = {"cmd": "pnpm install"}
    path.write_text(yaml.safe_dump(data))
    agent = Agent()
    with pytest.raises(RuntimeError, match="worktree_setup must be a shell command"):
        run_swarm(project, agent="claude", feature=FEATURE, invoke=agent, no_review=True)
    assert agent.saw == []
    result = runner.invoke(app, ["config", "validate"])
    assert result.exit_code != 0 and "worktree_setup" in result.output


def test_the_keys_are_settable_and_validated(project):
    from dkify.pipeline.retry_policy import worktree_setup
    for key, value in (("execution.worktree_setup", "pnpm install --prefer-offline"),
                       ("execution.worktree_setup_timeout_s", "900")):
        assert runner.invoke(app, ["config", "set", key, value]).exit_code == 0
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0
    got = worktree_setup().settings(
        yaml.safe_load((project / ".dk/config.yaml").read_text())["execution"])
    assert got.commands == ("pnpm install --prefer-offline",) and got.timeout_s == 900
    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    for bad in (0, "ten"):
        data["execution"]["worktree_setup_timeout_s"] = bad
        path.write_text(yaml.safe_dump(data))
        result = runner.invoke(app, ["config", "validate"])
        assert result.exit_code != 0 and "worktree_setup_timeout_s" in result.output


def test_one_copy_of_the_rules_standard_library_only():
    """dkd imports it, the engine loads the same file — no dkify, no dkd, no yaml in it."""
    import ast
    import sys

    from dkify.config.registry import DEFAULT_WORKTREE_SETUP_TIMEOUT_S
    from dkify.pipeline.retry_policy import packaged_dkd_path, worktree_setup

    source = packaged_dkd_path("worktree_setup")
    assert Path(worktree_setup().__file__).resolve() == source.resolve()
    imported = set()
    for node in ast.walk(ast.parse(source.read_text())):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not node.level
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}, imported
    assert worktree_setup().DEFAULT_TIMEOUT_S == DEFAULT_WORKTREE_SETUP_TIMEOUT_S


def test_a_failed_swarm_setup_commits_its_blocker_and_the_users_work_comes_back(project):
    """#450 Bugbot: the lane's blocker went into the target's blockers.md uncommitted,
    where it met the pre-flight stash restore; the checkout was left dirty."""
    _configure(project, worktree_setup="exit 3")
    (project / "README.md").write_text("the user's own edit\n")
    agent = Agent()

    outcome, _parent = _run(project, "swarm", agent)

    assert agent.saw == [] and outcome.status == "failed"
    assert (project / "README.md").read_text() == "the user's own edit\n"
    assert _git(project, "status", "--porcelain").splitlines() == [" M README.md"]
    assert _git(project, "stash", "list") == ""
    blockers = f".dk/specs/{FEATURE}/memory/blockers.md"
    assert "environment failure (worktree_setup)" in _git(project, "show", f"HEAD:{blockers}")
    message = _git(project, "log", "-1", "--format=%an%n%B")
    assert f"record blockers for {FEATURE}/T001" in message
    assert "Buy the ticket. Take the ride." in message
