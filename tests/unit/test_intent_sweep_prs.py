"""#989: an intent whose work landed as pull requests, with no feature folder, derives `complete` when every named PR
is merged — but only when the sweep is asked to read them. Off by default, the sweep stays a tree-and-refs reader."""

from __future__ import annotations

import subprocess
from pathlib import Path

from dkify import intent_sweep

INTENT = """---
id: "048"
title: "The log contract fix"
kind: "bugfix"
status: "ready"
owner: "Nick"
created: "2026-11-01"
updated: "2026-11-01"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: the log contract

## Outcome

The fix shipped in #181 and #187.
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def project(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    (root / ".dk" / "intents").mkdir(parents=True)
    (root / ".dk" / "intents" / "048-log-contract.md").write_text(INTENT)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "intent")
    return root


def test_every_named_pr_merged_derives_complete(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.setattr(intent_sweep, "pr_state", lambda p, n: "MERGED")
    [state] = intent_sweep.sweep(root, dry_run=True, github=True).states
    assert state.derived == "complete" and "merged (gh)" in state.evidence[0]


def test_one_unmerged_pr_derives_nothing(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.setattr(intent_sweep, "pr_state", lambda p, n: "MERGED" if n == 181 else "OPEN")
    [state] = intent_sweep.sweep(root, dry_run=True, github=True).states
    assert state.derived == "draft" and "not merged" in state.evidence[0]  # no feature: still a draft


def test_an_unreadable_pr_proves_nothing(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.setattr(intent_sweep, "pr_state", lambda p, n: None)
    [state] = intent_sweep.sweep(root, dry_run=True, github=True).states
    assert state.derived == "draft" and "could not read" in state.evidence[0]


def test_without_the_flag_the_sweep_says_how_to_prove_it(tmp_path: Path, monkeypatch) -> None:
    root = project(tmp_path)
    monkeypatch.setattr(intent_sweep, "pr_state", lambda p, n: "MERGED")
    [state] = intent_sweep.sweep(root, dry_run=True).states
    assert state.derived == "draft" and "pass --github" in state.evidence[0]
