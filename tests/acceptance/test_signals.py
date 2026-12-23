"""Black-box: a signalled dkify ends its children instead of orphaning them (DKOSPLAT-99).

Each site that starts a long-lived child runs, through its own command, a fixture tree
(tests/fixtures/process_tree.py: the command, a child and a grandchild, all recording their pid and sleeping).
The signal goes to the dkify process ONLY, as `kill <pid>` or a supervisor sends it, never to its group. The
test then waits on process state, never on time passing, until the tree is gone, and checks what the command
said and how it exited: 128 + the signal, and an interrupted gate is neither a pass nor a silent nothing.
On origin/main 5f46d03d (2026-10-08) every case here left the tree running or ended silently, except the gate
timeout, which was already right.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import REPO
from test_swarm import TWO_WAVES
from test_swarm import make_repo as swarm_repo
from test_task_loop import FEATURE, GEN_TASKS, make_repo

TREE = REPO / "tests" / "fixtures" / "process_tree.py"
RUN_TREE = f"{sys.executable} {TREE}"
DK = [sys.executable, "-m", "dkify"]
SIGNALS = pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])


def _wait_for(condition, what: str, limit: float = 30.0) -> None:
    deadline = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < deadline, f"timed out after {limit:.0f}s waiting for {what}"
        time.sleep(0.02)


def _ps(pids: list[int]) -> dict[int, tuple[int, str, str]]:
    """pid -> (ppid, state, command) for those of `pids` that exist. Only those: another process's command
    can hold newlines, so the whole table is not parsed."""
    if not pids:
        return {}
    out = subprocess.run(["ps", "-ww", "-o", "pid=,ppid=,stat=,command=", "-p", ",".join(map(str, pids))],
                         capture_output=True, text=True).stdout
    rows = (line.split(None, 3) for line in out.splitlines())
    return {int(r[0]): (int(r[1]), r[2], r[3]) for r in rows if len(r) == 4 and r[0].isdigit() and r[1].isdigit()}


class Tree:
    """The pids one fixture tree recorded, and which of them still run: never a zombie, and never another
    test's process behind a reused pid (each command line names this tree's own pid file)."""

    def __init__(self, tmp: Path, *, depth: int = 3, stubborn: bool = False):
        self.file, self.depth, self.extra = tmp / "tree.pids", depth, {}
        self.env = {"TREE_PIDS": str(self.file), "TREE_DEPTH": str(depth), "TREE_STUBBORN": "1" if stubborn else ""}

    def pids(self) -> dict[int, int]:
        lines = self.file.read_text().splitlines() if self.file.is_file() else []
        return {int(pid): int(depth) for depth, pid in (line.split() for line in lines)}

    def up(self, trees: int = 1) -> dict[int, int]:
        _wait_for(lambda: len(self.pids()) >= trees * self.depth, "the fixture tree to start", limit=60)
        return self.pids()

    def watch(self, pid: int, marker: str) -> None:
        """Also count `pid` (its command must contain `marker`, a path of this test's): the uv between dkify
        and a plugin."""
        self.extra[pid] = marker

    def live(self) -> list[int]:
        wanted = {pid: str(self.file) for pid in self.pids()} | self.extra
        table = _ps(list(wanted))
        return sorted(p for p, marker in wanted.items()
                      if p in table and not table[p][1].startswith("Z") and marker in table[p][2])

    def gone(self) -> None:
        _wait_for(lambda: not self.live(), "the tree to be gone (it outlived the signalled dkify)")


@pytest.fixture
def trees():
    made: list[Tree] = []

    def make(tmp: Path, **kw) -> Tree:
        made.append(Tree(tmp, **kw))
        return made[-1]

    yield make
    for tree in made:  # a red run leaks nothing: SIGKILL, by pid, only what this test's trees started
        for pid in tree.live():
            os.kill(pid, signal.SIGKILL)


def _as_from_a_terminal() -> None:
    """A runner may start the tests with SIGINT ignored (a background job does): dkify keeps an ignored
    signal ignored, so the owner starts with the dispositions a terminal or a supervisor gives it."""
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.SIG_DFL)


class Owner:
    """One dkify process. Its output goes to files: an orphan still holding a pipe must not hang the test."""

    def __init__(self, argv: list[str], cwd: Path, env: dict, tmp: Path):
        self.out, self.err = tmp / "dkify.out", tmp / "dkify.err"
        with self.out.open("w") as out, self.err.open("w") as err:
            self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                         preexec_fn=_as_from_a_terminal)

    def signal(self, sig: int) -> None:
        self.proc.send_signal(sig)  # this pid only, not its group

    def wait(self) -> int:
        try:
            return self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            raise AssertionError(f"dkify was still running 60s after the signal\n{self.text()}") from None

    def text(self) -> str:
        return self.out.read_text() + self.err.read_text()

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.out.read_text().splitlines() if line.startswith("{")]

    def result(self) -> dict:
        found = [e for e in self.events() if e.get("event") == "result"]
        assert found, f"no result line:\n{self.text()}"
        return found[-1]


def _gates(run: str, teardown: str = "", timeout_s: int = 600) -> str:
    extra = f"teardown = '{teardown}'\n" if teardown else ""
    return f'[gates]\npreset = "none"\nextra = [{{ name = "g", run = "{run}", timeout_s = {timeout_s} }}]\n{extra}'


# ---------- the gate runner: `gates run`, `task verify`, `[gates] teardown`

@SIGNALS
def test_an_interrupted_gate_is_ended_reported_and_not_a_pass(tmp_path, trees, sig) -> None:
    tree, marks = trees(tmp_path), tmp_path / "teardown.ran"
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates(RUN_TREE, f"touch {marks}"))
    owner = Owner([*DK, "--json", "gates", "run"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    [gate] = [e for e in owner.events() if e.get("event") == "gate.result"]
    assert (gate["outcome"], gate["passed"], gate["exit"]) == ("interrupted", False, -sig)
    assert owner.result()["verdict"] == "interrupted"
    assert marks.is_file()  # the teardown still ran


@SIGNALS
def test_an_interrupted_teardown_is_said_and_the_gates_verdict_stands(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates("true", RUN_TREE))
    owner = Owner([*DK, "--json", "gates", "run"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    [teardown] = [e for e in owner.events() if e.get("event") == "task.teardown"]
    assert teardown["interrupted"] == sig.name
    assert owner.result()["verdict"] == "pass"


@SIGNALS
def test_task_verify_interrupted_commits_rolls_back_and_records_nothing(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates(RUN_TREE))
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    head = repo.head()
    owner = Owner([*DK, "--json", "task", "verify", "T001"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    result = owner.result()
    assert result["outcome"] == "interrupted" and result["reason"] == f"g: interrupted by {sig.name}"
    assert repo.head() == head and (repo.root / "gen/a.txt").read_text() == "work\n" and repo.attempts() == []


@pytest.mark.timing  # the tree must be up before the gate's 5 s run out; a starved worker can miss that
def test_a_gate_that_times_out_takes_its_tree_with_it(tmp_path, trees) -> None:
    """Already right before DKOSPLAT-99 (DKOSPLAT-102): kept here so the table's timeout row has a test."""
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config=_gates(RUN_TREE, timeout_s=5))
    owner = Owner([*DK, "--json", "gates", "run"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    assert owner.wait() == 1, owner.text()
    tree.gone()
    assert owner.result()["verdict"] == "timeout" and len(tree.pids()) == 3


# ---------- `dkify plugin exec` and a plugin gate: dkify → uv → the plugin → its child → its grandchild

def _plugin_repo(tmp_path: Path, config: str = ""):
    """A project with plugin `demo` installed from a local marketplace (no network). Its runtime is an empty
    uv project and its entry `dk-demo` is the fixture tree, first on PATH; the real uv runs it."""
    repo = make_repo(tmp_path, GEN_TASKS, config=config)
    market, entry = tmp_path / "market", tmp_path / "market/plugins/demo"
    files = {
        "plugin.yaml": 'schema: dk.plugin.v1\nname: demo\nversion: 1.0.0\ndescription: demo\nrequires:\n'
                       '  dkify: ">=3.5.0,<4"\nruntime:\n  path: runtime\n  entry: dk-demo\n',
        "runtime/pyproject.toml": '[project]\nname = "dk-demo"\nversion = "0.1.0"\n',
        "skills/run/SKILL.md": "---\ndescription: 'run the demo'\n---\n\nRun it.\n",
    }
    for rel, text in files.items():
        (entry / rel).parent.mkdir(parents=True, exist_ok=True)
        (entry / rel).write_text(text)
    (market / "marketplace.yaml").write_text(
        "schema: dk.marketplace.v1\nname: mkt\nvisibility: private\nentries:\n  - name: demo\n    kind: plugin\n"
        '    path: plugins/demo\n    version: 1.0.0\n    requires: {dkify: ">=3.5.0,<4"}\n    description: demo\n')
    for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=T", "-c", "user.email=t@example.com",
                                                 "commit", "-qm", "demo"], ["tag", "demo--v1.0.0"]):
        subprocess.run(["git", *argv], cwd=market, check=True, capture_output=True)
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    (bin_dir / "dk-demo").write_text(f"#!/bin/sh\nexec {RUN_TREE} \"$@\"\n")
    (bin_dir / "dk-demo").chmod(0o755)
    repo.env |= {"PATH": f"{bin_dir}{os.pathsep}{repo.env['PATH']}", "UV_OFFLINE": "1"}
    repo.dk("config", "set", "marketplace.sources", json.dumps([str(market)]), expect=0)
    repo.dk("plugin", "add", "demo", expect=0)
    return repo


def _uv_of(tree: Tree, pids: dict[int, int], home: str) -> int:
    """uv, the plugin's parent; its command names the runtime under this test's DKIFY_HOME."""
    top = next(pid for pid, depth in pids.items() if depth == tree.depth)
    uv = _ps([top])[top][0]
    tree.watch(uv, home)
    return uv


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP], ids=["SIGTERM", "SIGINT", "SIGHUP"])
def test_plugin_exec_signalled_ends_uv_the_plugin_and_its_children(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = _plugin_repo(tmp_path)
    owner = Owner([*DK, "plugin", "exec", "demo", "--", "run"], repo.root, repo.env | tree.env, tmp_path)
    _uv_of(tree, tree.up(), repo.env["DKIFY_HOME"])
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    assert f"interrupted by {sig.name}" in owner.err.read_text()


def test_a_plugin_child_that_ignores_sigterm_is_killed_after_the_grace(tmp_path, trees) -> None:
    tree = trees(tmp_path, stubborn=True)
    repo = _plugin_repo(tmp_path)
    owner = Owner([*DK, "plugin", "exec", "demo", "--", "run"], repo.root, repo.env | tree.env, tmp_path)
    _uv_of(tree, tree.up(), repo.env["DKIFY_HOME"])
    owner.signal(signal.SIGTERM)
    assert owner.wait() == 143, owner.text()
    tree.gone()


def test_uv_killed_under_plugin_exec_is_128_plus_the_signal_and_takes_the_plugin(tmp_path, trees) -> None:
    tree = trees(tmp_path)
    repo = _plugin_repo(tmp_path)
    owner = Owner([*DK, "plugin", "exec", "demo", "--", "run"], repo.root, repo.env | tree.env, tmp_path)
    os.kill(_uv_of(tree, tree.up(), repo.env["DKIFY_HOME"]), signal.SIGKILL)
    assert owner.wait() == 137, owner.text()  # was 247: -9 handed to sys.exit
    tree.gone()


@SIGNALS
def test_task_verify_interrupted_in_a_plugin_gate_ends_it_and_says_so(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = _plugin_repo(tmp_path, config='[gates]\npreset = "none"\nplugins = ["demo"]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    owner = Owner([*DK, "--json", "task", "verify", "T001"], repo.root, repo.env | tree.env, tmp_path)
    _uv_of(tree, tree.up(), repo.env["DKIFY_HOME"])
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    result = owner.result()
    assert (result["outcome"], result["reason"]) == ("interrupted", f"plugin gate demo: interrupted by {sig.name}")
    assert repo.attempts() == [] and (repo.root / "gen/a.txt").read_text() == "work\n"


# ---------- `[execution] worktree_setup` (swarm prepare: one setup per lane, in threads)

@SIGNALS
def test_swarm_prepare_signalled_ends_every_lanes_setup(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = swarm_repo(tmp_path, TWO_WAVES, '[gates]\npreset = "none"\n'
                      f'[execution]\nworktree_setup = "{RUN_TREE}"\n')
    owner = Owner([*DK, "--json", "swarm", "prepare"], repo.root, repo.env | tree.env, tmp_path)
    tree.up(trees=2)  # wave 1 is T001 and T002
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()


def test_a_stopped_swarm_starts_no_further_setup_command(tmp_path) -> None:
    """Each lane's first command survives the SIGTERM to its group (it exits 0): its pool thread must not then
    start the second, nor the git that checks tracked state, once the interrupted dkify ended the groups.
    The trap is the shell's own (no `sh -c` inside it): a shell that does not exec its last command would
    otherwise die of the TERM itself, the lane would fail, and nothing would show the thread refused."""
    first = 'trap \\"touch $DK_WORKTREE.trapped; exit 0\\" TERM; touch $DK_WORKTREE.up; while :; do sleep 0.1; done'
    repo = swarm_repo(tmp_path, TWO_WAVES, '[gates]\npreset = "none"\n'
                      f'[execution]\nworktree_setup = ["{first}", "touch $DK_WORKTREE.second"]\n')
    owner = Owner([*DK, "--json", "swarm", "prepare"], repo.root, repo.env, tmp_path)
    worktrees = lambda suffix: list(repo.root.glob(f".dk/runs/*/worktrees/*.{suffix}"))
    _wait_for(lambda: len(worktrees("up")) == 2, "both lanes' first setup command to start", limit=60)
    owner.signal(signal.SIGTERM)
    assert owner.wait() == 128 + signal.SIGTERM, owner.text()
    assert len(worktrees("trapped")) == 2, "a lane's first command did not survive the TERM to exit 0"
    assert worktrees("second") == [], "a pool thread started a setup command after the interrupt"


# ---------- tag checks (`dkify tag check`, and `dkify check`'s tags leg)

def _tag(timeout_s: int = 300) -> str:
    return f'[tags.SLOW]\ntitle = "slow"\nenforce = [{{ command = "{RUN_TREE}", must_exit = 0, timeout_s = {timeout_s} }}]\n'


@SIGNALS
def test_a_signalled_tag_check_ends_its_command(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config=_tag())
    owner = Owner([*DK, "tag", "check"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()


@pytest.mark.timing  # as above: the tree must be up before the 5 s run out
def test_a_tag_command_that_times_out_takes_its_tree_with_it(tmp_path, trees) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config=_tag(timeout_s=5))
    owner = Owner([*DK, "tag", "check"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    assert owner.wait() == 1, owner.text()
    tree.gone()
    assert "timed out" in owner.text()


# ---------- `harness verify`: the app CLI's `--describe --json`

@SIGNALS
def test_a_signalled_harness_verify_ends_the_describe_call(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS)
    repo.dk("harness", "new", "ops", "--verb", "run", "--cli", RUN_TREE, expect=0)
    owner = Owner([*DK, "harness", "verify"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()


# ---------- dkify's own git calls that run the project's hooks: commit, `worktree add`, `switch -c`

def _hook(root: Path, name: str) -> None:
    hook = root / ".git" / "hooks" / name
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(f"#!/bin/sh\nexec {RUN_TREE}\n")
    hook.chmod(0o755)


@SIGNALS
def test_task_verify_interrupted_in_a_commit_hook_unticks_and_says_so(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    head, tasks = repo.head(), (repo.root / f".dk/specs/{FEATURE}/tasks.md").read_text()
    _hook(repo.root, "pre-commit")
    owner = Owner([*DK, "--json", "task", "verify", "T001"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    assert owner.result()["reason"] == f"the commit: interrupted by {sig.name}"
    assert repo.head() == head and (repo.root / f".dk/specs/{FEATURE}/tasks.md").read_text() == tasks
    assert repo.attempts() == []


@SIGNALS
def test_task_verify_interrupted_after_the_commit_landed_reports_and_records_it(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    head = repo.head()
    _hook(repo.root, "post-commit")
    owner = Owner([*DK, "--json", "task", "verify", "T001"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
    result, sha = owner.result(), repo.head()
    assert sha != head and (result["outcome"], result["commit"], result["interrupted"]) == ("done", sha, sig.name)
    assert "Nothing was committed" not in owner.text()
    assert [(a["outcome"], a["commit"], a["interrupted"]) for a in repo.attempts()] == [("done", sha, sig.name)]


@SIGNALS
def test_swarm_prepare_interrupted_in_a_post_checkout_hook_ends_it(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = swarm_repo(tmp_path, TWO_WAVES, '[gates]\npreset = "none"\n')
    _hook(repo.root, "post-checkout")
    owner = Owner([*DK, "--json", "swarm", "prepare"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()


@SIGNALS
def test_feature_new_interrupted_in_a_post_checkout_hook_ends_it(tmp_path, trees, sig) -> None:
    tree = trees(tmp_path)
    repo = make_repo(tmp_path, GEN_TASKS)
    _hook(repo.root, "post-checkout")
    owner = Owner([*DK, "feature", "new", "signals"], repo.root, repo.env | tree.env, tmp_path)
    tree.up()
    owner.signal(sig)
    assert owner.wait() == 128 + sig, owner.text()
    tree.gone()
