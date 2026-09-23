from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

import typer
import yaml
from rich.console import Console

from dkify import attribution
from dkify.control_plane import Client, ControlPlaneError, absolute_empty_destination
from dkify.output import emit_json

project_app = typer.Typer(help="Create, provision, and inspect Carbon projects.", no_args_is_help=True)
repository_app = typer.Typer(help="Discover and manage Carbon-visible repositories.", no_args_is_help=True)
execution_profile_app = typer.Typer(help="Manage named hosted execution profiles.", no_args_is_help=True)
console = Console()


def _resolve_named(items: list[dict], value: str, kind: str) -> dict:
    matches = [item for item in items if value in (item.get("id"), item.get("slug"), item.get("fullName"))]
    if len(matches) != 1:
        raise ControlPlaneError(f"{kind} is not unique: {value}")
    return matches[0]


def _load_manifest(path: Path) -> dict:
    data = yaml.safe_load(path.read_text()) or {}
    source = Path(__file__).resolve().parents[2] / "schemas/dk.project.provision.v1.json"
    schema_path = source if source.exists() else Path(str(files("dkify.schemas").joinpath("exported/dk.project.provision.v1.json")))
    from dkify.run_sync import _validate

    errors = _validate(data, json.loads(schema_path.read_text()), "project provision manifest")
    if errors:
        raise ControlPlaneError("Invalid project provision manifest: " + "; ".join(errors))
    return data


def _state_path(operation_id: str) -> Path:
    root = Path(os.environ.get("DK_PROVISIONS_HOME", Path.home() / ".dk/provisions"))
    return root / f"{operation_id}.json"


def _save_state(operation_id: str, state: dict) -> None:
    path = _state_path(operation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n")


def _bootstrap(client: Client, operation: dict, state: dict) -> dict:
    destination = Path(state["into"])
    remote = operation["result"]["repository"]["clone_url"]
    if not (destination / ".git").is_dir():
        if destination.exists() and any(destination.iterdir()):
            raise ControlPlaneError("Checkout destination contains non-provisioning files")
        destination.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", remote, str(destination)], check=True)
        state.setdefault("steps", {})["cloned"] = True
        _save_state(operation["id"], state)
    actual_remote = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=destination, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    if actual_remote != remote:
        raise ControlPlaneError("Retained checkout remote differs from the provisioned repository")
    if not (destination / ".dk/config.yaml").exists():
        # --no-runtime: this is unattended control-plane provisioning — clone, init, commit,
        # push — and `.dk/.venv` is gitignored, so building it here buys the pushed repo
        # nothing while adding a pip install (network, minutes) to every provision. The
        # operator builds it locally with `bash .dk/scripts/bash/setup-runtime.sh` (or
        # `dkify check` will say so) once they actually work in the checkout.
        init = [
            sys.executable, "-m", "dkify", "init", state["name"],
            "--profile", state["install_profile"], "--no-git", "--no-runtime",
        ]
        if state["agents"]:
            init += ["--ai", ",".join(state["agents"])]
        subprocess.run(init, cwd=destination, check=True)
        state.setdefault("steps", {})["initialized"] = True
        _save_state(operation["id"], state)
    _name, _email = attribution.name_email(destination)
    env = {
        **os.environ,
        # `destination` is mid-bootstrap and may have no `.dk/` yet, so this resolves to
        # the packaged default — which is the right answer for the commit that CREATES
        # the project, and becomes the project's own rule from its next commit on.
        "GIT_AUTHOR_NAME": _name, "GIT_AUTHOR_EMAIL": _email,
        "GIT_COMMITTER_NAME": _name, "GIT_COMMITTER_EMAIL": _email,
    }
    if subprocess.run(["git", "status", "--porcelain"], cwd=destination, check=True, capture_output=True, text=True).stdout:
        subprocess.run(["git", "add", "-A"], cwd=destination, check=True, env=env)
        subprocess.run([
            "git", "commit", "-m", "chore: bootstrap project with dkify", "-m",
            attribution.trailer(destination),
        ], cwd=destination, check=True, env=env)
        state.setdefault("steps", {})["committed"] = True
        _save_state(operation["id"], state)
    default_branch = operation["result"]["repository"].get("default_branch") or "main"
    subprocess.run(["git", "push", "-u", "origin", f"HEAD:{default_branch}"], cwd=destination, check=True, env=env)
    state.setdefault("steps", {})["pushed"] = True
    _save_state(operation["id"], state)
    response = client.post(
        f"project-provisions/{operation['id']}/resume", {"localBootstrapComplete": True}
    )
    if response["operation"]["status"] == "COMPLETED":
        _state_path(operation["id"]).unlink(missing_ok=True)
    return response


def _client(profile: str, org: str | None, api_base: str | None) -> Client:
    return Client(profile=profile, org_id=org, api_base=api_base)


def _show(call):
    try: emit_json(data=call())
    except ControlPlaneError as exc:
        console.print(str(exc)); raise typer.Exit(1)
    except subprocess.CalledProcessError:
        console.print("Local bootstrap failed; the remote repository and resumable operation were retained")
        raise typer.Exit(1)


@project_app.command("list")
def list_projects(profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    _show(lambda: _client(profile, org, api_base).get("projects"))


@project_app.command("show")
def show_project(project: str, profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        client = _client(profile, org, api_base)
        matches = [item for item in client.get("projects").get("projects", []) if project in (item.get("id"), item.get("slug"))]
        if len(matches) != 1: raise ControlPlaneError(f"Project is not unique: {project}")
        return client.get(f"projects/{matches[0]['id']}")
    _show(run)


@project_app.command("create")
def create_project(name: str, repository: list[str] = typer.Option(..., "--repository"), default_profile: str = typer.Option(None, "--default-profile"), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        client = _client(profile, org, api_base)
        connected = client.get("repositories").get("repositories", [])
        ids = []
        for requested in repository:
            matches = [item for item in connected if requested in (item.get("id"), item.get("fullName"))]
            if len(matches) != 1: raise ControlPlaneError(f"Repository is not uniquely connected: {requested}")
            ids.append(matches[0]["id"])
        body = {"name": name, "repositoryIds": ids}
        if default_profile:
            profiles = client.get("execution-profiles").get("profiles", [])
            body["defaultExecutionProfileId"] = _resolve_named(profiles, default_profile, "Execution profile")["id"]
        return client.post("projects", body)
    _show(run)


@project_app.command("set-default-profile")
def set_default_profile(project: str, execution_profile: str, profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        client = _client(profile, org, api_base)
        projects = [item for item in client.get("projects").get("projects", []) if project in (item.get("id"), item.get("slug"))]
        profiles = [item for item in client.get("execution-profiles").get("profiles", []) if execution_profile in (item.get("id"), item.get("slug"))]
        if len(projects) != 1 or len(profiles) != 1: raise ControlPlaneError("Project and execution profile must resolve uniquely")
        return client.patch(f"projects/{projects[0]['id']}", {"defaultExecutionProfileId": profiles[0]["id"]})
    _show(run)


@project_app.command("provision")
def provision(name: str, create_repository: str = typer.Option(None, "--create-repository"), into: str = typer.Option(None, "--into"), manifest: Path = typer.Option(None, "--manifest"), install_profile: str = typer.Option("full", "--install-profile"), agent: list[str] = typer.Option([], "--agent"), topic: list[str] = typer.Option([], "--topic"), mesh_tag: str = typer.Option("dk", "--mesh-tag"), default_profile: str = typer.Option(None, "--default-profile"), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        nonlocal name, create_repository, into, install_profile, agent, topic, mesh_tag, default_profile
        if manifest:
            data = _load_manifest(manifest)
            project = data.get("project") or {}; repo = data.get("repository") or {}; scaffold = data.get("dkify") or {}
            name = project.get("name", name); create_repository = repo.get("create", create_repository); into = repo.get("into", into)
            topic = repo.get("topics", topic); install_profile = scaffold.get("profile", install_profile); agent = scaffold.get("agents", agent)
            mesh_tag = data.get("meshTag", mesh_tag); default_profile = data.get("defaultExecutionProfile", default_profile)
        if not create_repository or not into: raise ControlPlaneError("--create-repository and --into are required")
        if not agent: raise ControlPlaneError("At least one --agent is required")
        destination = absolute_empty_destination(into)
        client = _client(profile, org, api_base)
        profiles = client.get("execution-profiles").get("profiles", [])
        selected = next((item for item in profiles if default_profile in (item.get("id"), item.get("slug"))), None) if default_profile else None
        if default_profile and not selected: raise ControlPlaneError("Default execution profile was not found")
        # Stable across a lost response or repeated invocation: Carbon owns the
        # durable operation, so a CLI restart must not create a second repository.
        key_material = "\0".join((client.org_id, create_repository.lower(), name))
        key = f"dkify-project-{hashlib.sha256(key_material.encode()).hexdigest()}"
        project_data = (data.get("project") if manifest else {}) or {}
        response = client.post("project-provisions", {
            "name": name,
            "createRepository": create_repository,
            "topics": topic,
            "meshTag": mesh_tag,
            "agents": agent,
            "dkifyProfile": install_profile,
            **{field: project_data[field] for field in ("slug", "description", "outcome") if project_data.get(field) is not None},
            **({"defaultExecutionProfileId": selected["id"]} if selected else {}),
        }, idempotency_key=key)
        operation = response["operation"]
        state = {"name": name, "into": str(destination), "install_profile": install_profile, "agents": agent,
                 "profile": profile, "org": client.org_id, "api_base": client.api_base}
        _save_state(operation["id"], state)
        if operation["status"] == "AWAITING_INSTALLATION_ACCESS": return response
        return _bootstrap(client, operation, state)
    _show(run)


@project_app.command("resume")
def resume(operation_id: str, profile: str = typer.Option(None, "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        path = _state_path(operation_id)
        if not path.exists():
            raise ControlPlaneError("No local provisioning state exists for this operation")
        state = json.loads(path.read_text())
        client = _client(profile or state["profile"], org or state["org"], api_base or state["api_base"])
        response = client.post(f"project-provisions/{operation_id}/resume", {"localBootstrapComplete": False})
        if response["operation"]["status"] == "AWAITING_INSTALLATION_ACCESS":
            return response
        return _bootstrap(client, response["operation"], state)
    _show(run)


@repository_app.command("list")
def list_repositories(available: bool = typer.Option(False, "--available"), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    _show(lambda: _client(profile, org, api_base).get("repositories/available" if available else "repositories"))


@repository_app.command("topics")
def topics(repository: str, add: list[str] = typer.Option([], "--add"), remove: list[str] = typer.Option([], "--remove"), dry_run: bool = typer.Option(False, "--dry-run"), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        client = _client(profile, org, api_base)
        matches = [item for item in client.get("repositories").get("repositories", []) if repository in (item.get("id"), item.get("fullName"))]
        if len(matches) != 1: raise ControlPlaneError(f"Repository is not uniquely connected: {repository}")
        return client.patch(f"repositories/{matches[0]['id']}/topics", {"add": add, "remove": remove, "dryRun": dry_run})
    _show(run)


@execution_profile_app.command("list")
def list_profiles(profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    _show(lambda: _client(profile, org, api_base).get("execution-profiles"))


@execution_profile_app.command("show")
def show_profile(execution_profile: str, profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    _show(lambda: _client(profile, org, api_base).get(f"execution-profiles/{execution_profile}"))


def _profile_body(name, slug, runner, agent, model, gate, budget_cents, strategy, enabled):
    values = {"name": name, "slug": slug, "runner": runner.upper() if runner else None, "agent": agent,
              "modelAlias": model, "gates": gate, "budgetCents": budget_cents, "strategy": strategy, "enabled": enabled}
    return {key: value for key, value in values.items() if value is not None}


@execution_profile_app.command("create")
def create_profile(name: str, slug: str = typer.Option(...), runner: str = typer.Option(...), agent: str = typer.Option(...), model: str = typer.Option(...), gate: list[str] = typer.Option([], "--gate"), budget_cents: int = typer.Option(...), strategy: str = typer.Option("safe"), enabled: bool = typer.Option(True), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    _show(lambda: _client(profile, org, api_base).post("execution-profiles", _profile_body(name, slug, runner, agent, model, gate or "all", budget_cents, strategy, enabled)))


@execution_profile_app.command("update")
def update_profile(execution_profile: str, name: str = typer.Option(None), slug: str = typer.Option(None), runner: str = typer.Option(None), agent: str = typer.Option(None), model: str = typer.Option(None), gate: list[str] = typer.Option(None, "--gate"), all_gates: bool = typer.Option(False, "--all-gates"), budget_cents: int = typer.Option(None), strategy: str = typer.Option(None), enabled: bool = typer.Option(None), profile: str = typer.Option("default", "--profile"), org: str = typer.Option(None, "--org"), api_base: str = typer.Option(None, "--api-base")):
    def run():
        if all_gates and gate:
            raise ControlPlaneError("--all-gates and --gate cannot be combined")
        client = _client(profile, org, api_base)
        selected = _resolve_named(
            client.get("execution-profiles").get("profiles", []),
            execution_profile,
            "Execution profile",
        )
        return client.patch(
            f"execution-profiles/{selected['id']}",
            _profile_body(name, slug, runner, agent, model, "all" if all_gates else gate, budget_cents, strategy, enabled),
        )

    _show(run)
