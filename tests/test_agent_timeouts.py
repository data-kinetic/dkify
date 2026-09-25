"""#373: a hung agent is stopped by an idle timeout, not only by the 30-minute wall clock.

DK-OS-v3's T007 agent sat for 21 minutes with 6s of CPU and no writes, under the wall cap,
and blocked the implement run until an operator killed it. These tests use stub agents
that only sleep, print or write files, with timeouts of a second or two, so nothing here
spends anything.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import agent_timeouts
from dkify.ledger import Ledger
from dkify.runtime import agent_process
from dkify.runtime.agent_process import IdleTimeout

runner = CliRunner()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return bool(state.strip()) and not state.strip().startswith("Z")


def _script(tmp_path: Path, body: str, name: str = "agent.py") -> list[str]:
    path = tmp_path / name
    path.write_text("import os, sys, time, pathlib, subprocess\n" + body)
    return [sys.executable, str(path)]


#: Records its own pid and a grandchild's (same process group), then goes silent.
SILENT = (
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "pathlib.Path(os.environ['PIDS']).write_text(f'{os.getpid()} {child.pid}')\n"
    "time.sleep(60)\n"
)


@pytest.fixture(autouse=True)
def _home(tmp_path_factory, monkeypatch):
    """Never read the real `~/.claude`: the claude probe looks under HOME."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return home


@pytest.fixture
def fast_poll(monkeypatch):
    monkeypatch.setattr(agent_process, "IDLE_POLL_S", 0.1)
    monkeypatch.setattr(agent_process, "GRACE_S", 1.0)


# ---------- agent_process.run ----------

def test_a_silent_agent_is_stopped_by_the_idle_timeout_with_its_whole_group(tmp_path, fast_poll, monkeypatch):
    pids = tmp_path / "pids"
    monkeypatch.setenv("PIDS", str(pids))
    work = tmp_path / "tree"
    work.mkdir()
    started = time.monotonic()
    with pytest.raises(IdleTimeout) as caught:
        agent_process.run(_script(tmp_path, SILENT), timeout=30, idle_timeout=1,
                          activity=agent_process.tree_activity([work]))
    assert time.monotonic() - started < 10
    assert caught.value.reason == "idle"
    assert isinstance(caught.value, subprocess.TimeoutExpired)
    leader, grandchild = map(int, pids.read_text().split())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (_alive(leader) or _alive(grandchild)):
        time.sleep(0.05)
    assert not _alive(leader) and not _alive(grandchild)
    assert not agent_process.live()


def test_an_agent_that_keeps_printing_is_not_idle_but_hits_the_wall(tmp_path, fast_poll):
    argv = _script(tmp_path, "while True:\n    print('working', flush=True); time.sleep(0.1)\n")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        agent_process.run(argv, timeout=2, idle_timeout=0.5)
    assert not isinstance(caught.value, IdleTimeout)
    assert getattr(caught.value, "reason", "wall") == "wall"
    assert time.monotonic() - started >= 2
    assert "working" in caught.value.output


def test_an_agent_that_keeps_writing_files_is_not_idle_but_hits_the_wall(tmp_path, fast_poll):
    work = tmp_path / "tree" / "deep" / "er"
    work.mkdir(parents=True)
    argv = _script(tmp_path, f"i = 0\nwhile True:\n    i += 1\n"
                             f"    pathlib.Path({str(work)!r}, f'f{{i}}.txt').write_text('x')\n"
                             f"    time.sleep(0.1)\n")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        agent_process.run(argv, timeout=2, idle_timeout=0.5,
                          activity=agent_process.tree_activity([tmp_path / "tree"]))
    assert not isinstance(caught.value, IdleTimeout)
    assert time.monotonic() - started >= 2


def test_stdin_input_survives_the_idle_polling(tmp_path, fast_poll):
    argv = _script(tmp_path, "time.sleep(0.5)\nprint(sys.stdin.read().upper())\n")
    result = agent_process.run(argv, input="body on stdin", timeout=10, idle_timeout=5)
    assert result.stdout.strip() == "BODY ON STDIN"


def test_rewriting_one_file_counts_as_activity(tmp_path, fast_poll):
    target = tmp_path / "tree" / "same.txt"
    target.parent.mkdir()
    argv = _script(tmp_path, f"for i in range(15):\n"
                             f"    pathlib.Path({str(target)!r}).write_text(str(i)); time.sleep(0.1)\n")
    result = agent_process.run(argv, timeout=10, idle_timeout=0.5,
                               activity=agent_process.tree_activity([target.parent]))
    assert result.returncode == 0


def test_idle_zero_disables_the_idle_timeout(tmp_path, fast_poll):
    argv = _script(tmp_path, "time.sleep(1.5)\n")
    result = agent_process.run(argv, timeout=10, idle_timeout=0)
    assert result.returncode == 0


def test_wall_zero_disables_the_wall_timeout(tmp_path, fast_poll):
    argv = _script(tmp_path, "for _ in range(15):\n    print('.', flush=True); time.sleep(0.1)\n")
    result = agent_process.run(argv, timeout=0, idle_timeout=1)
    assert result.returncode == 0 and result.stdout.count(".") == 15


def test_the_mtime_walk_is_bounded_and_skips_dependency_trees(tmp_path):
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x")
    before = agent_process.newest_mtime(tmp_path)
    time.sleep(0.02)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("y")
    assert agent_process.newest_mtime(tmp_path) == before
    time.sleep(0.02)
    (tmp_path / "src" / "a.py").write_text("z")
    assert agent_process.newest_mtime(tmp_path) > before
    for i in range(50):
        (tmp_path / f"f{i}").write_text("")
    assert agent_process.newest_mtime(tmp_path, limit=5) > 0


# ---------- config ----------

def _config(project: Path) -> Path:
    return project / ".dk" / "config.yaml"


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "impl", "--ai", "claude", "--no-git", "--profile", "dev"]
    ).exit_code == 0
    return tmp_path


def test_timeouts_default_when_the_config_predates_them(project):
    data = yaml.safe_load(_config(project).read_text())
    assert "timeout_s" not in (data.get("execution") or {})
    # Idle None: unset, the per-agent default policy (see the buffered/streaming tests).
    assert agent_timeouts(project) == (1800, None)
    assert agent_timeouts({}) == (1800, None)
    assert agent_timeouts({"execution": "bogus"}) == (1800, None)
    assert agent_timeouts({"execution": {"timeout_s": -3, "idle_timeout_s": "x"}}) == (1800, None)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert agent_timeouts(project) == (1800, None)
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


def test_timeout_keys_are_settable_readable_and_validated(project):
    for key, value in (("execution.timeout_s", "900"), ("execution.idle_timeout_s", "0")):
        result = runner.invoke(app, ["config", "set", key, value])
        assert result.exit_code == 0, result.output
    assert agent_timeouts(project) == (900, 0)
    got = runner.invoke(app, ["config", "get", "execution.idle_timeout_s"])
    assert got.exit_code == 0 and got.output.strip() == "0"
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0

    data = yaml.safe_load(_config(project).read_text())
    for bad in (-1, "ten", True):
        data["execution"]["idle_timeout_s"] = bad
        _config(project).write_text(yaml.safe_dump(data))
        result = runner.invoke(app, ["config", "validate"])
        assert result.exit_code != 0, bad
        assert "idle_timeout_s" in result.output


def test_the_config_reaches_the_invocation(project):
    from dkify.runtime.invoke import build
    runner.invoke(app, ["config", "set", "execution.timeout_s", "120"])
    runner.invoke(app, ["config", "set", "execution.idle_timeout_s", "45"])
    spec, _argv, _run = build("claude", "dk-plan", project_root=project)
    assert (spec.timeout_s, spec.idle_timeout_s) == (120, 45)
    spec, _argv, _run = build("claude", "dk-plan", project_root=project, timeout_s=7, idle_timeout_s=0)
    assert (spec.timeout_s, spec.idle_timeout_s) == (7, 0)


# ---------- implement, end to end with a stub `claude` ----------

TASKS = """## Phase 1

- [ ] T001 Hangs — `src/a.txt`
- [ ] T002 Runs — `src/b.txt`
"""

STUB = f"""#!{sys.executable}
import os, pathlib, subprocess, sys, time
prompt = " ".join(sys.argv)
if "001-x T001" in prompt:  # T002's prompt names T001 too, in its ledger summary
    pathlib.Path("src").mkdir(exist_ok=True)
    pathlib.Path("src/a.txt").write_text("half of T001\\n")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pathlib.Path(os.environ["PIDS"]).write_text(f"{{os.getpid()}} {{child.pid}}")
    time.sleep(float(os.environ.get("STUB_SLEEP", "60")))
    sys.exit(0)
with open(os.environ["CALLS"], "a") as f:
    f.write("T002\\n")
print("{{}}")
"""


@pytest.fixture
def feature(project, tmp_path_factory, monkeypatch, fast_poll):
    d = project / ".dk" / "specs" / "001-x"
    d.mkdir(parents=True, exist_ok=True)
    (d / "tasks.md").write_text(TASKS)
    (d / "spec.md").write_text("# Feature\n## Clarifications\nAccepted.\n")
    (d / "plan.md").write_text("# Plan\nDo it.\n")
    from dkify.pipeline.refinement import certify_refinement
    certify_refinement(project, "001-x", adopted=True)
    (project / ".dk" / "gates.yaml").write_text(yaml.safe_dump(
        {"gates": [{"name": "ok", "command": "true", "must_exit": 0, "timeout_s": 30}]}))
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=project, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=project, capture_output=True)

    outside = tmp_path_factory.mktemp("outside")
    bindir = outside / "bin"
    bindir.mkdir()
    (bindir / "claude").write_text(STUB)
    (bindir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PIDS", str(outside / "pids"))
    monkeypatch.setenv("CALLS", str(outside / "calls"))
    return outside


def _set_timeouts(project: Path, wall: int, idle: int) -> None:
    data = yaml.safe_load(_config(project).read_text())
    data.setdefault("execution", {}).update({"timeout_s": wall, "idle_timeout_s": idle})
    _config(project).write_text(yaml.safe_dump(data))
    subprocess.run(["git", "commit", "-qam", "timeouts"], cwd=project, capture_output=True)


def _task_record(project: Path, parent_id: str, task_id: str) -> dict:
    ledger = Ledger(project)
    return ledger.load(next(r["run_id"] for r in ledger.children(parent_id)
                            if r.get("task_id") == task_id))


def _transcript_events(project: Path, run_id: str) -> list[str]:
    import json
    path = Ledger(project).transcript_path(run_id)
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_a_hung_task_is_recorded_as_an_idle_timeout_saved_and_keep_going_moves_on(project, feature):
    from dkify.pipeline.implement import implement_feature

    _set_timeouts(project, wall=60, idle=1)
    started = time.monotonic()
    parent_id, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                            stop_on_failure=False, no_review=True)
    assert time.monotonic() - started < 40

    assert [o.task_id for o in outcomes] == ["T001", "T002"]
    hung = outcomes[0]
    assert hung.status == "failed" and hung.cause == "timeout"
    assert "timeout (idle)" in hung.detail and "1s" in hung.detail
    # keep-going went on to T002, which really ran.
    assert (feature / "calls").read_text().split() == ["T002"]

    record = _task_record(project, parent_id, "T001")
    assert record["outcome"] == "timeout"
    assert record["result"]["timeout"] == {"reason": "idle", "limit_s": 1}
    events = _transcript_events(Path(record.get("worktree") or project), record["run_id"])
    assert any(e["type"] == "timeout" and e["data"].get("reason") == "idle" for e in events)

    # The whole group is gone, grandchild included.
    leader, grandchild = map(int, (feature / "pids").read_text().split())
    assert not _alive(leader) and not _alive(grandchild)

    # #334: the half-written work was saved to a ref before the rollback removed it.
    recovery = record["result"]["recovery"]
    assert recovery["ref"] == f"refs/dkify/attempts/{record['run_id']}/T001"
    shown = subprocess.run(["git", "show", f"{recovery['commit']}:src/a.txt"], cwd=project,
                           capture_output=True, text=True)
    assert shown.stdout == "half of T001\n"
    assert not (project / "src" / "a.txt").exists()


def test_a_wall_timeout_is_told_apart_from_an_idle_one(project, feature):
    from dkify.pipeline.implement import implement_feature

    _set_timeouts(project, wall=2, idle=0)
    parent_id, outcomes = implement_feature(project, agent="claude", feature="001-x",
                                            only=["T001"], no_review=True)
    assert outcomes[0].cause == "timeout"
    assert "timeout (wall)" in outcomes[0].detail
    record = _task_record(project, parent_id, "T001")
    assert record["result"]["timeout"] == {"reason": "wall", "limit_s": 2}


def test_the_implement_table_shows_the_reason(project, feature):
    _set_timeouts(project, wall=60, idle=1)
    result = runner.invoke(app, ["implement", "run", "--agent", "claude", "--feature", "001-x",
                                 "--task", "T001", "--no-review"])
    assert result.exit_code == 1, result.output
    assert "timeout (idle)" in " ".join(result.output.split())


# ---------- dkd's in-process provider loop ----------

def test_dkd_in_process_loop_timeout_records_a_wall_reason(tmp_path, monkeypatch):
    """dkd's CLI agents go through `run_headless` and get both limits above. Its direct
    provider loop runs in-process (no child to stop): it has the wall clock only, and its
    record now says so the same way."""
    from types import SimpleNamespace

    # First: it puts the vendored dkd on sys.path, or skips without its extras.
    from tests.test_dkd_turn_halt_label import _project as dkd_project
    from dkify.pipeline.implement import implement_task
    from dkd.agent.loop import LoopHalt
    from dkd.budget import Budget
    from dkd.pipeline_adapter import ProviderInvocation
    from dkd.router import resolve_for_project, resolve_reviewer
    from dkd.score import load_default_prices
    import dkd.pipeline_adapter as adapter

    cfg, task = dkd_project(tmp_path)
    monkeypatch.setattr("dkd.agent.executor._client_for", lambda *a: SimpleNamespace())

    def loop(**kwargs):
        raise LoopHalt("timeout", f"timeout (wall): exceeded timeout_s={kwargs['config'].timeout_s}")

    monkeypatch.setattr(adapter, "run_loop", loop)
    impl = resolve_for_project(task, cfg, tmp_path)
    provider = ProviderInvocation(cfg, task, Budget(cfg.policy.budget_usd_per_run,
                                                    load_default_prices(tmp_path)),
                                  impl, resolve_reviewer(task, impl, cfg))
    outcome = implement_task(tmp_path, agent=impl.agent, feature="001-x", task_id=task.task_id,
                             model=impl.alias, invoke=provider,
                             budget_usd=cfg.policy.budget_usd_per_run)
    assert outcome.cause == "timeout"
    assert "timeout (wall)" in outcome.detail
    record = Ledger(tmp_path).load(outcome.run_id)
    assert record["result"]["timeout"] == {"reason": "wall",
                                           "limit_s": cfg.policy.per_task_timeout_s}


# ---------- the default policy: idle only where there is a live signal ----------

def _stub(bindir: Path, name: str, body: str) -> None:
    bindir.mkdir(exist_ok=True)
    (bindir / name).write_text(f"#!{sys.executable}\nimport sys, time\n{body}")
    (bindir / name).chmod(0o755)


def _run_stub(project: Path, agent: str, **kwargs):
    from dkify.runtime.invoke import run_headless
    return run_headless(agent, "dk.review", project_root=project, body="review",
                        finalize_export=False, **kwargs).run


@pytest.fixture
def default_idle_1s(project, monkeypatch, fast_poll, tmp_path_factory):
    """The default idle limit shrunk to 1s, and a bin dir on PATH for stub agents."""
    from dkify.config import registry
    monkeypatch.setattr(registry, "DEFAULT_AGENT_IDLE_TIMEOUT_S", 1)
    bindir = tmp_path_factory.mktemp("stubs")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    return bindir


def _idle_event(project: Path, run) -> dict:
    return next(e["data"] for e in _transcript_events(project, run.run_id)
                if e["type"] == "idle_timeout")


def test_a_buffered_agent_without_a_probe_is_not_idle_killed_by_default(project, default_idle_1s):
    # gemini runs with `-o json`: nothing on stdout until it exits, and no transcript.
    _stub(default_idle_1s, "gemini", "time.sleep(2.5)\nprint('{}')\n")
    run = _run_stub(project, "gemini", timeout_s=30)
    assert run.outcome != "timeout", run.error
    event = _idle_event(project, run)
    assert event["armed"] is False and "buffers its output" in event["reason"]


def test_a_buffered_agent_is_idle_killed_when_the_limit_is_set_explicitly(project, default_idle_1s):
    _stub(default_idle_1s, "gemini", "time.sleep(30)\n")
    runner.invoke(app, ["config", "set", "execution.idle_timeout_s", "1"])
    started = time.monotonic()
    run = _run_stub(project, "gemini", timeout_s=30)
    assert time.monotonic() - started < 20
    assert run.outcome == "timeout" and run.result["timeout"]["reason"] == "idle"
    assert _idle_event(project, run)["armed"] is True


def test_a_streaming_agent_is_idle_killed_by_default(project, default_idle_1s):
    # codex runs `exec --json`: a JSONL event per step, so a stalled stream is a hang.
    _stub(default_idle_1s, "codex", "sys.stdin.read()\nprint('{\"type\": \"turn.started\"}', flush=True)\n"
                                    "time.sleep(30)\n")
    started = time.monotonic()
    run = _run_stub(project, "codex", timeout_s=30)
    assert time.monotonic() - started < 20
    assert run.outcome == "timeout" and run.result["timeout"] == {"reason": "idle", "limit_s": 1}
    event = _idle_event(project, run)
    assert event["armed"] is True and event["signal"] == "stdout"


def test_the_claude_probe_watches_only_this_agents_session_log(tmp_path, _home):
    from dkify.agents.claude import ClaudeIntegration
    from dkify.agents.runtime import ArgvSpec, InvocationSpec

    cwd = tmp_path / "proj"
    cwd.mkdir()
    logs = _home / ".claude" / "projects" / str(cwd.resolve()).replace("/", "-").replace("_", "-")
    logs.mkdir(parents=True)
    other = logs / "other-session.jsonl"
    other.write_text("{}\n")
    spec = InvocationSpec(command="dk-plan", body="", run_id="r", result_path=tmp_path / "r.json",
                          cwd=cwd)
    probe = ClaudeIntegration().transcript_probe(spec, ArgvSpec(argv=["claude"], cwd=cwd))
    assert probe() == ()
    other.write_text("{}\n{}\n")          # another session, busy in the same cwd
    assert probe() == ()
    mine = logs / "new-session.jsonl"        # this agent's log, created after the launch
    mine.write_text("{}\n")
    first = probe()
    assert [p for p, *_ in first] == [str(mine)]
    mine.write_text("{}\n{}\n")
    assert probe() != first
