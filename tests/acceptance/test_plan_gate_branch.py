"""DKOSPLAT-77 part A (3.5 port): off a feature branch, a code edit needs a plan written for
THIS branch. On 3.5.0 such an edit was never gated (the planted violation below exits 0 there)."""

from __future__ import annotations

import json
import statistics

import pytest

from conftest import SLACK, git
from test_hooks import AGENTS, HOOK_P95_MS, edit


@pytest.fixture
def branch(dk, make_repo):
    """fix/foo off main, with a plan for some OTHER work already committed on main."""
    repo = make_repo("python")
    dk.init(repo)
    (repo / ".dk" / "intents").mkdir(parents=True, exist_ok=True)  # init seeds its README
    (repo / ".dk" / "intents" / "001-old-work.md").write_text("# an old intent\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "old plan on main")
    git(repo, "switch", "-qc", "fix/foo")
    return repo


@pytest.mark.parametrize("agent", AGENTS)
def test_code_edit_without_a_plan_for_this_branch_is_blocked(dk, branch, agent):  # planted violation
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit(agent, branch, "src/x.py"))
    assert res.returncode == 2, res.stdout + res.stderr
    assert "no plan for this branch (fix/foo)" in res.stderr and ".dk/intents/NNN-descriptive-slug.md" in res.stderr


@pytest.mark.parametrize("state", ["untracked", "committed"])
@pytest.mark.parametrize("rel", [".dk/intents/002-fix-foo.md", ".dk/intents/1000-fix-foo.md", ".dk/plans/2026-09-30-foo.md"])
def test_a_plan_added_on_this_branch_unblocks(dk, branch, state, rel):  # new and legacy positive controls
    target = branch / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# fix foo\n")
    if state == "committed":
        git(branch, "add", "-A")
        git(branch, "commit", "-qm", "plan")
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py"))
    assert res.returncode == 0, res.stderr


def test_a_bug_report_counts_and_a_readme_does_not(dk, branch):
    (branch / ".dk" / "intents" / "README.md").write_text("# intents\n")
    (branch / ".dk" / "plans").mkdir()
    (branch / ".dk" / "plans" / "README.md").write_text("# legacy plans\n")
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 2
    (branch / ".dk" / "bugs" / "042-crash").mkdir(parents=True)
    (branch / ".dk" / "bugs" / "042-crash" / "report.md").write_text("# crash\n")
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 0


@pytest.mark.parametrize("name", ["work.md", "01-work.md", "000-work.md", "0000-work.md", "002-.md", "002-Bad-name.md", "002-bad--name.md"])
def test_malformed_intent_names_do_not_count(dk, branch, name):
    (branch / ".dk" / "intents" / name).write_text("# work\n")
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 2


def test_a_deleted_intent_does_not_count(dk, branch):
    (branch / ".dk" / "intents" / "001-old-work.md").unlink()
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 2


def test_planning_files_stay_exempt(dk, branch):
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, ".dk/intents/002-fix-foo.md"))
    assert res.returncode == 0, res.stderr


def test_verification_evidence_is_exempt(dk, branch):
    """#997: a documentation-only correction to an existing feature's evidence is not a plan-gated edit."""
    target = branch / ".dk" / "specs" / "041-demo" / "verification" / "T004.md"
    target.parent.mkdir(parents=True)
    target.write_text("# evidence\n")
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, ".dk/specs/041-demo/verification/T004.md"))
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
    (repo / ".dk" / "intents").mkdir(parents=True, exist_ok=True)  # init seeds its README
    (repo / ".dk" / "intents" / "001-fix-x.md").write_text("# x\n")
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
    (repo / ".dk" / "intents").mkdir(parents=True, exist_ok=True)  # init seeds its README
    (repo / ".dk" / "intents" / "001-fix-x.md").write_text("# x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "plan")
    assert dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py")).returncode == 0  # unpushed
    git(repo, "push", "-q")
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py"))
    assert res.returncode == 2 and "no plan for this branch (main)" in res.stderr  # shipped: a new change needs a new plan


UNJUDGEABLE = {"detached": "HEAD is on no branch: detached, or no commit yet",
               "no-default-branch": "branch trunk has no default branch to compare with: no origin/HEAD, main or master",
               "no-git": "this is not a git repository"}


@pytest.fixture(params=UNJUDGEABLE)
def unjudgeable(request, dk, make_repo, tmp_path):
    """A project in `branch` mode where the branch rule has nothing to judge with; (root, why)."""
    if request.param == "no-git":
        repo = tmp_path / "nogit"
        (repo / "src").mkdir(parents=True)
        dk.init(repo)
    else:
        repo = make_repo("python")
        dk.init(repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "dkify init")
        git(repo, *(("checkout", "-q", "--detach") if request.param == "detached" else ("branch", "-m", "trunk")))
    return repo, UNJUDGEABLE[request.param]


def _events(repo) -> list[dict]:
    """The plan gate's hook.unjudged events: a loaded machine also logs hook_slow incidents here."""
    log = repo / ".dk" / "runs" / "events.jsonl"
    events = [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []
    return [e for e in events if e.get("event") == "hook.unjudged"]


@pytest.mark.parametrize("agent", AGENTS)
def test_an_edit_the_gate_cannot_judge_passes_and_is_said_where_the_host_shows_it(dk, unjudgeable, agent):
    """#510: such an edit passes ("the gate says so once and does not block"). It said so on stderr, which at
    exit 0 goes to a debug log (Claude Code) or nowhere (Codex): now it is the hook's own warning field, for
    the person, and context for the agent. No `permissionDecision`: the gate approves nothing."""
    repo, why = unjudgeable
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit(agent, repo, "src/x.py"))
    assert res.returncode == 0, res.stdout + res.stderr
    out = json.loads(res.stdout)
    assert out["systemMessage"].startswith(f"dkify plan-gate is not judging code edits here: {why}")
    assert "only feature branches are gated" in out["systemMessage"] and out["systemMessage"] in res.stderr
    assert out["hookSpecificOutput"] == {"hookEventName": "PreToolUse", "additionalContext": out["systemMessage"]}
    assert [(e["event"], e["hook"], e["paths"]) for e in _events(repo)] == [("hook.unjudged", "plan-gate", ["src/x.py"])]
    assert _events(repo)[0]["why"].startswith(why)


def test_it_is_said_once_a_session_and_recorded_every_time(dk, unjudgeable):
    repo, _ = unjudgeable
    first, second = (dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, f"src/{name}.py")) for name in "xy")
    assert (first.returncode, second.returncode) == (0, 0) and "systemMessage" in first.stdout
    assert second.stdout == "" and second.stderr == ""  # the same session has been told
    assert [e["paths"] for e in _events(repo)] == [["src/x.py"], ["src/y.py"]]  # each edit is on record
    other = edit("claude", repo, "src/z.py").replace("5f0c2a8e-8d1b", "another-session")
    assert "systemMessage" in dk("hook", "plan-gate", cwd=repo, stdin=other).stdout
    nameless = edit("omp", repo, "src/z.py")  # no session id (OMP): said each time; its extension shows it once
    assert all("systemMessage" in dk("hook", "plan-gate", cwd=repo, stdin=nameless).stdout for _ in range(2))


def test_what_the_gate_can_judge_it_still_judges_there(dk, unjudgeable):
    """Only the branch rule has nothing to go on: planning files stay exempt without a word, a feature
    without plan.md still blocks, and `feature` mode says nothing because it never asks the question."""
    repo, _ = unjudgeable
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, ".dk/intents/001-fix-x.md"))
    assert (res.returncode, res.stdout) == (0, "")
    spec = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, ".dk/specs/001-demo/tasks.md"))
    assert spec.returncode == 2 and "has no plan.md" in spec.stderr
    dk.ok("config", "set", "--local", "guards.plan_gate", "feature", cwd=repo)
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py"))
    assert (res.returncode, res.stdout, res.stderr) == (0, "", "")
    assert "hook.unjudged" not in [e["event"] for e in _events(repo)]


OPS_INTENT = """---
id: "005"
title: "Daily operations"
kind: "ops"
status: "ready"
owner: "Nick"
created: "2026-11-16"
updated: "2026-11-16"
version: "1.0.0"
appetite: "one PR"
features: []
---
# Intent: daily operations

## Outcome

Records stay true.

## Log (kind: ops)

- 09:00 state/responses.md — one row answered

## Verification

- the day page reads one fewer owed
"""


def _ops(repo, status="ready"):
    intents = repo / ".dk" / "intents"
    intents.mkdir(parents=True, exist_ok=True)
    text = OPS_INTENT.replace('status: "ready"', f'status: "{status}"')
    (intents / "005-daily-ops.md").write_text(text)


def test_an_open_ops_intent_plans_the_whole_day(dk, make_repo):
    """One ops brief, committed once, keeps gating after the day's later commits: no HEAD~1 cliff."""
    repo = make_repo("python")
    dk.init(repo)
    _ops(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "ops intent")
    git(repo, "commit", "--allow-empty", "-qm", "an ordinary second commit of the day")
    for rel in ("src/x.py", "state/responses.md"):
        res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, rel))
        assert res.returncode == 0, res.stderr


def test_a_closed_ops_intent_plans_nothing(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    _ops(repo, status="done")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a finished ops brief")
    git(repo, "switch", "-qc", "fix/foo")
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit("claude", repo, "src/x.py"))
    assert res.returncode == 2 and "no plan for this branch" in res.stderr


def test_record_paths_are_not_gated(dk, branch):
    target = branch / "state" / "responses.md"
    target.parent.mkdir()
    target.write_text("# responses\n")
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "state/responses.md"))
    assert res.returncode == 2
    (branch / ".dk" / "config.toml").write_text('[guards]\nrecord_paths = ["state/**"]\n')
    res = dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "state/responses.md"))
    assert res.returncode == 0
    assert dk("hook", "plan-gate", cwd=branch, stdin=edit("claude", branch, "src/x.py")).returncode == 2
