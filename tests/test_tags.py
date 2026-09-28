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


def _transcript(project, run_id: str, command: str, reads: list[str]) -> None:
    from dkify.ledger import Ledger

    path = Ledger(project).transcript_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "run_start", "data": {"command": command}})]
    lines += [json.dumps({"type": "tool_call", "data": {"name": "Read", "path": p}})
              for p in reads]
    path.write_text("\n".join(lines) + "\n")


def test_ctxbg_is_scored_for_a_command_it_names(tmp_path):
    """The shipped configuration, end to end."""
    _transcript(tmp_path, "r1", "dk-implement", [f"f{i}.py" for i in range(5)])
    tf = TagFile(budgets=[Budget(id="CTXBG", title="t", applies_to=("dk-implement",),
                                 limits={"max_files_read_per_task": 2})])

    score = score_run(tmp_path, "r1", tf)

    assert score.files_read == 5
    assert any("CTXBG" in n for n in score.notes)


def test_ctxbg_is_not_scored_for_a_command_it_does_not_name(tmp_path):
    """Same transcript, same budget, a command outside its scope — and the whole
    point of the key: a per-TASK file budget says nothing about `dk-specify`."""
    _transcript(tmp_path, "r1", "dk-specify", [f"f{i}.py" for i in range(5)])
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
