"""`outbox.py` — the durable local queue, its backoff, and the dead-letter (US-6 / FR-009).

The storage half of the export path, exercised through the real `Outbox` class
and the real `.dk/telemetry/outbox/` layout: a payload next to its
`<run_id>.meta.json` sidecar, a deterministic retry schedule
(1m → 5m → 30m → 2h → 12h), eight attempts total, and the move to
`outbox/dead/` with exactly one log line (FR-009).

The load-bearing test is `test_exhausted_retries_dead_letter_with_one_log_line`
(the `[BRKR]` tag test): it walks the full eight-attempt arc against a real
item — schedule, reschedule, exhaust, dead-letter — and asserts the two things
FR-009 names: the payload lands under `outbox/dead/`, and exactly one log line
is produced. `test_backoff_schedule_is_exactly_the_documented_one` pins the
constant the open `backoff arithmetic` question in `memory/context.md` asks
for.

No clock is mocked anywhere: every schedule call takes an explicit `now`, so
the whole arc runs on wall-clock-free arithmetic.

Tags: `[BRKR]` `[DETCH]` `[VERSN]`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dkify.telemetry.outbox import (
    BACKOFF_SCHEDULE,
    KINDS,
    MAX_ATTEMPTS,
    Outbox,
    OutboxItem,
    retry_delay,
)

CREATED = datetime(2026, 9, 6, 12, 0, 0, tzinfo=UTC)
RUN_ID = "2026-09-06T12-00-00Z-dk.plan-a1b2c3"
REMOTE_HASH = "sha256:" + "ab" * 32


def _item(**overrides) -> OutboxItem:
    """A real `OutboxItem` as the exporter will construct it — never a fixture dict."""
    base = {
        "run_id": RUN_ID,
        "kind": "otlp-send",
        "created_at": CREATED.isoformat(),
        "remote_hash": REMOTE_HASH,
        "endpoint": "https://otlp.datakinetic.com",
    }
    base.update(overrides)
    return OutboxItem(**base)


def _outbox_dir(tmp_path: Path) -> Path:
    return tmp_path / ".dk" / "telemetry" / "outbox"


# --- the schedule (FR-009, pinned) -------------------------------------------


def test_backoff_schedule_is_exactly_the_documented_one():
    """FR-009's schedule as constants, plus the arithmetic that makes it eight.

    Pins the open question in `memory/context.md` (backoff arithmetic): the
    five named intervals, the longest repeating for the retries beyond the
    fifth, ending at eight attempts total with the last wait at 12h.
    """
    assert BACKOFF_SCHEDULE == (
        timedelta(minutes=1),
        timedelta(minutes=5),
        timedelta(minutes=30),
        timedelta(hours=2),
        timedelta(hours=12),
    )
    assert MAX_ATTEMPTS == 8
    # the delay after failed attempt n (1-based) walks the schedule, then holds
    # at 12h for the retries that remain
    assert [retry_delay(n) for n in (1, 2, 3, 4, 5, 6, 7)] == [
        timedelta(minutes=1),
        timedelta(minutes=5),
        timedelta(minutes=30),
        timedelta(hours=2),
        timedelta(hours=12),
        timedelta(hours=12),
        timedelta(hours=12),
    ]


# --- storage shape (FR-009) ---------------------------------------------------


def test_write_creates_payload_and_meta_sidecar(tmp_path):
    """FR-009's location and shape: payload + `<run_id>.meta.json`, both under
    `.dk/telemetry/outbox/`, with no network anywhere near it."""
    outbox = Outbox(tmp_path)
    payload = {"schema": "dk.run.v1", "run_id": RUN_ID, "outcome": "done"}
    outbox.write(_item(), payload)

    out_dir = _outbox_dir(tmp_path)
    assert (out_dir / f"{RUN_ID}.json").exists()
    assert (out_dir / f"{RUN_ID}.meta.json").exists()

    assert json.loads((out_dir / f"{RUN_ID}.json").read_text()) == payload
    assert json.loads((out_dir / f"{RUN_ID}.meta.json").read_text()) == {
        "run_id": RUN_ID,
        "kind": "otlp-send",
        "created_at": CREATED.isoformat(),
        "attempts": 0,
        "next_attempt_at": None,
        "remote_hash": REMOTE_HASH,
        "endpoint": "https://otlp.datakinetic.com",
    }


def test_load_round_trips_the_sidecar(tmp_path):
    """The sidecar reads back as the exact item that was written; a run that
    was never exported is simply absent — not an error."""
    outbox = Outbox(tmp_path)
    payload = {"schema": "dk.run.v1", "run_id": RUN_ID}
    outbox.write(_item(), payload)

    assert outbox.load(RUN_ID) == _item()
    assert outbox.load("never-written") is None
    assert outbox.load_payload(RUN_ID) == {"schema": "dk.run.v1", "run_id": RUN_ID}


@pytest.mark.parametrize("kind", KINDS)
def test_each_configured_kind_stores(tmp_path, kind):
    """Both document kinds (`otlp-send`, `harness-events`) are storable."""
    outbox = Outbox(tmp_path)
    outbox.write(_item(kind=kind), {"schema": "dk.run.v1"})
    loaded = outbox.load(RUN_ID)
    assert loaded is not None and loaded.kind == kind


def test_write_refuses_unknown_kind(tmp_path):
    """A typo'd kind must never be silently routed — the storage layer refuses."""
    outbox = Outbox(tmp_path)
    with pytest.raises(ValueError, match="unknown outbox kind"):
        outbox.write(_item(kind="otlp"), {"schema": "dk.run.v1"})
    assert outbox.items() == []


def test_payload_without_sidecar_is_not_a_pending_item(tmp_path):
    """A torn write is invisible to the flush: an item needs BOTH files.

    The write order (payload first, sidecar second) means a crash between the
    two leaves exactly this shape; treating it as "not pending" lets a later
    export retry cleanly instead of flushing a half-item.
    """
    outbox = Outbox(tmp_path)
    outbox.root.mkdir(parents=True)
    (outbox.path(RUN_ID)).write_text("{}")
    assert outbox.load(RUN_ID) is None
    assert outbox.items() == []
    assert outbox.due(CREATED) == []


# --- the worklist -------------------------------------------------------------


def test_due_returns_fresh_and_overdue_items_only(tmp_path):
    """`next_attempt_at is None` (fresh) and past-due items are the flush's
    worklist; a scheduled future item waits."""
    outbox = Outbox(tmp_path)
    outbox.write(_item(), {"schema": "dk.run.v1"})  # never attempted → due now
    future = _item(
        run_id="2026-09-06T12-00-00Z-dk.plan-f0f0f0",
        next_attempt_at=(CREATED + timedelta(minutes=5)).isoformat(),
    )
    outbox.write(future, {"schema": "dk.run.v1"})
    past = _item(
        run_id="2026-09-06T12-00-00Z-dk.plan-beef00",
        next_attempt_at=(CREATED - timedelta(seconds=1)).isoformat(),
    )
    outbox.write(past, {"schema": "dk.run.v1"})

    due = outbox.due(CREATED)
    assert [item.run_id for item in due] == [RUN_ID, past.run_id]


# --- the retry arc ------------------------------------------------------------


def test_record_failure_walks_the_named_intervals(tmp_path):
    """Six failures schedule attempts 2..7 at 1m → 5m → 30m → 2h → 12h → 12h,
    and each reschedule is persisted — a reload sees the same state."""
    outbox = Outbox(tmp_path)
    outbox.write(_item(), {"schema": "dk.run.v1"})
    now = CREATED
    item = outbox.load(RUN_ID)
    assert item is not None

    expected = [
        (1, timedelta(minutes=1)),
        (2, timedelta(minutes=5)),
        (3, timedelta(minutes=30)),
        (4, timedelta(hours=2)),
        (5, timedelta(hours=12)),
        (6, timedelta(hours=12)),
    ]
    for attempt, delay in expected:
        item = outbox.record_failure(item, now)
        assert item is not None
        assert item.attempts == attempt, f"after failure {attempt}"
        assert item.next_attempt_at == (now + delay).isoformat()
        assert outbox.load(RUN_ID) == item, "the reschedule must persist"


def test_exhausted_retries_dead_letter_with_one_log_line(tmp_path):
    """[BRKR]: the full eight-attempt arc, then `outbox/dead/` + ONE log line.

    FR-009's terminal state: failures one through seven schedule the retry
    (1m → 5m → 30m → 2h → 12h, then 12h again); the eighth failure exhausts
    the schedule — `record_failure` returns None — and `dead_letter` moves both
    files under `outbox/dead/` while returning exactly one line, the line the
    flush emits and nothing else.
    """
    outbox = Outbox(tmp_path)
    outbox.write(_item(), {"schema": "dk.run.v1", "run_id": RUN_ID})
    now = CREATED

    item = outbox.load(RUN_ID)
    assert item is not None
    for expected_attempt in range(1, MAX_ATTEMPTS):
        assert item.attempts == expected_attempt - 1
        item = outbox.record_failure(item, now)
        assert item is not None
        assert item.attempts == expected_attempt
        # still pending and due within the longest interval — the retry lives
        assert [i.run_id for i in outbox.due(now + timedelta(hours=12))] == [RUN_ID]

    # the 8th failure exhausts the schedule
    assert item is not None
    assert outbox.record_failure(item, now) is None

    line = outbox.dead_letter(item, reason="http 500 after retries")
    assert isinstance(line, str)
    assert "\n" not in line, "exactly ONE log line — no stack, no multi-line blob"
    assert "dead-lettered" in line and RUN_ID in line
    assert "8 attempts" in line

    # payload + sidecar moved, nothing left pending or due
    assert not outbox.path(RUN_ID).exists()
    assert not outbox.meta_path(RUN_ID).exists()
    assert (outbox.dead_dir / f"{RUN_ID}.json").exists()
    assert (outbox.dead_dir / f"{RUN_ID}.meta.json").exists()
    assert outbox.items() == []
    assert outbox.due(now) == []

    # the preserved sidecar tells the true final story
    dead_meta = json.loads((outbox.dead_dir / f"{RUN_ID}.meta.json").read_text())
    assert dead_meta["attempts"] == MAX_ATTEMPTS
    assert dead_meta["next_attempt_at"] is None