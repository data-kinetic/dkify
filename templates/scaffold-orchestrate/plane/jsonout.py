"""Single chokepoint for emitting the JSON result/error envelope to stdout.

Every CLI verb returns through here so the calling skill always gets exactly one
machine-readable object plus a contract-compliant exit code.
"""

from __future__ import annotations

import json
import sys

from .errors import PlaneError, EXIT_OK


def emit_ok(verb, result, *, feature=None, rate=None, dry_run=False):
    """Print a success envelope and return EXIT_OK."""
    payload = {
        "ok": True,
        "verb": verb,
        "feature": feature,
        "dry_run": dry_run,
        "result": result,
    }
    if rate is not None:
        payload["rate"] = rate
    _write(payload)
    return EXIT_OK


def emit_error(verb, err, *, feature=None, partial=None):
    """Print an error envelope and return the error's contract exit code."""
    if isinstance(err, PlaneError):
        error = err.to_dict()
        code = err.exit_code
    else:  # unexpected — wrap it so the skill still gets structured output
        error = {
            "kind": "unexpected",
            "message": str(err),
            "http_status": None,
            "retryable": False,
            "local_ref": None,
            "plane_id": None,
        }
        code = 6
    payload = {"ok": False, "verb": verb, "feature": feature, "error": error}
    if partial:
        payload["partial"] = partial
    _write(payload)
    return code


def _write(payload):
    json.dump(payload, sys.stdout, indent=2, default=str)
    sys.stdout.write("\n")
    sys.stdout.flush()
