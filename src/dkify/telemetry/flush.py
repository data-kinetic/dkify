"""`flush.py` — the detached delivery loop that moves outbox items to their sink.

The egress half of the export path (US-6 / FR-009 / FR-010). The exporter
(`export_run`, T020) scrubs → validates → writes the outbox → spawns
`dkify telemetry flush --quiet`; THIS module is that detached flush. It walks
the outbox's due items and runs each one through the delivery state machine
(`data-model.md` OutboxItem):

  pending → POST → 2xx (or 409): journal + delete
                 → 400/422 (client validation): dead-letter immediately
                 → other failure: backoff (1m → 5m → 30m → 2h → 12h)
                 → exhausted: outbox/dead/ + one log line (FR-009 `[BRKR]`)

Nothing egresses unvalidated (SC-008): every payload is re-validated against
the same hand-rolled guard the exporter used, at flush time, the last local
choke point before the wire. An item whose payload fails (or a sink that
answers 400/422) is dead-lettered on sight — retrying cannot fix it.

The flush honors the CURRENT consent gate (FR-011/12): `DK_TELEMETRY=0` is
checked before the outbox is even read (SC-009 — even the detached flush is
suppressed), and each item's sink is re-checked against the three-key gate, so
a sink the user has since turned off never egresses and its items simply wait.

Sink readiness is a second gate (FR-017 / SC-012). `harness-events` is never
reached until `events.py`'s live probe shows `POST /orgs/:orgId/harness/runs`
exists (401, never 404): the flush consults the probe once per pass, and a
harness item is deferred (no attempt burned) while it says not-ready — the
exporter keeps queueing, exactly "continues on the outbox path until the probe
flips". The `otlp-send` sink is readiness-unrestricted but stays off by consent
until dk-alchemy#1597 (A-1); its transport is delivered and tested against a
stubbed sink.

Transport is a plain `urllib.request` POST — the same seam the mesh backend
uses, and the one the exporter's SC-007 test proves is off the command's path
(egress lives here, in the detached process). Every flush test drives the
transport through the `transport=` seam or by monkeypatching
`urllib.request.urlopen` — no socket is ever opened in the suite.

Tags: `[DETCH]` `[BRKR]` `[ZVAL]` `[IMMUT]` `[AUDIT]` `[PRIVY]`.
"""

from __future__ import annotations

import base64
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from dkify import auth, __version__
from dkify.run_sync import envelope, valid_receipt, _validate, sync_schema, run_projection_schema
from dkify.ledger.schema import utc_now
from dkify.telemetry import consent, events, journal
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.spans import SpanRecord, spans_from_run
from dkify.telemetry.validate import validate_payload

#: The transport timeout. A hung endpoint must never delay a COMMAND (SC-007);
#: this flush runs detached in its own session, so the timeout bounds the flush
#: process, never the command that queued the item.
POST_TIMEOUT_S = 10.0

#: "No status" — the transport could not reach the sink at all (unreachable,
#: refused, timed out). The item retries on the outbox backoff.
NETWORK_ERROR = 0

#: Outbox kind → consent sink name (the reverse of the exporter's `_SINK_KINDS`).
_KIND_SINK: dict[str, str] = {
    "otlp-send": "otlp",
    "harness-events": "events",
}

#: Client-side validation statuses — dead-letter immediately; retrying cannot
#: fix a body the sink refuses on sight (the harness contract's 400 rule).
_VALIDATION_STATUSES = frozenset({400, 422})

#: Idempotency de-dupe (harness contract): a 409 means the sink already stored
#: this run (the `Idempotency-Key: run_id` made a replay arrive as a duplicate),
#: which counts as delivered.
_IDEMPOTENT_ALREADY = 409

#: What `_flush_item` can report for one item.
_Outcome = Literal["delivered", "dead-lettered", "deferred", "retried"]

#: The transport seam: POST one item, return the HTTP status (or `NETWORK_ERROR`).
@dataclass(frozen=True)
class DeliveryResponse:
    status: int
    body: Any = None


Transport = Callable[[OutboxItem, Mapping[str, Any], list[SpanRecord]], int | DeliveryResponse]


@dataclass
class FlushResult:
    """What one flush pass did — the surface `telemetry status` (T023) reads.

    Counts, not details: a flush is a background pass over a queue, and the
    interesting numbers are how many items left, how many gave up, and how
    many are waiting.
    """

    delivered: int = 0
    dead_lettered: int = 0
    deferred: int = 0
    retried: int = 0

    @property
    def total(self) -> int:
        """Every item the pass touched — delivered, dead-lettered, deferred or retried."""
        return self.delivered + self.dead_lettered + self.deferred + self.retried

    def record(self, outcome: _Outcome) -> None:
        """Tally one item's outcome."""
        if outcome == "delivered":
            self.delivered += 1
        elif outcome == "dead-lettered":
            self.dead_lettered += 1
        elif outcome == "deferred":
            self.deferred += 1
        elif outcome == "retried":
            self.retried += 1


# ---------- the wire ----------


def _authorization(item: OutboxItem) -> str:
    """The sink's `Authorization` header value, or "" when nothing is configured.

    `harness-events` → the Clerk bearer (the `auth.load()` profile /
    `DK_API_TOKEN`). `otlp-send` → the OTLP HTTP Basic pair (FR-015 / D007,
    `auth.otlp_credential()`). Never logged (`[NOLOG]`).
    """
    if item.org_id:
        from urllib.parse import quote
        try:
            base = auth.normalize_api_base(item.api_base)
        except (ValueError, RuntimeError):
            return ""
        expected = (f"{base}/orgs/{quote(item.org_id, safe='')}/runs/sync" if item.kind == "harness-events"
                    else base if base.endswith("/v1/traces") else f"{base}/v1/traces")
        if item.endpoint != expected:
            return ""
    if item.kind == "otlp-send":
        credential = auth.otlp_credential()
        if credential is None:
            return ""
        if item.org_id:
            import hashlib
            if not item.credential_subject or hashlib.sha256(credential.username.encode()).hexdigest() != item.credential_subject:
                return ""
        raw = f"{credential.username}:{credential.password}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")
    # This runs unattended under launchd, where an expired token has nobody to
    # notice it. Any failure returns "" exactly as the no-profile branch does — a
    # flush must never raise.
    try:
        profile = auth.active_credential(item.profile) if item.org_id else auth.active_credential()
    except Exception:  # noqa: BLE001
        profile = None
    if profile is None or not profile.token or getattr(profile, "expired", False):
        return ""
    if item.org_id and (profile.org_id != item.org_id or profile.api_base.rstrip('/') != item.api_base):
        return ""
    return "Bearer " + profile.token


def _wire(
    item: OutboxItem, payload: Mapping[str, Any], spans: list[SpanRecord]
) -> tuple[bytes, dict[str, str]]:
    """The POST body and headers for one item — the sink seam's contract.

    `otlp-send` carries the projected trace (the derived spans). `harness-events`
    carries the scrubbed run record itself, with `Idempotency-Key: run_id` so a
    replay is a 409, which the journal treats as delivered (at-least-once).
    """
    if item.kind == "otlp-send":
        from dkify.telemetry.otlp import encode
        body = json.dumps(encode(spans), allow_nan=False).encode("utf-8")
    else:  # harness-events
        body = journal.canonical_bytes(payload)
    headers: dict[str, str] = {"Content-Type": "application/json", "User-Agent": f"dkify/{__version__}"}
    authorization = _authorization(item)
    if authorization:
        headers["Authorization"] = authorization
    if item.kind == "harness-events":
        headers["Idempotency-Key"] = item.mutation_id or item.run_id
    return body, headers


def post_to_sink(
    item: OutboxItem,
    payload: Mapping[str, Any],
    spans: list[SpanRecord],
) -> DeliveryResponse:
    """POST one item to its sink; returns the HTTP status (or `NETWORK_ERROR`).

    The seam every flush test drives: production uses `urllib.request.urlopen`;
    tests inject a stub via `flush(..., transport=…)` or monkeypatch
    `urllib.request.urlopen` directly — no test touches the network. A 2xx
    comes back as its code; an `HTTPError` comes back as its code (so the
    backoff can retry a 503 while dead-lettering a 400); any transport failure
    (unreachable, refused, timeout) comes back as `NETWORK_ERROR`, which the
    state machine retries on the outbox schedule.
    """
    if not item.org_id or not _authorization(item):
        return DeliveryResponse(401)
    body, headers = _wire(item, payload, spans)
    request = urllib.request.Request(
        item.endpoint, data=body, method="POST",
        headers={key: value for key, value in headers.items() if key != "Authorization"}
    )
    request.add_unredirected_header("Authorization", headers["Authorization"])
    try:
        with urllib.request.urlopen(request, timeout=POST_TIMEOUT_S) as response:
            raw = response.read()
            try:
                parsed = json.loads(raw) if raw else {}
            except (ValueError, UnicodeDecodeError):
                parsed = None
            return DeliveryResponse(int(response.status), parsed)
    except urllib.error.HTTPError as exc:
        return DeliveryResponse(int(exc.code))
    except (urllib.error.URLError, TimeoutError, OSError):
        return DeliveryResponse(NETWORK_ERROR)


# ---------- the journal (`[IMMUT]`; journal.py owns the append + audit) -------


def _delete_item(outbox: Outbox, item: OutboxItem) -> None:
    """Remove a delivered item — both files; already gone is success."""
    for name in (outbox.path(item.delivery_id), outbox.meta_path(item.delivery_id)):
        try:
            name.unlink()
        except FileNotFoundError:
            pass


def _dead_letter(outbox: Outbox, item: OutboxItem, reason: str) -> None:
    """Move an item to `outbox/dead/` and emit THE one log line (FR-009).

    Emitted unconditionally — quiet or not: a dead-letter is an event a human
    may need to find, and one line is what they get, not a retry-noise stack.
    """
    sys.stderr.write(outbox.dead_letter(item, reason=reason) + "\n")


def _status_line(line: str, *, quiet: bool) -> None:
    """Chatter the detached `--quiet` flush suppresses.

    Dead-letter lines are not chatter — they bypass `quiet` in `_dead_letter`.
    """
    if not quiet:
        sys.stderr.write(line + "\n")


# ---------- the state machine ----------


def _delivered(status: int) -> bool:
    """2xx, or the idempotency de-dupe 409 (the sink already has this run)."""
    return 200 <= status < 300 or status == _IDEMPOTENT_ALREADY


def _flush_item(
    outbox: Outbox,
    root: Path,
    item: OutboxItem,
    at: datetime,
    *,
    transport: Transport,
    sink_ready: Callable[[str], bool],
    quiet: bool,
) -> _Outcome:
    """One due item through the delivery state machine (`data-model.md`).

    Order is load-bearing: consent and sink readiness are checked BEFORE the
    payload is even read, so a dormant, probe-gated, or kill-switched project
    has zero egress side effects on the flush path (SC-009, FR-017).
    """
    # The CURRENT consent gate, per sink (FR-011): a sink the user has turned
    # off never egresses, and its items simply wait — deferral is not a
    # delivery failure, so no attempt is burned.
    sink = _KIND_SINK.get(item.kind)
    if sink is None or not consent.enabled(root, sink=sink):
        return "deferred"
    # Sink readiness (FR-017 / SC-012): `events` waits on the live probe —
    # `events.py`'s 401-not-404 gate decides per flush pass whether the
    # harness route exists. Until it flips, a harness item is deferred: no
    # attempt burned, and the outbox keeps the exporter's queue alive.
    if not item.org_id and not sink_ready(sink):
        return "deferred"

    payload = outbox.load_payload(item.delivery_id)
    if payload is None:
        return "deferred"  # not a complete item in the worklist anyway

    # SC-008: re-validate at flush time, the last local choke point before the
    # wire. Nothing unvalidated egresses — and a payload that no longer passes
    # is a client bug retrying cannot fix, so it dead-letters immediately.
    if item.org_id:
        from dkify.run_sync import content_hash
        expected = payload.get("run") if item.kind == "harness-events" else payload
        violations = _validate(payload, sync_schema(), "envelope") if item.kind == "harness-events" else _validate(payload, run_projection_schema())
        try:
            if content_hash(expected) != item.content_hash:
                violations.append("queued content hash mismatch")
        except (ValueError, TypeError):
            violations.append("queued content cannot be canonicalized")
    else:
        violations = validate_payload(payload)
    if violations:
        _dead_letter(
            outbox,
            item,
            "payload failed re-validation after export: " + "; ".join(violations),
        )
        return "dead-lettered"

    # The projected trace (T007): root `dk.run` + one `dk.gate` per gate.
    # `remote_hash` comes from the sidecar — the raw remote never appears here.
    projected = payload.get("run", payload)
    spans = spans_from_run(projected, remote_hash=item.remote_hash)
    try:
        response = transport(item, payload, spans)
    except (ValueError, OSError):
        response = DeliveryResponse(0)
    status = response.status if isinstance(response, DeliveryResponse) else response
    if item.org_id:
        if item.kind == "harness-events":
            acknowledged = isinstance(response, DeliveryResponse) and status in (200, 201) and valid_receipt(response.body, payload)
        else:
            partial = response.body.get("partialSuccess", {}) if isinstance(response, DeliveryResponse) and isinstance(response.body, dict) else None
            acknowledged = (isinstance(response, DeliveryResponse) and status == 200
                            and isinstance(response.body, dict) and set(response.body) <= {"partialSuccess"}
                            and isinstance(partial, dict) and str(partial.get("rejectedSpans", 0)) == "0")
    else:
        acknowledged = _delivered(status)  # compatibility for old injected transports; real transport refuses unbound items

    if acknowledged:
        if item.org_id:
            if item.kind == "otlp-send":
                from dkify.telemetry.otlp import encode
                sent_bytes = json.dumps(encode(spans), allow_nan=False).encode("utf-8")
            else:
                sent_bytes = journal.canonical_bytes(payload)
        else:
            sent_bytes = journal.canonical_bytes(payload)
        receipt = None
        if item.org_id and isinstance(response, DeliveryResponse):
            if item.kind == "harness-events":
                fields = ("schema", "id", "mutation_id", "run_id", "content_hash", "stored", "replayed")
                receipt = {key: response.body[key] for key in fields}
            else:
                receipt = {"accepted": True, "rejected_spans": 0}
        journal.append(root, item, sent_bytes, status, at, receipt=receipt)
        _delete_item(outbox, item)
        _status_line(
            f"telemetry: delivered run {item.run_id} ({item.kind}, http {status})",
            quiet=quiet,
        )
        return "delivered"

    # A client-side validation answer — retrying cannot fix it (FR-009 / the
    # harness contract's 400 rule). Every other 4xx/5xx retries below.
    if status in _VALIDATION_STATUSES:
        _dead_letter(
            outbox, item, f"http {status} validation error; retrying cannot fix it"
        )
        return "dead-lettered"

    # Backoff (FR-009): record the failure; the outbox reschedules at
    # 1m → 5m → 30m → 2h → 12h. On the eighth failure it returns None and the
    # item goes to `outbox/dead/` with its one log line.
    rescheduled = outbox.record_failure(item, at)
    if rescheduled is None:
        reason = f"http {status}" if status else "transport failure"
        _dead_letter(outbox, item, f"{reason} after exhausting the retry schedule")
        return "dead-lettered"

    _status_line(
        f"telemetry: run {item.run_id} attempt {rescheduled.attempts} failed "
        f"(http {status}); next try {rescheduled.next_attempt_at}",
        quiet=quiet,
    )
    return "retried"


# ---------- the loop ----------


def _flush(
    project_root: Path | str,
    *,
    now: datetime | None = None,
    transport: Transport | None = None,
    harness_probe: Callable[[Path], bool] | None = None,
    capability_probe: Callable[[Path, OutboxItem], bool] | None = None,
    quiet: bool = False,
) -> FlushResult:
    """Deliver every due outbox item, then report what happened.

    This is the detached loop `export_run` spawns (`dkify telemetry flush
    --quiet`; T023 wires the CLI command). Order of operations:

      1. **kill switch first** (SC-009) — `DK_TELEMETRY=0` returns an empty
         result BEFORE the outbox is even read: zero reads, zero writes, zero
         egress, even in the detached process;
      2. **the due worklist** (`Outbox.due(now)`) — each item through
         `_flush_item`: consent gate, sink readiness (the harness probe,
         FR-017), re-validate, POST, journal+delete, or backoff, or
         dead-letter.

    `now`, `transport` and `harness_probe` are the determinism seams: every
    timestamp (backoff schedule, journal `ts`) is computed from `now`, never
    wall time, and the two network seams — `transport` for deliveries,
    `harness_probe` for the FR-017 sink-readiness probe — are injectable so
    tests drive the whole state machine (and the 404/401 answers) without a
    socket. One pass, no clock mocking, no network in the suite.
    """
    root = Path(project_root)
    if consent.kill_switch_on():
        return FlushResult()

    at = utc_now() if now is None else now
    use = transport if transport is not None else post_to_sink
    outbox = Outbox(root)
    result = FlushResult()

    # FR-017/SC-012: the harness route is the one readiness-gated sink. The
    # probe is a network call, so it is answered at most ONCE per pass, and
    # only when a harness item actually needs the answer (the probe is never
    # consulted for an `otlp`-only pass). `otlp` is readiness-unrestricted:
    # its egress is already governed by the consent gate alone.
    probe = harness_probe if harness_probe is not None else events.harness_ready
    probed = False
    harness_ready_value = False

    def sink_ready(sink: str) -> bool:
        nonlocal probed, harness_ready_value
        if sink != "events":
            return True
        if not probed:
            harness_ready_value = probe(root)
            probed = True
        return harness_ready_value

    capability_results = {}
    for item in outbox.due(at):
        if item.org_id:
            block = consent.telemetry_config(root)
            sink = _KIND_SINK[item.kind]
            configured_endpoint = str((block.get(sink) or {}).get("endpoint") or "").rstrip('/')
            if (block.get("org_id") != item.org_id or str(block.get("profile") or "default") != item.profile
                    or configured_endpoint != item.api_base or not consent.enabled(root, sink=sink)):
                result.deferred += 1
                continue
            if item.kind == "harness-events":
                binding = (item.org_id, item.profile, item.api_base)
                if binding not in capability_results:
                    capability_results[binding] = (capability_probe or capabilities_ready)(root, item)
                if not capability_results[binding]:
                    result.deferred += 1
                    continue
        elif transport is None:
            result.deferred += 1
            _status_line("telemetry: legacy unbound delivery retained; re-export from its original org/profile", quiet=quiet)
            continue
        result.record(
            _flush_item(
                outbox, root, item, at, transport=use, sink_ready=sink_ready, quiet=quiet
            )
        )
    return result


def capabilities_ready(root: Path, item: OutboxItem) -> bool:
    from urllib.parse import quote
    from dkify.telemetry import probes
    authorization = _authorization(item)
    status, body = 0, None
    if authorization:
        request = urllib.request.Request(f"{item.api_base}/orgs/{quote(item.org_id, safe='')}/capabilities",
                  headers={"User-Agent": f"dkify/{__version__}"})
        request.add_unredirected_header("Authorization", authorization)
        try:
            with urllib.request.urlopen(request, timeout=POST_TIMEOUT_S) as response:
                status = response.status
                body = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            status = exc.code
        except (OSError, ValueError):
            pass
    ready = (status == 200 and isinstance(body, dict) and body.get("schema") == "dk.capabilities.v1"
             and body.get("orgId") == item.org_id and isinstance(body.get("schemas"), list)
             and "dk.run.sync.v1" in body["schemas"]
             and isinstance(body.get("capabilities"), dict) and body["capabilities"].get("runSync") is True)
    probes.record(root, org_id=item.org_id, endpoint=item.api_base, status=status, ready=ready,
                  detail="compatible" if ready else "credentials or compatible runSync capability unavailable")
    return ready


def flush(project_root: Path | str, **kwargs) -> FlushResult:
    """Serialize journal/deletion and replay within one project. [NOLOG]"""
    if consent.kill_switch_on():
        return FlushResult()
    import fcntl
    root = Path(project_root)
    lock_path = root / ".dk" / "telemetry" / "flush.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return FlushResult()
        try:
            return _flush(root, **kwargs)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
