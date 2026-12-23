"""Shared fixtures for the observe tests (report, dashboard, watch, nudge).

A temp dkify project on a feature branch, fake `gh`/`claude`/`codex` binaries on PATH,
and helpers to write task attempts. Nothing here touches the network or the real ~/.dk.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

FEATURE = "001-auth"

TASKS_MD = """\
# Tasks

## Phase 1 — Setup

- [x] T001 Set up the package — `src/app/__init__.py`
- [ ] T002 [needs:T001] Add the token table — `src/app/tokens.py`
- [ ] T003 [needs:T001] Add the refresh endpoint — `src/app/refresh.py`

## Phase 2 — Story

- [ ] T004 [needs:T002,T003] Wire the client — `src/app/client.py`
- [ ] ⏸ T005 (deferred — operator-sign-off) Doppler scope — `ops/doppler.md`
- [ ] T006 [needs:T002] Write tests for tokens — `tests/test_tokens.py`
"""

STAGE_STATUS = """\
# Feature 001-auth — Stage Status (as of 2026-09-28)

**Branch**: 001-auth
**Pipeline state**: in-progress
**Current stage pointer**: Stage 1
**Last updated by**: /dk-stage init

## Stage 1 — Tokens and refresh ⏳

**Exit gate type**: runtime-green
**Task range**: T001-T004,T006

- ✅ T001 — Set up the package
- ⏳ T002 — Add the token table
- ⏳ T003 — Add the refresh endpoint

## Next action

Run `/dk-swarm` for wave 2 (T002, T003).
"""


def git(cwd: Path, *args: str, env: dict | None = None) -> str:
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env, check=True)
    return out.stdout.strip()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.setenv("DKIFY_NO_NOTIFY", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.com")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("DKIFY_NUDGE", raising=False)
    (root / ".dk").mkdir()
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    fdir = root / ".dk" / "specs" / FEATURE
    (fdir / "memory").mkdir(parents=True)
    (fdir / "tasks.md").write_text(TASKS_MD)
    (fdir / "plan.md").write_text("# plan\n")
    (fdir / "stage-status.md").write_text(STAGE_STATUS)
    git(root, "init", "-q", "-b", FEATURE)
    git(root, "config", "maintenance.auto", "false")
    git(root, "config", "gc.auto", "0")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    monkeypatch.chdir(root)
    from dkify import emit

    emit.configure(json_mode=False, project=root)
    return root


def attempt(root: Path, **fields: object) -> dict:
    line = {"schema": "dk.task-attempt.v1", "ts": "2026-09-28T10:00:00+0000", "feature": FEATURE, **fields}
    path = root / ".dk" / "runs" / "tasks.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(line) + "\n")
    return line


def write_bin(bindir: Path, name: str, source: str) -> Path:
    bindir.mkdir(parents=True, exist_ok=True)
    path = bindir / name
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(source))
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.fixture
def bindir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", f"{path}{os.pathsep}{os.environ['PATH']}")
    return path


FAKE_GH = """\
import json, os, sys
scenario = json.load(open(os.environ["FAKE_GH_SCENARIO"]))
state_path = os.environ["FAKE_GH_SCENARIO"] + ".state"
state = json.load(open(state_path)) if os.path.exists(state_path) else {}
argv = sys.argv[1:]
with open(os.environ["FAKE_GH_SCENARIO"] + ".calls", "a") as fh:
    fh.write(json.dumps(argv) + "\\n")
def key():
    # the four keys the watch tests were written against, then "<command> <verb>" for every other gh call
    if argv[:2] == ["pr", "view"]: return "view"
    if argv[:2] == ["pr", "checks"]: return "checks"
    if argv[:2] == ["run", "view"]: return "run"
    if argv[:2] == ["issue", "list"]: return "issues"
    if argv[0] == "api":
        path = [a for a in argv[1:] if not a.startswith("-")][0]
        for k in ("compare", "comments", "reviews", "graphql"):
            if k in path: return k
        return "api " + path
    return " ".join(argv[:2])
k = key()
seq = scenario.get(k)
if seq is None:
    sys.stderr.write("fake gh: no response for %s\\n" % argv); sys.exit(1)
if isinstance(seq, dict):
    # answers by the call's first positional argument (an issue or PR number), "*" for the rest
    arg = next((a for a in argv[2:] if not a.startswith("-")), "")
    resp = seq.get(arg, seq.get("*"))
    if resp is None:
        sys.stderr.write("fake gh: no response for %s %r\\n" % (k, arg)); sys.exit(1)
else:
    i = state.get(k, 0)
    resp = seq[min(i, len(seq) - 1)]
    state[k] = i + 1
    json.dump(state, open(state_path, "w"))
if isinstance(resp, dict) and "__exit__" in resp:
    sys.stdout.write(json.dumps(resp.get("out", ""))); sys.exit(resp["__exit__"])
sys.stdout.write(json.dumps(resp))
"""


@pytest.fixture
def fake_gh(bindir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Returns a function(scenario: dict) -> Path of the calls log."""
    write_bin(bindir, "gh", FAKE_GH)

    def load(scenario: dict) -> Path:
        path = tmp_path / "gh-scenario.json"
        path.write_text(json.dumps(scenario))
        for suffix in (".state", ".calls"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        monkeypatch.setenv("FAKE_GH_SCENARIO", str(path))
        return Path(str(path) + ".calls")

    return load
