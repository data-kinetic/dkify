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

Sink readiness is a second gate. `harness-events` is SEALED here — it must not
be reached until `events.py` (T025) opens it behind a live probe showing
`POST /orgs/:orgId/harness/runs` returns 401, never 404 (FR-017 / SC-012).
Until then a harness item is deferred (no attempt burned) and the exporter
keeps queueing — exactly "the exporter continues on the outbox path until the
probe flips". The `otlp-send` sink is ready but stays off by consent until
dk-alchemy#1597 (A-1); its transport is delivered and tested against a stubbed
sink.

Transport is a plain `urllib.request` POST — the same seam the mesh backend
uses, and the one the exporter's SC-007 test proves is off the command's path
(egress lives here, in the detached process). Every flush test drives the
transport through the `transport=` seam or by monkeypatching
`urllib.request.urlopen` — no socket is ever opened in the suite.

Tags: `[DETCH]` `[BRKR]` `[ZVAL]` `[IMMUT]` `[AUDIT]` `[PRIVY]`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from dkify import auth
from dkify.ledger.schema import utc_now
from dkify.telemetry import consent
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.spans import SpanRecord, spans_from_run
from dkify.telemetry.validate import validate_payload

#: Where the sent journal lives (`data-model.md` SentJournalEntry) — append-only.
JOURNAL_REL = Path(".dk") / "telemetry" / "sent.jsonl"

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

#: Sink readiness (FR-017 / SC-012). `otlp` is ready — its egress is governed
#: by the consent gate and stays off until dk-alchemy#1597. `events` is SEALED
#: here: it must not be reached until `events.py` (T025) opens it behind a live
#: 401-not-404 probe, so a harness item is deferred (never emitted) until then.
_SINK_READY: dict[str, bool] = {
    "otlp": True,
    "events": False,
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
Transport = Callable[[OutboxItem, Mapping[str, Any], list[SpanRecord]], int]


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


def _canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    """The deterministic serialization the journal's sha/bytes are measured on.

    `json.dumps(..., indent=2, sort_keys=True)` — the exact shape the outbox
    payload file is written with (T019), so the sha a sink accepted can be
    re-derived by `telemetry audit` from the projection alone (NFR-001/SC-011).
    """
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def _authorization(item: OutboxItem) -> str:
    """The sink's `Authorization` header value, or "" when nothing is configured.

    `harness-events` → the Clerk bearer (the `auth.load()` profile /
    `DK_API_TOKEN`). `otlp-send` → the OTLP HTTP Basic pair (FR-015 / D007,
    `auth.otlp_credential()`). Never logged (`[NOLOG]`).
    """
    if item.kind == "otlp-send":
        credential = auth.otlp_credential()
        if credential is None:
            return ""
        raw = f"{credential.username}:{credential.password}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")
    profile = auth.load()
    if profile is None or not profile.token:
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
        body = json.dumps([s.to_dict() for s in spans], sort_keys=True).encode("utf-8")
    else:  # harness-events
        body = _canonical_bytes(payload)
    headers: dict[str, str] = {"Content-Type": "application/json"}
    authorization = _authorization(item)
    if authorization:
        headers["Authorization"] = authorization
    if item.kind == "harness-events":
        headers["Idempotency-Key"] = item.run_id
    return body, headers


def post_to_sink(
    item: OutboxItem,
    payload: Mapping[str, Any],
    spans: list[SpanRecord],
) -> int:
    """POST one item to its sink; returns the HTTP status (or `NETWORK_ERROR`).

    The seam every flush test drives: production uses `urllib.request.urlopen`;
    tests inject a stub via `flush(..., transport=…)` or monkeypatch
    `urllib.request.urlopen` directly — no test touches the network. A 2xx
    comes back as its code; an `HTTPError` comes back as its code (so the
    backoff can retry a 503 while dead-lettering a 400); any transport failure
    (unreachable, refused, timeout) comes back as `NETWORK_ERROR`, which the
    state machine retries on the outbox schedule.
    """
    body, headers = _wire(item, payload, spans)
    request = urllib.request.Request(
        item.endpoint, data=body, method="POST", headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=POST_TIMEOUT_S) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        return NETWORK_ERROR


# ---------- the journal (`[IMMUT]`; T022 formalizes the module + audit) --------


def _journal_append(
    root: Path, item: OutboxItem, payload_bytes: bytes, status: int, at: datetime
) -> Path:
    """Append ONE delivered line to `.dk/telemetry/sent.jsonl` — append-only.

    The audit trail (FR-014): the `data-model.md` SentJournalEntry fields — ts,
    kind, run_id, `payload_sha256` (of the exact canonical payload bytes),
    bytes, endpoint, http_status. A line is written exactly once per delivered
    item and never rewritten or deleted (`[IMMUT]`); `telemetry audit <run_id>`
    re-renders the payload from the projection and compares against the
    recorded sha (SC-011).
    """
    journal = Path(root) / JOURNAL_REL
    journal.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": at.isoformat(),
        "kind": item.kind,
        "run_id": item.run_id,
        "payload_sha256": hashlib.sha256(payload_bytes).hexdigest(),
        "bytes": len(payload_bytes),
        "endpoint": item.endpoint,
        "http_status": status,
    }
    with journal.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return journal


def _delete_item(outbox: Outbox, item: OutboxItem) -> None:
    """Remove a delivered item — both files; already gone is success."""
    for name in (outbox.path(item.run_id), outbox.meta_path(item.run_id)):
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
    quiet: bool,
) -> _Outcome:
    """One due item through the delivery state machine (`data-model.md`).

    Order is load-bearing: consent and sink readiness are checked BEFORE the
    payload is even read, so a dormant, sealed, or kill-switched project has
    zero egress side effects on the flush path (SC-009, FR-017).
    """
    # The CURRENT consent gate, per sink (FR-011): a sink the user has turned
    # off never egresses, and its items simply wait — deferral is not a
    # delivery failure, so no attempt is burned.
    sink = _KIND_SINK.get(item.kind)
    if sink is None or not consent.enabled(root, sink=sink):
        return "deferred"
    if not _SINK_READY.get(sink, False):
        return "deferred"  # events is sealed until the T025 probe flips (FR-017)

    payload = outbox.load_payload(item.run_id)
    if payload is None:
        return "deferred"  # not a complete item in the worklist anyway

    # SC-008: re-validate at flush time, the last local choke point before the
    # wire. Nothing unvalidated egresses — and a payload that no longer passes
    # is a client bug retrying cannot fix, so it dead-letters immediately.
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
    spans = spans_from_run(payload, remote_hash=item.remote_hash)
    status = transport(item, payload, spans)

    if _delivered(status):
        _journal_append(root, item, _canonical_bytes(payload), status, at)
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


def flush(
    project_root: Path | str,
    *,
    now: datetime | None = None,
    transport: Transport | None = None,
    quiet: bool = False,
) -> FlushResult:
    """Deliver every due outbox item, then report what happened.

    This is the detached loop `export_run` spawns (`dkify telemetry flush
    --quiet`; T023 wires the CLI command). Order of operations:

      1. **kill switch first** (SC-009) — `DK_TELEMETRY=0` returns an empty
         result BEFORE the outbox is even read: zero reads, zero writes, zero
         egress, even in the detached process;
      2. **the due worklist** (`Outbox.due(now)`) — each item through
         `_flush_item`: consent gate, sink readiness, re-validate, POST,
         journal+delete, or backoff, or dead-letter.

    `now` and `transport` are the determinism seams: every timestamp (backoff
    schedule, journal `ts`) is computed from `now`, never wall time, and the
    transport is injectable so tests drive the whole state machine without a
    socket. One pass, no clock mocking, no network in the suite.
    """
    root = Path(project_root)
    if consent.kill_switch_on():
        return FlushResult()

    at = utc_now() if now is None else now
    use = transport if transport is not None else post_to_sink
    outbox = Outbox(root)
    result = FlushResult()
    for item in outbox.due(at):
        result.record(_flush_item(outbox, root, item, at, transport=use, quiet=quiet))
    return result
