"""`exporter.py` — the command-end hook that makes egress detached (US-6 / FR-010).

`export_run()` is what "export happens after my command finishes" means in
practice. The ledger calls it the moment a run record is finalized (every
`Ledger.save()` with `ended_at` set, whichever pipeline wrote it), and it does
four things, in this order:

  1. **consent first** (FR-011/12): `DK_TELEMETRY=0` short-circuits before the
     config is even read (SC-009), and the three-key gate
     (`telemetry.enabled` + `telemetry.org_id` + the sink's own `enabled`)
     decides whether there is anything to queue at all — a dormant project
     gets zero side effects, not an outbox full of nothing;
  2. **scrub → validate** (`[ZVAL]`): the total-whitelist projection
     (`project.scrub_run`) and the hand-rolled schema guard
     (`validate.validate_payload`); a payload that violates the contract is
     NOT queued — it is a bug to surface (one stderr line), never a payload
     to deliver;
  3. **write the outbox**: one item per run (`outbox.Outbox.write`) — the
     scrubbed payload plus its `<run_id>.meta.json` sidecar, carrying the
     `remote_hash` computed once here and the consented sink's endpoint;
  4. **spawn the flush**: `dkify telemetry flush --quiet` DETACHED
     (`start_new_session=True`, stdio devnulled), so a hung endpoint can
     never cost the command more than the spawn itself (SC-007 / FR-010).

There is no in-process network call in this module — the flush owns transport,
this module owns durable queueing. Errors are reported on stderr and never
raised into the run path: telemetry is a consumer of the ledger, and egress is
off the command's critical path in failure as in success.

Tags: `[DETCH]` `[PRIVY]` `[ZVAL]`.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dkify.ledger.schema import Run, utc_now
from dkify.telemetry import consent
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.project import scrub_run
from dkify.telemetry.remote import remote_hash, repo_remote
from dkify.telemetry.validate import validate_payload

#: The detached flush this module spawns (T023 wires the CLI command itself).
#: ONE spawn per export, never one per item — the flush's job is the queue,
#: not any single delivery.
FLUSH_ARGV: tuple[str, ...] = ("dkify", "telemetry", "flush", "--quiet")

#: consent sink name → outbox kind (the queue's `KINDS` contract, T019).
_SINK_KINDS: dict[str, str] = {
    "otlp": "otlp-send",
    "events": "harness-events",
}


def _spawn_flush(project_root: Path) -> None:
    """Start the detached flush: its own session, stdio devnulled.

    The parent returns immediately after `Popen` — the child lives (or hangs)
    in its own session, which is the whole point (FR-010, SC-007). If the
    binary cannot be spawned the outbox simply keeps its items for a later
    flush; one stderr line is the report, and nothing is lost (at-least-once).
    """
    try:
        subprocess.Popen(
            list(FLUSH_ARGV),
            cwd=str(project_root),
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        sys.stderr.write(
            f"telemetry: could not spawn detached flush: {exc}; "
            "outbox items will wait for a later flush\n"
        )


def export_run(run: Run | Mapping[str, Any], project_root: Path) -> int:
    """Queue one finalized run for telemetry delivery; returns items written.

    Zero side effects for a dormant or kill-switched project (`0`): no outbox
    directory, no files, no spawn (SC-009, FR-011). With consent granted, the
    exported payload is EXACTLY the scrubbed, validated `dk.run.v1` document
    the flush will re-validate before any egress (T021) — the outbox write is
    the queueing step, never the sending step (`[DETCH]`).

    One item per run: the outbox is keyed by `run_id` (payload +
    `<run_id>.meta.json`, T019), so the first consented sink in canonical
    `consent.SINKS` order gets the item and the loop stops. Today exactly one
    sink is ever consented at once (`telemetry enable` turns on `events`;
    `otlp` stays off until dk-alchemy#1597), so the one-item contract is the
    honest shape of the queue — supporting two live sinks per run is a queue
    keying change, not an exporter change.
    """
    root = Path(project_root)

    # 1. The kill switch, BEFORE the config is read (FR-012 / SC-009).
    if consent.kill_switch_on():
        return 0

    block = consent.telemetry_config(root)
    if not block.get("enabled") or not block.get("org_id"):
        return 0

    # 2. Scrub, then validate — nothing unvalidated is ever queued (`[ZVAL]`).
    payload = scrub_run(run)
    violations = validate_payload(payload)
    if violations:
        sys.stderr.write(
            f"telemetry: run {payload.get('run_id')!r} does not project to a "
            f"valid payload; nothing queued: {'; '.join(violations)}\n"
        )
        return 0

    # 3. The repo identity, hashed ONCE at export (T005); the raw URL never
    #    appears in the item, the payload, or the journal — only this digest
    #    rides in the sidecar (FR-005). A repo with no origin remote hashes
    #    the empty string: "no remote" is one shared, honest identity.
    url = repo_remote(root)
    rhash = remote_hash(url) if url is not None else remote_hash("")

    written = 0
    outbox = Outbox(root)
    for sink in consent.SINKS:  # canonical order: otlp, then events
        if not consent.sink_enabled(block, sink):
            continue
        sink_block = block.get(sink)
        if not isinstance(sink_block, Mapping):
            continue  # sink_enabled already refused; defensive
        endpoint = sink_block.get("endpoint")
        if not endpoint:
            continue
        item = OutboxItem(
            run_id=payload["run_id"],  # validated above: a string
            kind=_SINK_KINDS[sink],
            created_at=utc_now().isoformat(),
            remote_hash=rhash,
            endpoint=endpoint,
        )
        outbox.write(item, payload)
        written += 1
        break  # one item per run — the queue is keyed by run_id

    if written:
        _spawn_flush(root)
    return written