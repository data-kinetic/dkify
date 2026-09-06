"""`events.py` — harness delivery is gated on a live route probe (FR-017 / SC-012).

The harness sink (`POST /orgs/:orgId/harness/runs`) is owned by the carbon
monorepo plan; this module must never be built against a sink that is not
there. The load-bearing tests are the two SC-012 cases, both with a STUBBED
probe: `test_no_harness_events_on_404` (the probe answers 404 → the route does
not exist → a `harness-events` item is deferred, never emitted, no attempt
burned) and `test_emits_on_401` (the probe answers 401 → the route exists
behind Clerk auth → the item is delivered, journaled as `harness-events`, and
deleted from the outbox).

`probe_harness_runs` itself is exercised through its `transport=` seam (the
same injection style the flush's `transport=` uses), so the whole file —
probe, ready-gate, and flush wiring — runs with zero sockets. The probe's
invariant: only 404 (and an unreachable API) mean "not ready"; every answer
the route gives proves it exists.

Tags: `[BRKR]` `[IDMPT]` `[PRIVY]`.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from dkify.config import write_config
from dkify.ledger.schema import GateResult, Run, TokenUsage, utc_now
from dkify.telemetry.events import (
    NETWORK_ERROR,
    harness_ready,
    probe_harness_runs,
    probe_url,
)
from dkify.telemetry.flush import flush
from dkify.telemetry.outbox import Outbox, OutboxItem
from dkify.telemetry.project import scrub_run

CREATED = datetime(2026, 9, 6, 12, 0, 0, tzinfo=UTC)
RUN_ID = "2026-09-06T12-00-00Z-dk.plan-a1b2c3"
REMOTE_HASH = "sha256:" + "ab" * 32
ORG_ID = "acme"
ENDPOINT = "https://api.datakinetic.com"


def _item(**overrides) -> OutboxItem:
    """A real `OutboxItem` as the exporter will construct it — never a fixture dict."""
    base = {
        "run_id": RUN_ID,
        "kind": "harness-events",
        "created_at": CREATED.isoformat(),
        "remote_hash": REMOTE_HASH,
        "endpoint": ENDPOINT,
    }
    base.update(overrides)
    return OutboxItem(**base)


def _consented_config(
    tmp_path: Path, *, sinks: tuple[str, ...] = ("events",)
) -> None:
    """The three consent keys — enabled, an org, and the named sinks on.

    Written through the REAL `dkify.config.write_config`, exactly as
    `telemetry enable` leaves a project (FR-011).
    """
    block: dict = {"enabled": True, "org_id": ORG_ID}
    for sink in sinks:
        block[sink] = {"enabled": True}
    write_config(tmp_path, {"telemetry": block})


def _final_run(**overrides) -> Run:
    """A real, finalized `Run` — the shape every pipeline leaves in the ledger."""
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
        "task_id": "T025",
        "started_at": now,
        "ended_at": now,
        "outcome": "done",
        "tokens": TokenUsage(prompt=100, completion=200, thinking=50),
        "turns": 3,
        "cost_estimate_usd": 0.42,
        "cost_actual_usd": None,
        "cost_is_stale": False,
        "files_touched": [],
        "gates": [
            GateResult(name="tests", command="make test", exit_code=0, elapsed_ms=120)
        ],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {"ok": True, "outcome": "done"},
        "worktree": None,
        "session_token": None,
        "error": None,
    }
    base.update(overrides)
    return Run(**base)


def _status(status: int):
    """A probe transport stub answering `status` — the seam `transport=` exists for."""

    def transport(url: str) -> int:
        return status

    return transport


def _stub_transport(status: int, *, seen: list | None = None):
    """The flush delivery seam: returns `status`, records calls when asked."""

    def transport(item, payload, spans):
        if seen is not None:
            seen.append((item, payload, spans))
        return status

    return transport


def _journal_entries(tmp_path: Path) -> list[dict]:
    journal = tmp_path / ".dk" / "telemetry" / "sent.jsonl"
    if not journal.exists():
        return []
    return [json.loads(line) for line in journal.read_text().splitlines()]


# --- the probe itself (FR-017) -----------------------------------------------


def test_probe_url_names_the_org_route():
    """The probed route is the contract's `POST /orgs/:orgId/harness/runs` on
    the configured endpoint — and a trailing slash does not change it."""
    assert probe_url(ENDPOINT, ORG_ID) == "https://api.datakinetic.com/orgs/acme/harness/runs"
    assert probe_url("https://api.datakinetic.com/", ORG_ID) == (
        "https://api.datakinetic.com/orgs/acme/harness/runs"
    )


def test_probe_404_means_not_ready():
    """A 404 is the one answer that proves the route is absent (FR-017): the
    gate stays closed — nothing in dkify may emit against a missing sink."""
    assert probe_harness_runs(ENDPOINT, ORG_ID, transport=_status(404)) is False


def test_probe_401_means_ready():
    """A 401 is the probe's proof the route EXISTS behind Clerk auth — the
    merge-gate answer SC-012 is defined on."""
    assert probe_harness_runs(ENDPOINT, ORG_ID, transport=_status(401)) is True


def test_probe_unreachable_api_fails_closed():
    """A network error proves nothing about the route — the gate fails closed
    (no harness events) until the route demonstrably exists."""
    assert probe_harness_runs(ENDPOINT, ORG_ID, transport=_status(NETWORK_ERROR)) is False


def test_probe_any_answering_status_means_ready():
    """Only 404 (or unreachable) means "not there". A 403/405/429/5xx is an
    existing route answering — ready, because the question is existence."""
    for status in (400, 403, 405, 429, 500, 503):
        assert probe_harness_runs(ENDPOINT, ORG_ID, transport=_status(status)) is True


# --- the ready gate off the consent config ------------------------------------


def test_harness_ready_inert_without_org(tmp_path):
    """No tenant → nothing to probe, nothing to emit: `harness_ready` is
    False without touching the network."""
    write_config(
        tmp_path,
        {"telemetry": {"enabled": True, "org_id": None, "events": {"enabled": True}}},
    )

    def _forbid(url: str) -> int:
        raise AssertionError("no probe without a tenant")

    assert harness_ready(tmp_path, transport=_forbid) is False


def test_harness_ready_inert_without_endpoint(tmp_path):
    """No sink URL → nothing to probe: `harness_ready` is False without
    touching the network."""
    write_config(
        tmp_path,
        {
            "telemetry": {
                "enabled": True,
                "org_id": ORG_ID,
                "events": {"enabled": True, "endpoint": None},
            }
        },
    )

    def _forbid(url: str) -> int:
        raise AssertionError("no probe without an endpoint")

    assert harness_ready(tmp_path, transport=_forbid) is False


def test_harness_ready_probes_the_configured_route(tmp_path):
    """With a tenant and the events endpoint, `harness_ready` probes exactly
    the org-scoped route the contract names — and reports the answer."""
    _consented_config(tmp_path)
    seen: list[str] = []

    def _transport(url: str) -> int:
        seen.append(url)
        return 401

    assert harness_ready(tmp_path, transport=_transport) is True
    assert seen == ["https://api.datakinetic.com/orgs/acme/harness/runs"]

    def _missing(url: str) -> int:
        return 404

    assert harness_ready(tmp_path, transport=_missing) is False


# --- SC-012: the flush honors the probe, nothing else does -------------------


def test_no_harness_events_on_404(tmp_path):
    """SC-012: while the stubbed probe says 404 (not-ready), a `harness-events`
    item is DEFERRED — no egress attempt, no attempt burned, no journal, item
    intact for a later pass."""
    _consented_config(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    def _never(item, payload, spans):
        raise AssertionError("harness egress attempted while the probe says 404")

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_never,
        harness_probe=lambda _root: False,  # stubbed probe: route does not exist
        quiet=True,
    )

    assert result.deferred == 1 and result.total == 1
    assert result.delivered == 0 and result.dead_lettered == 0
    item = outbox.load(RUN_ID)
    assert item is not None and item.attempts == 0
    assert _journal_entries(tmp_path) == []
    assert not outbox.dead_dir.exists()


def test_emits_on_401(tmp_path):
    """SC-012: once the stubbed probe says 401 (ready), the harness item is
    DELIVERED — the sink receives the scrubbed, re-validated payload, the
    journal records the `harness-events` line, and the item leaves the outbox."""
    _consented_config(tmp_path)
    outbox = Outbox(tmp_path)
    payload = scrub_run(_final_run())
    outbox.write(_item(), payload)
    seen: list = []

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_stub_transport(201, seen=seen),
        harness_probe=lambda _root: True,  # stubbed probe: route exists
        quiet=True,
    )

    assert result.delivered == 1 and result.total == 1

    # the wire carried the scrubbed record itself
    assert len(seen) == 1
    _, body, _spans = seen[0]
    assert body == payload

    # delivered: gone from the outbox, one journal line in the sent shape
    assert outbox.load(RUN_ID) is None
    entries = _journal_entries(tmp_path)
    assert len(entries) == 1
    assert entries[0] == {
        "ts": CREATED.isoformat(),
        "kind": "harness-events",
        "run_id": RUN_ID,
        "payload_sha256": hashlib.sha256(
            json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "bytes": len(
            json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        ),
        "endpoint": ENDPOINT,
        "http_status": 201,
    }


def test_harness_409_replay_counts_as_delivered(tmp_path):
    """The harness path's idempotency (`Idempotency-Key: run_id`): a 409 — the
    sink already stored this run — is delivery, not a failure: journaled,
    deleted, no retry."""
    _consented_config(tmp_path)
    outbox = Outbox(tmp_path)
    outbox.write(_item(), scrub_run(_final_run()))

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_stub_transport(409),
        harness_probe=lambda _root: True,
        quiet=True,
    )

    assert result.delivered == 1
    assert outbox.load(RUN_ID) is None
    assert _journal_entries(tmp_path)[0]["http_status"] == 409


# --- the probe is a pass-level decision, not a per-item loop -----------------


def test_probe_not_consulted_for_an_otlp_only_pass(tmp_path):
    """The probe is a network call: a pass with no harness item never runs it —
    an `otlp` flush stays local regardless of the harness route."""
    _consented_config(tmp_path, sinks=("otlp",))
    outbox = Outbox(tmp_path)
    outbox.write(_item(kind="otlp-send", endpoint="https://otlp.datakinetic.com"), scrub_run(_final_run()))

    def _probe(root: Path) -> bool:
        raise AssertionError("the harness probe must not run for an otlp-only pass")

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_stub_transport(200),
        harness_probe=_probe,
        quiet=True,
    )

    assert result.delivered == 1


def test_probe_answered_once_per_pass(tmp_path):
    """Two due harness items share ONE probe answer per flush pass — the probe
    decides the route's existence, and it does not change mid-pass."""
    _consented_config(tmp_path)
    outbox = Outbox(tmp_path)
    for run_id in (RUN_ID, "2026-09-06T12-00-01Z-dk.plan-d4e5f6"):
        outbox.write(
            _item(run_id=run_id),
            scrub_run(_final_run(run_id=run_id)),
        )
    calls: list = []

    def _probe(root: Path) -> bool:
        calls.append(root)
        return True

    result = flush(
        tmp_path,
        now=CREATED,
        transport=_stub_transport(200),
        harness_probe=_probe,
        quiet=True,
    )

    assert result.delivered == 2
    assert len(calls) == 1