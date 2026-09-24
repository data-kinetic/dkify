"""The ignore rules — what a dk project must never stage.

These exist because a diff of the generator against a real deployment found two leaks, both of
the same shape: a rule that was written for the layout packs USED to have, and never updated
when the layout moved. Every test here names the leak it covers.
"""

import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold.init import GITIGNORE_ENTRIES, ensure_gitignore

runner = CliRunner()


def _rules() -> list[str]:
    """The rule lines only — comments and blank separators dropped."""
    return [e.strip() for e in GITIGNORE_ENTRIES if e.strip() and not e.strip().startswith("#")]


def _init(tmp_path: Path, *extra: str) -> None:
    runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", *extra])


def test_every_rule_lands_in_the_gitignore(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    missing = [r for r in _rules() if r not in written]
    assert not missing, f"rules declared but not written: {missing}"


def test_the_nested_pack_layout_is_covered(tmp_path, monkeypatch):
    """THE LEAK: every pack rule used to be `.dk-*/`-shaped.

    Packs have resolved from `.dk/packs/<slug>/` since the layout moved, so a project on the
    current layout had its pack `data/` and `secrets/` fully stageable — a `git add -A` would
    take a Plaid access token and the pack's SQLite store in one go.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    assert ".dk/packs/*/data/" in written
    assert ".dk/packs/*/secrets/" in written


def test_the_telemetry_artifacts_are_covered(tmp_path, monkeypatch):
    """The exporter's outbox, sent journal and run records must never be staged.

    `.dk/telemetry/outbox/`, `sent.jsonl` and the per-run records are all local-only —
    a `git add -A` must not take the payload queue or the sent journal into the repo.
    The whole `.dk/telemetry/` tree is ignored, not just `runs/` (FR-015's sibling:
    the artifacts are local-only just like the credentials they never contain).
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    assert ".dk/telemetry/" in written


@pytest.mark.skipif(not shutil.which("git"), reason="needs git to resolve ignore rules")
def test_git_ignores_the_telemetry_artifacts(tmp_path, monkeypatch):
    """The outbox payload, meta sidecar, sent journal and run record are all ignored.

    Asserted through `git check-ignore` rather than by reading the file, because the
    question is what git does, not what we wrote — and `.dk/telemetry/` must cover the
    whole tree so no future subpath becomes stageable.
    """
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=False)
    _init(tmp_path)

    for candidate in (
        ".dk/telemetry/outbox/abc123.json",
        ".dk/telemetry/outbox/abc123.meta.json",
        ".dk/telemetry/sent.jsonl",
        ".dk/telemetry/runs/abc123.json",
        ".dk/telemetry/dead/abc123.json",
    ):
        r = subprocess.run(
            ["git", "check-ignore", "-q", candidate], cwd=tmp_path, capture_output=True, check=False
        )
        assert r.returncode == 0, f"{candidate} is not ignored"


@pytest.mark.skipif(not shutil.which("git"), reason="needs git to resolve ignore rules")
def test_git_ignores_the_sqlite_store(tmp_path, monkeypatch):
    """`.dk/dkify.sqlite` and WAL sidecars must never be staged."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=False)
    _init(tmp_path)

    for candidate in (
        ".dk/dkify.sqlite",
        ".dk/dkify.sqlite-wal",
        ".dk/dkify.sqlite-shm",
    ):
        r = subprocess.run(
            ["git", "check-ignore", "-q", candidate], cwd=tmp_path, capture_output=True, check=False
        )
        assert r.returncode == 0, f"{candidate} is not ignored"


def test_secrets_are_covered_in_both_layouts(tmp_path, monkeypatch):
    """THE OTHER LEAK: `secrets/` was absent for BOTH layouts, and always had been.

    `templates/packs/cf/secrets/` ships in the scaffold and is where the token file lands, so
    the list was one `dkify init --packs cf` away from a committed credential from the day
    packs were introduced.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    assert ".dk/packs/*/secrets/" in written
    assert ".dk-*/secrets/" in written


@pytest.mark.skipif(not shutil.which("git"), reason="needs git to resolve ignore rules")
def test_git_actually_ignores_a_credential_backup(tmp_path, monkeypatch):
    """`.env.local` alone does not cover `.env.local.bak-20260810`.

    That is what an editor, a migration script or a careful human writes before touching a
    credentials file, and one such file sat untracked-but-stageable in a real repo holding the
    full original credential set. Asserted through `git check-ignore` rather than by reading
    the file, because the question is what git does, not what we wrote.
    """
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    _init(tmp_path)

    for candidate in (".env.local", ".env.local.bak-20260810", ".env.production"):
        r = subprocess.run(
            ["git", "check-ignore", "-q", candidate], cwd=tmp_path, capture_output=True
        )
        assert r.returncode == 0, f"{candidate} is not ignored"


@pytest.mark.skipif(not shutil.which("git"), reason="needs git to resolve ignore rules")
def test_direnv_files_are_not_swept_up_by_the_env_glob(tmp_path, monkeypatch):
    """`.env.*` must not match `.envrc` — direnv files are commonly committed."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    _init(tmp_path)

    r = subprocess.run(["git", "check-ignore", "-q", ".envrc"], cwd=tmp_path, capture_output=True)
    assert r.returncode != 0, ".envrc should not be ignored"


def test_rules_are_written_even_with_no_git(tmp_path, monkeypatch):
    """`--no-git` means "do not initialise a repo", not "this is not a repo".

    It is exactly what you pass when scaffolding into a repository that already exists — and
    that project used to get no ignore rules at all, because they were written inside the
    `git init` branch.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    assert (tmp_path / ".gitignore").is_file()


def test_a_hand_written_rule_survives(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".gitignore").write_text("# mine\nnode_modules/\n*.tmp\n")
    _init(tmp_path)
    text = (tmp_path / ".gitignore").read_text()
    assert "node_modules/" in text
    assert "*.tmp" in text
    assert "# mine" in text


def test_ensure_gitignore_is_idempotent(tmp_path):
    assert ensure_gitignore(tmp_path)          # first call writes
    before = (tmp_path / ".gitignore").read_text()
    assert ensure_gitignore(tmp_path) == []    # second call writes nothing
    assert (tmp_path / ".gitignore").read_text() == before


def test_a_longer_rule_does_not_mask_a_shorter_one(tmp_path):
    """`.env` must still be added when `.env.local` is already present.

    The old check was a substring test against the whole file, so any file already mentioning
    `.env.local` reported `.env` as covered and silently skipped it.
    """
    (tmp_path / ".gitignore").write_text(".env.local\n")
    added = ensure_gitignore(tmp_path)
    assert ".env" in added
    assert ".env.local" not in added  # already there, not duplicated


def test_upgrade_backfills_rules_into_an_existing_project(tmp_path, monkeypatch):
    """A project created before a rule existed must pick it up.

    `upgrade` never touched `.gitignore`, so the pack-secrets rules could not reach any
    project that already existed — which is every project the leak actually affected.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    (tmp_path / ".gitignore").write_text("# hand-rolled, pre-dating the pack rules\n*.log\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0

    written = (tmp_path / ".gitignore").read_text()
    assert "*.log" in written                       # user content preserved
    assert ".dk/packs/*/secrets/" in written.split()  # and the rule backfilled


def test_the_editable_install_metadata_is_covered(tmp_path, monkeypatch):
    """THE LEAK: `init` builds `.dk/.venv` and pip-installs the project editable into it.

    setuptools writes `src/<pkg>.egg-info/` into the working tree. Untracked, it is a
    "pre-existing user change" to the first `dkify implement`, which then refuses to start.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    assert "*.egg-info/" in written


def test_the_claude_loop_lock_is_covered(tmp_path, monkeypatch):
    """Claude Code's `/loop` writes `.claude/scheduled_tasks.lock`; untracked, it fails dkd's
    clean-tree check before every walk."""
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    written = (tmp_path / ".gitignore").read_text().split()
    assert ".claude/scheduled_tasks.lock" in written
