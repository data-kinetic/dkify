"""`dk.pack.v1` — the pack manifest schema, and a validator that fails closed.

THE DEFECT THIS EXISTS FOR

`pack.yaml` had no schema and no validator. `available_packs()` read it with
`.get()`-and-fallback throughout, so a manifest that said

    require:                      # not `requires:`
      services: [postgres]
      env: [GTM_DB_PASSWORD]

installed perfectly cleanly and silently dropped every service, every environment
variable, every MCP server and every cross-pack dependency it declared. Nothing failed.
The pack appeared in the picker, its commands rendered, its runtime installed — and the
first symptom was an unset environment variable hours later, with nothing connecting it
back to a typo in a key name.

So the rule here is `additionalProperties: false`, and the error names the nearest valid
key. A misspelling has to be louder than a silence.

WHY NOT JSON SCHEMA

The plan called for a JSON Schema file. Written that way this needs a `jsonschema`
runtime dependency for one validation pass, and its messages are the generic kind
("Additional properties are not allowed ('require' was unexpected)") that tell you what
is wrong but not what to write instead. The schema here is twenty-odd fields and the
message quality is the entire point of the feature, so it is hand-rolled. The trade is
stated rather than assumed: if the shape ever needs to be consumed by something outside
this codebase, export it — do not adopt a spec format nobody reads.

STRICT WHERE IT IS OUR BUG, LENIENT WHERE IT IS SOMEBODY'S HISTORY

`templates/packs/*/pack.yaml` is ours, so a defect there is a release defect and raises.
An INSTALLED `.dk/packs/<slug>/pack.yaml` may have been written by an older dkify that
had no schema; `doctor` reports it (DK018/DK019) rather than making a project unusable
over a manifest it did not choose.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any

SCHEMA = "dk.pack.v1"

_SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
#: `>=1.0`, `>=1.0,<2.0`, `*`. Deliberately small — a pack declares which dkify it needs,
#: not an arbitrary expression language.
_RANGE_RE = re.compile(r"^(\*|(>=|>|<=|<|==|~=)\s*\d+(\.\d+){0,2}(\s*,\s*(>=|>|<=|<|==|~=)\s*\d+(\.\d+){0,2})*)$")

TOP_LEVEL = {
    "schema", "slug", "name", "version", "summary", "dkify",
    "description", "commands", "requires", "runtime", "files",
}
REQUIRED = ("schema", "slug", "name", "version", "summary", "dkify")

REQUIRES_KEYS = {"services", "env", "mcp", "mcp_servers", "consumes", "commands"}
RUNTIME_KEYS = {"package", "tests"}
FILES_KEYS = {"seeded", "generated", "data"}
COMMAND_KEYS = {"name", "description", "profiles"}


@dataclass(frozen=True)
class PackError:
    field: str
    message: str
    hint: str = ""

    def __str__(self) -> str:
        base = f"{self.field}: {self.message}"
        return f"{base}  ({self.hint})" if self.hint else base


class PackManifestError(ValueError):
    """A pack manifest that cannot be trusted to mean what it says."""

    def __init__(self, source: str, errors: list[PackError]):
        self.source = source
        self.errors = errors
        detail = "\n".join(f"  - {e}" for e in errors)
        super().__init__(f"{source} is not a valid {SCHEMA} manifest:\n{detail}")


def _near(key: str, valid: set[str]) -> str:
    """The message that turns a silent drop into a one-line fix."""
    close = difflib.get_close_matches(key, sorted(valid), n=1, cutoff=0.6)
    return f"did you mean '{close[0]}'?" if close else f"valid keys: {', '.join(sorted(valid))}"


def _check_mapping(data: Any, allowed: set[str], where: str, errors: list[PackError]) -> dict:
    if data is None:
        return {}
    if not isinstance(data, dict):
        errors.append(PackError(where, f"must be a mapping, got {type(data).__name__}"))
        return {}
    for key in data:
        if key not in allowed:
            errors.append(PackError(f"{where}.{key}", "unknown key", _near(key, allowed)))
    return data


def _reserved_slug(slug: str) -> str | None:
    """Why `slug` may not name a pack's command namespace, or None (spec 015 FR-032)."""
    if slug == "dk" or slug.startswith("dk-"):
        return "is reserved for core (dk, dk-*)"
    from dkify.commands import load_catalog
    from dkify.template_paths import find_templates_dir

    verbs = {s.name[3:] for s in load_catalog(find_templates_dir()) if s.name.startswith("dk-")}
    if slug in verbs:
        return f"is a core verb (the bare alias of dk-{slug})"
    return None


def validate_manifest(data: Any, *, dirname: str | None = None, source: str = "pack.yaml") -> list[PackError]:
    """Every problem with this manifest, not just the first.

    Returning a list rather than raising on the first fault is deliberate: a manifest with
    three typos should be fixable in one pass, not three.
    """
    errors: list[PackError] = []

    if not isinstance(data, dict):
        return [PackError("<root>", f"must be a mapping, got {type(data).__name__}")]

    for key in data:
        if key not in TOP_LEVEL:
            errors.append(PackError(key, "unknown key", _near(key, TOP_LEVEL)))

    for key in REQUIRED:
        if key not in data or data[key] in (None, ""):
            errors.append(PackError(key, "is required"))

    schema = data.get("schema")
    if schema is not None and schema != SCHEMA:
        errors.append(PackError("schema", f"must be {SCHEMA!r}, got {schema!r}"))

    slug = data.get("slug")
    if isinstance(slug, str):
        if not _SLUG_RE.match(slug):
            errors.append(PackError("slug", f"{slug!r} is not a valid slug",
                                    "lowercase, 2-32 chars, letters/digits/hyphen, leading letter"))
        elif (reason := _reserved_slug(slug)) is not None:
            # A pack's slug is its command namespace (FR-032): it may not shadow core.
            errors.append(PackError("slug", f"{slug!r} {reason}",
                                    "choose a slug that is not dk, dk-*, or a core command's verb"))
        elif dirname is not None and slug != dirname:
            # The directory is how everything else finds the pack. A manifest that names
            # itself something else installs under one name and is looked up under another.
            errors.append(PackError("slug", f"{slug!r} does not match its directory {dirname!r}"))

    version = data.get("version")
    if version is not None and not (isinstance(version, str) and _SEMVER_RE.match(version)):
        errors.append(PackError("version", f"{version!r} is not semver", "e.g. 1.0.0"))

    compat = data.get("dkify")
    if compat is not None and not (isinstance(compat, str) and _RANGE_RE.match(str(compat).strip())):
        errors.append(PackError("dkify", f"{compat!r} is not a version range", "e.g. '>=1.0' or '>=1.0,<2.0'"))

    summary = data.get("summary")
    if isinstance(summary, str) and len(summary) > 100:
        errors.append(PackError("summary", f"is {len(summary)} chars; the picker truncates past 100"))

    commands = data.get("commands")
    if commands is not None:
        if not isinstance(commands, list):
            errors.append(PackError("commands", "must be a list"))
        else:
            for i, entry in enumerate(commands):
                where = f"commands[{i}]"
                if isinstance(entry, str):
                    name = entry
                elif isinstance(entry, dict):
                    _check_mapping(entry, COMMAND_KEYS, where, errors)
                    name = entry.get("name")
                    if not name:
                        errors.append(PackError(f"{where}.name", "is required"))
                        continue
                else:
                    errors.append(PackError(where, "must be a string or a mapping"))
                    continue
                # Namespacing is what lets pack and core commands share one directory, and
                # the ID is dashed, as every command ID is (spec 015 FR-033): the dotted
                # form cannot be invoked in codex or goose. A dotted name gets the fix.
                if isinstance(slug, str) and not str(name).startswith(f"{slug}-"):
                    name = str(name)
                    if name.startswith(f"{slug}.") and len(name) > len(slug) + 1:
                        dashed = f"{slug}-{name[len(slug) + 1:].replace('.', '-')}"
                        errors.append(PackError(f"{where}.name", f"{name!r} is dotted",
                                                f"rename to {dashed}"))
                    else:
                        errors.append(PackError(f"{where}.name", f"{name!r} is not namespaced",
                                                f"must start with '{slug}-'"))
                elif isinstance(slug, str) and not re.fullmatch(
                        rf"{re.escape(slug)}-[a-z0-9]+(-[a-z0-9]+)*", str(name)):
                    errors.append(PackError(f"{where}.name", f"{name!r} is not a command ID",
                                            f"'{slug}-<cmd>': lowercase letters and digits "
                                            "in hyphen-separated words"))

    requires = _check_mapping(data.get("requires"), REQUIRES_KEYS, "requires", errors)
    for key in ("services", "env", "mcp", "consumes", "commands"):
        val = requires.get(key)
        if val is not None and not isinstance(val, list):
            errors.append(PackError(f"requires.{key}", f"must be a list, got {type(val).__name__}"))
    if requires.get("mcp_servers") is not None and not isinstance(requires["mcp_servers"], dict):
        errors.append(PackError("requires.mcp_servers", "must be a mapping of name -> server spec"))

    _check_mapping(data.get("runtime"), RUNTIME_KEYS, "runtime", errors)
    _check_mapping(data.get("files"), FILES_KEYS, "files", errors)

    return errors


def assert_valid(data: Any, *, dirname: str | None = None, source: str = "pack.yaml") -> None:
    """Raise `PackManifestError` unless the manifest is clean. Used where writing anything
    on the strength of a bad manifest would be worse than refusing."""
    errors = validate_manifest(data, dirname=dirname, source=source)
    if errors:
        raise PackManifestError(source, errors)
