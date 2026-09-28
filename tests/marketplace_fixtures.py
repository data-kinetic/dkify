"""Fixture marketplaces as real git repos, for the spec 016 tests (FR-034, research R7).

A nested `.git` cannot be committed inside dkify's repo, so each fixture under
`tests/fixtures/marketplaces/<name>/` is a plain tree plus a `history.yaml` that says how to
replay it into a repo: one commit per step, with `<name>--v<version>` tags on distinct
commits. `marketplace_factory` does the replay once per session (per xdist worker) and hands
tests the repo path, which is what a test project lists in `marketplace.sources` (D-016-03).

    repo = marketplace_factory("public")              # shared; never modify it
    repo = marketplace_factory("public", fresh=True)  # a private copy a test may change
    commit(repo, {"marketplace.yaml": "..."}, "retag", tag="echo--v1.0.0", force=True)

`plugin_cache` points `DKIFY_CACHE_DIR` at a per-test directory, so no test reads or writes
the real per-user cache.

Replay never depends on the machine: git runs with no global or system config, a fixed
identity and fixed dates, and signing off, so a developer's `commit.gpgsign` or hooks
cannot change or break it and the commit IDs are the same on every run. No test here
contacts a network remote. [NOLOG]
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

FIXTURES = Path(__file__).parent / "fixtures" / "marketplaces"
_DATE = "2026-09-28T00:00:00+00:00"


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "dkify fixtures", "GIT_AUTHOR_EMAIL": "fixtures@dkify.invalid",
        "GIT_COMMITTER_NAME": "dkify fixtures", "GIT_COMMITTER_EMAIL": "fixtures@dkify.invalid",
        "GIT_AUTHOR_DATE": _DATE, "GIT_COMMITTER_DATE": _DATE,
        "GIT_TERMINAL_PROMPT": "0",
    })
    return env


def run_git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false",
                           "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                          capture_output=True, text=True, env=_env(), check=False)
    if proc.returncode != 0:
        raise AssertionError(f"fixture git {args[0]} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def commit(repo: Path, files: dict[str, str | bytes | None], message: str, *,
           tag: str | None = None, annotate: bool = False, force: bool = False) -> str:
    """Write `files` (None deletes), commit, optionally tag; return the commit SHA."""
    for rel, content in files.items():
        path = repo / rel
        if content is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "--allow-empty", "-m", message)
    sha = run_git(repo, "rev-parse", "HEAD")
    if tag:
        args = ["tag"] + (["-f"] if force else []) + (["-a", "-m", tag] if annotate else [])
        run_git(repo, *args, tag, sha)
    return sha


def replay(name: str, dest: Path) -> Path:
    """Build `tests/fixtures/marketplaces/<name>` into a git repo at `dest`."""
    src = FIXTURES / name
    history = yaml.safe_load((src / "history.yaml").read_text())
    dest.mkdir(parents=True)
    run_git(dest, "init", "-q", "-b", "main")
    for step in history["steps"]:
        files: dict[str, str | bytes | None] = {rel: (src / rel).read_bytes()
                                                for rel in step.get("files", [])}
        files.update(step.get("write", {}))
        files.update({rel: None for rel in step.get("delete", [])})
        commit(dest, files, step["commit"], tag=step.get("tag"),
               annotate=bool(step.get("annotate")))
    return dest


@pytest.fixture(scope="session")
def marketplace_factory(tmp_path_factory):
    """`make(name, fresh=False) -> Path`: a fixture marketplace as a real git repo."""
    built: dict[str, Path] = {}

    def make(name: str, *, fresh: bool = False) -> Path:
        if name not in built:
            built[name] = replay(name, tmp_path_factory.mktemp(f"mkt-{name}") / name)
        if not fresh:
            return built[name]
        copy = tmp_path_factory.mktemp(f"mkt-{name}-copy") / name
        shutil.copytree(built[name], copy, symlinks=True)
        return copy

    return make


@pytest.fixture
def plugin_cache(tmp_path_factory, monkeypatch) -> Path:
    """A private, empty per-user cache root for one test (research R3)."""
    root = tmp_path_factory.mktemp("dkify-cache")
    monkeypatch.setenv("DKIFY_CACHE_DIR", str(root))
    return root
