"""An upgrade that cannot do one thing must still do the rest.

`vendor_runtime_base` raises `RuntimeBaseDivergence` when the project's `.dk/runtime-base/`
holds files the template does not — a real, expected state for any project that added a
connector and has not upstreamed it yet. Uncaught, that ended the whole upgrade in a traceback,
so a project in that state could not pick up ANY other change until it was resolved.

This is not hypothetical: the deployment this was found in has exactly that divergence today
(`dk_runtime/connectors/hubspot.py`, 527 lines), so `dkify upgrade` there was a traceback.
"""

import subprocess
from pathlib import Path

from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def _init(tmp_path: Path) -> None:
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf"])
    assert result.exit_code == 0, result.output


def _diverge(tmp_path: Path) -> Path:
    """Plant a file in the project's runtime-base that the template does not carry."""
    orphan = tmp_path / ".dk" / "runtime-base" / "dk_runtime" / "connectors" / "acme.py"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_text("# 500 lines of connector nobody upstreamed yet\n")
    return orphan


def test_upgrade_does_not_traceback_on_a_diverged_runtime_base(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    _diverge(tmp_path)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)
    assert "Upgrade incomplete; version pin retained" in result.output


def test_the_divergence_is_reported_and_names_the_file(tmp_path, monkeypatch):
    """A refusal the operator cannot see is indistinguishable from a step that ran."""
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    _diverge(tmp_path)

    result = runner.invoke(app, ["upgrade"])
    assert "Blocked" in result.output
    assert "acme.py" in result.output


def test_the_orphan_is_not_deleted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    orphan = _diverge(tmp_path)

    runner.invoke(app, ["upgrade"])
    assert orphan.is_file(), "the whole point of the guard is that this file survives"


def test_the_rest_of_the_upgrade_still_lands(tmp_path, monkeypatch):
    """The headline: one blocked step must not cancel the other twenty."""
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    _diverge(tmp_path)

    # Something upgrade is responsible for restoring, deleted.
    skill = tmp_path / ".claude" / "skills" / "dk-mesh" / "SKILL.md"
    assert skill.is_file()
    skill.unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "pin retained" in result.output
    assert skill.is_file(), "a blocked runtime-base vendor cancelled the rest of the upgrade"
