"""The content hash of a marketplace entry: the one definition (data-model §10, FR-021).

    H = sha256()
    for relpath in sorted(files):          # POSIX paths relative to the entry, str sort
        H.update(relpath.encode("utf-8") + b"\\x00" + len(data).to_bytes(8, "big") + data)
    content_hash = "sha256:" + H.hexdigest()

The 8-byte length after the NUL is what makes the layout unambiguous (D034). Without it,
files `a` = `X` and `b` = `Y` serialise to the same bytes as the single file `a` =
`X` + `b\\x00Y`, so two different trees would share a hash and a moved tag could pass the
integrity check.

`add`, `update`, the cache re-check and `marketplace validate` all call `content_hash`; none
of them hashes a tree any other way. It takes bytes, never a working-tree checkout, so
`core.autocrlf` cannot change the result.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

PREFIX = "sha256:"
#: The shape of a content hash, as the lock and the manifest record it.
CONTENT_HASH = re.compile(r"^sha256:[0-9a-f]{64}$(?!\n)")


def _relpath_problem(relpath: object) -> str | None:
    """A canonical relpath is one spelling of one file: POSIX, relative, no empty, `.` or
    `..` segment, no NUL (the record separator) and no backslash. Anything else could let
    two spellings of one tree, or a path smuggling a record boundary, hash differently or
    the same when they should not."""
    if not isinstance(relpath, str) or not relpath:
        return "empty"
    if "\x00" in relpath:
        return "contains NUL"
    if "\\" in relpath:
        return "contains a backslash"
    if relpath.startswith("/"):
        return "is absolute"
    if any(part in ("", ".", "..") for part in relpath.split("/")):
        return "has an empty, '.' or '..' segment"
    return None


def content_hash(files: Iterable[tuple[str, bytes]]) -> str:
    """Hash `(relpath, bytes)` pairs. Order-independent; a repeated path is an error.

    `relpath` is the POSIX path relative to the entry's directory. The caller has already
    refused symlinks and submodules (data-model §10), so every pair is a regular file.
    """
    seen: dict[str, bytes] = {}
    for relpath, data in files:
        if why := _relpath_problem(relpath):
            # Position-free and value-free: the path came from a fetched tree. [NOLOG]
            raise ValueError(f"non-canonical path in content hash: {why}")
        if relpath in seen:
            raise ValueError("duplicate path in content hash")  # never the path [NOLOG]
        seen[relpath] = data
    digest = hashlib.sha256()
    for relpath in sorted(seen):
        data = seen[relpath]
        digest.update(relpath.encode("utf-8") + b"\x00" + len(data).to_bytes(8, "big") + data)
    return PREFIX + digest.hexdigest()
