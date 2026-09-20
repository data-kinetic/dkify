"""011 Phase 1 — `.dk/memory/attribution.md` becomes readable. [NOLOG]

The file promises "edit freely — changes take effect immediately; no regeneration needed".
It was parsed by nothing, so the promise was false and the identity it documents lived in
seventeen literals across eight modules. These tests are the promise, stated as assertions.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify import attribution
from dkify.attribution import (
    DEFAULT_IDENTITY, DEFAULT_TRAILER, banned_phrases, identity, load, trailer,
)

REPO = Path(__file__).resolve().parents[1]

RULE = """\
# Attribution

## TL;DR

- **Author identity** — `Acme Bot <bot@acme.test>`
- **Trailer block** — exactly these three lines at the bottom, nothing else:

  ```
  Ride the ticket. Buy the take.

  Co-Authored-By: Acme <bot@acme.test>
  ```

## Rules

### 3. Banned phrases

- `Co-Authored-By: Claude ...`
- `Written by <any agent>`
"""


def write(root: Path, text: str) -> Path:
    d = root / ".dk" / "memory"
    d.mkdir(parents=True, exist_ok=True)
    (d / "attribution.md").write_text(text)
    return root


# ---------- T204: the file is load-bearing ----------


def test_editing_the_file_changes_identity_with_no_regeneration(tmp_path):
    """US-1. No `upgrade`, no scaffold step, no cache — just the next call."""
    write(tmp_path, RULE)
    assert identity(tmp_path) == "Acme Bot <bot@acme.test>"
    assert trailer(tmp_path) == "Ride the ticket. Buy the take.\n\nCo-Authored-By: Acme <bot@acme.test>"

    write(tmp_path, RULE.replace("Acme Bot <bot@acme.test>", "Other <other@acme.test>"))
    assert identity(tmp_path) == "Other <other@acme.test>", "the second read was cached"


# ---------- T203: absent and malformed are different ----------


def test_an_absent_file_is_silently_the_default(tmp_path):
    a = load(tmp_path)
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.source == "default" and a.error is None, "absent is normal, not a finding"


@pytest.mark.parametrize(
    "text,missing",
    [("# Attribution\n\nnothing useful here\n", "Author identity"),
     ("# Attribution\n\n- **Author identity** — `X <x@y>`\n", "trailer")],
)
def test_a_malformed_file_falls_back_AND_reports(tmp_path, text, missing):
    """FR-208. The fallback is the same; the silence is what changes.

    A rule nobody can read failing quietly is how the original defect happened, so the
    parse error travels with the answer instead of being swallowed.
    """
    write(tmp_path, text)
    a = load(tmp_path)
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.error and missing.split()[-1].lower() in a.error.lower()
    assert "attribution.md" in a.error, "the finding must name the file"


def test_an_unreadable_file_is_not_a_crash(tmp_path):
    d = tmp_path / ".dk" / "memory"
    d.mkdir(parents=True)
    (d / "attribution.md").write_bytes(b"\xff\xfe\x00 not utf-8")
    assert load(tmp_path).identity == DEFAULT_IDENTITY


# ---------- T202: the default reproduces what it replaces ----------


def test_the_packaged_default_matches_the_literals_it_replaces():
    """Byte-for-byte, checked against the source that still carries them.

    Phase 2 deletes these literals. Until then this is a real cross-check rather than the
    default agreeing with itself: if the default drifts, every project without an
    `attribution.md` silently re-attributes on upgrade.
    """
    implement = (REPO / "src" / "dkify" / "pipeline" / "implement.py").read_text()
    local = (REPO / "src" / "dkify" / "mesh" / "backends" / "local.py").read_text()

    assert f'COMMIT_AUTHOR = "{DEFAULT_IDENTITY}"' in implement
    assert DEFAULT_TRAILER.replace("\n", "\\n") in local


def test_this_repos_own_file_parses_to_the_default():
    """dkify's `.dk/memory/attribution.md` says exactly what the default says.

    If it did not, this repo would be the first place the feature changed behaviour —
    which is not what "make the file true" is supposed to mean.
    """
    a = load(REPO)
    assert a.source.endswith("attribution.md")
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.error is None


# ---------- the ban must match what is really written ----------


def test_the_ban_catches_the_case_github_actually_writes():
    """V4, and the reason `banned_phrases()` returns patterns rather than strings.

    `attribution.md` bans `Co-Authored-By: Claude …`. GitHub writes `Co-authored-by:` when
    it synthesises a co-author during a squash merge, which is the string that actually
    reaches `main` — verified on commit 1a46420, where a case-sensitive grep for the
    banned form returns zero while the line is plainly there.
    """
    landed = "Co-authored-by: Claude <noreply@anthropic.com>"
    assert not re.search(re.escape("Co-Authored-By: Claude"), landed), "premise changed"
    assert any(p.search(landed) for p in banned_phrases(REPO))


@pytest.mark.parametrize(
    "line",
    ["Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>",
     "co-authored-by: gpt-4 <x@y>",
     "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
     "Written by some agent"],
)
def test_real_banned_lines_are_caught(line):
    assert any(p.search(line) for p in banned_phrases(REPO)), line


@pytest.mark.parametrize(
    "line",
    ["Co-Authored-By: Dkify <dkify@datakinetic.com>",
     "Buy the ticket. Take the ride.",
     "fix(fleet): a squash-merged branch is a merged branch",
     "This commit was authored carefully."],
)
def test_legitimate_lines_are_not_caught(line):
    """A ban that also eats the required trailer would be worse than no ban."""
    assert not any(p.search(line) for p in banned_phrases(REPO)), line


def test_a_placeholder_does_not_leak_into_a_wildcard(tmp_path):
    """`.` and `(` inside a banned phrase are literals, not regex metacharacters."""
    write(tmp_path, RULE.replace("`Written by <any agent>`", "`exactly.this(thing)`"))
    pats = banned_phrases(tmp_path)
    assert any(p.search("exactly.this(thing)") for p in pats)
    assert not any(p.search("exactlyXthis thing") for p in pats)
