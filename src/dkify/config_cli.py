"""`dkify config` — what a value is, where it came from, and whether it resolves.

THE QUESTION THIS ANSWERS. From 009's US-2, in an operator's words: *"I want to
ask where a resolved value came from, so that I do not grep sixteen files and
guess at precedence."* Before the registry there was no answer to give — a value
was whatever the last module to read the file decided it was, and "where did that
come from" was a code-reading exercise. Now provenance is captured on the way in
(`resolve.Resolved`), so `explain` is a lookup rather than a re-derivation.

FOUR VERBS, AND WHY EACH IS SEPARATE:

    get       the resolved value, for a script
    explain   the value AND the layer, file, line and scope that produced it
    validate  every typed field in one file, or in all of them
    set       write a value into the project file, after checking it

`get` and `explain` are not one command with a flag because they have different
audiences. `get` is for `$(dkify config get store.path)` and prints the value
alone; anything else on stdout would have to be stripped by every caller.
`explain` is for a person who has already been surprised.

[NOLOG]. `get` and `explain` refuse a file in `SECRET_RELS` outright rather than
printing a redaction, because a command that sometimes prints a credential and
sometimes prints `***` is one flag away from printing the credential. `validate`
works on those files — it reports whether they are *correct* without rendering
what they contain.

WHAT `set` DELIBERATELY WILL NOT DO. It writes only to the project file, never
to the machine scope and never to an env layer, and it refuses a key the schema
does not declare. A `set` that could invent a key would let a typo create a
second spelling of a real setting, which is exactly the failure D104 exists to
stop — and the file it would write to is the one a human is expected to read.

FILE-QUALIFIED KEYS (`config/qualified.py`). Without `--file`, `gates.<key>` reaches
`.dk/gates.yaml` and `distributor.<routing|policy|routes|escalation_chain>.<key>` reaches
the distributor.yaml that config.yaml's `distributor.config_path` names. Every other key
is config.yaml's, unchanged — including `distributor.mode` and the rest of config.yaml's
own `distributor:` block. `explain` prints the file a key resolved to.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.markup import escape

from dkify.config import (
    ConfigError,
    FieldError,
    SECRET_RELS,
    entries,
    entry_for,
    env_name,
    load as config_load,
)
from dkify.config import batch, qualified
from dkify.config.registry import UnknownConfigFile

from dkify.output import console
from dkify import output
app = typer.Typer(help="Inspect and validate `.dk` configuration.", no_args_is_help=True)

#: The file assumed when a key is given without one. It is the only config file
#: most projects ever edit, and requiring `--file .dk/config.yaml` for every
#: lookup would make the common case the verbose one.
DEFAULT_REL = ".dk/config.yaml"


def _root() -> Path:
    return Path.cwd()


def _resolve_entry(rel: str):
    try:
        return entry_for(rel)
    except UnknownConfigFile:
        known = "\n".join(f"  {e.rel}" for e in entries())
        console.print(f"[red]{escape(rel)} is not a declared config file.[/red]\n{escape(known)}")
        raise typer.Exit(2) from None


def _refuse_secret(rel: str, verb: str) -> None:
    if rel in SECRET_RELS:
        console.print(
            f"[red]{verb} will not render {rel}.[/red]  "
            f"[dim]It is declared secret. `dkify config validate {rel}` checks it "
            f"without printing what it holds.[/dim]"
        )
        raise typer.Exit(2)


def _document(rel, root: Path):
    try:
        return config_load(rel, root)
    except FieldError as exc:
        where = exc.where
        name = rel if isinstance(rel, str) else rel.rel
        at = f"{name}:{where.line}" if where.line else name
        output.error(f"{at}: {where.key}: {exc.message}", console=console)
        if exc.suggestion:
            output.info(f"did you mean {exc.suggestion!r}?", console=console)
        raise typer.Exit(1) from None
    except ConfigError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1) from None


@app.command("get")
def get_command(
    key: str = typer.Argument(..., help="Dotted key, e.g. distributor.config_path"),
    file: str = typer.Option(DEFAULT_REL, "--file", "-f", help="Which declared config file."),
):
    """Print one resolved value, and nothing else."""
    qualified_route = _qualified(key, file)
    if qualified_route is not None:
        _print_value(_lookup(qualified_route, "get").value)
        return
    _resolve_entry(file)
    _refuse_secret(file, "get")
    found = _document(file, _root()).explain(key)
    if found is None:
        output.error(f"{file} declares no key {key!r}.", console=console)
        raise typer.Exit(1)
    _print_value(found.value)


def _print_value(value) -> None:
    # Plain stdout, not Rich: this is the half of the pair meant for `$(...)`,
    # and a colour escape in a shell substitution is a bug in someone's script.
    print(value if isinstance(value, str) else json.dumps(value, default=str))


def _qualified(key: str, file: str):
    """The file-qualified route for `key`, when no `--file` was given."""
    return qualified.route(key) if file == DEFAULT_REL else None


def _fail(exc: ConfigError, code: int = 1):
    if isinstance(exc, FieldError):
        where = exc.where
        at = f"{where.rel}:{where.line}" if where.line else where.rel
        output.error(f"{at}: {where.key}: {exc.message}", console=console, soft_wrap=True)
        if exc.suggestion:
            output.info(f"did you mean {exc.suggestion!r}?", console=console)
    else:
        output.error(exc, console=console, soft_wrap=True)
    raise typer.Exit(code) from None


def _lookup(route, verb: str):
    try:
        return qualified.lookup(route, _root(), verb)
    except ConfigError as exc:
        _fail(exc)


@app.command("explain")
def explain_command(
    key: str = typer.Argument(..., help="Dotted key, e.g. distributor.config_path"),
    file: str = typer.Option(DEFAULT_REL, "--file", "-f", help="Which declared config file."),
):
    """Show a value with the layer, scope, file and line that produced it (FR-005)."""
    qualified_route = _qualified(key, file)
    if qualified_route is not None:
        found = _lookup(qualified_route, "explain")
        console.print(f"value    [bold]{found.value!r}[/bold]")
        console.print(f"from     {found.source}", overflow="ignore", crop=False)
        console.print(f"layer    {found.layer}")
        console.print(
            f"file     {found.rel}  [dim]({found.route.qualified} -> {found.route.key})[/dim]",
            overflow="ignore", crop=False,
        )
        console.print(f"allowed  {found.allowed}", soft_wrap=True)
        return
    entry = _resolve_entry(file)
    _refuse_secret(file, "explain")
    found = _document(file, _root()).explain(key)
    if found is None:
        output.error(f"{file} declares no key {key!r}.", console=console)
        raise typer.Exit(1)

    # Plain lines, not a `Table`. A table sized this to the terminal and
    # truncated the absolute path with an ellipsis — losing precisely the answer
    # the command exists to give. Naming the file is not decoration here.
    console.print(f"value  [bold]{found.value!r}[/bold]")
    console.print(f"from   {found.describe()}", overflow="ignore", crop=False)
    console.print(f"layer  {found.layer}")
    console.print(f"scope  {found.scope}  [dim]({entry.rel})[/dim]")
    # Said outright, because `gates.` and `distributor.<section>.` keys resolve to other
    # files: `distributor.mode` is config.yaml's, `distributor.routing.mode` is not.
    console.print(f"file   {entry.rel}", overflow="ignore", crop=False)
    # The variable that *would* win, whether or not it is set. Half the point of
    # `explain` is telling somebody how to override the thing surprising them.
    console.print(f"env    [dim]{env_name(key)}[/dim]")


@app.command("validate")
def validate_command(
    file: str = typer.Argument(None, help="One declared config file; omit for all of them."),
):
    """Check every typed field. Exits non-zero if anything does not resolve (FR-007).

    The same walk `doctor`'s DK006 does, addressable on its own so a project can
    check one file after editing it without running a whole audit.
    """
    root = _root()
    targets = [_resolve_entry(file)] if file else list(entries(scope="project", typed=True))
    problems = 0
    checked = 0
    # distributor.yaml has no registry schema: dkd's own loader is its schema, so it is
    # checked through that (`qualified.validate_distributor`), at `distributor.config_path`.
    if file is None or file == qualified.DISTRIBUTOR_REL:
        targets = [e for e in targets if e.rel != qualified.DISTRIBUTOR_REL]
        verdict = qualified.validate_distributor(root)
        if verdict is None and file:
            console.print(f"[dim]{file} is not present.[/dim]")
        elif verdict is not None:
            checked += 1
            rel, error, warnings = verdict
            if error:
                problems += 1
                console.print(f"[red]FAIL[/red]  {escape(str(rel))}: {escape(str(error))}", soft_wrap=True)
            else:
                for warning in warnings:
                    console.print(f"[yellow]WARN[/yellow]  {escape(str(rel))}: {escape(str(warning))}", soft_wrap=True)
                console.print(f"[green]ok[/green]    {escape(str(rel))}")
    for entry in targets:
        try:
            path = entry.path(root)
        except (ConfigError, ImportError) as exc:
            checked += 1
            problems += 1
            console.print(f"[red]FAIL[/red]  {escape(str(entry.rel))}: {escape(str(exc))}")
            continue
        if not path.is_file():
            if file:
                console.print(f"[dim]{entry.rel} is not present.[/dim]")
            continue
        if entry.schema is None:
            console.print(f"[dim]{entry.rel} is registered but not yet typed.[/dim]")
            continue
        checked += 1
        redact = entry.rel in SECRET_RELS
        try:
            # COLLECTING, not fail-fast. The command is called `validate` and the
            # question behind it is "what do I have to fix", not "what is the first
            # thing wrong" — fixing one problem and running again to discover the
            # next is the workflow this feature exists to end.
            document = config_load(entry, root, collect=True)
        except (ConfigError, ImportError) as exc:
            problems += 1
            console.print(f"[red]FAIL[/red]  {escape(str(entry.rel if redact else exc))}")
            continue

        if document.problems:
            problems += 1
            for problem in document.problems:
                where = problem.where
                at = f"{entry.rel}:{where.line}" if where.line else entry.rel
                detail = "is not valid" if redact else problem.message
                console.print(f"[red]FAIL[/red]  {escape(str(at))}: {escape(str(where.key))}: {escape(str(detail))}")
                if problem.suggestion and not redact:
                    console.print(f"      [cyan]did you mean {escape(repr(problem.suggestion))}?[/cyan]")
            continue
        for note in document.deprecations:
            if note.new is None:
                console.print(f"[yellow]WARN[/yellow]  {entry.rel}: "
                              f"{escape(note.message.removeprefix(f'{note.where}: '))}")
                continue
            console.print(
                f"[yellow]WARN[/yellow]  {entry.rel}: {note.where.key}: "
                f"{note.old!r} is the old name for {note.new!r}"
            )
        console.print(f"[green]ok[/green]    {entry.rel}")

    if problems:
        console.print(f"\n[bold]{problems} of {checked} file(s) do not resolve[/bold]")
        raise typer.Exit(1)
    console.print(f"\n[green]{checked} file(s) resolve.[/green]")


@app.command("set")
def set_command(
    key: str = typer.Argument(..., help="Dotted key the schema declares."),
    value: str = typer.Argument(..., help="New value; parsed as YAML, so 3 is an int."),
    file: str = typer.Option(DEFAULT_REL, "--file", "-f", help="Which declared config file."),
    force: bool = typer.Option(
        False, "--force", help="Allow a destructive change (`gates.preset` replacing gates)."
    ),
):
    """Write one value into the project file, after checking it against the schema.

    Parsed as YAML rather than kept as a string, so `dkify config set
    mesh.stale_days 14` writes an integer and `... mesh.read_only true` writes a
    boolean — the two cases where a quoted value would be silently wrong and the
    type check is what notices.

    `gates.<key>` and `distributor.<routing|policy|routes|escalation_chain>.<key>` write
    `.dk/gates.yaml` and the configured distributor.yaml (see `config/qualified.py`).
    """
    root = _root()
    qualified_route = _qualified(key, file)
    entry = None
    if qualified_route is None:
        entry = _resolve_entry(file)
        if entry.scope != "project":
            console.print(
                f"[red]{file} is machine-scoped.[/red]  "
                f"[dim]`set` writes only project config; edit it directly, or use "
                f"{entry.path_env or 'its own command'}.[/dim]"
            )
            raise typer.Exit(2)
        if entry.schema is None:
            console.print(f"[red]{file} is registered but not yet typed; `set` needs a schema.[/red]")
            raise typer.Exit(2)

    # One path for every write: `config set` is a batch of one, the same staging
    # `dkify configure` uses for many (`config/batch.py`).
    try:
        done = batch.apply(root, [(key, value)], force=force,
                           entry=None if file == DEFAULT_REL else entry)
    except batch.BatchError as exc:
        _fail(exc.cause)
    for change in done.unchanged:
        if qualified_route is not None and qualified_route.key == "preset":
            console.print(
                f"[dim]{qualified.gates_entry().rel} already holds the "
                f"{change.new} preset; nothing written.[/dim]"
            )
            return
    for change in done.changes + done.unchanged:
        console.print(f"[green]{change.rel}[/green]  {change.key}: {change.previous!r} -> {change.new!r}")


#: `cli.py` imports sub-apps by their own name, not as `app`.
config_app = app
