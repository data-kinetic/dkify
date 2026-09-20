"""`dkify namespace` — derive a session name, and read the registry and the ledger.

THE POINT OF THIS COMMAND IS THAT IT ASKS FOR ONE TOKEN. Plan 5.1 ranks "derive, then ask for
one" as the most durable way to make the scheme stick, because it reduces the human decision
from four segments to the only one a machine cannot know. `org`, `program` and `project` come
from the registry via the landing repo. `focus` comes from the human. That asymmetry is the
whole design, and it is why `name` refuses to invent a focus even when it could guess a
plausible one from the branch.

IT DOES NOT SET THE NAME. Nothing in dkify can — the name lives in the agent harness, and on
Claude Code the only writable surface is the session's own job state, which is protected. So
this prints a name for a human or a hook to use, and says so rather than implying it took
effect.
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape

from dkify.namespace import (
    Registry,
    RegistryError,
    SessionName,
    UnknownRepo,
    compose,
    derive,
    entry_snippet,
    landing_repo,
    registry_path,
)

namespace_app = typer.Typer(
    name="namespace",
    help="Agent session names: derive one, check the registry, read the lineage ledger.",
    no_args_is_help=True,
)
console = Console()


def _interactive() -> bool:
    """Is there a human at the other end to ask for `focus`?

    A named helper rather than an inline `sys.stdin.isatty()` because this is the branch that
    decides between prompting and refusing, and a test runner swaps stdin underneath the
    call — so the inline form was untestable in exactly the case that matters.
    """
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def _ref(value: str) -> str:
    """A session ref in the roster's own `[4498c6]` notation, safe for Rich.

    Rich reads a bracketed token as a style tag and deletes it, which silently removed the
    one identifier the scheme says to reconcile by (plan rule 8: address by name, reconcile
    by ref). Every ref printed here goes through this.
    """
    return escape(f"[{value}]")


def _load() -> Registry:
    try:
        return Registry.load()
    except RegistryError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e


@namespace_app.command("show")
def show_command():
    """List every registered project and the repos it owns."""
    registry = _load()
    if not registry.exists:
        console.print(f"[yellow]No registry at {registry.path}.[/yellow]")
        console.print("[dim]Create it — see section 4.2 of the agent-naming plan.[/dim]")
        raise typer.Exit(1)

    projects = registry.projects()
    if not projects:
        console.print(f"[yellow]{registry.path} declares no projects.[/yellow]")
        raise typer.Exit(1)

    for coords in projects:
        console.print(f"[bold]{coords.prefix}[/bold]")
        for repo in registry.repos_for(coords):
            marker = "" if repo.exists() else "  [red](missing)[/red]"
            console.print(f"    {repo}{marker}")
    console.print(f"\n[dim]{len(projects)} project(s) · {registry.path}[/dim]")


@namespace_app.command("resolve")
def resolve_command(
    path: Path = typer.Argument(None, help="A path inside the repo. Defaults to the cwd."),
):
    """Which project owns this path? Prints `org/[program/]project`, or explains the miss."""
    registry = _load()
    repo = landing_repo(path)
    coords = registry.resolve(repo)
    if coords is None:
        console.print(f"[yellow]{repo}[/yellow] is not in any project's repos list.")
        console.print(f"\n[dim]Add it to {registry_path()}:[/dim]\n")
        console.print(entry_snippet_placeholder(repo))
        raise typer.Exit(1)
    console.print(coords.prefix)


def entry_snippet_placeholder(repo: Path) -> str:
    """The shape of the entry to add, with the two unknown tokens left as placeholders.

    Deliberately not a guess at the org and project. Plan 4.4 step 3 says do not guess, and
    a snippet that filled in `dkify` for `~/Code/dkify` would be teaching exactly the habit
    the registry exists to break — `dkify` is not `dkify-cli`.
    """
    from dkify.namespace import Coordinates

    return entry_snippet(Coordinates("<org>", "<project>"), repo)


@namespace_app.command("name")
def name_command(
    focus: str = typer.Option(
        None,
        "--focus",
        "-f",
        help="This session's standing mandate. The one segment a machine cannot infer.",
    ),
    role: str = typer.Option(
        None, "--role", help="When several agents serve one effort: lead, advisor, mirror."
    ),
    instance: int = typer.Option(None, "--instance", help="Tie-breaker only."),
    path: Path = typer.Option(
        None, "--path", help="The repo the change lands in. Defaults to the cwd."
    ),
):
    """Derive a session name, asking only for `focus` (plan 4.4 and 5.1).

    Prints the name on stdout and everything else on stderr, so a hook can use it directly.
    """
    registry = _load()
    try:
        coords = derive(path, registry)
    except UnknownRepo as e:
        console.print(f"[red]{e}[/red]", style=None)
        console.print(
            "\n[dim]Not guessing. A guessed project is a name that claims one repo while "
            "the session touches three.[/dim]"
        )
        console.print(f"\n[dim]Add it to {registry_path()}:[/dim]\n")
        console.print(entry_snippet_placeholder(e.path))
        raise typer.Exit(1) from e

    if not focus:
        # Steps 1-3 are done and only step 4 is left. In a terminal, ask. In a hook or a pipe,
        # print what was derived and stop — prompting into a closed stdin would hang a
        # SessionStart hook, which is a worse failure than not naming the session.
        if _interactive():
            console.print(f"[dim]Derived[/dim] [bold]{coords.prefix}[/bold][dim]/…[/dim]")
            focus = typer.prompt("focus (this session's standing mandate, kebab-case)")
        else:
            console.print(
                f"[yellow]Derived {coords.prefix}, but --focus is required "
                "and stdin is not a terminal.[/yellow]"
            )
            console.print(
                "[dim]`focus` names the mandate, not the task: it must still be true when "
                "the session ends.[/dim]"
            )
            raise typer.Exit(2)

    name = compose(coords, focus, role=role, instance=instance)
    problems = name.violations()
    if problems:
        console.print(f"[red]{name}[/red]")
        for problem in problems:
            console.print(f"  [red]·[/red] {problem}")
        raise typer.Exit(1)

    # stdout, unadorned — this is the value a caller consumes.
    print(str(name))
    console.print(
        "\n[dim]dkify cannot set this; the name lives in the agent harness. "
        "Set it there, then it will reconcile.[/dim]"
    )


@namespace_app.command("check")
def check_command(
    name: str = typer.Argument(..., help="A session name to validate against the registry."),
):
    """Validate one name against the grammar and the registry."""
    registry = _load()
    try:
        parsed = SessionName.parse(name)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e

    problems = parsed.violations()
    if not registry.knows(parsed.coordinates) and registry.exists:
        problems.append(f"{parsed.coordinates.prefix} is not a registered project")

    if problems:
        for problem in problems:
            console.print(f"[red]·[/red] {problem}")
        raise typer.Exit(1)
    console.print(f"[green]{parsed}[/green] — registered and within budget.")


@namespace_app.command("owns")
def owns_command(
    path: Path = typer.Argument(..., help="The path about to be written."),
    origin: Path = typer.Option(
        None, "--from", help="The session's own repo. Defaults to the cwd."
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Say nothing; exit code only."),
):
    """Does `path` belong to the same project as this session? Exit 0 yes, 1 no, 2 unknown.

    The primitive behind plan 6.2's first hard trigger — *about to edit a path outside the
    current project's repos list*. This is the `Dkify upgrade` case exactly, one name across
    three repos, and it is the trigger that fires on the first cross-repo write rather than
    after the fact.

    EXIT 2 IS NOT EXIT 1. An unregistered origin, a missing registry, or a path nobody claims
    means the question cannot be answered — and a hook that blocks an edit because it could
    not answer a question would make every unregistered machine unusable. The caller treats
    2 as 'carry on'.
    """
    try:
        registry = Registry.load()
    except RegistryError:
        raise typer.Exit(2) from None
    if not registry.exists:
        raise typer.Exit(2)

    mine = registry.resolve(landing_repo(origin))
    if mine is None:
        raise typer.Exit(2)

    target = registry.resolve(path)
    if target == mine:
        raise typer.Exit(0)

    if not quiet:
        where = target.prefix if target else "no registered project"
        console.print(
            f"[yellow]{path}[/yellow] belongs to [bold]{where}[/bold]; "
            f"this session's project is [bold]{mine.prefix}[/bold]."
        )
    raise typer.Exit(1)


@namespace_app.command("ledger")
def ledger_command(
    ref: str = typer.Option(None, "--ref", help="Show one session's history instead of all."),
    limit: int = typer.Option(20, "--limit", help="Most recent N records."),
):
    """Read `~/.dk/sessions.jsonl` — who spawned what, and what was renamed to what.

    This answers 'what was this session called before' WITHOUT asking the session, which is
    the entire point of the ledger (plan 6.7).
    """
    from dkify.sessions import history, ledger_path, read_ledger

    records = history(ref) if ref else read_ledger()
    if not records:
        where = f" for [{ref}]" if ref else ""
        console.print(f"[dim]No records{where} in {ledger_path()}.[/dim]")
        return

    for entry in records[-limit:]:
        parent = entry.get("parent")
        lineage = f" [dim]<- {_ref(parent)}[/dim]" if parent else ""
        console.print(
            f"[dim]{entry['ts']}[/dim]  [bold]{entry['event']:<6}[/bold] "
            f"[dim]{_ref(entry['ref'])}[/dim] {escape(entry['name'])}{lineage}"
        )


#: `close` is NOT in this set, and that is the whole point — see `record_command`.
RECORDABLE_BY_HAND = ("spawn", "rename", "done")


@namespace_app.command("record")
def record_command(
    event: str = typer.Argument(..., help="spawn | rename | done"),
    ref: str = typer.Option(..., "--ref", help="The session's immutable ref."),
    name: str = typer.Option(..., "--name", help="The session's name at this moment."),
    parent: str = typer.Option(None, "--parent", help="The ref of the spawning session."),
):
    """Append a `spawn`, `rename` or `done` to the lineage ledger.

    `close` IS NOT ACCEPTED HERE — it is written by the SessionEnd hook through
    `namespace session-end`. Use `done` to report that your exit criteria are met.

    The split is the difference between testimony and evidence, and it exists because
    collapsing the two breaks DK053 in whichever direction you resolve it. `done` is the one
    event a session legitimately reports about itself: only the session knows whether its
    mandate is met, and plan 6.8 already tells a finished session to report. `close` is a
    fact about the world — a session cannot observe its own ending, so it does not get to
    claim it.
    """
    from dkify.sessions import record

    if event == "close":
        console.print("[red]`close` is not recordable by hand.[/red]")
        console.print(
            "\n[dim]It means 'this session ended', which only the SessionEnd hook can "
            "observe. To report that your exit criteria are met, record `done` — that is "
            "the event for it, and plan 6.8's 'report, request close, and stop'.[/dim]"
        )
        raise typer.Exit(1)

    if event not in RECORDABLE_BY_HAND:
        console.print(f"[red]{event!r} is not one of {', '.join(RECORDABLE_BY_HAND)}.[/red]")
        raise typer.Exit(1)

    try:
        entry = record(event, ref=ref, name=name, parent=parent)
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from e
    console.print(
        f"[dim]{entry['ts']} {entry['event']} "
        f"{_ref(entry['ref'])} {escape(entry['name'])}[/dim]"
    )


@namespace_app.command("session-end")
def session_end_command(
    ref: str = typer.Option(..., "--ref", help="The session's immutable ref."),
    name: str = typer.Option("", "--name", help="The session's last known name."),
):
    """Record `close`. THE SessionEnd HOOK'S ENTRY POINT — not a way to declare yourself done.

    Separate from `record` so that the only spelling of `close` in the CLI is one that names
    the moment it belongs to. An agent reaching for this mid-session is writing "this session
    ended" about a session that is still running, and the command name says so.

    Falls back to the ledger's last known name for the ref when `--name` is absent, because
    a SessionEnd hook payload does not carry the display name and a `close` with no name is
    a record nobody can read.
    """
    from dkify.sessions import history, record

    if not name:
        previous = history(ref)
        name = previous[-1]["name"] if previous else ref

    entry = record("close", ref=ref, name=name)
    console.print(
        f"[dim]{entry['ts']} {entry['event']} "
        f"{_ref(entry['ref'])} {escape(entry['name'])}[/dim]"
    )


@namespace_app.command("roster")
def roster_command():
    """The live fleet, reconciled against the registry — what `dkify doctor` reports on."""
    from dkify.sessions import finished_refs, live_sessions

    registry = _load()
    fleet = live_sessions()
    if not fleet:
        console.print("[dim]No live agent sessions (or no `claude` on PATH).[/dim]")
        return

    done = finished_refs()
    for session in sorted(fleet, key=lambda s: s.name):
        parsed = session.parsed
        if parsed is None:
            status = "[red]not the grammar[/red]"
        elif parsed.violations():
            status = f"[red]{parsed.violations()[0]}[/red]"
        elif registry.exists and not registry.knows(parsed.coordinates):
            status = f"[red]{parsed.coordinates.prefix} unregistered[/red]"
        else:
            status = "[green]ok[/green]"
        closed = " [yellow](reported done, still alive)[/yellow]" if session.ref in done else ""
        console.print(
            f"[dim]{_ref(session.ref)}[/dim] {escape(session.name)}  {status}"
            f"  [dim]{escape(session.kind)}[/dim]{closed}"
        )
