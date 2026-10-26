"""The plan-gate wave guard (#787, FR-001–FR-004): while a swarm wave is prepared, a lead edit to a file a live lane
declares is blocked, and a lead commit or `tasks.md` edit is told once per session. Black-box through
`python -m dkify hook plan-gate`, on a real throwaway repository with a prepared wave (`make_repo` from the swarm
acceptance tests). Red until T007; each test reaches its failing point through an assertion.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
from test_swarm import FEATURE, TASKS_REL, TWO_WAVES, Repo, make_repo  # noqa: E402

RED_T007 = pytest.mark.xfail(strict=True, raises=AssertionError,
                             reason="red until T007: wave_guard in plan_gate, fed by the active-wave record (T006)")
ACTIVE = ".dk/runs/swarm-active.json"
OTHER = "002-other"
OTHER_TASKS = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Add x — `x.py`\n- [ ] T002 Add y — `y.py`\n"


def hook(repo: Repo, payload: dict, session: str | None = "s1", cwd: Path | None = None) -> subprocess.CompletedProcess:
    body = {"cwd": str(cwd or repo.root), **({"session_id": session} if session else {}), **payload}
    return subprocess.run([sys.executable, "-m", "dkify", "hook", "plan-gate"], cwd=repo.root, env=repo.env,
                          input=json.dumps(body), capture_output=True, text=True, timeout=60)


def edit_tool(name: str, path: Path) -> dict:
    return {"tool_name": name, "tool_input": {"file_path": str(path)}}


def bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def apply_patch(rel: str) -> dict:
    return {"tool_name": "apply_patch",
            "tool_input": {"command": f"*** Begin Patch\n*** Update File: {rel}\n@@\n-x = 1\n+x = 2\n*** End Patch\n"}}


def wave(repo: Repo) -> dict:
    repo.write(f".dk/specs/{FEATURE}/plan.md", "# Plan\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "plan")
    return repo.result("swarm", "prepare")


def blocked(repo: Repo, rel: str = "a.py", session: str | None = "s1") -> subprocess.CompletedProcess:
    return hook(repo, edit_tool("Edit", repo.root / rel), session)


def assert_guarded(repo: Repo, rel: str = "a.py", task: str = "T001") -> None:
    """The precondition of every pass-through test: the guard is live, so a pass below means something."""
    out = blocked(repo, rel)
    assert out.returncode == 2 and task in out.stderr, (out.returncode, out.stderr)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path, TWO_WAVES)


def record(repo: Repo) -> dict:
    path = repo.root / ACTIVE
    return json.loads(path.read_text()) if path.is_file() else {}


@RED_T007
@pytest.mark.parametrize("agent", ["edit", "write", "multiedit", "bash", "apply_patch"])
def test_a_lead_edit_to_a_lane_file_is_blocked(repo: Repo, agent: str) -> None:
    prepared = wave(repo)
    payloads = {"edit": edit_tool("Edit", repo.root / "a.py"), "write": edit_tool("Write", repo.root / "a.py"),
                "multiedit": edit_tool("MultiEdit", repo.root / "a.py"), "bash": bash("echo x > a.py"),
                "apply_patch": apply_patch("a.py")}
    out = hook(repo, payloads[agent])
    assert out.returncode == 2, (out.returncode, out.stderr)
    assert "T001" in out.stderr and prepared["run"] in out.stderr, out.stderr


@RED_T007
def test_an_amended_path_is_guarded(repo: Repo) -> None:
    prepared = wave(repo)
    repo.dk("swarm", "amend", "--run", prepared["run"], "--task", "T001", "--add-file", "tests/test_a.py", expect=0)
    out = hook(repo, edit_tool("Edit", repo.root / "tests" / "test_a.py"))
    assert out.returncode == 2 and "T001" in out.stderr, (out.returncode, out.stderr)


@RED_T007
def test_lane_worktree_edits_pass(repo: Repo) -> None:
    prepared = wave(repo)
    assert_guarded(repo)
    lane = Path(prepared["lanes"][0]["worktree"])
    own = hook(repo, edit_tool("Edit", lane / "a.py"), cwd=lane)
    assert own.returncode == 0, (own.returncode, own.stderr)
    # a subagent worker's shell call may carry the lead checkout as its cwd
    via_cd = hook(repo, bash(f"cd {lane} && echo x > a.py"), cwd=repo.root)
    assert via_cd.returncode == 0, (via_cd.returncode, via_cd.stderr)


@RED_T007
def test_an_undeclared_path_passes(repo: Repo) -> None:
    wave(repo)
    assert_guarded(repo)
    out = hook(repo, edit_tool("Edit", repo.root / "README.md"))
    assert out.returncode == 0, (out.returncode, out.stderr)
    out = hook(repo, edit_tool("Edit", repo.root / "z.py"))
    assert out.returncode == 0, (out.returncode, out.stderr)


@RED_T007
def test_another_branch_passes(repo: Repo) -> None:
    wave(repo)
    assert_guarded(repo)
    repo.git("branch", "main")
    repo.git("switch", "-q", "main")
    out = hook(repo, edit_tool("Edit", repo.root / "a.py"))
    assert out.returncode == 0 and "swarm" not in out.stderr, (out.returncode, out.stderr)


@RED_T007
@pytest.mark.parametrize("ending", ["merge", "abort"])
def test_after_merge_or_abort_nothing_is_blocked(repo: Repo, ending: str) -> None:
    prepared = wave(repo)
    run = prepared["run"]
    assert_guarded(repo)
    if ending == "merge":
        one, two = prepared["lanes"]
        repo.work(one, run, 1, {"a.py": "a = 1\n"})
        repo.work(two, run, 1, {"b.py": "b = 1\n"})
        repo.dk("swarm", "merge", "--run", run, expect=0)
    else:
        repo.dk("swarm", "abort", "--run", run, expect=0)
    for rel in ("a.py", "b.py"):
        out = hook(repo, edit_tool("Edit", repo.root / rel))
        assert out.returncode == 0, (rel, out.returncode, out.stderr)


@RED_T007
def test_a_stale_entry_is_dropped(repo: Repo) -> None:
    prepared = wave(repo)
    run = prepared["run"]
    assert run in record(repo).get("runs", {}), record(repo)
    manifest = repo.root / f".dk/runs/{run}/swarm.json"
    data = json.loads(manifest.read_text())
    data["status"] = "merged"  # the record outlived its run
    manifest.write_text(json.dumps(data))
    out = hook(repo, edit_tool("Edit", repo.root / "a.py"))
    assert out.returncode == 0, (out.returncode, out.stderr)
    assert run not in record(repo).get("runs", {}), record(repo)


@RED_T007
def test_a_lead_commit_mid_wave_is_told_once_per_session(repo: Repo) -> None:
    run = wave(repo)["run"]
    first = hook(repo, bash("git commit -am x"), "s1")
    assert first.returncode == 0 and run in first.stdout, (first.returncode, first.stdout)
    assert json.loads(first.stdout.splitlines()[-1])["hookSpecificOutput"]["additionalContext"].count(run) >= 1
    again = hook(repo, bash("git commit -am y"), "s1")
    assert again.returncode == 0 and run not in again.stdout + again.stderr, (again.stdout, again.stderr)
    other = hook(repo, bash("git commit -am z"), "s2")
    assert other.returncode == 0 and run in other.stdout, (other.returncode, other.stdout)


@RED_T007
def test_a_lead_tasks_edit_is_told_once(repo: Repo) -> None:
    run = wave(repo)["run"]
    first = hook(repo, edit_tool("Edit", repo.root / TASKS_REL), "s1")
    assert first.returncode == 0 and run in first.stdout, (first.returncode, first.stdout, first.stderr)
    again = hook(repo, edit_tool("Edit", repo.root / TASKS_REL), "s1")
    assert again.returncode == 0 and run not in again.stdout + again.stderr, (again.stdout, again.stderr)


@RED_T007
def test_two_runs_are_guarded_independently(repo: Repo) -> None:
    first = wave(repo)
    repo.git("switch", "-q", "-c", OTHER)
    repo.write(f".dk/specs/{OTHER}/tasks.md", OTHER_TASKS)
    repo.write(f".dk/specs/{OTHER}/spec.md", "# Spec\n")
    repo.write(f".dk/specs/{OTHER}/plan.md", "# Plan\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "other feature")
    second = repo.result("swarm", "prepare")
    assert first["run"] != second["run"]
    assert set(record(repo).get("runs", {})) == {first["run"], second["run"]}, record(repo)
    # on 002-other: its own lane file is blocked, the other feature's is not
    mine = blocked(repo, "x.py")
    assert mine.returncode == 2 and second["run"] in mine.stderr, (mine.returncode, mine.stderr)
    theirs = blocked(repo, "a.py")
    assert theirs.returncode == 0, (theirs.returncode, theirs.stderr)
    repo.git("switch", "-q", FEATURE)
    mine = blocked(repo, "a.py")
    assert mine.returncode == 2 and first["run"] in mine.stderr, (mine.returncode, mine.stderr)
    theirs = blocked(repo, "x.py")
    assert theirs.returncode == 0, (theirs.returncode, theirs.stderr)


@RED_T007
def test_plan_gate_off_turns_the_guard_off(repo: Repo) -> None:
    run = wave(repo)["run"]
    assert_guarded(repo)
    repo.dk("config", "set", "--local", "guards.plan_gate", "off", expect=0)
    out = blocked(repo)
    assert out.returncode == 0 and out.stderr == "", (out.returncode, out.stderr)
    told = hook(repo, bash("git commit -am x"))
    assert told.returncode == 0 and run not in told.stdout + told.stderr, (told.stdout, told.stderr)
