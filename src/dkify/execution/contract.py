"""Validation independent of transports or agent output. [NOLOG] [TESTE]"""

from __future__ import annotations

import re
from urllib.parse import urlparse

SCHEMA = "dk.execution.v1"
SCHEMA_V2 = "dk.execution.v2"
OUTCOMES = {
    "done",
    "blocked",
    "deferred",
    "interrupted",
    "rejected",
    "gate_failed",
    "gate_unavailable",
    "reviewer_rejected",
    "reviewer_unavailable",
    "budget_halt",
    "turn_halt",
    "timeout",
    "model_error",
    "sandbox_violation",
    "conflict",
    "stuck_loop",
    "no_result",
    "cancelled",
    "failed",
}
COMMANDS = {"dk.specify", "dk.clarify", "dk.plan", "dk.tasks", "dk.implement"}
IDENTITY = ("internalRunId", "runId", "orgId", "attempt")


def identity(request: dict) -> dict:
    return {key: request[key] for key in IDENTITY}


def validate(request: object) -> dict:
    if not isinstance(request, dict) or request.get("schema") not in (SCHEMA, SCHEMA_V2):
        raise ValueError("Expected dk.execution.v1 or dk.execution.v2 request")
    from dkify.run_sync import _validate
    from dkify.commands import legacy_name

    candidate = dict(request)
    if request["schema"] == SCHEMA_V2:
        allowed = set(request_schema()["properties"]) | {"budgetCents"}
        if set(candidate) - allowed:
            raise ValueError("Invalid execution request: unsupported fields")
        budget = candidate.pop("budgetCents", None)
        if budget is not None and (type(budget) is not int or budget < 1):
            raise ValueError("budgetCents must be a positive integer")
        candidate["schema"] = SCHEMA
        candidate["command"] = legacy_name(str(candidate.get("command", "")))
        if isinstance(candidate.get("taskSequence"), dict):
            candidate["taskSequence"] = dict(candidate["taskSequence"])
            if candidate["taskSequence"].get("schema") == "dk.task-sequence.v2":
                candidate["taskSequence"]["schema"] = "dk.task-sequence.v1"

    errors = _validate(candidate, request_schema(), "execution")
    if errors:
        raise ValueError("Invalid execution request: " + "; ".join(errors))
    for field in (
        "internalRunId",
        "runId",
        "orgId",
        "projectId",
        "repositoryId",
        "agent",
    ):
        if (
            candidate.get(field) in (".", "..")
            or not isinstance(candidate.get(field), str)
            or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", candidate[field])
        ):
            raise ValueError(f"Invalid {field}")
    if type(candidate.get("attempt")) is not int or candidate["attempt"] < 1:
        raise ValueError("attempt must be a positive integer")
    if candidate.get("command") not in COMMANDS:
        raise ValueError("Unsupported execution command")
    if not re.fullmatch(r"[a-fA-F0-9]{40}", str(candidate.get("sourceRevision", ""))):
        raise ValueError("sourceRevision must be a full commit SHA")
    repository = urlparse(str(candidate.get("repositoryUrl", "")))
    if (
        repository.scheme != "https"
        or repository.hostname != "github.com"
        or repository.username
        or repository.password
    ):
        raise ValueError(
            "repositoryUrl must be an authenticated GitHub HTTPS checkout URL without credentials"
        )
    if (
        not re.fullmatch(r"/[\w.-]+/[\w.-]+(?:\.git)?", repository.path)
        or repository.query
        or repository.fragment
    ):
        raise ValueError("Invalid repositoryUrl")
    pin = candidate.get("runner")
    if not isinstance(pin, dict) or not all(
        isinstance(pin.get(f), str) and pin[f] for f in ("version", "pin")
    ):
        raise ValueError("runner requires exact version and immutable pin")
    selection = candidate.get("gateSelection")
    if selection != "all" and (
        not isinstance(selection, list)
        or not selection
        or any(not isinstance(s, str) or not s for s in selection)
        or len(set(selection)) != len(selection)
    ):
        raise ValueError("gateSelection must be all or distinct nonempty gate names")
    feature = candidate.get("feature")
    if feature is not None and (
        not isinstance(feature, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", feature)
    ):
        raise ValueError("Invalid feature")
    if candidate["command"] == "dk.implement":
        if not feature or not re.fullmatch(r"T\d+", str(candidate.get("taskId", ""))):
            raise ValueError("Task execution requires feature and canonical taskId")
        sequence = candidate.get("taskSequence")
        if (
            not isinstance(sequence, dict)
            or sequence.get("schema") != "dk.task-sequence.v1"
        ):
            raise ValueError("Task execution requires published refinement")
        for wire, local in (
            ("repository_id", "repositoryId"),
            ("project_id", "projectId"),
            ("feature", "feature"),
            ("source_revision", "sourceRevision"),
        ):
            if sequence.get(wire) != candidate[local]:
                raise ValueError(f"Task sequence {wire} mismatch")
        from dkify.task_sync import validate_payload

        errors = validate_payload(sequence)
        if errors:
            raise ValueError("Invalid published refinement: " + "; ".join(errors))
        if not any(task["id"] == candidate["taskId"] for task in sequence["tasks"]):
            raise ValueError("Requested canonical task is not published")
    return request


def _object(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": required or list(properties),
        "additionalProperties": False,
    }


_STRING = {"type": "string", "minLength": 1}
_IDENTITY_SCHEMA = {
    **{key: _STRING for key in IDENTITY if key != "attempt"},
    "attempt": {"type": "integer", "minimum": 1},
}
_ARTIFACT = _object(
    {
        "path": {"type": "string", "minLength": 1, "maxLength": 500},
        "sha256": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "encoding": {"const": "base64"},
        "byteLength": {"type": "integer", "minimum": 0, "maximum": 262144},
        "content": {"type": "string", "maxLength": 349528},
    }
)
_MEASUREMENT = {"type": ["integer", "null"], "minimum": 0}


def request_schema():
    from dkify.task_sync import schema as task_sequence_schema

    schema = _object(
        {
            "schema": {"const": SCHEMA},
            **_IDENTITY_SCHEMA,
            **{
                name: _STRING
                for name in (
                    "projectId",
                    "repositoryId",
                    "repositoryUrl",
                    "agent",
                    "featureId",
                    "feature",
                    "taskId",
                    "workspaceId",
                    "agentSessionId",
                    "parentRunId",
                    "model",
                )
            },
            "arguments": {"type": "string"},
            "kind": {"enum": ["command", "phase", "task", "wave", "worker"]},
            "sourceRevision": {"type": "string", "pattern": "^[a-fA-F0-9]{40}$"},
            "command": {"enum": sorted(COMMANDS)},
            "class": {"enum": ["standard", "external", "internal", "system"]},
            "strategy": {"enum": ["fast", "thorough", "safe"]},
            "taskSequence": task_sequence_schema(),
            "runner": _object({"version": _STRING, "pin": _STRING}),
            "gateSelection": {
                "oneOf": [
                    {"const": "all"},
                    {
                        "type": "array",
                        "minItems": 1,
                        "uniqueItems": True,
                        "items": _STRING,
                    },
                ]
            },
        },
        [
            "schema",
            *IDENTITY,
            "projectId",
            "repositoryId",
            "repositoryUrl",
            "agent",
            "sourceRevision",
            "command",
            "class",
            "runner",
            "gateSelection",
        ],
    )
    schema["allOf"] = [
        {
            "if": {"properties": {"command": {"const": "dk.implement"}}},
            "then": {"required": ["feature", "taskId", "taskSequence"]},
        }
    ]
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://schemas.datakinetic.com/dkify/{SCHEMA}.json",
        **schema,
    }


def event_schema():
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **_object(
            {
                "schema": {"const": "dk.execution.event.v1"},
                **_IDENTITY_SCHEMA,
                "eventId": _STRING,
                "seq": {"type": "integer", "minimum": 1},
                "eventType": _STRING,
                "timestamp": {"type": "string", "format": "date-time"},
                "payload": {"type": "object"},
            }
        ),
    }


def result_schema():
    from dkify.run_sync import run_projection_schema

    schema = _object(
        {
            "schema": {"const": "dk.execution.result.v1"},
            "run": run_projection_schema(),
            **_IDENTITY_SCHEMA,
            "status": {"enum": ["completed", "failed", "aborted"]},
            "outcome": {"enum": sorted(OUTCOMES)},
            "commitSha": {"type": ["string", "null"], "pattern": "^[a-fA-F0-9]{40}$"},
            "artifacts": {"type": "array", "maxItems": 100, "items": _ARTIFACT},
            "workspaceRef": _STRING,
            "feature": _STRING,
            "refinementBranch": _STRING,
            "gates": {
                "type": "array",
                "items": _object({"name": _STRING, "exitCode": {"type": "integer"}}),
            },
            "tokensIn": _MEASUREMENT,
            "tokensOut": _MEASUREMENT,
            "costCents": _MEASUREMENT,
            "errorMessage": {"type": "string"},
        },
        [
            "schema",
            *IDENTITY,
            "status",
            "outcome",
            "artifacts",
            "tokensIn",
            "tokensOut",
            "costCents",
        ],
    )
    schema["allOf"] = [
        {
            "if": {"properties": {"status": {"const": "completed"}}},
            "then": {
                "required": ["commitSha", "run"],
                "properties": {
                    "outcome": {"const": "done"},
                    "artifacts": {"minItems": 1},
                    "commitSha": {"type": "string"},
                },
            },
            "else": {"properties": {"outcome": {"not": {"const": "done"}}}},
        }
    ]
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
