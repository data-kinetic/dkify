"""`dkify configure` — every option a project has, in one place, and one way to change them.

Settings live in several files (`config.yaml`, `gates.yaml`, `distributor.yaml`, the CI
workflow). `configure` is the index over all of them, in three forms:

    dkify configure --list [--json]            every option: value, file:line, allowed, how to change
    dkify configure                            a re-runnable walk, current values as defaults
    dkify configure --non-interactive k=v …    several keys at once, all or nothing

NOTHING HERE RESOLVES OR VALIDATES A VALUE ITSELF. `--list` reads through what `config get`
reads through — `config.load().explain()` for config.yaml, `qualified.lookup()` for the
file-qualified keys — so the two commands cannot disagree about a value. Every write goes
through `config/batch.py`, the staging `config set` itself uses, so a value one refuses the
other refuses with the same message, and every write keeps the file's comments.

The walk's steps are `dkify.configure_steps`, the same functions `init --interactive` runs.

SOME OPTIONS ARE NOT A KEY FLIP. Turning the distributor or Plane on vendors a runtime,
and telemetry needs typed consent with the payload on screen. For those the walk asks, and
then names the command that does the work (`dkify upgrade --distributor on`, `dkify
telemetry enable`) instead of writing a key that would claim a state the project is not in.
The GitHub CI workflow is copied from the template, the way init copies it.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import typer
from rich.markup import escape

from dkify import configure_steps as steps
from dkify.config import ConfigError, FieldError, batch, qualified
from dkify.config.registry import CONFIG_SCHEMA, entry_for
from dkify.config.resolve import _declared_keys, load, read_raw
from dkify.config.types import Context

from dkify.output import console
from dkify import output

CONFIG_REL = ".dk/config.yaml"

#: config.yaml options, in the inventory's order, with the command that changes each.
CONFIG_OPTIONS: tuple[tuple[str, str], ...] = (
    ("ai", 'dkify config set ai "[claude, codex]", then `dkify upgrade` to render their commands'),
    ("profile", "dkify profile set <minimal|dev|full>"),
    ("branch_numbering", "dkify config set branch_numbering <sequential|timestamp>"),
    ("packs", "dkify pack add <slug> / dkify pack remove <slug>"),
    ("mesh.mode", "dkify mesh init --mode <mode> (or `dkify config set mesh.mode <mode>`)"),
    ("distributor.mode", "dkify upgrade --distributor <on|off> (vendors or retires the runtime)"),
    ("plane.enabled", "dkify upgrade --plane on --plane-agent <agent> / dkify upgrade --plane off"),
    ("telemetry.enabled", "dkify telemetry enable (typed consent) / dkify telemetry disable"),
    ("execution.mode", "dkify config set execution.mode <headless|interactive>"),
)

JEV_KEYS: tuple[str, ...] = ("jev.mode", "jev.model", "jev.fallback_model", "jev.on_error")

GITHUB_CI_CHANGE = (
    "`dkify init --github-ci` adds it when a project is scaffolded; no command adds it to "
    "an existing project except `dkify configure` (its GitHub CI step copies the same "
    "template). Delete the file to remove it."
)

#: Options the walk asks about but does not write as a key; the command that does the work.
HANDOFF_KEYS = ("distributor.mode", "plane.enabled", "telemetry.enabled")


@dataclass
class Option:
    key: str
    group: str
    value: Any
    #: The file the value lives in (project-relative), or None when it is not a file's.
    file: str | None
    line: int | None
    #: Where the value came from, as `config explain` would say it.
    source: str
    allowed: str
    change: str


# ---------- resolving every option ----------


def _root() -> Path:
    return Path.cwd()


def _relative(text: str, root: Path) -> str:
    prefix = str(root) + "/"
    return text.replace(prefix, "")


def _line(source: str) -> int | None:
    found = re.search(r":(\d+)\b", source)
    return int(found.group(1)) if found else None


def _config_allowed(key: str, root: Path) -> str:
    from dkify import commands
    from dkify.agents import INTEGRATIONS

    if key == "ai":
        return "a list of: " + ", ".join(INTEGRATIONS)
    if key == "profile":
        return ", ".join(commands.PROFILES)
    if key == "packs":
        from dkify.packs import available_packs

        try:
            return "a list of pack slugs: " + ", ".join(sorted(available_packs()))
        except Exception:  # noqa: BLE001 — a listing, never a traceback
            return "a list of pack slugs (`dkify pack list`)"
    if key in ("plane.enabled", "telemetry.enabled"):
        return "true, false"
    spec = _declared_keys(CONFIG_SCHEMA).get(key)
    if spec is None:
        return "see `dkify config explain " + key + "`"
    return qualified.allowed_for_type(spec.type, Context(project_root=root))


def _config_rows(root: Path, doc) -> list[Option]:
    rows = []
    for key, change in CONFIG_OPTIONS:
        found = doc.explain(key) if doc is not None else None
        value, line, source, file = None, None, "not set", CONFIG_REL
        if found is not None:
            value = found.value
            source = _relative(found.describe(), root)
            line = found.line if found.layer in ("file", "machine") else None
        rows.append(Option(key, "config.yaml", value, file, line, source,
                           _config_allowed(key, root), change))
    return rows


def _qualified_row(key: str, group: str, root: Path, change: str) -> Option:
    route = qualified.route(key)
    try:
        found = qualified.lookup(route, root, "get")
    except ConfigError as exc:
        return Option(key, group, None, None, None, _relative(str(exc), root), "-",
                      "dkify upgrade --distributor on" if route.target == "distributor" else change)
    source = _relative(found.source, root)
    return Option(key, group, found.value, found.rel, _line(source), source, found.allowed, change)


def _distributor_rows(root: Path) -> list[Option]:
    fixed = [
        ("distributor.routing.mode", "dkify config set distributor.routing.mode <mode>"),
        ("distributor.policy.budget_usd_per_run",
         "dkify config set distributor.policy.budget_usd_per_run <usd>"),
        ("distributor.policy.max_parallel", "dkify config set distributor.policy.max_parallel <n>"),
    ]
    rows = [_qualified_row(k, "distributor.yaml", root, c) for k, c in fixed]
    if rows[0].file is None:
        # No distributor.yaml: one row per pattern says so, rather than one per task kind.
        for pattern in ("distributor.routes.by_task_kind.<kind>", "distributor.escalation_chain.<kind>"):
            rows.append(Option(pattern, "distributor.yaml", None, None, None, rows[0].source, "-",
                               "dkify upgrade --distributor on"))
        return rows
    try:
        every, implementer = qualified.task_kinds(root)
    except ConfigError as exc:
        rows.append(Option("distributor.routes.by_task_kind.<kind>", "distributor.yaml", None,
                           None, None, str(exc), "-", "-"))
        return rows
    for kind in every:
        key = f"distributor.routes.by_task_kind.{kind}"
        rows.append(_qualified_row(key, "distributor.yaml", root, f"dkify config set {key} <alias>"))
    for kind in implementer:
        key = f"distributor.escalation_chain.{kind}"
        rows.append(_qualified_row(key, "distributor.yaml", root,
                                   f'dkify config set {key} "[<alias>, <alias>]"'))
    return rows


def _ci_row(root: Path) -> Option:
    installed = steps.github_ci_installed(root)
    return Option("github_ci", "CI", installed, steps.CI_REL if installed else None, None,
                  f"{steps.CI_REL} {'exists' if installed else 'does not exist'}",
                  "true (the workflow file exists), false", GITHUB_CI_CHANGE)


def _jev_rows(root: Path, doc) -> list[Option]:
    rows = []
    for key in JEV_KEYS:
        found = doc.explain(key) if doc is not None else None
        value = found.value if found is not None else None
        source = _relative(found.describe(), root) if found is not None else "not set"
        line = found.line if found is not None and found.layer == "file" else None
        spec = _declared_keys(CONFIG_SCHEMA).get(key)
        allowed = qualified.allowed_for_type(spec.type, Context(project_root=root)) if spec else "-"
        if key in ("jev.model", "jev.fallback_model"):
            allowed = "an OpenRouter model id"
            placeholder = "<model>"
        else:
            placeholder = "<" + allowed.replace(", ", "|") + ">"
        rows.append(Option(key, "jev", value, CONFIG_REL, line, source, allowed,
                           f"dkify config set {key} {placeholder}"))
    return rows


def _config_document(root: Path):
    """config.yaml as `config get` resolves it; collecting, so one bad key does not hide
    the other options from a command whose job is to show them."""
    return load(entry_for(CONFIG_REL), root, collect=True)


def resolve_options(root: Path) -> list[Option]:
    """Every option in the inventory, resolved the way `config get` resolves it."""
    try:
        doc = _config_document(root)
    except ConfigError:
        doc = None
    gates = [
        _qualified_row("gates.reviewer.enabled", "gates.yaml", root,
                       "dkify config set gates.reviewer.enabled <true|false>"),
        _qualified_row("gates.reviewer.agent", "gates.yaml", root,
                       "dkify config set gates.reviewer.agent <agent>"),
        _qualified_row("gates.preset", "gates.yaml", root,
                       "dkify config set gates.preset <python|ts|go|none> "
                       "(--force when it would replace gates)"),
    ]
    return [
        *_config_rows(root, doc),
        _ci_row(root),
        *gates,
        *_distributor_rows(root),
        *_jev_rows(root, doc),
    ]


# ---------- output ----------


def _show(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, default=str)


def _print_list(options: list[Option]) -> None:
    group = None
    for opt in options:
        if opt.group != group:
            group = opt.group
            console.print(f"\n[bold]{group}[/bold]")
        # Escaped: a value or a command like `"[claude, codex]"` is text, not Rich markup.
        console.print(f"  [cyan]{escape(opt.key)}[/cyan]  {escape(_show(opt.value))}",
                      soft_wrap=True, highlight=False)
        console.print(f"      from     {escape(opt.source)}", soft_wrap=True, highlight=False)
        console.print(f"      allowed  {escape(opt.allowed)}", soft_wrap=True, highlight=False)
        console.print(f"      change   {escape(opt.change)}", soft_wrap=True, highlight=False)


def _fail(exc: batch.BatchError) -> None:
    cause = exc.cause
    if isinstance(cause, FieldError):
        where = cause.where
        at = f"{where.rel}:{where.line}" if where.line else where.rel
        console.print(f"[red]{escape(f'{exc.key}: {at}: {where.key}: {cause.message}')}[/red]",
                      soft_wrap=True)
        if cause.suggestion:
            console.print(f"[cyan]did you mean {cause.suggestion!r}?[/cyan]")
    else:
        console.print(f"[red]{escape(f'{exc.key}: {cause}')}[/red]", soft_wrap=True)
    console.print("[dim]Nothing was written.[/dim]")
    raise typer.Exit(1)


def _report(done: batch.Batch) -> None:
    for change in done.changes:
        console.print(
            f"[green]{change.rel}[/green]  "
            + escape(f"{change.key}: {change.previous!r} -> {change.new!r}"),
            soft_wrap=True,
        )


# ---------- the three modes ----------


def _non_interactive(root: Path, assignments: list[str], force: bool) -> None:
    pairs: list[tuple[str, str]] = []
    for item in assignments:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            console.print(f"[red]{item!r} is not key=value.[/red]  [dim]Nothing was written.[/dim]")
            raise typer.Exit(2)
        pairs.append((key.strip(), value))
    try:
        done = batch.apply(root, pairs, force=force)
    except batch.BatchError as exc:
        _fail(exc)
    _report(done)
    if not done.changes:
        console.print("[dim]Every key already held that value; nothing written.[/dim]")


def _current(root: Path) -> dict[str, Any]:
    """The walk's defaults: every option's resolved value, plus the few keys a step asks
    about that the inventory does not list (mesh tag/remote, Plane's agent)."""
    from dkify.config import resolve_profile

    values = {opt.key: opt.value for opt in resolve_options(root)}
    # Collecting typed resolution can discard an invalid legacy `ai` list.
    # Show its actual names in the prompt so the operator must replace them.
    raw = read_raw(entry_for(CONFIG_REL), root)
    if "ai" in raw:
        values["ai"] = raw["ai"] if isinstance(raw["ai"], list) else []
    doc = _config_document(root)
    for key in ("mesh.tag", "mesh.remote", "mesh.default_remote", "plane.driver.agent"):
        found = doc.explain(key)
        values[key] = found.value if found is not None else None
    # What the project runs with when a key is absent, so that accepting the default the
    # prompt shows is not mistaken for a change: no `plane:` block is Plane off, and no
    # `profile` is whatever `resolve_profile` gives an older project.
    for key in ("plane.enabled", "telemetry.enabled", "gates.reviewer.enabled", "github_ci"):
        values[key] = bool(values.get(key))
    if not values.get("profile"):
        # The file as written: the validated document carries every declared key, so
        # `resolve_profile` would not see that `profile` is absent.
        values["profile"] = resolve_profile(read_raw(entry_for(CONFIG_REL), root))[0]
    return values


def _interactive(root: Path) -> None:
    from dkify.agents import INTEGRATIONS

    current = _current(root)
    distributor_file = qualified.distributor_entry(root).path(root).is_file()
    walk = steps.Walk(
        values=dict(current),
        prompter=steps.TyperPrompter(),
        mode="configure",
        gate_rows=qualified._gates_rows(root),
        known_agents=tuple(INTEGRATIONS),
        distributor_file=distributor_file,
        mesh_default_remote=current.get("mesh.default_remote"),
    )
    answers = steps.walk(walk, steps.CONFIGURE_STEPS)
    changed = {k: v for k, v in answers.items() if v != current.get(k)}

    handoffs: list[str] = []
    if "distributor.mode" in changed:
        handoffs.append(f"dkify upgrade --distributor {changed['distributor.mode']}")
    if "plane.enabled" in changed or ("plane.driver.agent" in changed and answers.get("plane.enabled")):
        if answers["plane.enabled"]:
            handoffs.append(f"dkify upgrade --plane on --plane-agent {answers['plane.driver.agent']}")
        else:
            handoffs.append("dkify upgrade --plane off")
    if "mesh.mode" in changed and answers["mesh.mode"] != "off":
        # The key records the choice; `mesh init` is what joins (clones, registers) it.
        mesh_init = f"dkify mesh init --mode {answers['mesh.mode']}"
        if answers.get("mesh.remote"):
            mesh_init += f" --remote {answers['mesh.remote']}"
        if answers.get("mesh.tag"):
            mesh_init += f" --tag {answers['mesh.tag']}"
        handoffs.append(mesh_init)
    if "telemetry.enabled" in changed:
        handoffs.append("dkify telemetry enable" if answers["telemetry.enabled"] else "dkify telemetry disable")

    skip = {*HANDOFF_KEYS, "plane.driver.agent", "github_ci"}
    pairs = [(k, steps.as_text(k, v)) for k, v in changed.items() if k not in skip]
    try:
        done = batch.apply(root, pairs, force=walk.force_preset)
    except batch.BatchError as exc:
        _fail(exc)

    console.print()
    _report(done)
    if "github_ci" in changed:
        if answers["github_ci"]:
            from dkify.scaffold.init import _find_templates_dir

            from dkify.scaffold.refresh import IncompleteSetupError

            try:
                written = steps.install_github_ci(root, _find_templates_dir(), restore_missing=True)
            except IncompleteSetupError as exc:
                output.error(exc, console=console, soft_wrap=True)
                raise typer.Exit(1) from exc
            if written:
                console.print(f"[green]{written}[/green]  installed")
        else:
            console.print(f"[yellow]{steps.CI_REL} is left in place — delete it to remove the workflow.[/yellow]")
    if {"ai", "profile"} & set(changed):
        handoffs.append("dkify upgrade  (renders the commands for the new agents/profile)")
    if not done.changes and not handoffs and "github_ci" not in changed:
        console.print("[dim]Nothing changed.[/dim]")
    if handoffs:
        console.print("\n[bold]To finish, run:[/bold]")
        for command in handoffs:
            console.print(f"  [cyan]{command}[/cyan]", soft_wrap=True)


def configure_command(
    assignments: list[str] = typer.Argument(
        None, help="key=value pairs, with --non-interactive (the keys `dkify config set` takes)."
    ),
    list_options: bool = typer.Option(
        False, "--list", help="Print every option: value, file:line, allowed values, and the command that changes it."
    ),
    json_out: bool = typer.Option(False, "--json", help="With --list: emit JSON for tooling."),
    non_interactive: bool = typer.Option(
        False, "--non-interactive", help="Apply key=value pairs without prompting; all or nothing."
    ),
    force: bool = typer.Option(
        False, "--force", help="Allow a destructive change (`gates.preset` replacing gates)."
    ),
):
    """Show or change every project option: config.yaml, gates.yaml, distributor.yaml, CI, Jev."""
    root = _root()
    if not (root / CONFIG_REL).is_file():
        console.print("[red]No .dk/config.yaml here.[/red]  [dim]Run `dkify init <name>` first.[/dim]")
        raise typer.Exit(1)
    if json_out and not list_options:
        console.print("[red]--json goes with --list.[/red]")
        raise typer.Exit(2)
    if assignments and not non_interactive:
        console.print("[red]key=value pairs need --non-interactive.[/red]")
        raise typer.Exit(2)

    if list_options:
        options = resolve_options(root)
        if json_out:
            from dkify.output import emit_json

            emit_json(data={"options": [asdict(o) for o in options]}, default=str)
        else:
            _print_list(options)
        return
    if non_interactive:
        if not assignments:
            console.print("[red]--non-interactive needs at least one key=value.[/red]")
            raise typer.Exit(2)
        _non_interactive(root, assignments, force)
        return
    _interactive(root)
