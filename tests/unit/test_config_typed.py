"""The type side of `config.wrong`, `config.refuse` (what stops a reader), and the table guard in `load`.
The black-box side is tests/acceptance/test_config_types.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkify import config, feedback, gates, install, nudge, report, swarm, tags, validate


@pytest.fixture(autouse=True)
def _own_dk_home(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path_factory.mktemp("dkhome")))  # never the real ~/.dk/config.toml


def test_every_default_is_of_its_own_type_and_no_enumerated_or_free_key_is_typed() -> None:
    defaults, types = config.read_toml(config.DEFAULTS), config.types()
    assert not [key for key in types if config.wrong(key, config.get(defaults, key))]
    assert not set(types) & set(config.CHOICES) and "gates.extra" not in types and "lanes.mid.claude" not in types
    assert types["commit_renders"] == (bool,) and types["swarm.max_workers"] == (int,) and types["swarm"] == (dict,)


def test_seconds_megabytes_and_days_take_a_fraction_and_counts_do_not() -> None:
    types = config.types()
    measures = {key for key, kinds in types.items() if kinds == (float,)}
    assert {"gates.budget_timeout_s", "gates.teardown_timeout_s", "nudge.timeout_s", "capture.max_mb", "rollback.max_mb",
            "retention.tasks_days", "retention.failures_days", "retention.success_days"} <= measures
    assert all(key.endswith(("_s", "_mb", "_days")) for key in measures)
    for count in ("gates.budget", "swarm.max_workers", "nudge.max_consecutive", "nudge.max_per_hour", "rollback.max_files"):
        assert types[count] == (int,) and config.wrong(count, 1.5) and config.wrong(count, 2) is None
    assert config.wrong("capture.max_mb", 0.5) is None and config.wrong("capture.max_mb", 20) is None


@pytest.mark.parametrize("key,value,named", [
    ("commit_renders", "false", "commit_renders = 'false' is not true or false"),
    ("commit_renders", 0, "commit_renders = 0 is not true or false"),
    ("swarm.max_workers", "4", "swarm.max_workers = '4' is not a whole number"),
    ("swarm.max_workers", True, "swarm.max_workers = True is not a whole number"),  # True == 1 in Python
    ("swarm.max_workers", 2.5, "swarm.max_workers = 2.5 is not a whole number"),
    ("retention.tasks_days", True, "retention.tasks_days = True is not a number"),
    ("capture.max_mb", "20", "capture.max_mb = '20' is not a number"),
    ("gates.teardown", True, "gates.teardown = True is not a string"),
    ("rollback.protected_paths", "data/", "rollback.protected_paths = 'data/' is not a list of strings"),
    ("gates.plugins", ["jev", 1], "gates.plugins = ['jev', 1] is not a list of strings"),
    ("execution.worktree_setup", ["a", 5], "execution.worktree_setup = ['a', 5] is not a string or a list of strings"),
    ("swarm", 5, "swarm = 5 is not a table"),
    ("swarm.max_workers", {"fast": 2}, "swarm.max_workers = {'fast': 2} is not a whole number"),
])
def test_a_value_of_another_type_is_named_with_the_type_the_key_takes(key, value, named) -> None:
    assert config.wrong(key, value) == named


@pytest.mark.parametrize("key,value", [("commit_renders", True), ("swarm.max_workers", 8), ("retention.tasks_days", 0.5),
                                       ("execution.worktree_setup", "pnpm i"), ("execution.worktree_setup", ["a", "b"]),
                                       ("gates.plugins", []), ("gates.extra", "anything"), ("tags.X.title", 5)])
def test_a_value_of_the_type_and_any_value_of_a_user_defined_key_pass(key, value) -> None:
    assert config.wrong(key, value) is None


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_infinity_is_no_number_of_days(value) -> None:
    """TOML has `inf` and `nan`; `timedelta(days=inf)` was "a bug in dkify"."""
    assert config.wrong("retention.tasks_days", value) == f"retention.tasks_days = {value!r} is not a number"


def test_a_source_is_never_echoed() -> None:
    """gitsrc names `marketplace.sources` entries by position only: one may be a pasted credential."""
    why = config.wrong("marketplace.sources", "https://user:s3cret@example.com/x.git")
    assert why == "marketplace.sources = … is not a list of strings"


def test_refuse_names_every_wrong_value_under_the_tables_asked_and_no_other() -> None:
    cfg = {"swarm": {"max_workers": "many", "claude_teams": 1}, "nudge": {"timeout_s": "90"}, "commit_renders": "no"}
    config.refuse({}, "swarm", "nudge")  # a key the config leaves out is its default: nothing to refuse
    config.refuse(cfg, "gates", "capture")
    with pytest.raises(config.ConfigError) as err:
        config.refuse(cfg, "swarm", "commit_renders")
    assert str(err.value) == ("commit_renders = 'no' is not true or false; swarm.max_workers = 'many' is not a whole "
                              "number; swarm.claude_teams = 1 is not true or false")
    with pytest.raises(config.ConfigError, match="^swarm.max_workers = 'many' is not a whole number$"):
        config.refuse(cfg, "swarm.max_workers")


def test_choice_reads_a_typed_key_too() -> None:
    assert config.choice({}, "feedback.repo", "data-kinetic/dkify") == "data-kinetic/dkify"
    with pytest.raises(config.ConfigError, match="feedback.repo = 5 is not a string"):
        config.choice({"feedback": {"repo": 5}}, "feedback.repo", "data-kinetic/dkify")


@pytest.mark.parametrize("text,named", [
    ("swarm = 5\n", "swarm is a table: it takes keys, not a value (set in the local layer, "),
    ("[swarm.max_workers]\nfast = 2\n", "swarm.max_workers is a value, not a table (set in the local layer, "),
    ("lanes.fast = \"haiku\"\n", "lanes.fast is a table: it takes keys, not a value (set in the local layer, ")])
def test_a_table_in_one_layer_is_no_value_in_another(tmp_path: Path, text, named) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text("")
    (tmp_path / ".dk" / "config.local.toml").write_text(text)
    with pytest.raises(config.ConfigError) as err:
        config.load(tmp_path)
    assert str(err.value) == f"{named}{tmp_path / '.dk' / 'config.local.toml'})"


def test_a_user_defined_table_and_a_list_still_replace_or_merge(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[tags.X]\ntitle = "x"\n[lanes.mid]\ncodex = "o3"\n[execution]\nworktree_setup = "a"\n')
    (tmp_path / ".dk" / "config.local.toml").write_text('[tags.X]\nactive = false\n[execution]\nworktree_setup = ["a", "b"]\n')
    cfg = config.load(tmp_path)[0]
    assert cfg["tags"]["X"] == {"title": "x", "active": False} and cfg["lanes"]["mid"] == {"claude": "sonnet", "codex": "o3",
                                                                                          "codex_effort": "medium"}
    assert cfg["execution"]["worktree_setup"] == ["a", "b"]


def test_no_writer_puts_a_value_of_another_type_in_a_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('agents = ["claude"]\n')
    with pytest.raises(config.ConfigError, match="swarm.max_workers = 'many' is not a whole number; nothing was written"):
        config.set_value(path, "swarm.max_workers", "many")
    for table, value, named in (("swarm", {"max_workers": "many"}, "swarm.max_workers = 'many' is not a whole number"),
                                ("guards", {"plan_gate": "brnch"}, "guards.plan_gate = 'brnch' is none of: branch, feature, off")):
        with pytest.raises(config.ConfigError, match=f"{named}; nothing was written"):
            config.set_value(path, table, value)  # an inline table is no way round: each key in it is judged
    assert path.read_text() == 'agents = ["claude"]\n'
    config.set_value(path, "swarm", {"max_workers": 2})
    assert config.read_toml(path)["swarm"] == {"max_workers": 2}


@pytest.mark.parametrize("key,value,named", [
    ("agents.claude", "x", "agents takes a value, not keys"),
    ("swarm.max_workers.fast", 2, "swarm.max_workers takes a value, not keys"),
    ("lanes.fast", "haiku", "lanes.fast = 'haiku' is not a table")])
def test_no_writer_makes_a_table_of_a_value_or_a_value_of_a_table(tmp_path: Path, key, value, named) -> None:
    """In a layer that does not hold the key itself TOML allows it, and `load` then refused the whole config:
    `config set --local agents.claude x` locked every command out, and `config unset` left the header behind."""
    path = tmp_path / "config.local.toml"
    with pytest.raises(config.ConfigError, match=f"^{named}; nothing was written$"):
        config.set_value(path, key, value)
    assert not path.exists()
    config.set_value(path, "lanes.fast.codex", "o3")  # a key of a table, and of the person's own tables: as before
    config.set_value(path, "tags.NOLOG.active", False)
    assert config.read_toml(path) == {"lanes": {"fast": {"codex": "o3"}}, "tags": {"NOLOG": {"active": False}}}


# ----------------------------------------------------------------------------- the readers


def test_the_gates_refuse_a_budget_or_a_timeout_of_another_type(tmp_path: Path) -> None:
    assert gates.configured(tmp_path, {"gates": {"preset": "none", "budget": 2}}) == ("none", [])
    for section, named in (({"budget": "4"}, "gates.budget = '4' is not a whole number"),
                           ({"budget_timeout_s": "60"}, "gates.budget_timeout_s = '60' is not a number"),
                           ({"plugins": "jev"}, "gates.plugins = 'jev' is not a list of strings")):
        with pytest.raises(config.ConfigError, match=named.replace("[", r"\[")):  # main() says it, exit 2
            gates.configured(tmp_path, {"gates": {"preset": "none", **section}})
    with pytest.raises(config.ConfigError, match="capture.max_mb = True is not a number"):
        gates.configured(tmp_path, {"gates": {"preset": "none"}, "capture": {"max_mb": True}})


@pytest.mark.parametrize("entry,named", [
    ({"timeout_s": "600"}, "timeout_s must be a number"), ({"timeout_s": True}, "timeout_s must be a number"),
    ({"must_exit": True}, "must_exit must be a whole number"), ({"min_tests": "3"}, "min_tests must be a whole number"),
    ({"max_skips": 1.5}, "max_skips must be a whole number")])
def test_an_extra_gate_takes_no_number_of_another_type(tmp_path: Path, entry, named) -> None:
    """`timeout_s = "600"` was 600 and `timeout_s = true` one second; `"soon"` was "a bug in dkify"."""
    cfg = {"gates": {"preset": "none", "extra": [{"name": "e2e", "run": "true", **entry}]}}
    with pytest.raises(gates.GateConfigError, match=rf"\[gates\] extra\[0\] \(e2e\): {named}$"):
        gates.configured(tmp_path, cfg)


def test_an_extra_gate_keeps_a_fraction_of_a_second(tmp_path: Path) -> None:
    cfg = {"gates": {"preset": "none", "extra": [{"name": "e2e", "run": "true", "timeout_s": 0.5, "min_tests": 3}]}}
    [gate] = gates.configured(tmp_path, cfg)[1]
    assert gate.timeout_s == 0.5 and gate.min_tests == 3 and gate.must_exit == 0


@pytest.mark.parametrize("rule,named", [({"timeout_s": "5"}, "timeout_s must be a number of seconds"),
                                        ({"timeout_s": True}, "timeout_s must be a number of seconds"),
                                        ({"must_exit": True}, "must_exit must be an integer")])
def test_a_tag_command_takes_no_timeout_or_exit_code_of_another_type(rule, named) -> None:
    """`must_exit = true` passed `isinstance(…, int)` and then wanted exit 1."""
    tag = {"title": "t", "severity": "error", "enforce": [{"command": "true", **rule}]}
    assert any(named in problem for problem in tags.validate("SLOW", tag)[1]), tags.validate("SLOW", tag)[1]
    for good in ({"timeout_s": 5, "must_exit": 1}, {"timeout_s": 2.5}):  # a fraction of a second was always taken
        tag["enforce"] = [{"command": "true", **good}]
        assert tags.validate("SLOW", tag)[1] == []


def test_an_install_does_not_open_its_transaction_on_a_config_nobody_can_read(tmp_path: Path) -> None:
    """`plugin remove` and `harness eject` reach the config only inside the transaction: it was restored and the
    file named, but as exit 1."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('stack = = "auto"\n')
    with pytest.raises(config.ConfigError, match=r"config.toml:1:9: Invalid value"):
        install._apply(tmp_path, "plugin", "x", {})


def test_no_incident_is_recorded_on_a_capture_that_is_neither_true_nor_false(tmp_path: Path, monkeypatch) -> None:
    """`capture = "false"` was read as on. The recorder cannot stop a command, so it stops itself."""
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    assert feedback.capture_on(None) is True
    (tmp_path / "config.toml").write_text('[feedback]\ncapture = "false"\n')
    assert feedback.capture_on(None) is False
    (tmp_path / "config.toml").write_text("[feedback\n")  # unreadable: a crash is still recorded, as before
    assert feedback.capture_on(None) is True


def test_a_task_run_does_not_start_on_a_teardown_or_a_rollback_limit_of_another_type(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    for cfg, named in (({"gates": {"teardown_timeout_s": "5"}}, "gates.teardown_timeout_s = '5' is not a number"),
                       ({"rollback": {"protected_paths": "data/"}}, "rollback.protected_paths = 'data/' is not a list of strings"),
                       ({"rollback": {"max_mb": True}}, "rollback.max_mb = True is not a number")):
        with pytest.raises(config.ConfigError, match=named), gates.task_run(tmp_path, cfg, {"DK_RUN_ID": "r1"}):
            raise AssertionError("the run started")
    assert not (tmp_path / "home" / "tasks").exists()  # not even its lock


def test_swarm_refuses_a_width_or_a_setup_timeout_of_another_type() -> None:
    assert swarm.setup_commands({"execution": {"worktree_setup": ["a", "b"], "worktree_setup_timeout_s": 5}}) == (["a", "b"], 5)
    with pytest.raises(config.ConfigError, match="execution.worktree_setup_timeout_s = '600' is not a number"):
        swarm.setup_commands({"execution": {"worktree_setup_timeout_s": "600"}})
    with pytest.raises(swarm.SwarmError, match="worktree_setup must be a command string or a list"):  # control: already refused
        swarm.setup_commands({"execution": {"worktree_setup": 5}})


def test_prune_refuses_a_retention_that_is_no_number(tmp_path: Path) -> None:
    with pytest.raises(config.ConfigError, match="retention.tasks_days = True is not a number"):
        report.prune(tmp_path, {"retention": {"tasks_days": True}}, check=True)


def test_nudge_does_not_read_its_rails_from_another_type(tmp_path: Path, capsys) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[nudge]\nmax_consecutive = "3"\n')
    with pytest.raises(config.ConfigError, match="nudge.max_consecutive = '3' is not a whole number"):
        nudge.run(tmp_path, None)  # main() says it, exit 2


def test_dk_names_are_not_judged_from_sources_that_are_no_list(tmp_path: Path, capsys) -> None:
    """A string was read letter by letter, so no data-kinetic source was ever found in it, and nothing said why.
    Refused as #658 refuses a misspelt `dk_names`; `dk_names = true` never reads the sources."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[marketplace]\nsources = "data-kinetic/dk-harnesses"\n')
    assert validate.dk_names_allowed(tmp_path) is False
    err = capsys.readouterr().err
    assert "marketplace.sources = … is not a list of strings (set in the project layer, " in err and "data-kinetic" not in err
    assert "`dkify config unset marketplace.sources`. dk-* names are refused" in err
    (tmp_path / ".dk" / "config.local.toml").write_text("[marketplace]\ndk_names = true\n")
    assert validate.dk_names_allowed(tmp_path) is True and not capsys.readouterr().err


def test_a_key_of_more_than_one_type_is_one_line_in_TYPES(monkeypatch) -> None:
    """No key is special-cased by name in `types`: one that takes several types is a row of config.TYPES."""
    assert config.types()["execution.worktree_setup"] == config.TYPES["execution.worktree_setup"] == (str, list)
    with monkeypatch.context() as m:
        m.setitem(config.TYPES, "swarm.max_workers", (int, str))
        config.types.cache_clear()
        assert config.wrong("swarm.max_workers", "many") is None
        assert config.wrong("swarm.max_workers", 1.5) == "swarm.max_workers = 1.5 is not a whole number or a string"
    config.types.cache_clear()
    assert config.wrong("swarm.max_workers", "many") == "swarm.max_workers = 'many' is not a whole number"
