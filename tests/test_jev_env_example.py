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


def test_upgrade_blocks_a_linked_undecodable_example_without_reading_its_target(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    target = tmp_path / "outside-example"
    original = b"\xff\xfe\x00private bytes"
    target.write_bytes(original)
    example = tmp_path / ".env.example"
    example.unlink()
    example.symlink_to(target)

    for args in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, args)
        assert result.exception is None or isinstance(result.exception, SystemExit), result.output
        assert "blocked" in result.output.lower(), result.output
        assert target.read_bytes() == original
        assert example.is_symlink()


def test_jev_off_preserves_an_undecodable_example_without_a_merge(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "--jev", "off")
    example = tmp_path / ".env.example"
    original = b"\xff\xfe\x00project bytes"
    example.write_bytes(original)

    for args in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, args)
        assert result.exception is None, result.output
        assert result.exit_code == 0, result.output
        assert example.read_bytes() == original


def test_an_unreadable_example_is_reported_as_blocked(tmp_path, monkeypatch):
    from dkify.scaffold import manifest as mf

    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    example = tmp_path / ".env.example"
    original = b"OTHER=\n"
    example.write_bytes(original)
    recorded = mf.load(tmp_path).entries[".env.example"].sha256
    read_bytes = Path.read_bytes

    def unreadable(path):
        if path == example:
            raise PermissionError("unreadable example")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    for args, expected_record in ((["upgrade", "--check"], recorded),
                                  (["upgrade"], None)):
        result = runner.invoke(app, args)
        assert result.exception is None or isinstance(result.exception, SystemExit), result.output
        assert "blocked" in result.output.lower(), result.output
        with example.open("rb") as source:
            assert source.read() == original
        assert mf.load(tmp_path).entries[".env.example"].sha256 == expected_record
