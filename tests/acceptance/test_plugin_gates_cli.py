"""Black-box: a plugin gate (`[gates] plugins`, dk.plugin-gate.v1) never hangs `task verify`, never passes
unseen when it did not judge, and in a task worktree of a connected checkout it is told the connection.

The plugin is `demo` from a local marketplace (test_signals' fixture: no network, the real uv). Its entry is a
script first on PATH: the fixture process tree for the timeout, else a stand-in connector that answers as the
jev connector does, judged when the connection's marker exists and `skipped` (exit 0) when it does not.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from test_signals import DK, RUN_TREE, Owner, _plugin_repo, _uv_of, trees  # noqa: F401
from test_task_loop import FEATURE, Repo

GATED = '[gates]\npreset = "none"\nplugins = ["demo"]\n'


def _entry(tmp_path: Path, script: str) -> None:
    path = tmp_path / "fakebin" / "dk-demo"
    path.write_text(script)
    path.chmod(0o755)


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

