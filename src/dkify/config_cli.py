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
"""

from __future__ import annotations

import json
from pathlib import Path

import typer
import yaml
from rich.console import Console

from dkify.config import (
    ConfigError,
    FieldError,
    SECRET_RELS,
    entries,
    entry_for,
    env_name,
    load as config_load,
    read_raw,
    write_raw,
)
from dkify.config.registry import UnknownConfigFile

console = Console()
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
        console.print(f"[red]{rel} is not a declared config file.[/red]\n{known}")
        raise typer.Exit(2) from None


def _refuse_secret(rel: str, verb: str) -> None:
    if rel in SECRET_RELS:
        console.print(
            f"[red]{verb} will not render {rel}.[/red]  "
            f"[dim]It is declared secret. `dkify config validate {rel}` checks it "
            f"without printing what it holds.[/dim]"
        )
        raise typer.Exit(2)


def _document(rel: str, root: Path):
    try:
        return config_load(rel, root)
    except FieldError as exc:
        where = exc.where
        at = f"{rel}:{where.line}" if where.line else rel
        console.print(f"[red]{at}: {where.key}: {exc.message}[/red]")
        if exc.suggestion:
            console.print(f"[cyan]did you mean {exc.suggestion!r}?[/cyan]")
        raise typer.Exit(1) from None
    except ConfigError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from None


@app.command("get")
def get_command(
    key: str = typer.Argument(..., help="Dotted key, e.g. distributor.venv_path"),
    file: str = typer.Option(DEFAULT_REL, "--file", "-f", help="Which declared config file."),
):
    """Print one resolved value, and nothing else."""
    _resolve_entry(file)
    _refuse_secret(file, "get")
    found = _document(file, _root()).explain(key)
    if found is None:
        console.print(f"[red]{file} declares no key {key!r}.[/red]")
        raise typer.Exit(1)
    value = found.value
    # Plain stdout, not Rich: this is the half of the pair meant for `$(...)`,
    # and a colour escape in a shell substitution is a bug in someone's script.
    print(value if isinstance(value, str) else json.dumps(value, default=str))


@app.command("explain")
def explain_command(
    key: str = typer.Argument(..., help="Dotted key, e.g. distributor.venv_path"),
    file: str = typer.Option(DEFAULT_REL, "--file", "-f", help="Which declared config file."),
):
    """Show a value with the layer, scope, file and line that produced it (FR-005)."""
    entry = _resolve_entry(file)
    _refuse_secret(file, "explain")
    found = _document(file, _root()).explain(key)
    if found is None:
        console.print(f"[red]{file} declares no key {key!r}.[/red]")
        raise typer.Exit(1)

    # Plain lines, not a `Table`. A table sized this to the terminal and
    # truncated the absolute path with an ellipsis — losing precisely the answer
    # the command exists to give. Naming the file is not decoration here.
    console.print(f"value  [bold]{found.value!r}[/bold]")
    console.print(f"from   {found.describe()}", overflow="ignore", crop=False)
    console.print(f"layer  {found.layer}")
    console.print(f"scope  {found.scope}  [dim]({entry.rel})[/dim]")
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
    for entry in targets:
        if not entry.path(root).is_file():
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
        except ConfigError as exc:
            problems += 1
            console.print(f"[red]FAIL[/red]  {entry.rel if redact else exc}")
            continue

        if document.problems:
            problems += 1
            for problem in document.problems:
                where = problem.where
                at = f"{entry.rel}:{where.line}" if where.line else entry.rel
                detail = "is not valid" if redact else problem.message
                console.print(f"[red]FAIL[/red]  {at}: {where.key}: {detail}")
                if problem.suggestion and not redact:
                    console.print(f"      [cyan]did you mean {problem.suggestion!r}?[/cyan]")
            continue
        for note in document.deprecations:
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
):
    """Write one value into the project file, after checking it against the schema.

    Parsed as YAML rather than kept as a string, so `dkify config set
    mesh.stale_days 14` writes an integer and `... mesh.read_only true` writes a
    boolean — the two cases where a quoted value would be silently wrong and the
    type check is what notices.
    """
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

    root = _root()
    # Load first: refuse to write into a file that does not currently resolve,
    # rather than layering one edit on top of an existing problem and reporting
    # the second one next time.
    document = _document(file, root)
    if document.explain(key) is None:
        console.print(f"[red]{file} declares no key {key!r}.[/red]")
        raise typer.Exit(1)

    parsed = yaml.safe_load(value)
    # `read_raw`, not `load`: a validated-and-defaulted document round-tripped
    # back to disk would materialise every default into the file and drop
    # anything the schema does not declare. The registry owns both halves, which
    # is also why this does not trip the Phase 2 gate.
    raw = read_raw(entry, root)
    cursor = raw
    parts = key.split(".")
    for part in parts[:-1]:
        nxt = cursor.get(part)
        cursor[part] = nxt if isinstance(nxt, dict) else {}
        cursor = cursor[part]
    previous = cursor.get(parts[-1])
    cursor[parts[-1]] = parsed

    # Check the whole file as it would be on disk, not just the one field: a
    # value can be individually valid and still contradict the rest.
    try:
        try:
            coerced = entry.schema.coerce(raw, _where(entry), _context(root))
        except FieldError:
            # YAML 1.1 reads `off`/`on`/`yes`/`no` as booleans, so `config set jev.mode
            # off` parsed to False and was refused by the very enum that lists `off`.
            # When the parsed value is rejected but the literal text is what the user
            # typed, try it as the string it looks like; `write_raw` quotes it on disk.
            if isinstance(parsed, str):
                raise
            cursor[parts[-1]] = value
            coerced = entry.schema.coerce(raw, _where(entry), _context(root))
            parsed = value
    except FieldError as exc:
        console.print(f"[red]{entry.rel}: {exc.where.key}: {exc.message}[/red]")
        if exc.suggestion:
            console.print(f"[cyan]did you mean {exc.suggestion!r}?[/cyan]")
        raise typer.Exit(1) from None

    # A field that reads a YAML boolean as one of its strings (`jev.mode: off` is False to
    # PyYAML, and `Enum(false_means="off")` accepts it) gets the string written, not the bool.
    leaf = coerced
    for part in parts:
        leaf = leaf.get(part) if isinstance(leaf, dict) else None
    if isinstance(leaf, str) and not isinstance(parsed, str):
        cursor[parts[-1]] = parsed = leaf

    write_raw(entry, root, raw)
    console.print(f"[green]{entry.rel}[/green]  {key}: {previous!r} -> {parsed!r}")


def _where(entry):
    from dkify.config import Where

    return Where(entry.rel, "")


def _context(root: Path):
    from dkify.config import Context

    return Context(project_root=root)


#: `cli.py` imports sub-apps by their own name, not as `app`.
config_app = app
