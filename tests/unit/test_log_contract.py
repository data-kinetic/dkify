"""`dk.log.v1` and `dk.metrics.v1` are contracts, not conventions (issue #197).

A producer that emits a line without `event`/`ts`, or a metric name outside `dk_*`, fails here rather than passing
silently — which is the whole point of writing them down.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

HUB = Path(__file__).resolve().parents[5]
LOG_SCHEMA = HUB / "schemas" / "dk.log.v1.json"
METRICS = HUB / "schemas" / "dk.metrics.v1.json"
pytestmark = pytest.mark.skipif(
    not LOG_SCHEMA.is_file(),
    reason="monorepo-only: requires schemas/dk.log.v1.json from the dk monorepo",
)

NAME = re.compile(r"^dk_[a-z][a-z0-9_]*$")
LABEL = re.compile(r"^[a-z][a-z0-9_]*$")
TYPES = {"counter", "gauge", "histogram", "summary"}
UNITS = {"1", "seconds", "bytes", "usd", "count"}


def validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(LOG_SCHEMA.read_text(encoding="utf-8")))


def test_the_log_contract_exists_and_is_versioned() -> None:
    doc = json.loads(LOG_SCHEMA.read_text(encoding="utf-8"))
    assert doc["$id"].endswith("/dk.log.v1.json")
    assert doc["required"] == ["event", "ts"], "every line names its event and when it happened"


@pytest.mark.parametrize(
    "line",
    [
        {"ts": "2026-11-12T23:00:00+0000", "event": "result", "schema": "dk.log.v1"},
        {"ts": "2026-11-12T23:00:00Z", "event": "gate.result", "level": "warn", "service": "dkify"},
        {
            "ts": "2026-11-12T23:00:00.250Z",
            "event": "run.failed",
            "service": "dkos-runner",
            "run_id": "39d76684-ecbc-43e5-9ec2-3e9318cb7cbc",
            "org_id": "94f0f37c-837f-69d6-0da3-dce8c0b3d990",
            "trace_id": "0" * 32,
            "span_id": "0" * 16,
            "task": "T003",
            "attributes": {"exit": 1, "gate": "lint"},
        },
    ],
)
def test_a_well_formed_line_validates(line: dict) -> None:
    validator().validate(line)


@pytest.mark.parametrize(
    "line",
    [
        {"event": "result"},
        {"ts": "2026-11-12T23:00:00Z"},
        {"ts": "yesterday", "event": "result"},
        {"ts": "2026-11-12T23:00:00Z", "event": "Result"},
        {"ts": "2026-11-12T23:00:00Z", "event": "result", "level": "fatal"},
        {"ts": "2026-11-12T23:00:00Z", "event": "result", "run_id": "not-a-uuid"},
    ],
)
def test_a_malformed_line_is_refused(line: dict) -> None:
    assert not validator().is_valid(line), line


def test_dkifys_own_result_line_validates() -> None:
    """The producer that already claimed the id must satisfy it — that is issue #197's first acceptance line."""
    done = subprocess.run(
        [sys.executable, "-m", "dkify", "--json", "report", "log"],
        cwd=HUB,
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [json.loads(raw) for raw in done.stdout.splitlines() if raw.strip().startswith("{")]
    assert lines, done.stdout + done.stderr
    for line in lines:
        validator().validate(line)


def test_the_metric_catalogue_names_every_metric_and_its_labels() -> None:
    doc = json.loads(METRICS.read_text(encoding="utf-8"))
    assert doc["contract"] == "dk.metrics.v1"
    assert doc["join_key"] == "run_id", "a run id joins logs, traces and numbers"
    metrics = doc["metrics"]
    names = [m["name"] for m in metrics]
    assert len(names) == len(set(names)), "a metric name is defined once"

    for metric in metrics:
        name = metric["name"]
        assert NAME.match(name), name
        assert metric["type"] in TYPES, name
        assert metric["unit"] in UNITS, name
        assert metric["labels"], f"{name} names no labels"
        assert all(LABEL.match(label) for label in metric["labels"]), name
        assert len(set(metric["labels"])) == len(metric["labels"]), f"{name} repeats a label"
        if metric["type"] == "counter":
            assert name.endswith("_total"), f"{name}: a counter ends _total"
        if metric["type"] == "histogram":
            assert name.endswith(("_seconds", "_bytes")), f"{name}: a histogram says its unit in the name"
        # Cardinality: a run id is a join key (exemplar/trace), never a label.
        assert "run_id" not in metric["labels"], f"{name}: run_id must not be a label"
        assert not ({"run_id", "attempt", "intent", "user"} & set(metric["labels"])), f"{name}: high-cardinality label"
