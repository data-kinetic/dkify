"""dkify's own repo is a dkify project, and what it commits is what its own scaffold renders
(DKOSPLAT-97).

`dkify sync` owns a block in AGENTS.md, .env.example and .gitignore. Those files are committed
whatever `commit_renders` says, so a stale block makes every clone dirty after its first sync, and
the rewrite rides into whatever is committed next. On 5f46d03d a clean checkout's sync rewrote
AGENTS.md and .env.example (neither had its block), and nothing said so: `dkify check` skips its
sync leg while `commit_renders = false`, and CI never ran the scaffold on this tree. These tests
run it on a copy; the planted cases are the state this repo was in, so the check is shown to fail.
"""

from __future__ import annotations

import difflib
import shutil
from pathlib import Path

import pytest

from conftest import REPO, git

BLOCKS = {
    "AGENTS.md": ("<!-- dk:generated:start -->", "<!-- dk:generated:end -->"),
    ".env.example": ("# dk:generated:start", "# dk:generated:end"),
    ".gitignore": ("# dk:generated:start", "# dk:generated:end"),
}


def tracked() -> list[str]:
    return [rel for rel in git(REPO, "ls-files", "-z").split("\0") if rel and (REPO / rel).is_file()]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """This repo's tracked files as they are on disk (an uncommitted fix counts), in a fresh git repo."""
    root = tmp_path / "dkify"
    for rel in tracked():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, root / rel)
    git(root, "init", "-q", "-b", "main")
    return root


def drifted(dk, root: Path) -> dict[str, tuple[bytes, bytes]]:
    """Every file `dkify sync` rewrote, removed or left unignored: rel -> (committed, rendered)."""
    before = {rel: (root / rel).read_bytes() for rel in tracked()}
    dk.ok("sync", cwd=root)
    unignored = [rel for rel in git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0") if rel]
    changed = {}
    for rel in sorted({*before, *unignored}):
        path = root / rel
        after = path.read_bytes() if path.is_file() else b""
        if not path.is_file() or after != before.get(rel):
            changed[rel] = (before.get(rel, b""), after)
    return changed


def drift(dk, root: Path) -> list[str]:
    """What `git status` would list after `dkify sync`: a tracked file it rewrote or removed, or a
    new file it left unignored."""
    return sorted(drifted(dk, root))


def test_dkifys_own_tree_is_what_its_scaffold_renders(dk, checkout):
    changed = drifted(dk, checkout)
    detail = "\n".join(
        "".join(difflib.unified_diff(was.decode("utf-8", "replace").splitlines(True),
                                     now.decode("utf-8", "replace").splitlines(True),
                                     f"committed/{rel}", f"rendered/{rel}"))
        for rel, (was, now) in changed.items())
    assert not changed, (
        f"`dkify sync` on a clean checkout of this repo changes {', '.join(sorted(changed))}. Run this checkout's "
        "dkify (`uv run dkify sync`) and commit those files with the change that moved the render."
        f"\n{detail}")


@pytest.mark.parametrize("rel", sorted(BLOCKS))
def test_a_file_without_its_dkify_block_is_drift(dk, checkout, rel):  # planted violation
    start, end = BLOCKS[rel]
    text = (checkout / rel).read_text()
    assert start in text and end in text, f"{rel} is committed without its dkify block"
    (checkout / rel).write_text(text.split(start, 1)[0] + text.split(end, 1)[1])
    assert drift(dk, checkout) == [rel]
