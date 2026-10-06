"""`spans_from_run()` — one root `dk.run` span, one `dk.gate` span per gate.

The trace a telemetry sink receives for one run is a pure, deterministic,
network-free function of the run's ledger record (`contracts/otlp-spans.md`,
US-8): a root `dk.run` span derived from the `Run` record itself, plus one
`dk.gate` span per `Run.gates` entry — **never** from transcript events
(FR-007). The ledger record carries no transcript, and this module reads no
other source, so a run whose transcript was only `run_start → run_end` still
yields every gate span (SC-005).

The vocabulary is exactly what the core ledger emits
(`run_start | run_end | exception | timeout`); `tool_call` and `gate_end` do
not exist here, in the doc, or in the tests (SC-013).

Privacy invariants (`[PRIVY]`, `[NOLOG]`):

  * every attribute is whitelisted by `contracts/otlp-spans.md` — the gate
    tail, the `result` dict, reviewer text, transcripts, diffs, paths and
    credentials are absent **by construction**, because only the named fields
    are read; nothing is copied through
  * paths never leave: `files_touched` appears only as `dk.files_touched.count`
  * the git remote appears only as `dk.repo.remote_hash`, passed in from the
    outbox meta sidecar (`remote.py` computes it once at export; this module
    never sees or derives the raw URL)

Trace and span ids are deterministic digests of the run id (NFR-001): the same
record always renders the same trace, so `audit` can re-render exactly what a
sink received.

Tags: `[PRIVY]` `[NOLOG]` `[VERSN]`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from dkify.ledger.schema import Run, output_tokens, wire_outcome

#: The one true verdict — the same rule project.py's `scrub_run` derives `ok`
#: from: only `done` means the run succeeded, so the root span's status tests
#: the outcome identically.
_OK_OUTCOMES = frozenset({"done"})

SpanKind = Literal["ROOT", "SPAN"]
SpanStatus = Literal["ok", "error"]

#: An OTLP AnyValue-compatible scalar — every attribute value is one of these,
#: never a null (OTLP has no null value to put there) and never a container.
AttrValue = str | int | float | bool


@dataclass(frozen=True)
class SpanRecord:
    """One projected OTLP span.

    Derived, never persisted: the sender keeps no second copy to go stale. The
    field surface is exactly `data-model.md`'s SpanRecord table — adding a
    field here changes the contract, so it belongs in the same review as the
    contract itself.
    """

    name: str
    kind: SpanKind
    trace_id: str
    span_id: str
    start_time: str | None
    end_time: str | None
    status: SpanStatus
    attributes: dict[str, AttrValue]

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "kind": self.kind,
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "status": self.status,
            "attributes": dict(self.attributes),
        }


def _trace_id(run_id: str) -> str:
    """128-bit trace id as 32 hex chars — a deterministic digest of the run id."""
    return hashlib.sha256(f"trace:{run_id}".encode()).hexdigest()[:32]


def _span_id(run_id: str, slot: str) -> str:
    """64-bit span id as 16 hex chars — unique within the trace by slot."""
    return hashlib.sha256(f"span:{run_id}:{slot}".encode()).hexdigest()[:16]


def _parse_dt(value: Any) -> datetime | None:
    """A record's timestamp in either form (`datetime` or the ISO string a
    loaded record deserializes to) — never a fabricated time."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _put(attrs: dict[str, AttrValue], key: str, value: object) -> None:
    """Add `value` under `key` only when it is a scalar.

    Optional ledger fields project as **absent**. OTLP attributes cannot hold a
    null, so a missing `agent` or `cost_actual_usd` simply has no key — the
    attribute surface is whitelisted by what is read, and the same record
    always renders the same surface (NFR-001).
    """
    if value is None:
        return
    if isinstance(value, (str, int, float, bool)):
        attrs[key] = value


def _input_tokens(tokens: Mapping[str, Any]) -> int | None:
    """Every input token, cached included: OTel's `gen_ai.usage.input_tokens`. The
    ledger's `prompt` is the uncached bucket, so the span adds both cache buckets
    back — `TokenUsage.context_size`'s rule, `None` when `prompt` is unknown (FR-007)."""
    prompt = tokens.get("prompt")
    if prompt is None:
        return None
    return prompt + (tokens.get("cache_read") or 0) + (tokens.get("cache_write") or 0)


def _extensions(stamps: Any) -> str | None:
    """`Run.extensions` as one scalar: sorted `name@version[+patch_sha]`, comma-joined.

    OTLP attributes here are scalars, so the cohort stamp rides as a string; `None`
    (omitted) when no extension was loaded. Only the three whitelisted stamp fields
    are read."""
    if not stamps:
        return None
    labels = []
    for stamp in stamps:
        label = f"{stamp.get('name')}@{stamp.get('version')}"
        if stamp.get("patch_sha"):
            label += f"+{stamp['patch_sha']}"
        labels.append(label)
    return ",".join(sorted(labels))


def _root_attributes(
    data: dict[str, Any], remote_hash: str | None
) -> dict[str, AttrValue]:
    """The root span's whitelisted attributes, in contract-table order.

    `dk.repo.remote_hash` is the only repository identifier, and it is never
    derived here — the exporter computed it once and passes the hash in.
    """
    tokens = data.get("tokens") or {}
    attrs: dict[str, AttrValue] = {}
    _put(attrs, "dk.run_id", data.get("run_id"))
    _put(attrs, "dk.command", data.get("command"))
    _put(attrs, "dk.kind", data.get("kind"))
    _put(attrs, "dk.outcome", wire_outcome(data.get("outcome")))
    _put(attrs, "dk.agent", data.get("agent"))
    _put(attrs, "dk.model_alias", data.get("model_alias"))
    _put(attrs, "dk.model_id", data.get("model_id"))
    _put(attrs, "dk.feature", data.get("feature"))
    _put(attrs, "dk.task_id", data.get("task_id"))
    _put(attrs, "dk.result_channel", data.get("result_channel"))
    if remote_hash is not None:
        attrs["dk.repo.remote_hash"] = remote_hash
    _put(attrs, "gen_ai.usage.input_tokens", _input_tokens(tokens))
    _put(attrs, "gen_ai.usage.output_tokens", output_tokens(tokens))
    _put(attrs, "gen_ai.usage.cache_read.input_tokens", tokens.get("cache_read"))
    _put(attrs, "gen_ai.usage.cache_creation.input_tokens", tokens.get("cache_write"))
    _put(attrs, "dk.cost.estimate_usd", data.get("cost_estimate_usd"))
    _put(attrs, "dk.cost.actual_usd", data.get("cost_actual_usd"))
    _put(attrs, "dk.cost.stale", data.get("cost_is_stale"))
    attrs["dk.files_touched.count"] = data.get("files_touched_count", len(data.get("files_touched") or []))
    _put(attrs, "dk.turns", data.get("turns"))
    compactions = data.get("compactions")
    if isinstance(compactions, list):
        attrs["dk.compactions.count"] = len(compactions)
    _put(attrs, "dk.extensions", _extensions(data.get("extensions")))
    return attrs


def _gate_span(
    data: dict[str, Any],
    run_id: str,
    trace_id: str,
    index: int,
    gate: Mapping[str, Any],
) -> SpanRecord:
    """One `dk.gate` span from one `GateResult` — identity and verdict only.

    The gate's `elapsed_ms` is the only timing data a `GateResult` carries, so
    the span's window is the run's start plus that elapsed duration; there is
    no richer placement to invent.
    """
    exit_code = int(gate.get("exit_code", 0))
    elapsed_ms = int(gate.get("elapsed_ms", 0))
    start = _parse_dt(data.get("started_at"))
    end = start + timedelta(milliseconds=elapsed_ms) if start is not None else None
    return SpanRecord(
        name="dk.gate",
        kind="SPAN",
        trace_id=trace_id,
        span_id=_span_id(run_id, f"dk.gate:{index}"),
        start_time=_iso(start),
        end_time=_iso(end),
        status="ok" if exit_code == 0 else "error",
        attributes={
            "dk.gate.name": str(gate.get("name", "")),
            "dk.gate.command": str(gate.get("command", "")),
            "dk.gate.exit_code": exit_code,
            "dk.gate.passed": exit_code == 0,
            "dk.gate.elapsed_ms": elapsed_ms,
        },
    )


def spans_from_run(
    run: Run | Mapping[str, Any],
    *,
    remote_hash: str | None = None,
) -> list[SpanRecord]:
    """Derive one run's trace: a root `dk.run` span plus one `dk.gate` span per
    `Run.gates` entry.

    Pure and deterministic (NFR-001): the same record always renders the same
    spans, in the same order — root first, then gates in `Run.gates` order.
    Input is either a `Run` or the dict a record deserializes to, mirroring
    `scrub_run`, so the flush path can derive spans from a loaded record.

    `remote_hash` is optional because computing it needs git (T005); the
    exporter passes the outbox sidecar's value when it has one.
    """
    data = run.to_dict() if isinstance(run, Run) else dict(run)
    run_id = data.get("run_id") or ""
    trace_id = _trace_id(run_id)
    started = _parse_dt(data.get("started_at"))
    ended = _parse_dt(data.get("ended_at"))
    outcome = wire_outcome(data.get("outcome"))

    root = SpanRecord(
        name="dk.run",
        kind="ROOT",
        trace_id=trace_id,
        span_id=_span_id(run_id, "dk.run"),
        start_time=_iso(started),
        end_time=_iso(ended),
        status="ok" if outcome in _OK_OUTCOMES else "error",
        attributes=_root_attributes(data, remote_hash),
    )

    gates = [
        _gate_span(data, run_id, trace_id, index, gate)
        for index, gate in enumerate(data.get("gates") or [])
    ]
    return [root, *gates]
