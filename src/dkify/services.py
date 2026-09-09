"""dkify services — machine-global shared services (Postgres + on-demand Metabase).

A single Postgres instance and an on-demand Metabase live under a user-level
directory (`~/.dk/services/`, override with `DK_SERVICES_DIR`), managed by a
canonical `docker-compose.yml` copied from the CLI templates. Every dkify
project/pack gets its own database + role (one per project+pack) provisioned
into the shared Postgres, so all projects reference one source of truth.

The resolved connection is published to `~/.dk/services/services.yaml`; pack
runtimes (via the vendored `dk_runtime`) read it from there instead of
hard-coding ports.

Mirrors the structural pattern of `dkify/mesh.py` and `dkify/distributor.py`.
"""

from __future__ import annotations

import os
import stat
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.table import Table

console = Console()

services_app = typer.Typer(help="Machine-global shared services (Postgres + on-demand Metabase).")

# Defaults are intentionally non-standard ports to avoid colliding with a
# locally-installed Postgres (5432) or a dev server on 3000.
DEFAULT_STATE = {
    "host": "127.0.0.1",
    "pg_port": 5544,
    "pg_user": "dk",
    "pg_password": "dk",
    "pg_db": "dk",
    "metabase_port": 3300,
    "provisioned": {},  # "<project>/<pack>": {db, role, password}
}

VALID_TARGETS = ("postgres", "metabase", "all")


# ---------- locations ----------


def services_dir() -> Path:
    override = os.environ.get("DK_SERVICES_DIR")
    return Path(override) if override else Path.home() / ".dk" / "services"


def _compose_file() -> Path:
    return services_dir() / "docker-compose.yml"


def _state_path() -> Path:
    return services_dir() / "services.yaml"


def _find_templates_dir() -> Path:
    """Locate the CLI templates dir (shared logic with init)."""
    from dkify.scaffold.init import _find_templates_dir as _ft

    return _ft()


# ---------- state I/O ----------


def read_state() -> dict:
    path = _state_path()
    state = dict(DEFAULT_STATE)
    state["provisioned"] = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text()) or {}
        for k, v in loaded.items():
            state[k] = v
    state.setdefault("provisioned", {})
    return state


def write_state(state: dict) -> None:
    """Persist the services state, and make sure it is not group- or world-readable.

    `chmod` after the write rather than trusting the umask, exactly as `auth.save()` does
    and for the same reason. This file is not only bookkeeping: `provision` stores the
    generated Postgres role password here in cleartext under `provisioned[...]`, and a
    permissive umask — common on a developer machine — left it 0644.
    """
    services_dir().mkdir(parents=True, exist_ok=True)
    path = _state_path()
    path.write_text(yaml.dump(state, default_flow_style=False, sort_keys=False))
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def _compose_env(state: dict) -> dict:
    env = dict(os.environ)
    env.update(
        {
            "DK_PG_PORT": str(state["pg_port"]),
            "DK_PG_USER": state["pg_user"],
            "DK_PG_PASSWORD": state["pg_password"],
            "DK_PG_DB": state["pg_db"],
            "DK_METABASE_PORT": str(state["metabase_port"]),
        }
    )
    return env


# ---------- setup ----------


def ensure_compose() -> Path:
    """Copy the canonical compose file into the services dir if missing."""
    dest = _compose_file()
    if not dest.exists():
        services_dir().mkdir(parents=True, exist_ok=True)
        src = _find_templates_dir() / "services" / "docker-compose.yml"
        shutil.copyfile(src, dest)
    if not _state_path().exists():
        write_state(read_state())
    return dest


def _docker_available() -> bool:
    return shutil.which("docker") is not None


def _compose(state: dict, *args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "-f", str(_compose_file()), *args]
    return subprocess.run(
        cmd,
        env=_compose_env(state),
        check=check,
        text=True,
        capture_output=capture,
    )


def _require_docker() -> None:
    if not _docker_available():
        console.print("[red]docker not found.[/red] Install Docker Desktop / engine to use shared services.")
        raise typer.Exit(1)


# ---------- commands ----------


@services_app.command("up")
def up(
    target: str = typer.Argument("postgres", help="postgres | metabase | all"),
):
    """Start shared services. `postgres` (default) or include `metabase` (on-demand)."""
    if target not in VALID_TARGETS:
        console.print(f"[red]Invalid target '{target}'. Use one of: {', '.join(VALID_TARGETS)}[/red]")
        raise typer.Exit(1)
    _require_docker()
    ensure_compose()
    state = read_state()
    profiles: list[str] = []
    if target in ("metabase", "all"):
        profiles = ["--profile", "metabase"]
    _compose(state, *profiles, "up", "-d")
    console.print(f"[green]✓[/green] services up ([bold]{target}[/bold])")
    console.print(f"  Postgres: {state['host']}:{state['pg_port']} (user={state['pg_user']}, db={state['pg_db']})")
    if target in ("metabase", "all"):
        console.print(f"  Metabase: http://{state['host']}:{state['metabase_port']}")


@services_app.command("down")
def down():
    """Stop all shared services (data volumes are preserved)."""
    _require_docker()
    if not _compose_file().exists():
        console.print("Services not initialized; nothing to stop.")
        return
    _compose(read_state(), "--profile", "metabase", "down")
    console.print("[green]✓[/green] services stopped (volumes preserved)")


@services_app.command("status")
def status():
    """Show shared-services status and provisioned databases."""
    state = read_state()
    table = Table(title="dkify shared services")
    table.add_column("Setting")
    table.add_column("Value")
    table.add_row("services dir", str(services_dir()))
    table.add_row("compose", "present" if _compose_file().exists() else "[yellow]not initialized[/yellow]")
    table.add_row("postgres", f"{state['host']}:{state['pg_port']}")
    table.add_row("metabase", f"http://{state['host']}:{state['metabase_port']}")
    console.print(table)

    if _docker_available() and _compose_file().exists():
        console.print("\n[bold]Containers:[/bold]")
        _compose(state, "ps", check=False)

    prov = state.get("provisioned") or {}
    if prov:
        ptable = Table(title="Provisioned databases")
        ptable.add_column("project/pack")
        ptable.add_column("database")
        ptable.add_column("role")
        for key, meta in prov.items():
            ptable.add_row(key, meta.get("db", ""), meta.get("role", ""))
        console.print(ptable)


def _sanitize(name: str) -> str:
    """Postgres-safe identifier: lowercase, alnum + underscore."""
    s = re.sub(r"[^a-zA-Z0-9_]", "_", name).lower().strip("_")
    if not s:
        s = "db"
    if s[0].isdigit():
        s = f"p_{s}"
    return s


@services_app.command("provision")
def provision(
    project: str = typer.Argument(..., help="Project name."),
    pack: str = typer.Argument(..., help="Pack slug (e.g. gtm, cf, kw)."),
):
    """Create a per-project/pack database + role in the shared Postgres (idempotent)."""
    _require_docker()
    ensure_compose()
    state = read_state()

    db = f"{_sanitize(project)}_{_sanitize(pack)}"
    role = db
    key = f"{project}/{pack}"
    existing = (state.get("provisioned") or {}).get(key)
    password = existing["password"] if existing else secrets.token_hex(12)

    # Ensure Postgres is up before provisioning.
    _compose(state, "up", "-d", "postgres")
    _wait_for_postgres(state)

    # Idempotent CREATE ROLE / CREATE DATABASE via psql in the container.
    sql = f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
    CREATE ROLE "{role}" LOGIN PASSWORD '{password}';
  END IF;
END $$;
SELECT 'CREATE DATABASE "{db}" OWNER "{role}"'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '{db}')\\gexec
GRANT ALL PRIVILEGES ON DATABASE "{db}" TO "{role}";
"""
    _psql_exec(state, sql)

    state.setdefault("provisioned", {})[key] = {"db": db, "role": role, "password": password}
    write_state(state)

    console.print(f"[green]✓[/green] provisioned [bold]{db}[/bold] (role {role})")
    console.print("  Add to the project's .env.local:")
    console.print(f"    DK_PG_HOST={state['host']}")
    console.print(f"    DK_PG_PORT={state['pg_port']}")
    console.print(f"    {pack.upper()}_DB_NAME={db}")
    console.print(f"    {pack.upper()}_DB_USER={role}")
    console.print(f"    {pack.upper()}_DB_PASSWORD={password}")


@services_app.command("psql")
def psql():
    """Open a psql shell into the shared Postgres."""
    _require_docker()
    ensure_compose()
    state = read_state()
    _compose(state, "up", "-d", "postgres")
    subprocess.run(
        ["docker", "compose", "-f", str(_compose_file()), "exec", "postgres", "psql", "-U", state["pg_user"]],
        env=_compose_env(state),
    )


@services_app.command("metabase")
def metabase():
    """Start Metabase (on-demand) and print its URL + the data-source connection."""
    _require_docker()
    ensure_compose()
    state = read_state()
    _compose(state, "--profile", "metabase", "up", "-d")
    url = f"http://{state['host']}:{state['metabase_port']}"
    console.print(f"[green]✓[/green] Metabase up: {url}")
    console.print("  Add the shared Postgres as a data source:")
    console.print("    host: host.docker.internal   port: 5432")
    console.print(f"    user: {state['pg_user']}   password: {state['pg_password']}")
    console.print("    (use a provisioned db name from `dkify services status`)")


# ---------- helpers ----------


def _wait_for_postgres(state: dict, retries: int = 20) -> None:
    import time

    for _ in range(retries):
        proc = _compose(
            state, "exec", "-T", "postgres", "pg_isready", "-U", state["pg_user"], check=False, capture=True
        )
        if proc.returncode == 0:
            return
        time.sleep(1)
    console.print("[yellow]warning:[/yellow] Postgres did not report ready; continuing anyway.")


def _psql_exec(state: dict, sql: str) -> None:
    subprocess.run(
        [
            "docker", "compose", "-f", str(_compose_file()),
            "exec", "-T", "postgres", "psql", "-U", state["pg_user"], "-d", state["pg_db"], "-v", "ON_ERROR_STOP=1",
        ],
        input=sql,
        env=_compose_env(state),
        text=True,
        check=True,
    )
