"""Publish certified feature task sequences to the matching Carbon project. [NOLOG]"""
from pathlib import Path
import subprocess

import typer

from dkify import auth, task_sync
from dkify.credential_store import CredentialStoreError
from dkify.output import emit_json

feature_app = typer.Typer(help="Publish certified feature task sequences.", no_args_is_help=True)
from dkify.output import console
from dkify import output


@feature_app.command("publish")
def publish(feature: str, repository: str = typer.Option(None, "--repository"),
            project: str = typer.Option(None, "--project"), org: str = typer.Option(None, "--org"),
            api_base: str = typer.Option(None, "--api-base"),
            profile: str = typer.Option(None, "--profile"),
            dry_run: bool = typer.Option(False, "--dry-run")) -> None:
    """Prepare once against the current publication, then deliver with a retained If-Match base."""
    from dkify.pipeline.refinement import RefinementRequired
    try:
        from dkify.enrollment import destination
        bound = destination(Path.cwd(), repository=repository, project=project, org=org, api_base=api_base, profile=profile)
        repository, project, org, api_base, profile = (bound[k] for k in ("repository_id", "project_id", "org_id", "api_base", "profile"))
        if not repository or not project:
            raise ValueError("Enroll with a project or supply --repository and --project")
        payload = task_sync.build_payload(Path.cwd(), feature=feature, repository_id=repository, project_id=project)
        if dry_run:
            emit_json(data=payload)
            return
        queued = task_sync.prepare(Path.cwd(), payload, profile=profile, org_id=org, api_base=api_base)
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
        emit_json(data={"publication_id": queued["id"], **report})
        if report["conflicted"]:
            console.print("Review the current remote publication and commit a new source revision before publishing again.")
            raise typer.Exit(1)
    except (CredentialStoreError, RefinementRequired, ValueError, subprocess.CalledProcessError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)


@feature_app.command("sync")
def sync(org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base"),
         profile: str = typer.Option(None, "--profile")) -> None:
    """Replay prepared publications without changing their source or comparison base."""
    try:
        from dkify.enrollment import destination
        bound = destination(Path.cwd(), org=org, api_base=api_base, profile=profile)
        org, api_base, profile = (bound[k] for k in ("org_id", "api_base", "profile"))
        report = task_sync.sync(Path.cwd(), profile=profile, org_id=org, api_base=api_base)
    except (CredentialStoreError, ValueError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    emit_json(data=report)
    if report["conflicted"]:
        raise typer.Exit(1)
