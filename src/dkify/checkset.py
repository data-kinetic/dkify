"""The one definition of "the inputs of a gate run" (feature 006, FR-002/SC-004; `contracts/checkset.md`).

The `[gates]` block of `.dk/config.toml`, both toolchain locks, the pinned interpreter and node, and the dkify tree in
the index. CI's dependency caches and the gate list a run publishes derive from it, and a verdict embeds it as
`checkset` (the platform spec's Verdict entity). One implementation: the hub calls this command instead of owning a
second script (guardrail 3, `NODUP`).

A file absent from the tree contributes the literal `absent`, so adding it later changes the value. An uncommitted edit
under `packages/py/dkify` is not an input: the tree input is the index.
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

from dkify import emit, paths, proc

SCHEMA = "dk.checkset.v1"
LOCK_INPUTS = ("pnpm-lock.yaml", "uv.lock", ".python-version", ".nvmrc")
ABSENT = b"absent"


class ChecksetError(Exception):
    """A required input cannot be read, or the directory is not a git repository."""


def gates_block(text: str) -> str | None:
    """The `[gates]` block, normalised: trailing whitespace stripped, blank and comment lines dropped, comments cut."""
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if line.strip() == "[gates]"), None)
    if start is None:
        return None
    block: list[str] = []
    for line in lines[start + 1:]:
        if re.match(r"^\s*\[", line):
            break  # the next table ends this one
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        block.append(_strip_comment(line.rstrip()))
    return "\n".join(block)


def _strip_comment(line: str) -> str:
    """Drop a `#` comment that is not inside a double-quoted string."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"' and (index == 0 or line[index - 1] != "\\"):
            quoted = not quoted
        elif char == "#" and not quoted:
            return line[:index].rstrip()
    return line


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return ABSENT
    except OSError as exc:
        raise ChecksetError(f"cannot read {path}: {exc.strerror or exc}") from None


def _dkify_tree(project: Path) -> bytes:
    code, out, err, _timed_out = proc.run(
        ["git", "ls-files", "-s", "--", "packages/py/dkify"], cwd=project, timeout=60
    )
    if code:
        said = (err or out).decode(errors="replace").strip().splitlines()
        raise ChecksetError(f"git ls-files failed in {project}: {said[-1] if said else 'no output'}")
    return out


def digest(project: Path) -> dict:
    """The checkset value and, per input, the sha256 it contributed: a stale green traces to the input that moved."""
    inputs: dict[str, str] = {}

    def add(name: str, data: bytes) -> None:
        inputs[name] = hashlib.sha256(data).hexdigest()

    config = _read(project / ".dk" / "config.toml").decode("utf-8", errors="replace")
    block = gates_block(config)
    add("gates", (block if block is not None else ABSENT.decode()).encode())
    for name in LOCK_INPUTS:
        add(name, _read(project / name))
    add("dkify", _dkify_tree(project))

    combined = hashlib.sha256()
    for name, value in inputs.items():
        combined.update(f"{name}\0{value}\0".encode())
    return {"schema": SCHEMA, "checkset": combined.hexdigest(), "inputs": inputs}


def run_checkset(args: argparse.Namespace) -> int:
    """`dkify ci checkset`; the other `ci` verbs (`queue`, feature 022) are answered by `ci_review`."""
    if getattr(args, "action", "checkset") != "checkset":
        from dkify import ci_review

        return ci_review.run(args)
    project = paths.require_project()
    try:
        value = digest(project)
    except ChecksetError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(value, value["checkset"])
    return 0
