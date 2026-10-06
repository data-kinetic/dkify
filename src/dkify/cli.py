"""DK — Spec-Driven Development CLI for multi-agent AI workflows."""

import typer

from dkify import BANNER, __version__
from dkify.pin import PinGroup, enforce

app = typer.Typer(
    cls=PinGroup,
    name="dkify",
    help="DK — Spec-Driven Development CLI. Initialize and manage spec-driven projects across Claude, Codex, and goose.",
    no_args_is_help=True,
)
from dkify.output import console



@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    no_refresh: bool = typer.Option(False, "--no-refresh", help="Skip automatic/optional cache refresh; explicit sync probes and drift still use the network."),
    version: bool = typer.Option(False, "--version", "-v", help="Show version and exit."),
):
    if version:
        console.print(f"[bold]dkify[/bold] v{__version__}")
        raise typer.Exit()
    enforce(ctx)
    from dkify.config import refresh
    refresh.maybe(ctx)
    if ctx.invoked_subcommand is None:
        console.print(BANNER, style="bold cyan")
        console.print(f"  dkify v{__version__}\n")
        raise typer.Exit()


# Import and register subcommands
from dkify.scaffold.init import init_command  # noqa: E402
from dkify.check import check_command  # noqa: E402
from dkify.agents_cli import agents_app  # noqa: E402
from dkify.auth_cli import auth_app  # noqa: E402
from dkify.connect_cli import connect_app  # noqa: E402
from dkify.secrets_cli import secrets_app  # noqa: E402
from dkify.fleet_cli import fleet_app  # noqa: E402
from dkify.auto_cli import auto_app  # noqa: E402
from dkify.implement_cli import implement_app, swarm_app  # noqa: E402
from dkify.tags_cli import tag_app  # noqa: E402
from dkify.context_cli import context_app  # noqa: E402
from dkify.graph_cli import graph_app  # noqa: E402
from dkify.profile import profile_app  # noqa: E402
from dkify.config_cli import config_app  # noqa: E402
from dkify.configure_cli import configure_command  # noqa: E402
from dkify.doctor import doctor_command  # noqa: E402
from dkify.namespace_cli import namespace_app  # noqa: E402
from dkify.mcp import mcp_app  # noqa: E402
from dkify.mesh import mesh_app  # noqa: E402
from dkify.distributor import distributor_app  # noqa: E402
from dkify.services import services_app  # noqa: E402
from dkify.packs import pack_app  # noqa: E402
from dkify.scaffold.upgrade import upgrade_command  # noqa: E402
from dkify.upgrades_cli import app as upgrades_app  # noqa: E402
from dkify.migrate import migrate_command  # noqa: E402
from dkify.telemetry.cli import telemetry_app  # noqa: E402
from dkify.store.cli import models_app, store_app  # noqa: E402
from dkify.project_cli import execution_profile_app, project_app, repository_app  # noqa: E402

app.command(name="init")(init_command)
app.command(name="check")(check_command)
app.command(name="doctor")(doctor_command)
app.command(name="upgrade")(upgrade_command)
app.add_typer(upgrades_app, name="upgrades")
app.command(name="migrate")(migrate_command)
app.add_typer(agents_app, name="agents")
app.add_typer(auth_app, name="auth")
app.add_typer(connect_app, name="connect")
app.add_typer(secrets_app, name="secrets")
app.add_typer(fleet_app, name="fleet")
app.add_typer(auto_app, name="auto")
app.add_typer(implement_app, name="implement")
app.add_typer(swarm_app, name="swarm")
app.add_typer(tag_app, name="tag")
app.add_typer(context_app, name="context")
app.add_typer(namespace_app, name="namespace")
app.add_typer(graph_app, name="graph")
app.add_typer(profile_app, name="profile")
from dkify.commands_cli import commands_app
app.add_typer(commands_app, name="commands")
app.add_typer(config_app, name="config")
app.command(name="configure")(configure_command)
app.add_typer(mcp_app, name="mcp")
app.add_typer(mesh_app, name="mesh")
app.add_typer(distributor_app, name="distributor")
app.add_typer(services_app, name="services")
app.add_typer(pack_app, name="pack")
app.add_typer(telemetry_app, name="telemetry")
app.add_typer(store_app, name="store")
app.add_typer(models_app, name="models")
app.add_typer(project_app, name="project")
app.add_typer(repository_app, name="repository")
app.add_typer(execution_profile_app, name="execution-profile")

from dkify.feature_cli import feature_app  # noqa: E402
app.add_typer(feature_app, name="feature")

from dkify.routing_cli import routing_app
from dkify.fidelity import fidelity_app
app.add_typer(routing_app, name="routing")
app.add_typer(fidelity_app, name="fidelity")

from dkify.runs_cli import runs_app  # noqa: E402
app.add_typer(runs_app, name="runs")

from dkify.harness_cli import harness_app  # noqa: E402
app.add_typer(harness_app, name="harness")

from dkify.conductor_cli import conductor_app  # noqa: E402
app.add_typer(conductor_app, name="conductor")

from dkify.worker_cli import worker_app
app.add_typer(worker_app, name="worker")

from dkify.clean_cli import clean_command  # noqa: E402
app.command(name="clean")(clean_command)
