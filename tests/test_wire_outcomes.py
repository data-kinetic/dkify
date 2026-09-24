"""Local outcomes newer than the frozen v1 wire enum are projected onto it on EVERY
export path (fleet sync and telemetry alike), never sent raw (#365 review).

`dependency_unmet` (#252), `discarded` (#256), `done_with_findings`, `config_error` and
`auth_error` exist only locally; the Carbon-certified `dk.run.v1` enum is frozen. Fleet
sync projected them; telemetry's `scrub_run` sent them as-is, so a sink validating the
certified schema rejected the payload.
"""

import pytest

from dkify.ledger.schema import wire_outcome
from dkify.run_sync import WIRE_OUTCOMES
from dkify.telemetry.project import scrub_run
from dkify.telemetry.spans import spans_from_run


@pytest.mark.parametrize("local, wire", [
    ("dependency_unmet", "cancelled"), ("discarded", "cancelled"),
    ("done_with_findings", "done"), ("config_error", "failed"), ("auth_error", "failed"),
    ("done", "done"), ("gate_failed", "gate_failed"), (None, None),
])
def test_every_local_outcome_projects_onto_the_frozen_wire(local, wire):
    assert wire_outcome(local) == wire
    if wire is not None:
        assert wire in WIRE_OUTCOMES


def _run(outcome):
    return {"run_id": "2026-09-24T00-00-00Z-dk-implement-abc", "command": "dk-implement",
            "kind": "task", "outcome": outcome, "started_at": "2026-09-24T00:00:00+00:00",
            "ended_at": "2026-09-24T00:00:01+00:00"}


@pytest.mark.parametrize("local", ["dependency_unmet", "discarded", "config_error", "auth_error"])
def test_telemetry_never_sends_a_local_only_outcome(local):
    assert scrub_run(_run(local))["outcome"] in WIRE_OUTCOMES


def test_the_span_outcome_attribute_matches_the_payload():
    spans = spans_from_run(_run("dependency_unmet"))
    root = spans[0]
    assert root.attributes.get("dk.outcome") == "cancelled"
