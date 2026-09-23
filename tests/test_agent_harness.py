"""Agent × harness × shared-services test loop.

A single parametrized sweep over the live `INTEGRATIONS` registry (so it can never
drift as agents are added) proving that *every* supported agent:

- **A** scaffolds its command + context files and passes `dkify check`, and
- **A2** wires a domain pack into the machine-global shared services (provisioning
  recorded under `DK_SERVICES_DIR`, the "not provisioned" warning clears).

Plus agent-independent proofs that the shared-services bridge holds end-to-end:

- **B** three projects scaffolded by three *different* agents share one
  `services.yaml` (entries coexist, never clobber).
- **C** the vendored `dk_runtime` resolves the exact db/role/password the CLI
  (`dkify services`) provisioned — the writer↔reader bridge over one
  `DK_SERVICES_DIR` — falling back to SQLite when Postgres is unreachable.
- **D** an opt-in live tier (real Docker Postgres), skipped unless
  `DK_LIVE_SERVICES=1` and `docker` is present.

Hermetic by default: Docker is stubbed (mirroring `tests/test_services.py`) and the
runtime falls back to SQLite (mirroring `tests/test_runtime_base.py`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify import services as svc
from tests.catalog import ALL_COMMANDS as COMMANDS
from dkify.agents import INTEGRATIONS

# Reused fixtures/helpers from the existing suite (tests/ is a package).
from tests.test_packs import _make_templates_with_pack, _use_templates
from tests.test_runtime_base import RUNTIME_BASE, _make_pack

runner = CliRunner()

# Drive the loop from the registry itself — adding an agent auto-extends coverage.
AGENTS = list(INTEGRATIONS)


def _git_init(path) -> None:
    subprocess.run(["git", "init", str(path)], capture_output=True)


def _stub_docker(monkeypatch) -> None:
    """Make `dkify services provision` write state without touching Docker."""
    monkeypatch.setattr(svc, "_docker_available", lambda: True)
    monkeypatch.setattr(svc, "_compose", lambda *a, **k: None)
    monkeypatch.setattr(svc, "_wait_for_postgres", lambda *a, **k: None)
    monkeypatch.setattr(svc, "_psql_exec", lambda *a, **k: None)


# ---------------------------------------------------------------------------
# A. Per-agent harness loop
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("agent", AGENTS)
def test_agent_scaffolds_and_checks(agent, tmp_path, monkeypatch):
    """Every registered agent scaffolds its commands + context and passes check."""
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.chdir(tmp_path)
    _git_init(tmp_path)

    result = runner.invoke(
        app,
        ["init", "proj", "--profile", "full", "--ai", agent, "--profile", "full", "--no-git", "--no-interactive", "--distributor", "off"],
    )
    assert result.exit_code == 0, result.output

    integration = INTEGRATIONS[agent]()
    # Every canonical command renders to this agent's native location.
    for cmd_name, _ in COMMANDS:
        assert integration.command_path(tmp_path, cmd_name).is_file(), f"{agent}:{cmd_name}"
    # Context/instruction file written.
    assert integration.context_file_path(tmp_path).is_file(), f"{agent} context file"
    # Agent recorded in config.
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert agent in (config.get("ai") or []), config.get("ai")

    # DK-OS-v3: `check` FAILs a gate that resolves through the missing `.dk/.venv` (this
    # suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP); stand one in so this
    # stays a test of the per-agent harness, not of the unrelated venv finding.
    (tmp_path / ".dk" / ".venv").mkdir(parents=True, exist_ok=True)
    check = runner.invoke(app, ["check"])
    assert check.exit_code == 0, check.output


@pytest.mark.parametrize("agent", AGENTS)
def test_agent_pack_and_shared_services(agent, tmp_path, monkeypatch):
    """Each agent wires a pack into the shared services: provisioning is recorded
    under DK_SERVICES_DIR and `dkify check` stops warning it's unprovisioned."""
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    monkeypatch.setenv("DEMO_API_KEY", "x")  # satisfy the pack's required env → OK line
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app,
        ["init", "proj", "--profile", "full", "--ai", agent, "--profile", "full", "--no-git", "--no-interactive",
         "--distributor", "off", "--packs", "demo"],
    )
    assert result.exit_code == 0, result.output

    # Pack + shared runtime base scaffolded; pack command renders for this agent.
    # Nested — `init` creates `.dk/packs/` now, so `pack_dir()` no longer falls back to the
    # sibling layout on a fresh project. This line read `.dk-demo` when the fallback was the
    # de-facto default for every project the CLI had ever created.
    assert (tmp_path / ".dk" / "packs" / "demo").is_dir()
    assert (tmp_path / ".dk" / "runtime-base" / "dk_runtime" / "db.py").is_file()
    integration = INTEGRATIONS[agent]()
    assert integration.command_path(tmp_path, "demo.setup").is_file(), agent
    config = yaml.safe_load((tmp_path / ".dk" / "config.yaml").read_text())
    assert "demo" in (config.get("packs") or [])

    # DK-OS-v3: `check` FAILs a gate that resolves through the missing `.dk/.venv` (this
    # suite never builds it — see conftest.DKIFY_SKIP_RUNTIME_SETUP); stand one in so this
    # stays a test of pack provisioning, not of the unrelated venv finding.
    (tmp_path / ".dk" / ".venv").mkdir(parents=True, exist_ok=True)

    # Before provisioning: check warns the pack DB isn't provisioned.
    before = runner.invoke(app, ["check"])
    assert before.exit_code == 0, before.output
    assert "database not provisioned" in before.output

    # Provision into the shared services (Docker stubbed).
    _stub_docker(monkeypatch)
    prov = runner.invoke(app, ["services", "provision", "proj", "demo"])
    assert prov.exit_code == 0, prov.output

    # The single shared services.yaml now records this project/pack DB.
    state = svc.read_state()
    assert "proj/demo" in (state.get("provisioned") or {})

    # After provisioning: the warning is gone and the pack reports OK.
    after = runner.invoke(app, ["check"])
    assert after.exit_code == 0, after.output
    assert "database not provisioned" not in after.output
    assert "pack 'demo' installed" in after.output


# ---------------------------------------------------------------------------
# B. Cross-agent coexistence — they share one services state, never clobber
# ---------------------------------------------------------------------------


def test_agents_share_one_services_state(tmp_path, monkeypatch):
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    _stub_docker(monkeypatch)

    trio = ["claude", "gemini", "goose"]
    for agent in trio:
        proj_dir = tmp_path / f"proj-{agent}"
        proj_dir.mkdir()
        monkeypatch.chdir(proj_dir)
        name = f"proj-{agent}"
        init = runner.invoke(
            app,
            ["init", name, "--ai", agent, "--profile", "full", "--no-git", "--no-interactive",
             "--distributor", "off", "--packs", "demo"],
        )
        assert init.exit_code == 0, init.output
        prov = runner.invoke(app, ["services", "provision", name, "demo"])
        assert prov.exit_code == 0, prov.output

    # All three projects coexist in the one shared services.yaml.
    provisioned = svc.read_state().get("provisioned") or {}
    for agent in trio:
        assert f"proj-{agent}/demo" in provisioned, provisioned


# ---------------------------------------------------------------------------
# C. Runtime resolves the SAME shared services the CLI provisioned
# ---------------------------------------------------------------------------


@pytest.fixture
def dk_runtime(monkeypatch):
    """Import the vendored dk_runtime package fresh (respects sys.path patch)."""
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    for mod in list(sys.modules):
        if mod == "dk_runtime" or mod.startswith("dk_runtime."):
            del sys.modules[mod]
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("pandas")
    import dk_runtime  # noqa

    return dk_runtime


def test_runtime_reads_cli_provisioned_db(tmp_path, dk_runtime, monkeypatch):
    """The CLI writer (`dkify services provision`) and the runtime reader
    (`dk_runtime`) share one services.yaml via DK_SERVICES_DIR. The runtime
    resolves the provisioned db/role/password; offline it still falls back to
    SQLite and writes."""
    import pandas as pd

    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    _stub_docker(monkeypatch)

    # CLI side: provision proj/gtm into the shared state.
    prov = runner.invoke(app, ["services", "provision", "proj", "gtm"])
    assert prov.exit_code == 0, prov.output

    # Runtime side: read it back (same DK_SERVICES_DIR).
    creds = dk_runtime.read_services_state().get("provisioned", {}).get("proj/gtm")
    assert creds and creds["db"] == "proj_gtm"
    # provisioned_db lives on the services submodule (not re-exported at top level).
    assert dk_runtime.services.provisioned_db("proj", "gtm")["role"] == "proj_gtm"

    # A pack whose config name matches the project → the {name}/{slug} lookup hits.
    _make_pack(tmp_path, slug="gtm")  # writes .dk-gtm/config.yaml with name: proj
    monkeypatch.chdir(tmp_path)
    ctx = dk_runtime.PackContext("gtm")
    db = dk_runtime.Database(ctx)

    params = db._pg_params()
    assert params["name"] == "proj_gtm"
    assert params["user"] == "proj_gtm"
    assert params["password"] == creds["password"]
    assert params["host"] == "127.0.0.1"
    assert str(params["port"]) == "5544"

    # No real Postgres reachable → SQLite fallback still works.
    assert db.kind() == "sqlite"
    n = db.write_table("metrics", pd.DataFrame({"metric": ["arr"], "value": [1]}), run_date="2026-06-25")
    assert n == 1


# ---------------------------------------------------------------------------
# D. Opt-in live tier (real Docker Postgres)
# ---------------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(
    not (shutil.which("docker") and os.environ.get("DK_LIVE_SERVICES")),
    reason="live tier needs Docker + DK_LIVE_SERVICES=1",
)
def test_live_shared_services_end_to_end(tmp_path, dk_runtime, monkeypatch):
    import pandas as pd

    monkeypatch.setenv("DK_SERVICES_DIR", str(tmp_path / "svc"))
    try:
        up = runner.invoke(app, ["services", "up", "postgres"])
        assert up.exit_code == 0, up.output
        prov = runner.invoke(app, ["services", "provision", "proj", "gtm"])
        assert prov.exit_code == 0, prov.output

        creds = dk_runtime.provisioned_db("proj", "gtm")
        assert creds and creds["db"] == "proj_gtm"

        _make_pack(tmp_path, slug="gtm")
        monkeypatch.chdir(tmp_path)
        db = dk_runtime.Database(dk_runtime.PackContext("gtm"))
        assert db.kind() == "postgres"
        n = db.write_table(
            "metrics", pd.DataFrame({"metric": ["arr"], "value": [1]}), run_date="2026-06-25"
        )
        assert n == 1
    finally:
        runner.invoke(app, ["services", "down"])
