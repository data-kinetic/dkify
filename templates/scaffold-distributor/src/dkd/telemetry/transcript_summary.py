"""Build a condensed transcript summary from a run's transcript.jsonl.

The summary is fed to the reviewer alongside the diff so the reviewer can
verify operational acceptance criteria (e.g., `cat HELLO.md` confirmation,
sentinel emission) instead of rejecting work for missing evidence.

Per FR-016, the summary MUST run through `redact()` before leaving the
dispatcher — the same `[NOLOG]` redaction used by the recorder.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkd.telemetry.recorder import redact_text as redact


@dataclass(frozen=True)
class TranscriptSummary:
    text: str
    total_calls: int  # M
    included_calls: int  # N <= 30
    truncated_count: int  # individual results clipped to fit budget


# Defaults per FR-015. Tunable; 004 may add config knobs.
DEFAULT_MAX_CALLS = 30
DEFAULT_BYTE_BUDGET = 2048


def build_summary(
    transcript_path: Path,
    *,
    max_calls: int = DEFAULT_MAX_CALLS,
    byte_budget: int = DEFAULT_BYTE_BUDGET,
) -> TranscriptSummary:
    """Read transcript.jsonl, keep last `max_calls` tool calls, fit `byte_budget`.

    Returns an empty-text summary if the transcript is missing or contains no
    tool_call events.
    """
    if not transcript_path.is_file():
        return TranscriptSummary(text="", total_calls=0, included_calls=0, truncated_count=0)

    tool_events: list[dict[str, Any]] = []
    try:
        for line in transcript_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line:
                continue
            try:
                evt = json.loads(line)
            except json.JSONDecodeError:
                continue
            if evt.get("type") in {"tool_call", "tool_error"}:
                tool_events.append(evt)
    except OSError:
        return TranscriptSummary(text="", total_calls=0, included_calls=0, truncated_count=0)

    total = len(tool_events)
    if total == 0:
        return TranscriptSummary(text="", total_calls=0, included_calls=0, truncated_count=0)

    # Keep last `max_calls`, in chronological order.
    selected = tool_events[-max_calls:]
    included = len(selected)

    # First-line preface only when truncated.
    header_lines: list[str] = []
    if included < total:
        header_lines.append(f"(showing last {included} of {total} tool calls; older calls dropped)")

    # Compute per-call result budget. Subtract header + name+args overhead.
    header_bytes = sum(len(line) + 1 for line in header_lines)
    # Estimate fixed per-call name+args overhead from the actual selected events.
    call_metadata_bytes: list[tuple[str, str, str]] = []  # (name, args, result)
    for evt in selected:
        data = evt.get("data") or {}
        name = str(data.get("name", "?"))
        args_raw = str(data.get("arguments", ""))
        result_raw = str(data.get("result", ""))
        call_metadata_bytes.append((name, args_raw, result_raw))

    fixed_overhead_per_call = sum(
        # The format is "<name>: args=<args> result=<result>" — use a tighter form
        # to keep budget for actual content. Each line has ~20 chars of fixed text.
        len(name) + len(args) + 32
        for name, args, _ in call_metadata_bytes
    )
    available_for_results = byte_budget - header_bytes - fixed_overhead_per_call
    per_result_budget = max(40, available_for_results // included) if included else 0

    body_lines: list[str] = []
    truncated = 0
    for name, args, result in call_metadata_bytes:
        truncated_result = result
        if len(truncated_result) > per_result_budget:
            truncated_result = truncated_result[:per_result_budget].rstrip() + "…"
            truncated += 1
        body_lines.append(f"- {name}({args}) -> {truncated_result}")

    text = "\n".join(header_lines + body_lines)
    text = redact(text)  # FR-016 — [NOLOG] before leaving the dispatcher.
    return TranscriptSummary(
        text=text,
        total_calls=total,
        included_calls=included,
        truncated_count=truncated,
    )
