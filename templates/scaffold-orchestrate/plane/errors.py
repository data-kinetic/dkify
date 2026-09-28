"""Error hierarchy + exit-code signalling.

Exit codes are part of the contract with the calling skill (mirrors the dk.linear
shell scripts): the skill can branch on pass/fail without parsing JSON.

    0  ok
    1  unknown work-item reference (`link`, `ref`)
    2  bad args
    3  config / binding problem
    4  auth failure
    5  rate-limited after retry budget exhausted
    6  remote / server error
    7  conflict that needs a human
"""

from __future__ import annotations

EXIT_OK = 0
EXIT_UNKNOWN_REF = 1
EXIT_BAD_ARGS = 2
EXIT_CONFIG = 3
EXIT_AUTH = 4
EXIT_RATE_LIMIT = 5
EXIT_REMOTE = 6
EXIT_CONFLICT = 7


class PlaneError(Exception):
    """Base error. `kind` is the machine-readable category in the JSON envelope."""

    kind = "error"
    exit_code = EXIT_REMOTE
    retryable = False

    def __init__(self, message, *, http_status=None, local_ref=None, plane_id=None):
        super().__init__(message)
        self.message = message
        self.http_status = http_status
        self.local_ref = local_ref
        self.plane_id = plane_id

    def to_dict(self):
        return {
            "kind": self.kind,
            "message": self.message,
            "http_status": self.http_status,
            "retryable": self.retryable,
            "local_ref": self.local_ref,
            "plane_id": self.plane_id,
        }


class BadArgsError(PlaneError):
    kind = "bad_args"
    exit_code = EXIT_BAD_ARGS


class ConfigError(PlaneError):
    kind = "config"
    exit_code = EXIT_CONFIG


class BindingError(ConfigError):
    kind = "binding"


class AuthError(PlaneError):
    kind = "auth"
    exit_code = EXIT_AUTH


class BadRequestError(PlaneError):
    """A 400 / invalid fields|expand — an integration bug, never retried."""

    kind = "bad_request"
    exit_code = EXIT_REMOTE


class NotFoundError(PlaneError):
    kind = "not_found"
    exit_code = EXIT_REMOTE


class UnknownRefError(PlaneError):
    """A `<PROJECT>-<seq>` or work-item id the bound project does not have."""

    kind = "unknown_ref"
    exit_code = EXIT_UNKNOWN_REF


class RateLimitError(PlaneError):
    kind = "rate_limited"
    exit_code = EXIT_RATE_LIMIT
    retryable = True


class ServerError(PlaneError):
    kind = "server"
    exit_code = EXIT_REMOTE
    retryable = True


class ConflictError(PlaneError):
    kind = "conflict"
    exit_code = EXIT_CONFLICT


class UnmappedRefused(ConflictError):
    """`push` under `stage_items: link-only` found a stage or epic with no linked Plane
    item. It writes nothing (dry run included) until a person links it: exit 7,
    conflict-needs-human. `result` is the push report, whose `report.unmapped_remedy`
    names the `plane-cli link` to run for each ref."""

    kind = "unmapped"

    def __init__(self, message, *, result):
        super().__init__(message)
        self.result = result


class DryRunViolation(PlaneError):
    """Raised if a mutation is attempted while --dry-run is active. A programming
    guard, not a user-facing condition — it means a code path tried to write under
    a read-only run."""

    kind = "dry_run_violation"
    exit_code = EXIT_CONFIG


class DoneStateRefused(ConfigError):
    """A write asked for a state in Plane's completed group. Only the validator
    (DKOSPLAT-57) moves work to Done; dkify writes Verifying. Raised before the
    request, so nothing is written."""

    kind = "done_state_refused"
