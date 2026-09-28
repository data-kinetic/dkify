"""Inspect the selected raw command source. [NOLOG]"""
from pathlib import Path
import typer
from dkify.command_bodies import body

commands_app = typer.Typer(help='Inspect resolved command instructions.', no_args_is_help=True)


@commands_app.command('show')
def show(name: str, source: bool = typer.Option(False, '--source')) -> None:
    try:
        resolved = body(Path.cwd(), name)
    except (OSError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if source:
        typer.echo(f'{resolved.source}: {resolved.path} (sha256:{resolved.sha256})', err=True)
    typer.echo(resolved.text, nl=False)
