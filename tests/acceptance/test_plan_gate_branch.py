"""DKOSPLAT-77 part A (3.5 port): off a feature branch, a code edit needs a plan written for
THIS branch. On 3.5.0 such an edit was never gated (the planted violation below exits 0 there)."""

from __future__ import annotations

import statistics

import pytest

from conftest import SLACK, git
from test_hooks import AGENTS, HOOK_P95_MS, edit


@pytest.fixture
def branch(dk, make_repo):
    """fix/foo off main, with a plan for some OTHER work already committed on main."""
    repo = make_repo("python")
    dk.init(repo)
    (repo / ".dk" / "plans").mkdir(parents=True)
    (repo / ".dk" / "plans" / "2026-01-01-old-work.md").write_text("# an old plan\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "old plan on main")
    git(repo, "switch", "-qc", "fix/foo")
    return repo


@pytest.mark.parametrize("agent", AGENTS)
def test_code_edit_without_a_plan_for_this_branch_is_blocked(dk, branch, agent):  # planted violation
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit(agent, branch, "src/x.py"))
    assert res.returncode == 2, res.stdout + res.stderr
    assert "no plan for this branch (fix/foo)" in res.stderr and ".dk/plans/" in res.stderr


@pytest.mark.parametrize("state", ["untracked", "committed"])
def test_a_plan_added_on_this_branch_unblocks(dk, branch, state):  # positive control
    (branch / ".dk" / "plans" / "2026-09-30-foo.md").write_text("# fix foo\n")
    if state == "committed":
        git(branch, "add", "-A")
        git(branch, "commit", "-qm", "plan")
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py"))
    assert res.returncode == 0, res.stderr


def test_a_bug_report_counts_and_a_readme_does_not(dk, branch):
    (branch / ".dk" / "plans" / "README.md").write_text("# plans\n")
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 2
    (branch / ".dk" / "bugs" / "042-crash").mkdir(parents=True)
    (branch / ".dk" / "bugs" / "042-crash" / "report.md").write_text("# crash\n")
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 0


def test_planning_files_stay_exempt(dk, branch):
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, ".dk/plans/2026-09-30-foo.md"))
    assert res.returncode == 0, res.stderr


def test_feature_mode_keeps_the_3_5_0_behaviour(dk, branch):
    dk.ok("config", "set", "--local", "guards.plan_gate", "feature", cwd=branch)
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 0


def test_no_git_falls_back_and_says_so(dk, tmp_path):
    plain = tmp_path / "nogit"
    (plain / "src").mkdir(parents=True)
    dk.init(plain)
    res = dk("hook", "plan-gate", cwd=plain, stdin=edit("claude", plain, "src/x.py"))
    assert res.returncode == 0 and "only feature branches are gated" in res.stderr


@pytest.mark.timing
def test_branch_rule_p95_latency(dk, branch):
    stdin = edit("claude", branch, "src/x.py")
    dk("hook", "plan-gate", cwd=branch, stdin=stdin)  # warm the page cache
    times = []
    for _ in range(20):
        res = dk("hook", "plan-gate", cwd=branch, stdin=stdin)
        assert res.returncode == 2
        times.append(res.elapsed * 1000)
    p95 = statistics.quantiles(times, n=20)[-1]
    assert p95 < HOOK_P95_MS * SLACK, f"branch plan-gate p95 {p95:.1f} ms (budget {HOOK_P95_MS} ms × {SLACK}); runs: {sorted(times)}"


def test_on_main_a_committed_plan_keeps_counting(dk, make_repo):
    """Review of #510: on the default branch the merge-base is HEAD, so a plan committed there used
    to stop counting and the next edit was blocked again."""
    repo = make_repo("python")
    dk.init(repo)
    (repo / ".dk" / "plans").mkdir(parents=True)
    (repo / ".dk" / "plans" / "2026-09-30-x.md").write_text("# x\n")
    assert dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py")).returncode == 0
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "plan")
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py"))
    assert res.returncode == 0, res.stderr


def test_on_main_with_an_upstream_unpushed_plans_count_and_pushed_ones_do_not(dk, make_repo, tmp_path):
    repo = make_repo("python")
    dk.init(repo)
    remote = tmp_path / "remote.git"
    git(repo, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    git(repo, "push", "-q", "-u", "origin", "main")
    (repo / ".dk" / "plans").mkdir(parents=True)
    (repo / ".dk" / "plans" / "2026-09-30-x.md").write_text("# x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "plan")
    assert dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py")).returncode == 0  # unpushed
    git(repo, "push", "-q")
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py"))
    assert res.returncode == 2 and "no plan for this branch (main)" in res.stderr  # shipped: a new change needs a new plan
