"""Claude run records name the model that actually ran (DKOSPLAT-85). [NOLOG]

Every headless Claude record had `model_id: null`: the adapter left `ArgvSpec.metadata`
empty and its envelope parser ignored `modelUsage`, the only place Claude Code names the
concrete model. `modelUsage` is keyed by model id and can hold several, because Claude
Code runs side tasks on a small model. The fixtures are real Claude Code 2.1.289
envelopes, unedited:

  claude-envelope-2.1.289-haiku.json            `claude -p "say hi" --model haiku
                                                --output-format json`
  claude-envelope-2.1.289-sonnet-webfetch.json  `--model sonnet` and one WebFetch:
                                                sonnet ran the session, haiku
                                                processed the fetched page

`model_alias` is not touched here. It is the lane a run was dispatched under, with its
reason in `model_source` (#414); a run with no lane ran the CLI's default model and
records `model_alias: null`.
"""
import json
import stat
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.cli import app
from dkify.ledger import Ledger
from dkify.runtime.compaction import settings_fragment
from dkify.runtime.invoke import build, run_headless

FIXTURES = Path(__file__).parent / "fixtures"
HAIKU = "claude-haiku-4-5-20251001"
SONNET = "claude-sonnet-5-5"


def envelope(name: str) -> dict:
    return json.loads((FIXTURES / f"claude-envelope-2.1.289-{name}.json").read_text())


def parse(data):
    stdout = data if isinstance(data, str) else json.dumps(data)
    return INTEGRATIONS["claude"]().parse_envelope(stdout, "", 0)


# ---------- the envelope ----------

def test_a_one_model_envelope_names_that_model():
    env = parse(envelope("haiku"))
    assert env.model_id == HAIKU
    assert env.models == (HAIKU,)
    # What the parser already read is unchanged.
    assert env.total_cost_usd == 0.015875
    assert env.session_id == "957e0ced-7456-4f39-9fa4-41b1634ec8f5"
    assert env.turns == 1


def test_when_a_side_task_used_another_model_the_main_one_is_the_run_model():
    env = parse(envelope("sonnet-webfetch"))
    assert env.model_id == SONNET
    assert env.models == (SONNET, HAIKU)


def test_without_cost_the_dominant_model_is_by_total_tokens_cache_included():
    """In the real envelope, haiku processed more fresh tokens than sonnet (189 + 41
    against 6 + 172). Only sonnet's cache reads and writes show it carried the run."""
    data = envelope("sonnet-webfetch")
    usage = data["modelUsage"]
    for entry in usage.values():
        del entry["costUSD"]
    fresh = {model: u["inputTokens"] + u["outputTokens"] for model, u in usage.items()}
    assert fresh[HAIKU] > fresh[SONNET], "the fixture no longer shows the trap"
    assert parse(data).models == (SONNET, HAIKU)


@pytest.mark.parametrize("usage, expected", [
    pytest.param({"a": {"costUSD": 0.02, "inputTokens": 10},
                  "b": {"costUSD": 0.01, "inputTokens": 99_999}}, ("a", "b"),
                 id="cost-decides-over-tokens"),
    pytest.param({"a": {"costUSD": 0.02, "inputTokens": 10},
                  "b": {"inputTokens": 500}}, ("b", "a"),
                 id="one-cost-missing-so-tokens-decide"),
    pytest.param({"a": {"costUSD": 0.0, "outputTokens": 1},
                  "b": {"costUSD": 0.0, "outputTokens": 2}}, ("b", "a"),
                 id="equal-cost-tokens-break-the-tie"),
    pytest.param({"a": {"costUSD": 0.01}, "b": {"costUSD": 0.01}}, ("a", "b"),
                 id="full-tie-keeps-envelope-order"),
    pytest.param({"a": {"costUSD": "0.9", "inputTokens": True, "outputTokens": 3},
                  "b": {"costUSD": -1, "inputTokens": -50, "outputTokens": 2}}, ("a", "b"),
                 id="unreadable-numbers-count-as-absent"),
])
def test_the_dominance_rule(usage, expected):
    assert parse({"modelUsage": usage}).models == expected


@pytest.mark.parametrize("usage", [
    pytest.param(..., id="no-modelUsage-key"),
    pytest.param(None, id="null"),
    pytest.param({}, id="empty"),
    pytest.param([HAIKU], id="a-list"),
    pytest.param(HAIKU, id="a-string"),
    pytest.param({"": {"costUSD": 1.0}}, id="empty-model-id"),
    pytest.param({HAIKU: "not a mapping"}, id="unreadable-entry"),
])
def test_without_usable_model_usage_no_model_is_named(usage):
    data = envelope("haiku")
    if usage is ...:
        del data["modelUsage"]
    else:
        data["modelUsage"] = usage
    env = parse(data)
    assert env.model_id is None
    assert env.models == ()
    assert env.total_cost_usd == 0.015875, "the rest of the envelope must still read"


def test_a_list_envelope_reads_the_model_from_its_last_message():
    assert parse([{"type": "system"}, envelope("haiku")]).model_id == HAIKU


def test_unparsable_stdout_names_no_model():
    env = parse("not json")
    assert env.model_id is None and env.models == ()


# ---------- the invocation ----------

@pytest.fixture
def project(scaffold_factory):
    return scaffold_factory()


def stub_claude(root: Path, monkeypatch, data: dict) -> None:
    """A fake `claude` that writes a done result and prints `data` as its envelope."""
    printed = root / "stub-envelope.json"
    printed.write_text(json.dumps(data))
    stub = root / "stub-claude"
    stub.write_text(f'''#!/usr/bin/env python3
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
json.dump({{"ok": True, "outcome": "done", "summary": "stub", "artifacts": []}}, open(path, "w"))
sys.stdout.write(open({str(printed)!r}).read())
''')
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))


def run_start(root: Path, run_id: str) -> dict:
    lines = Ledger(root).transcript_path(run_id).read_text().splitlines()
    return next(e["data"] for e in map(json.loads, lines) if e["type"] == "run_start")


def test_a_requested_model_is_on_the_record_before_the_run(project):
    _spec, argv, run = build("claude", "dk-plan", project_root=project, model="mid")
    assert argv.argv[argv.argv.index("--model") + 1] == "sonnet"
    assert argv.metadata == {"model": "sonnet"}
    assert run.model_id == "sonnet"
    assert run.model_alias == "mid"


def test_the_golden_argv_with_context_mode_off(project):
    """017 B9: 83's argv plus `--settings <run>/claude-settings.json`, recorders only, and
    nothing else — the environment is 83's too (FR-008, FR-029 off-branch)."""
    spec, argv, _run = build("claude", "dk-plan", project_root=project, model="mid",
                             budget_usd=1.0, resume_token="sess-1")
    settings = spec.result_path.absolute().parent / "claude-settings.json"

    assert argv.argv == [
        "claude", "-p", argv.argv[2], "--output-format", "json",
        "--setting-sources", "project,local",
        "--mcp-config", str((project / ".mcp.json").absolute()), "--strict-mcp-config",
        "--settings", str(settings),
        "--model", "sonnet", "--max-budget-usd", "1.00", "--resume", "sess-1",
        *(["--dangerously-skip-permissions"] if spec.autonomous else []),
    ]
    assert argv.env == {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    assert argv.prewrite == {str(settings): json.dumps(
        settings_fragment(settings.parent / "compaction-events.jsonl"), indent=2) + "\n"}


def test_every_headless_claude_run_writes_its_settings_file_and_passes_it(project, monkeypatch):
    """Asserted on the run that happened: the file is in the run dir and the agent was
    handed that path."""
    stub_claude(project, monkeypatch, envelope("haiku"))
    run = run_headless("claude", "dk-plan", project_root=project).run

    run_dir = Ledger(project).result_path(run.run_id).absolute().parent
    settings = run_dir / "claude-settings.json"
    argv = run_start(project, run.run_id)["argv"]
    assert argv[argv.index("--settings") + 1] == str(settings)
    assert json.loads(settings.read_text()) == settings_fragment(
        run_dir / "compaction-events.jsonl")


def test_without_a_requested_model_nothing_is_claimed_before_the_run(project):
    _spec, argv, run = build("claude", "dk-plan", project_root=project)
    assert "--model" not in argv.argv
    assert argv.metadata == {}
    assert run.model_id is None
    assert run.model_alias is None


def test_the_run_record_names_the_model_that_ran(project, monkeypatch):
    stub_claude(project, monkeypatch, envelope("sonnet-webfetch"))
    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.outcome == "done"
    assert done.run.model_id == SONNET
    # No lane was chosen, so none is invented: the CLI's default model ran.
    assert done.run.model_alias is None
    assert done.run.result["diagnostics"]["models"] == [SONNET, HAIKU]
    stored = Ledger(project).load(done.run.run_id)
    assert stored["model_id"] == SONNET
    assert stored["model_alias"] is None


def test_the_model_that_ran_replaces_the_requested_cli_alias(project, monkeypatch):
    """`--model sonnet` names a floating CLI alias. The start record carries it; the
    closed record carries the concrete id that ran. The lane and the request remain."""
    stub_claude(project, monkeypatch, envelope("sonnet-webfetch"))
    done = run_headless("claude", "dk-plan", project_root=project, model="mid")

    assert run_start(project, done.run.run_id)["model"] == "sonnet"
    assert done.run.model_id == SONNET
    assert done.run.model_alias == "mid"
    assert done.run.result["agent_runtime"] == {"model": "sonnet"}


def test_an_envelope_without_model_usage_keeps_what_was_known_before_the_run(
        project, monkeypatch):
    data = envelope("haiku")
    del data["modelUsage"]
    stub_claude(project, monkeypatch, data)

    requested = run_headless("claude", "dk-plan", project_root=project, model="fast")
    assert requested.run.model_id == "haiku"

    unrequested = run_headless("claude", "dk-plan", project_root=project)
    assert unrequested.run.model_id is None
    assert unrequested.run.result["diagnostics"]["models"] == []


def test_a_routed_run_keeps_the_model_id_routing_selected(project, monkeypatch):
    """Routing finds its evidence by `model_id == candidate.model` (`routing._history`).
    Overwriting a routed run's id with the envelope's would hide every routed Claude run
    from the next decision, so the routed id stays and the envelope's goes to
    diagnostics."""
    (project / ".dk" / "routing.yaml").write_text(yaml.safe_dump({
        "schema": "dk.routing.v1", "mode": "active", "default_alias": "mid",
        "candidates": [{"alias": "mid", "agent": "claude", "tier": "premium",
                        "context_window": 200_000, "mean_cost_usd": 0.1,
                        "review_cost_usd": 0.01, "pass_rate": 0.99, "samples": 30}]}))
    stub_claude(project, monkeypatch, envelope("sonnet-webfetch"))
    done = run_headless("claude", "dk-plan", project_root=project)

    assert done.run.result["routing"]["selected"]["model"] == "sonnet"
    assert done.run.model_id == "sonnet"
    assert done.run.result["diagnostics"]["models"] == [SONNET, HAIKU]


def test_the_model_id_reaches_both_wire_projections_unchanged_in_shape(project, monkeypatch):
    """[FROZN] `model_id` was always a nullable string on both surfaces; the frozen
    `dk.run.v2` schema accepts the projected record as it is."""
    import jsonschema

    from dkify.run_sync import project_sync_run
    from dkify.telemetry.project import scrub_run
    from dkify.telemetry.validate import validate_payload

    stub_claude(project, monkeypatch, envelope("sonnet-webfetch"))
    done = run_headless("claude", "dk-plan", project_root=project)
    record = Ledger(project).load(done.run.run_id)

    telemetry = scrub_run(record)
    assert telemetry["model_id"] == SONNET
    assert validate_payload(telemetry) == []

    frozen = json.loads((Path(__file__).parents[1] / "schemas" / "dk.run.v2.json").read_text())
    for version in (1, 2):
        wire = project_sync_run(record, version=version)
        assert wire["model_id"] == SONNET
    jsonschema.validate(project_sync_run(record, version=2), frozen)


def test_the_preview_names_the_model_without_inventing_a_provider(project):
    result = CliRunner().invoke(app, ["agents", "plan", "claude", "dk-plan", "-m", "mid"])
    assert result.exit_code == 0, result.output
    assert "model=sonnet" in result.output
    assert "provider=" not in result.output
    assert "source=" not in result.output
