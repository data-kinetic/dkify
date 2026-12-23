"""A config key takes a value of its default's type, and no other is read as one.

Seen while fixing #658: `commit_renders = "false"` (a string) read as true, so `dkify sync` un-ignored every render;
`retention.tasks_days = true` read as one day; `gates.budget = "4"` read as "half the cores"; `swarm.max_workers =
"many"` was "a bug in dkify". A wrong type now gets the four refusals #658 gives a misspelt word, and what reads
the key stops. Each test writes the value by hand into `.dk/config.local.toml`: what `config set` no longer writes.
"""

from __future__ import annotations

import json
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import git, snapshot
from test_task_loop import FEATURE, GEN_TASKS, TASKS_REL
from test_task_loop import make_repo as make_task_repo

from dkify import config


def typed_keys() -> dict[str, object]:
    """Every key of the packaged defaults that is neither enumerated (#658) nor user-defined, with its default:
    read from the file here, so a key added to the defaults is covered the day it is added."""
    def leaves(node: dict, prefix: str = ""):
        for key, value in node.items():
            if isinstance(value, dict):
                yield from leaves(value, f"{prefix}{key}.")
            else:
                yield prefix + key, value
    return {key: value for key, value in leaves(tomllib.loads(config.DEFAULTS.read_text()))
            if key not in config.CHOICES and not any(key == t or key.startswith(t + ".") for t in config.FREE_TABLES)}


TYPED = typed_keys()
WRONG = {bool: '"false"', int: '"4"', float: '"0.5"', str: "7", list: '"one"'}  # by the default's type: the commonest slip
MISTYPED = [(key, WRONG[type(default)]) for key, default in sorted(TYPED.items())] + [
    ("commit_renders", "0"), ("swarm.max_workers", "true"), ("swarm.max_workers", "2.5"), ("gates.budget", "1.5"),
    ("retention.tasks_days", "true"), ("capture.max_mb", "false"), ("gates.plugins", "[1]"),
    ("execution.worktree_setup", '["pnpm install", 5]')]
RIGHT = [("commit_renders", "true"), ("swarm.max_workers", "8"), ("gates.budget_timeout_s", "90.5"),
         ("capture.max_mb", "0.5"), ("retention.tasks_days", "0.5"), ("gates.plugins", '["jev"]'),
         ("execution.worktree_setup", '"pnpm install"'), ("execution.worktree_setup", '["pnpm install", "pnpm build"]'),
         ("feedback.source", "~/Code/dkify"), ("gates.teardown", '"true"')]


def plant(repo: Path, key: str, toml: str) -> str:
    """Write `key = toml` into the local layer by hand; return how dkify names it. `marketplace.sources` may hold
    a pasted credential (gitsrc names its entries by position only), so its value is never echoed."""
    table, _, leaf = key.rpartition(".")
    (repo / ".dk" / "config.local.toml").write_text((f"[{table}]\n" if table else "") + f"{leaf} = {toml}\n")
    return f"{key} = {'…' if key == 'marketplace.sources' else repr(tomllib.loads(f'v = {toml}')['v'])} is not "


@pytest.fixture
def project(config_project) -> Path:
    return config_project


def test_config_cases_have_private_worktrees_indexes_and_homes(dk, project, config_seed):
    before = snapshot(config_seed, skip=())
    assert git(project, "status", "--porcelain") == ""
    (project / ".dk" / "config.toml").write_text("stack = 'python'")
    git(project, "add", ".dk/config.toml")
    assert git(project, "diff", "--cached", "--name-only").strip() == ".dk/config.toml"
    (dk.home / "config.toml").write_text("stack = 'node'")
    (dk.user_home / "marker").touch()
    assert snapshot(config_seed, skip=()) == before


def test_the_defaults_have_typed_keys_of_every_kind() -> None:
    assert {bool, int, str, list} <= {type(v) for v in TYPED.values()} <= set(WRONG) and len(TYPED) >= 20


@pytest.mark.parametrize("key,toml", MISTYPED)
def test_config_set_writes_nothing_for_a_value_of_the_wrong_type(dk, project, key, toml) -> None:
    path = project / ".dk" / "config.toml"
    before = path.read_text()
    res = dk("config", "set", key, toml, cwd=project)
    assert res.returncode == 2 and f"{key} = " in res.stdout and "nothing was written" in res.stdout, res.stdout + res.stderr
    assert path.read_text() == before


@pytest.mark.parametrize("key,toml", MISTYPED)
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


@pytest.mark.parametrize("key,toml", RIGHT)
def test_a_value_of_the_right_type_is_written_and_read(dk, project, key, toml) -> None:
    """A whole number is a number too, seconds, megabytes and days take a fraction, and `worktree_setup` is a
    command or a list of them."""
    dk.ok("config", "set", "--local", key, toml, cwd=project)
    assert dk.ok("--json", "config", "get", key, cwd=project).result()["value"] == config.parse_value(toml)
    assert any(line.startswith("PASS  config") for line in dk("check", cwd=project).stdout.splitlines())


def test_a_source_that_may_be_a_credential_is_never_echoed(dk, project) -> None:
    plant(project, "marketplace.sources", '"https://user:s3cret@example.com/plugins.git"')
    for argv in (("check",), ("doctor",), ("config", "get", "marketplace.sources"), ("plugin", "add", "x")):
        res = dk(*argv, cwd=project)
        assert res.returncode != 0 and "s3cret" not in res.stdout + res.stderr, res.stdout + res.stderr


# ----------------------------------------------------------------------------- each reader stops


def test_sync_does_not_read_the_string_false_as_true(dk, project) -> None:
    """`commit_renders = "false"` used to un-ignore every render: sync exited 0 and rewrote .gitignore."""
    named = plant(project, "commit_renders", '"false"')
    before = snapshot(project)
    res = dk("sync", cwd=project)
    assert res.returncode == 2 and named + "true or false" in res.stdout, res.stdout + res.stderr
    assert snapshot(project) == before


@pytest.mark.parametrize("key,toml,kind", [
    ("gates.budget", '"4"', "a whole number"), ("gates.budget_timeout_s", '"60"', "a number"),
    ("gates.teardown", "true", "a string"), ("gates.teardown_timeout_s", '"5"', "a number"),
    ("gates.plugins", '"jev"', "a list of strings"), ("capture.max_mb", "true", "a number")])
def test_no_gate_runs_on_a_value_of_the_wrong_type(dk, project, key, toml, kind) -> None:
    named = plant(project, key, toml)
    for action in ("list", "run"):
        res = dk("gates", action, cwd=project)
        assert res.returncode == 2 and named + kind in res.stdout, res.stdout + res.stderr
        assert "Traceback" not in res.stderr
    assert not list((project / ".dk" / "runs").glob("*/gates/*.log"))


@pytest.mark.parametrize("field,toml,named", [("timeout_s", '"600"', "timeout_s must be a number"),
                                              ("timeout_s", "true", "timeout_s must be a number"),
                                              ("must_exit", "true", "must_exit must be a whole number"),
                                              ("min_tests", '"3"', "min_tests must be a whole number")])
def test_no_gate_runs_on_an_extra_gate_whose_number_is_of_another_type(dk, project, field, toml, named) -> None:
    """An extra gate is the person's own table (`gates.extra`), so its reader judges it, as it did `workers`."""
    (project / ".dk" / "config.local.toml").write_text(f'[gates]\nextra = [{{ name = "e2e", run = "true", {field} = {toml} }}]\n')
    for action in ("list", "run"):
        res = dk("gates", action, cwd=project)
        assert res.returncode == 2 and f"[gates] extra[0] (e2e): {named}" in res.stdout, res.stdout + res.stderr
    assert not list((project / ".dk" / "runs").glob("*/gates/*.log"))


@pytest.mark.parametrize("key,toml", [("nudge.max_consecutive", '"3"'), ("nudge.max_per_hour", "true"),
                                      ("nudge.timeout_s", '"90"'), ("nudge.openrouter_model", "5")])
def test_nudge_stops_on_a_value_of_the_wrong_type(dk, project, key, toml) -> None:
    named = plant(project, key, toml)
    res = dk("nudge", cwd=project)
    assert res.returncode == 2 and named in res.stdout, res.stdout + res.stderr
    stop = {"cwd": str(project), "hook_event_name": "Stop", "session_id": "s1"}
    res = dk("hook", "stop", cwd=project, stdin=json.dumps(stop))
    assert res.returncode == 0 and f"(said once): {named}" in res.stderr, res.stdout + res.stderr


@pytest.mark.parametrize("key", ["retention.tasks_days", "retention.failures_days", "retention.success_days"])
def test_prune_does_not_read_true_as_one_day(dk, project, key) -> None:
    """`true` is 1 to Python: a task line, a passed run and a failed run, two days old, which every default
    keeps, were "expired"."""
    named = plant(project, key, "true")
    runs = project / ".dk" / "runs"
    stamp = (datetime.now() - timedelta(days=2)).strftime("%Y%m%dT%H%M%S")
    passed, failed = runs / f"{stamp}-a1", runs / f"{stamp}-b2"
    for run in (passed, failed):
        run.mkdir(parents=True)
    ts = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    lines = "".join(json.dumps({"ts": ts, "task": "T001", "feature": "001-demo", "run_id": run.name, "outcome": outcome})
                    + "\n" for run, outcome in ((passed, "done"), (failed, "gate_failed")))
    (runs / "tasks.jsonl").write_text(lines)
    for argv in (("report", "prune", "--check"), ("report", "prune")):
        res = dk(*argv, cwd=project)
        assert res.returncode == 2 and named + "a number" in res.stdout, res.stdout + res.stderr
    assert (runs / "tasks.jsonl").read_text() == lines and passed.is_dir() and failed.is_dir()
    (project / ".dk" / "config.local.toml").unlink()
    assert "nothing to prune" in dk.ok("report", "prune", "--check", cwd=project).stdout  # the defaults keep all three


def test_feedback_is_not_sent_to_a_repo_that_is_no_string(dk, project) -> None:
    named = plant(project, "feedback.repo", "5")
    res = dk("feedback", "send", cwd=project)
    assert res.returncode == 2 and named + "a string" in res.stdout, res.stdout + res.stderr


def test_harness_verify_stops_on_commit_renders_of_the_wrong_type(dk, project) -> None:
    named = plant(project, "commit_renders", '"false"')
    res = dk("harness", "verify", cwd=project)
    assert res.returncode == 2 and named + "true or false" in res.stdout, res.stdout + res.stderr


@pytest.mark.parametrize("key,toml", [("rollback.max_files", '"100"'), ("rollback.max_mb", "true"),
                                      ("rollback.protected_paths", '"data/"'), ("capture.max_mb", '"20"'),
                                      ("gates.teardown_timeout_s", '"5"')])
def test_task_verify_and_abandon_stop_before_they_touch_anything(tmp_path: Path, key, toml) -> None:
    """`protected_paths = "data/"` was read letter by letter; `max_mb = true` as one megabyte."""
    repo = make_task_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    named = plant(repo.root, key, toml)
    for action in ("verify", "abandon"):
        out = repo.dk("task", action, "T001", expect=2)
        assert named in out.stdout and "Traceback" not in out.stderr, out.stdout + out.stderr
    assert (repo.root / "gen/a.txt").read_text() == "work\n" and "- [ ] T001" in (repo.root / TASKS_REL).read_text()
    assert repo.attempts() == []
    (repo.root / ".dk" / "config.local.toml").unlink()
    assert "done: T001 committed" in repo.dk("task", "verify", "T001", expect=0).stdout


@pytest.mark.parametrize("argv,key,toml", [
    (("swarm", "prepare"), "swarm.max_workers", '"many"'), (("swarm", "prepare"), "swarm.max_workers", "true"),
    (("swarm", "prepare"), "execution.worktree_setup_timeout_s", '"600"'),
    (("graph", "waves"), "swarm.max_workers", '"many"'), (("graph", "waves"), "swarm.max_workers", "true")])
def test_no_wave_is_planned_from_a_width_that_is_no_number(tmp_path: Path, argv, key, toml) -> None:
    """`"many"` was a crash in `swarm prepare` and silently "no limit" in `graph waves`; `true` was one lane."""
    repo = make_task_repo(tmp_path, GEN_TASKS)
    named = plant(repo.root, key, toml)
    out = repo.dk(*argv, "--feature", FEATURE, expect=2)
    assert named in out.stdout and "Traceback" not in out.stderr, out.stdout + out.stderr
    assert not list((repo.root / ".dk" / "runs").glob("*/swarm.json"))


# ----------------------------------------------------------------------------- a table is a type too


@pytest.mark.parametrize("toml,named", [
    ("swarm = 5\n", "swarm is a table: it takes keys, not a value (set in the local layer, "),
    ("[swarm.max_workers]\nfast = 2\n", "swarm.max_workers is a value, not a table (set in the local layer, ")])
def test_a_value_where_a_table_belongs_stops_every_reader(dk, project, toml, named) -> None:
    """`capture = "all"` used to be read as "nothing set": every key of the table silently took its default."""
    (project / ".dk" / "config.local.toml").write_text(toml)
    for argv in (("config", "get", "swarm.max_workers"), ("gates", "list"), ("doctor",), ("sync", "--check")):
        res = dk(*argv, cwd=project)  # doctor reports it as a finding: exit 1
        assert res.returncode == (1 if argv == ("doctor",) else 2) and named in res.stdout, f"{argv}: exit {res.returncode}\n{res.stdout}\n{res.stderr}"
        assert "Traceback" not in res.stderr
    check = dk("check", cwd=project)
    assert check.returncode == 1 and f"FAIL  config   {named}" in check.stdout, check.stdout
    hook = dk("hook", "plan-gate", cwd=project, stdin=json.dumps(
        {"cwd": str(project), "tool_name": "Edit", "tool_input": {"file_path": str(project / "src" / "x.py")}}))
    assert hook.returncode == 2 and f"BLOCKED by dkify plan-gate: {named}" in hook.stderr, hook.stderr


@pytest.mark.parametrize("key,value,named", [("agents.claude", "x", "agents takes a value, not keys"),
                                             ("swarm.max_workers.fast", "2", "swarm.max_workers takes a value, not keys"),
                                             ("lanes.fast", "haiku", "lanes.fast = 'haiku' is not a table")])
def test_config_set_cannot_lock_the_project_out(dk, project, key, value, named) -> None:
    """Into a layer that does not hold the key, TOML takes `[agents]` beside `agents = […]` elsewhere: every
    command then stopped, and `config unset` left the header behind."""
    res = dk("config", "set", "--local", key, value, cwd=project)
    assert res.returncode == 2 and f"{named}; nothing was written" in res.stdout, res.stdout + res.stderr
    assert not (project / ".dk" / "config.local.toml").exists()
    dk.ok("config", "get", "agents", cwd=project)


def test_config_set_writes_no_value_over_a_table_and_unset_is_the_way_out(dk, project) -> None:
    before = (project / ".dk" / "config.toml").read_text()
    for value, named in (("5", "swarm = 5 is not a table"), ('{ max_workers = "many" }', "swarm.max_workers = 'many' is not a whole number")):
        res = dk("config", "set", "swarm", value, cwd=project)
        assert res.returncode == 2 and f"{named}; nothing was written" in res.stdout, res.stdout + res.stderr
    assert (project / ".dk" / "config.toml").read_text() == before
    (project / ".dk" / "config.local.toml").write_text("swarm = 5\n")
    dk.ok("config", "unset", "--local", "swarm", cwd=project)
    assert dk.ok("config", "get", "swarm.max_workers", cwd=project).stdout.strip() == "4"
