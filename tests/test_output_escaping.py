"""Untrusted prose is literal; machine and protocol streams stay separate. [NOLOG]"""

import io
from types import SimpleNamespace

import pytest
from rich.console import Console
from typer.testing import CliRunner

from dkify import output
from dkify.cli import app


def test_prose_helpers_escape_markup(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setattr(output, "console", Console(file=stream, force_terminal=False))
    for helper in (output.error, output.warn, output.info):
        helper("[bold]payload[/red]")
    assert stream.getvalue().splitlines() == ["[bold]payload[/red]"] * 3


def test_error_accepts_module_console_seam():
    calls = []
    target = SimpleNamespace(print=lambda *args, **kwargs: calls.append((args, kwargs)))
    output.error("[bold]payload[/red]", console=target)
    assert calls and "\\[bold]" in calls[0][0][0]


def test_doctor_deprecations_cli_capture():
    result = CliRunner().invoke(app, ["--no-refresh", "doctor", "--deprecations"])
    assert result.exit_code == 0, result.output
    assert "mesh" in result.output


def test_json_stays_plain_under_forced_color(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setenv("FORCE_COLOR", "1")
    output.emit_json(data={"value": "[bold]"}, file=stream)
    assert stream.getvalue() == '{\n  "value": "[bold]"\n}\n'


def test_graph_read_error_keeps_bracketed_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = "[bold]missing[/bold].md"
    result = CliRunner().invoke(app, ["--no-refresh", "graph", "declarations", "--tasks", path])
    assert result.exit_code == 1
    assert path in result.output


def test_estimate_error_keeps_bracketed_message(tmp_path, monkeypatch):
    from dkify import distributor

    monkeypatch.chdir(tmp_path)
    def fail(*args, **kwargs):
        raise distributor.EstimateUnavailable("[bold]estimate[/bold] unavailable")
    monkeypatch.setattr(distributor, "estimate_run", fail)
    result = CliRunner().invoke(app, ["--no-refresh", "distributor", "run", "--estimate"])
    assert result.exit_code == 1
    assert "[bold]estimate[/bold] unavailable" in result.output


@pytest.mark.parametrize("command", ["preview", "enable"])
def test_telemetry_projection_error_keeps_brackets(tmp_path, monkeypatch, command):
    from dkify.telemetry import cli as telemetry_cli

    (tmp_path / ".dk").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(telemetry_cli, "Ledger", lambda root: SimpleNamespace(load=lambda run_id: {"run_id": run_id}))
    monkeypatch.setattr(telemetry_cli.auth, "load", lambda profile: SimpleNamespace(org_id="acme", api_base="https://example.test"))
    def fail(*args, **kwargs):
        raise ValueError("[bold]bad[/bold] projection")
    monkeypatch.setattr(telemetry_cli, "_preview_payload", fail)
    result = CliRunner().invoke(app, ["--no-refresh", "telemetry", command, "run-1"])
    assert result.exit_code == 1
    assert "[bold]bad[/bold]" in result.output
    assert "projection" in result.output


def test_config_field_error_keeps_brackets(tmp_path, monkeypatch):
    from dkify import config_cli
    from dkify.config.types import FieldError, Where

    (tmp_path / ".dk").mkdir()
    monkeypatch.chdir(tmp_path)
    def fail(*args, **kwargs):
        raise FieldError(Where(".dk/config.yaml", "[bold]key[/bold]"), "[red]bad[/red] value")
    monkeypatch.setattr(config_cli, "config_load", fail)
    result = CliRunner().invoke(app, ["--no-refresh", "config", "get", "mesh.stale_days"])
    assert result.exit_code == 1
    assert "[bold]key[/bold]" in result.output
    assert "[red]bad[/red] value" in result.output


def test_config_validate_keeps_bracketed_problem_segments(tmp_path, monkeypatch):
    from dkify import config_cli
    from dkify.config.types import Where

    config = tmp_path / ".dk" / "config.yaml"
    config.parent.mkdir()
    config.write_text("{}\n")
    monkeypatch.chdir(tmp_path)
    problem = SimpleNamespace(where=Where(".dk/config.yaml", "[bold]key[/bold]"),
                              message="[red]bad[/red] value", suggestion=None)
    monkeypatch.setattr(config_cli, "config_load", lambda *args, **kwargs: SimpleNamespace(
        problems=[problem], deprecations=[]))
    result = CliRunner().invoke(app, ["--no-refresh", "config", "validate", ".dk/config.yaml"])
    assert result.exit_code == 1
    assert "[bold]key[/bold]" in result.output
    assert "[red]bad[/red] value" in result.output


def test_config_validate_distributor_error_keeps_brackets(tmp_path, monkeypatch):
    from dkify import config_cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config_cli.qualified, "validate_distributor", lambda root:
                        ("[bold]routing[/bold].yaml", "[red]bad[/red] value", []))
    result = CliRunner().invoke(app, ["--no-refresh", "config", "validate"])
    assert result.exit_code == 1
    assert "[bold]routing[/bold].yaml" in result.output
    assert "[red]bad[/red] value" in result.output


def test_config_unknown_file_keeps_bracketed_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    file = "[bold]missing[/bold]"
    result = CliRunner().invoke(app, ["--no-refresh", "config", "validate", file])
    assert result.exit_code == 2
    assert file in result.output
