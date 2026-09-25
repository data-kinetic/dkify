"""`.env.example` names Jev's key while Jev is on — at init, and backfilled by upgrade.

The gate is the last one in every project's gates.yaml and calls OpenRouter, so a project
that copies `.env.example` to `.env.local` must be told the key exists. `jev.mode: off`
needs no key and adds nothing.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.jev import JEV_ENV_VAR

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _init(root: Path, *extra: str) -> None:
    subprocess.run(["git", "init", str(root)], capture_output=True)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--no-interactive",
                                 "--no-runtime", *extra])
    assert result.exit_code == 0, result.output


def _key_lines(root: Path) -> list[str]:
    text = (root / ".env.example").read_text()
    return [line for line in text.splitlines() if line.startswith(f"{JEV_ENV_VAR}=")]


def test_init_names_the_key_while_jev_is_on(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    assert _key_lines(tmp_path) == [f"{JEV_ENV_VAR}="]
    assert "dkify config set jev.mode off" in (tmp_path / ".env.example").read_text()


def test_init_with_jev_off_adds_no_key(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "--jev", "off")
    assert _key_lines(tmp_path) == []


def test_upgrade_backfills_the_key_once_and_check_only_reports_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    example = tmp_path / ".env.example"
    example.write_text("# an older project's template\nOTHER=\n")

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1 and f"would add {JEV_ENV_VAR}=" in check.output
    assert _key_lines(tmp_path) == []

    first = runner.invoke(app, ["upgrade"])
    assert first.exit_code == 0, first.output
    assert f"added {JEV_ENV_VAR}=" in first.output
    assert _key_lines(tmp_path) == [f"{JEV_ENV_VAR}="]
    assert example.read_text().startswith("# an older project's template\nOTHER=\n")

    second = runner.invoke(app, ["upgrade"])
    assert f"added {JEV_ENV_VAR}=" not in second.output
    assert _key_lines(tmp_path) == [f"{JEV_ENV_VAR}="]


def test_a_key_already_named_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    example = tmp_path / ".env.example"
    example.write_text(f"# distributor\n{JEV_ENV_VAR}=\n")
    runner.invoke(app, ["upgrade"])
    assert example.read_text() == f"# distributor\n{JEV_ENV_VAR}=\n"


def test_upgrade_adds_nothing_once_jev_is_switched_off(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    (tmp_path / ".env.example").write_text("# template\n")
    assert runner.invoke(app, ["config", "set", "jev.mode", "off"]).exit_code == 0
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert config["jev"]["mode"] == "off"
    runner.invoke(app, ["upgrade"])
    assert _key_lines(tmp_path) == []


def test_check_counts_a_missing_key_as_drift_and_exits_non_zero(tmp_path, monkeypatch):
    # Bugbot on #399: the only pending change was the key, and --check said "Up to date".
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    clean = runner.invoke(app, ["upgrade", "--check"])
    assert clean.exit_code == 0, clean.output
    (tmp_path / ".env.example").write_text("# template\n")
    pending = runner.invoke(app, ["upgrade", "--check"])
    assert pending.exit_code == 1, pending.output
    assert "Drift found" in pending.output
    assert _key_lines(tmp_path) == []
