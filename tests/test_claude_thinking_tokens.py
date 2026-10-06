"""Claude's thinking tokens reach the ledger without being counted twice (DKOSPLAT-86).

Anthropic's `usage.output_tokens` already INCLUDES the thinking tokens it reports at
`usage.output_tokens_details.thinking_tokens`. The ledger's `TokenUsage` buckets are
disjoint (`completion` excludes `thinking`, the rule dkd's `_usage_from` applies to
OpenAI-compatible usage), so the split is `completion = output - thinking`. Then
`TokenUsage.total` is prompt + billed output, not prompt + output + thinking again.

The two envelopes under `tests/fixtures/claude-envelopes/` are real `claude 2.1.289`
stdout (`-p … --model haiku --output-format json`), one with thinking on and one with it
off, kept byte for byte.

Tags: `[NOLOG]`.
"""

from __future__ import annotations

import json
import stat
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.cli import app
from dkify.ledger import Ledger
from dkify.ledger.schema import TokenUsage
from dkify.runtime.invoke import run_headless

FIXTURES = Path(__file__).parent / "fixtures" / "claude-envelopes"
THINKING = FIXTURES / "haiku-thinking.json"
THINKING_OFF = FIXTURES / "haiku-thinking-off.json"


def _parse(stdout: str, returncode: int = 0):
    return INTEGRATIONS["claude"]().parse_envelope(stdout, "", returncode)


def _without_details(path: Path) -> str:
    """The same real envelope as an older CLI wrote it: no thinking split anywhere."""
    data = json.loads(path.read_text())
    del data["usage"]["output_tokens_details"]
    for entry in data["modelUsage"].values():
        del entry["thinkingTokens"]
    return json.dumps(data)


def _with_thinking(value, source: str) -> str:
    """The thinking envelope with one thinking count replaced, read from `source`.

    Both sources go through the one disjoint rule; `usage` is reached by dropping
    `modelUsage`, which otherwise wins (FR-002).
    """
    data = json.loads(THINKING.read_text())
    if source == "usage":
        del data["modelUsage"]
        data["usage"]["output_tokens_details"] = {"thinking_tokens": value}
    else:
        for entry in data["modelUsage"].values():
            entry["thinkingTokens"] = value
    return json.dumps(data)


# ---------- the parser, on real envelopes ----------

def test_thinking_is_split_out_of_output_tokens():
    raw = json.loads(THINKING.read_text())["usage"]
    assert (raw["output_tokens"], raw["output_tokens_details"]["thinking_tokens"]) == (125, 118)

    envelope = _parse(THINKING.read_text())

    assert envelope.prompt_tokens == 10
    assert envelope.thinking_tokens == 118
    assert envelope.completion_tokens == 7
    assert envelope.completion_tokens + envelope.thinking_tokens == raw["output_tokens"]


def test_thinking_off_records_zero_not_unknown():
    envelope = _parse(THINKING_OFF.read_text())

    assert envelope.prompt_tokens == 3
    assert envelope.thinking_tokens == 0
    assert envelope.completion_tokens == 25


def test_an_envelope_without_details_keeps_output_whole():
    """Older CLIs report no split. Thinking is then unknown, not zero, and `completion` stays
    the whole `output_tokens` it has always been."""
    envelope = _parse(_without_details(THINKING))

    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == 125


@pytest.mark.parametrize("source", ["modelUsage", "usage"])
@pytest.mark.parametrize("value", [126, -1, True, "118", 1.5, None],
                         ids=["over-output", "negative", "bool", "string", "float", "null"])
def test_a_thinking_count_that_cannot_be_split_is_treated_as_unknown(value, source):
    """More thinking than output, a negative, a bool or a non-integer cannot be subtracted
    safely. Recording it would make `completion` negative or wrong."""
    envelope = _parse(_with_thinking(value, source))

    assert envelope.usage_source == source
    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == 125


@pytest.mark.parametrize("details", [None, [], "118", 118], ids=["null", "list", "string", "int"])
def test_details_that_are_not_an_object_are_ignored(details):
    data = json.loads(THINKING.read_text())
    del data["modelUsage"]
    data["usage"]["output_tokens_details"] = details

    envelope = _parse(json.dumps(data))

    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == 125


# ---------- through invoke, into the ledger ----------

@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["init", "rt", "--ai", "claude", "--no-git"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _stub_claude(project: Path, monkeypatch, envelope: Path) -> None:
    """A `claude` that writes a done result and prints a recorded real envelope."""
    stub = project / "stub-claude"
    stub.write_text(f'''#!/usr/bin/env python3
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
json.dump({{"ok": True, "outcome": "done", "summary": "stub"}}, open(path, "w"))
sys.stdout.write(open({str(envelope)!r}).read())
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))


def test_a_claude_run_records_disjoint_tokens_and_a_total(project, monkeypatch):
    _stub_claude(project, monkeypatch, THINKING)

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.outcome == "done"
    assert done.run.tokens == TokenUsage(prompt=10, completion=7, thinking=118,
                                         cache_read=14160, cache_write=7168)
    # input + output, each counted once. It used to be None for every Claude run.
    assert done.run.tokens.total == 10 + 125
    stored = Ledger(project).load(done.run.run_id)
    assert stored["tokens"] == {"prompt": 10, "completion": 7, "thinking": 118,
                                "cache_read": 14160, "cache_write": 7168}


def test_a_claude_run_without_details_records_what_it_always_did(project, monkeypatch):
    legacy = project / "legacy-envelope.json"
    legacy.write_text(_without_details(THINKING))
    _stub_claude(project, monkeypatch, legacy)

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.tokens == TokenUsage(prompt=10, completion=125, thinking=None,
                                         cache_read=14160, cache_write=7168)
    assert done.run.tokens.total is None
