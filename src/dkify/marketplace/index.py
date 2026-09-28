"""`dk.marketplace.v1`: the index at the root of a marketplace repo (`marketplace.yaml`).

dkify reads it and never writes it. The constants below are the one statement of the shape:
`check_document` enforces them with messages that name the key, and
`dkify.schemas.marketplace_schema()` projects the same constants to
`schemas/dk.marketplace.v1.json`, so the two cannot drift (the pattern of
`app_harness/validate.py`). `jsonschema` is dev-only (D004), so validation here is
hand-rolled.

Visibility belongs to the source, never to an entry (FR-002): an entry carrying
`visibility` or `scope` is refused by name. `scope` is allowed only on a private source
(FR-003). Entry names follow the harness name grammar (amendment A001: no `--`, no trailing
`-`), which keeps the release tag `<name>--v<version>` unambiguous, and `dk`/`dk-*` are
core's (FR-006). Core verbs and collisions are refused later, when the owner registers
(DEP-3). [NOLOG] [VERSN]
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet

from dkify.app_harness.validate import NAME

SCHEMA = "dk.marketplace.v1"
INDEX_FILE = "marketplace.yaml"

_END = r"$(?!\n)"
#: Strict semver: MAJOR.MINOR.PATCH with an optional `-prerelease` (research R6), whose
#: identifiers are dot-separated and non-empty as semver.org states (`1.0.0-a..b` is not).
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
                    r"(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?" + _END)
SCOPE = re.compile(r"^customer:[a-z][a-z0-9]*(-[a-z0-9]+)*" + _END)

VISIBILITIES = ("private", "public")
KINDS = ("harness", "plugin")
TOP_KEYS = frozenset({"schema", "name", "visibility", "scope", "description", "entries"})
REQUIRED = frozenset({"schema", "name", "visibility", "entries"})
ENTRY_KEYS = frozenset({"name", "kind", "path", "version", "requires", "description"})
ENTRY_REQUIRED = ENTRY_KEYS
REQUIRES_KEYS = frozenset({"dkify"})


@dataclass(frozen=True)
class Problem:
    """One thing wrong with a document: where, and what. Never the offending value."""

    file: str
    key: str
    message: str

    def __str__(self) -> str:
        return f"{self.file}: {self.key}: {self.message}" if self.key else f"{self.file}: {self.message}"


class InvalidDocument(ValueError):
    """A marketplace document failed validation; `problems` lists every finding."""

    def __init__(self, problems: list[Problem]):
        self.problems = list(problems)
        super().__init__("; ".join(str(p) for p in self.problems))


def reserved_name(name: str) -> bool:
    """`dk` and `dk-*` belong to core (FR-006)."""
    return name == "dk" or name.startswith("dk-")


def is_secret(value: str) -> bool:
    """Whether the ledger's `redact()` would change `value`: the one credential test every
    marketplace format uses (FR-007). [NOLOG]"""
    from dkify.ledger.store import redact

    return redact(value) != value


def name_problem(name: object) -> str | None:
    """Why `name` cannot be an entry or plugin name, or None.

    A credential-shaped name is refused even when it fits the slug grammar (a lowercase
    `xoxb-…` token does), so no message ever interpolates it: callers show a refused name
    by position only. [NOLOG]
    """
    if not isinstance(name, str) or not NAME.match(name) or is_secret(name):
        return "must be a lowercase slug: letters, digits and single dashes, starting with a letter"
    if reserved_name(name):
        return "is reserved for core (dk, dk-*)"
    return None


def relative_path_problem(value: object) -> str | None:
    """A path inside the entry or repo: relative POSIX, no `..`, not empty (data-model §3)."""
    if not isinstance(value, str) or not value.strip():
        return "must be a non-empty relative path"
    if "\\" in value:
        return "must use '/' separators"
    path = PurePosixPath(value)
    if path.is_absolute():
        return "must be relative, not absolute"
    if ".." in path.parts:
        return "must not contain '..'"
    if all(part in ("", ".") for part in value.split("/")):
        return "must name a directory or file, not the root"
    return None


def specifier_problem(value: object) -> str | None:
    """`requires.dkify` must parse as a PEP 440 specifier set."""
    if not isinstance(value, str) or not value.strip():
        return "must be a version range, e.g. '>=3.2,<4'"
    try:
        SpecifierSet(value)
    except InvalidSpecifier:
        return "is not a valid version range (PEP 440 specifier set)"
    return None


@dataclass(frozen=True)
class EntryRequires:
    dkify: str


@dataclass(frozen=True)
class Entry:
    name: str
    kind: Literal["harness", "plugin"]
    path: str
    version: str
    requires: EntryRequires
    description: str

    @property
    def tag(self) -> str:
        """The release tag for this entry's current version (FR-004)."""
        return release_tag(self.name, self.version)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "path": self.path, "version": self.version,
                "requires": {"dkify": self.requires.dkify}, "description": self.description}


@dataclass(frozen=True)
class MarketplaceIndex:
    name: str
    visibility: Literal["private", "public"]
    entries: tuple[Entry, ...] = ()
    scope: str | None = None
    description: str | None = None

    def entry(self, name: str) -> Entry | None:
        return next((e for e in self.entries if e.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"schema": SCHEMA, "name": self.name, "visibility": self.visibility}
        if self.scope is not None:
            out["scope"] = self.scope
        if self.description is not None:
            out["description"] = self.description
        out["entries"] = [e.to_dict() for e in self.entries]
        return out


def release_tag(name: str, version: str) -> str:
    return f"{name}--v{version}"


def unknown_keys(raw: dict, allowed: frozenset[str], at: str, file: str) -> list[Problem]:
    """A problem per key not in `allowed`, labelled by position (`<key #i>`), never by the
    key itself: an unknown key is unvalidated text and may be a pasted credential. [NOLOG]
    A near miss of an allowed key is named, since that names only a known key."""
    import difflib

    out = []
    for i, key in enumerate(raw):
        if key in allowed:
            continue
        close = difflib.get_close_matches(key, sorted(allowed), n=1) if isinstance(key, str) else []
        label = f"{at}.<key #{i}>" if at else f"<key #{i}>"
        out.append(Problem(file, label, "is not a known key"
                           + (f"; did you mean {close[0]}?" if close else "")))
    return out


def _check_entry(raw: object, at: str, file: str) -> list[Problem]:
    if not isinstance(raw, dict):
        return [Problem(file, at, "must be a mapping")]
    out: list[Problem] = []
    for key in ("visibility", "scope"):
        if key in raw:
            out.append(Problem(file, f"{at}.{key}",
                               f"{key} belongs to the source, not the entry (FR-002)"))
    out += unknown_keys(raw, ENTRY_KEYS | {"visibility", "scope"}, at, file)
    for key in sorted(ENTRY_REQUIRED - set(raw)):
        out.append(Problem(file, f"{at}.{key}", "is required"))
    if "name" in raw and (why := name_problem(raw["name"])):
        out.append(Problem(file, f"{at}.name", why))
    if "kind" in raw and raw["kind"] not in KINDS:
        out.append(Problem(file, f"{at}.kind", f"must be one of {', '.join(KINDS)}"))
    if "path" in raw and (why := relative_path_problem(raw["path"])):
        out.append(Problem(file, f"{at}.path", why))
    if "version" in raw and not (isinstance(raw["version"], str) and SEMVER.match(raw["version"])):
        out.append(Problem(file, f"{at}.version", "must be semver MAJOR.MINOR.PATCH[-pre]"))
    if "description" in raw and not (isinstance(raw["description"], str) and raw["description"].strip()):
        out.append(Problem(file, f"{at}.description", "must be a non-empty string"))
    if "requires" in raw:
        req = raw["requires"]
        if not isinstance(req, dict):
            out.append(Problem(file, f"{at}.requires", "must be a mapping with dkify"))
        else:
            out += unknown_keys(req, REQUIRES_KEYS, f"{at}.requires", file)
            if "dkify" not in req:
                out.append(Problem(file, f"{at}.requires.dkify", "is required"))
            elif why := specifier_problem(req["dkify"]):
                out.append(Problem(file, f"{at}.requires.dkify", why))
    return out


def check_document(doc: object, file: str = INDEX_FILE) -> list[Problem]:
    """Every problem with a parsed `marketplace.yaml`; empty when it is valid."""
    if not isinstance(doc, dict):
        return [Problem(file, "", "must be a mapping")]
    out: list[Problem] = unknown_keys(doc, TOP_KEYS, "", file)
    for key in sorted(REQUIRED - set(doc)):
        out.append(Problem(file, key, "is required"))
    if "schema" in doc and doc["schema"] != SCHEMA:
        out.append(Problem(file, "schema", f"must be {SCHEMA}"))
    if "name" in doc and not (isinstance(doc["name"], str) and NAME.match(doc["name"])):
        out.append(Problem(file, "name", "must be a lowercase slug"))
    if "visibility" in doc and doc["visibility"] not in VISIBILITIES:
        out.append(Problem(file, "visibility", f"must be one of {', '.join(VISIBILITIES)}"))
    if doc.get("scope") is not None:
        if not (isinstance(doc["scope"], str) and SCOPE.match(doc["scope"])):
            out.append(Problem(file, "scope", "must be customer:<slug>"))
        elif doc.get("visibility") != "private":
            out.append(Problem(file, "scope", "is allowed only on a private source (FR-003)"))
    if "description" in doc and not isinstance(doc["description"], str):
        out.append(Problem(file, "description", "must be a string"))
    if "entries" in doc:
        entries = doc["entries"]
        if not isinstance(entries, list):
            out.append(Problem(file, "entries", "must be a list (it may be empty)"))
        else:
            seen: set[str] = set()
            for i, raw in enumerate(entries):
                at = f"entries[{i}]"
                out += _check_entry(raw, at, file)
                name = raw.get("name") if isinstance(raw, dict) else None
                # Only a name that passed validation is ever interpolated. [NOLOG]
                if isinstance(name, str) and name_problem(name) is None:
                    if name in seen:
                        out.append(Problem(file, f"{at}.name", f"duplicate entry name {name}"))
                    seen.add(name)
    return out


def parse(doc: object, file: str = INDEX_FILE) -> MarketplaceIndex:
    """A validated index, or `InvalidDocument` listing every problem."""
    problems = check_document(doc, file)
    if problems:
        raise InvalidDocument(problems)
    assert isinstance(doc, dict)
    entries = tuple(
        Entry(name=e["name"], kind=e["kind"], path=e["path"], version=e["version"],
              requires=EntryRequires(dkify=e["requires"]["dkify"]), description=e["description"])
        for e in doc["entries"]
    )
    return MarketplaceIndex(name=doc["name"], visibility=doc["visibility"], entries=entries,
                            scope=doc.get("scope"), description=doc.get("description"))


def loads(text: str, file: str = INDEX_FILE) -> MarketplaceIndex:
    """Parse `marketplace.yaml` text. YAML errors are reported as problems, not tracebacks."""
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        raise InvalidDocument([Problem(file, "", "is not valid YAML")]) from None
    return parse(doc, file)
