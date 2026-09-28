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

import hashlib
import io
import json
import subprocess
import time
import urllib.request
from datetime import UTC, datetime, timedelta
from http import client as http_client
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

from dkify.config import write_config
from dkify.ledger import Ledger
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.exporter import FLUSH_ARGV, export_run
from dkify.telemetry.flush import NETWORK_ERROR, flush, post_to_sink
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
RUN_ID = "2026-09-06T12-00-00Z-dk-plan-a1b2c3"
REMOTE_HASH = "sha256:" + "ab" * 32


@pytest.fixture(autouse=True)
def isolate_otlp_subject(monkeypatch):
    """Queue tests never discover credentials from the developer's OS store."""
    monkeypatch.setattr("dkify.telemetry.exporter._otlp_subject", lambda: "test-subject")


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
    assert json.loads((out_dir / f"{RUN_ID}.meta.json").read_text()) == _item().to_meta()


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
        run_id="2026-09-06T12-00-00Z-dk-plan-f0f0f0",
        next_attempt_at=(CREATED + timedelta(minutes=5)).isoformat(),
    )
    outbox.write(future, {"schema": "dk.run.v1"})
    past = _item(
        run_id="2026-09-06T12-00-00Z-dk-plan-beef00",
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
        "command": "dk-plan",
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
    item = list(Outbox(tmp_path).items())[0]
    payload_file = Outbox(tmp_path).path(item.delivery_id)
    meta_file = Outbox(tmp_path).meta_path(item.delivery_id)
    assert payload_file.exists() and meta_file.exists()

    # the queued payload is EXACTLY the scrubbed projection, and validated
    payload = json.loads(payload_file.read_text())
    from dkify.run_sync import project_sync_run, sync_schema, _validate
    assert payload["run"] == project_sync_run(run, remote_hash=remote_hash(""))
    assert _validate(payload, sync_schema()) == []

    meta = json.loads(meta_file.read_text())
    assert meta["run_id"] == RUN_ID
    assert meta["kind"] == "harness-events"
    assert meta["attempts"] == 0
    assert meta["next_attempt_at"] is None
    assert meta["remote_hash"] == remote_hash(""), "no remote → hash of the empty string"
    assert meta["endpoint"] == "https://api.datakinetic.com/orgs/acme/runs/sync"

    # the one spawn: detached, devnulled, in the project, exact argv
    assert len(calls) == 1
    spawn = calls[0]
    assert spawn["argv"] == list(FLUSH_ARGV)
    assert spawn["cwd"] == str(tmp_path)
    assert spawn["start_new_session"] is True
    for stream in ("stdin", "stdout", "stderr"):
        assert spawn[stream] == subprocess.DEVNULL


def test_export_run_writes_one_item_per_consented_sink(tmp_path, monkeypatch):
    """Both consented sinks retain separate mutations for the same source run."""
    # This queue test must not discover the developer's real OS credential backend.
    monkeypatch.setattr("dkify.telemetry.exporter._otlp_subject", lambda: "test-subject")
    _consented_config(tmp_path, sinks=("otlp", "events"))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    assert export_run(_final_run(), tmp_path) == 2
    items = list(Outbox(tmp_path).items())
    assert {item.kind for item in items} == {"otlp-send", "harness-events"}
    assert len({item.delivery_id for item in items}) == 2
    assert len(calls) == 1


def test_export_run_otlp_only_queues_otlp_send(tmp_path, monkeypatch):
    """An OTLP-consented project queues the `otlp-send` kind with its endpoint."""
    _consented_config(tmp_path, sinks=("otlp",))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)

    assert export_run(_final_run(), tmp_path) == 1
    meta = list(Outbox(tmp_path).items())[0].to_meta()
    assert meta["kind"] == "otlp-send"
    assert meta["endpoint"] == "https://otlp.datakinetic.com/v1/traces"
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
    assert len(list(Outbox(tmp_path).items())) == 1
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

    meta = list(Outbox(tmp_path).items())[0].to_meta()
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


# --- flush: due items → sink → journal / retry / dead (T021, US-6) ----------


def _canonical_payload_bytes(payload: dict) -> bytes:
    """The journal's canonical serialization — the same bytes the flush shas."""
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def _stub_transport(status: int, *, seen: list | None = None):
    """A transport stub returning `status` and (optionally) recording its calls.

    The flush's determinism seam: every test drives the whole state machine
    through the `transport=` argument, so no flush test opens a socket.
    """

    def transport(item, payload, spans):
        if seen is not None:
            seen.append((item, payload, spans))
        return status

    return transport


def _request_header(request, name: str) -> str | None:
    """One outgoing request header, case-insensitively.

    `urllib.request` title-cases header names (`Idempotency-Key` → the
    `Idempotency-key` dict key), while HTTP semantics are case-insensitive —
    the wire test asks the question HTTP would, not Python's dict.
    """
    lowered = {key.lower(): value for key, value in request.headers.items()}
    return lowered.get(name.lower())


def test_flush_delivers_due_item_journals_and_deletes(tmp_path):
    """The happy path end to end: one due item POSTed, journaled, deleted.

    The sink receives exactly the scrubbed, re-validated payload and the
    projected spans (root `dk.run` + one `dk.gate` per `Run.gates`), the item
    is gone from the outbox, and `sent.jsonl` gained one line carrying the
    `data-model.md` SentJournalEntry fields — ts, kind, run_id,
    `payload_sha256`, bytes, endpoint, http_status.
    """
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    run = _final_run(gates=[GateResult(name="tests", command="make test", exit_code=0, elapsed_ms=120)])
    payload = scrub_run(run)
    outbox.write(_item(), payload)
    seen: list = []

    result = flush(
        tmp_path, now=CREATED, transport=_stub_transport(201, seen=seen), quiet=True
    )

    assert result.delivered == 1
    assert result.total == 1
    # delivered: both files gone, nothing pending
    assert not outbox.path(RUN_ID).exists()
    assert not outbox.meta_path(RUN_ID).exists()
    assert outbox.items() == []

    # the sink got the payload it saw validated plus the derived trace
    assert len(seen) == 1
    _, body, spans = seen[0]
    assert body == payload
    assert [s.name for s in spans] == ["dk.run", "dk.gate"]

    # the journal line is exactly the documented audit shape
    lines = (tmp_path / ".dk" / "telemetry" / "sent.jsonl").read_text().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["ts"] == CREATED.isoformat()
    assert entry["kind"] == "otlp-send"
    assert entry["run_id"] == RUN_ID
    assert entry["payload_sha256"] == hashlib.sha256(
        _canonical_payload_bytes(payload)
    ).hexdigest()
    assert entry["bytes"] == len(_canonical_payload_bytes(payload))
    assert entry["endpoint"] == "https://otlp.datakinetic.com"
    assert entry["http_status"] == 201


def test_flush_journal_is_append_only(tmp_path):
    """`[IMMUT]`: a delivered line is APPENDED — a pre-existing line is untouched.

    The journal is never rewritten: the delivery that lands after someone
    else's line leaves that earlier line byte-for-byte in place.
    """
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    journal = tmp_path / ".dk" / "telemetry" / "sent.jsonl"
    journal.parent.mkdir(parents=True)
    journal.write_text('{"pre-existing": true}\n')

    outbox.write(_item(), scrub_run(_final_run()))
    flush(tmp_path, now=CREATED, transport=_stub_transport(200), quiet=True)

    lines = journal.read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == {"pre-existing": True}
    assert json.loads(lines[1])["run_id"] == RUN_ID


def test_flush_409_idempotent_duplicate_counts_as_delivered(tmp_path):
    """A 409 (`Idempotency-Key: run_id` de-dupe) IS delivery: journal + delete."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    result = flush(tmp_path, now=CREATED, transport=_stub_transport(409), quiet=True)

    assert result.delivered == 1
    assert not outbox.path(RUN_ID).exists()
    assert result.dead_lettered == 0


def test_flush_failure_retries_on_the_backoff(tmp_path):
    """A 5xx (or any non-validation failure) is NOT given up: the attempt is
    recorded and the item rescheduled at 1m, exactly as FR-009's schedule
    says — still pending, not due until the wait elapses."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    result = flush(tmp_path, now=CREATED, transport=_stub_transport(503), quiet=True)

    assert result.retried == 1
    item = outbox.load(RUN_ID)
    assert item is not None
    assert item.attempts == 1
    assert item.next_attempt_at == (CREATED + timedelta(minutes=1)).isoformat()
    assert outbox.due(CREATED) == [], "not due until the 1m wait elapses"
    assert [i.run_id for i in outbox.due(CREATED + timedelta(minutes=1))] == [RUN_ID]


def test_flush_transport_failure_retries_like_any_5xx(tmp_path):
    """`NETWORK_ERROR` (unreachable/refused/timeout) is a delivery failure like
    a 5xx — retry on the backoff, never a crash and never a dead-letter."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    result = flush(tmp_path, now=CREATED, transport=_stub_transport(NETWORK_ERROR), quiet=True)

    assert result.retried == 1
    item = outbox.load(RUN_ID)
    assert item is not None and item.attempts == 1


def test_flush_exhausted_retries_dead_letter_with_one_log_line(tmp_path, capsys):
    """[BRKR] through the flush: seven failures behind it, the eighth exhausts
    the schedule, and the item lands under `outbox/dead/` with exactly one
    dead-letter log line — even with `quiet=True`, a dead-letter is audible."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))
    item = outbox.load(RUN_ID)
    assert item is not None
    for _ in range(7):
        item = outbox.record_failure(item, CREATED)
    assert item is not None and item.attempts == 7

    result = flush(
        tmp_path,
        now=CREATED + timedelta(hours=13),  # the 7th failure's 12h wait elapsed
        transport=_stub_transport(500),
        quiet=True,
    )

    assert result.dead_lettered == 1
    err = capsys.readouterr().err
    lines = [line for line in err.splitlines() if "dead-lettered" in line]
    assert len(lines) == 1
    assert RUN_ID in lines[0]
    assert (outbox.dead_dir / f"{RUN_ID}.json").exists()
    assert (outbox.dead_dir / f"{RUN_ID}.meta.json").exists()
    assert outbox.items() == []


def test_flush_400_validation_error_dead_letters_immediately(tmp_path, capsys):
    """A 4xx VALIDATION error (400/422) dead-letters on first sight — retrying
    cannot fix a body the sink refuses, so the retry budget is not wasted."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    result = flush(tmp_path, now=CREATED, transport=_stub_transport(400), quiet=True)

    assert result.dead_lettered == 1
    err = capsys.readouterr().err
    assert "validation error" in err
    assert (outbox.dead_dir / f"{RUN_ID}.json").exists()
    assert outbox.load(RUN_ID) is None
    assert (outbox.dead_dir / f"{RUN_ID}.meta.json").read_text() != ""


def test_flush_revalidates_before_any_egress(tmp_path, capsys):
    """SC-008 on the flush path: a payload that no longer validates is NEVER
    posted — the transport is not even reached, and the item dead-letters as
    the client bug it is."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    # missing `command` — required by the contract, invalid for egress
    outbox.write(_item(), {"schema": "dk.run.v1", "run_id": RUN_ID, "outcome": "done"})

    def _never(item, payload, spans):
        raise AssertionError("egress attempted with an unvalidated payload")

    result = flush(tmp_path, now=CREATED, transport=_never, quiet=True)

    assert result.dead_lettered == 1
    assert (outbox.dead_dir / f"{RUN_ID}.json").exists()
    assert "re-validation" in capsys.readouterr().err


def test_flush_kill_switch_reads_nothing(tmp_path, monkeypatch):
    """SC-009 for the flush itself: `DK_TELEMETRY=0` returns an empty result
    BEFORE the outbox is read — the item stays pending, no journal, no dead
    dir, no transport call. Zero side effects in the detached process too."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))
    monkeypatch.setenv("DK_TELEMETRY", "0")

    def _never(item, payload, spans):
        raise AssertionError("transport must not be reached under the kill switch")

    result = flush(tmp_path, now=CREATED, transport=_never, quiet=True)

    assert result.total == 0
    assert outbox.load(RUN_ID) is not None
    assert not (tmp_path / ".dk" / "telemetry" / "sent.jsonl").exists()
    assert not outbox.dead_dir.exists()


def test_flush_harness_events_deferred_while_probe_says_not_ready(tmp_path):
    """FR-017/SC-012: a `harness-events` item is DEFERRED, never emitted, while
    the probe says the harness route is not there (a 404 answer) — no egress
    attempt, no attempt burned, item intact."""
    _consented_config(tmp_path, sinks=("events",))
    outbox = Outbox(tmp_path)
    outbox.write(
        _item(kind="harness-events", endpoint="https://api.datakinetic.com"),
        scrub_run(_final_run()),
    )

    def _never(item, payload, spans):
        raise AssertionError("harness egress attempted before the 401 probe")

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_never,
        harness_probe=lambda _root: False,  # the stubbed probe says 404 — not ready
        quiet=True,
    )

    assert result.deferred == 1
    item = outbox.load(RUN_ID)
    assert item is not None and item.attempts == 0, "deferral is not a delivery failure"
    assert outbox.due(CREATED + timedelta(hours=12))[0].run_id == RUN_ID


def test_flush_defers_a_sink_the_gate_no_longer_consents(tmp_path):
    """The CURRENT consent gate (FR-011): an item whose sink is no longer
    consented is deferred — never egressed, never retried into the void."""
    _consented_config(tmp_path, sinks=("events",))  # otlp is NOT consented
    outbox = Outbox(tmp_path)
    outbox.write(_item(kind="otlp-send"), scrub_run(_final_run()))

    def _never(item, payload, spans):
        raise AssertionError("a non-consented sink must never egress")

    result = flush(tmp_path, now=CREATED, transport=_never, quiet=True)

    assert result.deferred == 1
    item = outbox.load(RUN_ID)
    assert item is not None and item.attempts == 0
    assert result.delivered == 0 and result.dead_lettered == 0


def test_flush_derives_spans_remote_hash_only_for_repo(tmp_path):
    """T007 on the flush path: the spans the sink receives are the projected
    trace — root + one `dk.gate` per `Run.gates`, and the repository appears
    ONLY as the sidecar's remote hash, never a URL or path."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    payload = scrub_run(
        _final_run(
            gates=[
                GateResult(name="tests", command="make test", exit_code=0, elapsed_ms=120),
                GateResult(name="ruff", command="ruff check .", exit_code=1, elapsed_ms=50),
            ]
        )
    )
    outbox.write(_item(), payload)
    seen: list = []

    flush(tmp_path, now=CREATED, transport=_stub_transport(200, seen=seen), quiet=True)

    _, body, spans = seen[0]
    assert [s.name for s in spans] == ["dk.run", "dk.gate", "dk.gate"]
    assert body == payload, "the wire body is the scrubbed record itself"
    root, first, second = spans
    assert root.attributes["dk.repo.remote_hash"] == REMOTE_HASH
    assert first.attributes["dk.gate.name"] == "tests"
    assert first.attributes["dk.gate.passed"] is True
    assert second.attributes["dk.gate.passed"] is False
    assert second.status == "error"


def test_post_to_sink_maps_http_responses_to_status(monkeypatch):
    """The real transport seam (urllib): a 2xx returns its code, an HTTPError
    returns ITS code, and a transport failure returns `NETWORK_ERROR` — the
    three answers the state machine branches on."""
    calls: list = []
    monkeypatch.setattr("dkify.telemetry.flush._authorization", lambda item: "Bearer test")

    class _FakeResponse:
        def __init__(self, status: int) -> None:
            self.status = status

        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> bool:
            return False

    def _ok(request, timeout=None):
        calls.append(request)
        return _FakeResponse(200)

    monkeypatch.setattr(urllib.request, "urlopen", _ok)
    assert post_to_sink(_item(org_id="org_acme"), scrub_run(_final_run()), []).status == 200
    assert calls[0].method == "POST"
    assert calls[0].full_url == "https://otlp.datakinetic.com"
    assert _request_header(calls[0], "Content-Type") == "application/json"

    def _bad(request, timeout=None):
        raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", _bad)
    assert post_to_sink(_item(org_id="org_acme"), {}, []).status == 400

    def _unreachable(request, timeout=None):
        raise URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _unreachable)
    assert post_to_sink(_item(org_id="org_acme"), {}, []).status == NETWORK_ERROR


def test_post_to_sink_harness_carries_idempotency_key(monkeypatch):
    """The harness seam's contract: `Content-Type: application/json` and
    `Idempotency-Key: run_id`, so a replayed POST is a 409 (delivered), never
    a duplicate row in the sink."""
    captured: dict = {}
    monkeypatch.setattr("dkify.telemetry.flush._authorization", lambda item: "Bearer test")

    class _FakeResponse:
        status = 201

        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> bool:
            return False

    def _fake(request, timeout=None):
        captured["request"] = request
        return _FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", _fake)
    status = post_to_sink(
        _item(kind="harness-events", org_id="org_acme", endpoint="https://api.datakinetic.com"),
        scrub_run(_final_run()),
        [],
    )
    request = captured["request"]
    assert status.status == 201
    assert _request_header(request, "Idempotency-Key") == RUN_ID
    assert _request_header(request, "Content-Type") == "application/json"

def test_detached_flush_uses_current_installation_with_hostile_path(tmp_path, monkeypatch):
    """Exercise actual child CLI flush, not a PATH-selected legacy executable. [NOLOG]"""
    import os
    import sys
    from dkify.telemetry import exporter

    (tmp_path / '.dk').mkdir()
    marker = tmp_path / 'wrong-installation'
    fake = tmp_path / 'dkify'
    fake.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\nexit 99\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path) + os.pathsep + os.environ.get('PATH', ''))
    monkeypatch.setenv('DK_TELEMETRY', '0')
    monkeypatch.setenv('PYTHONPATH', str(Path(exporter.__file__).resolve().parents[2]))
    real_popen = subprocess.Popen
    children = []
    def capture(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        children.append(child)
        return child
    monkeypatch.setattr(subprocess, 'Popen', capture)
    assert exporter.FLUSH_ARGV[:3] == (sys.executable, '-m', 'dkify')
    exporter._spawn_flush(tmp_path)
    assert len(children) == 1
    assert children[0].wait(timeout=30) == 0
    assert not marker.exists()


# ---------- app runs stay local (spec 015 FR-029, A002) ----------

def test_an_app_run_is_withheld_under_the_named_refusal_not_rejected(tmp_path, monkeypatch, capsys):
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY
    from tests.app_harness_fixtures import make_harness

    _consented_config(tmp_path, sinks=("events", "otlp"))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    make_harness(tmp_path, "dataset")
    monkeypatch.setattr("dkify.run_sync.project_sync_run",
                        lambda *a, **k: pytest.fail("an app run was projected for the wire"))

    assert export_run(_final_run(command="dataset-onboard"), tmp_path) == 0
    assert list(Outbox(tmp_path).items()) == []
    assert calls == []
    err = capsys.readouterr().err
    assert APP_COMMAND_LOCAL_ONLY in err
    assert "rejected invalid contract" not in err


def test_a_core_run_still_exports_beside_a_harness(tmp_path, monkeypatch):
    from tests.app_harness_fixtures import make_harness

    _consented_config(tmp_path, sinks=("events",))
    _no_remote(monkeypatch)
    _capture_popen(monkeypatch)
    make_harness(tmp_path, "dataset")
    assert export_run(_final_run(), tmp_path) == 1


@pytest.mark.parametrize('how', ['deleted', 'corrupt', 'empty-registry'])
def test_an_app_run_whose_harness_is_gone_never_reaches_the_outbox(tmp_path, monkeypatch, how):
    """Withholding fails closed (review of #493): the run is never queued as `dk-<id>`."""
    import shutil

    from dkify.command_registry import Registry
    from tests.app_harness_fixtures import make_harness

    _consented_config(tmp_path, sinks=("events", "otlp"))
    _no_remote(monkeypatch)
    calls = _capture_popen(monkeypatch)
    make_harness(tmp_path, "dataset")
    if how == "deleted":
        shutil.rmtree(tmp_path / "harness")
    elif how == "corrupt":
        (tmp_path / "harness/dataset/harness.yaml").write_text("name: [broken\n")
    else:
        monkeypatch.setattr(Registry, "build",
                            classmethod(lambda cls, *a, **k: (_ for _ in ()).throw(OSError("x"))))
    assert export_run(_final_run(command="dataset-onboard"), tmp_path) == 0
    assert list(Outbox(tmp_path).items()) == []
    assert calls == []
