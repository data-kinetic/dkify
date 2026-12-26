"""`config.CHOICES`: the keys with a fixed set of values, and the three functions that refuse any other
(`wrong`, `choice`, `wrong_values`). The black-box side is tests/acceptance/test_config_choices.py."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify import config, nudge, render, runlog, stack, swarm, validate


@pytest.fixture(autouse=True)
def _own_dk_home(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path_factory.mktemp("dkhome")))  # never the real ~/.dk/config.toml


def test_every_choice_is_a_key_of_the_defaults_and_named_in_its_comment() -> None:
    """The comment above a key is `dkify config explain`: a value the code accepts and the comment does not
    name is one nobody can find, and one the comment names and the code refuses is a trap."""
    defaults, docs = config.read_toml(config.DEFAULTS), config.explanations()
    for key, allowed in config.CHOICES.items():
        assert config.wrong(key, config.get(defaults, key)) is None, f"the default of {key} is none of its own choices"
        for value in allowed:
            word = config.format_value(value).strip('"')
            assert re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", docs[key]), f"{key}: {word!r} is not in its comment"


def test_the_sets_are_the_ones_the_code_branches_on() -> None:
    assert set(config.CHOICES["stack"]) == set(config.CHOICES["gates.preset"]) == {"auto", *stack.STACKS}
    assert config.CHOICES["agents"] == render.AGENTS and config.CHOICES["capture.mode"] == runlog.CAPTURE_MODES


@pytest.mark.parametrize("key,value,named", [
    ("guards.plan_gate", "brnch", "guards.plan_gate = 'brnch' is none of: branch, feature, off"),
    ("guards.plan_gate", "Branch", "guards.plan_gate = 'Branch' is none of: branch, feature, off"),
    ("marketplace.dk_names", "true", "marketplace.dk_names = 'true' is none of: auto, true, false"),  # the string
    ("marketplace.dk_names", 1, "marketplace.dk_names = 1 is none of: auto, true, false"),  # 1 == True in Python
    ("agents", ["claude", "cluade"], "agents = ['claude', 'cluade'] is not a list of: claude, codex, agy, omp"),
    ("agents", "claude", "agents = 'claude' is not a list of: claude, codex, agy, omp"),
])
def test_a_value_outside_the_set_is_named_with_the_set(key, value, named) -> None:
    assert config.wrong(key, value) == named


@pytest.mark.parametrize("key,value", [("guards.plan_gate", "off"), ("marketplace.dk_names", False), ("agents", []),
                                       ("agents", ["omp", "claude"]), ("agents", ["agy"]), ("tags.NOLOG.active", "many"),
                                       ("lanes.mid.claude", "x")])
def test_a_value_of_the_set_and_any_value_of_a_free_key_pass(key, value) -> None:
    assert config.wrong(key, value) is None


def test_choice_takes_its_default_only_for_a_key_the_config_leaves_out() -> None:
    assert config.choice({}, "nudge.mode", "suggest") == "suggest"
    assert config.choice({"nudge": {"mode": "auto"}}, "nudge.mode", "suggest") == "auto"
    with pytest.raises(config.ConfigError, match="nudge.mode = 'of' is none of: off, suggest, auto"):
        config.choice({"nudge": {"mode": "of"}}, "nudge.mode", "suggest")


def test_no_writer_can_put_a_misspelt_value_in_a_file(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"
    with pytest.raises(config.ConfigError, match="capture.mode = 'al' is none of: failures, all, off; nothing was written"):
        config.set_value(target, "capture.mode", "al")
    assert not target.exists()
    config.set_value(target, "capture.mode", "all")
    config.set_value(target, "capture.mode", None)  # unset is never refused
    assert "mode" not in target.read_text()


def test_a_misspelt_capture_mode_is_not_failures() -> None:
    assert runlog.capture_settings({})[0] == "failures" and runlog.capture_settings({"capture": {"mode": "off"}})[0] == "off"
    with pytest.raises(config.ConfigError, match="capture.mode = 'al'"):
        runlog.capture_settings({"capture": {"mode": "al"}})


def test_a_misspelt_dk_names_is_not_auto(tmp_path: Path, capsys) -> None:
    """Under `auto` a data-kinetic source allows dk-* names. "yes" is none of auto/true/false: refused, and said."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('[marketplace]\nsources = ["data-kinetic/dk-harnesses"]\n')
    assert validate.dk_names_allowed(tmp_path) is True
    (tmp_path / ".dk" / "config.local.toml").write_text('[marketplace]\ndk_names = "yes"\n')
    assert validate.dk_names_allowed(tmp_path) is False
    err = capsys.readouterr().err
    assert "marketplace.dk_names = 'yes' is none of: auto, true, false (set in the local layer" in err
    assert "`dkify config unset marketplace.dk_names --local`. dk-* names are refused" in err


def test_a_refusal_names_the_layer_file_and_the_command_that_mends_it(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["cluade"]\n')
    cfg = config.load(tmp_path)[0]
    with pytest.raises(config.ConfigError) as caught:
        config.choice(cfg, "agents", [])
    assert str(caught.value) == (
        f"agents = ['cluade'] is not a list of: claude, codex, agy, omp (set in the project layer, {tmp_path}/.dk/config.toml); "
        """fix: `dkify config set agents '["omp", "claude", "codex"]'` or `dkify config unset agents`""")
    assert config.parse_value('["claude", "codex"]') == ["claude", "codex"]  # what the shell hands `config set`
    assert config.refusal({"agents": ["cluade"]}, "agents", "why") == "why"  # no layers known: no file to name


def test_swarm_stops_on_a_misspelt_attribution(tmp_path: Path) -> None:
    with pytest.raises(config.ConfigError, match="attribution = 'Dkify' is none of: none, dkify"):  # main() says it
        swarm._attribution(tmp_path, {"attribution": "Dkify"})


def test_a_misspelt_nudge_via_was_already_refused_when_used(tmp_path: Path) -> None:  # control: green before too
    with pytest.raises(nudge.GeneratorError, match=r"unknown \[nudge\] via 'claud'"):
        nudge.generate("claud", "prompt", {}, tmp_path)


def test_a_table_without_its_own_comment_answers_with_its_keys() -> None:
    """`dkify config explain gates` is what a person types when they do not know the table; the sixteen other
    packaged tables with no comment above them answer the same way instead of "no documentation" (feedback
    96cec6feb1a18b8e)."""
    text, keys = config.explain("gates")
    assert text == "" and keys, "gates has no comment of its own and must answer with its keys"
    named = dict(keys)
    assert "gates.extra" in named and "gates.preset" in named
    assert "name = \"e2e\"" in named["gates.extra"], "the extra table's shape must be in its own comment"


def test_a_table_with_a_comment_is_answered_by_it() -> None:
    documented = [name for name in config.explanations() if "." not in name]
    assert documented, "the packaged defaults document at least one table"
    text, keys = config.explain(documented[0])
    assert text and not keys
