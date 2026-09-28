"""`dkify mesh` — the commands, routed through a backend.

Every command here resolves a backend and calls it. None of them knows whether the
records are files, a git clone, or the DK-OS API — which is the whole point, and is
what the predecessor could not do: `mesh_root()` was called INSIDE each command, so the
storage was welded to the command surface.

`migrate` is the reason it matters. Moving a project from a filesystem mesh to the hosted
one is a read from one backend and a write to another, and it only exists because both
sides now speak the same records.
"""

from __future__ import annotations

from datetime import date
import os
from pathlib import Path
from typing import Optional

import typer
from rich.table import Table

from dkify.mesh.backends import (
    VALID_MODES,
    LocalBackend,
    MeshConflict,
    MeshError,
    MeshForbidden,
    MeshNotFound,
    MeshReadOnly,
    MeshUnavailable,
    MeshUnsupported,
    normalize_mode,
    resolve_backend,
)
from dkify.mesh.records import (
    DEFAULT_TAG,
    MeshDecision,
    MeshHandoff,
    MeshProject,
    MeshStatus,
    decision_slug,
    is_stale,
)
from dkify.output import emit_json

from dkify.output import console
from dkify import output

mesh_app = typer.Typer(
    name="mesh",
    help="Cross-project agent-mesh coordination (dk-mesh).",
    no_args_is_help=True,
)


# ---------- resolution ----------


def _config(project_root: Path) -> dict:
    from dkify.config import read_config

    return read_config(project_root)


def _mesh_settings(project_root: Path) -> dict:
    from dkify.mesh import mesh_config

    return mesh_config(project_root)


def _backend(project_root: Path | None = None, *, need_write: str | None = None):
    """The backend this project is configured for, or a refusal that names the fix."""
    from dkify.mesh import mesh_root, project_name

    root = project_root or Path.cwd()
    try:
        backend = resolve_backend(
            _config(root),
            mesh_root=mesh_root(),
            project=project_name(root) or "",
            project_root=root,
        )
    except MeshReadOnly as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except MeshForbidden as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except MeshError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)

    if need_write and not backend.writable:
        # Read-only is a WAY STATION: land on a new machine, read the mesh to orient,
        # then enroll. So the refusal names the command that clears it.
        console.print(
            f"[red]Refusing to {need_write}: this project participates read-only.[/red]\n"
            "[dim]`dkify mesh enroll` registers it and clears mesh.read_only.[/dim]"
        )
        raise typer.Exit(1)
    return backend


def _project(project_root: Path | None = None) -> str:
    from dkify.mesh import project_name

    name = project_name(project_root or Path.cwd())
    if not name:
        console.print("[red]No project name in .dk/config.yaml[/red]")
        raise typer.Exit(1)
    return name


def _tag(project_root: Path | None = None, override: str | None = None) -> str:
    return override or _mesh_settings(project_root or Path.cwd()).get("tag") or DEFAULT_TAG


def _actor() -> str:
    from dkify import auth

    credential = auth.load()
    if credential and credential.subject:
        return credential.subject
    import getpass

    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 — a name is a nicety, never a reason to fail a write
        return "unknown"


def _run(fn, *, action: str):
    """Call a backend, and turn its refusals into sentences.

    `MeshUnavailable` is deliberately not fatal for a write: the HTTP backend queues it
    and reports how many are pending, and failing the command instead would teach people
    to stop publishing.
    """
    try:
        return fn()
    except MeshConflict as exc:
        output.warn(exc, console=console)
        if exc.current_revision is not None:
            console.print(f"  [dim]current revision: {exc.current_revision} — re-read, then retry[/dim]")
        raise typer.Exit(1)
    except MeshNotFound as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except MeshForbidden as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except MeshUnavailable as exc:
        output.warn(f"could not {action}: {exc}", console=console)
        raise typer.Exit(1)
    except MeshUnsupported as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)


def _org_slug(project_root: Path, *, explicit: str | None, api_base: str | None,
              org: str | None) -> tuple[str, str]:
    """`(slug, clerk_org_id)` to store together, resolved before any config is written (#372).

    DK-OS selects the org by slug; the credential carries the Clerk org id. `GET
    /v1/session` maps one to the other. No slug is ever guessed — a wrong one is a 403 on
    every later call, or worse, a write into another org. The pair is stored so that
    `resolve_backend` can refuse the slug once the credential belongs to another org.
    """
    from dkify import auth, dkos

    mesh = _config(project_root).get("mesh") or {}
    credential = auth.active_credential(str(mesh.get("profile") or "default"))
    if credential is None:
        output.error("the hosted mesh needs a credential first — dkify auth login", console=console)
        raise typer.Exit(1)
    base = str(api_base or mesh.get("api_base") or credential.api_base).rstrip("/")
    # The credential's org, never a stored one: after `auth login --org <other>`, this is
    # the command that rebinds the project, so what was stored is exactly what is stale.
    clerk = str(org or credential.org_id or "")
    if not clerk:
        output.error("the credential names no organization — dkify auth login --org org_…", console=console)
        raise typer.Exit(1)
    # A stored slug is reused (and re-confirmed) only for the org it was resolved for.
    stored = mesh.get("org_slug") if mesh.get("org_id") == clerk else None
    try:
        slug, confirmed = dkos.resolve_org_slug(
            base, credential.token, clerk_org_id=clerk,
            # A known slug is sent as `X-DKOS-Org`, which is how an org API key verifies.
            explicit=explicit or os.environ.get(dkos.SLUG_ENV) or stored or None,
            api_key=dkos.is_org_api_key(credential),
        )
    except dkos.OrgSlugError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    if not confirmed:
        output.warn(f"org slug {slug} kept unconfirmed — DK-OS was unreachable", console=console)
    return slug, clerk


# ---------- lifecycle ----------


@mesh_app.command("init")
def cmd_init(
    mode: str = typer.Option("on-local", "--mode", "-m",
                             help=f"{' | '.join(VALID_MODES)}"),
    remote: str = typer.Option(None, "--remote", "-r", help="Git remote (on-git)."),
    api_base: str = typer.Option(None, "--api-base", help="API base URL (on-http)."),
    org: str = typer.Option(None, "--org", help="Organization id (on-http)."),
    org_slug: str = typer.Option(None, "--org-slug",
                                 help="DK-OS org slug (on-http); default: looked up for the credential's org."),
    tag: str = typer.Option(None, "--tag", help="Fleet membership tag; required for a new hosted mesh."),
    read_only: Optional[bool] = typer.Option(
        None, "--read-only/--no-read-only",
        help="Read peer state, publish nothing. Omitted: keep this project's current setting."),
) -> None:
    """Point this project at a mesh."""
    from dkify.mesh import DEFAULT_GH_REMOTE, mesh_root, set_mesh_config

    project_root = Path.cwd()
    resolved = normalize_mode(mode)
    if resolved not in VALID_MODES:
        console.print(f"[red]Unknown mode: {mode}[/red]  ({' | '.join(VALID_MODES)})")
        raise typer.Exit(1)

    existing_tag = (_config(project_root).get("mesh") or {}).get("tag")
    chosen_tag = tag if tag is not None else existing_tag
    if chosen_tag is not None:
        import re
        if not isinstance(chosen_tag, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", chosen_tag):
            raise typer.BadParameter("Mesh tag must contain 1–100 letters, digits, dots, underscores or hyphens")
    if resolved == "on-http" and chosen_tag is None:
        raise typer.BadParameter("Pass --tag when joining a hosted fleet; no existing membership tag was configured")
    # Omitted keeps what is there: `mesh init` is also the remedy a read-only project is
    # told to run (#372), and it must not quietly turn that project into a publisher.
    if read_only is None:
        read_only = bool((_config(project_root).get("mesh") or {}).get("read_only", False))
    updates = {"mode": resolved, "read_only": read_only}
    if chosen_tag is not None:
        updates["tag"] = chosen_tag
    if resolved == "on-git":
        target = remote or _mesh_settings(project_root).get("default_remote") or DEFAULT_GH_REMOTE
        updates["remote"] = target
        root = mesh_root()
        if not (root / ".git").is_dir():
            from dkify.mesh.backends.git import GitError, clone

            try:
                clone(target, root)
            except GitError as exc:
                output.error(exc, console=console)
                raise typer.Exit(1)
    if resolved == "on-http":
        if api_base:
            updates["api_base"] = api_base
        updates["org_slug"], updates["org_id"] = _org_slug(project_root, explicit=org_slug,
                                                            api_base=api_base, org=org)

    set_mesh_config(project_root, **updates)
    backend = _backend(project_root)
    backend.ensure(_tag(project_root))
    console.print(f"  [green]mesh[/green] {resolved}  [dim]({backend.kind}: {backend.health()})[/dim]")
    if read_only:
        console.print("  [dim]read-only — `dkify mesh enroll` when you want to publish[/dim]")


@mesh_app.command("enroll")
def cmd_enroll(repository: str = typer.Option(None, "--repository"),
               project: str = typer.Option(None, "--project")) -> None:
    """Register this project, and clear read-only."""
    from dkify.mesh import set_mesh_config

    project_root = Path.cwd()
    config = _config(project_root)
    # Cleared BEFORE resolving, so enrolling from a read-only state is not refused by
    # the very flag it exists to clear.
    set_mesh_config(project_root, read_only=False, session_start_hook=True)

    backend = _backend(project_root)
    name = _project(project_root)
    if backend.kind == "http":
        from dkify.enrollment import enroll, EnrollmentError
        from dkify.fleet_session import FleetSessionError
        from dkify.credential_store import CredentialStoreError
        try:
            binding = enroll(project_root, name=name, tag=_tag(project_root), remote=_git_remote(project_root),
                             agents=tuple(config.get("ai") or ()), profile=backend.profile,
                             org_id=backend.org_id, org_slug=backend.org_slug, api_base=backend.api_base,
                             repository_id=repository, project_id=project)
        except (EnrollmentError, FleetSessionError, CredentialStoreError) as exc:
            console.print(str(exc))
            raise typer.Exit(1)
        emit_json(data=binding)
        return
    from dkify.mesh import _current_git_branch  # noqa: PLC0415 — avoids a cycle at import

    project = MeshProject(
        name=name,
        tag=_tag(project_root),
        repo_path=str(project_root),
        repo_remote=_git_remote(project_root),
        agents=tuple(config.get("ai") or ()),
    )
    _run(lambda: backend.enroll(project), action="enroll")
    console.print(f"  [green]enrolled[/green] {name}  [dim]({backend.kind})[/dim]")


def _git_remote(project_root: Path) -> str | None:
    """The portable identity. `repo_path` differs on every machine; the remote does not."""
    import subprocess

    proc = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=str(project_root), capture_output=True, text=True, check=False,
    )
    return proc.stdout.strip() or None


# ---------- reading ----------


@mesh_app.command("status")
def cmd_status(
    tag: str = typer.Option(None, "--tag"),
    brief: bool = typer.Option(False, "--brief", help="One digest line — the session hook."),
) -> None:
    """What every project in the mesh is doing."""
    project_root = Path.cwd()
    backend = _backend(project_root)
    effective = _tag(project_root, tag)
    settings = _mesh_settings(project_root)

    if brief:
        # ONE call. The predecessor opened every handoff file and substring-scanned each,
        # in a SessionStart hook, on every session start.
        digest = _run(lambda: backend.digest(
            effective, project=_project(project_root),
            stale_days=settings.get("stale_days", 7),
            expiry_days=settings.get("handoff_expiry_days", 30),
        ), action="read the mesh")
        # The tag is ESCAPED. Rich reads `[default]` as a style tag and swallows it, so
        # an unescaped tag name that happens to collide with a Rich style — `default`,
        # `dim`, `bold`, any colour — silently disappears from the digest.
        label = f"mesh\\[{effective}]"
        if digest.stale_read:
            console.print(f"[yellow]{label}[/yellow] [dim]{digest.stale_read}[/dim]")
        line = (
            f"[bold]{label}[/bold] {digest.projects} project(s), "
            f"{digest.open_handoffs} open handoff(s)"
        )
        if digest.handoffs_to_me:
            line += f", [yellow]{digest.handoffs_to_me} for you[/yellow]"
        if digest.expired_handoffs:
            line += f", [dim]{digest.expired_handoffs} expired[/dim]"
        console.print(line)
        if digest.stale_projects:
            console.print(f"  [dim]stale: {', '.join(digest.stale_projects)}[/dim]")
        for slug, title in digest.recent_decisions:
            console.print(f"  decision  {slug}: {title}", markup=False)
        return

    projects = _run(lambda: backend.list_projects(effective), action="list projects")
    table = Table(title=f"Mesh — tag: {effective}  ({backend.kind})")
    table.add_column("project", style="bold")
    table.add_column("branch")
    table.add_column("stage")
    table.add_column("updated", style="dim")
    table.add_column("stale", justify="center")
    for project in projects:
        status = backend.get_status(project.name, effective)
        stale = is_stale(project, status, settings.get("stale_days", 7))
        table.add_row(
            project.name,
            (status.branch if status else None) or "—",
            (status.stage if status else None) or "—",
            status.updated_at.strftime("%Y-%m-%d") if status else "never",
            "[red]yes[/red]" if stale else "[green]no[/green]",
        )
    console.print(table)

    handoffs = _run(lambda: backend.list_handoffs(effective, state="open"),
                    action="list handoffs")
    if handoffs:
        console.print("\n  [bold]open handoffs[/bold]")
        for handoff in handoffs:
            console.print(f"    {handoff.label()}   [dim]{handoff.id}[/dim]")
    console.print()


# ---------- writing ----------


@mesh_app.command("publish")
def cmd_publish(
    notes: str = typer.Option("", "--notes", "-n"),
    active_spec: str = typer.Option(None, "--active-spec"),
    stage: str = typer.Option(None, "--stage"),
    blocking_on: list[str] = typer.Option(None, "--blocking-on",
                                          help="A project you are waiting on. Repeatable."),
    blocked_by_us: list[str] = typer.Option(None, "--blocked-by-us",
                                            help="A project waiting on you. Repeatable."),
) -> None:
    """Publish this project's status.

    `--blocking-on` and `--blocked-by-us` are new. The old renderer had both fields and
    no flag ever set them, so every status ever published rendered `_none_`.
    """
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="publish")
    name = _project(project_root)
    tag = _tag(project_root)
    from dkify.mesh import _current_git_branch

    current = backend.get_status(name, tag)
    status = MeshStatus(
        project=name,
        tag=tag,
        branch=_current_git_branch(project_root) or None,
        active_spec=active_spec,
        stage=stage,
        blocking_on=tuple(blocking_on or ()),
        blocked_by_us=tuple(blocked_by_us or ()),
        notes=notes,
        updated_by=_actor(),
    )
    written = _run(
        lambda: backend.put_status(status, if_match=current.revision if current else None),
        action="publish",
    )
    console.print(f"  [green]published[/green] {name}  [dim]revision {written.revision}[/dim]")
    _report_queue(backend)


def _report_queue(backend) -> None:
    """Say when a write went to the queue instead of the wire."""
    pending = getattr(backend, "pending", None)
    if callable(pending) and pending():
        console.print(
            f"  [yellow]queued (offline) — {pending()} pending[/yellow]  "
            "[dim]dkify mesh sync[/dim]"
        )


@mesh_app.command("handoff")
def cmd_handoff(
    to: str = typer.Argument(..., help="The project you need something from."),
    topic: str = typer.Argument(..., help="One line."),
    body: str = typer.Option("", "--body", "-b"),
    body_file: Path = typer.Option(None, "--body-file"),
) -> None:
    """Open a handoff at another project."""
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="open a handoff")
    text = body
    if body_file:
        text = body_file.read_text()
    handoff = _run(lambda: backend.open_handoff(MeshHandoff(
        id="", frm=_project(project_root), to=to, topic=topic,
        tag=_tag(project_root), body=text, opened_by=_actor(),
    )), action="open a handoff")
    console.print(f"  [green]opened[/green] {handoff.id or topic}")
    _report_queue(backend)


@mesh_app.command("respond")
def cmd_respond(
    handoff_id: str = typer.Argument(..., help="The handoff id (`dkify mesh status` lists them)."),
    message: str = typer.Option(..., "--message", "-m"),
) -> None:
    """Append a response. Append-only, so responses never conflict."""
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="respond")
    _run(lambda: backend.respond(handoff_id, _actor(), message, _tag(project_root)),
         action="respond")
    console.print(f"  [green]responded[/green] {handoff_id}")


@mesh_app.command("close")
def cmd_close(
    handoff_id: str = typer.Argument(...),
    reason: str = typer.Option("", "--reason", "-r"),
) -> None:
    """Close a handoff."""
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="close a handoff")
    handoff = backend.get_handoff(handoff_id, _tag(project_root))
    _run(lambda: backend.close_handoff(
        handoff_id, _actor(), reason, _tag(project_root), if_match=handoff.revision
    ), action="close")
    console.print(f"  [green]closed[/green] {handoff_id}")


@mesh_app.command("decision")
def cmd_decision(
    title: str = typer.Argument(...),
    projects: str = typer.Option("", "--projects", help="Comma-separated."),
    body: str = typer.Option("", "--body", "-b"),
    body_file: Path = typer.Option(None, "--body-file"),
) -> None:
    """Record a decision affecting more than one project.

    Create-only on a slug derived from the date and title, so re-recording the same
    decision is recognised rather than refused.
    """
    if not title.strip():
        raise typer.BadParameter("Decision title must not be blank")
    title = title.strip()
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="record a decision")
    text = body_file.read_text() if body_file else body
    today = date.today()
    decision, created = _run(lambda: backend.create_decision(MeshDecision(
        slug=decision_slug(today, title), title=title, decided_on=today,
        tag=_tag(project_root),
        projects=tuple(p.strip() for p in projects.split(",") if p.strip()),
        body=text, created_by=_actor(),
    )), action="record a decision")
    verb = "recorded" if created else "already recorded"
    console.print(f"  [green]{verb}[/green] {decision.slug}")


# ---------- maintenance ----------


@mesh_app.command("check")
def cmd_check() -> None:
    """Is this mesh healthy, and is anything going quiet?"""
    project_root = Path.cwd()
    backend = _backend(project_root)
    settings = _mesh_settings(project_root)
    tag = _tag(project_root)

    console.print(f"  backend   {backend.kind}")
    console.print(f"  health    {backend.health()}")

    digest = _run(lambda: backend.digest(
        tag, project=_project(project_root),
        stale_days=settings.get("stale_days", 7),
        expiry_days=settings.get("handoff_expiry_days", 30),
    ), action="read the mesh")

    console.print(f"  projects  {digest.projects}")
    if digest.stale_projects:
        console.print(f"  [yellow]stale[/yellow]     {', '.join(digest.stale_projects)}")
    console.print(f"  handoffs  {digest.open_handoffs} open")
    if digest.expired_handoffs:
        console.print(
            f"  [yellow]expired[/yellow]   {digest.expired_handoffs} open handoff(s) have gone quiet"
        )
    if digest.stale_read:
        console.print(f"  freshness  {digest.stale_read}", markup=False)
    for slug, title in digest.recent_decisions:
        console.print(f"  decision  {slug}: {title}", markup=False)
    pending = getattr(backend, "pending", None)
    if callable(pending) and pending():
        console.print(f"  [yellow]queued[/yellow]    {pending()} write(s) not yet sent")
    console.print()


@mesh_app.command("sync")
def cmd_sync() -> None:
    """Exchange with the remote, or drain the offline queue."""
    backend = _backend()
    report = _run(backend.sync, action="sync")
    mark = "[green]ok[/green]" if report.ok else "[yellow]conflicts[/yellow]"
    console.print(f"  {mark}  {report.message}")
    for path in report.conflicts:
        console.print(f"    [yellow]{path}[/yellow]")
    if not report.ok:
        raise typer.Exit(1)


@mesh_app.command("migrate")
def cmd_migrate(
    to: str = typer.Option("http", "--to", help="The backend to move to."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would move."),
) -> None:
    """Copy a filesystem mesh into the hosted one.

    Re-runnable: every record has a natural key — the project name, the handoff id, the
    decision slug — so a second run recognises what is already there rather than
    duplicating it.

    The source is left in place. It becomes a read-only archive, not a thing to delete:
    the standing precedent in this codebase is the vendored-tree divergence guard, which
    exists because an earlier version deleted 527 lines of somebody's work.
    """
    from dkify.mesh import mesh_root, set_mesh_config

    project_root = Path.cwd()
    target_mode = normalize_mode(to if to.startswith("on-") else f"on-{to}")
    if target_mode != "on-http":
        console.print("[red]Only --to http is supported.[/red]")
        raise typer.Exit(1)

    source = LocalBackend(mesh_root(), writable=False)
    if source.health() != "ok":
        console.print(f"[red]No filesystem mesh to migrate: {source.health()}[/red]")
        raise typer.Exit(1)

    config = dict(_config(project_root))
    config.setdefault("mesh", {})
    config["mesh"] = {**config["mesh"], "mode": "on-http"}
    try:
        target = resolve_backend(
            config, mesh_root=mesh_root(), project=_project(project_root),
            project_root=project_root,
        )
    except MeshError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)

    tag = _tag(project_root)
    projects = source.list_projects(tag)
    handoffs = source.list_handoffs(tag)
    decisions = source.list_decisions(tag)

    console.print(
        f"\n  {len(projects)} project(s), {len(handoffs)} handoff(s), "
        f"{len(decisions)} decision(s)  [dim]tag: {tag}[/dim]\n"
    )
    if dry_run:
        for project in projects:
            console.print(f"    project   {project.name}")
        for handoff in handoffs:
            console.print(f"    handoff   {handoff.label()}")
        for decision in decisions:
            console.print(f"    decision  {decision.slug}")
        console.print("\n  [dim]dry run — nothing was written[/dim]\n")
        return

    from dkify.mesh.migration import migrate
    report = _run(lambda: migrate(source, target, tag=tag, project_root=project_root), action="migrate")
    console.print(f"  {report.landed} landed, {report.queued} queued, "
                  f"{report.already_present} already present, {report.conflicted} conflicted, "
                  f"{report.failed} failed")
    if not report.complete:
        console.print("  [yellow]Cutover incomplete; source remains active. Rerun to reconcile.[/yellow]")
        raise typer.Exit(1)
    set_mesh_config(project_root, mode="on-http")
    console.print("  [green]migrated and verified by authenticated readback[/green]")
    console.print(f"  [dim]{mesh_root()} is retained as an archive[/dim]\n")


@mesh_app.command("prune")
def cmd_prune(
    days: int = typer.Option(30, "--days", help="Close open handoffs quiet for this long."),
    dry_run: bool = typer.Option(True, "--dry-run/--apply",
                                 help="Default is a dry run — this closes other people's handoffs."),
) -> None:
    """Close open handoffs that have gone quiet.

    Dry run by DEFAULT. A handoff belongs to whoever opened it, and closing one is a
    statement that it no longer matters — not a thing to do to somebody else's record
    without showing them the list first.
    """
    project_root = Path.cwd()
    backend = _backend(project_root, need_write="prune")
    tag = _tag(project_root)
    handoffs = [
        h for h in _run(lambda: backend.list_handoffs(tag, state="open"), action="list handoffs")
        if h.is_expired(days)
    ]
    if not handoffs:
        console.print(f"  [dim]nothing quiet for {days}+ days[/dim]")
        return
    for handoff in handoffs:
        console.print(f"    {handoff.label()}")
    if dry_run:
        console.print(f"\n  [dim]{len(handoffs)} would be closed — `--apply` to do it[/dim]\n")
        return
    for handoff in handoffs:
        _run(lambda h=handoff: backend.close_handoff(
            h.id, _actor(), f"auto-closed: quiet for {days}+ days", tag
        ), action="close")
    console.print(f"\n  [green]closed[/green] {len(handoffs)}\n")


@mesh_app.command("decision-repair-preview")
def cmd_decision_repair_preview(decision_id: str, archive: Path = typer.Option(..., "--archive"),
                                source: str = typer.Option(..., "--source")):
    """Prepare and display an archived-source repair. Leaves the remote decision unchanged."""
    from dkify.mesh.reconciliation import prepare
    backend = _backend(Path.cwd())
    if backend.kind != "http":
        raise typer.BadParameter("Decision reconciliation requires the hosted mesh")
    try:
        result = prepare(Path.cwd(), backend, decision_id, archive_file=archive, source=source)
    except (MeshError, ValueError, OSError) as exc:
        console.print(str(exc), markup=False)
        raise typer.Exit(1)
    emit_json(data=result)


@mesh_app.command("decision-repair")
def cmd_decision_repair(mutation_id: str):
    """Apply a previously reviewed repair by mutation ID; requires hosted mesh admin access."""
    from dkify.mesh.reconciliation import apply
    backend = _backend(Path.cwd(), need_write="repair a decision")
    if backend.kind != "http":
        raise typer.BadParameter("Decision reconciliation requires the hosted mesh")
    try:
        result = apply(Path.cwd(), backend, mutation_id)
    except (MeshError, ValueError, OSError) as exc:
        console.print(str(exc), markup=False)
        raise typer.Exit(1)
    emit_json(data=result)
    if not result["readback_matches"]:
        raise typer.Exit(1)
