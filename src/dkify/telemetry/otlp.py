"""OTLP/HTTP JSON ExportTraceServiceRequest encoding; no private span wire format."""
from __future__ import annotations
from datetime import UTC, datetime
from dkify.telemetry.spans import SpanRecord


def _value(value: object) -> dict:
    if isinstance(value, bool):
        return {"boolValue": value}
    if isinstance(value, int):
        return {"intValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    return {"stringValue": str(value)}


def _nanos(value: str | None) -> str:
    if value is None:
        raise ValueError("OTLP requires observed start and end timestamps")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("OTLP timestamp requires a timezone")
    elapsed = dt - datetime(1970, 1, 1, tzinfo=UTC)
    return str((elapsed.days * 86400 + elapsed.seconds) * 1_000_000_000 + elapsed.microseconds * 1000)


def encode(spans: list[SpanRecord]) -> dict:
    root_id = spans[0].span_id if spans else ""
    encoded = []
    for span in spans:
        row = {"traceId": span.trace_id, "spanId": span.span_id, "name": span.name,
               "kind": 1, "startTimeUnixNano": _nanos(span.start_time),
               "endTimeUnixNano": _nanos(span.end_time),
               "attributes": [{"key": key, "value": _value(value)} for key, value in span.attributes.items()],
               "status": {"code": 1 if span.status == "ok" else 2}}
        if span.kind != "ROOT":
            row["parentSpanId"] = root_id
        encoded.append(row)
    return {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "dkify"}}]},
                              "scopeSpans": [{"scope": {"name": "dkify"}, "spans": encoded}]}]}
