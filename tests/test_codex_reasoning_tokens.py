"""Codex's reasoning tokens reach the ledger without being counted twice (DKOSPLAT-90).

`codex exec --json` ends a turn with `turn.completed`, whose `usage` is codex-rs
`exec_events::Usage`: `input_tokens`, `cached_input_tokens`, `cache_write_input_tokens`,
`output_tokens` and `reasoning_output_tokens`. Codex fills it verbatim from the OpenAI
Responses usage (`codex-api/src/sse/responses.rs`, `From<ResponseCompletedUsage>`):
`output_tokens` is the Responses `output_tokens`, and `reasoning_output_tokens` is
`output_tokens_details.reasoning_tokens`, "a detailed breakdown of the output tokens".
So `output_tokens` INCLUDES the reasoning. Codex's own `blended_total()` is
`non_cached_input + output_tokens` with no reasoning term, and it prints
`output=X (reasoning Y)`. The ledger's `TokenUsage` buckets are disjoint, so the split
is `completion = output - reasoning`, `thinking = reasoning`.

`input_tokens` likewise includes `cached_input_tokens` (`non_cached_input()` is
`input - cached`). `prompt` keeps that meaning here, because the cache split is
dk.run.v3's (DKDEVOPS-418).

Codex is not authenticated on the machine this was written on, so these fixtures are
not captured stdout. Their shape is the serde serialization of the codex-rs structs
(field order is declaration order). The usage numbers are codex's own
`parses_cache_write_token_usage` Responses usage (input 100 = 40 cached + 60 written,
output 10 of which 5 reasoning, total 110), carried through `usage_from_last_total`
unchanged:

- `exec-json-reasoning.jsonl`: today's `Usage` (codex #33454, 2026-07-16, onwards).
- `exec-json-before-reasoning.jsonl`: `Usage` before codex #19308 (2026-04-24), which
  had no `reasoning_output_tokens` and no `cache_write_input_tokens`.

The shape in between (#19308 to #33454) is reasoning without `cache_write_input_tokens`.
It is what codex-cli 0.141.0 (`rust-v0.141.0`, 2026-06-18) emits, and the tests derive
it from the first fixture.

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
from dkify.ledger.schema import TokenUsage, output_tokens
from dkify.runtime.invoke import run_headless

FIXTURES = Path(__file__).parent / "fixtures" / "codex-events"
REASONING = FIXTURES / "exec-json-reasoning.jsonl"
BEFORE_REASONING = FIXTURES / "exec-json-before-reasoning.jsonl"


def _parse(stdout: str, returncode: int = 0):
    return INTEGRATIONS["codex"]().parse_envelope(stdout, "", returncode)


def _with_usage(path: Path = REASONING, **changes) -> str:
    """The fixture stream with its `turn.completed` usage edited. `None` deletes a key."""
    lines = []
    for line in path.read_text().splitlines():
        event = json.loads(line)
        if event["type"] == "turn.completed":
            for key, value in changes.items():
                if value is None:
                    event["usage"].pop(key, None)
                else:
                    event["usage"][key] = value
        lines.append(json.dumps(event))
    return "\n".join(lines) + "\n"


def _usage(path: Path) -> dict:
    return next(json.loads(line)["usage"] for line in path.read_text().splitlines()
                if json.loads(line)["type"] == "turn.completed")


# ---------- the parser, on codex's event stream ----------

def test_reasoning_is_split_out_of_output_tokens():
    usage = _usage(REASONING)
    assert (usage["output_tokens"], usage["reasoning_output_tokens"]) == (10, 5)

    envelope = _parse(REASONING.read_text())

    assert envelope.thinking_tokens == 5
    assert envelope.completion_tokens == 5
    assert envelope.completion_tokens + envelope.thinking_tokens == usage["output_tokens"]


def test_prompt_keeps_its_v2_meaning_cached_input_included():
    """Not a v3 change: `prompt` is still codex's whole `input_tokens`, cached included."""
    envelope = _parse(REASONING.read_text())

    assert envelope.prompt_tokens == _usage(REASONING)["input_tokens"] == 100


def test_the_split_does_not_depend_on_the_cache_write_field():
    """Codex between #19308 and #33454 (0.141.0 among them) reported reasoning but no
    `cache_write_input_tokens`."""
    envelope = _parse(_with_usage(cache_write_input_tokens=None))

    assert (envelope.prompt_tokens, envelope.completion_tokens, envelope.thinking_tokens) == (100, 5, 5)


def test_zero_reasoning_records_zero_not_unknown():
    envelope = _parse(_with_usage(reasoning_output_tokens=0))

    assert envelope.thinking_tokens == 0
    assert envelope.completion_tokens == 10


def test_a_usage_from_before_reasoning_keeps_output_whole():
    """Codex before #19308 reported no split. Thinking is then unknown, not zero, and
    `completion` stays the whole `output_tokens` it has always been."""
    envelope = _parse(BEFORE_REASONING.read_text())

    assert envelope.prompt_tokens == 100
    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == 10


@pytest.mark.parametrize("value", [11, -1, True, "5", 1.5],
                         ids=["over-output", "negative", "bool", "string", "float"])
def test_a_reasoning_count_that_cannot_be_split_is_treated_as_unknown(value):
    """More reasoning than output, a negative, a bool or a non-integer cannot be subtracted
    safely. Recording it would make `completion` negative or wrong."""
    envelope = _parse(_with_usage(reasoning_output_tokens=value))

    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == 10


@pytest.mark.parametrize("value", ["10", 10.0, True], ids=["string", "float", "bool"])
def test_an_output_count_that_is_not_an_int_is_left_as_it_was(value):
    envelope = _parse(_with_usage(output_tokens=value))

    assert envelope.thinking_tokens is None
    assert envelope.completion_tokens == value


def test_no_usage_at_all_leaves_every_count_unknown():
    stream = "\n".join(line for line in REASONING.read_text().splitlines()
                       if json.loads(line)["type"] != "turn.completed")

    envelope = _parse(stream)

    assert (envelope.prompt_tokens, envelope.completion_tokens, envelope.thinking_tokens) == (
        None, None, None)


def test_reasoning_is_never_split_from_another_events_output():
    """If a later usage reports output without reasoning, the earlier reasoning is not
    subtracted from it: the two numbers would come from different scopes."""
    later = json.dumps({"type": "turn.completed",
                        "usage": {"input_tokens": 120, "output_tokens": 12}})

    envelope = _parse(REASONING.read_text() + later + "\n")

    assert (envelope.prompt_tokens, envelope.completion_tokens, envelope.thinking_tokens) == (
        120, 12, None)


# ---------- through invoke, into the ledger ----------

@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["init", "rt", "--ai", "codex", "--no-git"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _stub_codex(project: Path, monkeypatch, events: Path) -> None:
    """A `codex exec --json` that writes a done result, then its final message, and
    prints the fixture event stream."""
    stub = project / "stub-codex"
    stub.write_text(f'''#!/usr/bin/env python3
import json, re, sys
body = sys.stdin.read()
path = re.findall(r"JSON file to exactly this path:\\s+(\\S+)", body)[-1]
json.dump({{"ok": True, "outcome": "done", "summary": "stub"}}, open(path, "w"))
open(sys.argv[sys.argv.index("-o") + 1], "w").write("Done.")
sys.stdout.write(open({str(events)!r}).read())
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["codex"], "cli_binary", property(lambda self: str(stub)))


def test_a_codex_run_records_disjoint_tokens_and_a_total(project, monkeypatch):
    _stub_codex(project, monkeypatch, REASONING)

    done = run_headless("codex", "dk-plan", project_root=project)

    assert done.run.outcome == "done"
    assert done.run.tokens == TokenUsage(prompt=100, completion=5, thinking=5)
    # input + output, each counted once: the Responses `total_tokens` (110).
    assert done.run.tokens.total == 100 + 10
    stored = Ledger(project).load(done.run.run_id)
    assert stored["tokens"] == {"prompt": 100, "completion": 5, "thinking": 5}
    # The span's and the worker's output count stays what OpenAI billed.
    assert output_tokens(stored["tokens"]) == 10


def test_a_codex_run_before_reasoning_records_what_it_always_did(project, monkeypatch):
    _stub_codex(project, monkeypatch, BEFORE_REASONING)

    done = run_headless("codex", "dk-plan", project_root=project)

    assert done.run.tokens == TokenUsage(prompt=100, completion=10, thinking=None)
    assert done.run.tokens.total is None
