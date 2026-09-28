"""The per-user cache of fetched marketplace entries (research R3, FR-026, Clarification Q3).

    <cache>/dkify/plugins/<name>/<sha>/src/            the entry's files at that commit
    <cache>/dkify/plugins/<name>/<sha>/content_hash    the hash recorded when it was built
    <cache>/dkify/plugins/<name>/<sha>.lock            serialises builders of that SHA

`<cache>` is `$DKIFY_CACHE_DIR`, else `$XDG_CACHE_HOME`, else `~/.cache`, on every
platform; a relative value is ignored. It is outside every project, so private source never
enters project history, and one copy per SHA serves every checkout and worktree.

A valid copy is used without taking the lock. Otherwise the builder takes an exclusive lock
on `<sha>.lock`, looks again (another process may have just finished), and only then
discards an invalid copy and builds: under a temporary sibling (`<sha>.tmp-<pid>-<random>`)
that is moved in with `os.replace`, so a killed fetch never leaves a half-populated `<sha>`
a later run would trust. A leftover `*.tmp-*` directory is never read.

Every use re-hashes `src/` with `hashing.content_hash` and compares it with the lock's hash
(or, before there is a lock row, the hash recorded at build time). A build is re-hashed
from disk after writing, so a filesystem that folds case or normalises Unicode
(`README.md` and `readme.md` on macOS) cannot silently merge two files. A copy whose
content differs from the lock is an `IntegrityError`: a commit's content never changes, so
the lock is what is wrong. No `OSError` escapes: it becomes a `SourceError` or
`IntegrityError` that quotes no path. [NOLOG]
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
    for var in (CACHE_ENV, "XDG_CACHE_HOME"):
        value = os.environ.get(var)
        if value and Path(value).is_absolute():
            return Path(value)
    return Path.home() / ".cache"


def plugins_dir() -> Path:
    return root() / "dkify" / "plugins"


def entry_dir(name: str, sha: str) -> Path:
    """`<cache>/dkify/plugins/<name>/<sha>/`. Both are checked against their grammar, so
    neither can climb out of the cache."""
    return plugins_dir() / git.check_name(name) / git.check_sha(sha)


@dataclass(frozen=True)
class Materialised:
    src: Path
    content_hash: str


@contextmanager
def scratch(prefix: str = "fetch") -> Iterator[Path]:
    """A private temporary directory inside the cache, removed on exit. Fetches that are
    not kept (a source's index) happen here, never in the project tree."""
    base = root() / "dkify" / "tmp"
    path = None
    with suppress(OSError):
        base.mkdir(parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(prefix=f"{prefix}-", dir=base))
    if path is None:
        raise git.SourceError("marketplace cache: cannot create a working directory") from None
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def hash_tree(src: Path) -> str | None:
    """`content_hash` of the files under `src`, or None if `src` is missing, unreadable,
    or holds anything but directories and regular files (a copy dkify did not build)."""
    if not src.is_dir():
        return None
    files: list[tuple[str, bytes]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(src):
            here = Path(dirpath)
            if any((here / d).is_symlink() for d in dirnames):
                return None
            for f in filenames:
                path = here / f
                if path.is_symlink() or not path.is_file():
                    return None
                files.append((path.relative_to(src).as_posix(), path.read_bytes()))
        return content_hash(files)
    except (OSError, ValueError):
        return None


def _recorded(target: Path) -> str | None:
    try:
        value = (target / HASH_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return value if CONTENT_HASH.match(value) else None


def _whole(target: Path) -> Materialised | None:
    """The copy at `target` if it re-hashes to the hash recorded when it was built."""
    recorded = _recorded(target)
    if recorded is None or hash_tree(target / SRC) != recorded:
        return None
    return Materialised(target / SRC, recorded)


def cached(name: str, sha: str, expected: str | None = None) -> Materialised | None:
    """The cached copy of `(name, sha)` if it is whole and matches `expected` (when given)."""
    hit = _whole(entry_dir(name, sha))
    if hit is None or (expected is not None and hit.content_hash != expected):
        return None
    return hit


def _mismatch(source: Source, name: str, sha: str, ref: str | None) -> git.IntegrityError:
    return git.IntegrityError(f"{ref or sha[:12]} in {source.label} does not match the content "
                              "hash in .dk/dkify.lock")


@contextmanager
def _locked(target: Path) -> Iterator[None]:
    """An exclusive lock on `<sha>.lock` beside `target`, held for the build."""
    lock_path = target.with_name(f"{target.name}.lock")
    with open(lock_path, "a+b") as handle:
        try:
            import fcntl
        except ImportError:  # Windows
            fcntl = None  # type: ignore[assignment]
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return
        try:
            import msvcrt
        except ImportError:
            yield  # no lock primitive: builds still land atomically
            return
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined]
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]


def _discard(path: Path) -> None:
    """Move `path` aside, then delete it."""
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

    A valid cached copy is used as is: no git call. `expected` is the lock's content hash;
    content that does not match it raises `IntegrityError` and leaves nothing behind
    (FR-022).
    """
    target = entry_dir(name, sha)
    if ref is not None:
        git.check_ref(ref)
    if (hit := _whole(target)) is not None:
        if expected is not None and hit.content_hash != expected:
            raise _mismatch(source, name, sha, ref) from None
        return hit
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with _locked(target):
            return _build(source, name, entry_path, sha, target, expected, ref)
    except OSError:
        pass  # raised below, outside the handler, so the OSError (with paths) is not chained
    raise git.SourceError(f"marketplace cache: could not store entry {name}") from None


def _build(source: Source, name: str, entry_path: str, sha: str, target: Path,
           expected: str | None, ref: str | None) -> Materialised:
    """Under the lock: use a copy another process just finished, or build one."""
    if (hit := _whole(target)) is not None:
        if expected is not None and hit.content_hash != expected:
            raise _mismatch(source, name, sha, ref) from None
        return hit
    _discard(target)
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
            raise git.IntegrityError(f"entry {name} has a path that cannot be stored") from None
        if expected is not None and digest != expected:
            raise _mismatch(source, name, sha, ref) from None
        stored = False
        with suppress(OSError):
            for f in files:
                path = build / SRC / f.relpath
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(f.data)
                if f.executable:
                    path.chmod(0o755)
            stored = True
        # Re-hash what the filesystem kept: case folding or Unicode normalisation can
        # merge two paths into one file without any error.
        if not stored or hash_tree(build / SRC) != digest:
            raise git.IntegrityError(f"entry {name} has a path that cannot be stored") from None
        (build / HASH_FILE).write_text(digest + "\n", encoding="utf-8")
        shutil.rmtree(build / "git")
        os.replace(build, target)
        return Materialised(target / SRC, digest)
    finally:
        shutil.rmtree(build, ignore_errors=True)
