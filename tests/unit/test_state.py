"""The one task-state reader: a folding table of cases, the single batched git check, and
the 300-row budget (< 0.5 s)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from dkify import state, tasks

HEAD = {"abc123merged"}


def fold(text: str, latest: dict | None = None, in_head: set[str] = HEAD):
    calls = []

    def oracle(commits):
        calls.append(list(commits))
        return {c for c in commits if c in in_head}

    view = state.fold("001-demo", tasks.parse_text(text), latest or {}, oracle)
    return view, calls


def attempt(outcome: str, commit: str | None = None, n: int = 1, **extra) -> dict:
    return {"task": "T001", "attempt": n, "outcome": outcome, "commit": commit, **extra}


# (name, tasks.md, latest attempts, expected {task: (state, reason fragment or None)})
CASES = [
    ("ticked", "- [x] T001 a\n", {}, {"T001": ("landed", "ticked")}),
    ("ticked beats glyph", "- [x] ⏸ T001 a\n", {}, {"T001": ("landed", "ticked")}),
    ("done attempt merged", "- [ ] T001 a\n- [ ] T002 [needs:T001] b\n",
     {"T001": attempt("done", "abc123merged")},
     {"T001": ("landed", "in HEAD"), "T002": ("runnable", None)}),
    ("done attempt not merged", "- [ ] T001 a\n- [ ] T002 [needs:T001] b\n",
     {"T001": attempt("done", "fff999lane")},
     {"T001": ("awaiting_merge", "not in HEAD"), "T002": ("waiting", "needs T001 (awaiting merge)")}),
    ("merged outcome without a commit", "- [ ] T001 a\n", {"T001": attempt("merged")},
     {"T001": ("landed", "merged")}),
    ("latest attempt wins", "- [ ] T001 a\n", {"T001": attempt("gate_failed", n=2)},
     {"T001": ("runnable", None)}),
    ("deferred dependency", "- [ ] ⏸ T001 (deferred — scope-split: later) a\n- [ ] T002 [needs:T001] b\n", {},
     {"T001": ("held", "deferred — scope-split: later"),
      "T002": ("waiting", "held dependency T001 (deferred — scope-split: later)")}),
    ("blocked", "- [ ] ⛔ T001 a\n", {}, {"T001": ("held", "blocked")}),
    ("blocked attempt", "- [ ] T001 a\n", {"T001": attempt("blocked", blockers=["T001-B001"])},
     {"T001": ("held", "T001-B001")}),
    ("missing dep", "- [ ] T001 [needs:T099] a\n", {}, {"T001": ("waiting", "needs T099, which is not a task")}),
    ("cycle", "- [ ] T001 [needs:T002] a\n- [ ] T002 [needs:T001] b\n", {},
     {"T001": ("waiting", "dependency cycle"), "T002": ("waiting", "dependency cycle")}),
    ("phase ordering", "## Phase 1 — Setup\n- [ ] T001 a\n## Phase 2 — Core\n- [ ] T002 b\n", {},
     {"T001": ("runnable", None), "T002": ("waiting", "previous phase (Phase 1 — Setup): 1 not landed — T001")}),
    ("scope-split deferral holds no later phase (#771)",
     "## Phase 1\n- [ ] ⏸ T001 (deferred — scope-split: Stage 6) a\n- [x] T002 b\n## Phase 2\n- [ ] T003 c\n", {},
     {"T001": ("held", "scope-split"), "T003": ("runnable", None)}),
    ("another deferral still holds the next phase", "## Phase 1\n- [ ] ⏸ T001 (deferred — risk-defer: later) a\n"
     "## Phase 2\n- [ ] T002 b\n", {}, {"T002": ("waiting", "T001")}),
    ("phase satisfied by landed", "## Phase 1\n- [x] T001 a\n## Phase 2\n- [ ] T002 b\n", {},
     {"T002": ("runnable", None)}),
    ("held upstream", "- [ ] ⛔ T001 a\n- [ ] T002 [needs:T001] b\n- [ ] T003 [needs:T002] c\n", {},
     {"T003": ("waiting", "held dependency upstream: T001")}),
    ("waiting on a runnable dep", "- [ ] T001 a\n- [ ] T002 [needs:T001] b\n", {},
     {"T001": ("runnable", None), "T002": ("waiting", "needs T001")}),
]


@pytest.mark.parametrize("name,text,latest,expected", CASES, ids=[c[0] for c in CASES])
def test_folding_table(name, text, latest, expected):
    view, _ = fold(text, latest)
    for tid, (want, fragment) in expected.items():
        got = view.tasks[tid]
        assert got.state == want, (name, tid, got.state, got.reasons)
        if fragment is None:
            assert want != "runnable" or got.reasons == []
        else:
            assert any(fragment in r for r in got.reasons), (name, tid, got.reasons)


def test_ticks_first_then_one_batched_git_check():
    text = "".join(f"- [{'x' if i % 2 else ' '}] T{i:03d} t\n" for i in range(1, 11))
    latest = {f"T{i:03d}": {"outcome": "done", "commit": f"c{i}"} for i in range(1, 11)}
    view, calls = fold(text, latest, in_head={"c2", "c4"})
    assert len(calls) == 1
    assert calls[0] == sorted(f"c{i}" for i in range(2, 11, 2))  # ticked rows never asked
    assert view.ids("landed") == ["T001", "T002", "T003", "T004", "T005", "T007", "T009"]
    assert view.ids("awaiting_merge") == ["T006", "T008", "T010"]


def test_no_git_call_when_nothing_is_in_question():
    _, calls = fold("- [x] T001 a\n- [ ] T002 b\n", {"T002": attempt("gate_failed")})
    assert calls == []


def test_conflict_splits_a_wave_from_the_view():
    view, _ = fold("- [ ] T001 a — `x.py`\n- [ ] T002 b — `x.py`\n- [ ] T003 c — `y.py`\n")
    assert view.graph.waves(landed=view.landed, pending=view.pending)[0] == [["T001", "T003"], ["T002"]]
    assert [s.id for s in view.next(2)] == ["T001", "T002"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    return tmp_path


def commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)
    return git(repo, "rev-parse", "HEAD")


def test_commits_in_head_full_and_abbreviated(repo):
    first = commit(repo, "a")
    git(repo, "switch", "-q", "-c", "lane")
    lane = commit(repo, "b")
    git(repo, "switch", "-q", "main")
    assert state.commits_in_head(repo, [first, first[:9].upper(), lane, "deadbeef"]) == {first, first[:9].lower()}


def test_commits_in_head_on_an_empty_repo(repo):
    assert state.commits_in_head(repo, ["abc"]) == set()


def test_commits_in_head_outside_git_raises(tmp_path):
    with pytest.raises(state.StateError):
        state.commits_in_head(tmp_path, ["abc"])


@pytest.mark.timing
def test_300_rows_under_half_a_second(repo):
    shas = [commit(repo, f"f{i}") for i in range(20)]
    git(repo, "switch", "-q", "-c", "lane")
    lane_shas = [commit(repo, f"l{i}") for i in range(20)]
    git(repo, "switch", "-q", "main")
    lines = ["# Tasks"]
    for i in range(1, 301):
        if (i - 1) % 30 == 0:
            lines.append(f"\n## Phase {(i - 1) // 30 + 1} — part")
        tick = "x" if i <= 60 else " "
        glyph = "⏸ " if i % 97 == 0 else ""
        needs = f" [needs:T{i - 1:03d}]" if i % 3 == 0 else ""
        lines.append(f"- [{tick}] {glyph}T{i:03d}{needs} [P] Task {i} — `src/m{i % 40}.py`, `tests/test_m{i}.py`")
    feature = repo / ".dk" / "specs" / "001-big"
    feature.mkdir(parents=True)
    (feature / "tasks.md").write_text("\n".join(lines) + "\n")
    runs = repo / ".dk" / "runs"
    runs.mkdir(parents=True)
    with (runs / "tasks.jsonl").open("w") as fh:
        for i in range(1, 301):
            sha = (shas + lane_shas)[i % 40]
            for n in (1, 2):
                fh.write(json.dumps({"schema": "dk.task-attempt.v1", "feature": "001-big", "task": f"T{i:03d}",
                                     "attempt": n, "outcome": "gate_failed" if n == 1 else "done",
                                     "commit": sha}) + "\n")
    start = time.perf_counter()
    view = state.view(repo, feature)
    elapsed = time.perf_counter() - start
    counts = view.counts()
    assert counts["total"] == 300
    assert counts["landed"] > 60 and counts["awaiting_merge"] > 0 and counts["held"] >= 1
    assert elapsed < 0.5, f"state.view took {elapsed:.3f}s for 300 rows"


# --------------------------------------------------------------------------- dkify#969: a rebase parks a row for ever

def test_an_unreachable_commit_is_superseded_not_awaiting_merge():
    """A rebase leaves the attempt's commit on no ref but refs/dkify/attempts/*; it can never merge."""
    text = "- [ ] T001 do it — `x.py`\n"
    latest = {"T001": attempt("done", "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")}
    view = state.fold("001-demo", tasks.parse_text(text), latest,
                      lambda commits: set(), lambda commits: {"deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"})
    got = view.tasks["T001"]
    assert got.state == state.RUNNABLE, got.state
    assert "unreachable" in got.reasons[0] and "deadbeefdead" in got.reasons[0], got.reasons


def test_a_commit_on_a_live_ref_still_awaits_merge():
    """The control at the same version: a commit that a branch still holds is genuinely waiting."""
    text = "- [ ] T001 do it — `x.py`\n"
    latest = {"T001": attempt("done", "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef")}
    view = state.fold("001-demo", tasks.parse_text(text), latest,
                      lambda commits: set(), lambda commits: set())
    got = view.tasks["T001"]
    assert got.state == state.AWAITING, got.state
    assert "not in HEAD yet" in got.reasons[0]


def test_commits_unreachable_proves_only_what_it_can(tmp_path):
    """The oracle with real git: HEAD's tip is live, a commit kept only on an attempt ref is not."""
    def run(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()

    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@example.invalid")
    run("config", "user.name", "test")
    (tmp_path / "a.txt").write_text("one\n")
    run("add", "a.txt")
    run("commit", "-qm", "one")
    live = run("rev-parse", "HEAD")
    (tmp_path / "a.txt").write_text("two\n")
    run("commit", "-qam", "two")
    stray = run("rev-parse", "HEAD")
    run("update-ref", f"refs/dkify/attempts/run-1/T001", stray)
    run("reset", "-q", "--hard", live)  # the rebase: the attempt's commit leaves every branch

    got = state.commits_unreachable(tmp_path, [live, stray])
    assert stray in got
    assert live not in got
    assert state.commits_unreachable(tmp_path, ["0" * 40]) == set()  # unknown here: nothing is proven
