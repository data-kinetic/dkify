"""Untrusted prose is literal; machine and protocol streams stay separate. [NOLOG]"""

import io
from types import SimpleNamespace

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
