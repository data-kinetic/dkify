"""`spans_from_run()` — root span + one `dk.gate` span per `Run.gates` (US-8).

The trace half of the telemetry core (FR-007, SC-005, SC-013):

  * `dk.gate` spans come from `Run.gates` (`GateResult`), never from transcript
    events — the fixture run here has no event log to consult ("run_start →
    run_end" only) and still yields every gate span (SC-005)
  * the vocabulary is exactly the core ledger's four events
    (`run_start | run_end | exception | timeout`); `tool_call` and `gate_end`
    are asserted absent from `docs/tech/telemetry.md` as well as from the span names
    (SC-013)
  * every attribute is whitelisted by `contracts/otlp-spans.md` — like the
    projection test, the fixture is a real `Run` record with a client path and
    a credential-shaped string planted in every field that must never surface
    (gate tails, `files_touched`, `worktree`, `error`, `session_token`)
  * determinism — the same record always renders the same trace (NFR-001),
    and the `Run` and dict forms agree

Tags: `[PRIVY]` `[NOLOG]` `[VERSN]`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dkify.ledger.schema import GateResult, Run, TokenUsage
from dkify.telemetry.spans import SpanRecord, spans_from_run

CLIENT_PATH = "/Users/nick/Code/acme-private/client/src/main.py"
CREDENTIAL = "sk-ant-mf3k9x2m-AbCdEf1234567890AbCdEf1234567890AbCdEf"


def _gate(name: str, command: str, exit_code: int, elapsed_ms: int) -> GateResult:
    """A real `GateResult` whose tails carry the secrets spans must never see."""
    return GateResult(
        name=name,
        command=command,
        exit_code=exit_code,
        elapsed_ms=elapsed_ms,
        stdout_tail=CLIENT_PATH,
        stderr_tail=CREDENTIAL,
    )


def _real_run(**overrides) -> Run:
    """A real ledger record with the secrets planted where spans must not see them."""
    started = datetime(2026, 9, 5, 10, 0, 0, tzinfo=UTC)
    base = {
        "run_id": "2026-09-05T10-00-00Z-dk-plan-abc123",
        "command": "dk-plan",
        "kind": "command",
        "parent_run_id": None,
        "agent": "goose",
        "model_alias": "impl-mid",
        "model_id": "claude-sonnet-4-5",
        "feature": "001-phase7-telemetry",
        "task_id": "T007",
        "started_at": started,
        "ended_at": started + timedelta(seconds=5),
        "outcome": "done",
        "tokens": TokenUsage(prompt=100, completion=200, thinking=50),
        "turns": 3,
        "cost_estimate_usd": 0.42,
        "cost_actual_usd": None,
        "cost_is_stale": False,
        "files_touched": [CLIENT_PATH, "/Users/nick/Code/acme-private/README.md"],
        "gates": [
            _gate("pytest", "pytest -x -q", 0, 1200),
            _gate("mypy", "mypy --strict src/", 0, 800),
            _gate("ruff", "ruff check .", 1, 300),
        ],
        "commit_sha": "c2d37db79438",
        "result_channel": "file",
        "result": {"ok": True, "outcome": "done", "summary": "reviewer said: ship it"},
        "worktree": CLIENT_PATH,
        "session_token": CREDENTIAL,
        "error": f"failed after touching {CLIENT_PATH} with {CREDENTIAL}",
    }
    base.update(overrides)
    return Run(**base)


# --- the core assertion (FR-007, SC-005) -----------------------------------


def test_run_start_only_transcript_still_yields_gate_spans():
    """A run whose transcript was only `run_start → run_end` still yields one
    `dk.gate` span per `Run.gates` entry.

    The record carries no event log at all, and `spans_from_run` reads no other
    source — so the trace is a function of `Run.gates`, exactly what FR-007
    pins. This is the guard against "root spans and nothing else, looks like it
    worked".
    """
    spans = spans_from_run(_real_run())
    assert [s.name for s in spans] == ["dk.run", "dk.gate", "dk.gate", "dk.gate"]
    assert spans[0].kind == "ROOT"
    assert all(s.kind == "SPAN" for s in spans[1:])
    assert [s.attributes["dk.gate.name"] for s in spans[1:]] == ["pytest", "mypy", "ruff"]


def test_run_without_gates_yields_only_the_root_span():
    spans = spans_from_run(_real_run(gates=[]))
    assert len(spans) == 1
    assert spans[0].name == "dk.run"
    assert spans[0].kind == "ROOT"


# --- vocabulary (SC-013) ----------------------------------------------------


def test_documented_vocabulary_matches_core_ledger():
    """`docs/tech/telemetry.md`'s mapping uses exactly the core ledger's four events
    and claims neither `tool_call` nor `gate_end`; span names never do either."""
    doc = (Path(__file__).resolve().parent.parent / "docs" / "tech" / "telemetry.md").read_text()
    for event in ("run_start", "run_end", "exception", "timeout"):
        assert event in doc
    assert "tool_call" not in doc
    assert "gate_end" not in doc

    names = {s.name for s in spans_from_run(_real_run())}
    assert names <= {"dk.run", "dk.gate"}
    assert "tool_call" not in names
    assert "gate_end" not in names


# --- the whitelist, from a real record ([PRIVY], [NOLOG]) --------------------


def test_no_path_no_tail_no_credential_in_any_span():
    """Neither the client path nor the credential appears ANYWHERE in the trace.

    The record is real constructor output with the secrets planted in the gate
    tails, `files_touched`, `worktree`, `session_token` and `error` — the whole
    serialized span document is searched, not just the attribute dict, so a
    future field added outside the whitelist fails here first.
    """
    for span in spans_from_run(_real_run()):
        text = json.dumps(span.to_dict(), sort_keys=True)
        assert CLIENT_PATH not in text
        assert CREDENTIAL not in text
        assert "/Users/nick" not in text
        assert "reviewer said" not in text


def test_gate_tails_are_not_attributes():
    gate = spans_from_run(_real_run())[1]
    assert set(gate.attributes) == {
        "dk.gate.name",
        "dk.gate.command",
        "dk.gate.exit_code",
        "dk.gate.passed",
        "dk.gate.elapsed_ms",
    }


def test_files_touched_is_a_count_never_paths():
    root = spans_from_run(_real_run())[0]
    assert root.attributes["dk.files_touched.count"] == 2
    assert "dk.files_touched" not in spans_from_run(_real_run())[1].attributes


def test_optional_attributes_are_omitted_not_nulled():
    """A missing optional never projects as a null — OTLP has no null value."""
    attrs = spans_from_run(
        _real_run(agent=None, model_alias=None, model_id=None, cost_actual_usd=None)
    )[0].attributes
    for key in ("dk.agent", "dk.model_alias", "dk.model_id", "dk.cost.actual_usd"):
        assert key not in attrs
    assert all(value is not None for value in attrs.values())


def test_remote_hash_rides_only_as_the_hash():
    """The git remote appears only as `dk.repo.remote_hash` — and only when the
    exporter has computed one; the raw URL is never an input to this module."""
    remote = "sha256:9b7c3e1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d"
    root = spans_from_run(_real_run(), remote_hash=remote)[0]
    assert root.attributes["dk.repo.remote_hash"] == remote
    assert "dk.repo.remote_hash" not in spans_from_run(_real_run())[0].attributes


# --- shape ------------------------------------------------------------------


def test_root_span_shape_and_attribute_surface():
    root = spans_from_run(_real_run())[0]
    assert root.name == "dk.run"
    assert root.kind == "ROOT"
    assert root.status == "ok"
    assert root.start_time == "2026-09-05T10:00:00+00:00"
    assert root.end_time == "2026-09-05T10:00:05+00:00"
    assert root.attributes == {
        "dk.run_id": "2026-09-05T10-00-00Z-dk-plan-abc123",
        "dk.command": "dk-plan",
        "dk.kind": "command",
        "dk.outcome": "done",
        "dk.agent": "goose",
        "dk.model_alias": "impl-mid",
        "dk.model_id": "claude-sonnet-4-5",
        "dk.feature": "001-phase7-telemetry",
        "dk.task_id": "T007",
        "dk.result_channel": "file",
        "gen_ai.usage.input_tokens": 100,
        # completion 200 + thinking 50: OTel's output_tokens includes reasoning.
        "gen_ai.usage.output_tokens": 250,
        "dk.cost.estimate_usd": 0.42,
        "dk.cost.stale": False,
        "dk.files_touched.count": 2,
        "dk.turns": 3,
    }


@pytest.mark.parametrize(
    ("tokens", "expected"),
    [
        (TokenUsage(prompt=10, completion=7, thinking=118), 125),  # a real Claude split
        (TokenUsage(prompt=10, completion=25, thinking=0), 25),
        (TokenUsage(prompt=10, completion=125, thinking=None), 125),  # split unknown
        (TokenUsage(prompt=10, completion=None, thinking=118), None),
    ],
)
def test_output_tokens_count_thinking_as_output(tokens, expected):
    """`gen_ai.usage.output_tokens` is every output token, reasoning included (OTel
    GenAI conventions). The ledger keeps thinking in its own bucket, so the span
    adds it back. A Claude run reports the `output_tokens` Anthropic billed, not the
    visible remainder (DKOSPLAT-86)."""
    attrs = spans_from_run(_real_run(tokens=tokens))[0].attributes
    assert attrs.get("gen_ai.usage.output_tokens") == expected
    assert attrs["gen_ai.usage.input_tokens"] == 10


def test_gate_span_shape_and_verdicts():
    spans = spans_from_run(_real_run())
    passed = spans[1]
    assert passed.name == "dk.gate"
    assert passed.kind == "SPAN"
    assert passed.status == "ok"
    assert passed.attributes == {
        "dk.gate.name": "pytest",
        "dk.gate.command": "pytest -x -q",
        "dk.gate.exit_code": 0,
        "dk.gate.passed": True,
        "dk.gate.elapsed_ms": 1200,
    }
    failed = spans[3]
    assert failed.status == "error"
    assert failed.attributes["dk.gate.passed"] is False
    assert failed.attributes["dk.gate.exit_code"] == 1


def test_gate_times_derive_from_elapsed_ms():
    gate = spans_from_run(_real_run())[1]
    assert gate.start_time == "2026-09-05T10:00:00+00:00"
    assert gate.end_time == "2026-09-05T10:00:01.200000+00:00"


def test_missing_times_stay_absent():
    spans = spans_from_run(_real_run(started_at=None, ended_at=None))
    assert spans[0].start_time is None
    assert spans[0].end_time is None
    assert all(g.start_time is None and g.end_time is None for g in spans[1:])


def test_status_derives_from_the_outcome():
    """The root verdict uses the same rule as the projection: only `done` is ok."""
    assert spans_from_run(_real_run(outcome="done"))[0].status == "ok"
    for outcome in ("blocked", "gate_failed", "timeout", "no_result", "cancelled"):
        assert spans_from_run(_real_run(outcome=outcome))[0].status == "error"


# --- determinism and input forms (NFR-001) ----------------------------------


def test_deterministic_same_run_same_trace():
    run = _real_run()
    assert spans_from_run(run) == spans_from_run(run)
    assert spans_from_run(run) == spans_from_run(run.to_dict())


def test_run_and_dict_forms_agree():
    run = _real_run()
    assert spans_from_run(run) == spans_from_run(run.to_dict())


def test_trace_and_span_ids_are_deterministic_digests():
    a = spans_from_run(_real_run())
    b = spans_from_run(_real_run())
    assert a[0].trace_id == b[0].trace_id
    assert a[0].span_id == b[0].span_id
    # 128-bit trace id / 64-bit span id, in hex
    assert len(a[0].trace_id) == 32
    assert len(a[0].span_id) == 16
    # a different run derives a different trace
    other = spans_from_run(_real_run(run_id="2026-09-05T11-00-00Z-dk-plan-def456"))
    assert other[0].trace_id != a[0].trace_id
    # every span id is unique within the trace
    ids = [s.span_id for s in a]
    assert len(set(ids)) == len(ids)


def test_gate_spans_share_the_root_trace():
    spans = spans_from_run(_real_run())
    assert len({s.trace_id for s in spans}) == 1


def test_span_record_is_a_dataclass_document():
    """The derived record is a value: frozen, comparable, serializable."""
    span = spans_from_run(_real_run())[0]
    assert isinstance(span, SpanRecord)
    assert span.to_dict()["name"] == "dk.run"
    assert json.dumps(span.to_dict(), sort_keys=True)  # JSON-serializable

# --- context accounting (017 FR-007) ---------------------------------------


def test_input_tokens_are_cache_inclusive():
    """`gen_ai.usage.input_tokens` means every input token (OTel GenAI conventions);
    the ledger's `prompt` is only the uncached bucket, so both cache buckets are added
    back and also ride on their own attributes."""
    tokens = TokenUsage(prompt=6, completion=7, thinking=0, cache_read=14160, cache_write=7168)
    attrs = spans_from_run(_real_run(tokens=tokens))[0].attributes
    assert attrs["gen_ai.usage.input_tokens"] == 6 + 14160 + 7168
    assert attrs["gen_ai.usage.cache_read.input_tokens"] == 14160
    assert attrs["gen_ai.usage.cache_creation.input_tokens"] == 7168


def test_absent_cache_counts_are_omitted():
    """An adapter that cannot see the cache leaves both buckets `None`: the cache
    attributes are omitted, and input tokens fall back to the uncached count."""
    attrs = spans_from_run(_real_run())[0].attributes
    assert "gen_ai.usage.cache_read.input_tokens" not in attrs
    assert "gen_ai.usage.cache_creation.input_tokens" not in attrs
    assert attrs["gen_ai.usage.input_tokens"] == 100


def test_unknown_prompt_omits_input_tokens_even_with_cache_counts():
    tokens = TokenUsage(prompt=None, completion=1, cache_read=50, cache_write=0)
    attrs = spans_from_run(_real_run(tokens=tokens))[0].attributes
    assert "gen_ai.usage.input_tokens" not in attrs
    assert attrs["gen_ai.usage.cache_read.input_tokens"] == 50
    assert attrs["gen_ai.usage.cache_creation.input_tokens"] == 0


@pytest.mark.parametrize(
    ("compactions", "expected"),
    [
        (None, None),  # not observable: omitted, never a fabricated 0
        ([], 0),  # observed none
        (
            [
                {"at": "2026-09-05T10:00:01+00:00", "trigger": "auto",
                 "tokens_before": 9000, "tokens_after": 1200, "rereads_after": 2},
                {"at": "2026-09-05T10:00:03+00:00", "trigger": "manual",
                 "tokens_before": None, "tokens_after": None, "rereads_after": None},
            ],
            2,
        ),
    ],
)
def test_compactions_count(compactions, expected):
    attrs = spans_from_run(_real_run(compactions=compactions))[0].attributes
    assert attrs.get("dk.compactions.count") == expected


def test_extensions_ride_as_one_sorted_scalar():
    extensions = [
        {"name": "zeta", "version": "2.0", "patch_sha": "abc1234"},
        {"name": "context-mode", "version": "1.0.169", "patch_sha": None},
    ]
    attrs = spans_from_run(_real_run(extensions=extensions))[0].attributes
    assert attrs["dk.extensions"] == "context-mode@1.0.169,zeta@2.0+abc1234"
    assert "dk.extensions" not in spans_from_run(_real_run())[0].attributes


def test_context_attributes_agree_across_run_and_dict_forms():
    run = _real_run(
        tokens=TokenUsage(prompt=6, completion=7, cache_read=10, cache_write=20),
        compactions=[],
        extensions=[{"name": "context-mode", "version": "1.0.169", "patch_sha": None}],
    )
    assert spans_from_run(run) == spans_from_run(json.loads(json.dumps(run.to_dict())))
