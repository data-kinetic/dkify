"""`dkify secrets` — declare the project's credentials, and see where each one comes from.

Four commands, and only one of them ever touches a value:

    status   what is declared, what is bound, and from where       (names only)
    check    the drift: bound-but-undeclared, missing, legacy store (names only)
    init     write a first `.dk/secrets.yaml` from what is already there
    sync     fetch the declared values from the store              (the value path)

`sync` is the one that replaces a hand-pipe. It writes `.env.local` in place — merging,
never rendering, because a project's credentials file holds rows for packs the manifest may
not cover yet — or emits a `KEY="value"` document on stdout for piping to a deploy host.
Nothing here prints a secret value, and `--format env` writes to stdout precisely so the
caller can pipe it somewhere without it passing through a terminal.
"""

from __future__ import annotations

from pathlib import Path

import typer

from dkify import secrets
from dkify.scaffold.env import read_env_local

secrets_app = typer.Typer(
    help="Declared credentials: what this project needs, and where each value comes from.",
    no_args_is_help=True,
)
from dkify.output import console
from dkify import output

_COLOUR = {
    secrets.PROCESS_ENV: "cyan",
    secrets.ENV_LOCAL: "green",
    secrets.STORE: "yellow",
    secrets.MISSING: "red",
}


def _root() -> Path:
    return Path.cwd()


def _load() -> secrets.Manifest:
    try:
        return secrets.load(_root())
    except secrets.SecretsError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1) from exc


def _store_names(manifest: secrets.Manifest, *, quiet: bool = False) -> frozenset[str] | None:
    """The store's inventory, or `None` if it could not be asked.

    `None` and `frozenset()` are different facts — "nobody asked" versus "the store is
    empty" — and reporting a store outage as a missing credential sends people to rotate a
    key that was never gone.
    """
    if not manifest.store.configured:
        return None
    try:
        return secrets.store_names(manifest.store)
    except secrets.StoreUnavailable as exc:
        if not quiet:
            console.print(f"  [yellow]store not read:[/yellow] {exc}\n")
        return None


@secrets_app.command("status")
def cmd_status() -> None:
    """Every declared credential, and which source its value is coming from."""
    manifest = _load()
    store = manifest.store
    names = _store_names(manifest)

    console.print()
    if store.configured:
        legacy = "  [yellow](legacy workspace)[/yellow]" if store.legacy else ""
        console.print(
            f"  store  {store.provider}:{store.project}/{store.config}"
            f"  [dim]workspace {store.workspace or 'unqualified'}[/dim]{legacy}"
        )
    else:
        console.print("  store  [dim]none declared[/dim]")
    console.print()

    resolutions = secrets.resolve(manifest, _root(), store_names=names)
    width = max((len(r.name) for r in resolutions), default=10)
    for res in resolutions:
        binding = manifest.by_name(res.name)
        colour = _COLOUR[res.source]
        mark = "✓" if res.bound else ("·" if res.source == secrets.STORE else "✗")
        who = ",".join(binding.consumers) if binding and binding.consumers else "—"
        console.print(
            f"  [{colour}]{mark}[/{colour}] {res.name:<{width}}  "
            f"[{colour}]{res.source:<11}[/{colour}] [dim]{who}[/dim]"
        )

    bound = sum(1 for r in resolutions if r.bound)
    console.print(
        f"\n  {bound}/{len(resolutions)} bound"
        + (f" · {len(manifest.undeclared)} bound but undeclared" if manifest.undeclared else "")
        + "\n"
    )


@secrets_app.command("check")
def cmd_check() -> None:
    """The drift. Exits non-zero when a required credential is unbound.

    Undeclared bindings and a legacy store are reported and do **not** fail the command:
    both are debts to see, not reasons to stop a build.
    """
    manifest = _load()
    names = _store_names(manifest, quiet=True)
    resolutions = secrets.resolve(manifest, _root(), store_names=names)
    problems = 0

    console.print()
    missing = [
        r for r in resolutions
        if r.source == secrets.MISSING and (b := manifest.by_name(r.name)) and b.required
    ]
    for res in missing:
        binding = manifest.by_name(res.name)
        why = f" — {binding.why}" if binding and binding.why else ""
        console.print(f"  [red]MISSING[/red]  {res.name}{why}")
        problems += 1

    for res in (r for r in resolutions if r.source == secrets.STORE):
        console.print(
            f"  [yellow]NOT LOCAL[/yellow]  {res.name} is in the store but not bound here"
            "  [dim]dkify secrets sync[/dim]"
        )

    for name in manifest.undeclared:
        console.print(
            f"  [yellow]UNDECLARED[/yellow]  {name} is bound in .env.local "
            "but no row declares it"
        )

    if manifest.store.legacy:
        console.print(
            f"  [yellow]LEGACY STORE[/yellow]  workspace {manifest.store.workspace} is the "
            "one slated for archive; this binding owes a migration"
        )
    if manifest.store.configured and not manifest.store.workspace:
        # F2: `dk-alchemy` exists in both Doppler workspaces, so a bare project name is
        # ambiguous for exactly the project the consolidation is named after.
        console.print(
            "  [yellow]UNQUALIFIED[/yellow]  store.workspace is unset; a project name alone "
            "is ambiguous across workspaces"
        )

    if problems == 0:
        console.print("  [green]no missing required credentials[/green]")
    console.print()
    if problems:
        raise typer.Exit(1)


@secrets_app.command("sync")
def cmd_sync(
    fmt: str = typer.Option(
        "env-local", "--format",
        help="`env-local` updates .env.local in place; `env` writes KEY=\"value\" to stdout.",
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Report what would move. No values."),
) -> None:
    """Fetch the declared credentials from the store.

    The only command here that handles a value. It fetches exactly the declared names and
    nothing else, so a store holding secrets for three projects cannot leak the other two
    into this project's environment file.
    """
    manifest = _load()
    if not manifest.store.configured:
        console.print("[red]No store declared in .dk/secrets.yaml — nothing to sync from.[/red]")
        raise typer.Exit(1)

    target = secrets.DEPLOY if fmt == "env" else secrets.LOCAL
    wanted = frozenset(b.name for b in manifest.bindings if b.wanted_for(target))
    skipped = sorted(b.name for b in manifest.bindings if not b.wanted_for(target))
    try:
        available = secrets.store_names(manifest.store)
    except secrets.StoreUnavailable as exc:
        output.error(exc, console=console)
        raise typer.Exit(1) from exc

    fetch = wanted & available
    absent = sorted(wanted - available)

    if dry_run:
        console.print(f"\n  would fetch {len(fetch)} of {len(wanted)} declared for `{target}`")
        for name in skipped:
            console.print(f"  [dim]not for {target}[/dim]  {name}")
        for name in absent:
            console.print(f"  [yellow]not in store[/yellow]  {name}")
        console.print()
        return

    values = secrets.render(manifest.store, fetch)

    if fmt == "env":
        # stdout, so it can be piped to a host without touching a terminal.
        typer.echo(secrets.as_env(values), nl=False)
        return
    if fmt != "env-local":
        console.print(f"[red]Unknown --format {fmt!r}. Use `env-local` or `env`.[/red]")
        raise typer.Exit(1)

    added, updated = secrets.write_env_local(_root(), values)
    console.print(f"\n  [green]{added} added[/green], {updated} updated in .env.local")
    for name in skipped:
        console.print(f"  [dim]not for {target}[/dim]  {name}")
    for name in absent:
        console.print(f"  [yellow]not in store[/yellow]  {name}")
    console.print("  [dim]mode 0600 · values quoted[/dim]\n")


@secrets_app.command("init")
def cmd_init(
    project: str = typer.Option("", "--project", help="Store project name."),
    config: str = typer.Option("prd", "--config", help="Store config, e.g. prd."),
    workspace: str = typer.Option("", "--workspace", help="Store workspace id."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing manifest."),
) -> None:
    """Write a first `.dk/secrets.yaml` from the packs' declarations and what is bound.

    Seeded from two sources so the first run is honest about the project as it is rather
    than as it was meant to be: every `requires.env` name across the installed packs, and
    every name already bound in `.env.local`. The second is what closes the undeclared gap
    — those rows are real credentials whatever the manifests say.
    """
    root = _root()
    path = secrets.secrets_path(root)
    if path.exists() and not force:
        console.print(f"[yellow]{secrets.SECRETS_REL} already exists.[/yellow]  --force to replace")
        raise typer.Exit(1)

    declared: dict[str, list[str]] = {}
    for slug, names in _pack_env(root).items():
        for name in names:
            declared.setdefault(name, []).append(slug)
    for name, value in read_env_local(root).items():
        if value:
            declared.setdefault(name, [])

    blank = '""'
    lines = [
        "# Which credentials this project uses, where they live, and who reads them.",
        "# Names and reasons only — never a value. `dkify secrets sync` fetches them.",
        f"schema: {secrets.SCHEMA}",
        "",
        "store:",
        "  provider: doppler",
        f"  workspace: {workspace or blank}",
        f"  project: {project or blank}",
        f"  config: {config}",
        "",
        "secrets:",
    ]
    for name in sorted(declared):
        consumers = declared[name]
        who = f"[{', '.join(sorted(set(consumers)))}]" if consumers else "[]"
        lines.append(f"  - name: {name}")
        lines.append(f"    secret: {str(_looks_secret(name)).lower()}")
        lines.append(f"    consumers: {who}")
        lines.append('    why: ""')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    console.print(f"\n  [green]wrote[/green] {path}  ({len(declared)} credentials)")
    console.print("  Fill in each `why`, and check `secret:` — it decides what may be rendered.\n")


def _pack_env(root: Path) -> dict[str, list[str]]:
    """`requires.env` for every installed pack, best effort.

    Best effort on purpose: `init` seeding is not the place to fail a project over a pack
    manifest an older dkify wrote, and `doctor` already reports those (DK018/DK019).
    """
    import yaml

    out: dict[str, list[str]] = {}
    packs_dir = root / ".dk" / "packs"
    if not packs_dir.is_dir():
        return out
    for manifest in sorted(packs_dir.glob("*/pack.yaml")):
        try:
            raw = yaml.safe_load(manifest.read_text()) or {}
        except yaml.YAMLError:
            continue
        env = ((raw.get("requires") or {}).get("env")) or []
        if isinstance(env, list):
            out[manifest.parent.name] = [str(e) for e in env if isinstance(e, str)]
    return out


def _looks_secret(name: str) -> bool:
    """A conservative default for the `secret:` flag — wrong towards *more* secret.

    Getting this wrong in the safe direction hides a value that could have been shown;
    wrong in the other direction prints a credential. The list is the non-secret shapes,
    so anything unrecognised defaults to secret and a human relaxes it deliberately.
    """
    plain = ("_URL", "_DOMAIN", "_SLUG", "_ENV", "_ENVIRONMENT", "_HOST", "_PORT",
             "_NAME", "_USER", "_EMAIL", "_ACCOUNT", "_ID", "_AGENT", "_PROJECT")
    return not any(name.endswith(suffix) for suffix in plain)
