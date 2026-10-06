"""Canonical run synchronization contract (Carbon 011, FR006–010).

The local record remains dk.run.v1. This named envelope carries a whitelist
projection, never transcripts, paths, reviewer text or credentials. Hashes use
RFC8785 so Python and JavaScript agree on numbers and Unicode.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, get_args
from uuid import NAMESPACE_URL, UUID, uuid5

import rfc8785

from dkify.commands import canonical_name, legacy_name
from dkify.ledger.schema import Run, RunKind, wire_outcome

SCHEMA = "dk.run.sync.v1"
RECEIPT_SCHEMA = "dk.run.receipt.v1"
HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"
# Frozen with the Carbon-certified v1 wire contract. New local verdicts are
# projected compatibly instead of mutating this enum or its digest.
WIRE_OUTCOMES = (
    "done", "failed", "blocked", "deferred", "interrupted", "rejected",
    "gate_failed", "gate_unavailable", "reviewer_rejected",
    "reviewer_unavailable", "budget_halt", "turn_halt", "timeout",
    "model_error", "sandbox_violation", "conflict", "stuck_loop",
    "no_result", "cancelled",
)


def canonical_bytes(value: Any) -> bytes:
    return rfc8785.dumps(value)


def content_hash(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def _nullable(kind: str, **kwargs: Any) -> dict:
    return {"type": [kind, "null"], **kwargs}


#: The wire versions this module can produce. v1 is the frozen contract older
#: clients still send; v2 is the canonical one, differing ONLY in the spelling of
#: `command` and the value of `schema`. Carbon accepts both (carbon-monorepo#222),
#: so there is no flag day — which is the point of keeping v1 producible.
#:
#: v3 is a RUN projection only (017, FR-015): v2 plus the five-key `tokens`,
#: `compactions`, `extensions` and `agent_profile`. It has no `sync` name because the
#: `dk.run.sync.v3` envelope is spec 030 S7, not built here (FR-020).
_WIRE = {
    1: {"run": "dk.run.v1", "sync": "dk.run.sync.v1",
        "command": r"^dk\.[a-z][a-z0-9._-]*$"},
    2: {"run": "dk.run.v2", "sync": "dk.run.sync.v2",
        "command": r"^dk-[a-z][a-z0-9-]*$"},
    3: {"run": "dk.run.v3", "command": r"^dk-[a-z][a-z0-9-]*$"},
}

#: The `tokens` buckets per version. v1/v2 are frozen at three; v3 adds the cached input
#: on either side of the prompt cache (contracts/dk.run.v3.md).
_TOKEN_KEYS = {1: ("prompt", "completion", "thinking"), 2: ("prompt", "completion", "thinking"),
               3: ("prompt", "completion", "thinking", "cache_read", "cache_write")}


def _sync_name(version: int) -> str:
    name = _WIRE[version].get("sync")
    if name is None:
        raise ValueError(f"dk.run.sync.v{version} is not producible: only its run projection exists")
    return name


def run_projection_schema(version: int = 1) -> dict:
    strings = ("parent_run_id", "repository_id", "feature", "task_id", "workspace_id",
               "agent_session_id", "source_revision", "agent", "model_alias", "model_id",
               "result_channel", "commit_sha")
    props = {name: _nullable("string") for name in strings}
    props.update({
        "schema": {"const": _WIRE[version]["run"]},
        "run_id": {"type": "string", "minLength": 1, "maxLength": 200},
        "command": {"type": "string", "pattern": _WIRE[version]["command"]},
        "kind": {"enum": list(get_args(RunKind))},
        "outcome": {"enum": list(WIRE_OUTCOMES)},
        "dry_run": {"type": "boolean"},
        "revision": {"type": "integer", "minimum": 1},
        "attempt": {"type": "integer", "minimum": 1},
        "started_at": _nullable("string", format="date-time"),
        "ended_at": _nullable("string", format="date-time"),
        "remote_hash": _nullable("string", pattern=HASH_PATTERN),
        "turns": _nullable("integer", minimum=0),
        "files_touched_count": {"type": "integer", "minimum": 0},
        "cost_estimate_usd": _nullable("number", minimum=0),
        "cost_actual_usd": _nullable("number", minimum=0),
        "cost_is_stale": _nullable("boolean"),
        "tokens": {"type": "object", "additionalProperties": False,
                   "properties": {k: _nullable("integer", minimum=0)
                                  for k in _TOKEN_KEYS[version]}},
        "gates": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "command", "exit_code", "elapsed_ms", "passed"],
            "properties": {
                "name": {"type": "string"}, "command": {"type": "string"},
                "exit_code": {"type": "integer"}, "elapsed_ms": {"type": "integer", "minimum": 0},
                "passed": {"type": "boolean"},
            }}},
    })
    required = ["schema", "run_id", "command", "kind", "outcome", "dry_run",
                "revision", "attempt", "files_touched_count", "gates"]
    if version >= 3:
        props.update(_v3_properties())
        required += ["compactions", "extensions", "agent_profile"]
    return {"type": "object", "additionalProperties": False, "properties": props,
            "required": required}


def _v3_properties() -> dict:
    """The binding encoding in contracts/dk.run.v3.md, amendment X-2 included:
    `rereads_after` is optional within a compaction entry. [FROZN] [VERSN]"""
    count = _nullable("integer", minimum=0)
    return {
        "compactions": {"type": ["array", "null"], "items": {
            "type": "object", "additionalProperties": False,
            "required": ["at", "trigger", "tokens_before", "tokens_after"],
            "properties": {
                "at": {"type": "string", "format": "date-time"},
                "trigger": {"enum": ["auto", "manual"]},
                "tokens_before": count, "tokens_after": count, "rereads_after": count,
            }}},
        "extensions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "version", "patch_sha"],
            "properties": {
                "name": {"type": "string", "minLength": 1, "maxLength": 200},
                "version": {"type": "string", "minLength": 1, "maxLength": 200},
                "patch_sha": _nullable("string", pattern=r"^[0-9a-f]{7,64}$"),
            }}},
        "agent_profile": _nullable("string", minLength=1, maxLength=200),
    }


def sync_schema(version: int = 1) -> dict:
    """v1 is frozen. v2 gained an OPTIONAL `feature` section (#400) — additive, so every
    v2 envelope without it still validates, and outside `run`, so `content_hash` (the
    RFC 8785 digest of `run`) and the `mutation_id` derived from it mean what they meant."""
    properties = {"schema": {"const": _sync_name(version)},
                  "mutation_id": {"type": "string", "format": "uuid"},
                  "content_hash": {"type": "string", "pattern": HASH_PATTERN},
                  "run": run_projection_schema(version)}
    if version >= 2:
        from dkify.feature_sync import feature_section_schema
        properties["feature"] = feature_section_schema()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://schemas.datakinetic.com/dkify/{_sync_name(version)}.json",
        "type": "object", "additionalProperties": False,
        "required": ["schema", "mutation_id", "content_hash", "run"],
        "properties": properties,
    }


def _validate(value: Any, schema: dict, path: str = "run") -> list[str]:
    """Small validator for exactly the schema vocabulary emitted above."""
    for key in ("anyOf", "oneOf"):
        if key in schema:
            passing = sum(not _validate(value, branch, path) for branch in schema[key])
            if passing == 0 or (key == "oneOf" and passing > 1):
                return [f"{path}: matches {passing} of {key}"]
    if "const" in schema and value != schema["const"]:
        return [f"{path}: wrong discriminator"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: unsupported value"]
    kind = schema.get("type")
    kinds = kind if isinstance(kind, list) else [kind]
    if value is None and "null" in kinds:
        return []
    valid = {"object": isinstance(value, dict), "array": isinstance(value, list),
             "string": isinstance(value, str), "boolean": isinstance(value, bool),
             "integer": type(value) is int,
             "number": type(value) in (int, float) and math.isfinite(value)}
    if kind and not any(valid.get(k, False) for k in kinds):
        return [f"{path}: expected {kind}"]
    errors = []
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"{path}.{k}: required" for k in schema.get("required", []) if k not in value]
        for key, item in value.items():
            if key not in props:
                if schema.get("additionalProperties") is False:
                    errors.append(f"{path}.{key}: not permitted")
            else:
                errors += _validate(item, props[key], f"{path}.{key}")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", math.inf):
            errors.append(f"{path}: array length out of bounds")
        for i, item in enumerate(value):
            errors += _validate(item, schema.get("items", {}), f"{path}[{i}]")
    if isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", math.inf):
            errors.append(f"{path}: length out of bounds")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            errors.append(f"{path}: invalid format")
        try:
            if schema.get("format") == "uuid":
                UUID(value)
            if schema.get("format") == "date-time":
                if datetime.fromisoformat(value).tzinfo is None:
                    raise ValueError("timezone required")
        except ValueError:
            errors.append(f"{path}: invalid {schema['format']}")
    if type(value) in (int, float) and value < schema.get("minimum", -math.inf):
        errors.append(f"{path}: below minimum")
    return errors


def project_sync_run(run: Run | Mapping[str, Any], *, remote_hash: str | None = None,
                     version: int = 1) -> dict:
    """The scrubbed projection of a ledger run, built FOR the version it will be
    validated against.

    `version` exists because the alternative was worse. `execution/worker.py` used to
    build a v1 projection — dotting the command on the way — let `_validate` check it
    against the v1 schema, and only then overwrite `schema` and re-dash `command`. The
    command made a round trip, and the object that actually went out was never validated
    against anything, because `dk.run.v2` was referenced by two schemas and defined by
    none. See issue #181.
    """
    data = run.to_dict() if isinstance(run, Run) else dict(run)
    properties = run_projection_schema(version)["properties"]
    result = {key: data[key] for key in properties if key in data}
    # v1 is dotted on the wire; internal/generated command surfaces are hyphenated, and
    # the translation belongs at this boundary and nowhere else. v2 IS the canonical
    # spelling, so it needs no translation — which is the whole point of v2.
    if "command" in result:
        result["command"] = legacy_name(result["command"]) if version == 1 else canonical_name(result["command"])
    # Newer LOCAL outcomes are projected onto the frozen wire enum rather than added to
    # it (done_with_findings, config_error/auth_error, discarded, dependency_unmet): the
    # one mapping lives in `dkify.ledger.schema.wire_outcome`, shared with telemetry.
    if "outcome" in result:
        result["outcome"] = wire_outcome(result["outcome"])
    # `tokens` is rebuilt FOR the version: v1/v2 keep only the keys present among
    # prompt/completion/thinking, so a record carrying the dk.run.v3 cache counts projects
    # byte-identically to one without them (017, FR-016). A no-op on a record that has
    # only the three keys. [FROZN]
    if isinstance(result.get("tokens"), Mapping):
        allowed = properties["tokens"]["properties"]
        result["tokens"] = {k: v for k, v in result["tokens"].items() if k in allowed}
    # v3 always emits all five buckets and the three required fields. A record made
    # before 017 has none of them and projects as unknown — null cache counts, null
    # compactions (NOT [], which would claim "observed none"), no extensions, no
    # profile (FR-017). Anything else is the record's value, validated below.
    if version >= 3:
        tokens = result.get("tokens") if isinstance(result.get("tokens"), Mapping) else {}
        result["tokens"] = {k: tokens.get(k) for k in _TOKEN_KEYS[version]}
        result.setdefault("compactions", None)
        result.setdefault("extensions", [])
        result.setdefault("agent_profile", None)
    result.update(schema=_WIRE[version]["run"], dry_run=data.get("dry_run", False),
                  revision=data.get("revision", 1), attempt=data.get("attempt", 1),
                  files_touched_count=len(data.get("files_touched") or []))
    result["gates"] = [{"name": g["name"], "command": g["command"],
                        "exit_code": g["exit_code"], "elapsed_ms": g.get("elapsed_ms", 0),
                        "passed": g["exit_code"] == 0} for g in data.get("gates", [])]
    if remote_hash is not None:
        result["remote_hash"] = remote_hash
    errors = _validate(result, run_projection_schema(version))
    if errors:
        raise ValueError("; ".join(errors))
    canonical_bytes(result)  # reject non-finite/unsafe values before any queue write
    return result


def envelope(run: dict, *, binding: str = "", mutation_id: str | None = None,
             version: int = 1, feature: dict | None = None) -> dict:
    """`feature` (#400) is v2-only and sits beside `run`, never inside it. Build it with
    `dkify.feature_sync.feature_section`; None omits the key.

    `content_hash` is the RFC 8785 digest of `run` alone. The derived `mutation_id` covers
    BOTH (#480): the same run with another feature snapshot (tasks.md ticked since, or a
    section that failed to build the first time) is another envelope, and one key must
    never name two envelopes — DK-OS answers that with 409 `idempotency_key_reused`. It
    is a new write instead, which DK-OS's upsert converges on. Without a section the key
    is derived exactly as before, from `run` alone, so featureless keys do not change.
    """
    digest = content_hash(run)
    keyed = digest if feature is None else content_hash([run, feature])
    result = {"schema": _sync_name(version), "mutation_id": mutation_id or str(uuid5(NAMESPACE_URL, binding + keyed)),
              "content_hash": digest, "run": run}
    if feature is not None:
        if version < 2:
            raise ValueError("envelope: feature requires dk.run.sync.v2; v1 is frozen")
        result["feature"] = feature
    errors = _validate(result, sync_schema(version), "envelope")
    if errors:
        raise ValueError("; ".join(errors))
    return result


def valid_receipt(body: Any, submitted: Mapping[str, Any]) -> bool:
    if not isinstance(body, dict):
        return False
    matches = (body.get("schema") == RECEIPT_SCHEMA and body.get("stored") is True
               and type(body.get("replayed")) is bool
               and body.get("mutation_id") == submitted["mutation_id"]
               and body.get("run_id") == submitted["run"]["run_id"]
               and body.get("content_hash") == submitted["content_hash"])
    try:
        UUID(body.get("id", ""))
    except (ValueError, TypeError, AttributeError):
        return False
    return matches


def as_v2(payload: Mapping[str, Any]) -> dict:
    """A queued envelope as `dk.run.sync.v2`, keeping its `mutation_id` (#480).

    DK-OS's `POST /v1/run-sync` accepts only v2. A row queued as v1 (for a destination
    that did not advertise the feature section) is re-expressed here: the run's `schema`
    becomes `dk.run.v2` and its command the canonical dashed spelling — the ONLY two
    differences between the versions — and `content_hash` is recomputed over that run.
    The `mutation_id`, which is the `Idempotency-Key`, is kept: it names this mutation,
    and DK-OS never stored the v1 bytes, so there is nothing for the new bytes to collide
    with there. A v2 envelope is returned unchanged.
    """
    if payload.get("schema") == _WIRE[2]["sync"]:
        return dict(payload)
    if payload.get("schema") != _WIRE[1]["sync"]:
        raise ValueError("as_v2: not a dk.run.sync envelope")
    run = dict(payload["run"], schema=_WIRE[2]["run"], command=canonical_name(payload["run"]["command"]))
    return envelope(run, mutation_id=payload["mutation_id"], version=2)   # validates, or raises
