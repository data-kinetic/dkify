"""Units of dkify/swarm.py: lanes, the brief's acceptance excerpt, the board fold, the
worktree_setup contract (timeout, tracked-state guard) and the config shape."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from dkify import swarm, tasks

RUN = "20261027T100000-abc123"  # runlog.new_run_id()'s form: mirror copies run directories


def _row(line: str):
    return tasks.parse_text("# Tasks\n\n" + line + "\n").rows[0]


@pytest.mark.parametrize("line, lane", [
    ("- [ ] T001 Build the parser — `src/p.py`", "mid"),
    ("- [ ] T001 [model:premium] Build it — `src/p.py`", "premium"),
    ("- [ ] T001 [docs] Document the API — `docs/api.md`", "fast"),
    ("- [ ] T001 [model:docs] Write the guide — `docs/g.md`", "fast"),
    ("- [ ] T001 [model:judge] Refactor the core — `src/core.py`", "premium"),
    ("- [ ] T001 Write tests for the parser — `tests/test_p.py`", "fast"),
])
def test_lane_is_a_worker_lane(line: str, lane: str) -> None:
    assert swarm.lane_for(_row(line)) == lane


def test_acceptance_cites_exact_ids_and_is_capped(tmp_path: Path) -> None:
    spec = ["# Spec", "- **FR-001**: one", "- **FR-0010**: not FR-001's line? it cites FR-0010 only",
            "- **SC-002**: measurable"] + [f"- FR-001 extra {i}" for i in range(40)]
    (tmp_path / "spec.md").write_text("\n".join(spec) + "\n")
    found = swarm.acceptance(tmp_path, _row("- [ ] T001 Do it (FR-001, SC-002) — `a.py`"))
    assert found[:2] == ["- **FR-001**: one", "- **FR-0010**: not FR-001's line? it cites FR-0010 only"]
    assert "- **SC-002**: measurable" in found and len(found) == swarm.ACCEPTANCE_LINES
    assert swarm.acceptance(tmp_path, _row("- [ ] T002 No ids — `b.py`")) == []


def test_board_fold_prefers_the_verified_log(tmp_path: Path) -> None:
    m = {"run": "R1", "feature": "001-x", "tasks": ["T001", "T002"]}
    wt = tmp_path / "wt"
    (wt / ".dk/runs").mkdir(parents=True)
    (wt / ".dk/runs/tasks.jsonl").write_text(json.dumps(
        {"feature": "001-x", "task": "T001", "outcome": "done", "commit": "abc", "gates": []}) + "\n")
    swarm.board_append(tmp_path, "R1", task="T001", lane="mid", worktree=str(wt), status="prepared")
    swarm.board_append(tmp_path, "R1", task="T002", lane="fast", worktree=str(tmp_path / "gone"), status="prepared")
    swarm.board_append(tmp_path, "R1", task="T001", status="reported", outcome="gate_failed", source="worker",
                       commit=None, summary="claims red")
    state = swarm.lanes(tmp_path, m)
    assert state["T001"]["outcome"] == "done" and state["T001"]["commit"] == "abc" and state["T001"]["finished"]
    assert state["T001"]["lane"] == "mid" and state["T001"]["summary"] == "claims red"
    assert state["T002"]["outcome"] is None and not state["T002"]["finished"]
    assert state["T002"]["agent"] == "dk-worker-fast"


def _git_repo(path: Path) -> Path:
    path.mkdir()
    for argv in (["init", "-q"], ["config", "user.email", "t@e.x"], ["config", "user.name", "T"]):
        subprocess.run(["git", *argv], cwd=path, check=True)
    (path / "tracked.txt").write_text("x\n")
    (path / ".gitignore").write_text("out/\n")
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=path, check=True)
    return path


def test_setup_ignored_output_passes_tracked_change_fails(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path / "wt")
    assert swarm.run_setup(wt, ["mkdir -p out && touch out/a"], 30, {}, tmp_path / "log") is None
    why = swarm.run_setup(wt, ["echo y >> tracked.txt"], 30, {}, tmp_path / "log")
    assert why and "tracked.txt" in why and "gitignored" in why
    assert "$ echo y >> tracked.txt" in (tmp_path / "log").read_text()


def test_setup_failure_and_timeout_are_reported(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path / "wt")
    assert swarm.run_setup(wt, ["true", "exit 3"], 30, {}, tmp_path / "log") == "`exit 3` exited 3"
    started = time.monotonic()
    assert "timed out after 1s" in swarm.run_setup(wt, ["sleep 30"], 1, {}, tmp_path / "log")
    assert time.monotonic() - started < 10


def test_setup_commands_shape() -> None:
    assert swarm.setup_commands({"execution": {"worktree_setup": "", "worktree_setup_timeout_s": 600}}) == ([], 600)
    assert swarm.setup_commands({"execution": {"worktree_setup": "make", "worktree_setup_timeout_s": 5}}) == (["make"], 5)
    assert swarm.setup_commands({"execution": {"worktree_setup": ["a", "b"]}})[0] == ["a", "b"]
    with pytest.raises(swarm.SwarmError):
        swarm.setup_commands({"execution": {"worktree_setup": ["a", 3]}})


def test_defaults_document_the_execution_keys() -> None:
    from dkify import config

    cfg, _ = config.load(None)
    assert config.get(cfg, "execution.worktree_setup") == ""
    assert config.get(cfg, "execution.worktree_setup_timeout_s") == 600
    docs = config.explanations()
    assert "gitignored" in docs["execution.worktree_setup"] and docs["execution.worktree_setup_timeout_s"]


def test_mirror_skips_nested_git_and_tolerates_read_only_files(tmp_path: Path) -> None:
    import os

    project, wt = tmp_path / "lead", tmp_path / "lane"
    scratch = wt / ".dk" / "runs" / RUN / "scratch"
    (scratch / ".git" / "objects").mkdir(parents=True)
    obj = scratch / ".git" / "objects" / "ab"
    obj.write_text("x")
    obj.chmod(0o444)
    (scratch / "ok.txt").write_text("1")
    (project / ".dk" / "runs").mkdir(parents=True)
    os.chmod(scratch / "ok.txt", 0o444)
    m = {"run": "r1"}
    swarm.mirror(project, m, "T001", wt)
    swarm.mirror(project, m, "T001", wt)  # the second copy lands on read-only files: no PermissionError
    out = project / ".dk" / "runs" / RUN / "scratch"
    assert (out / "ok.txt").read_text() == "1" and not (out / ".git").exists()


RED_847 = pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: mirror dereferences links (#847)")


def _lane_and_lead(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A lead and a lane, both with `.dk/runs/`; returns them and the lane's T001 directory of run RUN."""
    lead, wt = tmp_path / "lead", tmp_path / "lane"
    (lead / ".dk" / "runs").mkdir(parents=True)
    lane_task = wt / ".dk" / "runs" / RUN / "T001"
    lane_task.mkdir(parents=True)
    return lead, wt, lane_task


@RED_847
def test_mirror_keeps_a_lane_link_a_link(tmp_path: Path) -> None:
    import os

    lead, wt, lane_task = _lane_and_lead(tmp_path)
    (lane_task / "bin").mkdir()
    (lane_task / "bin" / "python3.14").write_text("interpreter\n")
    os.symlink("python3.14", lane_task / "bin" / "python")
    os.symlink("gone", lane_task / "bin" / "dangling")
    swarm.mirror(lead, {"run": RUN}, "T001", wt)
    out = lead / ".dk" / "runs" / RUN / "T001" / "bin"
    assert out.joinpath("python").is_symlink() and os.readlink(out / "python") == "python3.14"
    assert out.joinpath("dangling").is_symlink() and os.readlink(out / "dangling") == "gone"


@RED_847
def test_mirror_never_writes_through_a_lead_link(tmp_path: Path) -> None:
    import os

    lead, wt, lane_task = _lane_and_lead(tmp_path)
    (lane_task / "logs").mkdir()
    (lane_task / "logs" / "gate.log").write_text("lane log\n")
    (lane_task / "python3.14").write_bytes(b"lane bytes\n")
    outside, outside_dir = tmp_path / "outside" / "python3.14", tmp_path / "outside-dir"
    outside.parent.mkdir()
    outside.write_bytes(b"the user's interpreter\n")
    outside_dir.mkdir()
    lead_task = lead / ".dk" / "runs" / RUN / "T001"
    lead_task.mkdir(parents=True)
    os.symlink(outside, lead_task / "python3.14")  # a lead-side link at a path the lane also has
    os.symlink(outside_dir, lead_task / "logs")
    swarm.mirror(lead, {"run": RUN}, "T001", wt)
    assert outside.read_bytes() == b"the user's interpreter\n"
    assert list(outside_dir.iterdir()) == []
    assert not (lead_task / "python3.14").is_symlink() and (lead_task / "python3.14").read_bytes() == b"lane bytes\n"
    assert (lead_task / "logs" / "gate.log").read_text() == "lane log\n"


@RED_847
def test_mirror_copies_run_ids_only(tmp_path: Path) -> None:
    lead, wt, lane_task = _lane_and_lead(tmp_path)
    (lane_task / "attempt.json").write_text("{}")
    for name in ("scratch-fixture", "watch"):
        (wt / ".dk" / "runs" / name).mkdir()
        (wt / ".dk" / "runs" / name / "x.jsonl").write_text("{}\n")
    swarm.mirror(lead, {"run": RUN}, "T001", wt)
    runs = lead / ".dk" / "runs"
    assert (runs / RUN / "T001" / "attempt.json").is_file()
    assert not (runs / "scratch-fixture").exists() and not (runs / "watch").exists()
