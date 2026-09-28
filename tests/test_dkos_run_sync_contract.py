"""The pinned DK-OS run-sync contract: what dkify's operational run sync sends. [NOLOG]

A sibling of `fixtures/contracts/dkos-mesh-client/v1.json` (#479) for `POST /v1/run-sync`
(#480). This test drives the REAL `dkify.operational_sync` (enqueue, then `sync`) against
a loopback DK-OS with T028's replay semantics (`tests/dkos_run_sync_stub.py`), records
every request and response, and fails when the recording differs from
`fixtures/contracts/dkos-run-sync/v1.json`.

Regenerate after an intended wire change:

    DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dkos_run_sync_contract.py

The bearer token never reaches the fixture: it is recorded as `Bearer <REDACTED>`.
"""
from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import jsonschema

from dkify import dkos
from dkify import operational_sync as s
from dkify.ledger.schema import Run
from dkify.run_sync import canonical_bytes, content_hash, envelope
from dkify.store.db import open_store
from tests.dkos_run_sync_stub import CLERK_ORG, SLUG, TOKEN, DkosRunSync

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/contracts/dkos-run-sync/v1.json"
SYNC_V2 = json.loads((Path(__file__).resolve().parents[1] / "schemas/dk.run.sync.v2.json").read_text())
#: `dk.run.receipt.v1` in DK-OS's openapi (`additionalProperties: false`).
RECEIPT_KEYS = {"schema", "mutation_id", "run_id", "content_hash", "id", "stored", "replayed"}
REGENERATE = "DKIFY_REGENERATE_CONTRACT_FIXTURES"
REPOSITORY = "00000000-0000-4000-8000-000000000101"
WORKSPACE = "00000000-0000-4000-8000-000000000102"
STARTED = datetime(2026, 9, 28, 12, 0, tzinfo=UTC)
ENDED = datetime(2026, 9, 28, 12, 1, tzinfo=UTC)

#: Recorded headers, in canonical case. Any other request header fails the test.
RECORDED = ("Accept", "Authorization", "Content-Type", "Idempotency-Key", "User-Agent", "X-DKOS-Org")
TRANSPORT = {"host", "accept-encoding", "connection", "content-length"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _run(run_id: str) -> Run:
    return Run(run_id=run_id, command="dk-implement", kind="task", task_id="T001", started_at=STARTED,
               ended_at=ENDED, outcome="done")


class _Names:
    """Mutation ids are uuid5 of the endpoint, which here has a random loopback port. They
    are recorded as `<mutation:N>`, numbered in order of first appearance."""

    def __init__(self):
        self.names: dict[str, str] = {}

    def __call__(self, value):
        if isinstance(value, dict):
            return {k: self(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self(v) for v in value]
        if isinstance(value, str) and value in self.names:
            return self.names[value]
        return value

    def learn(self, mutation_id: str) -> None:
        self.names.setdefault(mutation_id, f"<mutation:{len(self.names) + 1}>")


def _normalize(seen: dict, names: _Names) -> dict:
    headers = seen["headers"]
    unexpected = {n.lower() for n in headers.keys()} - TRANSPORT - {n.lower() for n in RECORDED}
    assert not unexpected, f"unrecorded request header(s): {sorted(unexpected)}"
    body = json.loads(seen["body"]) if seen["body"] else None
    if body is not None:
        # The bytes on the wire are the RFC 8785 form that `content_hash` describes.
        assert seen["body"] == canonical_bytes(body)
        # ...and `content_hash` is the digest of `run` — except where the script corrupted
        # it on purpose, which DK-OS answers with 400.
        assert (body["content_hash"] == content_hash(body["run"])) is (seen["response"]["status"] != 400)
        names.learn(body["mutation_id"])
    recorded = {}
    for name in RECORDED:
        value = headers.get(name)
        if value is None:
            continue
        if name == "Authorization":
            assert value == f"Bearer {TOKEN}"
            value = "Bearer <REDACTED>"
        elif name == "Idempotency-Key":
            assert body is not None and value == body["mutation_id"], "Idempotency-Key must be the mutation_id"
        elif name == "User-Agent":
            assert re.fullmatch(r"dkify/\S+", value)
            value = "dkify/<version>"
        recorded[name] = value
    return {"request": names({"method": seen["method"], "path": seen["path"], "headers": recorded, "body": body}),
            "response": names(seen["response"])}


def _record(tmp_path, monkeypatch) -> dict:
    dkos._CONFIRMED.clear()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(s.auth, "bound_credential",
                        lambda *, profile, org_id=None, api_base=None: SimpleNamespace(
                            token=TOKEN, org_id=org_id, api_base=api_base, source="oauth"))
    root = tmp_path / "checkout"
    root.mkdir()
    names = _Names()
    interactions = []
    with DkosRunSync() as server:
        binding = {"repository_id": REPOSITORY, "workspace_id": WORKSPACE, "org_id": CLERK_ORG,
                   "api_base": server.base, "profile": "default", "org_slug": SLUG, "run_sync": "dk.run.sync.v1",
                   "state": "registered"}
        monkeypatch.setattr(s, "load_binding", lambda _root, include_pending=False: binding)

        def step(name, setup, prepare=None):
            if prepare:
                prepare()
            before = len(server.seen)
            report = s.sync(root)
            interactions.append({"name": name, "setup": setup,
                                 "exchanges": [_normalize(r, names) for r in server.seen[before:]],
                                 "handled": names(report)})

        def enqueue(run_id):
            assert s.enqueue(root, _run(run_id), detach=False)

        step("first send is stored", "enqueue run-1", lambda: enqueue("run-1"))
        step("DK-OS unavailable: the row stays pending", "enqueue run-2; DK-OS answers 503 without storing",
             lambda: (enqueue("run-2"), setattr(server, "outages", 1)))
        step("the pending row drains with its first key", "none")
        step("receipt lost on the way back", "enqueue run-3; DK-OS stores it, then answers 503",
             lambda: (enqueue("run-3"), setattr(server, "lost", 1)))
        step("the re-send is replayed, and counts as synced", "none")

        def clash():
            enqueue("run-4")
            with open_store(root) as connection:
                payload = json.loads(connection.execute(
                    "SELECT payload FROM operational_run_sync WHERE state='pending'").fetchone()["payload"])
            server.store({**payload, "run": {**payload["run"], "attempt": 2}})
        step("the key was stored with other bytes: conflict, never retried",
             "enqueue run-4; DK-OS already holds its mutation_id for a different envelope", clash)
        step("a conflicted row is not sent again", "none")

        def tamper():
            enqueue("run-7")
            with open_store(root) as connection:
                row = connection.execute("SELECT id, payload FROM operational_run_sync WHERE state='pending'").fetchone()
                payload = {**json.loads(row["payload"]), "content_hash": "sha256:" + "0" * 64}
                connection.execute("UPDATE operational_run_sync SET payload=? WHERE id=?",
                                   (json.dumps(payload), row["id"]))
        step("DK-OS refuses the bytes (400): rejected, never re-sent",
             "enqueue run-7, then corrupt its queued content_hash", tamper)
        step("a rejected row is not sent again", "none")
        step("the credential lacks dkos:runs:write (403): nothing more goes to the org this pass",
             "enqueue run-8 and run-9; the bearer's scopes lack dkos:runs:write",
             lambda: (enqueue("run-8"), enqueue("run-9"), setattr(server, "scopes", ["dkos:mesh:read"])))
        step("with the scope granted, both drain", "the bearer now carries dkos:runs:write",
             lambda: setattr(server, "scopes", ["dkos:runs:write"]))

        def carbon_era_v1():
            from tests.test_operational_sync import queue_as_before_480
            queued = queue_as_before_480(root, {**binding, "run_sync": None}, _run("run-5"))
            assert queued["schema"] == "dk.run.sync.v1"
            names.learn(queued["mutation_id"])
        step("a row queued as v1 for Carbon drains as v2 under its first key",
             "a dk.run.sync.v1 row queued by dkify before #480 (Carbon /orgs/:org/runs/sync)", carbon_era_v1)

        # An enrollment from before #479 has no slug: nothing is sent, and the report says why.
        before = len(server.seen)
        del binding["org_slug"]
        dkos._CONFIRMED.clear()
        enqueue("run-6")
        refused = s.sync(root)
        assert len(server.seen) == before, "a row without a confirmed slug reached the wire"
    return {
        "schema": "dk.dkos-run-sync.v1",
        "client": {"name": "dkify", "implementation": "dkify.operational_sync.sync"},
        "wire": {"method": "POST", "path": "{api_base}/v1/run-sync", "orgHeader": "X-DKOS-Org", "org": SLUG,
                 "idempotencyKey": "the envelope's mutation_id", "body": "dk.run.sync.v2, RFC 8785 bytes",
                 "slugConfirmation": "GET {api_base}/v1/session with X-DKOS-Org, once per process",
                 "contract": "data-kinetic/dk-os apps/api/openapi.json (#480, DK-OS T028)"},
        "redaction": {
            "Authorization": "Bearer <REDACTED> — the bearer token is never recorded [NOLOG]",
            "mutation_id": "<mutation:N> — uuid5 over the endpoint, whose loopback port is random",
            "User-Agent": "dkify/<version> — the client sends `dkify/` + its release",
        },
        "interactions": interactions,
        "notSent": [{"name": "an enrollment without a DK-OS org slug (before #479)",
                     "handled": {"pending": refused["pending"], "remedy": refused["remedy"]}}],
    }


def test_the_run_sync_wire_matches_the_pinned_fixture(tmp_path, monkeypatch):
    recorded = _record(tmp_path, monkeypatch)
    text = json.dumps(recorded, indent=2) + "\n"
    assert TOKEN not in text
    if os.environ.get(REGENERATE):
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(text)
    assert FIXTURE.is_file(), f"missing {FIXTURE}; regenerate with {REGENERATE}=1"
    assert recorded == json.loads(FIXTURE.read_text()), (
        "dkify's DK-OS run-sync wire drifted from fixtures/contracts/dkos-run-sync/v1.json. If the "
        f"change is intended, regenerate with {REGENERATE}=1, bump the fixture version when DK-OS "
        "must change too, and tell DK-OS.")


def test_the_pinned_exchanges_keep_the_replay_and_conflict_semantics():
    pinned = json.loads(FIXTURE.read_text())
    posts = [e for i in pinned["interactions"] for e in i["exchanges"] if e["request"]["method"] == "POST"]
    assert posts and all(e["request"]["path"] == "/v1/run-sync" for e in posts)
    for exchange in posts:
        request = exchange["request"]
        assert request["headers"]["X-DKOS-Org"] == pinned["wire"]["org"]
        assert request["headers"]["Authorization"] == "Bearer <REDACTED>"
        assert request["headers"]["Idempotency-Key"] == request["body"]["mutation_id"]
        assert request["body"]["schema"] == "dk.run.sync.v2"
        jsonschema.validate(request["body"], SYNC_V2)
        if exchange["response"]["status"] == 200:
            assert set(exchange["response"]["body"]) == RECEIPT_KEYS
    by_name = {i["name"]: i for i in pinned["interactions"]}
    replay = by_name["the re-send is replayed, and counts as synced"]["exchanges"][0]
    lost = by_name["receipt lost on the way back"]["exchanges"][0]
    assert replay["request"] == lost["request"] and replay["response"]["body"]["replayed"] is True
    drained = by_name["the pending row drains with its first key"]["exchanges"][0]
    down = by_name["DK-OS unavailable: the row stays pending"]["exchanges"][0]
    assert drained["request"] == down["request"]
    conflict = by_name["the key was stored with other bytes: conflict, never retried"]
    assert conflict["exchanges"][0]["response"] == {"status": 409, "body": {"error": "conflict",
                                                                           "reason": "idempotency_key_reused"}}
    assert by_name["a conflicted row is not sent again"]["exchanges"] == []
    assert by_name["a rejected row is not sent again"]["exchanges"] == []
    rejected = by_name["DK-OS refuses the bytes (400): rejected, never re-sent"]
    assert rejected["exchanges"][0]["response"]["status"] == 400 and rejected["handled"]["held"][0]["state"] == "rejected"
    denied = by_name["the credential lacks dkos:runs:write (403): nothing more goes to the org this pass"]
    assert [e["response"] for e in denied["exchanges"]] == [
        {"status": 403, "body": {"error": "forbidden", "scope": "dkos:runs:write"}}]
    assert "dkos:runs:write" in denied["handled"]["remedy"][0] and denied["handled"]["pending"] == 2
    assert by_name["with the scope granted, both drain"]["handled"]["accepted"] == 2
    assert not any("/orgs/" in e["request"]["path"] for i in pinned["interactions"] for e in i["exchanges"])


#: Every key the pinned exchanges carry, derived by `envelope` BEFORE `recurrence` existed
#: (#483), for a fixed binding: the fixture redacts mutation ids (the loopback port is
#: random), so the key is pinned here, from the recorded bytes, instead. The last row adds
#: a feature section to run-1's bytes. [FROZN]
PINNED_BINDING = "http://127.0.0.1:0|dkos-demo|default"
PINNED_KEYS = {
    "run-1": "61e8f71c-4b0a-5654-96af-d14f014dde80",
    "run-2": "cb81d902-8c06-5eb2-9a88-811c73df68a7",
    "run-3": "aa2adc23-6dca-5f11-a3f3-28304b1c1347",
    "run-4": "f67ce92d-ea76-5d9a-97ad-5e9695c6c107",
    "run-7": "9b700971-8d22-59f3-8f38-85b1b426df9a",
    "run-8": "85049076-36fe-522b-bab1-60ee2076662b",
    "run-9": "db98ed95-1820-5c6f-b828-7f1ee4941b41",
    "run-5": "eb7d06db-44c6-597a-b250-0f8be9bf5dfb",
}
PINNED_FEATURE_KEY = "b2c217b0-fda7-5d8b-8aec-bfd76928133b"


def test_recurrence_zero_keeps_every_pinned_key_byte_for_byte():
    pinned = json.loads(FIXTURE.read_text())
    runs = {}
    for interaction in pinned["interactions"]:
        for exchange in interaction["exchanges"]:
            if exchange["request"]["body"]:
                runs.setdefault(exchange["request"]["body"]["run"]["run_id"], exchange["request"]["body"]["run"])
    assert set(runs) == set(PINNED_KEYS), "a pinned exchange was added or removed; pin its key too"
    for run_id, run in runs.items():
        for derived in (envelope(run, binding=PINNED_BINDING, version=2),
                        envelope(run, binding=PINNED_BINDING, version=2, recurrence=0)):
            assert derived["mutation_id"] == PINNED_KEYS[run_id], run_id
        assert envelope(run, binding=PINNED_BINDING, version=2, recurrence=1)["mutation_id"] != PINNED_KEYS[run_id]
    body = {"slug": "030-dkv3-fortnight", "number": 30, "graph": None, "stage_status": None,
            "hashes": {"spec": None, "plan": None, "tasks": "sha256:" + "0" * 64}}
    section = {**body, "content_hash": content_hash(body)}
    for recurrence in ({}, {"recurrence": 0}):
        assert envelope(runs["run-1"], binding=PINNED_BINDING, version=2, feature=section,
                        **recurrence)["mutation_id"] == PINNED_FEATURE_KEY
