"""`.dk/dkify.lock` (dk.lock.v1): what the project pins. The lock is INTENT; the per-owner
rendered-from record in `.dk/.sync.json` ("owners") is what is on disk.

- Serialised as `json.dumps(obj, indent=2, sort_keys=True) + "\\n"`; no timestamps.
- One writer (`serialize`/`write`), which refuses a lock it cannot understand: a newer
  schema or an invalid row is never rewritten (3.0's `pack add` once rewrote a newer
  manifest as an older one and lost every row).
- The last removal DELETES the file; `init` never creates it.
- Written only by `plugin add|update|remove` and `harness add|update|eject`, always last.
"""

from __future__ import annotations

import json
from pathlib import Path

from dkify.validate import CONTENT_HASH, SEMVER, SHA, name_problem

LOCK_REL = ".dk/dkify.lock"
SCHEMA = "dk.lock.v1"
KINDS = ("harness", "plugin")
ROW_KEYS = frozenset({"content_hash", "kind", "ref", "sha", "source", "version"})


class LockError(ValueError):
    """The lock is unreadable, invalid or from a newer dkify; nothing guesses at a pin."""


def check(doc: object) -> list[str]:
    if not isinstance(doc, dict):
        return ["must be a JSON object"]
    schema = doc.get("schema")
    if isinstance(schema, str) and schema.startswith("dk.lock.v") and schema != SCHEMA:
        return [f"is {schema}, newer than this dkify understands ({SCHEMA}); upgrade dkify"]
    problems = []
    if set(doc) - {"schema", "entries"}:
        problems.append("has unknown top-level keys")
    if schema != SCHEMA:
        problems.append(f"schema must be {SCHEMA}")
    entries = doc.get("entries")
    if not isinstance(entries, dict):
        return problems + ["entries must be an object"]
    for i, (name, row) in enumerate(entries.items()):
        label = name if name_problem(name) is None else f"<entry #{i}>"
        if name_problem(name):
            problems.append(f"entries: {label}: name must be a slug and not dk/dk-*")
        if not isinstance(row, dict):
            problems.append(f"entries.{label}: must be an object")
            continue
        if set(row) != ROW_KEYS:
            problems.append(f"entries.{label}: must have exactly {', '.join(sorted(ROW_KEYS))}")
        if row.get("kind") not in KINDS:
            problems.append(f"entries.{label}.kind: must be harness or plugin")
        if not (isinstance(row.get("version"), str) and SEMVER.match(row["version"])):
            problems.append(f"entries.{label}.version: must be semver")
        if not (isinstance(row.get("sha"), str) and SHA.match(row["sha"])):
            problems.append(f"entries.{label}.sha: must be a full commit ID")
        if not (isinstance(row.get("content_hash"), str) and CONTENT_HASH.match(row["content_hash"])):
            problems.append(f"entries.{label}.content_hash: must be sha256:<64 hex>")
        if not (isinstance(row.get("source"), str) and row["source"].strip()):
            problems.append(f"entries.{label}.source: must be a configured source")
        if isinstance(row.get("version"), str) and row.get("ref") != f"{name}--v{row['version']}":
            problems.append(f"entries.{label}.ref: must be <name>--v<version>")
    return problems


def load(project: Path) -> dict[str, dict]:
    """The locked entries (empty when there is no lock). Raises LockError."""
    path = project / LOCK_REL
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        raise LockError(f"{LOCK_REL} is not valid JSON") from None
    if problems := check(doc):
        raise LockError(f"{LOCK_REL} " + "; ".join(problems))
    return {name: dict(row) for name, row in doc["entries"].items()}


def serialize(entries: dict[str, dict]) -> str:
    doc = {"schema": SCHEMA, "entries": entries}
    if problems := check(doc):
        raise LockError("refusing to write an invalid lock: " + "; ".join(problems))
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def write(project: Path, entries: dict[str, dict], tx=None) -> None:
    """Write through `tx` (a scaffold.Transaction) when given, else temp + os.replace.
    An empty lock deletes the file."""
    load(project)  # the one writer never overwrites a lock it cannot read
    if not entries:
        if tx is not None:
            tx.delete(LOCK_REL)
        else:
            (project / LOCK_REL).unlink(missing_ok=True)
        return
    text = serialize(entries)
    if tx is not None:
        tx.write(LOCK_REL, text)
        return
    path = project / LOCK_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def row(kind: str, source: str, name: str, version: str, sha: str, content_hash: str) -> dict:
    return {"content_hash": content_hash, "kind": kind, "ref": f"{name}--v{version}", "sha": sha,
            "source": source, "version": version}


# ----------------------------------------------------------------------------- rendered-from


def owners_record(project: Path) -> dict[str, dict]:
    """The per-owner rendered-from record `dkify sync` last wrote (`.sync.json` "owners")."""
    try:
        return json.loads((project / ".dk" / ".sync.json").read_text()).get("owners", {}) or {}
    except (OSError, ValueError):
        return {}


def state(name: str, locked: dict, owners: dict[str, dict]) -> str:
    """`ok` or `re-render required` for one lock row against the rendered-from record."""
    rec = owners.get(f"{locked['kind']}:{name}")
    if rec is None or rec.get("sha") != locked["sha"] or rec.get("content_hash") != locked["content_hash"]:
        return "re-render required"
    return "ok"
