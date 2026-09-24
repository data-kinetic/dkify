"""`jev:` — TypeSafe Jev as a first-class `.dk/config.yaml` block (DK-OS-v3 brief, item 1).

Jev is the semantic gate shipped at `.dk/scripts/typesafe/dk_jev.py`. Its switch lived
nowhere dkify could see (an env var, an interim `.dk/jev.yaml`), so `dkify config set
jev.mode off` failed with "declares no key". These pin the block end to end: the schema
validates it, `init` writes it with its defaults, `upgrade` backfills only what is absent.
"""

from __future__ import annotations

import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()

DEFAULTS = {
    "mode": "shadow",
    "model": "~typesafe/jev-latest",
    "fallback_model": "typesafe/jev-1.13",
    "on_error": "open",
}


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _init(tmp_path, monkeypatch, *extra: str):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    return runner.invoke(
        app,
        ["init", "demo", "--ai", "claude", "--no-git", "--no-interactive", "--no-runtime",
         "--profile", "full", *extra],
    )


def _config(root) -> dict:
    return yaml.safe_load((root / ".dk" / "config.yaml").read_text())


@pytest.fixture
def project(tmp_path, monkeypatch):
    result = _init(tmp_path, monkeypatch)
    assert result.exit_code == 0, result.output
    return tmp_path


# ---------- init ----------

def test_init_writes_the_jev_block_with_its_defaults(project):
    assert _config(project)["jev"] == DEFAULTS


@pytest.mark.parametrize("mode", ["off", "shadow", "enforce"])
def test_init_jev_flag_sets_the_mode(tmp_path, monkeypatch, mode):
    result = _init(tmp_path, monkeypatch, "--jev", mode)
    assert result.exit_code == 0, result.output
    assert _config(tmp_path)["jev"] == {**DEFAULTS, "mode": mode}


def test_init_refuses_an_unknown_jev_mode(tmp_path, monkeypatch):
    result = _init(tmp_path, monkeypatch, "--jev", "loud")
    assert result.exit_code != 0
    assert "shadow" in result.output
    assert not (tmp_path / ".dk" / "config.yaml").exists()


def test_init_interactive_asks_for_the_jev_mode(tmp_path, monkeypatch):
    """In the shared walk, after the distributor step. `enforce` typed at the prompt lands."""
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    # The `dkify configure` walk with the distributor off — agents, profile, branch
    # numbering, execution, reviewer, preset, distributor — then jev, then on_error, mesh,
    # plane, telemetry, CI and packs. Defaults except jev.
    result = runner.invoke(
        app,
        ["init", "demo", "--ai", "claude", "--no-git", "--interactive", "--no-runtime",
         "--profile", "full", "--distributor", "off"],
        input="\n" * 7 + "enforce\n" + "\n" * 5 + "none\n",
    )
    assert result.exit_code == 0, result.output
    assert "jev mode" in result.output
    assert _config(tmp_path)["jev"]["mode"] == "enforce"


def test_init_config_validates(project):
    result = runner.invoke(app, ["config", "validate"])
    assert result.exit_code == 0, result.output


# ---------- config get / set / explain ----------

def test_set_jev_mode_round_trips_and_keeps_comments(project):
    config = project / ".dk" / "config.yaml"
    config.write_text("# a note somebody wrote\n" + config.read_text())

    result = runner.invoke(app, ["config", "set", "jev.mode", "enforce"])
    assert result.exit_code == 0, result.output

    got = runner.invoke(app, ["config", "get", "jev.mode"])
    assert got.output.strip() == "enforce"
    assert config.read_text().startswith("# a note somebody wrote\n")


def test_set_jev_mode_off_is_read_back_as_the_string_off(project):
    """YAML 1.1 reads a bare `off` as False; the writer must quote it."""
    assert runner.invoke(app, ["config", "set", "jev.mode", "off"]).exit_code == 0
    assert _config(project)["jev"]["mode"] == "off"
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


@pytest.mark.parametrize(("key", "bad", "member"), [
    ("jev.mode", "loud", "shadow"),
    ("jev.on_error", "retry", "block"),
])
def test_set_refuses_values_outside_the_enum(project, key, bad, member):
    before = (project / ".dk" / "config.yaml").read_text()
    result = runner.invoke(app, ["config", "set", key, bad])
    assert result.exit_code == 1
    assert member in result.output
    assert (project / ".dk" / "config.yaml").read_text() == before


def test_models_are_free_strings(project):
    assert runner.invoke(app, ["config", "set", "jev.model", "typesafe/jev-1.14"]).exit_code == 0
    assert _config(project)["jev"]["model"] == "typesafe/jev-1.14"


def test_absent_block_resolves_to_defaults_and_explain_says_so(project):
    config = project / ".dk" / "config.yaml"
    data = _config(project)
    data.pop("jev")
    config.write_text(yaml.safe_dump(data))

    got = runner.invoke(app, ["config", "get", "jev.mode"])
    assert got.exit_code == 0, got.output
    assert got.output.strip() == "shadow"
    explained = runner.invoke(app, ["config", "explain", "jev.fallback_model"])
    assert explained.exit_code == 0, explained.output
    assert "typesafe/jev-1.13" in explained.output
    assert "default" in explained.output


# ---------- the lenient reader ----------

def test_jev_settings_falls_back_on_bad_values():
    from dkify.jev import jev_settings

    assert jev_settings({}) == DEFAULTS
    assert jev_settings({"jev": {"mode": "loud", "on_error": "nope"}}) == DEFAULTS
    assert jev_settings({"jev": {"mode": "ENFORCE"}})["mode"] == "enforce"
    # A bare `off` somebody typed by hand is False to PyYAML; it still means off.
    assert jev_settings({"jev": {"mode": False}})["mode"] == "off"


# ---------- upgrade backfill ----------

def test_upgrade_adds_the_block_to_a_project_that_predates_it(project):
    config = project / ".dk" / "config.yaml"
    data = _config(project)
    data.pop("jev")
    config.write_text(yaml.safe_dump(data, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert _config(project)["jev"] == DEFAULTS


def test_upgrade_backfills_only_absent_keys(project):
    config = project / ".dk" / "config.yaml"
    data = _config(project)
    data["jev"] = {"mode": "enforce", "model": "typesafe/jev-1.14"}
    config.write_text(yaml.safe_dump(data, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert _config(project)["jev"] == {
        **DEFAULTS, "mode": "enforce", "model": "typesafe/jev-1.14",
    }


def test_ensure_jev_block_reports_whether_it_changed():
    from dkify.jev import ensure_jev_block

    config: dict = {}
    assert ensure_jev_block(config) is True
    assert config["jev"] == DEFAULTS
    assert ensure_jev_block(config) is False


# ---------- M6: a hand-typed bare `mode: off` ----------

@pytest.mark.parametrize("spelling", ["off", "Off", "no", "false"])
def test_a_bare_yaml_false_mode_validates_and_reads_as_off(project, spelling):
    """PyYAML reads a bare `off`/`no`/`false` as False. For jev.mode that can only mean off."""
    config = project / ".dk" / "config.yaml"
    text = config.read_text().replace("  mode: shadow\n", f"  mode: {spelling}\n")
    assert f"  mode: {spelling}\n" in text
    config.write_text(text)
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0
    got = runner.invoke(app, ["config", "get", "jev.mode"])
    assert got.exit_code == 0, got.output
    assert got.output.strip() == "off"


def test_a_bare_true_mode_is_still_refused(project):
    config = project / ".dk" / "config.yaml"
    config.write_text(config.read_text().replace("  mode: shadow\n", "  mode: on\n"))
    assert runner.invoke(app, ["config", "validate"]).exit_code != 0


def test_config_set_off_writes_the_string_not_false(project):
    assert runner.invoke(app, ["config", "set", "jev.mode", "off"]).exit_code == 0
    text = (project / ".dk" / "config.yaml").read_text()
    assert "mode: 'off'" in text and "mode: false" not in text
