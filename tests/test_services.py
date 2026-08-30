"""Tests for dkify services (state I/O, ensure_compose, sanitize, status)."""

from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify import services as svc

runner = CliRunner()


def test_read_state_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    state = svc.read_state()
    assert state["pg_port"] == 5544
    assert state["metabase_port"] == 3300
    assert state["pg_user"] == "dk"
    assert state["provisioned"] == {}


def test_write_then_read_state(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    state = svc.read_state()
    state["pg_port"] = 6000
    state["provisioned"]["proj/gtm"] = {"db": "proj_gtm", "role": "proj_gtm", "password": "x"}
    svc.write_state(state)

    again = svc.read_state()
    assert again["pg_port"] == 6000
    assert again["provisioned"]["proj/gtm"]["db"] == "proj_gtm"


def test_ensure_compose_copies_template(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    path = svc.ensure_compose()
    assert path.exists()
    assert "postgres" in path.read_text()
    # state file initialized
    assert (svc.services_dir() / "services.yaml").exists()


def test_compose_env_carries_ports(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    state = svc.read_state()
    env = svc._compose_env(state)
    assert env["DK_PG_PORT"] == "5544"
    assert env["DK_METABASE_PORT"] == "3300"


def test_sanitize():
    assert svc._sanitize("My-Proj.1") == "my_proj_1"
    assert svc._sanitize("9lives") == "p_9lives"
    assert svc._sanitize("!!!") == "db"


def test_status_runs_without_docker(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.setattr(svc, "_docker_available", lambda: False)
    result = runner.invoke(app, ["services", "status"])
    assert result.exit_code == 0
    assert "shared services" in result.output


def test_provision_requires_docker(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.setattr(svc, "_docker_available", lambda: False)
    result = runner.invoke(app, ["services", "provision", "proj", "gtm"])
    assert result.exit_code == 1
    assert "docker not found" in result.output


def test_provision_writes_state(tmp_path, monkeypatch):
    """Provision with docker stubbed out — verify state bookkeeping + idempotency."""
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.setattr(svc, "_docker_available", lambda: True)
    monkeypatch.setattr(svc, "_compose", lambda *a, **k: None)
    monkeypatch.setattr(svc, "_wait_for_postgres", lambda *a, **k: None)
    monkeypatch.setattr(svc, "_psql_exec", lambda *a, **k: None)

    r1 = runner.invoke(app, ["services", "provision", "My-Proj", "gtm"])
    assert r1.exit_code == 0, r1.output
    state = svc.read_state()
    entry = state["provisioned"]["My-Proj/gtm"]
    assert entry["db"] == "my_proj_gtm"
    pw = entry["password"]

    # Re-run is idempotent: same password retained.
    r2 = runner.invoke(app, ["services", "provision", "My-Proj", "gtm"])
    assert r2.exit_code == 0
    assert svc.read_state()["provisioned"]["My-Proj/gtm"]["password"] == pw
