"""A fresh local integrity-check run plus authenticated persistence readback. [NOLOG]

No historical run, unscoped probe, or manually edited evidence file can certify a
new invocation. This command does not change consent or promote deployment gates.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from dkify import __version__
from dkify.ledger import Ledger
from dkify.ledger.schema import Run, utc_now
from dkify.run_sync import content_hash
from dkify.store.db import open_store
from dkify.telemetry import consent, journal
from dkify.telemetry.exporter import export_run
from dkify.telemetry.flush import _authorization, flush
from dkify.telemetry.outbox import Outbox


@dataclass(frozen=True)
class Verification:
    verified: bool
    state: str
    run_id: str | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {"schema": "dk.telemetry.verification.v1", **asdict(self)}


def verify_live(project_root: Path) -> Verification:
    root = Path(project_root)
    if not consent.enabled(root, sink="events"):
        return Verification(False, "blocked", detail="Carbon events consent is disabled")
    # A real local operation whose new correlation ID is generated in this invocation.
    run = Run(run_id=f"verify-{uuid4()}", command="dk.telemetry.verify", kind="command",
              started_at=utc_now(), dry_run=True)
    with open_store(root) as connection:
        passed = connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    run.outcome = "done" if passed else "gate_failed"
    run.ended_at = utc_now()
    Ledger(root).save(run, export=False)
    export_run(run, root, detach=False)
    items = [item for item in Outbox(root).items() if item.run_id == run.run_id and item.kind == "harness-events"]
    if len(items) != 1:
        return Verification(False, "blocked", run.run_id, "fresh run could not be queued")
    item = items[0]
    submitted = Outbox(root).load_payload(item.delivery_id)
    flush(root, quiet=True)
    entries = [entry for entry in journal.entries_for(root, run.run_id)
               if entry.get("mutation_id") == item.mutation_id and entry.get("kind") == item.kind]
    if not entries or not isinstance(entries[-1].get("receipt"), dict):
        return Verification(False, "pending", run.run_id, "fresh delivery lacks a durable receipt")
    receipt = entries[-1]["receipt"]
    authorization = _authorization(item)
    if not authorization:
        return Verification(False, "blocked", run.run_id, "credential binding is unavailable")
    request = urllib.request.Request(
        f"{item.api_base}/orgs/{quote(item.org_id, safe='')}/runs/{quote(receipt['id'], safe='')}",
        headers={"User-Agent": f"dkify/{__version__}"})
    request.add_unredirected_header("Authorization", authorization)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.loads(response.read())
            valid = (response.status == 200 and isinstance(body, dict)
                     and body.get("runId") == run.run_id
                     and body.get("syncPayload", {}).get("run_id") == run.run_id
                     and body.get("syncPayloadHash") == item.content_hash
                     and content_hash(body.get("syncPayload")) == item.content_hash
                     and body.get("syncPayload") == submitted["run"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, urllib.error.HTTPError):
        valid = False
    return Verification(valid, "verified" if valid else "failed", run.run_id,
                        "new run matched authenticated readback" if valid else "authenticated readback did not match")
