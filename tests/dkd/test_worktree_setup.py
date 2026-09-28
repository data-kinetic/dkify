"""dkify #424 — `execution.worktree_setup` on dkd's paths: a wave's task worktrees, and
once per in-place run.

A fresh `git worktree add` has none of the project's gitignored build outputs (the Prisma
client, workspace `dist/`, `node_modules`), so the gates failed to resolve workspace
imports until the agent built them itself. The setup builds them before the agent starts;
the rules are `dkd/worktree_setup.py`, the one copy the engine also loads. Real git in tmp
repos; `run_with_escalation` is scripted, so no model call is made.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import dkd.cli as cli_mod
from dkd import retry_policy
from dkd.agent.scheduler import Wave
from tests.dkd._roster import roster
from tests.dkd.test_sigint_bookkeeping import _escalation, _result, _task

FEATURE = "x"
TASKS = f".dk/specs/{FEATURE}/tasks.md"
ARTEFACT = "build/generated.txt"
MAKE_ARTEFACT = f"mkdir -p build && echo generated > {ARTEFACT}"
SRC = Path(__file__).resolve().parents[2] / "templates" / "scaffold-distributor" / "src" / "dkd"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout


def _repo(root: Path, **execution) -> Path:
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@e")
    _git(root, "config", "user.name", "T")
    (root / ".gitignore").write_text(".dk/*\n!.dk/specs/\n!.dk/config.yaml\nbuild/\n",
                                     encoding="utf-8")
    tasks = root / TASKS
    tasks.parent.mkdir(parents=True)
    tasks.write_text("# Tasks\n\n- [ ] T001 [P] do T001\n- [ ] T002 [P] do T002\n",
                     encoding="utf-8")
    (root / "README.md").write_text("readme\n", encoding="utf-8")
    config = {"name": "t", **({"execution": execution} if execution else {})}
    (root / ".dk" / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


class Agent:
    """Stands in for `run_with_escalation`: records what the checkout held, commits work."""

    def __init__(self):
        self.saw: dict[str, bool] = {}

    def __call__(self, **kw):
        root, tid = Path(kw["repo_root"]), kw["task"].task_id
        self.saw[tid] = (root / ARTEFACT).is_file()
        (root / f"{tid}.txt").write_text(tid, encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", f"{tid}: work")
        sha = _git(root, "rev-parse", "HEAD").strip()
        return _escalation(_result(tid, outcome="done", commit_sha=sha))


def _wave(repo: Path, monkeypatch, ids=("T001",)):
    agent = Agent()
    monkeypatch.setattr("dkd.escalation.run_with_escalation", agent)
    wave = Wave(phase_label="Phase 1", tasks=tuple(_task(t) for t in ids), parallel=True)
    results = cli_mod._run_wave_parallel(
        wave, repo_root=repo, config=roster(), feature=FEATURE,
        runs_dir=repo / ".dk" / "telemetry" / "runs", principles=repo / "principles.md",
        allow_self_review=False, no_commit=False, budget=None)
    return {r.run.task_id: r for r in results}, agent


def _setup_events(repo: Path) -> list[dict]:
    events = []
    for path in sorted((repo / ".dk/telemetry/runs").glob("*.transcript.jsonl")):
        events += [e["data"] for e in map(json.loads, path.read_text().splitlines())
                   if e["type"] == "worktree_setup"]
    return events


def _ledger(repo: Path, run_id: str) -> dict:
    from dkify.ledger import Ledger
    return Ledger(repo).load(run_id)


@pytest.fixture
def engine():
    """The wave and walk run tasks through the engine (and its ledger); the setup rules
    themselves, below, need neither."""
    pytest.importorskip("dkify.pipeline.implement")


# ---------- the four cases, on a wave ----------


@pytest.mark.usefixtures("engine")
def test_the_setup_output_is_there_before_the_agent_and_never_in_the_diff(tmp_path,
                                                                           monkeypatch):
    repo = _repo(tmp_path, worktree_setup=MAKE_ARTEFACT)

    results, agent = _wave(repo, monkeypatch, ids=("T001", "T002"))

    assert agent.saw == {"T001": True, "T002": True}
    assert {t: r.outcome for t, r in results.items()} == {"T001": "done", "T002": "done"}
    assert ARTEFACT not in _git(repo, "log", "--all", "--name-only", "--format=")
    assert (repo / "T001.txt").exists() and (repo / "T002.txt").exists()
    events = _setup_events(repo)
    assert sorted(e["task_id"] for e in events) == ["T001", "T002"]
    assert all(e["ok"] and e["commands"] == [MAKE_ARTEFACT] for e in events)


@pytest.mark.usefixtures("engine")
@pytest.mark.parametrize("command, named", [
    ("echo changed > README.md", "README.md"),
    ("echo stray > stray.txt", "stray.txt"),
])
def test_a_setup_that_writes_a_tracked_file_fails_the_lane_clearly(tmp_path, monkeypatch,
                                                                  command, named, capsys):
    repo = _repo(tmp_path, worktree_setup=[MAKE_ARTEFACT, command])

    results, agent = _wave(repo, monkeypatch)

    assert agent.saw == {}, "an agent ran on top of the setup's changes"
    res = results["T001"]
    assert res.outcome == "failed" and res.commit_sha is None
    assert "worktree setup changed tracked files" in res.run.error
    assert named in res.run.error
    out = " ".join(capsys.readouterr().out.split())
    assert named in out and "gitignored" in out
    record = _ledger(repo, res.run_id)
    assert record["result"]["environment"]["category"] == "worktree_setup"
    assert not (repo / "stray.txt").exists()
    assert (repo / "README.md").read_text() == "readme\n"


@pytest.mark.usefixtures("engine")
def test_a_failing_setup_is_environment_failed_with_no_escalation(tmp_path, monkeypatch):
    repo = _repo(tmp_path, worktree_setup="echo 'prisma: schema not found' >&2; exit 4")

    results, agent = _wave(repo, monkeypatch)

    assert agent.saw == {}, "run_with_escalation (and so any escalation) never started"
    res = results["T001"]
    assert res.outcome == "failed"
    assert res.outcome not in retry_policy.RETRYABLE_OUTCOMES
    assert "environment failure (worktree_setup)" in res.run.error
    assert "not escalated" in res.run.error
    record = _ledger(repo, res.run_id)
    assert record["outcome"] == "failed"
    assert record["result"]["environment"]["category"] == "worktree_setup"
    assert "prisma: schema not found" in record["result"]["worktree_setup"]["output"]
    # The blocker is in main's blockers.md, committed with the wave's bookkeeping.
    blockers = repo / f".dk/specs/{FEATURE}/memory/blockers.md"
    assert "environment failure (worktree_setup)" in blockers.read_text()
    assert _git(repo, "status", "--porcelain", "--", ".dk/specs").strip() == ""
    # The checkout is kept for inspection and `recover`.
    assert Path(record["worktree"]).is_dir()
    [event] = _setup_events(repo)
    assert event["ok"] is False and event["exit_code"] == 4


@pytest.mark.usefixtures("engine")
def test_a_setup_that_runs_out_of_time_is_stopped(tmp_path, monkeypatch):
    repo = _repo(tmp_path, worktree_setup="sleep 30", worktree_setup_timeout_s=1)

    results, agent = _wave(repo, monkeypatch)

    assert agent.saw == {}
    res = results["T001"]
    assert res.outcome == "failed"
    assert "did not finish within 1s" in res.run.error
    [event] = _setup_events(repo)
    assert event["timed_out"] is True and event["elapsed_ms"] < 15_000


@pytest.mark.usefixtures("engine")
def test_no_key_is_todays_behaviour(tmp_path, monkeypatch):
    repo = _repo(tmp_path)

    results, agent = _wave(repo, monkeypatch)

    assert agent.saw == {"T001": False}
    assert results["T001"].outcome == "done"
    assert _setup_events(repo) == []


# ---------- in place: once per run ----------


def _walk(repo: Path, monkeypatch, agent):
    monkeypatch.setattr("dkd.escalation.run_with_escalation", agent)
    monkeypatch.setattr("dkify.pipeline.swarm.plan_waves",
                        lambda *a, **k: [["T001"], ["T002"]])
    monkeypatch.setattr(cli_mod, "_reconcile_landed", lambda *a, **k: set())
    cli_mod._walk_feature(
        repo_root=repo, config=roster(), feature=FEATURE,
        tasks=[_task("T001"), _task("T002")], parallel=1, allow_self_review=False,
        no_commit=False, dry_run=False)


@pytest.mark.usefixtures("engine")
def test_an_in_place_walk_runs_the_setup_once_before_its_first_task(tmp_path, monkeypatch):
    log = tmp_path / "setup.log"
    (tmp_path / "repo").mkdir()
    repo = _repo(tmp_path / "repo", worktree_setup=[MAKE_ARTEFACT, f"pwd >> {log}"])
    agent = Agent()

    _walk(repo, monkeypatch, agent)

    assert agent.saw == {"T001": True, "T002": True}
    assert [Path(p).resolve() for p in log.read_text().split()] == [repo.resolve()]
    assert ARTEFACT not in _git(repo, "log", "--all", "--name-only", "--format=")


@pytest.mark.usefixtures("engine")
def test_an_in_place_walk_whose_setup_fails_runs_no_task(tmp_path, monkeypatch):
    repo = _repo(tmp_path, worktree_setup="exit 2")
    agent = Agent()

    import typer
    with pytest.raises(typer.Exit):
        _walk(repo, monkeypatch, agent)

    assert agent.saw == {}
    blockers = (repo / f".dk/specs/{FEATURE}/memory/blockers.md").read_text()
    assert "T001: environment failure (worktree_setup)" in blockers


# ---------- the rules themselves, standalone ----------


def test_settings_reads_a_command_or_a_list_and_nothing_else():
    from dkd.worktree_setup import SetupConfig, settings
    assert settings(None) is None and settings({}) is None
    assert settings({"worktree_setup": "  "}) is None
    assert settings({"worktree_setup": "a && b"}) == SetupConfig(("a && b",), 600)
    assert settings({"worktree_setup": ["a", "b"], "worktree_setup_timeout_s": 5}) == \
        SetupConfig(("a", "b"), 5)
    assert settings({"worktree_setup": "a", "worktree_setup_timeout_s": "x"}).timeout_s == 600
    for bad in ({"cmd": "a"}, ["a", 3], 7):
        with pytest.raises(ValueError, match="worktree_setup must be"):
            settings({"worktree_setup": bad})


def test_the_setup_imports_neither_dkify_nor_dkd():
    """dkd must work without the engine, and the engine loads this file outside dkd."""
    imported = set()
    for node in ast.walk(ast.parse((SRC / "worktree_setup.py").read_text())):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= set(sys.stdlib_module_names) | {"__future__"}, imported


def test_the_setup_runs_in_a_bare_interpreter(tmp_path):
    """No dkd package, no dkify, no site-packages: `-S -I` and the file alone."""
    repo = _repo(tmp_path)
    code = ("import importlib.util, os, sys\n"
            f"s = importlib.util.spec_from_file_location('w', {str(SRC / 'worktree_setup.py')!r})\n"
            "m = importlib.util.module_from_spec(s); sys.modules['w'] = m\n"
            "s.loader.exec_module(m)\n"
            f"r = m.run_setup({str(repo)!r}, m.SetupConfig(({MAKE_ARTEFACT!r},)), "
            "env=dict(os.environ))\n"
            "print(r.ok)\n")
    out = subprocess.run([sys.executable, "-S", "-I", "-c", code], capture_output=True,
                         text=True, timeout=60, check=False, env={"PATH": "/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "True"
    assert (repo / ARTEFACT).is_file()


def test_run_setup_runs_with_the_env_it_is_given(tmp_path):
    from dkd.worktree_setup import SetupConfig, run_setup
    repo = _repo(tmp_path)
    result = run_setup(repo, SetupConfig(('test "$MARK" = scrubbed',)),
                       env={"PATH": "/usr/bin:/bin", "MARK": "scrubbed"})
    assert result.ok, result.output


def _daemon(pidfile: Path) -> str:
    """A shell fragment that starts a daemon in its OWN session (as turbo, gradle and
    sccache do), which escapes the setup's process group and inherits its stdout."""
    code = (f"import os, time; os.setsid(); open({str(pidfile)!r}, 'w')"
            ".write(str(os.getpid())); time.sleep(60)")
    return f'"{sys.executable}" -c "{code}" &'


def _run_bounded(repo: Path, commands: tuple[str, ...], timeout_s: int, pidfile: Path):
    """`run_setup` in a child with a HARD deadline: a hang fails the test, never the run."""
    code = ("import importlib.util, json, os, sys\n"
            f"s = importlib.util.spec_from_file_location('w', {str(SRC / 'worktree_setup.py')!r})\n"
            "m = importlib.util.module_from_spec(s); sys.modules['w'] = m\n"
            "s.loader.exec_module(m)\n"
            f"r = m.run_setup({str(repo)!r}, m.SetupConfig({commands!r}, {timeout_s}), "
            "env=dict(os.environ))\n"
            "print(json.dumps(r.event()))\n")
    try:
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             timeout=45, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail("run_setup hung past its own timeout on a daemon holding its output")
    finally:
        try:
            import os
            import signal
            os.kill(int(pidfile.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_timeout_holds_when_a_daemon_escapes_the_process_group(tmp_path):
    """#450 review: the post-kill read waited for EOF on a pipe the daemon still held."""
    (tmp_path / "repo").mkdir()
    repo = _repo(tmp_path / "repo")
    pidfile = tmp_path / "daemon.pid"
    result = _run_bounded(repo, (f"{_daemon(pidfile)} sleep 30",), 2, pidfile)
    assert result["ok"] is False and result["timed_out"] is True
    assert result["elapsed_ms"] < 20_000


def test_a_setup_that_leaves_a_daemon_running_still_finishes(tmp_path):
    """The same daemon on the success path: the command exits, so the setup is done."""
    (tmp_path / "repo").mkdir()
    repo = _repo(tmp_path / "repo")
    pidfile = tmp_path / "daemon.pid"
    result = _run_bounded(repo, (f"{_daemon(pidfile)} echo started", "echo next"), 20,
                          pidfile)
    assert result["ok"] is True, result
    assert "started" in result["output"] and "next" in result["output"]
    assert result["elapsed_ms"] < 15_000


def test_the_snapshot_never_reads_a_file_whole(tmp_path, monkeypatch):
    """#55: an in-place run's untracked files can be a corpus; hash them in chunks."""
    from dkd import worktree_setup

    repo = _repo(tmp_path)
    (repo / "corpus.bin").write_bytes(b"x" * (3 * worktree_setup._CHUNK + 7))

    def whole(self):
        raise AssertionError(f"read whole: {self}")

    monkeypatch.setattr(Path, "read_bytes", whole)
    state = worktree_setup.tracked_state(repo, {"PATH": "/usr/bin:/bin"})
    import hashlib
    expected = hashlib.sha256(b"x" * (3 * worktree_setup._CHUNK + 7)).hexdigest()
    assert state["corpus.bin"] == f"??:{expected}"


# ---------- in place, a failed setup leaves the checkout as it found it ----------

LITTER = "echo edit >> README.md; mkdir -p gen && echo new > gen/new.txt"


@pytest.mark.usefixtures("engine")
@pytest.mark.parametrize("tail, extra", [("exit 1", {}),
                                         ("sleep 30", {"worktree_setup_timeout_s": 1})])
def test_a_failed_in_place_setup_restores_the_checkout(tmp_path, monkeypatch, capsys, tail,
                                                        extra):
    """#450 Bugbot: in place, the setup runs in the user's real checkout. A setup that
    wrote files and then failed or timed out left them there, and the next `dkd run`
    refused the unclean tree."""
    import typer

    from dkd.git.rollback import working_tree_clean

    repo = _repo(tmp_path, worktree_setup=[MAKE_ARTEFACT, f"{LITTER}; {tail}"], **extra)
    agent = Agent()

    with pytest.raises(typer.Exit):
        _walk(repo, monkeypatch, agent)

    assert agent.saw == {}
    assert (repo / "README.md").read_text() == "readme\n"
    assert not (repo / "gen").exists()
    assert (repo / ARTEFACT).is_file(), "gitignored output is not the setup's litter"
    assert working_tree_clean(repo), _git(repo, "status", "--porcelain")
    out = " ".join(capsys.readouterr().out.split())
    assert "Restored the checkout" in out and "gen/new.txt" in out
    blockers = (repo / f".dk/specs/{FEATURE}/memory/blockers.md").read_text()
    assert "T001: environment failure (worktree_setup)" in blockers


def test_an_in_place_restore_never_touches_what_was_not_clean_before(tmp_path):
    """A file already untracked or edited before the setup is the user's: named, kept."""
    from dkd.worktree_setup import SetupConfig, run_setup

    repo = _repo(tmp_path)
    (repo / "mine.txt").write_text("mine\n")
    result = run_setup(repo, SetupConfig(("echo more >> mine.txt; echo x > gen.txt; "
                                          "exit 1",)),
                       env={"PATH": "/usr/bin:/bin"}, in_place=True)
    assert not result.ok
    assert (repo / "mine.txt").read_text() == "mine\nmore\n"
    assert not (repo / "gen.txt").exists()
    assert "removed gen.txt" in result.reason
    assert "NOT restored" in result.reason and "mine.txt" in result.reason
    assert "git status" in result.reason


def test_a_task_worktree_is_left_as_it_is_for_recover(tmp_path):
    """Not in place: the throwaway worktree keeps what the setup did, for `recover`."""
    from dkd.worktree_setup import SetupConfig, run_setup

    repo = _repo(tmp_path)
    result = run_setup(repo, SetupConfig(("echo edit >> README.md; exit 1",)),
                       env={"PATH": "/usr/bin:/bin"})
    assert not result.ok and result.changed == ("README.md",)
    assert "Restored" not in result.reason
    assert (repo / "README.md").read_text() == "readme\nedit\n"


# ---------- reading .dk/config.yaml ----------


def test_only_a_missing_config_means_no_setup(tmp_path):
    (tmp_path / ".dk").mkdir()
    assert cli_mod._load_worktree_setup(tmp_path) is None
    (tmp_path / ".dk" / "config.yaml").write_text("")
    assert cli_mod._load_worktree_setup(tmp_path) is None


@pytest.mark.parametrize("body, said", [
    ("execution: [unclosed\n", "cannot be read"),
    ("- a list\n", "must be a mapping"),
])
def test_an_unparseable_config_is_refused_not_skipped(tmp_path, capsys, body, said):
    import typer

    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text(body)
    with pytest.raises(typer.Exit) as exc:
        cli_mod._load_worktree_setup(tmp_path)
    assert exc.value.exit_code == 2
    assert said in " ".join(capsys.readouterr().out.split())


def test_an_unreadable_config_is_refused_not_skipped(tmp_path, capsys):
    import os

    import typer

    if os.geteuid() == 0:
        pytest.skip("root reads a mode-000 file")
    path = tmp_path / ".dk" / "config.yaml"
    path.parent.mkdir()
    path.write_text("execution:\n  worktree_setup: make\n")
    path.chmod(0)
    try:
        with pytest.raises(typer.Exit) as exc:
            cli_mod._load_worktree_setup(tmp_path)
    finally:
        path.chmod(0o644)
    assert exc.value.exit_code == 2
    assert "cannot be read" in " ".join(capsys.readouterr().out.split())


@pytest.mark.parametrize("move", [
    "git mv README.md MOVED.md",                  # a staged rename (R)
    "git rm -q README.md",                        # a staged deletion (D)
    "rm README.md",                               # an unstaged deletion
    "mkdir moved && git mv README.md moved/README.md",  # into a new directory
])
def test_an_in_place_restore_undoes_a_move_or_removal_of_a_clean_file(tmp_path, move):
    """#450 Bugbot: the snapshot dropped a rename's SOURCE, so the restore removed the
    destination and left the clean original deleted, while claiming it had restored."""
    from dkd.git.rollback import working_tree_clean
    from dkd.worktree_setup import SetupConfig, run_setup

    repo = _repo(tmp_path)
    result = run_setup(repo, SetupConfig((f"{move}; exit 1",)),
                       env={"PATH": "/usr/bin:/bin"}, in_place=True)
    assert not result.ok
    assert (repo / "README.md").read_text() == "readme\n"
    assert not (repo / "MOVED.md").exists() and not (repo / "moved").exists()
    assert working_tree_clean(repo), _git(repo, "status", "--porcelain")
    assert "README.md" in result.changed
    assert "Restored the checkout" in result.reason and "NOT restored" not in result.reason
