"""dkify upgrades — evaluate available fixes across repo deployments.

`dkify upgrades --scan [paths...]` runs the same offline manifest-vs-template
classification as `dkify check --updates`, but for MULTIPLE checkouts at once —
typically the sibling repos where dkify is deployed (carbon-monorepo, dk-alchemy).
One command answers "which of my repos have the conductor / gates / budget fix,
which don't, and what's the diff".

No repository writes: it reads each checkout's `.dk/manifest.json` and compares
against the CURRENT dkify's templates. --manifest verifies that this installation
and its templates match an accepted stable baseline; HTTPS manifests require a read. Application remains a separate explicit `dkify upgrade --packs` decision.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from dkify.output import emit_json
from dkify.scaffold.init import _find_templates_dir
from dkify.config import read_config

app = typer.Typer(help="Evaluate available dkify fixes across repo deployments.", no_args_is_help=True)
console = Console()


def proposal_source(manifest: str | None = None) -> dict:
    """Describe the actual renderer; refuse a release label for other template bytes."""
    from dkify import release_baseline
    from dkify.updater import validate_stable_version

    identity = release_baseline.installed_identity()
    source = {"accepted": False, "status": "unaccepted-current-installation", "installed": identity}
    if not manifest:
        return source
    accepted = release_baseline.load(manifest)
    validate_stable_version(accepted)
    comparison = release_baseline.compare(accepted, identity)
    source.update({"baseline_id": accepted["id"], "expected": comparison["expected"]})
    if comparison["status"] != "matched" or os.environ.get("DK_TEMPLATES_DIR"):
        source.update({"status": "mismatch", "error": "Run this scan with the accepted dkify installation and without DK_TEMPLATES_DIR; no proposal was generated"})
        return source
    source.update({"accepted": True, "status": "accepted-stable-baseline"})
    return source


def _scan_one(repo: Path, *, packs: bool = True) -> dict:
    """A read-only proposal: file classifications plus the full upgrade check verdict."""
    import subprocess
    import sys

    import yaml

    from dkify import __version__
    from dkify.agents import INTEGRATIONS
    from dkify.packs import available_packs
    from dkify.scaffold.artifacts import build_core_plan, build_pack_plan
    from dkify.scaffold.manifest import load as load_manifest
    from dkify.scaffold.refresh import Mode, Status, apply, reconcile_dropped

    try:
        # T027: strict — reporting a config that will not parse is the point of
        # this command, and the lenient read would compare against `{}` instead.
        config = read_config(repo, strict=True)
        m = load_manifest(repo)
        if m.state in ("future", "corrupt", "missing"):
            return {"error": f"manifest {m.state} — cannot compare"}
        ai = config.get("ai", [])
        if isinstance(ai, str):
            ai = [ai]
        templates = _find_templates_dir()
        distributor = config.get("distributor") or {}
        enabled = distributor.get("mode") in ("on", True) if isinstance(distributor, dict) else False
        plan = build_core_plan(
            repo, config, templates, agents=ai, install_distributor=enabled,
            install_mesh=(config.get("mesh") or {}).get("mode", "off") != "off",
            install_plane=bool((config.get("plane") or {}).get("enabled")),
        )
        blocked = []
        if packs:
            registry = available_packs(templates)
            for slug in config.get("packs") or []:
                entry = registry.get(slug) or next((v for v in registry.values() if v.get("slug") == slug), None)
                if entry is None:
                    blocked.append(f"Installed pack {slug} is not available in this release")
                else:
                    plan.extend(build_pack_plan(repo, slug, entry, templates, agents=ai))
        report = apply(plan, m, repo, mode=Mode.CHECK, dkify_version=__version__, want_diff=True)
        prefixes = tuple({".dk/commands/"} | {str(INTEGRATIONS[a]().command_dir(repo).relative_to(repo)) + "/" for a in ai if a in INTEGRATIONS})
        dropped = reconcile_dropped(plan, m, repo, prefixes=prefixes, mode=Mode.CHECK)
        # Upgrade also checks configuration merges, vendored runtimes and rehoming.
        # Reuse that entrypoint instead of silently omitting those non-artifact checks.
        command = [sys.executable, "-m", "dkify", "upgrade", "--check", "--diff"] + (["--packs"] if packs else [])
        check = subprocess.run(command, cwd=repo, capture_output=True, text=True, timeout=120, check=False)
        if check.returncode not in (0, 1) or (check.returncode == 1 and "Drift found." not in check.stdout):
            return {"error": "Complete upgrade check failed", "details": check.stdout}
        classifications = [{"path": o.artifact.rel, "owner": o.artifact.owner, "status": o.status.value,
                            "note": o.note, "diff": o.diff} for o in report.outcomes]
        return {"behind": [o.artifact.rel for o in report.of(Status.UPDATE)],
                "missing": [o.artifact.rel for o in report.of(Status.ADD)],
                "conflicts": [o.artifact.rel for o in report.of(Status.CONFLICT)],
                "blocked": blocked + [o.artifact.rel for o in report.of(Status.BLOCKED, Status.UNTRACKED)],
                "classifications": classifications,
                "dropped": [{"path": o.rel, "action": o.action} for o in dropped],
                "pending": bool(check.returncode or report.has_drift or blocked or dropped),
                "coverage": "core-and-installed-packs" if packs else "core-only",
                "proposal": check.stdout, "apply": "dkify upgrade" + (" --packs" if packs else "")}
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        return {"error": f"Cannot evaluate repository ({type(exc).__name__})"}


@app.command("scan")
def cmd_scan(
    paths: Annotated[list[str] | None, typer.Argument(help="Repo paths to scan. Default: the current checkout.")] = None,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show the complete upgrade proposal."),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable per-repository proposal."),
    packs: bool = typer.Option(True, "--packs/--core-only", help="Include installed packs by default."),
    manifest: str = typer.Option(None, "--manifest", help="Bind proposals to this accepted stable baseline; the current installation must match."),
) -> None:
    """Evaluate available fixes across the given (default: this) repo deployments."""
    from dkify.release_baseline import BaselineError
    from dkify.updater import UpdateError
    try:
        source = proposal_source(manifest)
    except (BaselineError, UpdateError, OSError):
        source = {"accepted": False, "status": "unconfirmed", "error": "Accepted stable baseline could not be validated; no proposal was generated"}
    if "error" in source:
        if json_output:
            emit_json(data={"schema": "dk.upgrade-proposals.v1", "source": source, "repositories": []})
        else:
            console.print(source["error"], markup=False)
        raise typer.Exit(2)
    if not paths:
        paths = ["."]

    rows = []
    for raw in paths:
        repo = Path(raw).resolve()
        if not repo.is_dir():
            console.print(f"[red]not a directory: {repo}[/red]")
            raise typer.Exit(2)
        rows.append((repo, _scan_one(repo, packs=packs)))

    if json_output:
        emit_json(data={"schema": "dk.upgrade-proposals.v1", "source": source, "repositories": [{"path": str(p), **r} for p, r in rows]})
        raise typer.Exit(2 if any("error" in r for _, r in rows) else 1 if any(r["pending"] for _, r in rows) else 0)

    console.print("Proposal source: " + source["status"], markup=False)
    table = Table(title="dkify fixes available across deployments", show_header=True)
    table.add_column("repo", style="cyan")
    table.add_column("behind", justify="right", style="yellow")
    table.add_column("missing", justify="right", style="yellow")
    table.add_column("conflict", justify="right", style="red")
    table.add_column("state", style="green")

    any_pending = False
    any_error = False
    for repo, res in rows:
        if "error" in res:
            any_error = True
            table.add_row(repo.name, "—", "—", "—", f"[red]{res['error']}[/red]")
            continue
        behind, missing, conflicts = res["behind"], res["missing"], res["conflicts"]
        any_pending = any_pending or res["pending"]
        state = "up to date" if not res["pending"] else "proposal available"
        table.add_row(
            repo.name, str(len(behind)), str(len(missing)), str(len(conflicts)), state
        )
        if verbose:
            console.print(res["proposal"], markup=False)
            for reason in res["blocked"]:
                console.print(reason, markup=False)
    console.print(table)

    console.print("\n  [dim]run `dkify upgrades scan --verbose` for details, or "
                  "`dkify upgrade --check` inside a repo to preview what would change.[/dim]")
    raise typer.Exit(2 if any_error else 1 if any_pending else 0)
