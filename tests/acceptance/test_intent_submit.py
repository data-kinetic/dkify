"""`dkify intent submit`: one commit, or none.

`submit` is the only verb that writes history, so the failure case is asserted as hard as the success: an intent that
fails `check` must leave the log exactly as it was.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PASSING = '''---
id: "001"
title: "A small thing gets done"
kind: "feature"
status: "draft"
owner: "Test"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: a small thing gets done

## Outcome

It is done.

## Users and situation

Someone wants it.

## Current state (verified)

- nothing exists yet (`ls`)

## Workstreams

### W1. Do it (P1)

- **Problem:** it is not done
- **Do:** do it
- **Don't:** nothing
- **Done when:** `dkify intent check 001` exits 0
- **Risk:** low

## Constraints

- none

## Out of scope

- nothing

## Known answers

- the answer

## Decisions only a person makes

| Decision | Who | When |

## Verification

- `dkify intent check 001` exits 0

## Open questions

1. Which one first? Default: the first.
'''


@pytest.fixture
def repo(tmp_path):
    (tmp_path / ".dk" / "intents").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (tmp_path / ".dk" / "intents" / "001-small.md").write_text(PASSING)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    # a runner has no global identity; the repository must carry one for `submit`'s commit to be possible at all
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-qm", "base"],
                   cwd=tmp_path, check=True, capture_output=True)
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home")}

    def run(*argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=tmp_path, env=env, capture_output=True,
                              text=True, timeout=120)

    def log() -> list[str]:
        return subprocess.run(["git", "log", "--format=%s"], cwd=tmp_path, capture_output=True, text=True,
                              check=True).stdout.splitlines()

    return tmp_path, run, log


def test_a_passing_intent_is_made_ready_in_exactly_one_commit(repo):
    root, run, log = repo
    done = run("intent", "submit", "001")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "/dk-auto" in done.stdout
    assert len(log()) == 2 and log()[0].startswith("docs(001-small)")
    assert 'status: "ready"' in (root / ".dk" / "intents" / "001-small.md").read_text()


def test_a_failing_intent_commits_nothing(repo):
    root, run, log = repo
    path = root / ".dk" / "intents" / "001-small.md"
    path.write_text(path.read_text().replace('appetite: "one PR"', 'appetite: "an afternoon"'))
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-qam", "draft"],
                   cwd=root, check=True, capture_output=True)
    before = log()
    done = run("intent", "submit", "001")
    assert done.returncode == 1
    assert "intent.appetite" in (done.stdout + done.stderr)
    assert log() == before, "a refused submit leaves the log alone"
    assert 'status: "draft"' in path.read_text()


def test_submit_outside_the_project_refuses(repo, tmp_path_factory):
    """#971: a target that resolves outside the project is not an intent this checkout may commit."""
    root, run, log = repo
    outside = tmp_path_factory.mktemp("outside-intent")
    target = outside / "001-outside.md"
    target.write_text(PASSING)
    before = log()
    done = run("intent", "submit", str(target))
    assert done.returncode == 2, done.stdout + done.stderr
    assert "resolves outside the project" in done.stdout + done.stderr
    assert log() == before, "a refused submit leaves the log alone"


def test_submit_outside_a_repository_refuses(tmp_path_factory):
    plain = tmp_path_factory.mktemp("outside-git")  # outside every repository, unlike a directory inside one
    (plain / ".dk" / "intents").mkdir(parents=True)
    (plain / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (plain / ".dk" / "intents" / "001-small.md").write_text(PASSING)
    done = subprocess.run([sys.executable, "-m", "dkify", "intent", "submit", "001"], cwd=plain,
                          env={**os.environ, "DKIFY_HOME": str(plain / "home")}, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 2 and "not a git repository" in done.stdout


def test_without_a_git_identity_nothing_is_committed(tmp_path):
    """A CI runner has no user.name: the refusal must be a sentence, not `fatal: empty ident name`."""
    (tmp_path / ".dk" / "intents").mkdir(parents=True)
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (tmp_path / ".dk" / "intents" / "001-small.md").write_text(PASSING)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-qm", "base"],
                   cwd=tmp_path, check=True, capture_output=True)
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_AUTHOR_NAME": "", "GIT_AUTHOR_EMAIL": "",
           "GIT_COMMITTER_NAME": "", "GIT_COMMITTER_EMAIL": ""}
    done = subprocess.run([sys.executable, "-m", "dkify", "intent", "submit", "001"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=120)
    log = subprocess.run(["git", "log", "--format=%s"], cwd=tmp_path, capture_output=True, text=True).stdout.splitlines()

    assert done.returncode == 2, done.stdout + done.stderr
    assert "git has no user.name/user.email" in done.stdout + done.stderr
    assert len(log) == 1, "nothing may be committed"
    assert 'status: "draft"' in (tmp_path / ".dk" / "intents" / "001-small.md").read_text()


def test_a_failing_commit_leaves_the_intent_draft(repo):
    """A hook that rejects the commit must not leave `status: ready` behind with the change staged."""
    root, run, log = repo
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    done = run("intent", "submit", "001")

    assert done.returncode == 2, done.stdout + done.stderr
    assert len(log()) == 1, "the commit must not land"
    assert 'status: "draft"' in (root / ".dk" / "intents" / "001-small.md").read_text()
    assert "001-small" not in subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root,
                                             capture_output=True, text=True).stdout


def test_a_relative_target_path_is_accepted(repo):
    """`submit .dk/intents/001-small.md` is the same intent as `submit 001`; a relative target raised before #893."""
    root, run, log = repo

    done = run("intent", "submit", ".dk/intents/001-small.md")

    assert done.returncode == 0, done.stdout + done.stderr
    assert len(log()) == 2 and log()[0].startswith("docs(001-small)")
    assert 'status: "ready"' in (root / ".dk" / "intents" / "001-small.md").read_text()
