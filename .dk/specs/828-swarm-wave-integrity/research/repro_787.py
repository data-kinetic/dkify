"""#787 reproduction (planning evidence, red on origin/main f87126ed). Nick's three expected behaviours:
(1) the wave base is recorded and the hook layer warns about or blocks lead work on the feature branch mid-wave;
(2) `dkify swarm amend --task T --add-file <path>`, recorded so merge reconciles it with the tick;
(3) a tasks.md conflict that is only a tick plus a declaration change merges on its own.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from test_swarm import FEATURE, TASKS_REL, Repo, repo  # noqa: F401


def hook(repo: Repo, payload: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "dkify", "hook", "plan-gate"], cwd=repo.root, env=repo.env,
                          input=json.dumps({"cwd": str(repo.root), "session_id": "s1", **payload}),
                          capture_output=True, text=True, timeout=60)


def _wave(repo: Repo) -> dict:
    repo.write(f".dk/specs/{FEATURE}/plan.md", "# Plan\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "plan")
    return repo.result("swarm", "prepare")


def test_a_lead_edit_to_a_file_a_live_lane_owns_is_blocked(repo: Repo) -> None:
    _wave(repo)  # lanes T001 (a.py) and T002 (b.py)
    out = hook(repo, {"tool_name": "Edit", "tool_input": {"file_path": str(repo.root / "a.py")}})
    assert out.returncode == 2 and "T001" in out.stderr, (out.returncode, out.stderr)  # main: 0, silent


def test_a_lead_commit_on_the_feature_branch_mid_wave_is_warned(repo: Repo) -> None:
    prepared = _wave(repo)
    out = hook(repo, {"tool_name": "Bash", "tool_input": {"command": "git commit -am 'fix the gate'"}})
    assert out.returncode == 0 and prepared["run"] in out.stdout, (out.returncode, out.stdout)  # main: 0, no output


def test_an_amended_declaration_and_a_lead_tasks_edit_both_survive_the_merge(repo: Repo) -> None:
    prepared = _wave(repo)
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.dk("swarm", "amend", "--run", run, "--task", "T001", "--add-file", "tests/test_a.py", expect=0)  # main: 2
    text = (repo.root / TASKS_REL).read_text()  # the lead defers T004 mid-wave, committed
    repo.write(TASKS_REL, text.replace("- [ ] T004 Add d", "- [ ] ⏸ T004 (deferred — scope-split: later) Add d"))
    repo.git("commit", "-qam", "defer T004")
    repo.work(one, run, 1, {"a.py": "a = 1\n", "tests/test_a.py": "def test_a():\n    assert True\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    repo.dk("swarm", "merge", "--run", run, expect=0)
    text = (repo.root / TASKS_REL).read_text()
    row = next(line for line in text.splitlines() if " T001 " in line)
    assert row.startswith("- [x]") and "`tests/test_a.py`" in row, row
    assert "⏸ T004 (deferred" in text and repo.git("status", "--porcelain").strip() == ""


def test_main_today_merges_a_tick_plus_lead_edit_but_drops_the_lanes_declaration(repo: Repo) -> None:
    """Item (3) on main: the merge no longer fails (the target's tasks.md wins, the tick is re-applied), but a
    declaration the lane added to its own row is dropped with a warning. This one PASSES on main (state record)."""
    prepared = _wave(repo)
    run = prepared["run"]
    one, two = prepared["lanes"]
    text = (repo.root / TASKS_REL).read_text()
    repo.write(TASKS_REL, text.replace("- [ ] T004 Add d", "- [ ] ⏸ T004 (deferred — scope-split: later) Add d"))
    repo.git("commit", "-qam", "defer T004")
    lane_tasks = Path(one["worktree"]) / TASKS_REL
    lane_tasks.write_text(lane_tasks.read_text().replace("— `a.py`", "— `a.py`, `tests/test_a.py`"))
    repo.work(one, run, 1, {"a.py": "a = 1\n", "tests/test_a.py": "def test_a():\n    assert True\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    merged = repo.dk("swarm", "merge", "--run", run, expect=0)
    text = (repo.root / TASKS_REL).read_text()
    row = next(line for line in text.splitlines() if " T001 " in line)
    assert row.startswith("- [x]") and "tests/test_a.py" not in row and "⏸ T004 (deferred" in text
    assert "beyond ticks are not merged" in merged.stdout + merged.stderr
