"""`dkify intent check` through the CLI, on the repo's own intents.

The calibration is the point: 001 is 7,553 body words against an appetite outside the closed set and must be refused
with that stated; 002, 003 and 004 must pass. Those verdicts are the gate's acceptance criteria (SC-001).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HUB = Path(__file__).resolve().parents[5]
INTENTS = HUB / ".dk" / "intents"
needs_intents = pytest.mark.skipif(not INTENTS.is_dir(), reason="the repo's intents live in the hub, not an install")


def run(*argv: str) -> tuple[int, str, str]:
    done = subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=HUB, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "DKIFY_HOME": str(HUB / ".dk" / "runs" / "test-home")})
    return done.returncode, done.stdout, done.stderr


@needs_intents
def test_the_over_sized_intent_is_refused_with_the_overrun_named():
    code, out, err = run("intent", "check", str(INTENTS / "001-governed-coding-delivery-monorepo.md"))
    assert code == 1, out + err
    assert "intent.appetite" in out
    assert "7,553" in out and "3,000" in out, "the refusal names both the measured count and the largest budget"
    assert "fix" in out or "—" in out, "and the fix it wants"


@needs_intents
@pytest.mark.parametrize("name", ["002-platform-baseline", "003-dkify-320-clean-break", "004-dkify-intent"])
def test_the_intents_inside_their_appetite_pass(name):
    code, out, err = run("intent", "check", str(INTENTS / f"{name}.md"))
    assert code == 0, out + err
    assert "pass" in out


@needs_intents
def test_the_json_result_carries_what_the_gate_decided():
    code, out, _ = run("--json", "intent", "check", "004")
    assert code == 0
    event = json.loads(out.strip().splitlines()[-1])
    assert event["event"] == "result"
    assert event["intent"] == "004-dkify-intent" and event["violation"] is None
    assert event["words"] > 0 and event["workstreams"] >= 1


def highest_live() -> str:
    """The highest intent `resolve` would pick: the number rule skips files marked superseded."""
    best = ""
    for path in INTENTS.glob("[0-9][0-9][0-9]-*.md"):
        text = path.read_text(encoding="utf-8")
        head = text.split("\n---", 1)[0] if text.startswith("---") else ""
        if 'status: "superseded"' not in head:
            best = max(best, path.name)
    return best.removesuffix(".md")


@needs_intents
def test_with_no_target_the_highest_intent_is_checked():
    expected = highest_live()
    assert expected, "the hub holds no live intent to check"
    code, out, err = run("--json", "intent", "check")
    assert code in (0, 1), out + err
    result = next(json.loads(line) for line in out.splitlines() if line.startswith("{"))
    assert result.get("intent") == expected, f"no target must check {expected}: {result}"


@needs_intents
def test_a_target_that_is_neither_a_file_nor_a_number_exits_two():
    code, out, _ = run("intent", "check", "no-such-intent")
    assert code == 2 and "neither a file nor an intent number" in out
