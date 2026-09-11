"""`events.py` — harness-runs delivery, gated on a live route probe (FR-017 / SC-012).

The harness sink is `POST /orgs/:orgId/harness/runs`
(`contracts/harness-runs-api.md`), a route the separate carbon monorepo plan
owns. Nothing in this feature is built against a sink that is not there: this
module's whole job is to KNOW whether the route exists — and to stay fully
inert while it does not. The delivery itself (re-validate at flush time → POST
→ journal/backoff, with the `Idempotency-Key: run_id` that makes a 409 count
as delivered) lives in `flush.py`; this module is the gate in front of it.

The gate (FR-017): a live probe POSTs the route with a deliberately invalid
bearer token and an empty body. Only a 404 proves the route is absent; a 401
(the route exists behind Clerk auth) — or any other status the route answers
with — proves it is there; and a network error proves nothing, so the gate
fails closed (no harness events until the route demonstrably exists).

The flush consults `harness_ready()` once per pass (the `harness_probe=`
argument of `flush` is the test seam): before the probe flips, a harness item
is deferred — never emitted, no attempt burned — and the exporter keeps
delivering on the outbox path. SC-012 asserts exactly this with a stubbed
probe: no harness events on 404, emit on 401.

Tags: `[BRKR]` `[IDMPT]` `[PRIVY]`.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from dkify.telemetry import consent

#: How long the probe waits for an answer. The probe runs inside the detached
#: flush, never on a command's path, so a hanging probe costs the flush
#: process time, not the user's command — the same posture as the POST
#: timeout in `flush.py`.
PROBE_TIMEOUT_S = 10.0

#: What `_probe_transport` returns when the API is unreachable (refused,
#: timed out, no route). The gate cannot prove the route exists, so it fails
#: closed — no harness events until the route demonstrably exists.
NETWORK_ERROR = 0

#: The probe body — the contract's `-d '{}'`. Empty on purpose: the probe is
#: asking "does this route exist?", and a deliberately invalid token makes the
#: answer a 401 (there, behind auth) or a 404 (not there at all).
PROBE_BODY = b"{}"

#: The deliberately invalid token the probe sends — never a real credential
#: (`[NOLOG]`): a real token would let the probe hit the route as a caller and
#: possibly mutate state, instead of asking whether it exists.
PROBE_AUTH = "Bearer dkify-probe"

#: The transport seam the probe drives: one POST, return the HTTP status (or
#: `NETWORK_ERROR` when the API cannot be reached).
ProbeTransport = Callable[[str], int]


def probe_url(endpoint: str, org_id: str) -> str:
    """The route the gate probes: `POST {endpoint}/orgs/{org_id}/harness/runs`.

    The configured events endpoint is the API base (`https://api.datakinetic.com`,
    `auth.DEFAULT_API_BASE`); the harness route is the contract's
    `/orgs/:orgId/harness/runs`. Trailing slashes are normalized so
    `"https://api.datakinetic.com/"` probes the same route as without.
    """
    return f"{endpoint.rstrip('/')}/orgs/{org_id}/harness/runs"


def _probe_transport(url: str) -> int:
    """POST the probe request with a deliberately invalid token (FR-017).

    `Authorization: Bearer dkify-probe` — an invalid token is the proof the
    gate wants: a 401 means the route exists behind Clerk auth, a 404 means it
    does not. Returns the HTTP status, or `NETWORK_ERROR` when the API cannot
    be reached at all (fail closed).
    """
    request = urllib.request.Request(
        url,
        data=PROBE_BODY,
        method="POST",
        headers={"Authorization": PROBE_AUTH, "Content-Type": "application/json", "User-Agent": f"dkify/{__import__('dkify').__version__}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT_S) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        return NETWORK_ERROR


def probe_harness_runs(
    endpoint: str,
    org_id: str,
    *,
    transport: ProbeTransport | None = None,
) -> bool:
    """Does `POST /orgs/:orgId/harness/runs` exist? (FR-017 / SC-012).

    404 → the route is absent — the sink is not there, so no harness events.
    `NETWORK_ERROR` → we cannot tell (the API is unreachable) — fail closed:
    no harness events until the route demonstrably exists.
    Any other status (401 behind Clerk, 403, 405, 429, 5xx…) → the route
    exists and answered; ready. The 401-not-404 answer is what the merge gate
    is defined on; `transport` is the seam tests stub instead of touching the
    network.
    """
    status = (transport or _probe_transport)(probe_url(endpoint, org_id))
    return status not in (404, NETWORK_ERROR)


def harness_ready(
    project_root: Path | None = None,
    *,
    transport: ProbeTransport | None = None,
) -> bool:
    """The readiness gate the flush consults for the `events` sink.

    The live probe answer for THIS project: the events endpoint and the tenant
    come from the consent config (`consent.telemetry_config`); when either is
    missing there is nothing to probe and nothing to emit, so the gate stays
    closed without touching the network. The flush calls this once per pass
    through its `harness_probe` seam; until it returns True, a harness item is
    deferred, never emitted (SC-012), and the exporter continues on the
    outbox path.
    """
    block = consent.telemetry_config(project_root)
    org_id = block.get("org_id")
    events_block = block.get("events")
    endpoint = (
        events_block.get("endpoint") if isinstance(events_block, Mapping) else None
    )
    if not org_id or not endpoint:
        return False
    return probe_harness_runs(str(endpoint), str(org_id), transport=transport)
