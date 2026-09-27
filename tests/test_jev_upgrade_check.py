"""Jev on existing projects: the gate hint, the `.dk/jev.yaml` migration, `dkify check`.

`.dk/gates.yaml` is the project's own file (SEEDED, not in `REFRESH_UNTOUCHED_SEEDS`), so
`upgrade` never adds the `jev` gate to it — it prints the entry to add, once, and only
when no gate already runs Jev. The prototype's interim `.dk/jev.yaml` is folded into
config.yaml's `jev:` block where the block holds no choice of its own, and left in place.
`dkify check` warns once about OPENROUTER_API_KEY when Jev is on and cannot see it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import layered
from dkify.jev import JEV_GATE_COMMAND, MIGRATED_NOTE
from tests.conftest import make_fake_venv

runner = CliRunner()

HINT = "has no `jev` gate"


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


def _init(tmp_path, monkeypatch, *extra: str):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--no-interactive", "--no-runtime",
              "--profile", "full", *extra],
    )
    assert result.exit_code == 0, result.output
    return tmp_path


@pytest.fixture
def project(tmp_path, monkeypatch):
    return _init(tmp_path, monkeypatch, "--distributor", "off")


def _gates(root, rows: list[dict]) -> bytes:
    text = "# my own gates\n" + yaml.safe_dump({"gates": rows}, sort_keys=False)
    (root / ".dk" / "gates.yaml").write_text(text)
    return text.encode()


def _config(root) -> dict:
    return yaml.safe_load((root / ".dk" / "config.yaml").read_text())


def _set_config(root, data: dict) -> None:
    (root / ".dk" / "config.yaml").write_text(yaml.safe_dump(data, sort_keys=False))


# ---------- the gate hint ----------

def test_upgrade_hints_once_when_an_edited_gates_yaml_lacks_jev(project):
    mine = _gates(project, [{"name": "pytest", "command": "pytest -q"}])

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert result.output.count(HINT) == 1
    assert JEV_GATE_COMMAND in result.output
    assert layered.inputs("gates", project / ".dk/gates.yaml", yaml.safe_load((project / ".dk/gates.yaml").read_text()), {})[0] == yaml.safe_load(mine)
    assert "# my own gates" in (project / ".dk/gates.yaml").read_text()


def test_upgrade_check_hints_too(project):
    _gates(project, [{"name": "pytest", "command": "pytest -q"}])
    result = runner.invoke(app, ["upgrade", "--check"])
    assert HINT in result.output


@pytest.mark.parametrize("row", [
    {"name": "jev", "command": "python .dk/scripts/typesafe/dk_jev.py gate"},
    {"name": "semantic", "command": "python3 .dk/scripts/typesafe/jev_gate.py"},
    {"name": "semantic", "command": "uv run --script .dk/scripts/typesafe/dk_jev.py gate"},
])
def test_no_hint_when_a_gate_already_runs_jev(project, row):
    _gates(project, [{"name": "pytest", "command": "pytest -q"}, row])
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert HINT not in result.output


def test_no_hint_on_a_fresh_scaffold(project):
    result = runner.invoke(app, ["upgrade"])
    assert HINT not in result.output


def test_no_hint_when_gates_yaml_is_unreadable(project):
    (project / ".dk" / "gates.yaml").write_text("gates: [unterminated\n")
    result = runner.invoke(app, ["upgrade"])
    assert HINT not in result.output


# ---------- I2: a prototype gate line that runs dk_jev.py directly ----------

DIRECT = "jev gate runs dk_jev.py directly"
PROTOTYPE_ROW = {"name": "jev", "command": "uv run --quiet --script .dk/scripts/typesafe/dk_jev.py gate",
                 "timeout_s": 90}


def test_upgrade_hints_once_about_a_direct_dk_jev_gate_and_keeps_the_file(project):
    mine = _gates(project, [{"name": "pytest", "command": "pytest -q"}, PROTOTYPE_ROW])
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert result.output.count(DIRECT) == 1
    assert "python3 .dk/scripts/typesafe/jev_gate.py" in result.output
    assert HINT not in result.output
    assert layered.inputs("gates", project / ".dk/gates.yaml", yaml.safe_load((project / ".dk/gates.yaml").read_text()), {})[0] == yaml.safe_load(mine)


def test_check_hints_once_about_a_direct_dk_jev_gate(project):
    _gates(project, [{"name": "pytest", "command": '"${DK_VENV:-.dk/.venv}/bin/pytest" -q'},
                     PROTOTYPE_ROW])
    output = _check(project)
    assert output.count(DIRECT) == 1


def test_no_direct_hint_for_the_launcher(project):
    assert DIRECT not in runner.invoke(app, ["upgrade"]).output
    assert DIRECT not in _check(project)


# ---------- an untouched gates.yaml is refreshed instead ----------

OLD_GATES = Path(__file__).resolve().parent / "fixtures" / "gates-6d0953b.yaml"


def _plant_pristine_old_gates(root) -> bytes:
    """The 6d0953b scaffold gates.yaml, recorded in the manifest as dkify wrote it."""
    import hashlib
    import json

    old = OLD_GATES.read_bytes()
    (root / ".dk" / "gates.yaml").write_bytes(old)
    path = root / ".dk" / "manifest.json"
    data = json.loads(path.read_text())
    data["entries"][".dk/gates.yaml"]["sha256"] = hashlib.sha256(old).hexdigest()
    path.write_text(json.dumps(data, indent=2))
    return old


def test_upgrade_preserves_missing_jev_in_an_untouched_old_gate_file(project):
    _plant_pristine_old_gates(project)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert layered.inputs("gates", project / ".dk/gates.yaml", yaml.safe_load((project / ".dk/gates.yaml").read_text()), {})[0] == yaml.safe_load(OLD_GATES.read_text())
    assert HINT in result.output


def test_upgrade_check_hints_for_preserved_legacy_gates(project):
    old = _plant_pristine_old_gates(project)
    result = runner.invoke(app, ["upgrade", "--check", "-v"])
    assert result.exit_code == 1, result.output
    assert HINT in result.output
    assert (project / ".dk" / "gates.yaml").read_bytes() == old


def test_an_edited_old_gates_yaml_is_kept_and_hinted(project):
    _plant_pristine_old_gates(project)
    gates = project / ".dk" / "gates.yaml"
    gates.write_bytes(gates.read_bytes() + b"# mine\n")
    mine = gates.read_bytes()
    result = runner.invoke(app, ["upgrade"])
    assert layered.inputs("gates", gates, yaml.safe_load(gates.read_text()), {})[0] == yaml.safe_load(mine)
    assert "# mine" in gates.read_text()
    assert result.output.count(HINT) == 1


# ---------- `.dk/jev.yaml` migration ----------

def _legacy(root, text: str) -> None:
    (root / ".dk" / "jev.yaml").write_text(text)


def test_upgrade_migrates_jev_yaml_into_the_block_and_keeps_the_file(project):
    _legacy(project, "# interim\nmode: off\non_error: block  # careful\nmodel: 'typesafe/jev-1.13'\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert _config(project)["jev"] == {
        "mode": "off", "model": "typesafe/jev-1.13",
        "fallback_model": "typesafe/jev-1.13", "on_error": "block",
    }
    assert (project / ".dk" / "jev.yaml").exists()
    assert result.output.count(MIGRATED_NOTE) == 1


def test_config_yaml_wins_over_jev_yaml(project):
    data = _config(project)
    data["jev"]["mode"] = "enforce"
    _set_config(project, data)
    _legacy(project, "mode: off\non_error: block\n")

    runner.invoke(app, ["upgrade"])
    jev = _config(project)["jev"]
    assert jev["mode"] == "enforce", "a value chosen in config.yaml is kept"
    assert jev["on_error"] == "block", "a default is replaced by the old file's choice"


def test_migration_fills_a_block_that_does_not_exist_yet(project):
    data = _config(project)
    data.pop("jev")
    _set_config(project, data)
    _legacy(project, "mode: enforce\n")

    runner.invoke(app, ["upgrade"])
    assert _config(project)["jev"]["mode"] == "enforce"
    assert _config(project)["jev"]["on_error"] == "open"


def test_invalid_values_in_jev_yaml_are_not_copied(project):
    _legacy(project, "mode: loud\non_error: sometimes\nmodel: typesafe/jev-9\n")
    runner.invoke(app, ["upgrade"])
    jev = _config(project)["jev"]
    assert jev["mode"] == "shadow" and jev["on_error"] == "open"
    assert jev["model"] == "typesafe/jev-9"
    assert runner.invoke(app, ["config", "validate"]).exit_code == 0


def test_upgrade_check_reports_the_migration_and_writes_nothing(project):
    _legacy(project, "mode: off\n")
    before = (project / ".dk" / "config.yaml").read_bytes()

    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1, result.output
    assert "would migrate .dk/jev.yaml" in result.output
    assert (project / ".dk" / "config.yaml").read_bytes() == before


def test_a_second_upgrade_only_reminds(project):
    _legacy(project, "mode: off\n")
    runner.invoke(app, ["upgrade"])
    again = runner.invoke(app, ["upgrade"])
    assert MIGRATED_NOTE not in again.output
    assert ".dk/jev.yaml is no longer read" in again.output
    assert _config(project)["jev"]["mode"] == "off"


# ---------- dkify check ----------

def _check(root) -> str:
    make_fake_venv(root)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0, result.output
    return result.output


def _warn_lines(output: str) -> list[str]:
    return [line for line in output.splitlines()
            if "WARN" in line and "OPENROUTER_API_KEY" in line]


def test_check_warns_once_naming_jev_when_the_key_is_missing(project):
    lines = _warn_lines(_check(project))
    assert len(lines) == 1, lines
    assert "Jev" in lines[0]


def test_check_is_silent_when_jev_is_off(project):
    assert runner.invoke(app, ["config", "set", "jev.mode", "off"]).exit_code == 0
    assert _warn_lines(_check(project)) == []


def test_check_is_silent_when_the_key_is_in_env_local(project):
    (project / ".env.local").write_text("OPENROUTER_API_KEY=sk-or-test\n")
    assert _warn_lines(_check(project)) == []


def test_check_is_silent_when_no_gate_runs_jev(project):
    _gates(project, [{"name": "pytest", "command": '"${DK_VENV:-.dk/.venv}/bin/pytest" -q'}])
    assert _warn_lines(_check(project)) == []


def test_check_names_both_consumers_on_one_line_with_the_distributor_on(tmp_path, monkeypatch):
    root = _init(tmp_path, monkeypatch, "--distributor", "on")
    lines = _warn_lines(_check(root))
    assert len(lines) == 1, lines
    assert "Jev" in lines[0] and "distributor" in lines[0]
