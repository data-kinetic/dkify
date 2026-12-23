"""Units of dkify/swarm.py: lanes, the brief's acceptance excerpt, the board fold, the
worktree_setup contract (timeout, tracked-state guard) and the config shape."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from dkify import swarm, tasks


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
    scratch = wt / ".dk" / "runs" / "att" / "scratch"
    (scratch / ".git" / "objects").mkdir(parents=True)
    obj = scratch / ".git" / "objects" / "ab"
    obj.write_text("x")
    obj.chmod(0o444)
    (scratch / "ok.txt").write_text("1")
    (scratch / "linked.txt").symlink_to(scratch / "ok.txt")  # #847: a link is copied as a link, not dereferenced
    (project / ".dk" / "runs").mkdir(parents=True)
    os.chmod(scratch / "ok.txt", 0o444)
    m = {"run": "r1"}
    swarm.mirror(project, m, "T001", wt)
    swarm.mirror(project, m, "T001", wt)  # the second copy lands on read-only files: no PermissionError
    out = project / ".dk" / "runs" / "att" / "scratch"
    assert (out / "ok.txt").read_text() == "1" and not (out / ".git").exists()
    assert (out / "linked.txt").is_symlink() and (out / "linked.txt").read_text() == "1"


def test_a_run_is_merged_only_when_every_lane_it_lists_is() -> None:
    """#943: a retry reported `merged` with no lanes while a verified task stayed `merge_failed`."""
    assert swarm.run_status(retained=[], unmerged=[], needs=False, verdict=None) == "merged"
    assert swarm.run_status(retained=[], unmerged=["T043"], needs=False, verdict=None) == "kept"
    assert swarm.run_status(retained=[{"task": "T001"}], unmerged=[], needs=False, verdict=None) == "kept"
    assert swarm.run_status(retained=[], unmerged=[], needs=True, verdict={"verdict": "fail"}) == "unverified"
    assert swarm.run_status(retained=[], unmerged=[], needs=True, verdict={"verdict": "pass"}) == "merged"


def test_a_run_that_lists_no_lane_is_refused_rather_than_merged(tmp_path: Path) -> None:
    import subprocess

    project = tmp_path / "p"
    project.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=project, check=True)
    with pytest.raises(swarm.SwarmError, match="lists no lanes"):
        swarm.merge(project, {"run": "r1", "tasks": [], "lead_branch": "main", "feature": "001-x", "wave": 1})


def test_a_lane_that_expanded_only_its_own_row_is_adopted(tmp_path: Path) -> None:
    """#873: the merge kept the base row text and lost the lane's lead-approved declaration."""
    import subprocess

    repo = tmp_path / "r"
    repo.mkdir()
    ident = ["-c", "user.name=t", "-c", "user.email=t@e"]

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout

    run("init", "-q", "-b", "main")
    # a merge reads the committer identity from the repository, not from `-c` on the commit commands
    run("config", "user.name", "t")
    run("config", "user.email", "t@e")
    tasks = ("# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Add calc — `calc.py`\n- [ ] T002 More — `more.py`\n")
    (repo / "tasks.md").write_text(tasks)
    run("add", "-A")
    run(*ident, "commit", "-qm", "base")
    base = run("rev-parse", "HEAD").strip()

    run("switch", "-q", "-c", "lane")
    (repo / "tasks.md").write_text(tasks.replace("`calc.py`", "`calc.py`, `tests/test_calc.py`"))
    run(*ident, "commit", "-qam", "expand T001")
    run("switch", "-q", "main")
    run("merge", "--no-commit", "--no-ff", "lane")
    adopted = swarm._lane_row_text(repo, base, "tasks.md", "T001")
    assert adopted is not None and "tests/test_calc.py" in adopted
    run("merge", "--abort")

    run("switch", "-q", "-c", "lane2")
    (repo / "tasks.md").write_text(tasks.replace("`more.py`", "`more.py`, `x.py`"))
    run(*ident, "commit", "-qam", "expand T002")
    run("switch", "-q", "main")
    run("merge", "--no-commit", "--no-ff", "lane2")
    assert swarm._lane_row_text(repo, base, "tasks.md", "T001") is None  # it touched another row: the target wins
    run("merge", "--abort")


def test_a_lane_inherits_the_leads_gate_policy(tmp_path: Path) -> None:
    """#832/#846: prepared lanes read `gates.lane = []` and the packaged budget, so they ran gates the lead did not
    approve and timed out on one shared slot."""
    import tomllib

    from dkify import config

    project, wt = tmp_path / "lead", tmp_path / "lane"
    (project / ".dk").mkdir(parents=True)
    (wt / ".dk").mkdir(parents=True)
    (project / ".dk" / "config.toml").write_text('[gates]\nlane = ["typecheck", "test:changed"]\nbudget = 14\n')
    cfg, _ = config.load(project)
    swarm._lane_config(project, wt, cfg)
    written = tomllib.loads((wt / ".dk" / "config.local.toml").read_text())["gates"]
    assert written["lane"] == ["typecheck", "test:changed"] and written["budget"] == 14


def test_a_lane_without_a_setup_command_gets_the_leads_node_modules(tmp_path: Path) -> None:
    """#841: `tsc: command not found` env-failed every lane on a node stack."""
    project, wt = tmp_path / "lead", tmp_path / "lane"
    (project / "node_modules" / "pkg").mkdir(parents=True)
    wt.mkdir()
    note = swarm._link_node_modules(project, wt)
    assert note and (wt / "node_modules").is_symlink() and (wt / "node_modules" / "pkg").is_dir()
    assert swarm._link_node_modules(project, wt) is None  # already linked: nothing to do
    assert swarm._link_node_modules(tmp_path / "empty", wt) is None  # the lead has none to lend
