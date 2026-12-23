"""`dkify release`: submit and inspect deployment releases through the DK API.

The API stores the release record, evidence references and approval/policy state. This CLI
never carries cluster credentials and never invokes kubectl; ArgoCD remains the executor.
"""

from __future__ import annotations

import argparse
import hashlib
import json

from dkify import api, emit

SCOPES = ("stg", "prd", "local", "test")
IMAGE_DIGEST = "sha256:"


def _json_list(value: str | list[str] | None) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        if not all(isinstance(x, str) for x in value):
            raise ValueError("evidence must be a JSON string array")
        return value
    value = value.strip()
    if value.startswith("["):
        parsed = json.loads(value)
        if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
            raise ValueError("evidence must be a JSON string array")
        return parsed
    return [value]


def _validate(args: argparse.Namespace) -> dict:
    if args.environment not in SCOPES:
        raise ValueError(f"environment must be one of {', '.join(SCOPES)}")
    if len(args.source_sha) != 40 or any(c not in "0123456789abcdef" for c in args.source_sha):
        raise ValueError("--source-sha must be a 40-hex commit")
    if IMAGE_DIGEST not in args.image_digest:
        raise ValueError("--image-digest must pin a digest (sha256:...)")
    if not args.bundle_sha256 or len(args.bundle_sha256) != 64:
        raise ValueError("--bundle-sha256 must be a 64-hex string")
    return {
        "repository": args.repo,
        "environment": args.environment,
        "cluster": args.cluster,
        "sourceSha": args.source_sha,
        "imageDigest": args.image_digest,
        "bundleSha256": args.bundle_sha256,
        "evidence": _json_list(args.evidence),
    }


def _idempotency_key(action: str, body: dict) -> str:
    raw = json.dumps({"action": action, **body}, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _summary(row: dict) -> str:
    return (f"{row.get('id', '?')} {row.get('environment', '?')}/{row.get('cluster', '?')} "
            f"{row.get('status', '?')} source={str(row.get('sourceSha', ''))[:12]} "
            f"image={row.get('imageDigest', '?')}")


def run_preflight(args: argparse.Namespace) -> int:
    try:
        body = _validate(args)
    except (ValueError, json.JSONDecodeError) as exc:
        emit.warn(str(exc))
        return 2
    emit.result({"preflight": "ok", **body}, f"preflight ok: {body['repository']} {body['environment']}/{body['cluster']} source={body['sourceSha'][:12]}")
    return 0


def run_propose(args: argparse.Namespace) -> int:
    try:
        body = _validate(args)
    except (ValueError, json.JSONDecodeError) as exc:
        emit.warn(str(exc))
        return 2
    try:
        answer = api.client(args.url).post("v1/releases", body, idempotency_key=_idempotency_key("propose", body))
    except (api.ApiError, api.ApiUnreachable, api.ApiConfigError) as exc:
        emit.warn(str(exc))
        return 1
    emit.result(answer if isinstance(answer, dict) else {"release": answer},
                _summary(answer) if isinstance(answer, dict) else None)
    return 0


def run_status(args: argparse.Namespace) -> int:
    try:
        client = api.client(args.url)
        if args.id:
            answer = client.get(f"v1/releases/{args.id}")
            emit.result(answer if isinstance(answer, dict) else {"release": answer},
                        _summary(answer) if isinstance(answer, dict) else None)
        else:
            answer = client.get("v1/releases")
            rows = answer.get("releases", []) if isinstance(answer, dict) else answer
            emit.result({"releases": rows}, "\n".join(_summary(row) for row in rows) or "no releases")
    except (api.ApiError, api.ApiUnreachable, api.ApiConfigError) as exc:
        emit.warn(str(exc))
        return 1
    return 0


def run_record(args: argparse.Namespace) -> int:
    if args.state not in ("synced", "healthy", "failed", "rolled_back"):
        emit.warn("--state must be synced, healthy, failed or rolled_back")
        return 2
    body = {"state": args.state, "evidence": _json_list(args.evidence)}
    if args.note:
        body["note"] = args.note
    try:
        answer = api.client(args.url).post(f"v1/releases/{args.id}/record", body,
                                           idempotency_key=_idempotency_key(f"record:{args.id}", body))
    except (api.ApiError, api.ApiUnreachable, api.ApiConfigError) as exc:
        emit.warn(str(exc))
        return 1
    emit.result(answer if isinstance(answer, dict) else {"release": answer},
                _summary(answer) if isinstance(answer, dict) else None)
    return 0


def run_rollback(args: argparse.Namespace) -> int:
    body = {"toReleaseId": args.to}
    try:
        answer = api.client(args.url).post(f"v1/releases/{args.id}/rollback", body,
                                           idempotency_key=_idempotency_key(f"rollback:{args.id}", body))
    except (api.ApiError, api.ApiUnreachable, api.ApiConfigError) as exc:
        emit.warn(str(exc))
        return 1
    emit.result(answer if isinstance(answer, dict) else {"release": answer},
                _summary(answer) if isinstance(answer, dict) else None)
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser("release", help="submit and inspect deployment releases through the DK API")
    actions = parser.add_subparsers(dest="release_action", metavar="<action>", required=True)

    p = actions.add_parser("propose", help="record a release proposal for approval")
    p.add_argument("--repo", required=True, metavar="OWNER/NAME")
    p.add_argument("--environment", required=True)
    p.add_argument("--cluster", default="default")
    p.add_argument("--source-sha", required=True)
    p.add_argument("--image-digest", required=True)
    p.add_argument("--bundle-sha256", required=True)
    p.add_argument("--evidence", action="append", metavar="REF", help="evidence reference, repeat or JSON array")
    p.add_argument("--url", metavar="URL", help="DK API base URL (default: DK_API_URL or stored credential)")
    p.set_defaults(fn=run_propose)

    p = actions.add_parser("preflight", help="validate release inputs locally without calling the API")
    p.add_argument("--repo", required=True, metavar="OWNER/NAME")
    p.add_argument("--environment", required=True)
    p.add_argument("--cluster", default="default")
    p.add_argument("--source-sha", required=True)
    p.add_argument("--image-digest", required=True)
    p.add_argument("--bundle-sha256", required=True)
    p.add_argument("--evidence", action="append", metavar="REF", help="evidence reference, repeat or JSON array")
    p.set_defaults(fn=run_preflight)

    p = actions.add_parser("status", help="read one release or list releases")
    p.add_argument("id", nargs="?")
    p.add_argument("--url", metavar="URL")
    p.set_defaults(fn=run_status)

    p = actions.add_parser("record", help="record a live deployment state and evidence")
    p.add_argument("id")
    p.add_argument("--state", required=True)
    p.add_argument("--evidence", action="append", metavar="REF")
    p.add_argument("--note", metavar="TEXT")
    p.add_argument("--url", metavar="URL")
    p.set_defaults(fn=run_record)

    p = actions.add_parser("rollback", help="record a rollback request to a prior release")
    p.add_argument("id")
    p.add_argument("--to", required=True, metavar="RELEASE_ID")
    p.add_argument("--url", metavar="URL")
    p.set_defaults(fn=run_rollback)
