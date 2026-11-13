"""Black-box: a plugin gate (`[gates] plugins`, dk.plugin-gate.v1) never hangs `task verify`, never passes
unseen when it did not judge, and in a task worktree of a connected checkout it is told the connection; and a
Ctrl-C inside `plugin add|update|remove` is an interruption (130), not a failure (1).

The plugin is `demo` from a local marketplace (test_signals' fixture: no network, the real uv). Its entry is a
script first on PATH: the fixture process tree for the timeout, else a stand-in connector that answers as the
jev connector does, judged when the connection's marker exists and `skipped` (exit 0) when it does not.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

from test_signals import DK, RUN_TREE, Owner, _plugin_repo, _ps, _uv_of, _wait_for, trees  # noqa: F401
from test_task_loop import FEATURE, Repo

GATED = '[gates]\npreset = "none"\nplugins = ["demo"]\n'


def _entry(tmp_path: Path, script: str) -> None:
    path = tmp_path / "fakebin" / "dk-demo"
    path.write_text(script)
    path.chmod(0o755)


# The connector half of the contract, as the jev connector reads it: the marker lives in the connection's root.
CONNECTOR = """#!/bin/sh
cat >/dev/null
echo "$DK_PROJECT_ROOT|$DK_CONNECTION_ROOT|${OPENROUTER_API_KEY:+an OpenRouter key}" >> "$DEMO_LOG"
if [ -f "${DK_CONNECTION_ROOT:-$DK_PROJECT_ROOT}/.dk/runs/ops/egress.json" ]; then
  echo '{"schema":"dk.plugin-gate.v1","verdict":"pass","via":"dk-os"}'
else
  echo '{"schema":"dk.plugin-gate.v1","verdict":"skipped","skipped":"no_api_key"}'
fi
"""


def _connector_repo(tmp_path: Path) -> Repo:
    repo = _plugin_repo(tmp_path, config=GATED)
    _entry(tmp_path, CONNECTOR)
    repo.env["DEMO_LOG"] = str(tmp_path / "demo.log")
    repo.commit_all("install the demo connector")
    return repo


def _result(out: str) -> dict:
    # A result line is a `dk.log.v1` event: it now leads with `ts`, so match the event, not the prefix.
    return [
        json.loads(line)
        for line in out.splitlines()
        if line.startswith("{") and '"event": "result"' in line
    ][-1]


# ---------- 1. a plugin gate that hangs is stopped, with all it started, and is a timeout: never a pass

def test_a_plugin_gate_that_hangs_times_out_with_its_tree_and_is_red(tmp_path, trees) -> None:
    tree = trees(tmp_path)
    repo = _plugin_repo(tmp_path, config=GATED + "plugin_timeout_s = 5\n")
    _entry(tmp_path, "#!/bin/sh\nexit 0\n")
    repo.dk("plugin", "exec", "demo", "--", "warm", expect=0)  # uv builds the runtime's venv outside the clock
    _entry(tmp_path, f'#!/bin/sh\nexec {RUN_TREE} "$@"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    owner = Owner([*DK, "--json", "task", "verify", "T001"], repo.root, repo.env | tree.env, tmp_path)
    _uv_of(tree, tree.up(), repo.env["DKIFY_HOME"])
    deadline = time.monotonic() + 60
    while owner.proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.1)
    if owner.proc.poll() is None:
        owner.proc.kill()
        owner.proc.wait()
        raise AssertionError(f"task verify still waited on the plugin gate 60s later\n{owner.text()}")
    assert owner.proc.returncode == 1, owner.text()
    tree.gone()
    result = owner.result()
    assert (result["outcome"], result["reason"]) == ("gate_failed", "plugin gate demo: timed out after 5s")
    [attempt] = repo.attempts()
    assert attempt["plugin_gates"]["demo"]["verdict"] == "timeout"
    assert [(g["name"], g["outcome"], g["passed"]) for g in attempt["gates"]] == [("plugin:demo", "timeout", False)]


# ---------- 2. Ctrl-C inside `plugin add|update|remove`: the tree is restored and the exit is 130, not 1

# git, except the one call `sync` makes inside the install transaction once the renders are written (the
# commit-msg hook's path, with `attribution = "dkify"`): held there, so the signal lands in the transaction.
HELD_GIT = """#!/bin/sh
case "$*" in *hooks/commit-msg*) echo $$ > "$HELD"; exec sleep 600;; esac
exec {git} "$@"
"""


def _files(root: Path) -> dict[str, bytes]:
    """Every file of the project except git's own and the run logs."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and not p.relative_to(root).as_posix().startswith((".git/", ".dk/runs/"))}


@pytest.mark.parametrize("action", ["add", "update", "remove"])
def test_ctrl_c_inside_a_plugin_transaction_restores_the_tree_and_exits_130(tmp_path, action) -> None:
    repo = _plugin_repo(tmp_path)
    market = tmp_path / "market"
    if action == "add":
        repo.dk("plugin", "remove", "demo", expect=0)
    if action == "update":  # a second release to move to
        for rel, old, new in (("plugins/demo/plugin.yaml", "version: 1.0.0", "version: 1.1.0"),
                              ("marketplace.yaml", "version: 1.0.0", "version: 1.1.0"),
                              ("plugins/demo/skills/run/SKILL.md", "Run it.", "Run it again.")):
            (market / rel).write_text((market / rel).read_text().replace(old, new))
        for argv in (["add", "-A"], ["-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "1.1"],
                     ["tag", "demo--v1.1.0"]):
            subprocess.run(["git", *argv], cwd=market, check=True, capture_output=True)
    repo.dk("config", "set", "attribution", "dkify", expect=0)
    held = tmp_path / "held.pid"
    git = tmp_path / "fakebin" / "git"  # first on dkify's PATH only; the test's own git calls are the real one
    git.write_text(HELD_GIT.format(git=shutil.which("git")))
    git.chmod(0o755)
    before = _files(repo.root)
    owner = Owner([*DK, "plugin", action, "demo"], repo.root, repo.env | {"HELD": str(held)}, tmp_path)
    try:
        _wait_for(lambda: held.is_file() and held.read_text().strip() or owner.proc.poll() is not None,
                  "sync to reach the hook path inside the transaction")
        assert owner.proc.poll() is None, f"dkify ended before the transaction was held\n{owner.text()}"
        assert _files(repo.root) != before  # the transaction has written: there is something to restore
        owner.signal(signal.SIGINT)  # Ctrl-C
        code = owner.wait()
    finally:
        pid = int(held.read_text()) if held.is_file() and held.read_text().strip() else None
        if pid and "sleep 600" in _ps([pid]).get(pid, (0, "", ""))[2]:  # a red run leaks nothing
            os.kill(pid, signal.SIGKILL)
    assert code == 130, f"exit {code}\n{owner.text()}"
    assert "interrupted by SIGINT" in owner.text() and "plugin demo: nothing changed" in owner.text()
    assert _files(repo.root) == before


# ---------- 3. a plugin gate that did not judge says so where the result is read

def test_a_plugin_gate_that_did_not_judge_says_so_in_verify_and_review(tmp_path) -> None:
    repo = _connector_repo(tmp_path)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    out = repo.dk("task", "verify", "T001", expect=0)
    said = out.stdout + out.stderr
    assert "plugin gate demo did not judge T001: skipped (no_api_key)" in said, said
    assert "done: T001 committed" in out.stdout and "plugin gate demo did not judge it" in out.stdout, said
    review = repo.dk("report", "review", expect=0).stdout
    assert "Did not judge: T001 (#1, demo: skipped, no_api_key)" in review, review
    data = _result(repo.dk("--json", "report", "review", expect=0).stdout)
    assert data["jev"]["not_judged"] == [{"feature": FEATURE, "task": "T001", "attempt": 1, "gate": "demo",
                                          "verdict": "skipped", "why": "no_api_key"}]
    digest = repo.dk("report", "log", expect=0).stdout  # the PR digest
    assert "**Not judged by a plugin gate**\n\n- T001 #1 demo: skipped (no_api_key)" in digest, digest


# ---------- 4. a task worktree belongs to its main checkout's connection

def _worktree(repo: Repo, name: str) -> Repo:
    path = repo.root / ".dk" / "runs" / "r1" / "worktrees" / name  # where `dkify swarm prepare` puts a lane
    repo.git("worktree", "add", "-q", "-b", f"dkify/wt/r1-{name}", str(path), "HEAD")
    wt = Repo(path, Path(repo.env["DKIFY_HOME"]))
    wt.env = repo.env
    return wt


def _verify_in(wt: Repo) -> dict:
    wt.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    wt.write("gen/a.txt", "work\n")
    out = wt.dk("--json", "task", "verify", "T001", expect=0)
    return _result(out.stdout)


def test_a_task_worktree_of_a_connected_checkout_is_judged_through_the_connection(tmp_path) -> None:
    repo = _connector_repo(tmp_path)
    marker = repo.write(".dk/runs/ops/egress.json", '{"base_url": "https://dk-os.example.invalid/v1/egress"}')
    repo.env["OPENROUTER_API_KEY"] = "sk-or-test"  # D034: connected, it must never reach a plugin
    wt = _worktree(repo, "T001")
    result = _verify_in(wt)
    [attempt] = wt.attempts()
    assert attempt["plugin_gates"]["demo"] == {"exit": 0, "schema": "dk.plugin-gate.v1", "verdict": "pass",
                                               "via": "dk-os"}
    main, task_root = str(repo.root.resolve()), str(wt.root.resolve())
    assert (tmp_path / "demo.log").read_text().splitlines() == [f"{task_root}|{main}|"]  # files here, connection there
    assert not (wt.root / ".dk/runs/ops").exists() and marker.is_file()  # nothing is copied into the worktree
    assert result["outcome"] == "done" and result["not_judged"] == {}


def test_a_task_worktree_of_an_unconnected_checkout_stays_unconnected(tmp_path) -> None:
    repo = _connector_repo(tmp_path)
    wt = _worktree(repo, "T001")
    result = _verify_in(wt)
    assert result["outcome"] == "done" and result["not_judged"] == {"demo": "skipped (no_api_key)"}
    [attempt] = wt.attempts()
    assert attempt["plugin_gates"]["demo"]["verdict"] == "skipped"
