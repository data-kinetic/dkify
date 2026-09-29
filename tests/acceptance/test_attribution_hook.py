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
