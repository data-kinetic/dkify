"""Machine-oriented execution entrypoint; no shell strings from request data. [NOLOG]"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Annotated

import typer

from dkify.execution.contract import validate
from dkify.execution.worker import prepare as prepare_checkout
from dkify.execution.worker import run_stdio

app = typer.Typer(help="Pinned local and hosted execution worker.")


def read_request(path: str) -> dict:
    raw = sys.stdin.read(1_048_577) if path == "-" else Path(path).read_text()
    if len(raw) > 1_048_576:
        raise ValueError("Execution request exceeds protocol limit")
    return validate(json.loads(raw))


@app.command()
def prepare(
    request: Annotated[str, typer.Option()], root: Annotated[Path, typer.Option()]
):
    try:
        prepare_checkout(read_request(request), root)
    except (ValueError, RuntimeError, OSError):
        typer.echo(
            "Pinned checkout preparation failed; inspect worker configuration", err=True
        )
        raise typer.Exit(1) from None


@app.command()
def run(request: Annotated[str, typer.Option()], root: Annotated[Path, typer.Option()]):
    try:
        status = run_stdio(read_request(request), root)
    except (ValueError, RuntimeError, OSError):
        typer.echo("Execution request rejected; inspect worker configuration", err=True)
        raise typer.Exit(1) from None
    raise typer.Exit(status)


@app.command()
def serve(
    directory: Annotated[Path, typer.Option()],
    host: str = "127.0.0.1",
    port: int = 8088,
    max_concurrent: int = 1,
    max_storage_bytes: int = 8 * 1024**3,
    min_free_bytes: int = 2 * 1024**3,
    max_job_bytes: int = 2 * 1024**3,
    max_file_bytes: int = 256 * 1024**2,
    max_runtime_seconds: int = 3600,
    max_files: int = 100000,
):
    """Serve behind an authenticated HTTPS ingress; data directory must be persistent."""
    from dkify.execution.server import make_server

    from dkify.execution.resources import Limits

    limits = Limits(
        max_concurrent,
        max_storage_bytes,
        min_free_bytes,
        max_job_bytes,
        max_file_bytes,
        max_runtime_seconds,
        max_files,
    )
    server = make_server(
        directory, os.environ.get("ARC_EXECUTION_TOKEN", ""), host, port, limits=limits
    )
    import signal

    def terminate(*_):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        finally:
            signal.signal(signal.SIGTERM, previous)
