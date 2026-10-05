"""The execution half of an adapter: capabilities, headless_invoke, and the ledger.

Until v1.0 an adapter only knew how to WRITE a command file. Every caller that needed to
RUN one hardcoded a particular agent — `dk-swarm` shells `claude -p ... --model sonnet`
(from inside the goose recipe too), and Carbon's speckit-runner shells
`goose run --recipe`. These tests pin the contract that replaces both.
"""

import json
import os
import stat
import subprocess
import sys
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


def test_goose_claims_verified_json_usage():
    """Goose1.50 JSON supplies usage; command result FILE remains primary."""
    assert INTEGRATIONS["goose"]().capabilities.structured_stdout is True


# ---------- the invocation contract ----------

@pytest.mark.parametrize("agent", HEADLESS)
def test_a_headless_agent_builds_a_runnable_argv(project, agent):
    _spec, argv, run = build(agent, "dk-plan", project_root=project, model="impl-mid")
    assert argv.argv, "empty argv"
    assert argv.argv[0] == INTEGRATIONS[agent]().cli_binary
    assert run.agent == agent
    assert run.command == "dk-plan"


@pytest.mark.parametrize("agent", HEADLESS)
def test_the_result_path_reaches_every_agent(project, agent):
    """The result file is the ONE channel that works for all of them, so every invocation
    has to carry the path — natively, as a parameter, or in the prompt."""
    spec, argv, _run = build(agent, "dk-plan", project_root=project)
    blob = " ".join(argv.argv) + (argv.stdin or "") + "".join(argv.prewrite.values())
    assert str(spec.result_path) in blob, f"{agent} was never told where to write its result"


def test_codex_git_writes_are_enabled_only_inside_isolated_execution(
    project, monkeypatch
):
    monkeypatch.delenv("DKIFY_ISOLATED_EXECUTION", raising=False)
    _, local, _ = build("codex", "dk-plan", project_root=project)
    assert local.argv[local.argv.index("-s") + 1] == "workspace-write"

    monkeypatch.setenv("DKIFY_ISOLATED_EXECUTION", "1")
    _, isolated, _ = build("codex", "dk-plan", project_root=project)
    assert isolated.argv[isolated.argv.index("-s") + 1] == "danger-full-access"


@pytest.mark.parametrize("agent", EMIT_ONLY)
def test_an_emit_only_agent_refuses_rather_than_pretending(project, agent):
    with pytest.raises(UnsupportedInvocation, match="emit only"):
        build(agent, "dk-plan", project_root=project)


def test_an_unsupported_constraint_is_refused_not_dropped(project):
    """THE DEFECT. `dk-swarm` writes `--max-budget-usd 10` into a GOOSE recipe. goose has
    no such flag, so the user reads a cap they do not have. A constraint that cannot be
    honoured is refused here, and the caller decides whether to degrade deliberately.
    """
    it = INTEGRATIONS["goose"]()
    spec = InvocationSpec(
        command="dk-plan", body="x", run_id="r", result_path=Path("/tmp/r.json"),
        worktree=WorktreeSpec(name="w"),
    )
    with pytest.raises(UnsupportedInvocation, match="worktree"):
        it.supports(spec)


def test_a_harness_made_worktree_is_accepted_by_an_agent_without_the_flag(project):
    """The refusal is about the FLAG, not about worktrees. Pass a path and it is fine."""
    it = INTEGRATIONS["goose"]()
    spec = InvocationSpec(
        command="dk-plan", body="x", run_id="r", result_path=Path("/tmp/r.json"),
        worktree=WorktreeSpec(name="w", path=Path("/tmp/wt")),
    )
    it.supports(spec)  # does not raise


def test_codex_passes_the_body_on_stdin(project):
    """A 12KB command body as an argv element runs into the platform's argv limit; codex
    documents `-` for exactly this."""
    _spec, argv, _run = build("codex", "dk-plan", project_root=project)
    assert argv.argv[-1] == "-"
    assert argv.stdin and len(argv.stdin) > 1000


def test_goose_runs_its_recipe_not_the_raw_body(project):
    """Goose consumes the selected body through a per-run recipe.
    The recipe carries the mandatory builtin `developer` extension block, without which
    goose has no shell and no file tools and every dk command is a page of instructions
    it cannot act on."""
    _spec, argv, _run = build("goose", "dk-plan", project_root=project)
    joined = " ".join(argv.argv)
    assert "--recipe" in joined
    assert "goose-invocation.yaml" in joined
    assert argv.prewrite


def test_canonical_run_reads_a_legacy_v1_command_body(project):
    canonical = project / ".dk/commands/dk-plan.md"
    legacy = canonical.with_name("dk.plan.md")
    from dkify.scaffold import manifest as mf
    m = mf.load(project)
    m.migrations = []
    mf.save(project, m)
    legacy.write_text("legacy v1 command body sentinel\n")

    spec, argv, run = build(
        "goose", "dk-plan", project_root=project, model="impl-mid"
    )

    assert spec.command == run.command == "dk-plan"
    assert spec.body_override is True
    assert ".goose/recipes/dk-plan.yaml" not in " ".join(argv.argv)
    assert any(
        "legacy v1 command body sentinel" in content
        for content in argv.prewrite.values()
    )


def test_goose_alias_uses_flags_without_rewriting_global_config(project):
    _spec, argv, run = build("goose", "dk-plan", project_root=project, model="impl-mid")
    assert all("goose-invocation.yaml" in path for path in argv.prewrite)
    assert argv.argv[argv.argv.index("--provider") + 1] == "openrouter"
    assert run.model_id == "deepseek/deepseek-v4.1-flash"
    assert run.result["agent_runtime"]["source"] == "alias"


def test_a_missing_canonical_body_names_the_fix(project):
    """`dk-mesh` is in `full`; ask for something the profile does not have."""
    from dkify.config import read_config, write_config
    config = read_config(project)
    config["profile"] = "minimal"
    write_config(project, config)
    with pytest.raises(UnsupportedInvocation, match="profile add"):
        build("claude", "dk-mesh", project_root=project)


# ---------- model aliases ----------

def test_one_alias_becomes_a_different_string_per_agent():
    assert resolve("impl-mid", "claude") == "sonnet"
    assert resolve("impl-premium", "codex") == "gpt-6-astra"
    assert resolve("impl-mid", "codex") == "gpt-5.6-terra"
    assert resolve("docs-cheap", "codex") == "gpt-5.6-luna"
    assert isinstance(resolve("impl-mid", "goose"), GooseProvider)


def test_legacy_seeded_codex_defaults_resolve_to_current_models(tmp_path):
    models = tmp_path / ".dk" / "models.yaml"
    models.parent.mkdir(parents=True)
    models.write_text(
        "models:\n"
        "  impl-premium: {tier: premium, codex: gpt-5}\n"
        "  impl-mid: {tier: mid, codex: gpt-5-codex}\n"
        "  docs-cheap: {tier: cheap, codex: gpt-5-mini}\n"
        "  custom: {tier: mid, codex: gpt-5}\n"
    )

    assert resolve("impl-premium", "codex", tmp_path) == "gpt-6-astra"
    assert resolve("impl-mid", "codex", tmp_path) == "gpt-5.6-terra"
    assert resolve("docs-cheap", "codex", tmp_path) == "gpt-5.6-luna"
    assert resolve("custom", "codex", tmp_path) == "gpt-5"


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


def test_one_bad_row_costs_that_alias_and_not_the_whole_map(project):
    """The behaviour typing this file was waiting on.

    Before collecting mode there were two options and both were wrong. Untyped, a
    bad `tier` was ignored entirely. Typed fail-fast, it would have discarded the
    project's ENTIRE alias map in silence — every `[model:...]` marker resolving to
    a shipped default, no error and no exit code. Now the bad row drops alone.
    """
    (project / ".dk" / "models.yaml").write_text(
        "models:\n"
        "  impl-mid:\n    tier: mid\n    claude: haiku\n"
        "  broken:\n    tier: luxurious\n    claude: opus\n"
    )

    assert resolve("impl-mid", "claude", project) == "haiku", (
        "the good row must survive its neighbour"
    )
    with pytest.raises(UnknownAlias):
        resolve("broken", "claude", project)


def test_a_project_that_only_has_bad_rows_still_gets_the_defaults(project):
    """The whole-file fallback stays for what it was always for: nothing usable."""
    (project / ".dk" / "models.yaml").write_text(
        "models:\n  broken:\n    tier: luxurious\n"
    )
    assert resolve("impl-mid", "claude", project) == "sonnet"


# ---------- the result protocol ----------

def test_the_file_beats_the_sentinel(tmp_path):
    """Order matters: an agent that writes both should be read from the file."""
    rp = tmp_path / "result.json"
    rp.write_text(json.dumps({"ok": True, "summary": "from file"}))
    r = read_result(rp, 'DK_RESULT_V1:{"ok":true,"summary":"from sentinel"}',
                    run_id="r", command="dk-plan")
    assert r.channel == "file"
    assert r.summary == "from file"


def test_the_sentinel_is_a_named_fallback_not_the_mechanism(tmp_path):
    r = read_result(tmp_path / "absent.json",
                    'noise\nDK_RESULT_V1:{"ok":true,"summary":"s"}\nmore noise',
                    run_id="r", command="dk-plan")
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
    r = read_result(tmp_path / "absent.json", stdout, run_id="r", command="dk-plan")
    assert r.summary == "the real one"


def test_artifact_inspection_is_the_last_resort(tmp_path):
    (tmp_path / "plan.md").write_text("# plan")
    r = read_result(tmp_path / "absent.json", "", run_id="r", command="dk-plan",
                    writes=("plan.md", "research.md"), workdir=tmp_path)
    assert r.channel == "artifacts"
    assert [a.path for a in r.artifacts] == ["plan.md"]


def test_reporting_nothing_at_all_is_an_outcome_not_an_exception(tmp_path):
    r = read_result(tmp_path / "absent.json", "", run_id="r", command="dk-plan")
    assert r.outcome == "no_result"
    assert r.channel == "none"


def test_blockers_outrank_a_claimed_success(tmp_path):
    """An agent that says ok:true and then lists blockers has contradicted itself; the
    blockers are the more specific claim."""
    rp = tmp_path / "r.json"
    rp.write_text(json.dumps({"ok": True, "outcome": "done", "blockers": ["needs a schema"]}))
    r = read_result(rp, "", run_id="r", command="dk-plan")
    assert r.outcome == "blocked"
    assert r.ok is False


# ---------- the ledger ----------

def test_the_ledger_records_a_tree_not_a_flat_list(tmp_path):
    """`parent_run_id` is what lets `dk-swarm --resume` ask which workers belonged to
    which wave, instead of grepping /tmp."""
    L = Ledger(tmp_path)
    root = Run(run_id=make_run_id("dk-auto", "claude"), command="dk-auto")
    L.save(root)
    for i in range(3):
        L.save(Run(run_id=f"child-{i}", command="dk-plan", kind="phase",
                   parent_run_id=root.run_id, outcome="done"))
    assert len(L.children(root.run_id)) == 3
    assert L.load(root.run_id)["schema"] == "dk.run.v1"


def test_re_saving_a_run_does_not_duplicate_its_index_row(tmp_path):
    """A run is indexed at start and again at close. Two rows would double every count."""
    L = Ledger(tmp_path)
    run = Run(run_id="r1", command="dk-plan")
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
    rid = make_run_id("dk-plan", "claude")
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

    done = run_headless("claude", "dk-plan", project_root=project, model="impl-mid")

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
    """The difference between a resumable `dk-auto` and one that loses its audit trail in
    memory the way it does today."""
    stub = _stub_agent(project, "import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub))
    )

    done = run_headless("claude", "dk-plan", project_root=project)
    assert done.run.outcome in ("model_error", "no_result")
    stored = Ledger(project).load(done.run.run_id)
    assert stored is not None, "a failed run left no record"
    assert "boom" in (stored["error"] or "")


def test_a_missing_binary_is_reported_not_raised(project, monkeypatch):
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: "definitely-not-installed")
    )
    done = run_headless("claude", "dk-plan", project_root=project)
    assert done.run.outcome == "model_error"
    assert "not on PATH" in done.run.error


# ---------- the CLI ----------

def test_conformance_passes_for_every_registered_agent(project):
    result = runner.invoke(app, ["agents", "conformance"])
    assert result.exit_code == 0, result.output


def test_agents_list_names_the_binary_not_the_key(project):
    result = runner.invoke(app, ["agents", "list"])
    assert result.exit_code == 0
    assert "goose" in result.output
    assert "cursor-agent" not in result.output


def test_agents_plan_spends_nothing_and_shows_the_real_argv(project):
    result = runner.invoke(app, ["agents", "plan", "claude", "dk-plan", "-m", "impl-mid"])
    assert result.exit_code == 0, result.output
    assert "--output-format json" in result.output
    assert "--model sonnet" in result.output


# ---------- #58: a blocker the agent RESOLVED must not cost it the result ----------
#
# `_coerce` downgraded `done` -> `blocked` on a merely NON-EMPTY blockers array. The
# `/dk-implement` skill separately tells agents to log every blocker they hit, resolved
# ones included, so an agent following both instructions in good faith had its verified
# work rolled back and re-dispatched. Twice, in one run, on the reporting project.


def _res(tmp_path, **payload):
    p = tmp_path / "result.json"
    p.write_text(json.dumps({"ok": True, "outcome": "done", "summary": "s", **payload}))
    return read_result(p, "", run_id="r", command="dk-implement")


def test_a_resolved_blocker_does_not_downgrade_done(tmp_path):
    """#58. The exact payload from the report: verified work, one resolved blocker."""
    r = _res(tmp_path, blockers=[
        {"id": "B004", "title": "gate-changed.sh argv bug", "status": "Resolved"},
    ])
    assert r.outcome == "done"
    assert r.ok is True


def test_an_active_blocker_still_downgrades_done(tmp_path):
    """The guard the original code existed for is intact: ok+open blocker is a contradiction."""
    r = _res(tmp_path, blockers=[{"id": "B005", "title": "live verify", "status": "Active"}])
    assert r.outcome == "blocked"
    assert r.ok is False


def test_a_blocker_with_no_status_is_treated_as_active(tmp_path):
    """D021. Absent status means open — 'resolved unless stated' would re-open the hole."""
    r = _res(tmp_path, blockers=[{"id": "B006", "title": "no status field"}])
    assert r.outcome == "blocked"


def test_a_bare_string_blocker_is_treated_as_active(tmp_path):
    """D021. Prose carries no status, so it keeps meaning 'I am stuck'."""
    r = _res(tmp_path, blockers=["B007 waiting on the webhook switchover"])
    assert r.outcome == "blocked"


def test_one_active_blocker_among_resolved_ones_still_downgrades(tmp_path):
    """The test is ANY active blocker, not the first or the last one."""
    r = _res(tmp_path, blockers=[
        {"id": "B008", "title": "fixed in passing", "status": "Resolved"},
        {"id": "B009", "title": "still open", "status": "Active"},
        {"id": "B010", "title": "also fixed", "status": "closed"},
    ])
    assert r.outcome == "blocked"


def test_structured_blockers_are_rendered_not_repred(tmp_path):
    """#58's second defect. `str(dict)` destroyed `status` at the boundary — and
    `record_blockers` wrote that repr verbatim into blockers.md, so nothing downstream
    could read the field the fix above depends on."""
    r = _res(tmp_path, blockers=[
        {"id": "B004", "title": "gate-changed.sh argv bug", "status": "Resolved"},
    ])
    assert r.blockers == ["B004 — gate-changed.sh argv bug (Resolved)"]
    assert "{" not in r.blockers[0], "a Python dict repr reached the blocker record"


def test_an_unrecognised_blocker_shape_keeps_its_data(tmp_path):
    """Forgiving, per `_coerce`'s contract: an odd shape is preserved, not dropped."""
    r = _res(tmp_path, blockers=[{"note": "something else", "status": "Resolved"}])
    assert "something else" in r.blockers[0]
    assert r.outcome == "done"


def test_resolved_blockers_are_still_recorded_for_a_done_task(tmp_path, monkeypatch):
    """D021. Provenance survives the fix: `record_blockers` must not be reachable only
    from the deferred branch, or the notes the skill asks for vanish on success."""
    import subprocess

    from dkify.pipeline.implement import record_blockers

    feature = "001-x"
    (tmp_path / ".dk" / "specs" / feature / "memory").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True)
    record_blockers(tmp_path, feature, ["B004 — argv bug (Resolved)"])
    written = (tmp_path / ".dk" / "specs" / feature / "memory" / "blockers.md").read_text()
    assert "B004" in written and "Resolved" in written
    assert "{" not in written


def test_silent_zero_exit_is_no_result_and_unknown_measurements_stay_unknown(project, monkeypatch):
    stub = _stub_agent(project, "pass\n")
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))
    completed = run_headless("claude", "dk-plan", project_root=project)
    assert completed.run.outcome == "no_result"
    assert completed.run.tokens.prompt is None
    assert completed.run.tokens.completion is None
    assert completed.run.turns is None


# ---------- upgrade adds capability bands a project predates ----------

def test_upgrade_appends_a_missing_alias_without_touching_existing_rows(tmp_path):
    """`init` writes models.yaml only when missing and upgrade never rewrote it, so a
    band added later (`bulk-mechanical`) reached new projects only. An existing project
    kept three tiers, and a `[model:bulk-mechanical]` marker would raise UnknownAlias —
    a hard failure, since resolution never falls back to an agent default.
    """
    from dkify.agents.models import DEFAULT_MODELS, ensure_model_aliases, load_models

    dk = tmp_path / ".dk"
    dk.mkdir()
    (dk / "models.yaml").write_text(
        "models:\n"
        "  impl-premium:\n"
        "    tier: premium\n"
        "    claude: my-own-choice\n"        # a row the project edited by hand
        "    codex: gpt-5.6-terra\n"
    )

    added = ensure_model_aliases(tmp_path)

    # #414: lanes. The pre-3.0 `impl-premium` row answers for `premium`, so no second
    # premium row is added; every other lane is.
    assert "fast" in added and "premium" not in added
    models = load_models(tmp_path)
    assert models["fast"]["tier"] == "bulk"
    # the hand-edited row survives untouched
    assert models["impl-premium"]["claude"] == "my-own-choice"
    assert set(DEFAULT_MODELS) - {"premium"} <= set(models)


def test_appending_aliases_is_idempotent(tmp_path):
    from dkify.agents.models import ensure_model_aliases

    dk = tmp_path / ".dk"
    dk.mkdir()
    (dk / "models.yaml").write_text("models:\n  impl-premium:\n    tier: premium\n")

    first = ensure_model_aliases(tmp_path)
    before = (dk / "models.yaml").read_text()
    second = ensure_model_aliases(tmp_path)

    assert first and not second
    assert (dk / "models.yaml").read_text() == before


def test_an_unparsable_models_file_is_left_alone(tmp_path):
    """A file we cannot parse is a doctor finding, not ours to rewrite."""
    from dkify.agents.models import ensure_model_aliases

    dk = tmp_path / ".dk"
    dk.mkdir()
    broken = "models:\n  - this is not a mapping\n   bad: indent: here\n"
    (dk / "models.yaml").write_text(broken)

    assert ensure_model_aliases(tmp_path) == []
    assert (dk / "models.yaml").read_text() == broken


SECRET_ENV_VALUE = "dk3-Deploy-Secret-Value-99"


def test_a_secret_env_value_never_reaches_the_agent_tails_transcript_or_run_json(
        project, monkeypatch):
    """Hotfix 3 N1: env-value scrubbing on the engine's free-text sinks."""
    monkeypatch.setenv("DEPLOY_API_KEY", SECRET_ENV_VALUE)
    stub = _stub_agent(project, f'''
import sys
print("stdout mentions {SECRET_ENV_VALUE}")
sys.stderr.write("stderr mentions {SECRET_ENV_VALUE}\\n")
sys.exit(3)
''')
    monkeypatch.setattr(
        INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub))
    )
    done = run_headless("claude", "dk-plan", project_root=project)
    L = Ledger(project)
    with L.transcript(done.run.run_id) as tx:
        tx.event("tool_call", output=f"echo {SECRET_ENV_VALUE}", nested={"o": [SECRET_ENV_VALUE]})
    diag = done.run.result["diagnostics"]
    assert "stdout mentions" in diag["stdout_tail"]
    assert SECRET_ENV_VALUE not in diag["stdout_tail"] + diag["stderr_tail"]
    assert SECRET_ENV_VALUE not in L.transcript_path(done.run.run_id).read_text()
    assert SECRET_ENV_VALUE not in L.run_path(done.run.run_id).read_text()
    assert SECRET_ENV_VALUE not in json.dumps(L.load(done.run.run_id))


# ---------- goose's turn caps (#453) ----------
#
# `turn_cap=True` was declared for goose and never passed: `headless_invoke` built no
# `--max-turns` / `--max-tool-repetitions`, so a looping goose run had only the harness
# wall clock to stop it, while the capability table said it would stop sooner.


def _flag(argv: list[str], flag: str) -> str:
    assert flag in argv, f"{flag} missing from {argv}"
    return argv[argv.index(flag) + 1]


def _set_goose_caps(project, **caps):
    import yaml

    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    data.setdefault("execution", {})["goose"] = caps
    path.write_text(yaml.safe_dump(data))


@pytest.mark.parametrize("agent", [k for k in HEADLESS if INTEGRATIONS[k]().capabilities.turn_cap])
def test_an_agent_that_declares_a_turn_cap_passes_one(project, agent):
    """A capability that is declared and never applied is the #453 defect itself."""
    _spec, argv, _run = build(agent, "dk-plan", project_root=project)
    assert "--max-turns" in argv.argv, f"{agent} declares turn_cap but passes no turn limit"


def test_goose_turn_caps_default_when_unset(project):
    from dkify.config.registry import (
        DEFAULT_GOOSE_MAX_TOOL_REPETITIONS,
        DEFAULT_GOOSE_MAX_TURNS,
    )

    # 100, not goose's 1000: the cap has to bite well inside execution.timeout_s (1800s).
    assert (DEFAULT_GOOSE_MAX_TURNS, DEFAULT_GOOSE_MAX_TOOL_REPETITIONS) == (100, 5)
    _spec, argv, _run = build("goose", "dk-plan", project_root=project)
    assert _flag(argv.argv, "--max-turns") == str(DEFAULT_GOOSE_MAX_TURNS)
    assert _flag(argv.argv, "--max-tool-repetitions") == str(DEFAULT_GOOSE_MAX_TOOL_REPETITIONS)


def test_goose_turn_caps_come_from_config_and_show_in_agents_plan(project):
    assert runner.invoke(app, ["config", "set", "execution.goose.max_turns", "42"]).exit_code == 0
    assert runner.invoke(
        app, ["config", "set", "execution.goose.max_tool_repetitions", "3"]).exit_code == 0
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0

    _spec, argv, _run = build("goose", "dk-plan", project_root=project)
    assert _flag(argv.argv, "--max-turns") == "42"
    assert _flag(argv.argv, "--max-tool-repetitions") == "3"

    shown = runner.invoke(app, ["agents", "plan", "goose", "dk-plan", "--budget", "2"])
    assert shown.exit_code == 0, shown.output
    line = " ".join(shown.output.split())  # rich wraps at the terminal width
    assert "--max-turns 42" in line
    assert "--max-tool-repetitions 3" in line


@pytest.mark.parametrize("key", ["max_turns", "max_tool_repetitions"])
@pytest.mark.parametrize("bad", [0, -1, "ten"])
def test_the_registry_refuses_an_invalid_goose_turn_cap(project, key, bad):
    _set_goose_caps(project, **{key: bad})
    result = runner.invoke(app, ["config", "validate"])
    assert result.exit_code != 0 and key in result.output

    # The dispatch path reads leniently and falls back to the default rather than passing
    # goose a value it would reject — `validate` (and doctor's DK006) is what reports it.
    from dkify.config.registry import (
        DEFAULT_GOOSE_MAX_TOOL_REPETITIONS,
        DEFAULT_GOOSE_MAX_TURNS,
    )

    _spec, argv, _run = build("goose", "dk-plan", project_root=project)
    default = {"max_turns": DEFAULT_GOOSE_MAX_TURNS,
               "max_tool_repetitions": DEFAULT_GOOSE_MAX_TOOL_REPETITIONS}[key]
    assert _flag(argv.argv, "--" + key.replace("_", "-")) == str(default)


# ---------- the pre-3.0 `goose.max_turns` key (#453 review) ----------
#
# Older scaffolds wrote an untyped `goose.max_turns` that nothing read. Someone who set it
# expected a cap; until `upgrade` moves it, it is honoured (with a deprecation line).


def _set_legacy_goose(project, value, comment: str = ""):
    import yaml

    path = project / ".dk" / "config.yaml"
    data = yaml.safe_load(path.read_text())
    data["goose"] = {"provider": None, "model": None, "max_turns": value}
    path.write_text(comment + yaml.safe_dump(data))
    return path


def test_a_legacy_goose_max_turns_is_honoured_with_a_deprecation_warning(project, capsys):
    from dkify.agents.goose import turn_caps

    _set_legacy_goose(project, 25)
    assert turn_caps(project)[0] == 25
    err = capsys.readouterr().err
    assert "goose.max_turns is deprecated" in err and "execution.goose.max_turns" in err

    _spec, argv, _run = build("goose", "dk-plan", project_root=project)
    assert _flag(argv.argv, "--max-turns") == "25"


def test_execution_goose_max_turns_wins_over_the_legacy_key(project, capsys):
    from dkify.agents.goose import turn_caps

    _set_legacy_goose(project, 25)
    assert runner.invoke(app, ["config", "set", "execution.goose.max_turns", "40"]).exit_code == 0
    capsys.readouterr()
    assert turn_caps(project)[0] == 40
    assert "deprecated" not in capsys.readouterr().err


def test_a_legacy_null_goose_max_turns_is_ignored(project, capsys):
    from dkify.agents.goose import turn_caps
    from dkify.config.registry import DEFAULT_GOOSE_MAX_TURNS

    _set_legacy_goose(project, None)
    assert turn_caps(project)[0] == DEFAULT_GOOSE_MAX_TURNS
    assert "deprecated" not in capsys.readouterr().err


def test_upgrade_moves_a_legacy_goose_max_turns_and_check_reports_it_first(project):
    import yaml

    path = _set_legacy_goose(project, 25, comment="# kept: a person wrote this\n")
    before = path.read_text()

    check = runner.invoke(app, ["upgrade", "--check"])
    assert "would migrate goose.max_turns: 25 -> execution.goose.max_turns" in " ".join(
        check.output.split())
    assert check.exit_code == 1
    assert path.read_text() == before, "--check writes nothing"

    done = runner.invoke(app, ["upgrade"])
    assert done.exit_code == 0, done.output
    assert "migrated goose.max_turns: 25 -> execution.goose.max_turns" in " ".join(
        done.output.split())
    text = path.read_text()
    assert "# kept: a person wrote this" in text, "the comment-preserving writer is used"
    data = yaml.safe_load(text)
    assert data["execution"]["goose"]["max_turns"] == 25
    assert "max_turns" not in data["goose"]
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0

    again = runner.invoke(app, ["upgrade", "--check"])
    assert "migrate" not in again.output


def test_upgrade_drops_a_legacy_null_goose_max_turns(project):
    import yaml

    path = _set_legacy_goose(project, None)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert "would migrate goose.max_turns: null -> dropped" in " ".join(check.output.split())
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    data = yaml.safe_load(path.read_text())
    assert "max_turns" not in data["goose"]
    assert "goose" not in (data.get("execution") or {})


@pytest.mark.parametrize("existing", [None, "fast"])
def test_upgrade_migrates_into_an_execution_goose_that_is_null_or_not_a_mapping(
        project, existing):
    """Bugbot on #455: `setdefault` kept a null `execution.goose`, and the membership test
    after it raised TypeError, aborting both `upgrade` and `upgrade --check`."""
    import yaml

    path = _set_legacy_goose(project, 25)
    data = yaml.safe_load(path.read_text())
    data.setdefault("execution", {})["goose"] = existing
    path.write_text(yaml.safe_dump(data))

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exception is None or isinstance(check.exception, SystemExit), check.exception
    assert "would migrate goose.max_turns: 25 -> execution.goose.max_turns" in " ".join(
        check.output.split())
    assert check.exit_code == 1

    done = runner.invoke(app, ["upgrade"])
    assert done.exception is None or isinstance(done.exception, SystemExit), done.exception
    assert done.exit_code == 0, done.output
    data = yaml.safe_load(path.read_text())
    assert data["execution"]["goose"] == {"max_turns": 25}
    assert "max_turns" not in data["goose"]


# ---------- claude: a headless run is a worker, not the developer's session (DKOSPLAT-83) ----------
#
# A bare `claude -p` loads the user scope: `~/.claude` settings with their plugins and hooks,
# user MCP servers, and the account's claude.ai connectors. On the machine this was found on
# (Claude Code 2.1.289) a worker saw 24 MCP servers, 9 plugins and 142 tools, google-docs
# `delete-doc` among them, while running with --dangerously-skip-permissions. Only the
# project's own config may load: project and local settings carry dkify's plan gate and tag
# hooks, and the project `.mcp.json` carries the dkify and pack servers.


@pytest.mark.parametrize("kwargs", [
    {},
    {"model": "fast", "budget_usd": 1.0},
    {"resume_token": "sess-1"},
    {"worktree": WorktreeSpec(name="w")},
], ids=["plain", "model+budget", "resume", "native-worktree"])
def test_a_claude_headless_run_loads_only_the_projects_own_config(project, kwargs):
    _spec, argv, _run = build("claude", "dk-plan", project_root=project, **kwargs)
    mcp = project / ".mcp.json"
    assert mcp.is_file(), "init registers dkify's MCP server in the project .mcp.json"

    assert _flag(argv.argv, "--setting-sources") == "project,local"
    assert "--strict-mcp-config" in argv.argv
    assert _flag(argv.argv, "--mcp-config") == str(mcp.absolute())
    assert argv.env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1"


def test_claude_mcp_config_cannot_swallow_the_prompt_or_another_argument(project):
    """`--mcp-config <configs...>` is variadic: every bare word after it is read as one more
    config file. The prompt is positional, so it has to come first, and the next thing after
    the path has to be an option."""
    _spec, argv, _run = build("claude", "dk-plan", project_root=project,
                              model="fast", budget_usd=1.0, resume_token="sess-1")
    at = argv.argv.index("--mcp-config")
    assert argv.argv[1] == "-p" and at > 2, "the prompt must precede --mcp-config"
    following = argv.argv[at + 2:]
    assert not following or following[0].startswith("--"), following[:1]


def test_without_a_project_mcp_json_a_claude_run_gets_no_mcp_server_at_all(project):
    (project / ".mcp.json").unlink()
    _spec, argv, _run = build("claude", "dk-plan", project_root=project)
    assert "--strict-mcp-config" in argv.argv
    assert "--mcp-config" not in argv.argv
    assert _flag(argv.argv, "--setting-sources") == "project,local"


@pytest.mark.parametrize("cwd", [None, Path(".")], ids=["no-cwd", "relative-cwd"])
def test_the_claude_mcp_config_is_the_file_where_the_process_runs(tmp_path, monkeypatch, cwd):
    """An absolute path: claude would resolve a relative one against its own cwd, and the
    process inherits ours when the spec names none."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".mcp.json").write_text('{"mcpServers": {}}\n')
    spec = InvocationSpec(command="dk-plan", body="x", run_id="r",
                          result_path=tmp_path / "result.json", cwd=cwd)
    argv = INTEGRATIONS["claude"]().headless_invoke(spec)
    assert _flag(argv.argv, "--mcp-config") == str(Path.cwd() / ".mcp.json")


def test_the_claude_isolation_reaches_the_process(project, monkeypatch):
    """Asserted on what the child received. The env reaches it through `child_environment`,
    which a test of `headless_invoke` alone never exercises, and it beats an inherited value."""
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    seen = project / "seen.json"
    stub = _stub_agent(project, f'''
import json, os, sys
json.dump({{"argv": sys.argv[1:],
           "auto_memory": os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY")}},
          open({str(seen)!r}, "w"))
''')
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(stub)))

    run_headless("claude", "dk-plan", project_root=project)

    got = json.loads(seen.read_text())
    assert got["auto_memory"] == "1"
    assert _flag(got["argv"], "--setting-sources") == "project,local"
    assert "--strict-mcp-config" in got["argv"]
    assert _flag(got["argv"], "--mcp-config") == str((project / ".mcp.json").absolute())


# ---------- claude: the oldest CLI a headless run will start (DKOSPLAT-83) ----------
#
# The isolation flags above are unsafe on an older Claude Code. Before 2.1.101 a
# `--setting-sources` without `user` made cleanup ignore `cleanupPeriodDays` and delete
# conversation history older than 30 days; before 2.1.221 `--mcp-config` servers were not
# connected for the first `-p` turn. [LOUD]: such a run is refused before anything starts,
# never launched with weaker isolation.


def _versioned_claude(tmp_path: Path, monkeypatch, version_line: str, *, rc: int = 0):
    """A `claude` that answers `--version` and otherwise records that it was run."""
    probes, ran = tmp_path / "version-probes", tmp_path / "ran"
    path = tmp_path / "claude-versioned"
    path.write_text(f"""#!{sys.executable}
import sys
if sys.argv[1:] == ["--version"]:
    open({str(probes)!r}, "a").write("probe\\n")
    print({version_line!r})
    sys.exit({rc})
open({str(ran)!r}, "a").write("run\\n")
""")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary", property(lambda self: str(path)))
    return probes, ran


@pytest.mark.parametrize("version, reasons", [
    ("1.0.60 (Claude Code)", ("conversation history", "--mcp-config")),
    ("2.1.100 (Claude Code)", ("conversation history", "--mcp-config")),
    ("2.1.101 (Claude Code)", ("--mcp-config",)),
    ("2.1.220 (Claude Code)", ("--mcp-config",)),
])
def test_an_old_claude_cli_is_refused_before_anything_starts(
        project, tmp_path, monkeypatch, real_claude_version_probe, version, reasons):
    _probes, ran = _versioned_claude(tmp_path, monkeypatch, version)
    with pytest.raises(UnsupportedInvocation) as refused:
        run_headless("claude", "dk-plan", project_root=project)
    message = str(refused.value)
    assert version.split()[0] in message and "2.1.221" in message
    for reason in reasons:
        assert reason in message
    if "conversation history" not in reasons:
        assert "conversation history" not in message, "only the hazards this version has"
    assert "claude update" in message
    assert not ran.exists(), "an old CLI must not be launched with weaker isolation either"
    assert not (project / ".dk/runs").exists(), "refused before a record exists"


@pytest.mark.parametrize("version", ["2.1.221 (Claude Code)", "2.1.289 (Claude Code)", "3.0.0"])
def test_the_floor_and_newer_claude_clis_run(
        project, tmp_path, monkeypatch, real_claude_version_probe, version):
    _probes, ran = _versioned_claude(tmp_path, monkeypatch, version)
    run_headless("claude", "dk-plan", project_root=project)
    assert ran.exists()


@pytest.mark.parametrize("output", ["Claude Code", "", "v-next (Claude Code)"])
def test_an_unparseable_claude_version_is_refused(
        project, tmp_path, monkeypatch, real_claude_version_probe, output):
    _probes, ran = _versioned_claude(tmp_path, monkeypatch, output)
    with pytest.raises(UnsupportedInvocation, match="not a version") as refused:
        run_headless("claude", "dk-plan", project_root=project)
    assert "2.1.221" in str(refused.value) and "claude update" in str(refused.value)
    assert not ran.exists()


def test_a_failing_claude_version_probe_is_refused_not_trusted(
        project, tmp_path, monkeypatch, real_claude_version_probe):
    """A probe that did not run printed nothing, and nothing is not a pass."""
    _probes, ran = _versioned_claude(tmp_path, monkeypatch, "2.1.289 (Claude Code)", rc=3)
    with pytest.raises(UnsupportedInvocation, match="did not run"):
        run_headless("claude", "dk-plan", project_root=project)
    assert not ran.exists()


def test_the_claude_version_is_probed_once_per_process(
        project, tmp_path, monkeypatch, real_claude_version_probe):
    probes, ran = _versioned_claude(tmp_path, monkeypatch, "2.1.289 (Claude Code)")
    run_headless("claude", "dk-plan", project_root=project)
    run_headless("claude", "dk-plan", project_root=project)
    assert ran.read_text().count("run") == 2
    assert probes.read_text().count("probe") == 1


def test_building_a_claude_argv_never_probes_the_cli(
        project, tmp_path, monkeypatch, real_claude_version_probe):
    """`--dry-run`, `agents plan` and CI's argv check build on machines with no claude."""
    probes, _ran = _versioned_claude(tmp_path, monkeypatch, "2.1.100 (Claude Code)")
    build("claude", "dk-plan", project_root=project)
    assert runner.invoke(app, ["agents", "plan", "claude", "dk-plan"]).exit_code == 0
    assert not probes.exists()


def test_a_missing_claude_is_still_reported_not_refused(
        project, monkeypatch, real_claude_version_probe):
    monkeypatch.setattr(INTEGRATIONS["claude"], "cli_binary",
                        property(lambda self: "definitely-not-installed"))
    done = run_headless("claude", "dk-plan", project_root=project)
    assert done.run.outcome == "model_error"
    assert "not on PATH" in done.run.error
