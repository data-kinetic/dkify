"""`dkify fleet` — the fleet's state, and what is worth fixing about it.

    watch       findings, remembered across runs so each is reported once
    stability   is everything up RIGHT NOW — a verdict and an exit code
    upgrade     keep the one globally-installed dkify current with GitHub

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
from rich.console import Console

from dkify import fleet

fleet_app = typer.Typer(
    help="The fleet: what every project is doing, and what is worth fixing.",
    no_args_is_help=True,
)
console = Console()

_COLOUR = {"high": "red", "medium": "yellow", "low": "cyan", "info": "dim"}

#: The default roster. `--repo name=path[=owner/repo]` overrides it entirely, so this is
#: a convenience and never a constraint.
_DEFAULT_REPOS: tuple[tuple[str, str, str], ...] = (
    ("dk-mcp", "~/Code/dk-mcp", "data-kinetic/dk-mcp"),
    ("dkify", "~/Code/dkify", "data-kinetic/dkify"),
    ("dk-alchemy", "~/Code/dk-alchemy", "data-kinetic/dk-alchemy"),
    ("carbon", "~/Code/data-kinetic-carbon-monorepo", "data-kinetic/data-kinetic-carbon-monorepo"),
    ("dk-data", "~/Code/dk-data", "data-kinetic-research/dk-data"),
    ("ship-it-2.0", "~/Code/ship-it-2.0", "data-kinetic/ship-it-2.0"),
)


def _roster(overrides: list[str] | None) -> list[tuple[str, Path, str]]:
    if not overrides:
        return [(n, Path(p).expanduser(), s) for n, p, s in _DEFAULT_REPOS]
    roster: list[tuple[str, Path, str]] = []
    for item in overrides:
        parts = item.split("=")
        if len(parts) < 2:
            raise typer.BadParameter(f"--repo wants name=path[=owner/repo], got {item!r}")
        name, path = parts[0], Path(parts[1]).expanduser()
        roster.append((name, path, parts[2] if len(parts) > 2 else ""))
    return roster


def _gather(repos: list[tuple[str, Path, str]], *, offline: bool, alerts: bool) -> fleet.FleetState:
    state = fleet.FleetState()
    from dkify.release_baseline import check
    state.baseline_check = check(Path.cwd(), offline=offline)
    for name, path, slug in repos:
        repo = fleet.gather_repo(name, path, slug, fetch=not offline)
        if repo.exists and alerts and not offline:
            repo.open_alert_issues = fleet.count_alert_issues(slug)
        state.repos.append(repo)

    dkify_repo = next((p for n, p, _ in repos if n == "dkify"), Path.home() / "Code/dkify")
    state.dkify_repo = dkify_repo
    if (dkify_repo / ".git").is_dir():
        behind = fleet._git(dkify_repo, "rev-list", "--count", "HEAD..origin/main")
        state.dkify_checkout_behind = int(behind) if behind.isdigit() else 0
        state.dkify_install_drift = fleet.installed_package_drift(dkify_repo)

    state.project_claims = fleet.find_project_claims(Path.home() / "Code")

    profile = fleet.load_profile()
    if profile:
        state.credential_has_expiry = profile.get("expires_at") is not None
        depth, directory = fleet.queue_depth(profile.get("org_id", ""))
        state.queue_depth, state.queue_dir = depth, directory
        if not offline:
            state.hosted_probe = fleet.probe_hosted_mesh(
                profile.get("api_base", ""), profile.get("org_id", ""), profile.get("token", "")
            )
            state.enrolled = fleet.fetch_enrolled(profile)
    return state


@fleet_app.command("watch")
def cmd_watch(
    only: str = typer.Option(None, "--only", help="Comma-separated detector names."),
    ledger: Path = typer.Option(None, "--ledger", help="Where findings are remembered."),
    offline: bool = typer.Option(False, "--offline", help="No network: skip fetch and probes."),
    no_alerts: bool = typer.Option(False, "--no-alerts", help="Skip the GitHub issue census."),
    list_detectors: bool = typer.Option(False, "--list", help="Print detector names and exit."),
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
    state = _gather(_roster(None), offline=offline, alerts=not no_alerts)
    try:
        findings = fleet.run_detectors(state, names)
    except fleet.FleetError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2)

    book = fleet.Ledger(path)
    now = fleet.utc_now()
    console.print(f"\n  [bold]fleet watch[/bold] [dim]{now}[/dim]\n")
    new = 0
    for finding in findings:
        colour = _COLOUR[finding.severity]
        seen = book.first_seen(finding.slug)
        if seen:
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
    for name, path, _slug in _roster(None):
        repo = fleet.gather_repo(name, path, fetch=not offline)
        if not repo.exists:
            line(name, "no checkout", True)
            continue
        detail = f"{repo.branch}, {len(repo.dirty)} edited"
        line(name, detail, repo.behind_main == 0)

    profile = fleet.load_profile()
    if profile and not offline:
        console.print("\n  [bold]hosted mesh[/bold]")
        probes = fleet.probe_hosted_mesh(
            profile.get("api_base", ""), profile.get("org_id", ""), profile.get("token", "")
        )
        for path, status in sorted(probes.items()):
            line(f"GET mesh/{path.split('?')[0]}", str(status), status == 200)
        depth, _ = fleet.queue_depth(profile.get("org_id", ""))
        line("mesh queue", f"{depth} pending", depth == 0)

    console.print("")
    if failures:
        console.print(f"  [red]NOT STABLE[/red] — {len(failures)} check(s) failing\n")
        raise typer.Exit(1)
    console.print("  [green]STABLE[/green]\n")


@fleet_app.command("upgrade")
def cmd_upgrade(
    check: bool = typer.Option(False, "--check", help="Report drift; change nothing."),
    repo: Path = typer.Option(None, "--repo", help="The dkify checkout to install from."),
) -> None:
    """Keep the one globally-installed dkify current with GitHub.

    `dkify --version` cannot answer this. It reads pyproject, which moves on a release
    and not a commit — the installed build reported v2.0.1 while missing the User-Agent
    pin, `secrets.py`, and `mesh migrate` entirely. So this compares commits and content.

    It refuses to pull over a dirty tree or a non-main branch: another session's
    uncommitted work is worth more than a version bump. A blocked upgrade is reported,
    not forced.
    """
    source = (repo or Path.home() / "Code" / "dkify").expanduser()
    if not (source / ".git").is_dir():
        console.print(f"[red]No dkify checkout at {source}[/red]")
        raise typer.Exit(2)

    fleet._git(source, "fetch", "-q", "origin")
    branch = fleet._git(source, "rev-parse", "--abbrev-ref", "HEAD")
    dirty = [l for l in fleet._git_raw(source, "status", "--porcelain").splitlines() if l and not l.startswith("?? ")]
    behind_raw = fleet._git(source, "rev-list", "--count", "HEAD..origin/main")
    behind = int(behind_raw) if behind_raw.isdigit() else 0
    console.print(f"  checkout   {branch} @ {fleet._git(source, 'rev-parse', '--short', 'HEAD')}, behind origin/main by {behind}")

    if behind:
        if branch != "main":
            console.print(f"  [yellow]not pulling: on {branch!r}, not main — another session may own this checkout[/yellow]")
        elif dirty:
            console.print(f"  [yellow]not pulling: {len(dirty)} uncommitted change(s) — refusing to touch someone's work[/yellow]")
        elif check:
            console.print(f"  would pull {behind} commit(s) [dim](--check)[/dim]")
        else:
            fleet._git(source, "pull", "-q", "--ff-only", "origin", "main")
            console.print(f"  [green]pulled[/green] {behind} commit(s)")

    drift = fleet.installed_package_drift(source)
    if drift is None:
        console.print("  installed   [yellow]could not be compared (no uv tool install found)[/yellow]")
        raise typer.Exit(0)
    if not drift:
        console.print("  installed   [green]current with the checkout[/green]")
        raise typer.Exit(0)

    if check:
        console.print(f"  installed   [red]BEHIND[/red] — {drift} file(s) differ [dim](--check, not upgrading)[/dim]")
        raise typer.Exit(1)
    console.print(f"  installed   [red]BEHIND[/red] — {drift} file(s) differ; reinstalling")
    try:
        done = subprocess.run(
            ["uv", "tool", "install", str(source), "--force"],
            capture_output=True, text=True, timeout=600, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        console.print(f"  [red]reinstall failed: {exc}[/red]")
        raise typer.Exit(1)
    if done.returncode != 0:
        console.print(f"  [red]reinstall failed[/red] — run: uv tool install {source} --force")
        raise typer.Exit(1)
    console.print("  [green]reinstalled[/green]")


@fleet_app.command("snapshot")
def cmd_snapshot(org: str = typer.Option(..., "--org"), profile: str = typer.Option("default", "--profile"),
                 api_base: str = typer.Option("https://api.datakinetic.com", "--api-base"),
                 tag: str = typer.Option(None, "--tag"), limit: int = typer.Option(50, "--limit"),
                 offset: int = typer.Option(0, "--offset")) -> None:
    """Read hosted memberships, checkouts and process liveness without merging identities."""
    from dkify.fleet_session import snapshot, FleetSessionError
    from dkify.credential_store import CredentialStoreError
    try:
        console.print_json(data=snapshot(org_id=org, profile=profile, api_base=api_base, tag=tag, limit=limit, offset=offset))
    except (FleetSessionError, CredentialStoreError) as exc:
        console.print(f"[red]{exc}[/red]")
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
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)


@fleet_app.command("baseline")
def cmd_baseline(manifest: str = typer.Option(None, "--manifest", help="Accepted local file or configured published HTTPS URL."),
                 offline: bool = typer.Option(False, "--offline")) -> None:
    """Compare the installed source and version to a certified Carbon/dkify release baseline."""
    from dkify.release_baseline import check
    report = check(Path.cwd(), manifest, offline=offline)
    console.print_json(data=report)
    if report["status"] != "matched":
        raise typer.Exit(1)
