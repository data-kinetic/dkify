"""`dkify fleet` — the fleet's state, and what is worth fixing about it.

    watch       findings, remembered across runs so each is reported once
    stability   is everything up RIGHT NOW — a verdict and an exit code
    upgrade     activate the accepted stable global dkify wheel

These lived as three shell scripts in `.dk/scripts/bash/` and were copied between
machines by hand, which meant the machine most in need of a current watcher was the one
least likely to have it. As subcommands they arrive with the binary.

Exit codes are the point of `watch` and `stability`, so they are deliberate:

    watch       0 = nothing NEW (known findings may still be listed)   1 = new findings
    stability   0 = stable                                             1 = not stable
    upgrade     0 = current, or upgraded, or safely refused            1 = drift/failed

`watch` exits 0 on a known finding on purpose. Wired into CI, a non-zero for something
already recorded is an alarm nobody can silence except by fixing an unrelated backlog,
and an alarm that cannot be silenced gets muted.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import typer

from dkify import fleet
from dkify.output import emit_json

fleet_app = typer.Typer(
    help="The fleet: what every project is doing, and what is worth fixing.",
    no_args_is_help=True,
)
from dkify.output import console
from dkify import output

_COLOUR = {"high": "red", "medium": "yellow", "low": "cyan", "info": "dim"}

def _roster(overrides: list[str] | None) -> list[tuple[str, Path, str]]:
    from dkify.config import read_config
    root = Path.cwd()
    if not overrides:
        config = read_config(root).get("fleet") or {}
        configured = config.get("repos") or []
        if not isinstance(configured, list):
            raise typer.BadParameter("fleet.repos must be a list of name=path[=owner/repo] entries")
        overrides = configured or [f"{fleet.project_name(root) or root.name}={root}"]
    roster = []
    for item in overrides:
        if not isinstance(item, str):
            raise typer.BadParameter("fleet.repos entries must be strings")
        parts = item.split("=", 2)
        if len(parts) < 2 or not parts[0] or not parts[1]:
            raise typer.BadParameter("--repo wants name=path[=owner/repo]")
        path = Path(parts[1]).expanduser()
        if not path.is_absolute():
            path = root / path
        roster.append((parts[0], path.resolve(), parts[2] if len(parts) > 2 else ""))
    return roster


def _gather(repos: list[tuple[str, Path, str]], *, offline: bool, alerts: bool) -> fleet.FleetState:
    state = fleet.FleetState()
    from dkify.release_baseline import check
    state.baseline_check = check(Path.cwd(), offline=offline)
    from concurrent.futures import ThreadPoolExecutor
    def gather(entry):
        name, path, slug = entry
        repo = fleet.gather_repo(name, path, slug, fetch=not offline)
        if repo.exists and alerts and not offline:
            repo.open_alert_issues = fleet.count_alert_issues(slug)
            if repo.open_alert_issues is None:
                repo.errors = (*repo.errors, "GitHub alert census is unconfirmed")
        return repo
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(repos)))) as pool:
        state.repos = list(pool.map(gather, repos))
    dkify_repo = next((p for n, p, _ in repos if n == "dkify"), None)
    state.dkify_repo = dkify_repo
    if dkify_repo:
        observed = next(r for r in state.repos if r.path == dkify_repo)
        state.dkify_checkout_behind = observed.behind_main or 0
        state.dkify_install_drift = fleet.installed_package_drift(dkify_repo)
    claims = {}
    for _, path, _ in repos:
        name = fleet.project_name(path)
        mode, _, read_only = fleet.read_mesh_config(path)
        if name and mode not in (None, "off") and not read_only:
            claims.setdefault(name, []).append(str(path / ".dk/config.yaml"))
    state.project_claims = {name: tuple(paths) for name, paths in claims.items()}

    profile = fleet.load_profile()
    if profile:
        state.credential_has_expiry = profile.get("expires_at") is not None
        depth, directory = fleet.queue_depth(profile.get("org_id", ""))
        state.queue_depth, state.queue_dir = depth, directory
        org_slug, state.hosted_probe_skipped = fleet.fleet_org_slug(
            (path for _, path, _ in repos), profile.get("org_id", ""))
        if offline:
            state.hosted_probe_skipped = ""
        elif org_slug:
            state.hosted_probe = fleet.probe_hosted_mesh(
                profile.get("api_base", ""), org_slug, profile.get("token", "")
            )
            state.enrolled = fleet.fetch_enrolled({**profile, "org_slug": org_slug})
    return state


@fleet_app.command("watch")
def cmd_watch(
    only: str = typer.Option(None, "--only", help="Comma-separated detector names."),
    ledger: Path = typer.Option(None, "--ledger", help="Where findings are remembered."),
    offline: bool = typer.Option(False, "--offline", help="No network: skip fetch and probes."),
    no_alerts: bool = typer.Option(False, "--no-alerts", help="Skip the GitHub issue census."),
    list_detectors: bool = typer.Option(False, "--list", help="Print detector names and exit."),
    repo: list[str] = typer.Option(None, "--repo", help="name=path[=owner/repo]; repeatable."),
) -> None:
    """What did we learn that is worth fixing?

    Each finding is reported once and dated from when it first appeared. Exits non-zero
    only when something is NEW.
    """
    if list_detectors:
        for name in sorted(fleet.DETECTORS):
            console.print(f"  {name}")
        raise typer.Exit(0)

    names = [n.strip() for n in only.split(",")] if only else None
    path = ledger or Path.home() / ".dk" / "watch" / "findings.tsv"
    state = _gather(_roster(repo), offline=offline, alerts=not no_alerts)
    try:
        findings = fleet.run_detectors(state, names)
    except fleet.FleetError as exc:
        output.error(exc, console=console)
        raise typer.Exit(2)

    book = fleet.Ledger(path)
    now = fleet.utc_now()
    console.print(f"\n  [bold]fleet watch[/bold] [dim]{now}[/dim]\n")
    changed = book.observe(findings, now, scope=names or sorted(fleet.DETECTORS))
    new = 0
    for finding in findings:
        colour = _COLOUR[finding.severity]
        seen = book.first_seen(finding.slug)
        if seen and finding.slug not in changed:
            console.print(f"  [{colour}]{finding.severity:<6}[/{colour}] {finding.repo:<12} {finding.title}")
            console.print(f"         [dim](known since {seen})[/dim]")
        else:
            new += 1
            console.print(
                f"  [{colour}]{finding.severity:<6}[/{colour}] {finding.repo:<12} {finding.title}  [bold]NEW[/bold]"
            )
            console.print(f"         [dim]{finding.evidence}[/dim]")
            book.record(finding, now)
    console.print(f"\n  [dim]{len(findings)} finding(s), {new} new · ledger: {path}[/dim]\n")
    raise typer.Exit(1 if new else 0)


@fleet_app.command("stability")
def cmd_stability(
    offline: bool = typer.Option(False, "--offline", help="No network: local checks only."),
    repo: list[str] = typer.Option(None, "--repo", help="name=path[=owner/repo]; repeatable."),
) -> None:
    """Is everything up right now? Exits 0 only when it is.

    Deliberately narrower than `watch`: only conditions somebody can act on in the next
    few minutes. A backlog item is not an outage, and a gate that fails on one teaches
    people to ignore the gate.
    """
    failures: list[str] = []

    def line(label: str, value: str, ok: bool) -> None:
        mark = "[green]ok[/green]" if ok else "[red]FAIL[/red]"
        console.print(f"  {label:<34} {value}  {mark}")
        if not ok:
            failures.append(label)

    console.print("\n  [bold]local repos[/bold]")
    state = _gather(_roster(repo), offline=offline, alerts=False)
    for observed in state.repos:
        detail = "; ".join(observed.errors) if observed.errors else f"{observed.branch}, {len(observed.dirty)} edited"
        line(observed.name, f"{detail} (observed {observed.observed_at})", observed.exists and not observed.errors and observed.behind_main == 0)

    if state.hosted_probe:
        console.print("\n  [bold]hosted mesh[/bold]")
        for path, status in sorted(state.hosted_probe.items()):
            line(f"GET mesh/{path.split('?')[0]}", str(status), status == 200)
        line("mesh queue", f"{state.queue_depth} pending", state.queue_depth == 0)

    console.print("")
    if failures:
        console.print(f"  [red]NOT STABLE[/red] — {len(failures)} check(s) failing\n")
        raise typer.Exit(1)
    console.print("  [green]STABLE[/green]\n")


@fleet_app.command("upgrade")
def cmd_upgrade(
    check: bool = typer.Option(False, "--check", help="Preview without installing or writing."),
    repo: Path = typer.Option(None, "--repo", help="Read baseline configuration here; never install checkout source."),
    manifest: str = typer.Option(None, "--manifest", help="Explicit accepted baseline file or HTTPS URL."),
    extra: list[str] = typer.Option(None, "--extra", help="Installation extras; default preserves prior extras or runtime."),
) -> None:
    """Stage, verify and atomically activate the accepted stable wheel."""
    from dkify import updater, release_baseline
    try:
        root = (repo or Path.cwd()).expanduser().resolve()
        location = manifest or release_baseline.configured_manifest(root)
        if not manifest and location and "://" not in location and not Path(location).expanduser().is_absolute():
            location = str(root / location)
        accepted = release_baseline.load(location)
        report = updater.update(accepted, check=check, extras=extra)
        emit_json(data=report)
        if check and report["status"] != "current":
            raise typer.Exit(1)
    except updater.UpdateDeferred as exc:
        emit_json(data={"status": "deferred", "reason": str(exc)})
    except (updater.UpdateError, release_baseline.BaselineError, OSError, ValueError):
        console.print("[red]Accepted update could not be completed. Check the manifest, artifact and installation state.[/red]")
        raise typer.Exit(1)


@fleet_app.command("prepare-artifact")
def cmd_prepare_artifact(manifest: str = typer.Option(..., "--manifest"),
                         wheel: Path = typer.Option(..., "--wheel"),
                         output: Path = typer.Option(None, "--output"),
                         url: str = typer.Option(None, "--url", help="Optional final HTTPS wheel location.")) -> None:
    """Attach a verified wheel to an already certified baseline, without changing acceptance."""
    from dkify import updater, release_baseline
    import json
    try:
        enriched = updater.prepare_artifact(release_baseline.load(manifest), wheel, url=url)
        if output:
            # Refuse overwriting the operator's accepted source or any existing artifact.
            with output.open("x") as handle:
                handle.write(json.dumps(enriched, indent=2) + "\n")
        else:
            emit_json(data=enriched)
    except (updater.UpdateError, release_baseline.BaselineError, OSError, ValueError):
        console.print("Artifact preparation failed; check provenance, baseline and output path")
        raise typer.Exit(1)


@fleet_app.command("rollback")
def cmd_rollback() -> None:
    """Restore the previous global installation without changing repositories."""
    from dkify import updater
    try:
        emit_json(data=updater.rollback())
    except (updater.UpdateError, OSError) as exc:
        console.print(str(exc))
        raise typer.Exit(1)


@fleet_app.command("schedule")
def cmd_schedule(manifest: str = typer.Option(..., "--manifest"),
                 enable: bool = typer.Option(False, "--enable"),
                 disable: bool = typer.Option(False, "--disable")) -> None:
    """Preview an opt-in daily updater, or explicitly enable/disable it."""
    from dkify.update_schedule import configure
    from dkify.updater import UpdateError
    try:
        emit_json(data=configure(manifest, enable=enable, disable=disable))
    except (UpdateError, OSError, subprocess.SubprocessError) as exc:
        console.print(str(exc))
        raise typer.Exit(1)


@fleet_app.command("snapshot")
def cmd_snapshot(org: str = typer.Option(..., "--org"), profile: str = typer.Option("default", "--profile"),
                 api_base: str = typer.Option("https://api.datakinetic.com", "--api-base"),
                 tag: str = typer.Option(None, "--tag"), limit: int = typer.Option(50, "--limit"),
                 offset: int = typer.Option(0, "--offset")) -> None:
    """Read hosted memberships, checkouts and process liveness without merging identities."""
    from dkify.fleet_session import snapshot, FleetSessionError
    from dkify.credential_store import CredentialStoreError
    try:
        emit_json(data=snapshot(org_id=org, profile=profile, api_base=api_base, tag=tag, limit=limit, offset=offset))
    except (FleetSessionError, CredentialStoreError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)


@fleet_app.command("run", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def cmd_run(ctx: typer.Context, org: str = typer.Option(..., "--org"),
            repository: str = typer.Option(..., "--repository"), agent: str = typer.Option(..., "--agent"),
            profile: str = typer.Option("default", "--profile"),
            api_base: str = typer.Option("https://api.datakinetic.com", "--api-base"),
            tag: list[str] = typer.Option(None, "--tag"), run_id: str = typer.Option(None, "--run-id")) -> None:
    """Register a process and heartbeat until its command exits: fleet run OPTIONS -- COMMAND ARGS."""
    from dkify.fleet_session import managed_session, FleetSessionError
    from dkify.credential_store import CredentialStoreError
    command = list(ctx.args)
    if command and command[0] == "--":
        command.pop(0)
    if not command:
        console.print("Provide a command after --")
        raise typer.Exit(2)
    try:
        with managed_session(Path.cwd(), repository_id=repository, agent=agent, org_id=org, profile=profile,
                             api_base=api_base, tags=tag or ["dk"], run_id=run_id) as session:
            from dkify.runtime.local_context import child_environment
            with child_environment(session) as child_env:
                result = subprocess.run(command, check=False, env=child_env)
            session.finish("completed" if result.returncode == 0 else "failed")
        raise typer.Exit(result.returncode)
    except (FleetSessionError, CredentialStoreError, OSError) as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)


@fleet_app.command("baseline")
def cmd_baseline(manifest: str = typer.Option(None, "--manifest", help="Accepted local file or configured published HTTPS URL."),
                 offline: bool = typer.Option(False, "--offline")) -> None:
    """Compare the installed source and version to a certified Carbon/dkify release baseline."""
    from dkify.release_baseline import check
    report = check(Path.cwd(), manifest, offline=offline)
    emit_json(data=report)
    if report["status"] != "matched":
        raise typer.Exit(1)
