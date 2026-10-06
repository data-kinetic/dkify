"""JSON Schema export for the three contracts other repositories consume.

WHY THIS EXISTS

`dk.pack.v1`, `dk.run.v1` and `dk.mesh.v1` are the shapes dkify hands to
somebody else. carbon stores mesh records and harness runs; a consumer repo
writes a pack manifest; a conformance harness has to check all three. Until now
each of them was expressible only as Python — a hand-rolled validator and two
sets of dataclasses — so a consumer had to import dkify or re-implement the
shape from docstrings, and nothing detected the two drifting apart.

packs/validate.py already set the condition for this change, and it is worth
quoting because it also sets the constraint:

    if the shape ever needs to be consumed by something outside this codebase,
    export it — do not adopt a spec format nobody reads.

So: exported, not adopted. The Python definitions remain the single source of
truth and dkify's own validation keeps its hand-rolled messages, which are the
whole point of that module. These files are a projection of the source, produced
from it, and a test regenerates them and fails on any difference. A field added
to a dataclass without a regenerate is a red build, not a silent divergence.

No `jsonschema` runtime dependency is introduced. This module only builds dicts;
consumers validate with whatever their own language already has.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import json
import pathlib
import types
import typing

DIALECT = "https://json-schema.org/draft/2020-12/schema"
BASE_URI = "https://schemas.datakinetic.com/dkify"

_PRIMITIVES: dict[type, dict] = {
    str: {"type": "string"},
    int: {"type": "integer"},
    float: {"type": "number"},
    bool: {"type": "boolean"},
    _dt.datetime: {"type": "string", "format": "date-time"},
    _dt.date: {"type": "string", "format": "date"},
}


def _unwrap_optional(annotation):
    """Return (inner, is_optional) for `X | None`, else (annotation, False)."""
    origin = typing.get_origin(annotation)
    if origin is typing.Union or isinstance(annotation, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], True
        return tuple(args), True
    return annotation, False


def _schema_for(annotation, defs: dict) -> dict:
    inner, optional = _unwrap_optional(annotation)

    def nullable(schema: dict) -> dict:
        if not optional:
            return schema
        # A union with null rather than `"type": [...]`, so a $ref stays usable.
        return {"anyOf": [schema, {"type": "null"}]}

    if isinstance(inner, tuple):
        return nullable({"anyOf": [_schema_for(a, defs) for a in inner]})

    if inner in _PRIMITIVES:
        return nullable(dict(_PRIMITIVES[inner]))

    origin = typing.get_origin(inner)

    if origin is typing.Literal:
        return nullable({"enum": sorted(typing.get_args(inner))})

    if origin in (list, tuple, set, frozenset):
        args = typing.get_args(inner)
        # tuple[X, ...] is dkify's immutable list; tuple[A, B] is a pair.
        if origin is tuple and len(args) == 2 and args[1] is not Ellipsis:
            return nullable({
                "type": "array",
                "prefixItems": [_schema_for(a, defs) for a in args],
                "minItems": 2,
                "maxItems": 2,
            })
        item = args[0] if args else str
        if item is Ellipsis:
            item = str
        return nullable({"type": "array", "items": _schema_for(item, defs)})

    if origin is dict or inner is dict:
        return nullable({"type": "object"})

    if dataclasses.is_dataclass(inner):
        name = inner.__name__
        if name not in defs:
            defs[name] = None  # placeholder, guards recursion
            defs[name] = _object_schema(inner, defs)
        return nullable({"$ref": f"#/$defs/{name}"})

    # Deliberately not silent: an unmodelled annotation must be visible in the
    # output rather than degrade to "anything goes".
    return nullable({"$comment": f"unmodelled annotation: {inner!r}"})


#: Where a dataclass field name differs from the name `to_dict()` puts on the
#: wire. Only one exists — MeshHandoff.frm serialises as "from", which is a
#: Python keyword and so cannot be the attribute name. Deriving the schema from
#: field names alone produced a document that rejected every real handoff, which
#: is what the round-trip test in tests/test_schemas.py exists to catch.
WIRE_NAMES: dict[str, dict[str, str]] = {
    "MeshHandoff": {"frm": "from"},
}


def _object_schema(cls, defs: dict) -> dict:
    hints = typing.get_type_hints(cls)
    aliases = WIRE_NAMES.get(cls.__name__, {})
    properties: dict[str, dict] = {}
    required: list[str] = []
    for field in dataclasses.fields(cls):
        wire = aliases.get(field.name, field.name)
        properties[wire] = _schema_for(hints[field.name], defs)
        has_default = (
            field.default is not dataclasses.MISSING
            or field.default_factory is not dataclasses.MISSING  # type: ignore[misc]
        )
        if not has_default:
            required.append(wire)
    schema: dict = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    schema["additionalProperties"] = False
    return schema


def _from_dataclass(cls, schema_id: str, title: str, description: str) -> dict:
    defs: dict = {}
    body = _object_schema(cls, defs)
    out = {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{schema_id}.json",
        "title": title,
        "description": description,
    }
    out.update(body)
    if defs:
        out["$defs"] = {k: v for k, v in sorted(defs.items())}
    return out


# --- dk.run.v1 ---------------------------------------------------------------

def run_schema() -> dict:
    from dkify.ledger.schema import SCHEMA, Run

    schema = _from_dataclass(
        Run,
        SCHEMA,
        "dkify run record",
        "One invocation, start to finish, as written to .dk/runs/<run_id>/run.json. "
        "Redacted on write — see dkify.ledger.store.redact.",
    )
    # to_dict() stamps the discriminator, which is not a dataclass field.
    schema["properties"]["schema"] = {"const": SCHEMA}
    schema.setdefault("required", []).append("schema")
    schema["required"] = sorted(set(schema["required"]))
    return schema


# --- dk.mesh.v1 --------------------------------------------------------------

def mesh_schema() -> dict:
    from dkify.mesh.records import (
        SCHEMA,
        MeshDecision,
        MeshHandoff,
        MeshProject,
        MeshResponse,
        MeshStatus,
    )

    defs: dict = {}
    records = {
        "MeshProject": MeshProject,
        "MeshStatus": MeshStatus,
        "MeshHandoff": MeshHandoff,
        "MeshResponse": MeshResponse,
        "MeshDecision": MeshDecision,
    }
    for name, cls in records.items():
        defs[name] = _object_schema(cls, defs)
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{SCHEMA}.json",
        "title": "dkify mesh records",
        "description": (
            "The five record types exchanged over the mesh. Expiry and staleness are "
            "derived at read time and never stamped, so no field carries them; status "
            "has one writer per project and `revision` makes a second writer a "
            "detectable conflict rather than a lost write."
        ),
        "$defs": {k: v for k, v in sorted(defs.items())},
        "oneOf": [{"$ref": f"#/$defs/{name}"} for name in sorted(records)],
    }


# --- dk.pack.v1 --------------------------------------------------------------

def pack_schema() -> dict:
    """Built from validate.py's constants, so the two cannot disagree."""
    from dkify.packs import validate as v

    string_list = {"type": "array", "items": {"type": "string"}}
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.SCHEMA}.json",
        "title": "dkify pack manifest",
        "description": (
            "pack.yaml. Authoritative validation lives in dkify.packs.validate, which is "
            "hand-rolled on purpose for message quality; this projection exists so a "
            "consumer outside this codebase can check the shape without importing dkify."
        ),
        "type": "object",
        "required": sorted(v.REQUIRED),
        "additionalProperties": False,
        "properties": {
            "schema": {"const": v.SCHEMA},
            "slug": {
                "type": "string",
                "pattern": v._SLUG_RE.pattern,
                "description": "Must equal the pack's directory name.",
            },
            "name": {"type": "string"},
            "version": {"type": "string", "pattern": v._SEMVER_RE.pattern},
            "summary": {
                "type": "string",
                "maxLength": 100,
                "description": "Truncated by the picker beyond 100 characters.",
            },
            "dkify": {
                "type": "string",
                "pattern": v._RANGE_RE.pattern,
                "description": "Compatible dkify range, e.g. '>=1.0,<2.0' or '*'.",
            },
            "description": {"type": "string"},
            "commands": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "additionalProperties": False,
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Must be namespaced '<slug>-': '<slug>-<cmd>'.",
                        },
                        "description": {"type": "string"},
                        "profiles": string_list,
                    },
                },
            },
            "requires": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    key: (
                        # `mcp` names a SHARED logical server (PACK_MCP_SERVERS); a
                        # string list. `mcp_servers` is a pack's OWN, self-contained
                        # ones — name -> server spec ({transport, command/url, env,
                        # description, ...}) — because packs/validate.py (~178) has
                        # always required a mapping there. The schema export used to
                        # project every REQUIRES_KEYS entry as a string list, so it
                        # published `array[string]` for `mcp_servers` and contradicted
                        # the validator (#332); this is the one exception.
                        {
                            "type": "object",
                            "additionalProperties": {"type": "object"},
                            "description": "name -> server spec, e.g. "
                                           "{transport, command, args, env, description}.",
                        }
                        if key == "mcp_servers" else string_list
                    )
                    for key in sorted(v.REQUIRES_KEYS)
                },
            },
            "runtime": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "package": {"type": "string"},
                    # validate.py constrains runtime's KEYS but not its value
                    # types, and templates/packs/connectors/pack.yaml uses the
                    # mapping form ({command, validate}) while the rest use a
                    # bare command string. Both ship, so both are valid; a
                    # schema that allowed only the string would have called a
                    # released pack invalid.
                    "tests": {
                        "anyOf": [
                            {"type": "string"},
                            {"type": "object", "additionalProperties": {"type": "string"}},
                        ]
                    },
                },
            },
            "files": {
                "type": "object",
                "additionalProperties": False,
                "properties": {key: string_list for key in sorted(v.FILES_KEYS)},
            },
        },
    }


# --- dk.app-harness.v1, dk.app-harness-cli.v1 (spec 015) -----------------------

def app_harness_schema() -> dict:
    """harness.yaml. Built from app_harness/validate.py's constants, so the two cannot disagree.

    The shape only: a harness that satisfies it can still be refused for rules a JSON
    Schema cannot state (the name equals its directory, paths resolve inside it, each
    SKILL.md carries a description, reserved names, unique verbs, collisions).
    """
    from dkify.app_harness import validate as v

    string_list = {"type": "array", "items": {"type": "string"}}
    properties = {
        "$schema": {"type": "string", "description": "Ignored; lets an editor validate the file."},
        "name": {
            "type": "string",
            "pattern": v.NAME.pattern,
            "description": "Must equal the harness directory name. Not dk, dk-*, a core verb, "
                           "or a reserved plugin name.",
        },
        "version": {"type": "string", "pattern": v.SEMVER.pattern},
        "requires": {
            "type": "object",
            "required": sorted(v.REQUIRES_REQUIRED),
            "additionalProperties": False,
            "properties": {
                "dkify": {"type": "string",
                          "description": "A PEP 440 specifier set, e.g. '>=3.1.0rc1,<4'."},
                "plugins": {**string_list, "description": "Accepted; not resolved in 3.1."},
            },
        },
        "cli": {
            "type": "object",
            "required": sorted(v.CLI_KEYS),
            "additionalProperties": False,
            "properties": {
                "command": {"type": "array", "minItems": 1,
                            "items": {"type": "string", "minLength": 1},
                            "description": "An argv, run by subprocess only."},
                "contract": {"const": v.CLI_CONTRACT},
            },
        },
        "skills": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": sorted(v.SKILL_REQUIRED),
                "additionalProperties": False,
                "properties": {
                    "verb": {"type": "string", "pattern": v.NAME.pattern,
                             "description": "Unique in the harness; the command ID is <name>-<verb>."},
                    "source": {"type": "string", "minLength": 1,
                               "description": "A SKILL.md inside the harness, with a frontmatter "
                                              "description."},
                    "lane": {"description": "Reserved (#431): accepted and ignored."},
                },
            },
        },
        "rules": {"type": "string", "minLength": 1,
                  "description": "A file inside the harness, linked from the context block."},
        "gates": {**string_list, "description": "Accepted; not executed in 3.1."},
        "worktree_setup": {**string_list, "description": "Reserved (#424): accepted and ignored."},
    }
    if set(properties) != v.TOP_KEYS:
        raise AssertionError("dk.app-harness.v1 and the validator disagree on top-level keys")
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.SCHEMA}.json",
        "title": "dkify app harness declaration",
        "description": (
            "harness/<name>/harness.yaml. Authoritative validation lives in "
            "dkify.app_harness.validate; this projection lets an app check the shape "
            "without importing dkify."
        ),
        "type": "object",
        "required": sorted(v.REQUIRED),
        "additionalProperties": False,
        "properties": properties,
    }


def app_harness_cli_schema() -> dict:
    """The `--describe --json` document a harness CLI prints (FR-002)."""
    from dkify.app_harness import validate as v

    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.CLI_CONTRACT}.json",
        "title": "dkify app harness CLI describe document",
        "description": (
            "Printed on stdout by `<cli.command> --describe --json`. Exit codes: 0 success, "
            "1 the operation failed, 2 usage error, 3 an unmet precondition or environment "
            "problem. Other keys, at either level, are allowed and ignored."
        ),
        "type": "object",
        "required": sorted(v.CLI_DESCRIBE_REQUIRED),
        "properties": {
            "contract": {"const": v.CLI_CONTRACT},
            "commands": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {"type": "string", "pattern": v.CLI_COMMAND_NAME.pattern,
                                 "description": "Space-separated words, e.g. 'catalog lint'."},
                        "description": {"type": "string"},
                    },
                },
            },
        },
    }


# --- dk.marketplace.v1, dk.plugin.v1, dk.lock.v1 (spec 016) --------------------
#
# Built from the constants in dkify.marketplace.{index,plugin,lock}, the modules that
# validate these documents, so a projection and its validator cannot disagree on a key or
# a pattern. Each schema states the shape only; the validator adds what JSON Schema
# cannot say (unique names, a range that parses, paths that stay inside the entry).

#: `dk` and `dk-*` are core's (FR-006). Stated as a `not`, so `dkify` stays a valid name.
_CORE_RESERVED = {"not": {"pattern": "^dk(-|$)"}}
_NON_BLANK = {"type": "string", "pattern": r"\S"}


def _relative_path(description: str, suffix: str | None = None) -> dict:
    schema = {"type": "string", "minLength": 1,
              "not": {"pattern": r"(^/|(^|/)\.\.(/|$)|\\|^(\.?/)*\.?$)"},
              "description": description + " Relative POSIX path; no leading '/', no '..', "
                                           "not '.' itself."}
    if suffix:
        schema["pattern"] = suffix
    return schema


def marketplace_schema() -> dict:
    """`marketplace.yaml` at the root of a marketplace repo (spec 016 FR-001..FR-003)."""
    from dkify.marketplace import index as v

    slug = {"type": "string", "pattern": v.NAME.pattern}
    entry_properties = {
        "name": {**slug, **_CORE_RESERVED,
                 "description": "Entry name and command namespace; unique in the index."},
        "kind": {"enum": list(v.KINDS)},
        "path": _relative_path("Directory holding plugin.yaml or harness.yaml."),
        "version": {"type": "string", "pattern": v.SEMVER.pattern,
                    "description": "Current released version; tagged <name>--v<version>."},
        "requires": {
            "type": "object",
            "required": sorted(v.REQUIRES_KEYS),
            "additionalProperties": False,
            "properties": {"dkify": {**_NON_BLANK,
                                     "description": "A PEP 440 specifier set, e.g. '>=3.2,<4'."}},
        },
        "description": {**_NON_BLANK, "description": "One line."},
    }
    if set(entry_properties) != v.ENTRY_KEYS:
        raise AssertionError("dk.marketplace.v1 entries and the validator disagree on keys")
    properties = {
        "schema": {"const": v.SCHEMA},
        "name": slug,
        "visibility": {"enum": list(v.VISIBILITIES),
                       "description": "Applies to every entry; an entry never carries its own."},
        "scope": {"type": ["string", "null"], "pattern": v.SCOPE.pattern,
                  "description": "customer:<slug>; only on a private source (FR-003)."},
        "description": {"type": "string"},
        "entries": {
            "type": "array",
            "description": "May be empty. An entry-level visibility or scope is refused (FR-002).",
            "items": {"type": "object", "required": sorted(v.ENTRY_REQUIRED),
                      "additionalProperties": False, "properties": entry_properties},
        },
    }
    if set(properties) != v.TOP_KEYS:
        raise AssertionError("dk.marketplace.v1 and the validator disagree on top-level keys")
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.SCHEMA}.json",
        "title": "dkify marketplace index",
        "description": (
            "marketplace.yaml at the root of a marketplace git repo. Authoritative "
            "validation lives in dkify.marketplace.index; this projection lets a "
            "marketplace check the shape without importing dkify."
        ),
        "type": "object",
        "required": sorted(v.REQUIRED),
        "additionalProperties": False,
        "properties": properties,
        "if": {"required": ["visibility"], "properties": {"visibility": {"const": "public"}}},
        "then": {"properties": {"scope": {"type": "null"}}},
    }


def plugin_schema() -> dict:
    """`plugin.yaml` at a plugin entry's path (spec 016 FR-005..FR-007)."""
    from dkify.marketplace import plugin as v

    slug = {"type": "string", "pattern": v.NAME.pattern}
    requires = {
        "dkify": {**_NON_BLANK, "description": "A PEP 440 specifier set, checked against dkify."},
        "env": {"type": "array", "items": {"type": "string", "pattern": v.ENV_NAME.pattern},
                "description": "Environment variable NAMES; never values (FR-007)."},
        "mcp_servers": {"type": "array",
                        "items": {"type": "string", "pattern": v.MCP_SERVER.pattern},
                        "description": "MCP server names doctor checks are configured."},
    }
    command = {
        "verb": {**slug, "description": "Unique in the plugin; the command ID is <name>-<verb>."},
        "description": _NON_BLANK,
        "body": _relative_path("The command body, a .md file inside the entry.", r"\.md$"),
    }
    runtime = {
        "path": _relative_path("A directory inside the entry holding pyproject.toml."),
        "entry": {"type": "string", "pattern": v.ENTRY_POINT.pattern,
                  "description": "The console script `dkify plugin exec` runs."},
    }
    if set(requires) != v.REQUIRES_KEYS or set(command) != v.COMMAND_KEYS or set(runtime) != v.RUNTIME_KEYS:
        raise AssertionError("dk.plugin.v1 and the validator disagree on nested keys")
    properties = {
        "schema": {"const": v.SCHEMA},
        "name": {**slug, **_CORE_RESERVED, "description": "Equals the index entry name."},
        "version": {"type": "string", "pattern": v.SEMVER.pattern},
        "description": _NON_BLANK,
        "requires": {"type": "object", "required": sorted(v.REQUIRES_REQUIRED),
                     "additionalProperties": False, "properties": requires},
        "commands": {"type": "array", "minItems": 1,
                     "items": {"type": "object", "required": sorted(v.COMMAND_KEYS),
                               "additionalProperties": False, "properties": command}},
        "config": {"type": "array",
                   "items": _relative_path("A config example, seeded to .dk/plugins/<name>/ "
                                           "without '.example'.", v.CONFIG_PATH.pattern)},
        "runtime": {"type": "object", "required": sorted(v.RUNTIME_KEYS),
                    "additionalProperties": False, "properties": runtime},
    }
    if set(properties) != v.TOP_KEYS:
        raise AssertionError("dk.plugin.v1 and the validator disagree on top-level keys")
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.SCHEMA}.json",
        "title": "dkify plugin manifest",
        "description": (
            "plugin.yaml in a marketplace entry; evolves dk.pack.v1. Authoritative validation, "
            "including the secret-value scan, lives in dkify.marketplace.plugin."
        ),
        "type": "object",
        "required": sorted(v.REQUIRED),
        "additionalProperties": False,
        "properties": properties,
    }


def lock_schema() -> dict:
    """`.dk/dkify.lock`, the committed pin for each installed entry (spec 016 FR-021)."""
    from dkify.marketplace import hashing, index
    from dkify.marketplace import lock as v

    entry = {
        "kind": {"enum": list(v.KINDS)},
        "source": {**_NON_BLANK, "description": "A configured source location, verbatim."},
        "ref": {"type": "string", "description": "The requested tag, <name>--v<version>."},
        "version": {"type": "string", "pattern": v.SEMVER.pattern},
        "sha": {"type": "string", "pattern": v.SHA.pattern,
                "description": "The resolved commit; authoritative."},
        "content_hash": {"type": "string", "pattern": hashing.CONTENT_HASH.pattern,
                         "description": "sha256 over the entry subtree (data-model §10)."},
    }
    if set(entry) != v.ENTRY_KEYS:
        raise AssertionError("dk.lock.v1 and the validator disagree on entry keys")
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{v.SCHEMA}.json",
        "title": "dkify lock",
        "description": (
            ".dk/dkify.lock, written with sorted keys and no timestamp. Authoritative "
            "validation lives in dkify.marketplace.lock."
        ),
        "type": "object",
        "required": sorted(v.TOP_KEYS),
        "additionalProperties": False,
        "properties": {
            "schema": {"const": v.SCHEMA},
            "entries": {
                "type": "object",
                "propertyNames": {"pattern": index.NAME.pattern, **_CORE_RESERVED},
                "additionalProperties": {"type": "object", "required": sorted(v.ENTRY_KEYS),
                                         "additionalProperties": False, "properties": entry},
            },
        },
    }


# --- dk.plugin.registration.v1 -----------------------------------------------

def registration_schema() -> dict:
    """Built from dkify.plugins' constants, so the two cannot disagree.

    This record has two stores — dkify's filesystem registry and Carbon's
    `/orgs/:orgId/plugins` — and therefore two validators. Carbon loads the projected
    file rather than transcribing the shape, and asserts on its own side that the file
    still equals what its code builds. That pair of checks is what makes the two stores
    one contract instead of two that happen to agree today.
    """
    from dkify import plugins as p

    trust_enum = {"enum": list(p.TRUST)}
    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/{p.SCHEMA}.json",
        "title": p.SCHEMA,
        "description": (
            "Plugin registration: visibility, store, trust, runtime policy. "
            "Package format remains Agent Plugins 1.0.0."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": list(p.REQUIRED),
        "properties": {
            "schema": {"const": p.SCHEMA},
            "plugin_id": {"type": "string", "minLength": 1},
            "slug": {"type": "string"},
            # Deliberately unpatterned. The community form is enforced by the register
            # path per visibility; a shared record's qualified_slug is the bare "ci".
            "qualified_slug": {"type": "string"},
            "visibility": {"enum": list(p.VISIBILITY)},
            "store": {"enum": list(p.STORES)},
            "mirrors": {"type": "array", "items": {"enum": list(p.STORES)}},
            "origin": {"enum": list(p.ORIGINS)},
            "publisher": {
                "type": "object",
                "properties": {
                    "kind": dict(trust_enum),
                    "id": {"type": "string"},
                    "display": {"type": "string"},
                },
            },
            "trust": dict(trust_enum),
            "runtime_policy": {"enum": list(p.RUNTIME_POLICY)},
            "enabled": {"type": "boolean"},
            "pack": {"type": "object"},
            "package": {
                "type": "object",
                "required": ["format", "sha256"],
                "properties": {
                    "format": {"const": p.PACKAGE_FORMAT},
                    "sha256": {"type": "string", "pattern": p.SHA256_RE.pattern},
                    "byte_length": {"type": "integer", "minimum": 0},
                    # Names only, never values — a missing secret is a prompt to the
                    # operator, not a place to carry one.
                    "missing_secrets": {"type": "array", "items": {"type": "string"}},
                },
            },
            "created_at": {"type": "string"},
            "created_by": {"type": "string"},
            "promoted_from": {"type": ["string", "null"]},
        },
    }


def reviewer_schema() -> dict:
    from dkify.pipeline.reviewer import VERDICT_SCHEMA
    return {"$schema": DIALECT, "$id": f"{BASE_URI}/dk.reviewer.v1.json",
            "title": "dkify reviewer verdict", **VERDICT_SCHEMA}


def triage_schema() -> dict:
    from dkify.graph.triage import JSON_SCHEMA
    return JSON_SCHEMA


def findings_schema() -> dict:
    from dkify.pipeline.findings import DOCUMENT_SCHEMA
    return {"$schema": DIALECT, "$id": f"{BASE_URI}/dk.findings.v1.json",
            "title": "dkify findings — an external analyser's document; its items are "
                     "also the shape of dk-analyze's payload.findings",
            **DOCUMENT_SCHEMA}



# --- dk.routing.v1 -----------------------------------------------------------

def routing_schema() -> dict:
    """`.dk/routing.yaml` — the routing policy `dkify.routing.project_decision` reads, and
    the document DK-OS serves an enrolled checkout (FR-055). Written from that loader's
    own rules; `tests/test_routing_schema.py` holds the two to each other. Strict, as a
    frozen contract should be: an unknown key is a typo here, even though the loader
    ignores it."""
    # Observations may be null: the loader reads null as "unknown", and the published
    # example writes null so an unknown is never stored as zero.
    nonneg = {"type": ["number", "null"], "minimum": 0}
    nonneg_int = {"type": ["integer", "null"], "minimum": 0}
    candidate = {
        "type": "object", "additionalProperties": False,
        "required": ["agent", "alias"],
        "properties": {
            "agent": {"type": "string", "minLength": 1,
                      "description": "A registered agent integration, or `dkd`."},
            "alias": {"type": "string", "minLength": 1,
                      "description": "A model alias from models.yaml (or distributor.yaml for dkd)."},
            "reasoning": {"type": "null", "description": "Not supported by routing execution."},
            "provider": {"type": "string"}, "billing": {"type": "string"},
            "tier": {"type": "string"}, "family": {"type": ["string", "null"]},
            "available": {"type": "boolean"},
            "tools": {"type": "array", "items": {"type": "string"}},
            "context_window": nonneg_int, "samples": nonneg_int,
            "pass_rate": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
            **{k: nonneg for k in ("input_per_million", "output_per_million", "mean_cost_usd",
                                   "retry_cost_usd", "review_cost_usd", "quota_remaining")},
        },
    }
    return {
        "$schema": DIALECT, "$id": f"{BASE_URI}/dk.routing.v1.json",
        "title": "dkify routing policy (.dk/routing.yaml)",
        "type": "object", "additionalProperties": False,
        "required": ["schema"],
        "properties": {
            "schema": {"const": "dk.routing.v1"},
            "mode": {"enum": ["shadow", "active"], "default": "shadow"},
            "output_tokens": {"type": "integer", "minimum": 1, "default": 4096},
            "pass_rate_floor": {"type": "number", "exclusiveMinimum": 0, "maximum": 1, "default": 0.9},
            "min_samples": {"type": "integer", "minimum": 1, "default": 20},
            "default_alias": {"type": "string", "minLength": 1},
            "defaults": {"type": "object", "additionalProperties": {"type": "string"},
                         "description": "agent -> default alias for that agent."},
            "candidates": {"type": "array", "items": candidate},
            "history": {"type": "object", "additionalProperties": False,
                        "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 365,
                                                "default": 30}}},
            "promotion": {"type": "object", "additionalProperties": False, "required": ["matrix"],
                          "properties": {"matrix": {"type": "string", "minLength": 1},
                                         "baseline": {"type": "string"}, "candidate": {"type": "string"},
                                         "min_cases": {"type": "integer", "minimum": 1},
                                         "max_latency_ratio": {"type": "number", "minimum": 1}}},
            "reviewer": {"type": "object", "additionalProperties": False,
                         "required": ["agent", "alias"],
                         "properties": {"agent": {"type": "string"}, "alias": {"type": "string"}}},
        },
    }


from dkify.execution.contract import event_schema, request_schema, result_schema


def run_v3_schema() -> dict:
    """`dk.run.v3` (017, FR-018): built from `run_projection_schema(3)`, not extracted
    like the frozen v2 file. Not in `PINNED` until DK-OS pins it (030 FR-055). [FROZN]"""
    from dkify.run_sync import run_projection_schema

    return {
        "$schema": DIALECT,
        "$id": f"{BASE_URI}/dk.run.v3.json",
        "title": "dk.run.v3",
        "description": (
            "A run record on the v3 wire: the scrubbed projection of a ledger run. It is "
            "dk.run.v2 plus five-key `tokens` (prompt = uncached input, cache_read, "
            "cache_write; context size = prompt + cache_read + cache_write, derived, never "
            "stored), `compactions` (null when not captured), `extensions` (the cohort "
            "stamp) and `agent_profile`. It is the `run` of dk.run.sync.v3 (spec 030 S7). "
            "See .dk/specs/017-run-v3-context-mode/contracts/dk.run.v3.md."
        ),
        **run_projection_schema(3),
    }


def _exported_contract(name: str) -> dict:
    source = pathlib.Path(__file__).resolve().parents[3] / "schemas" / f"{name}.json"
    packaged = pathlib.Path(__file__).resolve().parent / "exported" / f"{name}.json"
    return json.loads((source if source.exists() else packaged).read_text())


EXPORTS = {
    "dk.run.sync.v1": lambda: __import__("dkify.run_sync", fromlist=["sync_schema"]).sync_schema(),
    "dk.execution.v1": request_schema,
    "dk.execution.event.v1": event_schema,
    "dk.execution.result.v1": result_schema,
    "dk.reviewer.v1": reviewer_schema,
    "dk.triage.v1": triage_schema,
    "dk.findings.v1": findings_schema,
    "dk.pack.v1": pack_schema,
    "dk.app-harness.v1": app_harness_schema,
    "dk.app-harness-cli.v1": app_harness_cli_schema,
    "dk.marketplace.v1": marketplace_schema,
    "dk.plugin.v1": plugin_schema,
    "dk.lock.v1": lock_schema,
    "dk.plugin.registration.v1": registration_schema,
    "dk.run.v1": run_schema,
    "dk.mesh.v1": mesh_schema,
    "dk.routing.v1": routing_schema,
    # #400: v2 is built again (it was read back from its own file, so its drift check
    # compared the file with itself) now that it has grown the optional `feature` section.
    "dk.run.sync.v2": lambda: __import__("dkify.run_sync", fromlist=["sync_schema"]).sync_schema(2),
    "dk.run.v3": run_v3_schema,
    "dk.graph.v1": lambda: __import__("dkify.feature_sync", fromlist=["graph_schema"]).graph_schema(),
    "dk.stage-status.v1": lambda: __import__("dkify.feature_sync", fromlist=["x"]).stage_status_schema(),
    **{
        name: (lambda contract=name: _exported_contract(contract))
        for name in (
            "dk.task-sequence.v2", "dk.execution.v2",
            "dk.execution.event.v2", "dk.execution.result.v2",
            "dk.project.provision.v1",
        )
    },
}


def build_all() -> dict[str, dict]:
    return {name: builder() for name, builder in sorted(EXPORTS.items())}


def render(schema: dict) -> str:
    """Stable text, so the drift check compares content and not formatting."""
    return json.dumps(schema, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def write_all(out_dir: pathlib.Path) -> list[pathlib.Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in build_all().items():
        path = out_dir / f"{name}.json"
        path.write_text(render(schema), encoding="utf-8")
        written.append(path)
    return written


def drift(out_dir: pathlib.Path) -> list[str]:
    """Names whose committed file is missing or differs from a fresh build."""
    stale = []
    for name, schema in build_all().items():
        path = out_dir / f"{name}.json"
        if not path.exists() or path.read_text(encoding="utf-8") != render(schema):
            stale.append(name)
    return stale
