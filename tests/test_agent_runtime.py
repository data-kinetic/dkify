"""The execution half of an adapter: capabilities, headless_invoke, and the ledger.

Until v1.0 an adapter only knew how to WRITE a command file. Every caller that needed to
RUN one hardcoded a particular agent — `dk.swarm` shells `claude -p ... --model sonnet`
(from inside the goose recipe too), and Carbon's speckit-runner shells
`goose run --recipe`. These tests pin the contract that replaces both.
"""

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.agents import INTEGRATIONS
from dkify.agents.models import GooseProvider, UnknownAlias, resolve
from dkify.agents.runtime import (
    Capabilities,
    InvocationSpec,
    Tier,
    UnsupportedInvocation,
    WorktreeSpec,
)
from dkify.cli import app
from dkify.ledger import Ledger, Run, make_run_id
from dkify.runtime.invoke import build, run_headless
from dkify.runtime.result import SENTINEL_RE, read_result

runner = CliRunner()

HEADLESS = [k for k, v in INTEGRATIONS.items() if v().capabilities.headless]
EMIT_ONLY = [k for k, v in INTEGRATIONS.items() if not v().capabilities.headless]


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "rt", "--ai", ",".join(sorted(INTEGRATIONS)), "--no-git", "--profile", "full"]
    )
    assert result.exit_code == 0, result.output
    return tmp_path


# ---------- capabilities are declared, not assumed ----------

@pytest.mark.parametrize("agent", sorted(INTEGRATIONS))
def test_every_agent_declares_capabilities(agent):
    caps = INTEGRATIONS[agent]().capabilities
    assert isinstance(caps, Capabilities)
    assert caps.tier in (Tier.A, Tier.B, Tier.C)


def test_only_claude_claims_a_budget_flag():
    """The asymmetry that makes a budget non-delegable. If this ever changes, the
    enforcement in `runtime.invoke` should change with it — not silently keep guarding
    something the agent now guards itself."""
    with_budget = {k for k, v in INTEGRATIONS.items() if v().capabilities.budget_flag}
    assert with_budget == {"claude"}


def test_goose_does_not_claim_structured_stdout():
    """goose has no machine-readable stdout, which is WHY the result file is primary. A
    stdout-parsing protocol would exclude the one agent Carbon runs in production."""
    assert INTEGRATIONS["goose"]().capabilities.structured_stdout is False


def test_cursor_is_a_runtime_and_its_binary_is_not_its_key():
    """Cursor was assumed emit-only. `cursor-agent --help` says otherwise — and the CLI
    is `cursor-agent`, not `cursor`, which is exactly what `cli_binary` exists for."""
    it = INTEGRATIONS["cursor"]()
    assert it.cli_binary == "cursor-agent"
    assert it.capabilities.headless
    assert it.capabilities.worktree_native


# ---------- the invocation contract ----------

@pytest.mark.parametrize("agent", HEADLESS)
def test_a_headless_agent_builds_a_runnable_argv(project, agent):
    _spec, argv, run = build(agent, "dk.plan", project_root=project, model="impl-mid")
    assert argv.argv, "empty argv"
    assert argv.argv[0] == INTEGRATIONS[agent]().cli_binary
    assert run.agent == agent
    assert run.command == "dk.plan"


@pytest.mark.parametrize("agent", HEADLESS)
def test_the_result_path_reaches_every_agent(project, agent):
    """The result file is the ONE channel that works for all of them, so every invocation
    has to carry the path — natively, as a parameter, or in the prompt."""
    spec, argv, _run = build(agent, "dk.plan", project_root=project)
    blob = " ".join(argv.argv) + (argv.stdin or "")
    assert str(spec.result_path) in blob, f"{agent} was never told where to write its result"


@pytest.mark.parametrize("agent", EMIT_ONLY)
def test_an_emit_only_agent_refuses_rather_than_pretending(project, agent):
    with pytest.raises(UnsupportedInvocation, match="emit only"):
        build(agent, "dk.plan", project_root=project)


def test_an_unsupported_constraint_is_refused_not_dropped(project):
    """THE DEFECT. `dk.swarm` writes `--max-budget-usd 10` into a GOOSE recipe. goose has
    no such flag, so the user reads a cap they do not have. A constraint that cannot be
    honoured is refused here, and the caller decides whether to degrade deliberately.
    """
    it = INTEGRATIONS["qwen"]()
    spec = InvocationSpec(
        command="dk.plan", body="x", run_id="r", result_path=Path("/tmp/r.json"),
        worktree=WorktreeSpec(name="w"),
    )
    with pytest.raises(UnsupportedInvocation, match="worktree"):
        it.supports(spec)


def test_a_harness_made_worktree_is_accepted_by_an_agent_without_the_flag(project):
    """The refusal is about the FLAG, not about worktrees. Pass a path and it is fine."""
    it = INTEGRATIONS["qwen"]()
    spec = InvocationSpec(
        command="dk.plan", body="x", run_id="r", result_path=Path("/tmp/r.json"),
        worktree=WorktreeSpec(name="w", path=Path("/tmp/wt")),
    )
    it.supports(spec)  # does not raise


def test_codex_passes_the_body_on_stdin(project):
    """A 12KB command body as an argv element runs into the platform's argv limit; codex
    documents `-` for exactly this."""
    _spec, argv, _run = build("codex", "dk.plan", project_root=project)
    assert argv.argv[-1] == "-"
    assert argv.stdin and len(argv.stdin) > 1000


def test_goose_runs_its_recipe_not_the_raw_body(project):
    """The one adapter that does not take the canonical body — and the asymmetry is real.
    The recipe carries the mandatory builtin `developer` extension block, without which
    goose has no shell and no file tools and every dk command is a page of instructions
    it cannot act on."""
    _spec, argv, _run = build("goose", "dk.plan", project_root=project)
    joined = " ".join(argv.argv)
    assert "--recipe" in joined
    assert ".goose/recipes/dk.plan.yaml" in joined


def test_goose_gets_a_provider_config_written_before_dispatch(project):
    """goose does not read ANTHROPIC_API_KEY and does not select a provider from a flag."""
    _spec, argv, _run = build("goose", "dk.plan", project_root=project, model="impl-mid")
    assert any("goose/config.yaml" in p for p in argv.prewrite), argv.prewrite
    body = next(v for k, v in argv.prewrite.items() if "goose" in k)
    assert "active_provider: anthropic" in body


def test_a_missing_canonical_body_names_the_fix(project):
    """`dk.mesh` is in `full`; ask for something the profile does not have."""
    (project / ".dk" / "commands" / "dk.mesh.md").unlink()
    with pytest.raises(UnsupportedInvocation, match="profile add"):
        build("claude", "dk.mesh", project_root=project)


# ---------- model aliases ----------

def test_one_alias_becomes_a_different_string_per_agent():
    assert resolve("impl-mid", "claude") == "sonnet"
    assert resolve("impl-mid", "codex") == "gpt-5-codex"
    assert isinstance(resolve("impl-mid", "goose"), GooseProvider)


def test_an_unknown_alias_raises_rather_than_falling_back():
    """A run that silently used a different model produces a leaderboard row, a cost
    figure and a review verdict all attributed to the wrong thing."""
    with pytest.raises(UnknownAlias):
        resolve("no-such-alias", "claude")


def test_a_project_can_override_the_alias_map(project):
    (project / ".dk" / "models.yaml").write_text(
        "models:\n  impl-mid:\n    tier: mid\n    claude: haiku\n"
    )
    assert resolve("impl-mid", "claude", project) == "haiku"


# ---------- the result protocol ----------

def test_the_file_beats_the_sentinel(tmp_path):
    """Order matters: an agent that writes both should be read from the file."""
    rp = tmp_path / "result.json"
    rp.write_text(json.dumps({"ok": True, "summary": "from file"}))
    r = read_result(rp, 'DK_RESULT_V1:{"ok":true,"summary":"from sentinel"}',
                    run_id="r", command="dk.plan")
    assert r.channel == "file"
    assert r.summary == "from file"


def test_the_sentinel_is_a_named_fallback_not_the_mechanism(tmp_path):
    r = read_result(tmp_path / "absent.json",
                    'noise\nDK_RESULT_V1:{"ok":true,"summary":"s"}\nmore noise',
                    run_id="r", command="dk.plan")
    assert r.channel == "sentinel"
    assert r.ok


def test_a_body_quoting_the_sentinel_format_is_not_mistaken_for_an_answer(tmp_path):
    """The instruction block shows the shape. Last match wins, so the echo of the
    instructions does not outrank the real report."""
    stdout = (
        'DK_RESULT_V1:{"ok":false,"summary":"this is the example in the prompt"}\n'
        "... work ...\n"
        'DK_RESULT_V1:{"ok":true,"summary":"the real one"}\n'
    )
    r = read_result(tmp_path / "absent.json", stdout, run_id="r", command="dk.plan")
    assert r.summary == "the real one"


def test_artifact_inspection_is_the_last_resort(tmp_path):
    (tmp_path / "plan.md").write_text("# plan")
    r = read_result(tmp_path / "absent.json", "", run_id="r", command="dk.plan",
                    writes=("plan.md", "research.md"), workdir=tmp_path)
    assert r.channel == "artifacts"
    assert [a.path for a in r.artifacts] == ["plan.md"]


def test_reporting_nothing_at_all_is_an_outcome_not_an_exception(tmp_path):
    r = read_result(tmp_path / "absent.json", "", run_id="r", command="dk.plan")
    assert r.outcome == "no_result"
    assert r.channel == "none"


def test_blockers_outrank_a_claimed_success(tmp_path):
    """An agent that says ok:true and then lists blockers has contradicted itself; the
    blockers are the more specific claim."""
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps({"ok": True, "outcome": "done", "blockers": ["needs a schema"]}))
    r = read_result(rp, "", run_id="r", command="dk.plan")
    assert r.outcome == "blocked"
    assert r.ok is False


# ---------- the ledger ----------

def test_the_ledger_records_a_tree_not_a_flat_list(tmp_path):
    """`parent_run_id` is what lets `dk.swarm --resume` ask which workers belonged to
    which wave, instead of grepping /tmp."""
    L = Ledger(tmp_path)
    root = Run(run_id=make_run_id("dk.auto", "claude"), command="dk.auto")
    L.save(root)
    for i in range(3):
        L.save(Run(run_id=f"child-{i}", command="dk.plan", kind="phase",
                   parent_run_id=root.run_id, outcome="done"))
    assert len(L.children(root.run_id)) == 3
    assert L.load(root.run_id)["schema"] == "dk.run.v1"


def test_re_saving_a_run_does_not_duplicate_its_index_row(tmp_path):
    """A run is indexed at start and again at close. Two rows would double every count."""
    L = Ledger(tmp_path)
    run = Run(run_id="r1", command="dk.plan")
    L.save(run)
    run.outcome = "done"
    L.save(run)
    rows = [r for r in L.index() if r["run_id"] == "r1"]
    assert len(rows) == 1
    assert rows[0]["outcome"] == "done"


def test_secrets_are_redacted_from_the_transcript(tmp_path):
    L = Ledger(tmp_path)
    with L.transcript("r1") as tx:
        tx.event("tool_call", output="key sk-ant-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa here")
    text = L.transcript_path("r1").read_text()
    assert "REDACTED" in text
    assert "sk-ant-aaaa" not in text


def test_the_run_id_names_no_model(tmp_path):
    """[NOMDL]: a run id ends up in commit messages and filenames, so the agent is hashed.
    The ledger record itself keeps the real values, where they are needed and not committed."""
    rid = make_run_id("dk.plan", "claude")
    assert "claude" not in rid
    assert rid.startswith("20")


# ---------- end to end, with a stub binary ----------

def _stub_agent(tmp_path: Path, script: str) -> Path:
    """A fake agent CLI. Proves the whole loop — argv, execution, result, ledger — with
    no API key and no spend, which is what makes it runnable in CI."""
    path = tmp_path / "stub-agent"
    path.write_text("#!/usr/bin/env python3\n" + script)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def test_a_run_lands_in_the_ledger_end_to_end(project, monkeypatch):
    stub = _stub_agent(project, '''
import json, re, sys
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
path = re.search(r"(/\\S+/result\\.json)", prompt).group(1)
json.dump({"ok": True, "outcome": "done", "summary": "stub did the thing",
           "artifacts": [{"path": "plan.md"}]}, open(path, "w"))
print(json.dumps({"session_id": "sess-1", "num_turns": 3, "total_cost_usd": 0.42,
                  "usage": {"input_tokens": 1200, "output_tokens": 340}}))
''')
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub))
    )

    done = run_headless("claude", "dk.plan", project_root=project, model="impl-mid")

    assert done.result.channel == "file"
    assert done.result.outcome == "done"
    assert done.run.outcome == "done"
    assert done.run.tokens.prompt == 1200
    assert done.run.cost_actual_usd == 0.42
    assert done.run.session_token == "sess-1"
    assert done.run.files_touched == ["plan.md"]

    L = Ledger(project)
    stored = L.load(done.run.run_id)
    assert stored["outcome"] == "done"
    assert stored["result_channel"] == "file"
    assert L.transcript_path(done.run.run_id).exists()
    assert any(r["run_id"] == done.run.run_id for r in L.index())


def test_a_crashed_run_still_leaves_a_record(project, monkeypatch):
    """The difference between a resumable `dk.auto` and one that loses its audit trail in
    memory the way it does today."""
    stub = _stub_agent(project, "import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub))
    )

    done = run_headless("claude", "dk.plan", project_root=project)
    assert done.run.outcome in ("model_error", "no_result")
    stored = Ledger(project).load(done.run.run_id)
    assert stored is not None, "a failed run left no record"
    assert "boom" in (stored["error"] or "")


def test_a_missing_binary_is_reported_not_raised(project, monkeypatch):
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: "definitely-not-installed")
    )
    done = run_headless("claude", "dk.plan", project_root=project)
    assert done.run.outcome == "model_error"
    assert "not on PATH" in done.run.error


# ---------- the CLI ----------

def test_conformance_passes_for_every_registered_agent(project):
    result = runner.invoke(app, ["agents", "conformance"])
    assert result.exit_code == 0, result.output


def test_agents_list_names_the_binary_not_the_key(project):
    result = runner.invoke(app, ["agents", "list"])
    assert result.exit_code == 0
    assert "cursor-agent" in result.output


def test_agents_plan_spends_nothing_and_shows_the_real_argv(project):
    result = runner.invoke(app, ["agents", "plan", "claude", "dk.plan", "-m", "impl-mid"])
    assert result.exit_code == 0, result.output
    assert "--output-format json" in result.output
    assert "--model sonnet" in result.output
