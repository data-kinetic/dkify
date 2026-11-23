"""#975, #976, #986, #988: one identity for an intent and its feature, and an allocator that sees every worktree.

- a feature created from a brief carries the brief's number when that number is free;
- a branch that merely *contains* a number (`docs/062-log-contract`) does not hold it;
- a sibling worktree's uncommitted intent still owns its number.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

INTENT = '---\nid: "062"\ntitle: Log contract\nkind: "feature"\n---\n\n# Intent: the log contract\n'


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def project(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    (root / ".dk" / "specs").mkdir(parents=True)
    (root / ".dk" / "intents").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "--allow-empty", "-m", "base")
    return root


def test_a_feature_created_from_a_brief_carries_the_briefs_number(tmp_path: Path, monkeypatch) -> None:
    from dkify import features

    root = project(tmp_path)
    brief = root / ".dk" / "intents" / "062-log-contract.md"
    brief.write_text(INTENT)
    monkeypatch.setattr(features, "check_brief", lambda path: None)  # the shape gate is #intent's, tested there
    assert features.brief_number(brief) == 62
    out = features.create(root, "log-contract", branch=False, brief=brief)
    assert out["feature"] == "062-log-contract"


def test_a_briefs_number_already_used_by_a_feature_falls_through(tmp_path: Path, monkeypatch) -> None:
    from dkify import features

    root = project(tmp_path)
    (root / ".dk" / "specs" / "062-other-work").mkdir()
    brief = root / ".dk" / "intents" / "062-log-contract.md"
    brief.write_text(INTENT)
    monkeypatch.setattr(features, "check_brief", lambda path: None)
    out = features.create(root, "log-contract", branch=False, brief=brief)
    assert out["feature"].startswith("063-")


def test_a_branch_that_only_contains_a_number_does_not_hold_it(tmp_path: Path) -> None:
    """#986: `docs/062-log-contract` merged long ago, and `feature rename 062` was refused because of its name."""
    from dkify import features

    root = project(tmp_path)
    git(root, "switch", "-q", "-c", "docs/062-log-contract")
    git(root, "switch", "-q", "main")
    git(root, "switch", "-q", "-c", "063-a-real-feature")
    taken = features.taken_numbers(root)
    assert 63 in taken and 62 not in taken


def test_a_sibling_worktrees_untracked_intent_holds_its_number(tmp_path: Path) -> None:
    """#976: `intent create` allocated 025 while another worktree held an uncommitted 025."""
    from dkify import intent

    root = project(tmp_path)
    (root / ".dk" / "intents" / "024-earlier.md").write_text(INTENT.replace('"062"', '"024"'))
    sibling = tmp_path / "sibling"
    git(root, "worktree", "add", "-q", str(sibling), "-b", "other")
    (sibling / ".dk" / "intents").mkdir(parents=True, exist_ok=True)
    (sibling / ".dk" / "intents" / "025-pr-review-contract.md").write_text(INTENT.replace('"062"', '"025"'))
    assert intent.next_number(root) == 26
