"""Black-box: the coordinated swarm (`dkify swarm prepare|report|merge|status|abort`) in real
throwaway git repos. No agents: a "worker" is simulated by writing files and running
`dkify task begin/verify` inside its worktree, exactly as the brief tells a dk-worker to.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

FEATURE = "001-demo"
TASKS_REL = f".dk/specs/{FEATURE}/tasks.md"
GATES = '[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n'

TWO_WAVES = """# Tasks

## Phase 1 — Core

- [ ] T001 Add a (FR-001) — `a.py`
- [ ] T002 Add b — `b.py`

## Phase 2 — More

- [ ] T003 Add c — `c.py`
- [ ] T004 Add d — `d.py`
"""

SPEC = "# Spec\n\n- **FR-001**: a exists and returns 1.\n- **FR-010**: unrelated.\n"


def sh(cwd: Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess:
    out = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    assert not check or out.returncode == 0, f"{argv}: {out.stderr}"
    return out


class Repo:
    def __init__(self, root: Path, home: Path):
        self.root = root
        self.env = {**os.environ, "DKIFY_HOME": str(home), "DKIFY_AGENT": "test-agent",
                    "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
                    "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1"}
        for key in ("VIRTUAL_ENV", "CLAUDECODE", "PYTHONPATH", "DKIFY_SWARM_RUN", "DKIFY_WAVE"):
            self.env.pop(key, None)

    def dk(self, *argv: str, expect: int | None = None, cwd: Path | None = None,
           env: dict | None = None) -> subprocess.CompletedProcess:
        out = subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=cwd or self.root, env={**self.env, **(env or {})},
                             capture_output=True, text=True, timeout=120)
        if expect is not None:
            assert out.returncode == expect, f"dkify {' '.join(argv)} -> {out.returncode}\n{out.stdout}\n{out.stderr}"
        return out

    def result(self, *argv: str, expect: int | None = 0, **kw) -> dict:
        out = self.dk("--json", *argv, expect=expect, **kw)
        return [json.loads(l) for l in out.stdout.splitlines() if l.startswith("{") and '"result"' in l][-1]

    def write(self, rel: str, text: str, root: Path | None = None) -> None:
        path = (root or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(self, *argv: str, cwd: Path | None = None) -> str:
        return sh(cwd or self.root, "git", *argv).stdout

    def lines(self, rel: str) -> list[dict]:
        path = self.root / rel
        return [json.loads(l) for l in path.read_text().splitlines()] if path.is_file() else []

    def board(self, run: str) -> list[dict]:
        return self.lines(f".dk/runs/{run}/board.jsonl")

    def work(self, lane: dict, run: str, wave: int, files: dict[str, str]) -> dict:
        """One simulated dk-worker: the brief's commands, then its final JSON line to the lead."""
        wt = Path(lane["worktree"])
        env = {"DKIFY_SWARM_RUN": run, "DKIFY_WAVE": str(wave)}
        self.dk("task", "begin", lane["task"], "--feature", FEATURE, cwd=wt, env=env, expect=0)
        for rel, text in files.items():
            self.write(rel, text, root=wt)
        verified = self.result("task", "verify", lane["task"], cwd=wt, env=env, expect=None)
        line = {"task": lane["task"], "outcome": verified["outcome"], "commit": verified.get("commit"),
                "summary": f"wrote {', '.join(files)}", "blocker": None}
        self.dk("swarm", "report", "--run", run, "--from-json", json.dumps(line), expect=0)
        return verified


def make_repo(tmp_path: Path, tasks_md: str, config: str = GATES) -> Repo:
    root = tmp_path / "proj"
    root.mkdir()
    repo = Repo(root, tmp_path / "home")
    repo.git("init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
        repo.git("config", key, value)
    repo.write("README.md", "# fixture\n")
    repo.write(".gitignore", "build.out\n")
    repo.dk("init", ".", "--agents", "claude", expect=0)
    cfg = root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + "\n" + config)
    repo.write(TASKS_REL, tasks_md)
    repo.write(f".dk/specs/{FEATURE}/spec.md", SPEC)
    repo.git("switch", "-q", "-c", FEATURE)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "setup")
    return repo


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return make_repo(tmp_path, TWO_WAVES)


def _user_change(repo: Repo) -> None:
    repo.write("README.md", "# fixture\n\nmy uncommitted edit\n")
    repo.write("scratch.txt", "my untracked notes\n")


def _assert_user_change(repo: Repo) -> None:
    assert (repo.root / "README.md").read_text().endswith("my uncommitted edit\n")
    assert (repo.root / "scratch.txt").read_text() == "my untracked notes\n"
    assert repo.git("stash", "list").strip() == ""


def test_two_waves_happy_path(repo: Repo) -> None:
    _user_change(repo)
    base = repo.git("rev-parse", "HEAD").strip()
    for wave, (first, second) in enumerate([("T001", "T002"), ("T003", "T004")], 1):
        prepared = repo.result("swarm", "prepare", "--wave", str(wave))
        run = prepared["run"]
        assert [l["task"] for l in prepared["lanes"]] == [first, second]
        assert {l["agent"] for l in prepared["lanes"]} == {"dk-worker-mid"}
        # the user's work stays in the tree, never stashed or committed (825)
        _assert_user_change(repo)
        assert repo.git("log", "--format=%s", f"{base}..HEAD").count("stash") == 0
        brief = Path(prepared["lanes"][0]["brief"]).read_text()
        assert f"dkify task begin {first} --feature {FEATURE}" in brief and prepared["lanes"][0]["worktree"] in brief
        assert f"DKIFY_SWARM_RUN={run}" in brief and '"outcome": "done|gate_failed|blocked|env_failed"' in brief
        if wave == 1:
            assert "FR-001**: a exists" in brief and "FR-010" not in brief
        for lane in prepared["lanes"]:
            name = "abcd"[int(lane["task"][1:]) - 1]
            assert repo.work(lane, run, wave, {f"{name}.py": f"{name} = 1\n"})["outcome"] == "done"
        status = repo.result("swarm", "status")
        assert status["next"] == f"dkify swarm merge --run {run}"
        merged = repo.result("swarm", "merge", "--run", run)
        assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [(first, "merged"), (second, "merged")]
        assert merged["full_gates"] is None  # no [gates] lane: the lanes ran every gate already
        _assert_user_change(repo)
        # one tick commit touching only tasks.md, after the two merges
        subjects = repo.git("log", "--format=%s", "-3").splitlines()
        assert subjects == [f"Swarm: tick {first}, {second} (wave {wave})",
                            f"Swarm: merge {second} (wave {wave})", f"Swarm: merge {first} (wave {wave})"]
        assert repo.git("show", "--name-only", "--format=", "HEAD").split() == [TASKS_REL]
        assert repo.git("log", "-1", "--format=%(trailers:key=Run-Id,valueonly)").strip() == run
        # worktrees and lane branches are gone
        assert not any((repo.root / ".dk/runs" / run / "worktrees").glob("T*"))
        assert repo.git("worktree", "list").count("\n") == 1
        assert "dkify/wt/" not in repo.git("branch", "--list")
        statuses = [(b["task"], b["status"]) for b in repo.board(run)]
        assert statuses == [(first, "prepared"), (second, "prepared"), (first, "reported"), (second, "reported"),
                            (first, "merged"), (second, "merged")]
        created = [b for b in repo.board(run) if b["status"] == "prepared"]
        assert created[0]["created_end"] <= created[1]["created_start"]  # worktrees made one at a time
        # the lanes' attempt logs were mirrored into the lead's tree, then marked merged
        attempts = [a for a in repo.lines(".dk/runs/tasks.jsonl") if a["task"] in (first, second)]
        assert [(a["task"], a["outcome"]) for a in attempts] == [(first, "done"), (second, "done"),
                                                               (first, "merged"), (second, "merged")]
        assert all(a["swarm_run"] == run and a["wave"] == wave for a in attempts)
        assert (repo.root / attempts[0]["gates"][0]["log"]).is_file()
    text = (repo.root / TASKS_REL).read_text()
    assert all(f"- [x] {t}" in text for t in ("T001", "T002", "T003", "T004"))
    assert sorted(p.name for p in repo.root.glob("*.py")) == ["a.py", "b.py", "c.py", "d.py"]
    assert repo.result("tasks")["counts"]["landed"] == 4
    assert repo.result("swarm", "status")["next"] == "dkify swarm prepare --next"
    assert repo.dk("swarm", "prepare", expect=3).returncode == 3


def test_conflict_aborts_that_lane_and_keeps_its_branch(repo: Repo) -> None:
    _user_change(repo)
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.work(one, run, 1, {"a.py": "a = 1\n"})
    # T002 declares b.py but also writes a.py, differently: the graph could not see it coming
    repo.work(two, run, 1, {"b.py": "b = 1\n", "a.py": "a = 2\n"})
    merged = repo.result("swarm", "merge", expect=1)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged"), ("T002", "conflict")]
    assert merged["lanes"][1]["paths"] == ["a.py"]
    assert (repo.root / "a.py").read_text() == "a = 1\n" and not (repo.root / "b.py").exists()
    assert sh(repo.root, "git", "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0
    assert f"dkify/wt/{run}-T002" in repo.git("branch", "--list")
    assert Path(two["worktree"]).is_dir() and not Path(one["worktree"]).exists()
    text = (repo.root / TASKS_REL).read_text()
    assert "- [x] T001" in text and "- [ ] T002" in text
    assert [b for b in repo.board(run) if b["status"] == "conflict"][0]["paths"] == ["a.py"]
    _assert_user_change(repo)
    assert "kept lanes T002" in repo.result("swarm", "status")["next"]
    # abort cleans the worktree but keeps a branch that holds commits
    aborted = repo.result("swarm", "abort", "--run", run)
    assert aborted["lanes"] == [{"task": "T002", "branch": f"dkify/wt/{run}-T002", "kept_branch": True, "commits": 1}]
    assert not Path(two["worktree"]).exists() and f"dkify/wt/{run}-T002" in repo.git("branch", "--list")


def test_setup_that_dirties_tracked_files_is_a_blocker(tmp_path: Path) -> None:
    setup = ('[execution]\nworktree_setup = ["touch build.out", '
             '"if [ \\"$DK_TASK_ID\\" = T002 ]; then echo dirty >> README.md; fi"]\n')
    repo = make_repo(tmp_path, TWO_WAVES, GATES + setup)
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    assert one["status"] == "ready" and (Path(one["worktree"]) / "build.out").exists()  # ignored output is fine
    assert two["status"] == "env_failed" and "README.md" in two["reason"] and two["blocker"] == "T002-B001"
    assert "## T002-B001 — worktree setup failed" in (repo.root / f".dk/specs/{FEATURE}/memory/blockers.md").read_text()
    assert repo.git("log", "-1", "--format=%s").startswith("T002: blocker T002-B001")
    env_line = [a for a in repo.lines(".dk/runs/tasks.jsonl") if a["task"] == "T002"][-1]
    assert env_line["outcome"] == "env_failed" and env_line["env_category"] == "worktree_setup"
    assert (repo.root / two["setup_log"]).is_file()
    repo.work(one, run, 1, {"a.py": "a = 1\n"})
    merged = repo.result("swarm", "merge", expect=1)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged"), ("T002", "env_failed")]
    assert "dirty" not in (repo.root / "README.md").read_text()
    assert "- [ ] T002" in (repo.root / TASKS_REL).read_text()
    assert not any("merge T002" in s for s in repo.git("log", "--format=%s").splitlines())
    again = repo.result("swarm", "prepare", "--task", "T002", "--max-workers", "1", expect=1)  # dkav3: setup fails the same way
    assert again["lanes"][0]["status"] == "env_failed" and again["lanes"][0]["blocker"] == "T002-B001"
    assert sum(s.startswith("T002: blocker") for s in repo.git("log", "--format=%s").splitlines()) == 1


def test_merge_waits_for_unfinished_lanes_and_abort_leaves_the_tree_alone(repo: Repo) -> None:
    _user_change(repo)
    prepared = repo.result("swarm", "prepare", "--max-workers", "1")
    assert [l["task"] for l in prepared["lanes"]] == ["T001"]
    _assert_user_change(repo)
    out = repo.dk("swarm", "merge", expect=2)
    assert "T001 not finished" in out.stdout + out.stderr
    assert repo.dk("swarm", "prepare", expect=2).returncode == 2  # one open run per feature
    repo.result("swarm", "abort", "--run", prepared["run"])
    assert not Path(prepared["lanes"][0]["worktree"]).exists()
    assert "dkify/wt/" not in repo.git("branch", "--list")
    _assert_user_change(repo)


def test_report_rejects_unknown_task_and_outcome(repo: Repo) -> None:
    run = repo.result("swarm", "prepare")["run"]
    assert repo.dk("swarm", "report", "--run", run, "--task", "T009", "--outcome", "done").returncode == 2
    assert repo.dk("swarm", "report", "--run", run, "--from-json", '{"task": "T001", "outcome": "great"}').returncode == 2
    repo.dk("swarm", "report", "--run", run, "--task", "T001", "--outcome", "blocked", "--blocker", "no creds", expect=0)
    lane = {l["task"]: l for l in repo.result("swarm", "status")["lanes"]}["T001"]
    assert lane["outcome"] == "blocked" and lane["blocker"] == "no creds" and lane["finished"]


def test_single_lane_prepares_exactly_the_named_task(repo: Repo) -> None:
    """/dk-build lane mode and /dk-implement --spawn: one spawned worker per task, lead picks the order."""
    prepared = repo.result("swarm", "prepare", "--task", "T002", "--max-workers", "1")
    assert [l["task"] for l in prepared["lanes"]] == ["T002"]
    lane = prepared["lanes"][0]
    assert repo.work(lane, prepared["run"], 1, {"b.py": "b = 1\n"})["outcome"] == "done"
    merged = repo.result("swarm", "merge", "--run", prepared["run"])
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T002", "merged")]
    # T003 is in phase 2: not runnable until phase 1 lands, so it is refused, not queued
    refused = repo.dk("--json", "swarm", "prepare", "--task", "T003", expect=None)
    assert refused.returncode != 0 and "not runnable now: T003" in refused.stdout + refused.stderr


def test_merge_keeps_a_lane_its_worker_reported_blocked_after_a_verified_attempt(repo: Repo) -> None:
    """#782: a lane verified once, then its worker reported `blocked` (commit null); merge took the earlier
    verified commit anyway and ticked the task. The worker's later report wins."""
    prepared = repo.result("swarm", "prepare", "--task", "T002", "--max-workers", "1")
    lane, run = prepared["lanes"][0], prepared["run"]
    assert repo.work(lane, run, 1, {"b.py": "b = 1\n"})["outcome"] == "done"
    repo.dk("swarm", "report", "--run", run, "--task", "T002", "--outcome", "blocked", "--blocker", "wrong scope", expect=0)
    merged = repo.result("swarm", "merge", "--run", run, expect=1)
    assert [(l["task"], l["outcome"], l["sha"]) for l in merged["lanes"]] == [("T002", "blocked", None)]


def test_abort_finds_a_lane_cut_off_right_after_its_worktree_was_created(repo: Repo) -> None:
    """DKOSPLAT-102. A `post-checkout` hook runs when `git worktree add` has made the worktree, and
    kills `dkify swarm prepare` there: after the worktree exists, before the lane's board row. The
    manifest named the lane before its worktree existed, so `abort` still finds and removes it."""
    hook = repo.root / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh\nkill -9 $(ps -o ppid= -p $PPID)\n")  # $PPID is git; its parent is dkify
    hook.chmod(0o755)
    killed = repo.dk("swarm", "prepare", "--max-workers", "1")
    assert killed.returncode == -9, killed.stdout + killed.stderr
    hook.unlink()
    (run_dir,) = [p for p in (repo.root / ".dk" / "runs").iterdir() if (p / "worktrees").is_dir()]
    (worktree,) = list((run_dir / "worktrees").iterdir())
    branch = f"dkify/wt/{run_dir.name}-{worktree.name}"
    assert worktree.is_dir() and branch in repo.git("branch", "--list", "dkify/wt/*")
    assert not (run_dir / "board.jsonl").exists()  # what an interrupt here leaves: no board row at all
    repo.result("swarm", "abort", "--run", run_dir.name)
    assert not worktree.exists()
    assert branch not in repo.git("branch", "--list", "dkify/wt/*")



def _lane_commit(lane: dict, *argv: str) -> None:
    wt = Path(lane["worktree"])
    sh(wt, *argv)
    sh(wt, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "lane edits tasks.md")


def test_a_lanes_non_tick_tasks_edit_is_reported_not_silently_dropped(repo: Repo) -> None:
    """#390: the target's tasks.md wins, but a lane's added or reworded rows are named, not lost silently."""
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.work(one, run, 1, {"a.py": "a = 1\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    tasks = Path(one["worktree"]) / TASKS_REL
    tasks.write_text(tasks.read_text() + "- [ ] T099 Follow-up the lane found — `z.py`\n")
    _lane_commit(one, "true")
    merged = repo.dk("swarm", "merge", "--run", run, expect=0)
    out = merged.stdout + merged.stderr
    assert "beyond ticks are not merged" in out and "T099 Follow-up the lane found" in out
    text = (repo.root / TASKS_REL).read_text()
    assert "T099" not in text and "- [x] T001" in text  # the tick still lands; the row does not


def test_a_lane_that_renames_tasks_md_is_a_conflict(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.work(one, run, 1, {"a.py": "a = 1\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    _lane_commit(one, "git", "mv", TASKS_REL, TASKS_REL.replace("tasks.md", "tasks-renamed.md"))
    merged = repo.result("swarm", "merge", "--run", run, expect=None)
    lane = next(l for l in merged["lanes"] if l["task"] == one["task"])
    assert lane["outcome"] == "conflict" and any("renamed or deleted" in p for p in lane["paths"])
    assert not (repo.root / TASKS_REL.replace("tasks.md", "tasks-renamed.md")).exists()


LANE_GATES = ('[gates]\npreset = "none"\nbudget_timeout_s = 10\nlane = ["ok"]\n'
              'extra = [{ name = "ok", run = "true", timeout_s = 20 }, { name = "full", run = "false" }]\n')


def test_lane_gates_in_the_lane_then_the_full_set_on_the_merged_head(tmp_path: Path) -> None:  # #666
    repo = make_repo(tmp_path, TWO_WAVES, config=LANE_GATES)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    lane = prepared["lanes"][0]
    assert lane["verify_timeout_ms"] == (20 + 10 + 60) * 1000  # the lane's gates, the budget wait, dkify's minute
    brief = Path(lane["brief"]).read_text()
    assert "dkify task verify T001   # foreground, shell-tool timeout 90000 ms" in brief
    assert "never background it; never write your own wait loop" in brief and "`dkify task wait T001`" in brief
    assert "ONCE, after verify returns" in brief and "reply `already reported T001` and stop" in brief
    assert "gates can run longer" not in brief  # 90 s of gates: no warning
    verified = repo.work(lane, prepared["run"], 1, {"a.py": "a = 1\n"})
    assert verified["outcome"] == "done"  # `full` (red) is not a lane gate
    lane_log = (Path(lane["worktree"]) / ".dk/runs/tasks.jsonl").read_text().splitlines()
    assert [g["name"] for g in json.loads(lane_log[-1])["gates"]] == ["ok"]
    assert json.loads(lane_log[-1])["lane_gates"] == ["ok"]
    merged = repo.result("swarm", "merge", "--run", prepared["run"], expect=1)  # the full set, on the merged head
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged")]
    assert merged["full_gates"]["verdict"] == "fail" and merged["full_gates"]["failed"] == "full"
    assert [g["name"] for g in merged["full_gates"]["gates"]] == ["ok", "full"]
    out = repo.dk("swarm", "status", "--run", prepared["run"]).stdout
    assert "(unverified)" in out and "NOT VERIFIED: the full gates on the merged head: full" in out
    manifest = json.loads((repo.root / ".dk/runs" / prepared["run"] / "swarm.json").read_text())
    assert manifest["full_gates"]["verdict"] == "fail"  # recorded, not only printed


def _lane_wave(tmp_path: Path, config: str = LANE_GATES) -> tuple[Repo, str]:
    repo = make_repo(tmp_path, TWO_WAVES, config=config)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    assert repo.work(prepared["lanes"][0], prepared["run"], 1, {"a.py": "a = 1\n"})["outcome"] == "done"
    return repo, prepared["run"]


def _fix_full_gate(repo: Repo, run: str = "true") -> None:
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace('{ name = "full", run = "false" }', f'{{ name = "full", run = "{run}" }}'))


STAGE = """# Feature 001-demo — Stage Status (as of 2026-10-13)

**Branch**: 001-demo
**Current stage pointer**: Stage 1

## Stage 1 — Core ⏳

**Exit gate type**: runtime-green
**Task range**: T001-T002

## Next action

Merge the wave.
"""


def test_an_unverified_wave_blocks_the_next_until_merge_passes_again(tmp_path: Path) -> None:  # #666
    repo, run = _lane_wave(tmp_path)
    assert repo.result("swarm", "merge", "--run", run, expect=1)["full_gates"]["failed"] == "full"
    assert "- [x] T001" in (repo.root / TASKS_REL).read_text()  # merged and ticked, but visibly unverified
    for argv in (("swarm", "prepare"), ("swarm", "prepare", "--next")):
        refused = repo.dk(*argv, expect=2)
        said = refused.stdout + refused.stderr
        assert "NOT VERIFIED: the full gates on the merged head: full" in said and f"dkify swarm merge --run {run}" in said
        assert "full: full" not in said
    listed = repo.result("tasks")
    assert listed["unverified"] == [{"run": run, "tasks": ["T001"]}]
    assert f"T001 ticked, but swarm {run} is NOT VERIFIED" in repo.dk("tasks").stdout
    repo.write(f".dk/specs/{FEATURE}/stage-status.md", STAGE)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "stage status")
    closed = repo.dk("stage", "close", "--feature", FEATURE, "--next-action", "x", "--no-evidence", expect=2)
    assert f"swarm {run} is NOT VERIFIED" in closed.stdout + closed.stderr
    repo.dk("dashboard", "--feature", FEATURE, expect=0)
    data = json.loads((repo.root / ".dk/runs/dashboard/data.json").read_text())
    assert any(b["run"] == run and b["unverified"] for b in data["board"])
    assert "NOT VERIFIED" in (repo.root / ".dk/runs/dashboard/index.html").read_text()
    again = repo.result("swarm", "merge", "--run", run, expect=1)  # still red: the verdict, never "already merged"
    assert again["status"] == "unverified" and again["full_gates"]["verdict"] == "fail"
    _fix_full_gate(repo)  # uncommitted: the re-run refuses rather than judge a tree the branch does not hold
    dirty = repo.dk("swarm", "merge", "--run", run, expect=2)
    assert "commit or stash them first" in dirty.stdout + dirty.stderr
    repo.git("switch", "-q", "-c", "elsewhere")
    repo.git("commit", "-qam", "fix the gate, on another branch")
    other = repo.dk("swarm", "merge", "--run", run, expect=2)
    assert f"merges into {FEATURE}" in other.stdout + other.stderr
    repo.git("switch", "-q", FEATURE)
    repo.git("merge", "-q", "elsewhere")
    passed = repo.result("swarm", "merge", "--run", run, expect=0)
    assert passed["status"] == "merged" and passed["full_gates"]["verdict"] == "pass"
    manifest = json.loads((repo.root / ".dk/runs" / run / "swarm.json").read_text())
    assert manifest["status"] == "merged" and manifest["full_gates"]["head"] == repo.git("rev-parse", "HEAD").strip()
    assert "unverified" not in repo.dk("tasks").stdout
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace('lane = ["ok"]', 'lane = ["lint"]'))
    refused = repo.dk("swarm", "prepare", expect=2)
    assert "[gates] lane: no gate 'lint'" in refused.stdout + refused.stderr
    cfg.write_text(cfg.read_text().replace('lane = ["lint"]', 'lane = ["ok"]'))
    assert repo.result("swarm", "prepare")["lanes"]  # the next wave goes


def test_a_merge_killed_in_its_full_gates_recovers_on_a_re_run(tmp_path: Path) -> None:  # #666
    repo, run = _lane_wave(tmp_path)
    _fix_full_gate(repo, "sleep 60")
    repo.git("commit", "-qam", "the full gate sleeps")  # the full gates judge the committed head only (825)
    merge = subprocess.Popen([sys.executable, "-m", "dkify", "swarm", "merge", "--run", run], cwd=repo.root,
                             env=repo.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    manifest = repo.root / ".dk/runs" / run / "swarm.json"
    for _ in range(300):
        if "full_gates" in json.loads(manifest.read_text()):
            break
        time.sleep(0.1)
    time.sleep(0.5)
    merge.kill()  # SIGKILL: no finally, no tick, the manifest still says prepared
    merge.wait(30)
    assert json.loads(manifest.read_text())["full_gates"]["verdict"] == "error"  # never green
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace('run = "sleep 60"', 'run = "true"'))
    repo.git("commit", "-qam", "the full gate passes")
    merged = repo.result("swarm", "merge", "--run", run, expect=0)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged")]  # not "not merged"
    assert merged["full_gates"]["verdict"] == "pass" and "- [x] T001" in (repo.root / TASKS_REL).read_text()


def test_lane_gates_only_in_a_lane_of_a_prepared_run(tmp_path: Path) -> None:  # #666
    repo = make_repo(tmp_path, TWO_WAVES, config=LANE_GATES)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    wt = Path(prepared["lanes"][0]["worktree"])
    env = {"DKIFY_SWARM_RUN": "20260101T000000-abcdef"}  # a run that does not exist: not a lane
    repo.dk("task", "begin", "T001", "--feature", FEATURE, cwd=wt, env=env, expect=0)
    repo.write("a.py", "a = 1\n", root=wt)
    assert repo.result("task", "verify", "T001", cwd=wt, env=env, expect=1)["outcome"] == "gate_failed"  # `full` ran


def test_the_brief_warns_when_the_gates_can_outlast_the_longest_shell_call(tmp_path: Path) -> None:  # #666
    repo = make_repo(tmp_path, TWO_WAVES, config='[gates]\npreset = "none"\nextra = [{ name = "slow", run = "true", timeout_s = 900 }]\n')
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    assert prepared["lanes"][0]["verify_timeout_ms"] == 600_000 and prepared["merge_timeout_ms"] == 600_000
    assert "gates can run longer than that timeout" in Path(prepared["lanes"][0]["brief"]).read_text()
    repo.dk("swarm", "abort", "--run", prepared["run"], expect=0)
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace('preset = "none"', 'preset = "none"\nlane = ["slow:changed"]'))
    repo.git("commit", "-qam", "lane gates")
    out = repo.dk("swarm", "prepare", "--task", "T001", "--max-workers", "1", expect=0)
    assert "the full gates `swarm merge` runs can outlast a 600000 ms shell call" in out.stdout + out.stderr


def test_prepare_refuses_an_uncommitted_project_marker(repo: Repo) -> None:  # #672
    marker = ".dk/config.toml"
    original = (repo.root / marker).read_bytes()
    repo.git("rm", "--cached", "--", marker)
    repo.git("commit", "-q", "-m", "leave project marker untracked")
    _user_change(repo)
    refused = repo.dk("swarm", "prepare", "--wave", "1", expect=2)
    said = refused.stdout + refused.stderr
    assert marker in said and "HEAD" in said and "Nothing was stashed" in said
    assert (repo.root / marker).read_bytes() == original
    assert repo.git("worktree", "list").count("\n") == 1
    assert not list((repo.root / ".dk/runs").glob("*/swarm.json"))
    _assert_user_change(repo)
    repo.git("add", "--", marker)
    repo.git("commit", "-q", "-m", "commit project marker")
    prepared = repo.result("swarm", "prepare", "--wave", "1")
    for lane in prepared["lanes"]:
        assert (Path(lane["worktree"]) / marker).read_bytes() == original
    repo.result("swarm", "abort", "--run", prepared["run"])
    _assert_user_change(repo)


def test_prepare_refuses_an_uncommitted_tasks_row_and_stashes_nothing(repo: Repo) -> None:  # #669
    _user_change(repo)
    repo.write(TASKS_REL, TWO_WAVES.replace("- [ ] T002 Add b — `b.py`\n",
                                            "- [ ] T002 Add b — `b.py`\n- [ ] T005 Follow-up e — `e.py`\n"))
    out = repo.dk("swarm", "prepare", "--task", "T005", expect=2)
    said = out.stdout + out.stderr
    assert TASKS_REL in said and f"git add -- {TASKS_REL} && git commit" in said and "Nothing was stashed" in said
    assert repo.git("stash", "list").strip() == "" and repo.git("worktree", "list").count("\n") == 1
    assert not list((repo.root / ".dk/runs").glob("*/swarm.json"))
    assert "T005" in (repo.root / TASKS_REL).read_text()
    # a declared file of the wave counts too; unrelated dirty files stay where they are
    repo.git("add", TASKS_REL)
    repo.git("commit", "-q", "-m", "add T005")
    repo.write("e.py", "draft\n")
    refused = repo.dk("swarm", "prepare", "--task", "T005", expect=2)
    assert "e.py has uncommitted" in refused.stdout + refused.stderr
    (repo.root / "e.py").unlink()
    prepared = repo.result("swarm", "prepare", "--task", "T005")
    assert "T005 Follow-up e" in (Path(prepared["lanes"][0]["worktree"]) / TASKS_REL).read_text()
    _assert_user_change(repo)
    repo.result("swarm", "abort", "--run", prepared["run"])
    _assert_user_change(repo)


# ----------------------------------------------------------------------------- 825: the lead's tree is never touched

P_ROWS = """# Tasks

## Phase 1 — Core

- [ ] T001 [P] Add a (FR-001) — `src/a.py`
- [ ] T002 [P] Add b — `src/b.py`
"""
FOREIGN = {"notes.md": "# notes\n\nanother session's unfinished edit\n", "draft.md": "another session's new file\n"}


def foreign_repo(tmp_path: Path, config: str = GATES, committed: dict[str, str] | None = None) -> Repo:
    """A two-lane repo whose tree holds another session's work: a tracked edit (`notes.md`) and a new file (`draft.md`)."""
    repo = make_repo(tmp_path, P_ROWS, config)
    repo.write("notes.md", "# notes\n")
    for rel, text in (committed or {}).items():
        repo.write(rel, text)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "notes")
    return repo


def plant_foreign(repo: Repo) -> dict[str, bytes]:
    for rel, text in FOREIGN.items():
        repo.write(rel, text)
    return {rel: (repo.root / rel).read_bytes() for rel in FOREIGN}


def assert_foreign(repo: Repo, planted: dict[str, bytes]) -> None:
    for rel, data in planted.items():
        assert (repo.root / rel).read_bytes() == data, f"{rel} changed"
    assert repo.git("stash", "list").strip() == ""


def merged_files(repo: Repo, base: str) -> set[str]:
    return set(repo.git("log", "--name-only", "--format=", f"{base}..HEAD").split())


def test_prepare_leaves_foreign_work_in_place(tmp_path: Path) -> None:
    repo = foreign_repo(tmp_path)
    planted = plant_foreign(repo)
    status_before = repo.git("status", "--porcelain", "--untracked-files=all")
    prepared = repo.result("swarm", "prepare", "--wave", "1")
    assert [l["task"] for l in prepared["lanes"]] == ["T001", "T002"]
    assert_foreign(repo, planted)
    assert repo.git("status", "--porcelain", "--untracked-files=all") == status_before
    events = [e["event"] for e in repo.lines(".dk/runs/events.jsonl")]
    assert "swarm.stash" not in events and prepared["stash"] is None


def test_merge_lands_lanes_beside_foreign_work_and_commits_none_of_it(tmp_path: Path) -> None:
    repo = foreign_repo(tmp_path)
    planted = plant_foreign(repo)
    base = repo.git("rev-parse", "HEAD").strip()
    prepared = repo.result("swarm", "prepare", "--wave", "1")
    run = prepared["run"]
    assert_foreign(repo, planted)  # still there while the lanes work
    for lane, name in zip(prepared["lanes"], "ab"):
        assert repo.work(lane, run, 1, {f"src/{name}.py": f"{name} = 1\n"})["outcome"] == "done"
    merged = repo.result("swarm", "merge", "--run", run)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged"), ("T002", "merged")]
    assert_foreign(repo, planted)
    files = merged_files(repo, base)
    assert {"src/a.py", "src/b.py", TASKS_REL} <= files and not files & set(FOREIGN)
    text = (repo.root / TASKS_REL).read_text()
    assert "- [x] T001" in text and "- [x] T002" in text


OVERWRITE = [
    # (committed at HEAD, foreign work planted after prepare, lane T002 outcome)
    pytest.param({"src/a.py": "a = 0\n"}, lambda r: r.write("src/a.py", "a = 'mine'\n"), "merged", id="unstaged-edit-to-a-lane-path"),
    pytest.param({}, lambda r: r.write("src/a.py", "# mine, untracked\n"), "merged", id="untracked-at-a-path-a-lane-adds"),
    pytest.param({}, lambda r: (r.write("README.md", "# fixture\n\nstaged\n"), r.git("add", "README.md")), "merge_failed",
                 id="staged-change-elsewhere"),
]


@pytest.mark.parametrize(("committed", "plant", "second"), OVERWRITE)
def test_a_lane_that_would_overwrite_foreign_work_is_kept(tmp_path: Path, committed: dict, plant, second: str) -> None:
    repo = foreign_repo(tmp_path, committed=committed)
    prepared = repo.result("swarm", "prepare", "--wave", "1")
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.work(one, run, 1, {"src/a.py": "a = 1\n"})
    repo.work(two, run, 1, {"src/b.py": "b = 1\n"})
    plant(repo)
    held = {rel: (repo.root / rel).read_bytes() for rel in ("src/a.py", "README.md") if (repo.root / rel).is_file()}
    staged = repo.git("diff", "--cached", "--name-only")
    merged = repo.result("swarm", "merge", "--run", run, expect=1)
    outcomes = {l["task"]: l for l in merged["lanes"]}
    assert outcomes["T001"]["outcome"] == "merge_failed" or second == "merge_failed"  # the staged index refuses both lanes
    kept = [t for t, l in outcomes.items() if l["outcome"] == "merge_failed"]
    assert kept == (["T001", "T002"] if second == "merge_failed" else ["T001"])
    assert outcomes["T002"]["outcome"] == second
    for task in kept:
        assert f"dkify/wt/{run}-{task}" in repo.git("branch", "--list")
        assert "- [ ] " + task in (repo.root / TASKS_REL).read_text()
    reason = " ".join(outcomes["T001"]["paths"])
    assert ("README.md" if second == "merge_failed" else "src/a.py") in reason
    assert "left alone" in reason  # the outcome says the named paths are uncommitted work, not a merge fault
    assert {rel: (repo.root / rel).read_bytes() for rel in held} == held
    assert repo.git("diff", "--cached", "--name-only") == staged
    assert repo.git("stash", "list").strip() == ""
    assert sh(repo.root, "git", "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0


def test_a_conflict_abort_keeps_unrelated_foreign_edits(tmp_path: Path) -> None:
    repo = foreign_repo(tmp_path)
    planted = plant_foreign(repo)
    prepared = repo.result("swarm", "prepare", "--wave", "1")
    run = prepared["run"]
    one, two = prepared["lanes"]
    assert_foreign(repo, planted)
    repo.work(one, run, 1, {"src/a.py": "a = 1\n"})
    repo.work(two, run, 1, {"src/b.py": "b = 1\n", "src/a.py": "a = 2\n"})  # T002 strays onto T001's file
    merged = repo.result("swarm", "merge", "--run", run, expect=1)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged"), ("T002", "conflict")]
    assert (repo.root / "src/a.py").read_text() == "a = 1\n"
    assert sh(repo.root, "git", "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0
    assert_foreign(repo, planted)
    repo.result("swarm", "abort", "--run", run)
    assert_foreign(repo, planted)


FULL_GATES = ('[gates]\npreset = "none"\nbudget_timeout_s = 10\nlane = ["ok"]\n'
              'extra = [{ name = "ok", run = "true", timeout_s = 20 }, { name = "full", run = "touch build.out" }]\n')


def test_full_gates_refuse_a_dirty_tree(tmp_path: Path) -> None:
    repo = foreign_repo(tmp_path, config=FULL_GATES)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    run = prepared["run"]
    assert repo.work(prepared["lanes"][0], run, 1, {"src/a.py": "a = 1\n"})["outcome"] == "done"
    plant_foreign(repo)
    merged = repo.result("swarm", "merge", "--run", run, expect=1)
    assert [(l["task"], l["outcome"]) for l in merged["lanes"]] == [("T001", "merged")]
    assert not (repo.root / "build.out").exists()  # the `full` gate never ran
    verdict = merged["full_gates"]
    assert verdict["verdict"] == "error" and "uncommitted" in verdict["reason"] and verdict["gates"] == []
    manifest = json.loads((repo.root / ".dk/runs" / run / "swarm.json").read_text())
    assert manifest["status"] == "unverified"
    assert "NOT VERIFIED" in repo.dk("swarm", "status", "--run", run).stdout
    (repo.root / "draft.md").unlink()
    repo.git("checkout", "--", "notes.md")
    passed = repo.result("swarm", "merge", "--run", run, expect=0)
    assert passed["status"] == "merged" and passed["full_gates"]["verdict"] == "pass"
    assert (repo.root / "build.out").exists()


def _older_run(tmp_path: Path, finish: bool) -> tuple[Repo, str, dict]:
    """A run whose manifest records the stash an older dkify made: a real stash, on a tree that is clean again."""
    repo = foreign_repo(tmp_path)
    prepared = repo.result("swarm", "prepare", "--task", "T001", "--max-workers", "1")
    run = prepared["run"]
    if finish:
        assert repo.work(prepared["lanes"][0], run, 1, {"src/a.py": "a = 1\n"})["outcome"] == "done"
    repo.write("old.txt", "older dkify stashed this\n")
    message = f"dkify swarm pre-flight {run}"
    repo.git("stash", "push", "--include-untracked", "-m", message)
    sha = repo.git("rev-parse", "stash@{0}").strip()
    path = repo.root / ".dk/runs" / run / "swarm.json"
    manifest = json.loads(path.read_text())
    manifest.update(stash={"sha": sha, "message": message}, stash_restored=False)
    path.write_text(json.dumps(manifest))
    return repo, run, {"sha": sha, "message": message}


@pytest.mark.parametrize("command", ["merge", "abort", "status"])
def test_an_older_runs_stash_is_named_not_restored(tmp_path: Path, command: str) -> None:
    repo, run, stash = _older_run(tmp_path, finish=command == "merge")
    before = repo.git("stash", "list")
    assert stash["sha"] in repo.git("stash", "list", "--format=%H")
    out = repo.dk("swarm", command, "--run", run, expect=0)
    said = out.stdout + out.stderr
    assert f"git stash apply {stash['sha'][:12]}" in said and stash["message"] in said
    assert repo.git("stash", "list") == before  # named, never applied or dropped
    assert not (repo.root / "old.txt").exists()
    assert json.loads((repo.root / ".dk/runs" / run / "swarm.json").read_text())["stash_restored"] is False


# --- #787 / #873: amend, the active-wave record and the own-row merge rule (feature 828, T003) ---------------------

RED_T006 = pytest.mark.xfail(strict=True, raises=AssertionError,
                             reason="red until T006: swarm amend, the active-wave record and the own-row merge rule")
ACTIVE_REL = ".dk/runs/swarm-active.json"


def _manifest(repo: Repo, run: str) -> dict:
    return json.loads((repo.root / ".dk/runs" / run / "swarm.json").read_text())


def _active(repo: Repo) -> dict | None:
    path = repo.root / ACTIVE_REL
    return json.loads(path.read_text()) if path.is_file() else None


def _amend(repo: Repo, run: str, task: str, *files: str, expect: int | None = None) -> subprocess.CompletedProcess:
    argv = ["swarm", "amend", "--run", run, "--task", task]
    for rel in files:
        argv += ["--add-file", rel]
    return repo.dk(*argv, expect=expect)


def _row(repo: Repo, task: str) -> str:
    return next(line for line in (repo.root / TASKS_REL).read_text().splitlines() if f" {task} " in line)


def _said(out: subprocess.CompletedProcess) -> str:
    return out.stdout + out.stderr


@RED_T006
def test_amend_extends_the_lane_row_the_run_and_the_record(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one = prepared["lanes"][0]
    out = repo.dk("--json", "swarm", "amend", "--run", run, "--task", "T001", "--add-file", "tests/test_a.py", expect=0)
    result = [json.loads(l) for l in out.stdout.splitlines() if l.startswith("{") and '"result"' in l]
    assert result and result[-1]["added"] == ["tests/test_a.py"] and result[-1]["already"] == [], out.stdout
    lane_row = next(l for l in (Path(one["worktree"]) / TASKS_REL).read_text().splitlines() if " T001 " in l)
    assert "`a.py`" in lane_row and "`tests/test_a.py`" in lane_row, lane_row
    assert _manifest(repo, run).get("amendments") == {"T001": ["tests/test_a.py"]}
    active = _active(repo)
    assert active is not None and "tests/test_a.py" in active["runs"][run]["lanes"]["T001"], active
    assert "a.py" in active["runs"][run]["lanes"]["T001"] and active["runs"][run]["lanes"]["T002"] == ["b.py"]
    events = [e for e in repo.lines(".dk/runs/events.jsonl") if e.get("event") == "swarm.amend"]
    assert events and events[-1]["run"] == run and events[-1]["task"] == "T001" and events[-1]["added"] == ["tests/test_a.py"]
    assert (repo.root / TASKS_REL).read_text() == TWO_WAVES  # the lead's tasks.md is untouched until the merge


# (id, task, files, any of these words in the message, extra words that must all be there)
REFUSALS = [
    ("unknown-task", "T099", ["x.py"], ["T099"], []),
    ("aborted-run", "T001", ["x.py"], ["prepared", "aborted"], []),
    ("removed-worktree", "T001", ["x.py"], ["worktree"], []),
    ("absolute-path", "T001", ["/etc/x.py"], ["absolute", "relative"], []),
    ("dotdot-path", "T001", ["../x"], ["outside", "relative", "parent", ".."], ["../x"]),
    ("overlap", "T001", ["b.py"], ["b.py"], ["T002"]),
]


@RED_T006
@pytest.mark.parametrize(("case", "task", "files", "words", "also"), REFUSALS, ids=[r[0] for r in REFUSALS])
def test_amend_refuses(repo: Repo, case: str, task: str, files: list[str], words: list[str], also: list[str]) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one = prepared["lanes"][0]
    if case == "aborted-run":
        repo.result("swarm", "abort", "--run", run)
    if case == "removed-worktree":
        shutil.rmtree(one["worktree"])
    lane_tasks = Path(one["worktree"]) / TASKS_REL
    before = (lane_tasks.read_text() if lane_tasks.is_file() else None, _manifest(repo, run), _active(repo),
              (repo.root / TASKS_REL).read_text())
    out = _amend(repo, run, task, *files)
    said = _said(out).lower()
    assert any(w.lower() in said for w in words) and all(w.lower() in said for w in also), said  # names the cause
    assert out.returncode == 2, (out.returncode, said)
    after = (lane_tasks.read_text() if lane_tasks.is_file() else None, _manifest(repo, run), _active(repo),
             (repo.root / TASKS_REL).read_text())
    assert after == before  # nothing written
    assert not [e for e in repo.lines(".dk/runs/events.jsonl") if e.get("event") == "swarm.amend"]


@RED_T006
def test_amend_of_a_declared_path_changes_nothing(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    lane_tasks = Path(prepared["lanes"][0]["worktree"]) / TASKS_REL
    before = (lane_tasks.read_text(), _manifest(repo, run), _active(repo))
    out = repo.dk("--json", "swarm", "amend", "--run", run, "--task", "T001", "--add-file", "a.py", expect=0)
    result = [json.loads(l) for l in out.stdout.splitlines() if l.startswith("{") and '"result"' in l]
    assert result and result[-1]["added"] == [] and result[-1]["already"] == ["a.py"], out.stdout
    assert (lane_tasks.read_text(), _manifest(repo, run), _active(repo)) == before
    assert "amendments" not in _manifest(repo, run) or _manifest(repo, run)["amendments"] in ({}, {"T001": []})


@RED_T006
def test_an_amendment_after_the_lane_finished_still_lands(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    assert repo.work(one, run, 1, {"a.py": "a = 1\n"})["outcome"] == "done"  # T001's lane is verified and reported
    _amend(repo, run, "T001", "tests/test_a.py", expect=0)
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    repo.dk("swarm", "merge", "--run", run, expect=0)
    row = _row(repo, "T001")
    assert row.startswith("- [x]") and "`tests/test_a.py`" in row and "`a.py`" in row, row  # from the run's record


@RED_T006
def test_an_amended_declaration_and_a_lead_tasks_edit_both_survive_the_merge(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    _amend(repo, run, "T001", "tests/test_a.py", expect=0)
    text = (repo.root / TASKS_REL).read_text()  # the lead defers T004 mid-wave, committed
    repo.write(TASKS_REL, text.replace("- [ ] T004 Add d", "- [ ] ⏸ T004 (deferred — scope-split: later) Add d"))
    repo.git("commit", "-qam", "defer T004")
    repo.work(one, run, 1, {"a.py": "a = 1\n", "tests/test_a.py": "def test_a():\n    assert True\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    repo.dk("swarm", "merge", "--run", run, expect=0)
    row = _row(repo, "T001")
    assert row.startswith("- [x]") and "`tests/test_a.py`" in row, row
    assert "⏸ T004 (deferred" in (repo.root / TASKS_REL).read_text() and repo.git("status", "--porcelain").strip() == ""


@RED_T006
def test_a_lane_own_row_edit_is_adopted_when_the_lead_left_it_alone(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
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
    out = _said(merged)
    row = _row(repo, "T001")
    assert row.startswith("- [x]") and "`tests/test_a.py`" in row, row
    assert "⏸ T004 (deferred" in (repo.root / TASKS_REL).read_text()
    assert "adopted" in out, out
    assert "T001 Add a" not in out, out  # not named among the rows dropped "beyond ticks"


@RED_T006
def test_both_sides_changed_the_row_keeps_the_target_and_applies_amendments(repo: Repo) -> None:
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    _amend(repo, run, "T001", "tests/test_a.py", expect=0)
    text = (repo.root / TASKS_REL).read_text()
    repo.write(TASKS_REL, text.replace("T001 Add a (FR-001)", "T001 Add a, reworded by the lead (FR-001)"))
    repo.git("commit", "-qam", "reword T001")
    lane_tasks = Path(one["worktree"]) / TASKS_REL
    lane_tasks.write_text(lane_tasks.read_text().replace("T001 Add a (FR-001)", "T001 Add a the lane-way (FR-001)"))
    repo.work(one, run, 1, {"a.py": "a = 1\n", "tests/test_a.py": "def test_a():\n    assert True\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    merged = repo.dk("swarm", "merge", "--run", run, expect=0)
    out = _said(merged)
    row = _row(repo, "T001")
    assert row.startswith("- [x]") and "reworded by the lead" in row and "lane-way" not in row, row
    assert "`tests/test_a.py`" in row, row
    assert "beyond ticks are not merged" in out and "lane-way" in out, out  # the warning names the lane's change


@RED_T006
def test_prepare_writes_and_merge_and_abort_clear_the_active_record(tmp_path: Path) -> None:
    # merged
    one_dir = tmp_path / "merged"
    one_dir.mkdir()
    repo = make_repo(one_dir, TWO_WAVES)
    assert _active(repo) is None
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    active = _active(repo)
    assert active is not None and set(active["runs"]) == {run}, active
    entry = active["runs"][run]
    assert entry["feature"] == FEATURE and entry["lead_branch"] == FEATURE and entry["tasks_rel"] == TASKS_REL
    assert entry["base"] == repo.git("rev-parse", "HEAD").strip() and entry["lanes"] == {"T001": ["a.py"], "T002": ["b.py"]}
    for lane, name in zip(prepared["lanes"], "ab"):
        repo.work(lane, run, 1, {f"{name}.py": f"{name} = 1\n"})
    repo.dk("swarm", "merge", "--run", run, expect=0)
    assert _active(repo) is None and not (repo.root / ACTIVE_REL).exists()  # the file goes when no entry is left
    # merged but unverified: the run leaves `prepared`, so the entry goes
    two_dir = tmp_path / "unverified"
    two_dir.mkdir()
    repo2, run2 = _lane_wave(two_dir)
    active2 = _active(repo2)
    assert active2 is not None and run2 in active2["runs"], active2
    repo2.result("swarm", "merge", "--run", run2, expect=1)
    assert _manifest(repo2, run2)["status"] == "unverified"
    assert _active(repo2) is None and not (repo2.root / ACTIVE_REL).exists()
    # aborted
    three_dir = tmp_path / "aborted"
    three_dir.mkdir()
    repo3 = make_repo(three_dir, TWO_WAVES)
    run3 = repo3.result("swarm", "prepare")["run"]
    active3 = _active(repo3)
    assert active3 is not None and run3 in active3["runs"], active3
    repo3.result("swarm", "abort", "--run", run3)
    assert _active(repo3) is None and not (repo3.root / ACTIVE_REL).exists()


def test_lane_edits_to_other_rows_are_still_dropped(repo: Repo) -> None:
    """Control: the own-row rule adopts a lane's edit to its OWN row only; any other row stays the target's."""
    prepared = repo.result("swarm", "prepare")
    run = prepared["run"]
    one, two = prepared["lanes"]
    repo.work(one, run, 1, {"a.py": "a = 1\n"})
    repo.work(two, run, 1, {"b.py": "b = 1\n"})
    tasks = Path(one["worktree"]) / TASKS_REL
    tasks.write_text(tasks.read_text().replace("T004 Add d", "T004 Add d, reworded by a lane"))
    _lane_commit(one, "true")
    out = _said(repo.dk("swarm", "merge", "--run", run, expect=0))
    assert "beyond ticks are not merged" in out and "reworded by a lane" in out, out
    text = (repo.root / TASKS_REL).read_text()
    assert "reworded by a lane" not in text and "- [x] T001" in text and "- [ ] T004 Add d —" in text, text
