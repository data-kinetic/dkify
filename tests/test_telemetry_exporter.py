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
import subprocess
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from http import client as http_client
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkify.config import write_config
from dkify.ledger import Ledger
from dkify.ledger.schema import Run, TokenUsage, utc_now
from dkify.telemetry.exporter import FLUSH_ARGV, export_run
from dkify.telemetry.outbox import (
    BACKOFF_SCHEDULE,
    KINDS,
    MAX_ATTEMPTS,
    Outbox,
    OutboxItem,
    retry_delay,
)
from dkify.telemetry.project import scrub_run
from dkify.telemetry.remote import remote_hash
from dkify.telemetry.validate import validate_payload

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


# --- export_run: scrub → validate → outbox → detached flush (T020, US-6) ----


def _consented_config(tmp_path: Path, *, sinks: tuple[str, ...] = ("events",)) -> None:
    """The three consent keys — enabled, an org, and the named sinks on.

    Written through the REAL `dkify.config.write_config`, exactly as
    `telemetry enable` leaves a project (FR-011): what the exporter sees is
    what the consent gate sees.
    """
    block: dict = {"enabled": True, "org_id": "acme"}
    for sink in sinks:
        block[sink] = {"enabled": True}
    write_config(tmp_path, {"telemetry": block})


def _final_run(**overrides) -> Run:
    """A real, finalized `Run` — the shape every pipeline leaves in the ledger.

    Only constructor output, per the repo's fixture discipline: fields that
    must never egress are planted so the whitelist projection (SC-004) is
    exercised on the export path too.
    """
    now = utc_now()
    base = {
        "run_id": RUN_ID,
        "command": "dk.plan",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T020",
        "started_at": now,
        "ended_at": now,
        "outcome": "done",
        "tokens": TokenUsage(prompt=100, completion=200, thinking=50),
        "turns": 3,
        "cost_estimate_usd": 0.42,
        "cost_actual_usd": None,
        "cost_is_stale": False,
        "files_touched": [],
        "gates": [],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {"ok": True, "outcome": "done"},
        "worktree": None,
        "session_token": None,
        "error": None,
    }
    base.update(overrides)
    return Run(**base)


def _capture_popen(monkeypatch) -> list[dict]:
    """Replace `subprocess.Popen` with a recorder; export never uses the handle.

    The detached flush's handle is discarded by design (the child lives in its
    own session), so a recorder is the honest probe: what matters is the argv
    and the detachment flags, not anything the process object could do.
    """
    calls: list[dict] = []

    def _fake_popen(argv, **kwargs):
        calls.append({"argv": list(argv), **kwargs})
        return SimpleNamespace()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    return calls


def _no_remote(monkeypatch):
    """A fixture project has no git remote — pin `repo_remote` to `None` so the
    hash of "no remote" is deterministic on any machine (T005 owns the real
    `repo_remote` behavior)."""
    monkeypatch.setattr("dkify.telemetry.exporter.repo_remote", lambda root: None)


def test_export_run_queues_consented_sink_and_spawns_detached_flush(
    tmp_path, monkeypatch
):
    """The export path end to end: scrub → validate → outbox → ONE spawn.

    The events sink is consented (the world `telemetry enable` writes today);
    the outbox gains the scrubbed payload + sidecar, and the flush is spawned
    exactly once, detached, with stdio devnulled — the `[DETCH]`/`[ZVAL]`
    queue the flush (T021) will consume.
    """
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    run = _final_run()
    written = export_run(run, tmp_path)

    assert written == 1
    out_dir = _outbox_dir(tmp_path)
    payload_file = out_dir / f"{RUN_ID}.json"
    meta_file = out_dir / f"{RUN_ID}.meta.json"
    assert payload_file.exists() and meta_file.exists()

    # the queued payload is EXACTLY the scrubbed projection, and validated
    payload = json.loads(payload_file.read_text())
    assert payload == scrub_run(run)
    assert validate_payload(payload) == []

    meta = json.loads(meta_file.read_text())
    assert meta["run_id"] == RUN_ID
    assert meta["kind"] == "harness-events"
    assert meta["attempts"] == 0
    assert meta["next_attempt_at"] is None
    assert meta["remote_hash"] == remote_hash(""), "no remote → hash of the empty string"
    assert meta["endpoint"] == "https://api.datakinetic.com"

    # the one spawn: detached, devnulled, in the project, exact argv
    assert len(calls) == 1
    spawn = calls[0]
    assert spawn["argv"] == list(FLUSH_ARGV)
    assert spawn["cwd"] == str(tmp_path)
    assert spawn["start_new_session"] is True
    for stream in ("stdin", "stdout", "stderr"):
        assert spawn[stream] == subprocess.DEVNULL


def test_export_run_writes_one_item_per_consented_sink_singleton(
    tmp_path, monkeypatch
):
    """One item per run, never two: the outbox is keyed by run_id (payload +
    `<run_id>.meta.json`, T019), so the first consented sink in canonical
    `consent.SINKS` order gets the item and the exporter stops."""
    _consented_config(tmp_path, sinks=("otlp", "events"))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    assert export_run(_final_run(), tmp_path) == 1

    meta = json.loads((_outbox_dir(tmp_path) / f"{RUN_ID}.meta.json").read_text())
    assert meta["kind"] == "otlp-send", "SINKS order: otlp is first"
    assert len(calls) == 1, "still exactly one spawn"


def test_export_run_otlp_only_queues_otlp_send(tmp_path, monkeypatch):
    """An OTLP-consented project queues the `otlp-send` kind with its endpoint."""
    _consented_config(tmp_path, sinks=("otlp",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    assert export_run(_final_run(), tmp_path) == 1
    meta = json.loads((_outbox_dir(tmp_path) / f"{RUN_ID}.meta.json").read_text())
    assert meta["kind"] == "otlp-send"
    assert meta["endpoint"] == "https://otlp.datakinetic.com"
    assert len(calls) == 1


def test_export_run_dormant_project_writes_nothing(tmp_path, monkeypatch):
    """No config at all → zero side effects (FR-011): no outbox, no spawn."""
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    assert export_run(_final_run(), tmp_path) == 0
    assert not (tmp_path / ".dk" / "telemetry").exists()
    assert calls == []


def test_export_run_kill_switch_is_zero_side_effects(tmp_path, monkeypatch):
    """SC-009 on the real exporter: `DK_TELEMETRY=0` with FULL consent on →
    no outbox write, no spawn — the switch wins before the config is read."""
    _consented_config(tmp_path, sinks=("events", "otlp"))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    monkeypatch.setenv("DK_TELEMETRY", "0")

    assert export_run(_final_run(), tmp_path) == 0
    assert not (tmp_path / ".dk" / "telemetry").exists()
    assert calls == []


def test_export_run_invalid_projection_writes_nothing(tmp_path, monkeypatch):
    """[ZVAL]: a payload that violates the contract is NOT queued — no outbox
    write, no spawn (nothing unvalidated egresses, SC-008)."""
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    broken = {"run_id": None, "command": None, "kind": "command", "outcome": "done"}

    assert export_run(broken, tmp_path) == 0
    assert not (tmp_path / ".dk" / "telemetry").exists()
    assert calls == []


def test_hung_endpoint_delays_only_the_spawn(tmp_path, monkeypatch):
    """SC-007: export_run never talks to the endpoint. The transport seams are
    sabotaged (any in-process HTTP raises on sight) and the export path still
    completes — scrubbed, validated, queued, one spawn — inside the wall-clock
    budget a hung endpoint would blow through. The endpoint lives in the
    DETACHED flush (T021), so it can never delay the command at all."""
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    def _forbid(*args, **kwargs):
        raise AssertionError("network access attempted inside export_run")

    monkeypatch.setattr(urllib.request, "urlopen", _forbid)
    monkeypatch.setattr(http_client, "HTTPConnection", _forbid)

    start = time.monotonic()
    written = export_run(_final_run(), tmp_path)
    elapsed = time.monotonic() - start

    assert written == 1
    assert (_outbox_dir(tmp_path) / f"{RUN_ID}.meta.json").exists()
    assert len(calls) == 1 and calls[0]["argv"] == list(FLUSH_ARGV)
    # pure local work + one spawn: if anything waited on the network this fails
    assert elapsed < 2.0, f"export took {elapsed:.2f}s — something waited on the network"


# --- the ledger hook: every finalized run goes through export_run -------------


def test_ledger_save_finalized_run_exports(tmp_path, monkeypatch):
    """The hook: `Ledger.save()` of a FINALIZED run (ended_at set) queues the
    run and spawns the detached flush, in the project that owns the ledger."""
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    Ledger(tmp_path).save(_final_run())

    meta = json.loads((_outbox_dir(tmp_path) / f"{RUN_ID}.meta.json").read_text())
    assert meta["kind"] == "harness-events"
    assert len(calls) == 1
    assert calls[0]["cwd"] == str(tmp_path)


def test_ledger_save_open_run_does_not_export(tmp_path, monkeypatch):
    """An OPEN run (started_at only, no ended_at) is a resumability checkpoint
    — it is effectively still running, so it is not an export event: no outbox,
    no spawn."""
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    Ledger(tmp_path).save(_final_run(ended_at=None))

    assert not (tmp_path / ".dk" / "telemetry").exists()
    assert calls == []


def test_kill_switch_zero_side_effects_through_the_ledger(tmp_path, monkeypatch):
    """SC-009 end to end: even a finalized run saved through the ledger
    produces zero side effects when `DK_TELEMETRY=0` is set — no outbox
    directory, no spawn, nothing."""
    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    monkeypatch.setenv("DK_TELEMETRY", "0")

    Ledger(tmp_path).save(_final_run())

    assert not (tmp_path / ".dk" / "telemetry").exists()
    assert calls == []