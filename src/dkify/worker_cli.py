"""Explicitly enable a foreground worker for one enrolled checkout. [NOLOG]"""
from pathlib import Path
import shutil
import signal
import typer

from dkify.local_worker import LocalWorker, WorkerError

worker_app = typer.Typer(help='Opt-in local execution for an enrolled Carbon workspace.')


@worker_app.command('start')
def start(agent: list[str] = typer.Option(..., '--agent', help='Installed agent; repeatable.'),
          once: bool = typer.Option(False, '--once', help='Claim at most one job and exit.')):
    from dkify.enrollment import load_binding
    from dkify.agents import INTEGRATIONS
    root = Path.cwd()
    binding = load_binding(root)
    if not binding:
        raise typer.BadParameter('Enroll this checkout with mesh enroll before starting a worker')
    for name in agent:
        if name not in ('goose', 'claude', 'codex') or name not in INTEGRATIONS or not shutil.which(INTEGRATIONS[name]().cli_binary):
            raise typer.BadParameter('Every worker agent must be supported and installed')
    try:
        worker = LocalWorker(root, binding, agent)
        def stop(*_):
            worker.stop_requested = True
        previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            worker.run(once=once)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    except (WorkerError, OSError, ValueError, KeyError) as exc:
        typer.echo(str(exc) if isinstance(exc, WorkerError) else 'Worker could not continue; local attempt evidence retained', err=True)
        raise typer.Exit(1) from None


def change_enabled(enabled):
    from dkify.enrollment import load_binding
    binding = load_binding(Path.cwd())
    if not binding:
        raise typer.BadParameter('Enroll this checkout first')
    # Identity does not depend on agents; this action never registers or starts work.
    try:
        worker = LocalWorker(Path.cwd(), binding, ['control'], require_installation=False)
        worker_id = worker.state.get('worker_id')
        if not worker_id:
            raise WorkerError('No local worker registration exists for this checkout')
        receipt = worker.call(f'{worker_id}/' + ('enable' if enabled else 'disable'), {})
        row = receipt.get('worker') or {}
        if (row.get('id') != worker_id or row.get('enabled') is not enabled
                or row.get('workspaceId') != binding['workspace_id']
                or row.get('orgId') != binding['org_id']):
            raise WorkerError('Worker control action is unconfirmed')
        typer.echo('Worker enabled' if enabled else 'Worker disabled')
    except (WorkerError, OSError, ValueError, KeyError) as exc:
        typer.echo(str(exc) if isinstance(exc, WorkerError) else 'Worker control could not be confirmed', err=True)
        raise typer.Exit(1) from None


@worker_app.command('enable')
def enable():
    """Explicitly re-enable a previously disabled worker; does not start execution."""
    change_enabled(True)


@worker_app.command('disable')
def disable():
    """Stop this workspace accepting work and cancel its active lease."""
    change_enabled(False)
