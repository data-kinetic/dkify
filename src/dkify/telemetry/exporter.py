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
from urllib.parse import urlsplit, quote
from typing import Any

from dkify.credential_store import CredentialStoreError
from dkify.ledger.schema import Run, utc_now
from dkify.telemetry import consent
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.project import scrub_run
from dkify.telemetry.remote import remote_hash, repo_remote
from dkify.telemetry.validate import validate_payload

#: The detached flush this module spawns (T023 wires the CLI command itself).
#: ONE spawn per export, never one per item — the flush's job is the queue,
#: not any single delivery.
FLUSH_ARGV: tuple[str, ...] = (sys.executable, "-m", "dkify", "telemetry", "flush", "--quiet")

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


def _export_run(run: Run | Mapping[str, Any], project_root: Path, *, detach: bool = True) -> int:
    """Queue one finalized run for telemetry delivery; returns items written.

    Zero side effects for a dormant or kill-switched project (`0`): no outbox
    directory, no files, no spawn (SC-009, FR-011). With consent granted, the
    exported payload is EXACTLY the scrubbed, validated `dk.run.v1` document
    the flush will re-validate before any egress (T021) — the outbox write is
    the queueing step, never the sending step (`[DETCH]`).

    Each org/profile/destination/sink/run mutation has its own queue entry. Repeated
    saves retain the existing retry schedule; enabling both sinks produces two entries.
    """
    root = Path(project_root)

    # 1. The kill switch, BEFORE the config is read (FR-012 / SC-009).
    if consent.kill_switch_on():
        return 0

    block = consent.telemetry_config(root)
    if not block.get("enabled") or not block.get("org_id"):
        return 0

    # App runs stay local (spec 015 FR-029, A002): withheld under the named refusal, not
    # projected and then reported as an invalid contract. Fails closed: a command no core
    # or pack owner resolves is withheld too. `operational_sync.withheld` counts them.
    from dkify.command_registry import OWNER_STAMP, reader_registry, wire_refusal
    command = run.get("command") if isinstance(run, Mapping) else run.command
    result = (run.get("result") if isinstance(run, Mapping) else run.result) or {}
    refusal = wire_refusal(command, reader_registry(root),
                           result.get(OWNER_STAMP) if isinstance(result, Mapping) else None)
    if refusal is not None:
        run_id = run.get("run_id") if isinstance(run, Mapping) else run.run_id
        sys.stderr.write(f"telemetry: run {run_id!r} withheld ({refusal})\n")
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
        if sink == "events" and (root / ".dk" / "dkify.sqlite").exists():
            from dkify.enrollment import load_binding
            enrolled = load_binding(root)
            events = block.get("events") or {}
            if (enrolled and enrolled["org_id"] == str(block["org_id"])
                    and enrolled["profile"] == str(block.get("profile") or "default")
                    and enrolled["api_base"] == str(events.get("endpoint") or "").rstrip("/")):
                # Enrollment owns this run's operational receipt. Keep optional OTLP
                # independent; a second projection of the same revision would conflict.
                continue
        if not consent.sink_enabled(block, sink):
            continue
        sink_block = block.get(sink)
        if not isinstance(sink_block, Mapping):
            continue  # sink_enabled already refused; defensive
        endpoint = sink_block.get("endpoint")
        if not endpoint:
            continue
        try:
            from dkify.run_sync import project_sync_run, envelope, content_hash
            parsed = urlsplit(str(endpoint))
            if parsed.scheme not in ("https", "http") or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("telemetry endpoint must be an HTTP origin without credentials/query")
            if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
                raise ValueError("remote telemetry endpoints require HTTPS")
            org_id = str(block["org_id"])
            profile = str(block.get("profile") or "default")
            api_base = str(endpoint).rstrip("/")
            if sink == "events":
                projection = project_sync_run(run, remote_hash=rhash)
                queued = envelope(projection, binding=f"{api_base}|{org_id}|{profile}")
                endpoint = f"{api_base}/orgs/{quote(org_id, safe='')}/runs/sync"
                mutation_id, digest = queued["mutation_id"], queued["content_hash"]
            else:
                queued = project_sync_run(run, remote_hash=rhash)
                from uuid import NAMESPACE_URL, uuid5
                digest = content_hash(queued)
                mutation_id = str(uuid5(NAMESPACE_URL, f"{api_base}|{org_id}|{profile}|{digest}"))
                endpoint = api_base if api_base.endswith("/v1/traces") else f"{api_base}/v1/traces"
            item = OutboxItem(
                run_id=payload["run_id"],  # validated above: a string
                kind=_SINK_KINDS[sink],
                created_at=utc_now().isoformat(),
                remote_hash=rhash,
                endpoint=endpoint,
                org_id=org_id, profile=profile, mutation_id=mutation_id,
                content_hash=digest, api_base=api_base,
                credential_subject=_otlp_subject() if sink == "otlp" else "",
            )
            outbox.write(item, queued)
            written += 1
        except (ValueError, TypeError, OSError, CredentialStoreError):
            sys.stderr.write(f"telemetry: {sink} export rejected invalid contract, destination or storage; local run retained\n")

    if written and detach:
        _spawn_flush(root)
    return written


def _otlp_subject() -> str:
    from dkify import auth
    import hashlib
    credential = auth.otlp_credential()
    return hashlib.sha256(credential.username.encode()).hexdigest() if credential else ""


def export_run(run: Run | Mapping[str, Any], project_root: Path, *, detach: bool = True) -> int:
    """Queue independent destination/sink mutations without blocking local execution."""
    try:
        return _export_run(run, project_root, detach=detach)
    except (ValueError, TypeError, OSError):
        sys.stderr.write("telemetry: export rejected invalid contract or destination; local run retained\n")
        return 0
