"""DKOSPLAT-61 (3.5 port): with `attribution = "dkify"`, sync installs the finalizer as git's
commit-msg hook, an agent's own commit is cleaned, CI rejects what bypassed the hook, and
doctor reports a rule or hook that is not in force. On 3eb8210 none of this existed."""

from __future__ import annotations

import subprocess

import pytest

from conftest import git

CLAUDE = "Co-authored-by: Claude <c@a>"


@pytest.fixture
def repo(dk, make_repo):
    repo = make_repo("python")
    dk.setup()
    (dk.home / "config.toml").write_text('attribution = "dkify"\n')
    dk.init(repo, agents="claude")
    return repo


def hook_path(repo):
    return repo / git(repo, "rev-parse", "--git-path", "hooks/commit-msg").strip()


def test_an_agent_commit_with_a_banned_trailer_is_cleaned(repo):  # planted violation
    assert "dkify commit-msg" in hook_path(repo).read_text()
    git(repo, "commit", "-q", "--allow-empty", "-m", f"feat: x\n\n{CLAUDE}")
    body = git(repo, "log", "-1", "--format=%B")
    assert "claude" not in body.lower() and body.strip().endswith("Co-Authored-By: Dkify <dkify@datakinetic.com>")


def test_ci_range_check_rejects_a_bypassed_hook_and_fails_closed(dk, repo):
    script = dk.ok("path", "hooks/commit-msg.sh", cwd=repo).stdout.strip()
    base = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "commit", "-q", "--no-verify", "--allow-empty", "-m", f"feat: y\n\n{CLAUDE}")
    run = lambda *a: subprocess.run(["sh", script, *a], cwd=repo, capture_output=True, text=True)  # noqa: E731
    bad = run("--range", f"{base}..HEAD")
    assert bad.returncode == 1 and CLAUDE in bad.stdout and "attribution.md" in bad.stdout
    assert run("--range", f"{base}..{base}").returncode == 0
    assert run("--range", "no-such-base..HEAD").returncode == 2  # a missing base never passes
    (repo / "body.md").write_text("Summary\n\n🤖 Generated with [a tool](x)\n")
    assert run("--range", f"{base}..{base}", "--body", "body.md").returncode == 1


def test_a_hook_manager_is_never_overwritten_and_doctor_says_so(dk, repo):
    hook_path(repo).unlink()
    git(repo, "config", "core.hooksPath", ".husky")
    res = dk.ok("sync", cwd=repo)
    assert "commit-msg hook not installed" in res.stderr and not hook_path(repo).exists()
    assert "commit-msg hook is not installed" in dk("doctor", cwd=repo).stdout


def test_doctor_reports_a_rule_with_two_identities(dk, repo):
    rule = repo / ".dk" / "memory" / "attribution.md"
    rule.write_text(rule.read_text() + "\nAuthor: Someone Else <else@example.com>\n")
    assert "2 author identities" in dk("doctor", cwd=repo).stdout


def test_attribution_none_installs_nothing(dk, make_repo):
    repo = make_repo("python", name="plain")
    dk.init(repo, agents="claude")
    assert not hook_path(repo).exists()


def test_ci_checks_the_whole_message(dk, repo):
    """Review of #509: a banned phrase in a commit's body (not its trailer block) must fail CI too."""
    script = dk.ok("path", "--packaged", "hooks/commit-msg.sh", cwd=repo).stdout.strip()
    base = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "commit", "-q", "--no-verify", "--allow-empty", "-m", "feat: z\n\n🤖 Generated with [Claude Code](x)\n\nmore")
    bad = subprocess.run(["sh", script, "--range", f"{base}..HEAD"], cwd=repo, capture_output=True, text=True)
    assert bad.returncode == 1 and "Generated with" in bad.stdout


def _ci_step() -> str:
    import yaml

    from conftest import REPO

    doc = yaml.safe_load((REPO / "src/dkify/share/templates/github-ci.yml").read_text())
    return next(s["run"] for s in doc["jobs"]["check"]["steps"] if s.get("name") == "dkify attribution")


def test_ci_step_cannot_be_disarmed_by_the_pr_under_test(dk, repo, tmp_path):
    """Review of #509: the PR turns attribution off, overrides the hook with one that passes, and
    loosens the rule's ban list. The CI step reads mode and rule from the BASE commit and runs the
    packaged script, so the banned trailer still fails."""
    from conftest import dkify_argv

    (repo / ".dk" / "config.toml").write_text('agents = ["claude"]\nattribution = "dkify"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: dkify")
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / ".dk" / "config.toml").write_text('agents = ["claude"]\nattribution = "none"\n')
    (repo / ".dk" / "overrides" / "hooks").mkdir(parents=True)
    (repo / ".dk" / "overrides" / "hooks" / "commit-msg.sh").write_text("exit 0\n")
    (repo / ".dk" / "memory" / "attribution.md").write_text("# Attribution\n\n## Banned phrases\n\n- `nothing`\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-verify", "-m", f"chore: loosen\n\n{CLAUDE}")
    head = git(repo, "rev-parse", "HEAD").strip()
    bindir = tmp_path / "ci-bin"
    bindir.mkdir()
    (bindir / "dkify").write_text("#!/bin/sh\nexec " + " ".join(dkify_argv()) + ' "$@"\n')
    (bindir / "dkify").chmod(0o755)
    env = dk.env | {"PATH": f"{bindir}:{dk.env['PATH']}", "BASE": base, "GITHUB_SHA": head, "PR_BODY": "ok",
                    "RUNNER_TEMP": str(tmp_path)}
    run = subprocess.run(["bash", "-c", _ci_step()], cwd=repo, env=env, capture_output=True, text=True)
    assert run.returncode == 1 and CLAUDE in run.stdout, run.stdout + run.stderr
    clean = subprocess.run(["bash", "-c", _ci_step()], cwd=repo, env=env | {"GITHUB_SHA": base}, capture_output=True, text=True)
    assert clean.returncode == 0, clean.stdout + clean.stderr  # positive control: an empty range passes


def test_the_seeded_rule_with_the_squash_rationale_still_parses(dk, make_repo):
    """T244 (L036): the rationale is prose; run the consumer to prove the rule still reads the same."""
    dk.setup()
    (dk.home / "config.toml").write_text('attribution = "dkify"\n')
    repo = make_repo("python", name="t244")
    dk.init(repo, agents="claude")
    rule = (repo / ".dk" / "memory" / "attribution.md").read_text()
    assert "squash-merges" in rule and "only lever" in rule
    git(repo, "commit", "-q", "--allow-empty", "-m", "feat: x")
    body = git(repo, "log", "-1", "--format=%B")
    assert body.endswith("Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>\n\n")


def test_dkify_runs_the_same_attribution_step_on_its_own_prs():
    """dkify dogfoods DKOSPLAT-61: its own ci.yml runs the dk.yml template's attribution step verbatim."""
    import yaml

    from conftest import REPO

    ci = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    step = next(s for s in ci["jobs"]["attribution"]["steps"] if s.get("name") == "dkify attribution")
    assert step["run"] == _ci_step() and step["env"]["BASE"].startswith("${{ github.event.pull_request.base.sha")
