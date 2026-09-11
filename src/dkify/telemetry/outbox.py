"""`outbox.py` — the durable, transport-agnostic delivery queue (US-6 / FR-009).

The export path is two halves. This is the storage half: one item per run on
`.dk/telemetry/outbox/`, the scrubbed payload in `<run_id>.json`, the delivery
state in a `<run_id>.meta.json` sidecar, and a deterministic retry schedule
(1m → 5m → 30m → 2h → 12h, eight attempts total) that ends in `outbox/dead/`
with a single log line. No network, no sink code, no consent, no validation —
the exporter owns scrub + validate, the flush owns transport, and this module
only ever stores bytes on disk.

The schedule is the `[BRKR]` contract (`data-model.md` OutboxItem): a failed
delivery bumps `attempts` and reschedules at `retry_delay(attempts)`; when the
eighth attempt fails the item is exhausted and moves to `outbox/dead/`, where
it stays — delivery is at-least-once (replay-safe via `Idempotency-Key`), never
exactly-once, so the outbox is a queue, not a transaction log.

No clock anywhere: every schedule call takes an explicit `now`, so the layer is
deterministic and a test can walk the full eight-attempt arc without touching
wall time. Every write is atomic (tmp + `os.replace`, the ledger's own posture
in `ledger/store.py`), and a partially written item — payload without sidecar
or the reverse — is invisible to the flush: an item is *present* only once both
files exist.

Tags: `[BRKR]` `[DETCH]` `[VERSN]`.
"""

from __future__ import annotations

import json
import hashlib
import os
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

#: Total delivery attempts per item (FR-009): the initial attempt plus seven
#: retries. `record_failure` returns None the moment attempts would exceed this
#: — the caller's signal to dead-letter.
MAX_ATTEMPTS = 8

#: The retry schedule (FR-009). `retry_delay(n)` maps failed attempt n to the
#: delay before attempt n+1: 1m → 5m → 30m → 2h → 12h, with the longest
#: interval repeating for the retries beyond the fifth, so the eight attempts
#: end on the longest wait rather than a cliff. Pinned by the `[BRKR]` schedule
#: test.
BACKOFF_SCHEDULE: tuple[timedelta, ...] = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=12),
)

#: The sink paths an item can be waiting on (`data-model.md` OutboxItem). Write
#: refuses anything else, so a typo'd kind can never be silently mis-routed.
KINDS: tuple[str, ...] = ("otlp-send", "harness-events")

#: Where the outbox lives under a project root (FR-009).
OUTBOX_REL = Path(".dk") / "telemetry" / "outbox"

#: Where exhausted items move (FR-009) — a subdirectory of the outbox, so a
#: flush only ever reads `outbox/` and never the graveyard.
DEAD_DIR = "dead"


def retry_delay(after_attempt: int) -> timedelta:
    """How long to wait before the next attempt, after attempt `after_attempt` failed.

    1-based: after the initial attempt (1) the wait is 1m; after the fifth it
    is 12h, and stays 12h for whatever retries remain. This is the arithmetic
    behind FR-009's "1m → 5m → 30m → 2h → 12h, eight attempts total": the five
    named intervals, then the longest repeating until attempts run out.
    """
    return BACKOFF_SCHEDULE[min(after_attempt - 1, len(BACKOFF_SCHEDULE) - 1)]


def _parse_iso(value: str) -> datetime:
    """ISO-8601 → aware datetime. Python ≥ 3.11's `fromisoformat` already
    accepts the `Z` form, so no normalization is needed."""
    return datetime.fromisoformat(value)


@dataclass(frozen=True)
class OutboxItem:
    """One payload awaiting delivery — the transport-agnostic unit of the outbox.

    Frozen by design: every transition (attempt counter up, next attempt
    scheduled, dead-lettered) produces a NEW item for the caller to persist or
    inspect, never a mutation in place. `next_attempt_at is None` means "due
    now" — the shape a freshly exported item has (the flush takes it on the
    first pass).
    """

    run_id: str
    kind: str
    created_at: str  # ISO-8601 UTC — when the exporter wrote the item
    remote_hash: str  # sha256 of the git remote, computed once at export
    endpoint: str  # sink URL
    attempts: int = 0
    next_attempt_at: str | None = None
    org_id: str = ""
    profile: str = "default"
    mutation_id: str = ""
    content_hash: str = ""
    api_base: str = ""
    credential_subject: str = ""

    @property
    def delivery_id(self) -> str:
        if not self.org_id:  # historical unbound entries are retained for explicit recovery
            return self.run_id
        identity = [self.org_id, self.profile, self.endpoint, self.kind, self.run_id, self.mutation_id]
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    def to_meta(self) -> dict[str, Any]:
        """The sidecar document — exactly the fields `data-model.md` lists."""
        return asdict(self)

    @classmethod
    def from_meta(cls, meta: Mapping[str, Any]) -> OutboxItem:
        """Reconstruct from a sidecar document (see `Outbox.load`)."""
        return cls(
            run_id=meta["run_id"],
            kind=meta["kind"],
            created_at=meta["created_at"],
            attempts=meta["attempts"],
            next_attempt_at=meta["next_attempt_at"],
            remote_hash=meta["remote_hash"],
            endpoint=meta["endpoint"],
            org_id=meta.get("org_id", ""), profile=meta.get("profile", "default"),
            mutation_id=meta.get("mutation_id", ""), content_hash=meta.get("content_hash", ""),
            api_base=meta.get("api_base", ""),
            credential_subject=meta.get("credential_subject", ""),
        )


def _atomic_write(path: Path, text: str) -> None:
    """Write via tmp + `os.replace` — the ledger's durability posture, so a
    crash mid-write can never leave a half sidecar or payload."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8", suffix=".tmp"
    ) as fh:
        tmp = Path(fh.name)
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class Outbox:
    """`.dk/telemetry/outbox/` — storage for payloads awaiting delivery (FR-009).

    Transport-agnostic by construction: this class writes files, reads files,
    and computes the next attempt time on an explicit `now`. It has no sink
    knowledge, no network import, and no consent check — the flush that
    consumes `due()` decides what (if anything) the endpoint is owed on any
    given run.
    """

    def __init__(self, project_root: Path):
        self.root = Path(project_root) / OUTBOX_REL

    # ---------- paths ----------

    def path(self, run_id: str) -> Path:
        """Where the scrubbed payload for `run_id` lives while pending."""
        if Path(run_id).name != run_id or run_id in (".", ".."):
            raise ValueError("unsafe outbox identifier")
        return self.root / f"{run_id}.json"

    def meta_path(self, run_id: str) -> Path:
        """Where the `<run_id>.meta.json` sidecar lives while pending."""
        self.path(run_id)  # apply the same traversal guard as payload paths
        return self.root / f"{run_id}.meta.json"

    @property
    def dead_dir(self) -> Path:
        """`outbox/dead/` — exhausted items, preserved for forensics (FR-009)."""
        return self.root / DEAD_DIR

    # ---------- writing ----------

    def write(self, item: OutboxItem, payload: Mapping[str, Any]) -> None:
        """Persist a payload and its delivery-state sidecar.

        Payload first, sidecar second, each write atomic; an item is not
        visible to `items()`/`due()` until BOTH files exist, so a crash between
        the two writes leaves nothing for the flush to pick up and the export
        can be retried cleanly (at-least-once).
        """
        if item.kind not in KINDS:
            raise ValueError(
                f"unknown outbox kind {item.kind!r}; expected one of {', '.join(KINDS)}"
            )
        existing = self.load_payload(item.delivery_id)
        if existing is not None and existing != dict(payload):
            raise ValueError("a queued mutation cannot change content")
        if self.load(item.delivery_id) is not None:
            return  # do not reset retry state on repeated Ledger.save
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            self.path(item.delivery_id),
            json.dumps(dict(payload), indent=2, sort_keys=True) + "\n",
        )
        _atomic_write(
            self.meta_path(item.delivery_id),
            json.dumps(item.to_meta(), indent=2, sort_keys=True) + "\n",
        )

    # ---------- reading ----------

    def load(self, run_id: str) -> OutboxItem | None:
        """The item's sidecar as an `OutboxItem`, or None when it is not pending.

        Missing, unreadable or malformed sidecars all read as "not pending":
        the flush's worklist is built from items that round-trip cleanly, and a
        torn or foreign file is not a reason for the flush to crash.
        """
        return self._read_meta(self.meta_path(run_id))

    def load_payload(self, run_id: str) -> dict[str, Any] | None:
        """The scrubbed payload back as a dict, or None when not pending."""
        path = self.path(run_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def items(self) -> list[OutboxItem]:
        """Every pending item — both files present — ordered by run_id.

        A deterministic order is what lets `status` and the flush agree on what
        is outstanding without sorting twice.
        """
        items: list[OutboxItem] = []
        for payload_path in sorted(self.root.glob("*.json")):
            run_id = payload_path.name.removesuffix(".json")
            if run_id.endswith(".meta"):
                continue  # a sidecar, not an item
            item = self._read_meta(self.meta_path(run_id))
            if item is not None:
                items.append(item)
        return items

    def due(self, now: datetime) -> list[OutboxItem]:
        """Pending items ready for delivery at `now`.

        An item is due when it has never been attempted (`next_attempt_at is
        None`) or its scheduled time has arrived. A scheduled time that does
        not parse is treated as due — a corrupt clock is not a reason to hold a
        delivery hostage.
        """
        due_items: list[OutboxItem] = []
        for item in self.items():
            scheduled = item.next_attempt_at
            if scheduled is None:
                due_items.append(item)
                continue
            try:
                ready = _parse_iso(scheduled) <= now
            except ValueError:
                ready = True
            if ready:
                due_items.append(item)
        return due_items

    # ---------- lifecycle ----------

    def record_failure(self, item: OutboxItem, now: datetime) -> OutboxItem | None:
        """One failed delivery attempt: counter up, next attempt scheduled.

        Returns the persisted, rescheduled item while attempts remain, or None
        once all eight have been spent — the flush's signal to dead-letter. On
        exhaustion the sidecar is rewritten with the final state
        (`attempts == MAX_ATTEMPTS`, `next_attempt_at = None`) before None is
        returned, so the files on disk always tell the true story even if the
        process dies before the dead-letter move.
        """
        attempts = item.attempts + 1
        if attempts >= MAX_ATTEMPTS:
            exhausted = replace(item, attempts=attempts, next_attempt_at=None)
            self._write_meta(exhausted)
            return None
        rescheduled = replace(
            item,
            attempts=attempts,
            next_attempt_at=(now + retry_delay(attempts)).isoformat(),
        )
        self._write_meta(rescheduled)
        return rescheduled

    def dead_letter(self, item: OutboxItem, *, reason: str) -> str:
        """Move an exhausted item to `outbox/dead/`; returns THE one log line.

        Called by the flush when `record_failure` returns None. Both files —
        the payload and the sidecar — move under `outbox/dead/` unchanged; the
        sidecar already carries the final attempt count. The return value is
        exactly one line for the caller to emit (FR-009): a dead-letter is an
        event a human may need to find, and one line is what they get — not a
        retry-noise stack from a failed eight-try delivery.
        """
        self.dead_dir.mkdir(parents=True, exist_ok=True)
        persisted = self.load(item.delivery_id)
        attempts = persisted.attempts if persisted is not None else item.attempts
        for name in (self.path(item.delivery_id), self.meta_path(item.delivery_id)):
            if name.exists():
                os.replace(name, self.dead_dir / name.name)
        one_line = " ".join(reason.split())
        return (
            f"telemetry: dead-lettered run {item.run_id} after {attempts} attempts "
            f"({one_line}); payload preserved under outbox/dead/"
        )

    # ---------- internals ----------

    def _read_meta(self, path: Path) -> OutboxItem | None:
        if not path.exists():
            return None
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            return OutboxItem.from_meta(meta) if isinstance(meta, dict) else None
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None

    def _write_meta(self, item: OutboxItem) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            self.meta_path(item.delivery_id),
            json.dumps(item.to_meta(), indent=2, sort_keys=True) + "\n",
        )
