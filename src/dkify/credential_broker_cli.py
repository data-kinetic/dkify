"""Explicit broker token handoff; ordinary commands print non-secret evidence. [NOLOG]"""
from __future__ import annotations

import sys
import typer
from rich.console import Console

from dkify import auth, credential_broker as broker
from dkify.credential_store import CredentialStoreError
from dkify.output import emit_json

github_app = typer.Typer(help="Short-lived GitHub installation grants from Carbon.", no_args_is_help=True)
console = Console()


def _run(call):
    try:
        return call()
    except CredentialStoreError as exc:
        console.print(str(exc), markup=False)
        raise typer.Exit(1)


@github_app.command("issue")
def issue(
    repository: str = typer.Option(..., "--repository", help="Registered Carbon repository UUID."),
    org: str = typer.Option(..., "--org"),
    contents: str = typer.Option("read", "--contents"),
    pull_requests: str | None = typer.Option(None, "--pull-requests"),
    profile: str = typer.Option("default", "--profile"),
    api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base"),
):
    """Store one narrowed grant in the common keyring or secure file; never print its token."""
    permissions = {"contents": contents}
    if pull_requests is not None:
        permissions["pull_requests"] = pull_requests
    result = _run(lambda: broker.issue(repository_id=repository, permissions=permissions,
                                      org_id=org, profile=profile, api_base=api_base))
    emit_json(data=result)


@github_app.command("status")
def status(grant_id: str, org: str = typer.Option(..., "--org"),
           profile: str = typer.Option("default", "--profile"),
           api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base")):
    """Read the broker audit and expiry; does not claim live provider access."""
    emit_json(data=_run(lambda: broker.inspect(grant_id, org_id=org, profile=profile, api_base=api_base)))


@github_app.command("token")
def token(grant_id: str, org: str = typer.Option(..., "--org"),
          profile: str = typer.Option("default", "--profile"),
          api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base")):
    """Write only the active short-lived token to stdout for an explicit process handoff."""
    value = _run(lambda: broker.token(grant_id, org_id=org, profile=profile, api_base=api_base))
    sys.stdout.write(value + "\n")


@github_app.command("revoke")
def revoke(grant_id: str, org: str = typer.Option(..., "--org"),
           profile: str = typer.Option("default", "--profile"),
           api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base")):
    """Revoke using the saved token; retain it if acknowledgement is lost."""
    emit_json(data=_run(lambda: broker.revoke(grant_id, org_id=org, profile=profile, api_base=api_base)))
