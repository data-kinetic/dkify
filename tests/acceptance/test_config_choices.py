"""A config key with a fixed set of values never reads a misspelt one as one of them.

dk-os's B2 probe: `guards.plan_gate = "brnch"` was read as `feature` (hooks.py: `mode != "branch"`), so a
no-plan edit on `main` went through and nothing said why. Every enumerated key had a version of this.
Each test misspells one value by hand in `.dk/config.local.toml`: what `config set` no longer writes.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from conftest import git, snapshot
from test_hooks import AGENTS, edit
from test_task_loop import FEATURE, GEN_TASKS, TASKS_REL
from test_task_loop import make_repo as make_task_repo

from dkify import config

MISSPELT = [("agents", '["cluade", "codex"]'), ("stack", '"pyton"'), ("attribution", '"Dkify"'),
            ("guards.plan_gate", '"brnch"'), ("gates.preset", '"pyton"'), ("nudge.mode", '"of"'),
            ("nudge.via", '"claud"'), ("nudge.allowed_via", '["claude", "openruter"]'), ("capture.mode", '"al"'), ("marketplace.dk_names", '"yes"'),
            ("finalize.offer", '"akk"'), ("build.autoclose", '"locl"'), ("build.pr", '"stge"'), ("build.mode", '"swam"'), ("build.codex_sandbox", '"danger"'),
            ("feedback.share", '"nevr"'), ("verify.undeclared", '"comit"')]


def plant(repo: Path, key: str, toml: str) -> str:
    """Write `key = toml` into the local layer by hand; return how dkify names it."""
    table, _, leaf = key.rpartition(".")
    (repo / ".dk" / "config.local.toml").write_text((f"[{table}]\n" if table else "") + f"{leaf} = {toml}\n")
    return f"{key} = {tomllib.loads(f'v = {toml}')['v']!r} is "


@pytest.fixture
def project(dk, make_repo) -> Path:
    repo = make_repo("python")
    dk.init(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "dkify init")
    return repo


def test_every_enumerated_key_is_misspelt_here() -> None:
    assert {key for key, _ in MISSPELT} == set(config.CHOICES)


@pytest.mark.parametrize("key,toml", MISSPELT)
def test_config_set_writes_nothing_for_a_value_the_key_does_not_have(dk, project, key, toml) -> None:
    path = project / ".dk" / "config.toml"
    before = path.read_text()
    res = dk("config", "set", key, toml, cwd=project)
    assert res.returncode == 2 and f"{key} = " in res.stdout and "nothing was written" in res.stdout, res.stdout + res.stderr
    assert path.read_text() == before


@pytest.mark.parametrize("key,toml", MISSPELT)
def test_check_fails_doctor_names_it_and_config_get_refuses_it(dk, project, key, toml) -> None:
    named = plant(project, key, toml)
    check = dk("check", cwd=project)
    where = f"(set in the local layer, {project / '.dk' / 'config.local.toml'}); fix: `dkify config set {key} "
    assert check.returncode == 1 and named in check.stdout and where in check.stdout, check.stdout
    assert f"or `dkify config unset {key} --local`" in check.stdout
    assert any(line.startswith("FAIL  config") for line in check.stdout.splitlines())
    assert f"error  {named}" in dk("doctor", cwd=project).stdout
    got = dk("config", "get", key, cwd=project)
    assert got.returncode == 2 and named in got.stdout, got.stdout + got.stderr
    assert named in dk.ok("config", cwd=project).stderr  # `config` still shows everything, and warns


@pytest.mark.parametrize("agent", AGENTS)
def test_the_plan_gate_blocks_on_a_misspelt_mode_and_names_it(dk, project, agent) -> None:
    """On `main` with no plan, `branch` blocks this edit and `feature` allows it. "brnch" is neither."""
    plant(project, "guards.plan_gate", '"brnch"')
    res = dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, "src/x.py"))
    assert res.returncode == 2, res.stdout + res.stderr
    assert "BLOCKED by dkify plan-gate: guards.plan_gate = 'brnch' is none of: branch, feature, off" in res.stderr
    assert f"(set in the local layer, {project / '.dk' / 'config.local.toml'})" in res.stderr
    assert "`dkify config set guards.plan_gate branch --local`" in res.stderr and "you may edit" in res.stderr


@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("rel", [".dk/config.toml", ".dk/config.local.toml"])
def test_a_misspelt_mode_still_lets_the_agent_edit_the_config_files(dk, project, agent, rel) -> None:
    """Fail closed, but never strand the agent: an edit to config layer files only passes, anything else is blocked."""
    plant(project, "guards.plan_gate", '"brnch"')
    assert dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, rel)).returncode == 0
    for other in (".dk/specs/x/spec.md", "src/x.py"):  # paths the gate exempts on a good config are blocked too
        assert dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, other)).returncode == 2


def test_the_machine_config_is_editable_and_a_local_one_only_once_it_exists(dk, project) -> None:
    machine = dk.home / "config.toml"
    machine.parent.mkdir(parents=True, exist_ok=True)
    machine.write_text('[guards]\nplan_gate = "brnch"\n')
    res = dk("hook", "plan-gate", cwd=project, stdin=edit("claude", project, "src/x.py"))
    assert res.returncode == 2 and f"(set in the machine layer, {machine}: every project on this machine" in res.stderr
    assert "`dkify config set guards.plan_gate branch --machine`" in res.stderr, res.stderr
    assert dk("hook", "plan-gate", cwd=project, stdin=edit("claude", project, str(machine))).returncode == 0
    local = edit("claude", project, ".dk/config.local.toml")
    assert dk("hook", "plan-gate", cwd=project, stdin=local).returncode == 2  # none yet: not a layer to mend
    (project / ".dk" / "config.local.toml").write_text("")
    assert dk("hook", "plan-gate", cwd=project, stdin=local).returncode == 0
    both = json.dumps({"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Edit",
                       "tool_input": {"paths": [str(machine), str(project / "src" / "x.py")]}})
    assert dk("hook", "plan-gate", cwd=project, stdin=both).returncode == 2  # a config file does not carry code


@pytest.mark.parametrize("key,toml", [("guards.plan_gate", '"brnch"'), ("stack", '"pyton"'), ("attribution", '"Dkify"')])
def test_a_bad_value_in_the_machine_layer_names_that_file_and_its_flag(dk, project, key, toml) -> None:
    """~/.dk/config.toml breaks every project on the machine: each refusal says so, and `--machine` mends it."""
    table, _, leaf = key.rpartition(".")
    machine = dk.home / "config.toml"
    machine.write_text((f"[{table}]\n" if table else "") + f"{leaf} = {toml}\n")
    where = f"(set in the machine layer, {machine}: every project on this machine reads it)"
    reader = (dk("hook", "plan-gate", cwd=project, stdin=edit("claude", project, "src/x.py"))
              if key == "guards.plan_gate" else dk("sync", cwd=project))  # what reads the key
    for res in (dk("check", cwd=project), dk("config", "get", key, cwd=project), dk("doctor", cwd=project), reader):
        out = res.stdout + res.stderr  # doctor puts the fix on its own line
        assert where in out and f"fix: `dkify config set {key} " in out and f"`dkify config unset {key} --machine`" in out, out
    fix = dk("config", "unset", key, "--machine", cwd=project)
    assert fix.returncode == 0 and dk("check", cwd=project).stdout.count(where) == 0


def test_the_way_out_of_a_misspelt_mode_is_a_shell_call_the_gate_lets_through(dk, project) -> None:
    plant(project, "guards.plan_gate", '"brnch"')
    fix = {"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Bash",
           "tool_input": {"command": "dkify config set --local guards.plan_gate feature"}}
    assert dk("hook", "plan-gate", cwd=project, stdin=json.dumps(fix)).returncode == 0
    dk.ok("config", "set", "--local", "guards.plan_gate", "feature", cwd=project)
    assert dk("hook", "plan-gate", cwd=project, stdin=edit("claude", project, "src/x.py")).returncode == 0


def test_nudge_does_not_read_a_misspelt_mode_as_suggest(dk, project) -> None:
    named = plant(project, "nudge.mode", '"of"')  # meant: off
    res = dk("nudge", cwd=project)
    assert res.returncode == 2 and f"{named}none of: off, suggest, auto" in res.stdout, res.stdout + res.stderr


def test_the_stop_hook_says_a_bad_config_once_and_never_fails_a_stop(dk, project) -> None:
    """Exit 0 on every stop (no nudge); the error and its fix once per state of the files; one feedback incident."""
    named = plant(project, "nudge.mode", '"of"')
    stop = json.dumps({"cwd": str(project), "hook_event_name": "Stop", "session_id": "s1"})
    first = dk("hook", "stop", cwd=project, stdin=stop)
    assert first.returncode == 0 and f"dkify nudge is off until the config is mended (said once): {named}" in first.stderr
    assert "fix: `dkify config set nudge.mode suggest --local`" in first.stderr, first.stderr
    again = dk("hook", "stop", cwd=project, stdin=stop)
    assert again.returncode == 0 and again.stderr == "", again.stderr
    incidents = [json.loads(p.read_text()) for p in (dk.home / "feedback").glob("*.json")]
    assert [(i["kind"], i["command"], i["count"]) for i in incidents if i["kind"] != "hook_slow"] == [
        ("friction", "hook stop (nudge)", 1)]  # a slow hook is a loaded test machine's, not the config's
    plant(project, "nudge.mode", '"auot"')  # another mistake (a new mtime): said again
    assert "nudge.mode = 'auot'" in dk("hook", "stop", cwd=project, stdin=stop).stderr
    (project / ".dk" / "config.toml").write_text("[nudge\n")  # a file nobody can read: the same, never an error
    broken = dk("hook", "stop", cwd=project, stdin=stop)
    assert broken.returncode == 0 and "config.toml" in broken.stderr, broken.stderr
    assert dk("hook", "stop", cwd=project, stdin=stop).stderr == ""


@pytest.mark.parametrize("key,toml", [("stack", '"pyton"'), ("capture.mode", '"al"')])
def test_no_gate_runs_on_a_misspelt_stack_or_capture_mode(dk, project, key, toml) -> None:
    named = plant(project, key, toml)
    for action in ("list", "run"):
        res = dk("gates", action, cwd=project)
        assert res.returncode == 2 and named in res.stdout, res.stdout + res.stderr


def test_a_misspelt_preset_was_already_refused(dk, project) -> None:  # control: green before this change too
    plant(project, "gates.preset", '"pyton"')
    res = dk("gates", "list", cwd=project)
    assert res.returncode == 2 and "unknown gate preset 'pyton'" in res.stdout


@pytest.mark.parametrize("key,toml", [("agents", '["cluade"]'), ("stack", '"pyton"'), ("attribution", '"Dkify"')])
def test_sync_renders_nothing_from_a_misspelt_value(dk, project, key, toml) -> None:
    """`agents = ["cluade"]` used to be read as no agent at all: sync exited 0 and removed every render."""
    named = plant(project, key, toml)
    before = snapshot(project)
    res = dk("sync", cwd=project)
    assert res.returncode == 2 and named in res.stdout, res.stdout + res.stderr  # a usage error, as everywhere else
    assert snapshot(project) == before


@pytest.mark.parametrize("key,toml", [("capture.mode", '"al"'), ("attribution", '"Dkify"')])
def test_task_verify_stops_before_the_gates_and_the_tick(tmp_path: Path, key, toml) -> None:
    repo = make_task_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    named = plant(repo.root, key, toml)
    out = repo.dk("task", "verify", "T001", expect=2)
    assert named in out.stdout, out.stdout + out.stderr
    assert (repo.root / "gen/a.txt").read_text() == "work\n" and "- [ ] T001" in (repo.root / TASKS_REL).read_text()
    assert repo.attempts() == []
    (repo.root / ".dk" / "config.local.toml").unlink()
    assert "done: T001 committed" in repo.dk("task", "verify", "T001", expect=0).stdout


def test_feedback_is_not_sent_on_a_misspelt_share(dk, project) -> None:
    named = plant(project, "feedback.share", '"nevr"')  # meant: never
    res = dk("feedback", "send", cwd=project)
    assert res.returncode == 2 and f"{named}none of: ask, never" in res.stdout, res.stdout + res.stderr


def test_the_table_dk_build_reads_is_refused_whole(dk, project) -> None:
    """/dk-build reads `dkify --json config get build`: a misspelt `autoclose` must not reach the agent as a value."""
    named = plant(project, "build.autoclose", '"locl"')  # meant: local
    res = dk("--json", "config", "get", "build", cwd=project)
    assert res.returncode == 2 and f"{named}none of: ask, local" in res.stdout, res.stdout + res.stderr
