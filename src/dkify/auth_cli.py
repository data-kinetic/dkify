"""`dkify auth` — log in to the hosted mesh and telemetry."""

from __future__ import annotations

import typer
from rich.console import Console

from dkify import auth

auth_app = typer.Typer(help="Credentials for the hosted mesh and telemetry.", no_args_is_help=True)
console = Console()


@auth_app.command("login")
def cmd_login(
    org: str = typer.Option(None, "--org", help="Clerk organization id (org_...)."),
    api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base"),
    token: str = typer.Option(
        None, "--token",
        help="A Clerk API key. Omit to be prompted, so it is not left in your shell history.",
    ),
    profile: str = typer.Option("default", "--profile"),
) -> None:
    """Store a credential for this machine.

    The token is prompted for rather than passed as an argument by default: an argument
    lands in shell history and in the process list, where anyone on the box can read it.
    """
    if not token:
        token = typer.prompt("API token", hide_input=True).strip()
    if not token:
        console.print("[red]No token given.[/red]")
        raise typer.Exit(1)
    if not org:
        org = typer.prompt("Organization id (org_...)").strip()

    credential = auth.Credential(org_id=org, token=token, api_base=api_base)

    # Verify before storing. A credential that is saved and then turns out not to work
    # sends the user looking at their mesh config instead of at their token.
    from dkify.mesh.backends.http import HttpBackend

    health = HttpBackend(api_base=api_base, org_id=org, token=token).health()
    if health != "ok":
        console.print(f"[red]That credential did not work:[/red] {health}")
        console.print("  Nothing was saved.")
        raise typer.Exit(1)

    path = auth.save(credential, profile)
    console.print(f"  [green]saved[/green] {path}  [dim](mode 0600)[/dim]")
    console.print(f"  org: {org}   api: {api_base}\n")
    console.print("  Point a project at it:  dkify mesh init --mode on-http\n")


@auth_app.command("status")
def cmd_status(profile: str = typer.Option("default", "--profile")) -> None:
    """Who this machine is, and whether the credential still works. Never prints the token."""
    credential = auth.load(profile)
    if credential is None:
        console.print("[dim]Not logged in.[/dim]  dkify auth login")
        raise typer.Exit(1)

    for key, value in credential.redacted().items():
        console.print(f"  {key:12} {value}")
    if credential.expired:
        console.print("\n[yellow]This credential has expired.[/yellow]  dkify auth login")
        raise typer.Exit(1)
    if credential.expires_at is None:
        # Say so rather than letting a silent `expires_at: null` read as "not expired".
        # `login` has never recorded an expiry, so the check above cannot fire for any
        # credential this CLI created — and a status line that omits that is claiming a
        # check ran when nothing was compared.
        console.print(
            "\n  [dim]no expiry recorded — this cannot tell you whether the token has "
            "lapsed; only the live check below can.[/dim]"
        )

    from dkify.mesh.backends.http import HttpBackend

    health = HttpBackend(
        api_base=credential.api_base, org_id=credential.org_id, token=credential.token
    ).health()
    colour = "green" if health == "ok" else "yellow"
    console.print(f"\n  [{colour}]{health}[/{colour}]\n")
    if health != "ok":
        raise typer.Exit(1)


@auth_app.command("logout")
def cmd_logout(profile: str = typer.Option("default", "--profile")) -> None:
    """Forget the stored credential."""
    if auth.forget(profile):
        console.print(f"  [green]removed[/green] profile {profile}")
    else:
        console.print(f"  [dim]no profile {profile} to remove[/dim]")
