"""doctor: attempt refs are counted and sized (#333); a JS lockfile without worktree_setup is named (#605)."""

from __future__ import annotations

from pathlib import Path

from obs_fixtures import git, project  # noqa: F401

from dkify import cli


def _doctor(capsys) -> str:
    capsys.readouterr()
    cli.main(["doctor"])
    return capsys.readouterr().out


def test_doctor_counts_attempt_refs_and_warns_past_the_threshold(project: Path, capsys) -> None:
    assert "attempt ref" not in _doctor(capsys)  # none: nothing said
    (project / "big.txt").write_bytes(__import__("os").urandom(50_000))  # incompressible
    git(project, "add", "big.txt")
    tree = git(project, "write-tree")
    git(project, "reset", "-q")
    commit = git(project, "commit-tree", tree, "-p", "HEAD", "-m", "attempt")
    for n in range(3):
        git(project, "update-ref", f"refs/dkify/attempts/r{n}/T00{n}", commit)
    out = _doctor(capsys)
    assert "3 attempt ref(s) under refs/dkify/attempts (" in out and "the oldest 0 day(s) old" in out
    assert any(f"({n}." in out for n in range(48, 52)) and " KB)" in out  # big.txt is reached only from the attempt refs
    assert "retention.attempt_refs_warn" not in out  # 3 <= 200
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[retention]\nattempt_refs_warn = 2\n')
    out = _doctor(capsys)
    assert "more than retention.attempt_refs_warn (2)" in out and "fix: `dkify report prune --landed`" in out


def test_doctor_names_a_lockfile_without_worktree_setup(project: Path, capsys) -> None:
    assert "worktree_setup" not in _doctor(capsys)
    (project / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    out = _doctor(capsys)
    assert "pnpm-lock.yaml but no [execution] worktree_setup" in out
    assert 'dkify config set execution.worktree_setup "pnpm install --frozen-lockfile --offline"' in out
    (project / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\n[execution]\nworktree_setup = "pnpm install --frozen-lockfile --offline"\n')
    assert "no [execution] worktree_setup" not in _doctor(capsys)
    (project / "pnpm-lock.yaml").unlink()
    (project / "package-lock.json").write_text("{}\n")
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    assert 'worktree_setup "npm ci --offline"' in _doctor(capsys)
