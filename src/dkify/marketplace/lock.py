"""`dk.lock.v1`: `.dk/dkify.lock`, the committed pin for every installed marketplace entry.

The lock is intent: what the project asked for. The manifest's `sources` record is what is
on disk, and a difference between the two means a re-render is required (FR-023).

Written like `manifest.json` (`scaffold/manifest.py:_serialize`): JSON, sorted keys, two
spaces, a trailing newline and no timestamp, so rewriting an unchanged lock is a no-op and
every diff is a real change (FR-021). Rewritten only by `plugin add/update/remove`; a
project with no plugins has no lock file at all. [NOLOG] [VERSN] [IDMPT]
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from dkify.marketplace.hashing import CONTENT_HASH
from dkify.marketplace.index import (
    SEMVER,
    InvalidDocument,
    Problem,
    name_problem,
    release_tag,
    unknown_keys,
)

SCHEMA = "dk.lock.v1"
LOCK_REL = ".dk/dkify.lock"

#: A git commit ID: SHA-1, or SHA-256 for a repo in that object format.
SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$(?!\n)")
KINDS = ("plugin",)
TOP_KEYS = frozenset({"schema", "entries"})
ENTRY_KEYS = frozenset({"kind", "source", "ref", "version", "sha", "content_hash"})


@dataclass(frozen=True)
class LockEntry:
    kind: Literal["plugin"]
    source: str
    ref: str
    version: str
    sha: str
    content_hash: str


@dataclass
class Lock:
    entries: dict[str, LockEntry] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA,
                "entries": {name: asdict(e) for name, e in sorted(self.entries.items())}}


def _check_entry(name: object, raw: object, i: int, file: str) -> list[Problem]:
    # Only a name that passed validation is interpolated; any other is shown by position.
    why = name_problem(name)
    at = f"entries.<entry #{i}>" if why else f"entries.{name}"
    out: list[Problem] = []
    if why:
        out.append(Problem(file, at, f"entry name {why}"))
    if not isinstance(raw, dict):
        return out + [Problem(file, at, "must be a mapping")]
    out += unknown_keys(raw, ENTRY_KEYS, at, file)
    out += [Problem(file, f"{at}.{k}", "is required") for k in sorted(ENTRY_KEYS - set(raw))]
    if "kind" in raw and raw["kind"] not in KINDS:
        out.append(Problem(file, f"{at}.kind", "must be plugin"))
    if "source" in raw and not (isinstance(raw["source"], str) and raw["source"].strip()):
        out.append(Problem(file, f"{at}.source", "must be a source location"))
    version = raw.get("version")
    if "version" in raw and not (isinstance(version, str) and SEMVER.match(version)):
        out.append(Problem(file, f"{at}.version", "must be semver MAJOR.MINOR.PATCH[-pre]"))
    elif "ref" in raw and isinstance(name, str) and raw["ref"] != release_tag(name, version or ""):
        out.append(Problem(file, f"{at}.ref", "must be <name>--v<version>"))
    if "sha" in raw and not (isinstance(raw["sha"], str) and SHA.match(raw["sha"])):
        out.append(Problem(file, f"{at}.sha", "must be a full lowercase commit ID"))
    if "content_hash" in raw and not (isinstance(raw["content_hash"], str)
                                      and CONTENT_HASH.match(raw["content_hash"])):
        out.append(Problem(file, f"{at}.content_hash", "must be sha256:<64 hex>"))
    return out


def check_document(doc: object, file: str = LOCK_REL) -> list[Problem]:
    """Every problem with a parsed lock; empty when it is valid."""
    if not isinstance(doc, dict):
        return [Problem(file, "", "must be a JSON object")]
    out = unknown_keys(doc, TOP_KEYS, "", file)
    out += [Problem(file, k, "is required") for k in sorted(TOP_KEYS - set(doc))]
    if "schema" in doc and doc["schema"] != SCHEMA:
        out.append(Problem(file, "schema", f"must be {SCHEMA}"))
    entries = doc.get("entries")
    if "entries" in doc and not isinstance(entries, dict):
        out.append(Problem(file, "entries", "must be an object keyed by entry name"))
    elif isinstance(entries, dict):
        for i, (name, raw) in enumerate(entries.items()):
            out += _check_entry(name, raw, i, file)
    return out


def parse(doc: object, file: str = LOCK_REL) -> Lock:
    problems = check_document(doc, file)
    if problems:
        raise InvalidDocument(problems)
    assert isinstance(doc, dict)
    return Lock({name: LockEntry(**raw) for name, raw in doc["entries"].items()})


def serialize(lock: Lock) -> str:
    return json.dumps(lock.to_dict(), indent=2, sort_keys=True) + "\n"


def lock_path(project_root: Path) -> Path:
    return project_root / LOCK_REL


def load(project_root: Path) -> Lock:
    """The project's lock; empty when there is none. An unreadable lock raises
    `InvalidDocument` (doctor reports it; nothing guesses at a pin)."""
    path = lock_path(project_root)
    if not path.exists():
        return Lock()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise InvalidDocument([Problem(LOCK_REL, "", "cannot be read")]) from None
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        raise InvalidDocument([Problem(LOCK_REL, "", "is not valid JSON")]) from None
    return parse(doc)


def save(project_root: Path, lock: Lock) -> bool:
    """Write the lock if its bytes change; remove it when no entry is left. Returns whether
    the file changed."""
    path = lock_path(project_root)
    if not lock.entries:
        if path.exists():
            path.unlink()
            return True
        return False
    text = serialize(lock)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    # A temp file in the same directory, then `os.replace`: a crash leaves the old lock or
    # the new one, never half of one (the `auth.py` pattern).
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=f"{path.name}.", suffix=".tmp", delete=False) as tmp:
            tmp_name = tmp.name
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name is not None:
            with suppress(OSError):
                os.unlink(tmp_name)
    return True
