"""Executable tags, and efficiency budgets.

`tags.md` has always opened with: *"One tag per constraint. If you can't write a test for
it, it's not a tag — it's a guideline. Tags are enforced at CI."*

None of it was true. The `Enforcement` column was prose DESCRIBING a check; no such check
was ever generated. Nothing read tag semantics. The CI workflow dkify installs contained
zero tag references. Propagation was `awk … | head -20`, which dropped every tag past
about the fifteenth.
"""

import json
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.tags import TAGS_REL, load_tags, validate
from dkify.tags.budgets import BudgetExceeded, check_spend, clamp_model, max_workers, score_run
from dkify.tags.check import run_tags
from dkify.tags.migrate import parse_markdown_tags
from dkify.tags.model import Budget, Enforcement, Scope, Tag, TagFile
from tests.claude_log_fixtures import CONTENT, IN_RUN, SESSION, _bash, _claude_log, _read

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "t", "--ai", "claude", "--no-git", "--profile", "dev"]
    ).exit_code == 0
    for k, v in (("user.email", "t@e.com"), ("user.name", "T")):
        subprocess.run(["git", "config", k, v], cwd=tmp_path, capture_output=True)
    return tmp_path


def _write_tags(project, tags: list[dict], budgets: list[dict] | None = None) -> None:
    (project / TAGS_REL).write_text(
        yaml.dump({"version": 1, "tags": tags, "budgets": budgets or []})
    )


NOLOG = {
    "id": "NOLOG", "title": "No secrets in logs", "active": True, "severity": "error",
    "scope": {"include": ["src/**/*.py"], "exclude": ["**/tests/**"]},
    "enforce": [{
        "kind": "grep",
        "pattern": r"log\w*\.\w+\([^)]*api_key",
        "must": "absent",
        "message": "a credential-shaped identifier appears inside a log call",
    }],
    "guidance": "Redact before logging.",
}


# ---------- the rule the system stated and could not keep ----------

def test_a_tag_with_no_runnable_check_is_refused():
    """`tags.md` says "if you can't write a test for it, it's not a tag". This is where
    that stops being a sentence in a header."""
    _tf, problems = validate({"tags": [{"id": "VIBES", "title": "Code should feel nice"}]})
    assert any("declares no enforcement" in p for p in problems)
    assert any("guideline" in p for p in problems)


def test_an_unknown_check_kind_is_refused():
    _tf, problems = validate({"tags": [{"id": "X", "title": "t",
                                        "enforce": [{"kind": "vibes"}]}]})
    assert any("kind" in p for p in problems)


def test_a_grep_check_without_a_pattern_is_refused():
    _tf, problems = validate({"tags": [{"id": "X", "title": "t",
                                        "enforce": [{"kind": "grep"}]}]})
    assert any("needs a pattern" in p for p in problems)


def test_a_duplicate_tag_id_is_refused():
    row = {"id": "X", "title": "t", "enforce": [{"kind": "command", "run": "true"}]}
    _tf, problems = validate({"tags": [row, dict(row)]})
    assert any("more than once" in p for p in problems)


def test_the_shipped_tags_file_validates():
    from pathlib import Path

    data = yaml.safe_load(Path("templates/scaffold/tags.yaml").read_text())
    _tf, problems = validate(data)
    assert problems == []


# ---------- scope matching ----------

@pytest.mark.parametrize(
    "path,expected",
    [("src/a.py", True), ("src/deep/b.py", True), ("src/tests/c.py", False),
     ("docs/a.py", False), ("src/a.ts", False), ("src/x/tests/y/d.py", False)],
)
def test_globs_span_directories_the_way_developers_expect(path, expected):
    """NOT fnmatch. It treats `**` as a single `*` and lets `*` cross `/`, so
    `src/**/*.py` would MISS `src/a.py` while `src/*.py` would MATCH
    `src/deep/nested/a.py`. A scope that silently matches nothing produces a tag whose
    checks never run and which therefore always passes — the exact failure being fixed.
    """
    scope = Scope(include=("src/**/*.py",), exclude=("**/tests/**",))
    assert scope.matches(path) is expected


# ---------- running the checks ----------

def test_a_violation_is_caught_and_the_file_is_named(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [NOLOG])

    results = run_tags(load_tags(project), project)
    fail = [r for r in results if r.status == "fail"]
    assert len(fail) == 1
    assert fail[0].files == ["src/a.py"]
    assert "credential-shaped" in fail[0].message


def test_an_excluded_file_is_not_a_violation(project):
    (project / "src" / "tests").mkdir(parents=True)
    (project / "src" / "tests" / "t.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [NOLOG])
    assert not [r for r in run_tags(load_tags(project), project) if r.status == "fail"]


def test_an_inactive_tag_does_not_run(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [{**NOLOG, "active": False}])
    assert run_tags(load_tags(project), project) == []


def test_a_manual_check_is_a_skip_not_a_pass(project):
    """Migration debt has to be visible. A tag nobody has written a check for looking
    green forever is the state this module exists to end."""
    _write_tags(project, [{
        "id": "OLD", "title": "inherited", "active": True,
        "enforce": [{"kind": "manual", "note": "Grep log statements for key patterns"}],
    }])
    results = run_tags(load_tags(project), project)
    assert [r.status for r in results] == ["skip"]
    assert "Grep log statements" in results[0].message


def test_no_in_scope_files_is_a_skip_not_a_pass(project):
    """`--changed` narrows the file set. Reporting "no in-scope files" as green would let
    a hook that touched one unrelated file claim the whole tag verified."""
    _write_tags(project, [NOLOG])
    results = run_tags(load_tags(project), project, changed=["README.md"])
    assert [r.status for r in results] == ["skip"]
    assert "no in-scope files" in results[0].message


def test_a_command_check_runs(project):
    _write_tags(project, [{"id": "OK", "title": "t", "active": True,
                           "enforce": [{"kind": "command", "run": "true"}]}])
    assert [r.status for r in run_tags(load_tags(project), project)] == ["pass"]

    _write_tags(project, [{"id": "NO", "title": "t", "active": True,
                           "enforce": [{"kind": "command", "run": "false"}]}])
    assert [r.status for r in run_tags(load_tags(project), project)] == ["fail"]


def test_a_scoped_command_check_with_no_in_scope_files_skips(project):
    """A plan-activated tag whose command targets files a later task has not written
    yet (`pytest tests/test_x.py`, `mypy --strict`) must not BLOCK an edit to
    something outside its scope — see #290."""
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text("x = 1\n")
    _write_tags(project, [{
        "id": "TYPED", "title": "t", "active": True,
        "scope": {"include": ["src/**/*.py"]},
        "enforce": [{"kind": "command", "run": "false"}],
    }])
    results = run_tags(load_tags(project), project, changed=["README.md"])
    assert [r.status for r in results] == ["skip"]
    assert "no in-scope files" in results[0].message


def test_a_scoped_command_check_with_an_in_scope_file_runs(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text("x = 1\n")
    _write_tags(project, [{
        "id": "TYPED", "title": "t", "active": True,
        "scope": {"include": ["src/**/*.py"]},
        "enforce": [{"kind": "command", "run": "false"}],
    }])
    results = run_tags(load_tags(project), project, changed=["src/a.py"])
    assert [r.status for r in results] == ["fail"]


def test_a_bad_regex_fails_rather_than_crashing(project):
    _write_tags(project, [{"id": "X", "title": "t", "active": True,
                           "enforce": [{"kind": "grep", "pattern": "([", "must": "absent"}]}])
    results = run_tags(load_tags(project), project)
    assert results[0].status == "fail"
    assert "bad pattern" in results[0].message


def test_vendored_directories_are_never_walked(project):
    """Reading a `.venv` for a credential-shaped string finds one in somebody else's
    package and reports it as this project's defect."""
    (project / ".venv" / "lib").mkdir(parents=True)
    (project / ".venv" / "lib" / "x.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [{**NOLOG, "scope": {"include": ["**/*.py"]}}])
    assert not [r for r in run_tags(load_tags(project), project) if r.status == "fail"]


# ---------- the CLI ----------

def test_tag_check_exits_non_zero_on_an_error_violation(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [NOLOG])
    result = runner.invoke(app, ["tag", "check"])
    assert result.exit_code == 1
    assert "NOLOG" in result.output
    assert "Redact before logging" in result.output, "the guidance was not surfaced"


def test_a_warn_severity_violation_does_not_fail_the_command(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [{**NOLOG, "severity": "warn"}])
    assert runner.invoke(app, ["tag", "check"]).exit_code == 0


def test_tag_check_changed_scopes_to_the_diff(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('logger.info(f"key={api_key}")\n')
    _write_tags(project, [NOLOG])
    subprocess.run(["git", "add", "-A"], cwd=project, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=project, capture_output=True)

    # Committed and unchanged: the whole-tree run still fails, the changed-only run does not.
    assert runner.invoke(app, ["tag", "check"]).exit_code == 1
    assert runner.invoke(app, ["tag", "check", "--changed"]).exit_code == 0


def test_tag_check_json_is_machine_readable(project):
    import json

    _write_tags(project, [NOLOG])
    result = runner.invoke(app, ["tag", "check", "--json"])
    assert json.loads(result.output.strip())[0]["tag"] == "NOLOG"


def test_lint_counts_the_checks_nobody_has_written(project):
    _write_tags(project, [{"id": "OLD", "title": "t", "active": True,
                           "enforce": [{"kind": "manual", "note": "someday"}]}])
    result = runner.invoke(app, ["tag", "check", "--lint"])
    assert "still `manual`" in result.output


def test_tag_list_flags_a_manual_only_tag(project):
    _write_tags(project, [{"id": "OLD", "title": "t", "active": True,
                           "enforce": [{"kind": "manual", "note": "someday"}]}])
    result = runner.invoke(app, ["tag", "list"])
    assert result.exit_code == 0
    assert "manual only" in result.output


# ---------- migration ----------

def test_the_markdown_table_is_parsed_into_placeholders(project):
    (project / ".dk" / "memory" / "tags.md").write_text(
        "## Active Tags\n\n"
        "| Tag | Principle | Enforcement |\n|---|---|---|\n"
        "| `[NOLOG]` | No secrets in logs | Grep log statements for key patterns |\n\n"
        "## Available Tags\n\n"
        "| `[RBAC]` | Endpoints assert a role | Middleware test |\n"
    )
    (project / TAGS_REL).unlink()
    result = runner.invoke(app, ["tag", "migrate"])
    assert result.exit_code == 0, result.output

    data = yaml.safe_load((project / TAGS_REL).read_text())
    by_id = {t["id"]: t for t in data["tags"]}
    assert by_id["NOLOG"]["active"] is True
    assert by_id["RBAC"]["active"] is False
    # The prose is PRESERVED as a manual note, not promoted to a passing check.
    assert by_id["NOLOG"]["enforce"][0]["kind"] == "manual"
    assert "Grep log statements" in by_id["NOLOG"]["enforce"][0]["note"]


def test_migration_never_overwrites_a_tag_already_converted(project):
    _write_tags(project, [NOLOG])
    (project / ".dk" / "memory" / "tags.md").write_text(
        "## Active Tags\n\n| `[NOLOG]` | Old title | Old prose |\n"
    )
    runner.invoke(app, ["tag", "migrate"])
    data = yaml.safe_load((project / TAGS_REL).read_text())
    kinds = {c["kind"] for t in data["tags"] if t["id"] == "NOLOG" for c in t["enforce"]}
    assert kinds == {"grep"}, "a hand-written check was clobbered by the migrator"


def test_render_writes_a_marker_spliced_human_view(project):
    _write_tags(project, [NOLOG])
    md = project / ".dk" / "memory" / "tags.md"
    md.write_text("# Our tags\n\nTeam notes we wrote by hand.\n")
    assert runner.invoke(app, ["tag", "render"]).exit_code == 0
    body = md.read_text()
    assert "Team notes we wrote by hand." in body
    assert "[NOLOG]" in body
    assert body.count("dk:generated:begin") == 1


# ---------- efficiency budgets ----------

def test_a_model_tier_ceiling_refuses_rather_than_silently_overriding():
    """A `[model:x]` marker that breaks the ceiling is an ERROR. The marker exists so a
    human can make a deliberate choice; letting it quietly exceed a stated ceiling makes
    the ceiling meaningless."""
    tf = TagFile(budgets=[Budget(id="MDLFL", title="t", enforcement="hard",
                                 routing={"docs": {"max_tier": "cheap"}})])
    assert clamp_model(tf, "docs", "docs-cheap", "cheap") == "docs-cheap"
    with pytest.raises(BudgetExceeded, match="capped at cheap"):
        clamp_model(tf, "docs", "impl-premium", "premium")


def test_a_model_tier_floor_refuses_too():
    tf = TagFile(budgets=[Budget(id="MDLFL", title="t", enforcement="hard",
                                 routing={"code": {"min_tier": "mid"}})])
    with pytest.raises(BudgetExceeded, match="at least mid"):
        clamp_model(tf, "code", "docs-cheap", "cheap")


def test_the_parallelism_cap_is_configuration_not_a_prompt_sentence():
    tf = TagFile(budgets=[Budget(id="PARLL", title="t", enforcement="hard",
                                 limits={"max_workers": 4})])
    assert max_workers(tf, 8) == 4
    assert max_workers(tf, 2) == 2


def test_a_run_over_the_per_run_ceiling_warns_but_proceeds(project):
    """`budget_usd_per_run` is usage guidance, not a hard stop. Budget cannot be
    delegated across the seven CLIs (only claude has a flag), so check_spend
    surfaces the breach to stderr and lets the run proceed; the leaderboard carries
    the real figure."""
    _write_tags(project, [], [{"id": "SPEND", "title": "ceiling", "enforcement": "hard",
                               "limits": {"usd_per_run": 5.0}}])
    tf = load_tags(project)
    check_spend(project, tf, estimate_usd=4.0)          # under: fine, no warning
    check_spend(project, tf, estimate_usd=9.0)          # over: warns, does not raise
    assert True  # if we got here the run proceeds


def test_a_scored_budget_does_not_pretend_to_be_hard(project):
    """You cannot hard-block a model mid-turn from a config file, and claiming otherwise
    would repeat the mistake the old Enforcement column made."""
    tf = load_tags(project)
    scored = {b.id for b in tf.budgets if b.enforcement == "scored"}
    assert {"CTXBG", "REREAD"} <= scored
    hard = {b.id for b in tf.budgets if b.enforcement == "hard"}
    assert {"SPEND", "MDLFL", "PARLL"} <= hard


# ---------- the bindings ----------

def test_the_generated_ci_actually_gates_on_tags(project):
    """The generated workflow contained ZERO tag references, while tags.md claimed "Tags
    are enforced at CI"."""
    ci = (project / ".github" / "workflows" / "ci.yml")
    if not ci.exists():
        pytest.skip("this project scaffolded without the CI workflow")
    assert "dkify tag check" in ci.read_text()


def test_a_per_change_hook_is_installed(project):
    """`plan-before-edit.sh` passes if ANY plan file exists anywhere, so it passes forever
    after `/dk-specify` runs once — for every file, in every feature."""
    hook = project / ".claude" / "hooks" / "tag-check.sh"
    assert hook.is_file()
    body = hook.read_text()
    assert "--changed" in body
    assert "do not switch a tag off to land work" in body

    settings = (project / ".claude" / "settings.json").read_text()
    assert "PostToolUse" in settings
    assert "tag-check.sh" in settings


def test_tags_yaml_is_seeded_and_survives_an_upgrade(project):
    assert (project / TAGS_REL).is_file()
    (project / TAGS_REL).write_text(yaml.dump({"version": 1, "tags": [NOLOG]}))
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    data = yaml.safe_load((project / TAGS_REL).read_text())
    assert [t["id"] for t in data["tags"]] == ["NOLOG"], "a retuned tags.yaml was overwritten"


# ---------- the pattern that ships, and the one way around it ----------

def test_a_line_that_names_its_allowance_is_not_a_violation(project):
    """`dk:allow <TAG>` on the line. The marker names the tag, so an allowance for one
    constraint cannot cover another, and it sits where the exception is made."""
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text(
        'log.info(api_key)  # dk:allow NOLOG the CLI prints the credential on purpose\n'
    )
    _write_tags(project, [NOLOG])
    assert not [r for r in run_tags(load_tags(project), project) if r.status == "fail"]


def test_an_allowance_for_another_tag_does_not_carry(project):
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text('log.info(api_key)  # dk:allow TYPED\n')
    _write_tags(project, [NOLOG])
    fail = [r for r in run_tags(load_tags(project), project) if r.status == "fail"]
    assert fail and fail[0].files == ["src/a.py"]


@pytest.mark.parametrize(
    "line, leaks",
    [
        ('logging.info("k=%s", api_key)', True),      # stdlib logger — the miss that started this
        ("print(credential.token)", True),
        ("console.log({ token })", True),
        ('logger.info(headers["Authorization"])', True),
        ('log.debug(f"token={token}")', True),
        ('log.warn("Missing authorization token")', False),   # prose
        ('console.print("[red]No token given.[/red]")', False),
        ("def _login_api_key(token, org):", False),           # not a log call
        ('logger.info("rotated password for %s", role)', False),
    ],
)
def test_the_shipped_nolog_pattern_flags_values_not_prose(project, line, leaks):
    """The scaffold's NOLOG once matched any log call whose text contained the word
    `token`, so every "invalid token" message was a finding and nobody activated it.
    It now matches a credential-shaped identifier used as a VALUE."""
    data = yaml.safe_load((project / TAGS_REL).read_text())
    for tag in data["tags"]:
        if tag["id"] == "NOLOG":
            tag["active"] = True
    (project / TAGS_REL).write_text(yaml.dump(data, sort_keys=False))
    (project / "src").mkdir(exist_ok=True)
    (project / "src" / "a.py").write_text(line + "\n")
    fail = [r for r in run_tags(load_tags(project), project, only=["NOLOG"]) if r.status == "fail"]
    assert bool(fail) is leaks


# ---------- applies_to: which commands a budget governs (T041 / FR-010) ----------
#
# `applies_to` was parsed into `Budget` and read by nothing, while the SHIPPED
# `tags.yaml` set it to `[dk-implement, dk-auto, dk-swarm]` on CTXBG. That is the
# expensive kind of dead config: not an absence, a wrong answer. A project author
# scoping a budget to three commands got it applied to all of them, silently.

def _budget(**kw):
    return TagFile(budgets=[Budget(id="PARLL", title="t", enforcement="hard",
                                   limits={"max_workers": 4}, **kw)])


def test_a_budget_scoped_to_other_commands_does_not_apply():
    tf = _budget(applies_to=("dk-implement", "dk-swarm"))
    assert max_workers(tf, 8, command="dk-specify") == 8


def test_a_budget_scoped_to_this_command_applies():
    tf = _budget(applies_to=("dk-implement", "dk-swarm"))
    assert max_workers(tf, 8, command="dk-swarm") == 4


def test_a_budget_with_no_applies_to_governs_every_command():
    """The default has to stay "everything", or enforcing this key would quietly
    switch off every budget in every tags.yaml that never mentioned it."""
    tf = _budget()
    assert max_workers(tf, 8, command="dk-specify") == 4


def test_an_unknown_command_does_not_skip_the_budget():
    """`command=None` means the caller does not know, not that nothing is running.

    Skipping on a maybe is the worse of the two failures: it turns a stated ceiling
    off for every path that has not been taught to pass its command yet.
    """
    tf = _budget(applies_to=("dk-implement",))
    assert max_workers(tf, 8) == 4


def test_the_retired_dotted_spelling_still_matches():
    """`applies_to` is hand-written in tags.yaml; the command id comes from a run
    record. Two sources with no reason to agree on spelling."""
    tf = _budget(applies_to=("dk.implement",))
    assert max_workers(tf, 8, command="dk-implement") == 4
    assert max_workers(tf, 8, command="/dk-implement") == 4


def test_a_misspelled_applies_to_narrows_the_budget_and_does_not_raise():
    """A typo in a budget's scope must not break the run it was measuring."""
    tf = _budget(applies_to=("dk-implment",))
    assert max_workers(tf, 8, command="dk-implement") == 8


# ---------- scored budgets measure the agent's own tool calls (DKOSPLAT-87) ----------
#
# `score_run` counted `tool_call` events in the LEDGER transcript. The core ledger never
# writes one (SC-013: its vocabulary is the run's lifecycle), so CTXBG and REREAD scored
# every real run 0, and these tests passed only because they wrote that event by hand.
# The source is now the agent's own record of its calls: Claude Code's session log, dkd's
# transcript. No record, no number: `unmeasured` with the reason and None counts, never a
# 0 that reads as "read nothing". [LOUD]
#
# The session-log builder (`_claude_log`, `_read`, `_bash`) lives in
# `tests/claude_log_fixtures.py`, shared with the compaction reader's tests. [NODUP]


def _ledger_run(root, run_id="r1", *, agent="claude", command="dk-implement",
                session=SESSION):
    """A finished run as `run_headless` records it: claude's envelope `session_id` is
    `session_token`, inside a 10:00-10:30 window."""
    from datetime import datetime

    from dkify.ledger import Ledger, Run

    Ledger(root).save(Run(
        run_id=run_id, command=command, kind="task", agent=agent, outcome="done",
        started_at=datetime.fromisoformat("2026-10-05T10:00:00+00:00"),
        ended_at=datetime.fromisoformat("2026-10-05T10:30:00+00:00"),
        session_token=session,
    ), export=False)


def _scored(**limits):
    return TagFile(budgets=[Budget(id="REREAD", title="t"),
                            Budget(id="CTXBG", title="t", limits=limits)])


def test_three_reads_of_one_file_are_two_rereads_of_one_distinct_file(tmp_path):
    """The bug, end to end: a real-shaped claude run scores what it read."""
    import dataclasses

    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"), _read("/w/a.py"), _read("/w/a.py"), _read("/w/b.py"),
                 {"name": "Edit", "input": {"file_path": "/w/a.py", "old_string": CONTENT,
                                            "new_string": CONTENT}},
                 {"name": "Bash", "input": {"command": f"npm test -- --grep {CONTENT}"}}])

    score = score_run(tmp_path, "r1", _scored(max_files_read_per_task=1))

    assert score.measured and score.unmeasured is None
    assert score.source == "claude session log"
    assert score.duplicate_reads == 2, "the 2nd and 3rd read of a.py"
    assert score.files_read == 2, "CTXBG counts distinct files: a.py, b.py"
    assert score.tool_calls == 6
    assert score.shell_calls == 1 and score.shell_unclassified == 1 and score.lower_bound, \
        "`npm test` may have read files nobody counted"
    assert "[REREAD] 2 re-read(s) of a file already in context" in score.notes
    assert "[CTXBG] 2 files read, over the 1 per-task budget" in score.notes
    assert CONTENT not in json.dumps(dataclasses.asdict(score))


def test_reading_another_part_of_a_large_file_is_not_a_reread(tmp_path):
    """Claude's Read stops at 2000 lines, so a large file is read in chunks. None of
    those chunks was already in context; reading the first one again was."""
    _ledger_run(tmp_path)
    _claude_log([_read("/w/big.py", offset=1, limit=2000),
                 _read("/w/big.py", offset=2001, limit=2000),
                 _read("/w/big.py", offset=4001, limit=2000),
                 _read("/w/big.py", offset=1, limit=2000)])

    score = score_run(tmp_path, "r1", _scored())

    assert (score.files_read, score.duplicate_reads) == (1, 1)
    assert score.shell_calls == 0 and not score.lower_bound


def test_a_resumed_session_counts_only_this_runs_calls(tmp_path):
    """`--resume` appends to the session it resumes, so the log also holds the calls
    of the run before this one, and of whatever resumes it next."""
    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py") | {"at": "2026-10-05T09:59:59.999Z"},
                 _read("/w/a.py"),
                 _read("/w/a.py") | {"at": "2026-10-05T10:30:00.001Z"}])

    score = score_run(tmp_path, "r1", _scored())

    assert (score.tool_calls, score.files_read, score.duplicate_reads) == (1, 1, 0)


def test_a_subagents_reads_are_not_this_contexts_reads(tmp_path):
    """A subagent has its own context and its own log (`<session>/subagents/`), and an
    older Claude Code wrote its turns inline as `isSidechain`. Neither is a read into
    the context CTXBG budgets or a re-read of something already in it."""
    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"), _read("/w/a.py") | {"sidechain": True}])
    _claude_log([_read("/w/a.py"), _read("/w/b.py")], session="agent-1",
                subdir=f"{SESSION}/subagents")

    score = score_run(tmp_path, "r1", _scored())

    assert (score.tool_calls, score.files_read, score.duplicate_reads) == (1, 1, 0)


def test_the_log_is_found_wherever_the_run_was_started(tmp_path):
    """A task worktree's log sits under the WORKTREE's encoded path, not the project's,
    and CLAUDE_CONFIG_DIR moves the whole tree. The session id finds it either way."""
    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"), _read("/w/a.py")],
                cwd=str(tmp_path / ".dk/runs/parent/worktrees/T001"))

    assert score_run(tmp_path, "r1", _scored()).duplicate_reads == 1


def test_claude_config_dir_is_where_the_logs_are(tmp_path, monkeypatch):
    from pathlib import Path

    _ledger_run(tmp_path)
    home_log = _claude_log([_read("/w/a.py")])
    moved = tmp_path / "claude-config"
    (moved / "projects").mkdir(parents=True)
    home_log.parent.rename(moved / "projects" / home_log.parent.name)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(moved))

    score = score_run(tmp_path, "r1", _scored())

    assert score.files_read == 1
    assert not (Path.home() / ".claude/projects" / home_log.parent.name).exists()


@pytest.mark.parametrize("moved", [False, True], ids=["worktree-cwd", "claude-config-dir"])
def test_session_logs_are_the_logs_tool_calls_reads(tmp_path, monkeypatch, moved):
    """One lookup, two consumers: the compaction reader's transcript fallback (017) is
    `session_logs`, and `tool_calls` reads exactly what it returns. [NODUP]"""
    from dkify.agents.claude import ClaudeIntegration
    from dkify.ledger import Ledger

    _ledger_run(tmp_path)
    log = _claude_log([_read("/w/a.py")], cwd=str(tmp_path / ".dk/runs/parent/worktrees/T001"))
    if moved:
        config = tmp_path / "claude-config"
        (config / "projects").mkdir(parents=True)
        log = log.parent.rename(config / "projects" / log.parent.name) / log.name
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))

    integration, record = ClaudeIntegration(), Ledger(tmp_path).load("r1")
    opened = []
    real_open = type(log).open
    monkeypatch.setattr(type(log), "open",
                        lambda self, *a, **k: opened.append(self) or real_open(self, *a, **k))

    assert integration.session_logs(SESSION) == [log]
    calls = integration.tool_calls(record, tmp_path).calls
    assert opened == [log]
    assert [c.read for c in calls] == ["/w/a.py"]


def test_a_dkd_run_is_scored_from_its_own_transcript(tmp_path):
    """The direct provider loop appends one `tool_call`/`tool_error` event per call to
    `.dk/telemetry/runs/<run_id>.transcript.jsonl`, with the raw arguments and the first
    4KB of the result. Only the tool name and a read's path and range are kept."""
    import dataclasses

    _ledger_run(tmp_path, agent="dkd", session=None)
    path = tmp_path / ".dk/telemetry/runs/r1.transcript.jsonl"
    path.parent.mkdir(parents=True)

    def event(kind, name, args):
        return {"ts": IN_RUN, "type": kind, "data": {"name": name, "arguments": json.dumps(args),
                                                     "result": CONTENT, "elapsed_ms": 3}}

    events = [{"ts": IN_RUN, "type": "turn_start", "data": {"turn": 1}},
              event("tool_call", "read_file", {"path": "src/a.py"}),
              event("tool_call", "read_file", {"path": "src/a.py"}),
              event("tool_error", "read_file", {"path": "src/a.py"}),
              event("tool_call", "read_file", {"path": "src/a.py", "start": 10, "end": 20}),
              event("tool_call", "apply_patch", {"diff": CONTENT}),
              event("tool_call", "run_bash", {"cmd": f"sed -n '10,20p' src/a.py # {CONTENT}"}),
              {"ts": IN_RUN, "type": "assistant_delta", "data": {"text": CONTENT}}]
    path.write_text("".join(json.dumps(e) + "\n" for e in events))

    score = score_run(tmp_path, "r1", _scored())

    assert score.source == "dkd transcript"
    assert (score.tool_calls, score.files_read, score.duplicate_reads) == (6, 1, 3), \
        "whole file x3, and lines 10-20 by read_file and again by sed"
    assert (score.shell_calls, score.shell_reads, score.shell_unclassified) == (1, 1, 0)
    assert CONTENT not in json.dumps(dataclasses.asdict(score))


def test_the_readers_keep_names_and_paths_only(tmp_path):
    """What leaves the parse is a tool name, a read's path, and an integer range."""
    from dkify.agents.claude import ClaudeIntegration
    from dkify.ledger import Ledger

    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py", offset=5, limit=CONTENT),
                 {"name": "Write", "input": {"file_path": "/w/n.py", "content": CONTENT}}])

    log = ClaudeIntegration().tool_calls(Ledger(tmp_path).load("r1"), tmp_path)

    assert [(c.name, c.read, c.span, c.shell) for c in log.calls] == [
        ("Read", "/w/a.py", (5, None), False), ("Write", None, None, False)]


def test_plain_shell_reads_count_and_close_the_lower_bound(tmp_path):
    """The headless shape: the agent reads with `cat` and `sed -n` as often as with Read.

    A shell read and a Read of the same file and lines are the same read, relative
    paths resolve against the entry's `cwd` (and any `cd`), and a read through `grep`
    counts as a file read but never as a re-read."""
    _ledger_run(tmp_path)
    _claude_log([_read("/work/wt/T001/a.py"),
                 _bash("cat a.py"),                                  # a re-read of a.py
                 _bash("cd /work/wt/T001/src && sed -n '10,20p' b.py"),
                 _read("/work/wt/T001/src/b.py", offset=10, limit=11),  # a re-read of 10-20
                 _bash(f"grep -rn '{CONTENT}' src | head -20"),       # quiet: Grep's twin
                 _bash(f"cat d.py | grep {CONTENT}"),               # part of d.py
                 _bash(f"cat d.py | grep {CONTENT}")])              # never a re-read

    score = score_run(tmp_path, "r1", _scored())

    assert (score.files_read, score.duplicate_reads) == (3, 2), "a, src/b, d"
    assert (score.shell_calls, score.shell_reads, score.shell_unclassified) == (5, 4, 0)
    assert not score.lower_bound, "every shell command was accounted for"


def test_a_refused_or_unknown_shell_command_keeps_the_lower_bound(tmp_path):
    """`cat > f` writes and `npm test` is unknowable: neither reads, both are counted."""
    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"),
                 _bash("cat /w/a.py > /w/copy.py"),
                 _bash(f"cat > /w/n.py <<'EOF'\ncat /w/a.py\n{CONTENT}\nEOF"),
                 _bash("npm test 2>&1 | tail -30")])

    score = score_run(tmp_path, "r1", _scored())

    assert (score.files_read, score.duplicate_reads) == (1, 0), "nothing counted from the shell"
    assert (score.shell_calls, score.shell_reads, score.shell_unclassified) == (3, 0, 3)
    assert score.lower_bound


def test_the_claude_reader_keeps_shell_paths_and_ranges_only(tmp_path):
    from dkify.agents.claude import ClaudeIntegration
    from dkify.ledger import Ledger

    _ledger_run(tmp_path)
    _claude_log([_bash(f"cat src/a.py | head -5 # {CONTENT}"), _bash(f"echo {CONTENT}")])

    log = ClaudeIntegration().tool_calls(Ledger(tmp_path).load("r1"), tmp_path)

    assert [(c.shell, c.shell_reads, c.shell_partial, c.classified) for c in log.calls] == [
        (True, (("/work/wt/T001/src/a.py", (1, 5)),), (), True), (True, (), (), True)]
    assert CONTENT not in repr(log)


def test_ctxbg_counts_the_one_files_read_set(tmp_path):
    """CTXBG and the compaction reader's re-read count share one "files read" set, so
    they cannot disagree on what a read is (X-2). Read, plain and filtered shell reads
    are in it; a search and an edit are not. [NODUP]"""
    from dkify.agents.claude import ClaudeIntegration
    from dkify.agents.runtime import files_read
    from dkify.ledger import Ledger

    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"),
                 _bash("cat /w/b.py"),
                 _bash("sed -n '1,9p' /w/c.py"),
                 _bash(f"cat /w/d.py | grep {CONTENT}"),
                 {"name": "Grep", "input": {"pattern": CONTENT, "path": "/w/e.py"}},
                 {"name": "Glob", "input": {"pattern": "/w/f*.py"}},
                 {"name": "Edit", "input": {"file_path": "/w/g.py", "old_string": CONTENT,
                                            "new_string": CONTENT}}])

    log = ClaudeIntegration().tool_calls(Ledger(tmp_path).load("r1"), tmp_path)

    assert files_read(log) == {"/w/a.py", "/w/b.py", "/w/c.py", "/w/d.py"}
    assert score_run(tmp_path, "r1", _scored()).files_read == len(files_read(log))


# The no-source cases. Each one used to be a 0; each is now a reason.

def _unmeasured(score, *words):
    assert not score.measured
    assert score.source is None
    assert (score.tool_calls, score.files_read, score.duplicate_reads, score.shell_calls,
            score.shell_reads, score.shell_unclassified) == (None,) * 6
    assert score.notes == [], "no judgement on a number nobody measured"
    for word in words:
        assert word in score.unmeasured, score.unmeasured


def test_a_claude_run_whose_log_is_gone_is_unmeasured_not_zero(tmp_path):
    """Including when the LEDGER transcript carries `tool_call` events: that file is
    the run's lifecycle, and the old scorer's source is not a source."""
    from dkify.ledger import Ledger

    _ledger_run(tmp_path)
    with Ledger(tmp_path).transcript("r1") as tx:
        tx.event("run_start", command="dk-implement")
        for _ in range(3):
            tx.event("tool_call", name="Read", path="/w/a.py")

    _unmeasured(score_run(tmp_path, "r1", _scored(max_files_read_per_task=1)),
                f"{SESSION}.jsonl", "CLAUDE_CONFIG_DIR")


def test_a_run_with_no_session_id_is_unmeasured(tmp_path):
    """An interactive run (`dkify implement begin`) is the user's own session, which
    dkify did not launch and holds no id for."""
    _ledger_run(tmp_path, session=None)
    _unmeasured(score_run(tmp_path, "r1", _scored()), "no Claude session id")


def test_a_session_id_that_is_not_one_claude_writes_is_not_globbed(tmp_path):
    _ledger_run(tmp_path, session="../../*")
    _claude_log([_read("/w/a.py")])
    _unmeasured(score_run(tmp_path, "r1", _scored()), "not a Claude session id")


@pytest.mark.parametrize("agent, words", [
    ("codex", ("codex", "session rollout")),
    ("goose", ("goose", "session database")),
    ("dkd", ("dkd", "r1.transcript.jsonl")),
])
def test_an_agent_with_no_readable_tool_log_is_unmeasured(tmp_path, agent, words):
    _ledger_run(tmp_path, agent=agent, session=None)
    _claude_log([_read("/w/a.py")])
    _unmeasured(score_run(tmp_path, "r1", _scored()), *words)


def test_a_run_the_ledger_does_not_have_is_unmeasured(tmp_path):
    _unmeasured(score_run(tmp_path, "r1", _scored()), "no run ledger")
    _ledger_run(tmp_path, run_id="r2")
    _unmeasured(score_run(tmp_path, "r1", _scored()), "no run r1")


def test_tag_score_prints_the_measurement(tmp_path, monkeypatch):
    _ledger_run(tmp_path)
    _claude_log([_read("/w/a.py"), _read("/w/a.py"),
                 {"name": "Bash", "input": {"command": "cat /w/b.py"}},
                 {"name": "Bash", "input": {"command": "npm test"}}])
    monkeypatch.chdir(tmp_path)

    shown = runner.invoke(app, ["tag", "score", "r1", "--json"])

    assert shown.exit_code == 0, shown.output
    data = json.loads(shown.output)
    assert data["measured"] is True and data["lower_bound"] is True
    assert (data["tool_calls"], data["files_read"], data["duplicate_reads"], data["shell_calls"],
            data["shell_reads"], data["shell_unclassified"]) == (4, 2, 1, 2, 1, 1)
    plain = " ".join(runner.invoke(app, ["tag", "score", "r1"]).output.split())  # rich wraps
    assert "1 re-read" in plain and "1 read(s) through the shell" in plain
    assert "lower bounds: 1 of 2 shell command(s) not understood" in plain


def test_tag_score_says_unmeasured_and_exits_2(tmp_path, monkeypatch):
    """Exit 2, like `tag check` with zero checks run: a script must be able to tell
    "measured, and fine" from "nothing to measure"."""
    _ledger_run(tmp_path, agent="codex", session=None)
    monkeypatch.chdir(tmp_path)

    shown = runner.invoke(app, ["tag", "score", "r1", "--json"])
    assert shown.exit_code == 2, shown.output
    data = json.loads(shown.output)
    assert data["measured"] is False and data["files_read"] is None
    plain = runner.invoke(app, ["tag", "score", "r1"])
    assert plain.exit_code == 2 and "unmeasured" in plain.output


def test_ctxbg_is_scored_for_a_command_it_names(tmp_path):
    """The shipped configuration, end to end."""
    _ledger_run(tmp_path, command="dk-implement")
    _claude_log([_read(f"/w/f{i}.py") for i in range(5)])
    tf = TagFile(budgets=[Budget(id="CTXBG", title="t", applies_to=("dk-implement",),
                                 limits={"max_files_read_per_task": 2})])

    score = score_run(tmp_path, "r1", tf)

    assert score.files_read == 5
    assert any("CTXBG" in n for n in score.notes)


def test_ctxbg_is_not_scored_for_a_command_it_does_not_name(tmp_path):
    """Same log, same budget, a command outside its scope — and the whole
    point of the key: a per-TASK file budget says nothing about `dk-specify`."""
    _ledger_run(tmp_path, command="dk-specify")
    _claude_log([_read(f"/w/f{i}.py") for i in range(5)])
    tf = TagFile(budgets=[Budget(id="CTXBG", title="t", applies_to=("dk-implement",),
                                 limits={"max_files_read_per_task": 2})])

    score = score_run(tmp_path, "r1", tf)

    assert score.files_read == 5, "the measurement still happens"
    assert not score.notes, "only the judgement is scoped"


# ---------- applies_to through the command registry (spec 015 FR-009, FR-034) ----------

def test_an_app_id_in_applies_to_is_matched_as_written(tmp_path, monkeypatch):
    def refuse(value):
        raise AssertionError(f"normalize_command saw {value!r}")

    monkeypatch.setattr("dkify.command_names.normalize_command", refuse)
    tf = TagFile(project_root=tmp_path, budgets=[
        Budget(id="PARLL", title="t", enforcement="hard", limits={"max_workers": 4},
               applies_to=("dataset-onboard",))])
    assert max_workers(tf, 8, command="dataset-onboard") == 4
    assert max_workers(tf, 8, command="dataset-catalog") == 8


def test_a_legacy_dotted_pack_scope_matches_the_dashed_run_through_the_alias(tmp_path):
    cfg = tmp_path / ".dk/config.yaml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(yaml.safe_dump({"name": "demo", "packs": ["cap"]}))
    pack = tmp_path / ".dk/packs/cap/pack.yaml"
    pack.parent.mkdir(parents=True)
    pack.write_text(yaml.safe_dump({"slug": "cap", "commands": [{"name": "cap.setup"}]}))
    tf = TagFile(project_root=tmp_path, budgets=[
        Budget(id="PARLL", title="t", enforcement="hard", limits={"max_workers": 4},
               applies_to=("cap.setup",))])
    assert max_workers(tf, 8, command="cap-setup") == 4
    assert tf.budgets[0].applies_to == ("cap.setup",)
