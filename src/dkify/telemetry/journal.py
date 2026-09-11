"""`journal.py` — the append-only sent journal and its deterministic audit (US-10).

The audit trail behind `[IMMUT]` (FR-014): every delivered item is recorded on
`.dk/telemetry/sent.jsonl` — one JSON object per line, opened in `"a"` append
mode and never rewritten, reordered or deleted. That is the contrast with the
ledger *index*, which is rewritten per run: the journal is what keeps "what
actually left the machine" answerable long after delivery (NFR-003).

Each line is the `data-model.md` SentJournalEntry — ts, kind, run_id,
`payload_sha256`, bytes, endpoint, http_status — where `payload_sha256` is the
sha256 of the exact canonical payload bytes the sink accepted
(`canonical_bytes()`: `json.dumps(indent=2, sort_keys=True)`, the same
serialization the outbox writes, so the recorded sha can be re-derived rather
than trusted twice).

`audit()` asserts that determinism (SC-011): it re-renders the outbound
payload from the ledger record and the whitelist projection alone and compares
its sha to what the journal recorded. A match means the journal is the truth
of what was sent; a mismatch means either the record or the journal line has
been altered. `telemetry audit <run_id>` (T023) is the CLI face of this
function.

Tags: `[IMMUT]` `[AUDIT]` `[ZVAL]`.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dkify.ledger import Ledger
from dkify.telemetry.outbox import OutboxItem
from dkify.telemetry.project import scrub_run
from dkify.telemetry.validate import validate_payload

#: Where the sent journal lives under a project root (`data-model.md`).
JOURNAL_REL = Path(".dk") / "telemetry" / "sent.jsonl"


def journal_path(root: Path | str) -> Path:
    """The absolute `sent.jsonl` path for a project root."""
    return Path(root) / JOURNAL_REL


def canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    """The deterministic serialization the journal's sha/bytes are measured on.

    `json.dumps(..., indent=2, sort_keys=True)` — the exact shape the outbox
    payload file is written with (T019), so the sha a sink accepted can be
    re-derived from the projection alone (NFR-001 / SC-011).
    """
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def append(
    root: Path | str,
    item: OutboxItem,
    payload_bytes: bytes,
    status: int,
    at: datetime,
    *,
    receipt: dict | None = None,
) -> Path:
    """Record ONE delivered item to `sent.jsonl` — append-only (`[IMMUT]`).

    One line per delivery, written exactly once and never rewritten or
    deleted. The file is reopened `"a"` per append, so an interrupted write
    can at worst truncate the final line — never corrupt an earlier one.
    Returns the journal path.
    """
    journal = journal_path(root)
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
    if item.org_id:
        entry.update(org_id=item.org_id, profile=item.profile, mutation_id=item.mutation_id,
                     content_hash=item.content_hash, remote_hash=item.remote_hash)
    if receipt is not None:
        entry["receipt"] = receipt
    with journal.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return journal


def read(root: Path | str) -> list[dict[str, Any]]:
    """Every journal entry, in append order.

    A line that does not parse is skipped, not fatal (the ledger index reads
    the same way): a torn or foreign line must not crash `status` or `audit`.
    """
    journal = journal_path(root)
    if not journal.exists():
        return []
    entries: list[dict[str, Any]] = []
    for line in journal.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def entries_for(root: Path | str, run_id: str) -> list[dict[str, Any]]:
    """The journal lines recorded for one run, in append order."""
    return [entry for entry in read(root) if entry.get("run_id") == run_id]


@dataclass(frozen=True)
class AuditResult:
    """The verdict of one deterministic audit re-render (SC-011).

    `entries` is what `sent.jsonl` recorded for the run; `rendered_sha` is the
    sha256 of the payload re-rendered from the ledger record and the
    projection; `payload` is that re-render itself, so the CLI can reproduce
    exactly what was recorded. `matches` is True exactly when the journal
    holds at least one line for the run and every recorded `payload_sha256`
    equals `rendered_sha` — nothing recorded is not a match, it is a refusal
    to claim.
    """

    run_id: str
    rendered_sha: str
    entries: list[dict[str, Any]]
    payload: dict[str, Any]

    @property
    def matches(self) -> bool:
        return bool(self.entries) and all(
            entry.get("payload_sha256") == entry.get("expected_sha", self.rendered_sha) for entry in self.entries
        )


def audit(root: Path | str, run_id: str) -> AuditResult:
    """Re-render the outbound payload for a run and compare it to the journal.

    The deterministic re-render (NFR-001): ledger record + the total-whitelist
    projection (`project.scrub_run`) + validation (`[ZVAL]`) → the canonical
    bytes → the sha. That sha must equal every `payload_sha256` the journal
    recorded for the run — if it does not, either the record that was sent or
    the journal line has been altered, and `matches` says so.

    Raises ValueError when the ledger record is missing or does not project to
    a valid payload: with nothing to compare, a refusal is the answer, not a
    match (the preview command refuses an invalid projection the same way —
    `[ZVAL]`).
    """
    root = Path(root)
    record = Ledger(root).load(run_id)
    if record is None:
        raise ValueError(f"no run {run_id!r} in the ledger to re-render for audit")
    payload = scrub_run(record)
    violations = validate_payload(payload)
    if violations:
        raise ValueError(
            f"run {run_id!r} does not re-render to a valid payload: "
            + "; ".join(violations)
        )
    entries = entries_for(root, run_id)
    from dkify.run_sync import project_sync_run, envelope
    renderings = []
    for entry in entries:
        wire = payload
        encoded = canonical_bytes(payload)
        if entry.get("mutation_id"):
            projected = project_sync_run(record, remote_hash=entry.get("remote_hash"))
            wire = envelope(projected, mutation_id=entry["mutation_id"]) if entry["kind"] == "harness-events" else projected
            if entry["kind"] == "otlp-send":
                from dkify.telemetry.otlp import encode
                from dkify.telemetry.spans import spans_from_run
                wire = encode(spans_from_run(projected, remote_hash=entry["remote_hash"]))
                encoded = json.dumps(wire, allow_nan=False).encode("utf-8")
            else:
                encoded = canonical_bytes(wire)
        entry["expected_sha"] = hashlib.sha256(encoded).hexdigest()
        renderings.append({"kind": entry["kind"], "endpoint": entry["endpoint"], "payload": wire})
    rendered_sha = hashlib.sha256(canonical_bytes(payload)).hexdigest()
    if renderings:
        if all(rendering["payload"] == renderings[0]["payload"] for rendering in renderings):
            payload = renderings[0]["payload"]
            rendered_sha = entries[0]["expected_sha"]
        else:
            payload = {"deliveries": renderings}
            rendered_sha = hashlib.sha256(canonical_bytes(payload)).hexdigest()
    return AuditResult(
        run_id=run_id,
        rendered_sha=rendered_sha,
        entries=entries,
        payload=payload,
    )
