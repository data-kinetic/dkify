"""The per-user cache of fetched marketplace entries (research R3, FR-026, Clarification Q3).

    <cache>/dkify/plugins/<name>/<sha>/src/            the entry's files at that commit
    <cache>/dkify/plugins/<name>/<sha>/content_hash    the hash recorded when it was built

`<cache>` is `$DKIFY_CACHE_DIR`, else `$XDG_CACHE_HOME`, else `~/.cache`, on every
platform. It is outside every project, so private source never enters project history, and
one copy per SHA serves every checkout and worktree.

A `<sha>` directory is built beside its final place (`<sha>.tmp-<pid>-<random>`) and moved
in with `os.replace`, so a killed fetch never leaves a half-populated `<sha>` that a later
run would trust. A leftover `*.tmp-*` directory is never read. Every use re-hashes `src/`
with `hashing.content_hash` and compares it with the lock's hash (or, before there is a
lock row, the hash recorded at build time); a mismatch discards the copy and fetches again.
Only a fresh fetch that still does not match is an `IntegrityError`. [NOLOG]
"""
from __future__ import annotations

import os
import secrets
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from dkify.marketplace import git
from dkify.marketplace.hashing import CONTENT_HASH, content_hash
from dkify.marketplace.sources import Source

CACHE_ENV = "DKIFY_CACHE_DIR"
SRC = "src"
HASH_FILE = "content_hash"


def root() -> Path:
    """The cache root (R3). Read on every call, so a test's env var takes effect."""
    if value := os.environ.get(CACHE_ENV):
        return Path(value)
    if value := os.environ.get("XDG_CACHE_HOME"):
        return Path(value)
    return Path.home() / ".cache"


def plugins_dir() -> Path:
    return root() / "dkify" / "plugins"


def entry_dir(name: str, sha: str) -> Path:
    """`<cache>/dkify/plugins/<name>/<sha>/`. `name` and `sha` are validated by the caller
    (an index entry name and a commit ID from git), so neither can climb out."""
    return plugins_dir() / name / sha


@dataclass(frozen=True)
class Materialised:
    src: Path
    content_hash: str


@contextmanager
def scratch(prefix: str = "fetch") -> Iterator[Path]:
    """A private temporary directory inside the cache, removed on exit. Fetches that are
    not kept (a source's index at HEAD) happen here, never in the project tree."""
    base = root() / "dkify" / "tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=f"{prefix}-", dir=base))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def hash_tree(src: Path) -> str | None:
    """`content_hash` of the files under `src`, or None if `src` is missing or holds
    anything but directories and regular files (a copy dkify did not build)."""
    if not src.is_dir():
        return None
    files: list[tuple[str, bytes]] = []
    for dirpath, dirnames, filenames in os.walk(src):
        here = Path(dirpath)
        for d in dirnames:
            if (here / d).is_symlink():
                return None
        for f in filenames:
            path = here / f
            if path.is_symlink() or not path.is_file():
                return None
            files.append((path.relative_to(src).as_posix(), path.read_bytes()))
    return content_hash(files)


def _recorded(target: Path) -> str | None:
    try:
        value = (target / HASH_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return value if CONTENT_HASH.match(value) else None


def cached(name: str, sha: str, expected: str | None = None) -> Materialised | None:
    """The cached copy of `(name, sha)` if it is whole and re-hashes to `expected` (or, with
    no `expected`, to the hash recorded when it was built); else None."""
    target = entry_dir(name, sha)
    recorded = _recorded(target)
    if recorded is None:
        return None
    actual = hash_tree(target / SRC)
    if actual is None or actual != recorded or (expected is not None and actual != expected):
        return None
    return Materialised(target / SRC, actual)


def _discard(path: Path) -> None:
    """Move `path` aside, then delete it: a concurrent reader never sees it half-deleted."""
    if not path.exists():
        return
    aside = path.with_name(f"{path.name}.stale-{os.getpid()}-{secrets.token_hex(4)}")
    with suppress(OSError):
        os.replace(path, aside)
        path = aside
    shutil.rmtree(path, ignore_errors=True)


def materialise(source: Source, name: str, entry_path: str, sha: str, *,
                expected: str | None = None, ref: str | None = None) -> Materialised:
    """The entry `name` (at `entry_path` in the source) at commit `sha`, in the cache.

    A valid cached copy is used as is: no git call. Otherwise the commit is fetched, the
    entry's files are written under a temporary sibling, hashed, and moved into place.
    `expected` is the lock's content hash; a fresh fetch that does not match it raises
    `IntegrityError` and leaves nothing behind (FR-022).
    """
    if hit := cached(name, sha, expected):
        return hit
    target = entry_dir(name, sha)
    target.parent.mkdir(parents=True, exist_ok=True)
    build = target.with_name(f"{sha}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        repo = git.fetch_commit(source, sha, build / "git", ref=ref)
        files = git.read_tree(repo, sha, entry_path, what=f"entry {name}")
        if not files:
            raise git.IntegrityError(
                f"{source.label}: entry {name} has no files at {ref or sha[:12]}") from None
        digest = None
        with suppress(ValueError):  # a non-canonical path (`..`, NUL) from the fetched tree
            digest = content_hash((f.relpath, f.data) for f in files)
        if digest is None:
            raise git.IntegrityError(f"entry {name} has a path that cannot be stored; refused") from None
        if expected is not None and digest != expected:
            raise git.IntegrityError(
                f"{ref or sha[:12]} in {source.label} does not match the content hash in "
                ".dk/dkify.lock") from None
        for f in files:
            path = build / SRC / f.relpath
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f.data)
            if f.executable:
                path.chmod(0o755)
        (build / HASH_FILE).write_text(digest + "\n", encoding="utf-8")
        shutil.rmtree(build / "git")
        _discard(target)
        try:
            os.replace(build, target)
        except OSError:
            # Another process moved its own build in first. Use it if it is whole.
            if hit := cached(name, sha, expected):
                return hit
            raise
        return Materialised(target / SRC, digest)
    finally:
        shutil.rmtree(build, ignore_errors=True)
