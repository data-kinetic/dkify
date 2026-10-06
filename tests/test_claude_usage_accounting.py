"""A Claude run's token counts cover every model it called (017 US-1, FR-001…FR-003).

Claude Code's envelope carries two summaries. `usage` is the main model's alone;
`modelUsage` is keyed by model and includes side tasks such as a WebFetch run on Haiku.
`parse_envelope` sums `modelUsage` when every entry is integer-complete, applying
DKOSPLAT-86's thinking-disjoint rule per model, and otherwise falls back to `usage`. Which
one it read is `Envelope.usage_source`. A count that cannot be read is None, never 0.
`_await_agent` copies the five counts into `run.tokens` and the source into
`result.usage_source`, and labels a resumed run `session-cumulative` (FR-004).

The fixtures are real `claude 2.1.289` stdout (see `tests/test_claude_run_model.py`).

Tags: `[NOLOG]`.
"""

from __future__ import annotations

import inspect
import json
import stat
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.agents import claude as claude_module
from dkify.cli import app
from dkify.ledger import Ledger
from dkify.ledger.schema import TokenUsage
from dkify.runtime.invoke import run_headless

FIXTURES = Path(__file__).parent / "fixtures"
HAIKU = "claude-haiku-4-5-20251001"
SONNET = "claude-sonnet-5-5"


def envelope(name: str) -> dict:
    return json.loads((FIXTURES / f"claude-envelope-2.1.289-{name}.json").read_text())


def parse(data):
    stdout = data if isinstance(data, str) else json.dumps(data)
    return INTEGRATIONS["claude"]().parse_envelope(stdout, "", 0)


def counts(env) -> tuple:
    return (env.prompt_tokens, env.cache_read_tokens, env.cache_write_tokens,
            env.completion_tokens, env.thinking_tokens)


# Sonnet's `usage` alone, as the fallback reads it from the webfetch envelope.
SONNET_USAGE = (6, 43524, 5982, 172, 0)


# ---------- modelUsage, summed ----------

def test_secondary_model_calls_are_counted():
    """Acceptance 1: Haiku's WebFetch call (189 in / 41 out) is in the record."""
    data = envelope("sonnet-webfetch")

    env = parse(data)

    assert env.usage_source == "modelUsage"
    assert counts(env) == (195, 43524, 5982, 213, 0)
    per_model = sum(entry["costUSD"] for entry in data["modelUsage"].values())
    assert env.total_cost_usd == 0.0337373
    assert abs(per_model - env.total_cost_usd) <= 1e-9


def test_thinking_stays_disjoint_per_model():
    """Acceptance 2: outputTokens 45 includes thinkingTokens 26."""
    env = parse(envelope("haiku"))

    assert env.usage_source == "modelUsage"
    assert counts(env) == (10, 14160, 7112, 19, 26)


def test_thinking_is_split_in_each_model_before_summing():
    data = envelope("sonnet-webfetch")
    data["modelUsage"][SONNET]["thinkingTokens"] = 100
    data["modelUsage"][HAIKU]["thinkingTokens"] = 40

    env = parse(data)

    assert (env.completion_tokens, env.thinking_tokens) == (172 - 100 + 41 - 40, 140)


@pytest.mark.parametrize("thinking", [None, 42, -1, True, 1.0, "3"],
                         ids=["absent", "over-output", "negative", "bool", "float", "string"])
def test_one_unsplittable_model_makes_thinking_unknown_and_keeps_its_output_whole(thinking):
    data = envelope("sonnet-webfetch")
    data["modelUsage"][SONNET]["thinkingTokens"] = 72
    if thinking is None:
        del data["modelUsage"][HAIKU]["thinkingTokens"]
    else:
        data["modelUsage"][HAIKU]["thinkingTokens"] = thinking

    env = parse(data)

    assert env.usage_source == "modelUsage", "thinking is not one of the required counts"
    assert env.thinking_tokens is None
    assert env.completion_tokens == (172 - 72) + 41


# ---------- the fallback to usage ----------

def _break(data: dict, how: str) -> dict:
    usage = data["modelUsage"]
    if how == "absent":
        del data["modelUsage"]
    elif how == "empty":
        data["modelUsage"] = {}
    elif how == "not-an-object":
        data["modelUsage"] = [usage[SONNET], usage[HAIKU]]
    elif how == "entry-not-an-object":
        usage[HAIKU] = 189
    elif how.startswith("missing-"):
        del usage[HAIKU][how.removeprefix("missing-")]
    else:
        usage[HAIKU]["cacheReadInputTokens"] = {"bool": True, "float": 0.0, "string": "0",
                                                "null": None, "negative": -1}[how]
    return data


@pytest.mark.parametrize("how", [
    "absent", "empty", "not-an-object", "entry-not-an-object",
    "missing-inputTokens", "missing-outputTokens", "missing-cacheReadInputTokens",
    "missing-cacheCreationInputTokens", "bool", "float", "string", "null", "negative",
])
def test_an_incomplete_model_usage_falls_back_to_usage_whole(how):
    """Acceptance 3. No partial sum over the entries that happen to be well-formed: one bad
    entry and every count comes from `usage`, and the record says so."""
    env = parse(_break(envelope("sonnet-webfetch"), how))

    assert env.usage_source == "usage"
    assert counts(env) == SONNET_USAGE


def test_the_fallback_reads_cache_counts_and_splits_thinking():
    data = envelope("haiku")
    del data["modelUsage"]

    env = parse(data)

    assert env.usage_source == "usage"
    assert counts(env) == (10, 14160, 7112, 19, 26)


@pytest.mark.parametrize("key", ["input_tokens", "cache_read_input_tokens",
                                 "cache_creation_input_tokens", "output_tokens"])
@pytest.mark.parametrize("value", ["drop", True, 1.0, "6", None, -1],
                         ids=["missing", "bool", "float", "string", "null", "negative"])
def test_an_unreadable_usage_count_is_null_never_zero(key, value):
    data = envelope("sonnet-webfetch")
    del data["modelUsage"]
    if value == "drop":
        del data["usage"][key]
    else:
        data["usage"][key] = value
    position = {"input_tokens": 0, "cache_read_input_tokens": 1,
                "cache_creation_input_tokens": 2, "output_tokens": 3}[key]

    env = parse(data)

    expected = list(SONNET_USAGE)
    expected[position] = None
    if key == "output_tokens":
        expected[4] = None  # thinking cannot be split out of an unknown output
    assert counts(env) == tuple(expected)


@pytest.mark.parametrize("usage", ["drop", None, [], "x"], ids=["absent", "null", "list", "string"])
def test_no_readable_summary_at_all_leaves_every_count_unknown(usage):
    data = envelope("sonnet-webfetch")
    del data["modelUsage"]
    if usage == "drop":
        del data["usage"]
    else:
        data["usage"] = usage

    env = parse(data)

    assert env.usage_source == "usage"
    assert counts(env) == (None,) * 5
    assert env.total_cost_usd == 0.0337373, "the rest of the envelope still reads"


def test_stdout_that_is_not_json_names_no_source():
    env = parse("not json")

    assert env.usage_source is None
    assert counts(env) == (None,) * 5


# ---------- one rule, not two ----------

def test_both_paths_split_thinking_through_the_one_helper():
    """DKOSPLAT-86's inline split was factored out, not copied (`[NODUP]`)."""
    source = inspect.getsource(claude_module)

    assert source.count("0 <= thinking <= output") == 1
    assert "_disjoint(" in inspect.getsource(claude_module._usage_counts)
    assert "_disjoint(" in inspect.getsource(claude_module._summed_model_usage)


# ---------- through invoke, into the ledger (FR-001, FR-002, FR-004) ----------

@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["init", "rt", "--ai", "claude", "--no-git"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _stub(project: Path, monkeypatch, agent: str, stdout: str) -> None:
    """An agent CLI that writes a done result to the path its prompt names, then prints
    `stdout`. Claude reads the prompt from `-p`; codex from stdin."""
    printed = project / f"{agent}-stdout"
    printed.write_text(stdout)
    stub = project / f"stub-{agent}"
    stub.write_text(f'''#!/usr/bin/env python3
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1] if "-p" in argv else sys.stdin.read()
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
json.dump({{"ok": True, "outcome": "done", "summary": "stub"}}, open(path, "w"))
sys.stdout.write(open({str(printed)!r}).read())
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS[agent], "cli_binary", property(lambda self: str(stub)))


def test_a_claude_run_records_all_five_counts_and_their_source(project, monkeypatch):
    _stub(project, monkeypatch, "claude", json.dumps(envelope("sonnet-webfetch")))

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.outcome == "done"
    assert done.run.tokens == TokenUsage(prompt=195, completion=213, thinking=0,
                                         cache_read=43524, cache_write=5982)
    assert done.run.result["usage_source"] == "modelUsage"
    # FR-004: a fresh session carries no label.
    assert "usage_basis" not in done.run.result
    stored = Ledger(project).load(done.run.run_id)
    assert stored["tokens"] == {"prompt": 195, "completion": 213, "thinking": 0,
                                "cache_read": 43524, "cache_write": 5982}
    assert stored["result"]["usage_source"] == "modelUsage"
    assert "usage_basis" not in stored["result"]


def test_the_fallback_source_reaches_the_record(project, monkeypatch):
    data = envelope("sonnet-webfetch")
    del data["modelUsage"]
    _stub(project, monkeypatch, "claude", json.dumps(data))

    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.result["usage_source"] == "usage"
    assert (done.run.tokens.prompt, done.run.tokens.cache_read, done.run.tokens.cache_write,
            done.run.tokens.completion, done.run.tokens.thinking) == SONNET_USAGE


def test_a_resumed_run_is_labelled_session_cumulative(project, monkeypatch):
    """Acceptance 4: a resumed Claude session reports the whole session's usage."""
    _stub(project, monkeypatch, "claude", json.dumps(envelope("sonnet-webfetch")))

    done = run_headless("claude", "dk-plan", project_root=project,
                        resume_token="0b6c6f5e-0000-4000-8000-000000000000")

    assert done.run.result["usage_basis"] == "session-cumulative"
    assert Ledger(project).load(done.run.run_id)["result"]["usage_basis"] == "session-cumulative"


def test_a_non_claude_run_leaves_cache_counts_null_and_the_rest_unchanged(project, monkeypatch):
    """US-1 edge case: codex reports no cache split dkify reads, so its cache counts are
    null (never 0), its other counts are exactly what its envelope said, and no source is
    named."""
    events = [{"type": "thread.started"},
              {"type": "turn.completed",
               "usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 7}}]
    stdout = "\n".join(json.dumps(e) for e in events) + "\n"
    _stub(project, monkeypatch, "codex", stdout)
    parsed = INTEGRATIONS["codex"]().parse_envelope(stdout, "", 0)

    done = run_headless("codex", "dk-plan", project_root=project)

    assert done.run.outcome == "done"
    assert done.run.tokens == TokenUsage(prompt=parsed.prompt_tokens,
                                         completion=parsed.completion_tokens,
                                         thinking=parsed.thinking_tokens)
    assert (done.run.tokens.prompt, done.run.tokens.completion) == (100, 7)
    assert done.run.tokens.cache_read is None and done.run.tokens.cache_write is None
    assert "usage_source" not in done.run.result
    assert "usage_basis" not in done.run.result
