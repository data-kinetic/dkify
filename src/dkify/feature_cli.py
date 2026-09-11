"""Publish certified feature task sequences to the matching Carbon project. [NOLOG]"""
from pathlib import Path
import subprocess

import typer
from rich.console import Console

from dkify import auth, task_sync
from dkify.credential_store import CredentialStoreError

feature_app = typer.Typer(help="Publish certified feature task sequences.", no_args_is_help=True)
console = Console()


@feature_app.command("publish")
def publish(feature: str, repository: str = typer.Option(..., "--repository"),
            project: str = typer.Option(..., "--project"), org: str = typer.Option(..., "--org"),
            api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base"),
            profile: str = typer.Option("default", "--profile"),
            dry_run: bool = typer.Option(False, "--dry-run")) -> None:
    """Prepare once against the current publication, then deliver with a retained If-Match base."""
    from dkify.pipeline.refinement import RefinementRequired
    try:
        payload = task_sync.build_payload(Path.cwd(), feature=feature, repository_id=repository, project_id=project)
        if dry_run:
            console.print_json(data=payload)
            return
        queued = task_sync.prepare(Path.cwd(), payload, profile=profile, org_id=org, api_base=api_base)
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
        console.print_json(data={"publication_id": queued["id"], **report})
        if report["conflicted"]:
            console.print("Review the current remote publication and commit a new source revision before publishing again.")
            raise typer.Exit(1)
    except (CredentialStoreError, RefinementRequired, ValueError, subprocess.CalledProcessError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)


@feature_app.command("sync")
def sync(org: str = typer.Option(..., "--org"), api_base: str = typer.Option(auth.DEFAULT_API_BASE, "--api-base"),
         profile: str = typer.Option("default", "--profile")) -> None:
    """Replay prepared publications without changing their source or comparison base."""
    try:
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
    except CredentialStoreError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print_json(data=report)
    if report["conflicted"]:
        raise typer.Exit(1)
