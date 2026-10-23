"""825 T004: the swarm guidance says prepare never touches the user's tree, and no shipped command body
tells the reader that dkify stashes their work. A sentence that says dkify stashes something is a claim;
a sentence that negates the stash ("never stashes", "do not automatically stash") is not."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify.render import split_frontmatter

COMMANDS = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "commands"
BODIES = sorted(COMMANDS.glob("*.md"))
SWARM = COMMANDS / "dk-swarm.md"

STASH = re.compile(r"\bstash", re.I)
NEGATED = re.compile(r"\b(?:not|never|nothing|without|no)\b(?:\s+\S+){0,2}\s+stash", re.I)


def stash_claims(text: str) -> list[str]:
    """Sentences that mention a stash without a negation in front of it."""
    sentences = re.split(r"(?<=[.;])\s+|\n", text)
    return [s.strip() for s in sentences if STASH.search(s) and not NEGATED.search(s)]


def _ids(paths):
    return [p.stem for p in paths]


def test_swarm_states_it_never_touches_the_tree():
    body = split_frontmatter(SWARM.read_text(encoding="utf-8"))[1]
    assert "prepare never touches your tree" in body
    assert "lanes start from HEAD" in body
    assert "uncommitted work dkify left alone" in body
    assert "the full gates need a clean tree" in body
    assert stash_claims(body) == []


@pytest.mark.parametrize("path", BODIES, ids=_ids(BODIES))
def test_no_shipped_body_says_dkify_stashes_the_users_work(path):
    claims = stash_claims(path.read_text(encoding="utf-8"))
    assert not claims, f"{path.name} claims dkify stashes work: {claims}"


def test_planted_body_that_still_says_it_stashes_fails_the_helper(tmp_path):
    planted = tmp_path / "dk-swarm.md"
    planted.write_text(
        "1. **Prepare.** Other uncommitted work it stashes (never commits it), then it creates one worktree.\n"
        "5. **Merge.** Removes merged worktrees, and restores the stash.\n",
        encoding="utf-8",
    )
    claims = stash_claims(planted.read_text(encoding="utf-8"))
    assert len(claims) == 2, claims


def test_helper_accepts_negated_mentions():
    assert stash_claims("Prepare never stashes your work.") == []
    assert stash_claims("Do not automatically stash, switch branches or commit.") == []
    assert stash_claims("It refuses (exit 2, nothing created).") == []
