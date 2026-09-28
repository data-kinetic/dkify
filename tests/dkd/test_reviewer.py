"""T048 — reviewer JSON parse on both paths + family check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkd.registry import ModelAlias
from dkd.telemetry.schema import ReviewerVerdict
from dkd.verify.reviewer import ReviewerError, _parse_json_fallback, review
from tests.dkd._mock_openai import MockClient


def _openai_model() -> ModelAlias:
    return ModelAlias(
        alias="rev-openai",
        provider="openai",
        id="gpt-x",
        thinking=False,
        ctx=8192,
        tags=("review", "judge", "family:openai"),
    )


def _nvidia_model() -> ModelAlias:
    return ModelAlias(
        alias="rev-nvidia",
        provider="nvidia",
        id="z-ai/glm-x",
        thinking=True,
        ctx=8192,
        tags=("review", "judge", "family:glm"),
    )


def test_parse_fenced_json() -> None:
    text = "stuff\n```json\n{\"score\":4,\"approved\":true,\"blockers\":[],\"nits\":[]}\n```\nmore"
    d = _parse_json_fallback(text)
    assert d["score"] == 4 and d["approved"] is True


def test_parse_xml_json() -> None:
    text = "<json>{\"score\":3,\"approved\":true,\"blockers\":[],\"nits\":[]}</json>"
    d = _parse_json_fallback(text)
    assert d["approved"] is True


def test_parse_no_json_raises() -> None:
    with pytest.raises(ReviewerError):
        _parse_json_fallback("definitely not JSON")


def test_openai_path_uses_structured_outputs() -> None:
    client = MockClient([])
    payload = json.dumps({"score": 4, "approved": True, "blockers": [], "nits": ["minor"]})
    client.queue_non_stream(payload)
    verdict = review(client, reviewer_model=_openai_model(), prompt="check this")
    assert isinstance(verdict, ReviewerVerdict)
    assert verdict.approved
    assert verdict.score == 4
    # response_format=json_schema must have been passed.
    call = client.completions_obj.calls[0]
    assert "response_format" in call


def test_nvidia_path_uses_xml_fallback() -> None:
    client = MockClient([])
    body = (
        "Looks good.\n"
        "<json>{\"score\":5,\"approved\":true,\"blockers\":[],\"nits\":[]}</json>\n"
    )
    client.queue_non_stream(body)
    verdict = review(client, reviewer_model=_nvidia_model(), prompt="check this")
    assert verdict.approved
    assert verdict.score == 5
    call = client.completions_obj.calls[0]
    assert "response_format" not in call


def test_reviewer_invariant_blockers_with_approved_rejects() -> None:
    with pytest.raises(ValueError, match="approved=True"):
        ReviewerVerdict(
            model="x", score=4, approved=True, blockers=["something broken"]
        )


# --- 003 additions: transcript summary visibility ---


def test_reviewer_prompt_includes_transcript() -> None:
    """T354 — when transcript_summary is non-empty, the prompt MUST contain
    a '## Execution transcript' section with that text."""
    from dkd.agent.prompts import reviewer_prompt
    from dkd.tasks import Task

    task = Task(
        task_id="T999",
        feature="x",
        kind="code",
        phase_label="Phase 1 — Smoke",
        parallelizable=False,
        description="Append a line to HELLO.md",
    )
    transcript = "- run_bash({\"cmd\":\"cat HELLO.md\"}) -> EXIT 0\\nhello dkd\\n"
    out = reviewer_prompt(
        task,
        diff="diff --git a/HELLO.md ...",
        gate_summary="ruff exit=0",
        transcript_summary=transcript,
    )
    assert "## Execution transcript" in out
    assert "cat HELLO.md" in out


def test_reviewer_prompt_omits_section_when_no_transcript() -> None:
    """FR-018 — empty/None transcript_summary => no section header."""
    from dkd.agent.prompts import reviewer_prompt
    from dkd.tasks import Task

    task = Task(
        task_id="T1",
        feature="x",
        kind="code",
        phase_label="Phase 1 — Smoke",
        parallelizable=False,
        description="Trivial",
    )
    out = reviewer_prompt(
        task, diff="", gate_summary="", transcript_summary=None,
    )
    assert "## Execution transcript" not in out


def test_transcript_summary_redacts_secrets(tmp_path: Path) -> None:
    """T355 — known secret shapes are redacted before reviewer sees them."""
    from dkd.telemetry.transcript_summary import build_summary

    transcript_path = tmp_path / "rid.transcript.jsonl"
    transcript_path.write_text(
        '{"ts":"2026-05-01T00:00:00Z","type":"tool_call",'
        '"data":{"name":"run_bash","arguments":"{}",'
        '"result":"key=nvapi-deadbeef0123456789ABCD passed in"}}\n',
        encoding="utf-8",
    )
    summary = build_summary(transcript_path)
    assert "nvapi-deadbeef" not in summary.text
    assert "REDACTED" in summary.text


def test_transcript_summary_truncates_when_over_max_calls(tmp_path: Path) -> None:
    """T356 — last-N selection + (showing last N of M) prefix."""
    from dkd.telemetry.transcript_summary import build_summary

    p = tmp_path / "r.transcript.jsonl"
    lines = []
    for i in range(50):
        lines.append(
            '{"ts":"2026-05-01T00:00:00Z","type":"tool_call",'
            f'"data":{{"name":"read_file","arguments":"{{\\"path\\":\\"f{i}.txt\\"}}",'
            f'"result":"ok {i}"}}}}'
        )
    p.write_text("\n".join(lines), encoding="utf-8")
    s = build_summary(p, max_calls=30)
    assert s.total_calls == 50
    assert s.included_calls == 30
    assert "(showing last 30 of 50 tool calls; older calls dropped)" in s.text
    # Recent calls preserved (the last one is i=49)
    assert "f49.txt" in s.text
    # Earlier calls dropped (i=0)
    assert "f0.txt" not in s.text


def test_transcript_summary_empty_when_no_tool_calls(tmp_path: Path) -> None:
    from dkd.telemetry.transcript_summary import build_summary

    p = tmp_path / "r.transcript.jsonl"
    p.write_text(
        '{"ts":"2026-05-01T00:00:00Z","type":"run_start","data":{}}\n'
        '{"ts":"2026-05-01T00:00:01Z","type":"loop_termination","data":{}}\n',
        encoding="utf-8",
    )
    s = build_summary(p)
    assert s.text == ""
    assert s.total_calls == 0


def test_transcript_summary_missing_file(tmp_path: Path) -> None:
    from dkd.telemetry.transcript_summary import build_summary

    s = build_summary(tmp_path / "does-not-exist.jsonl")
    assert s.text == ""
    assert s.total_calls == 0


def test_transcript_summary_per_call_truncation(tmp_path: Path) -> None:
    """When 30 calls still exceed budget, individual results truncate."""
    from dkd.telemetry.transcript_summary import build_summary

    p = tmp_path / "r.transcript.jsonl"
    long_result = "X" * 1000
    lines = []
    for i in range(30):
        lines.append(
            '{"ts":"2026-05-01T00:00:00Z","type":"tool_call",'
            f'"data":{{"name":"read_file","arguments":"{{}}",'
            f'"result":"{long_result}"}}}}'
        )
    p.write_text("\n".join(lines), encoding="utf-8")
    s = build_summary(p, max_calls=30, byte_budget=2048)
    # All 30 calls represented (none dropped)
    assert s.included_calls == 30
    # But many were truncated to fit
    assert s.truncated_count > 0
    assert "…" in s.text
