"""Explicit Carbon submission and lifecycle controls. [NOLOG]"""
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

import typer

from dkify.command_names import normalize_command
from dkify.credential_store import CredentialStoreError
from dkify.enrollment import call, destination, load_binding
from dkify.output import emit_json

runs_app = typer.Typer(help='Submit and inspect Carbon runs.', no_args_is_help=True)
from dkify.output import console


def _uuid(value):
    return str(UUID(value))


@runs_app.command('submit')
def submit(command: str, work_item: str = typer.Option(..., '--work-item'),
           target: str = typer.Option('hosted', '--target'), workspace: str = typer.Option(None, '--workspace'),
           repository: str = typer.Option(None, '--repository'), project: str = typer.Option(None, '--project'),
           feature: str = typer.Option(None, '--feature', help='Published Carbon feature UUID; required for implementation.'),
           parent_run: str = typer.Option(None, '--parent-run', help='Terminal run UUID to retry as a new attempt.'),
           org: str = typer.Option(None, '--org'), profile: str = typer.Option(None, '--profile'),
           api_base: str = typer.Option(None, '--api-base'), agent: str = typer.Option(None, '--agent'),
           arguments: str = typer.Option('', '--arguments'), source_revision: str = typer.Option(None, '--source-revision'),
           execution_profile: str = typer.Option(None, '--execution-profile')):
    """Submit an explicit stage; consume Carbon's authoritative continuation eligibility."""
    try:
        command = normalize_command(command)
        if target not in ('hosted', 'local'):
            raise ValueError('--target must be hosted or local')
        bound = destination(Path.cwd(), repository=repository, project=project, org=org, profile=profile, api_base=api_base)
        body = {'command': command, 'projectId': _uuid(bound['project_id']), 'repositoryId': _uuid(bound['repository_id']),
                'workItemId': _uuid(work_item), 'target': target, 'arguments': arguments}
        if feature:
            body['featureId'] = _uuid(feature)
        if command == 'dk-implement' and not feature:
            raise ValueError('Implementation requires --feature UUID from a published task sequence')
        if parent_run:
            body['parentRunId'] = _uuid(parent_run)
        if target == 'local':
            workspace = workspace or (load_binding(Path.cwd()) or {}).get('workspace_id')
            if not workspace:
                raise ValueError('Local dispatch requires --workspace or an enrolled checkout')
            body['workspaceId'] = _uuid(workspace)
        elif workspace:
            raise ValueError('--workspace requires --target local')
        if agent:
            body['agent'] = agent
        if source_revision:
            body['sourceRevision'] = source_revision
        if execution_profile:
            profiles = call(bound, 'GET', 'execution-profiles').get('profiles', [])
            selected = [item for item in profiles if item.get('enabled') and execution_profile in (item.get('id'), item.get('slug'))]
            if len(selected) != 1:
                raise ValueError('--execution-profile must resolve to one enabled Carbon profile')
            body['executionProfileId'] = _uuid(selected[0]['id'])
        if parent_run:
            parent = call(bound, 'GET', 'runs/' + body['parentRunId'])
            action = next((a for a in parent.get('actions', []) if a.get('command') == command), None)
            if not action or not action.get('enabled'):
                raise ValueError((action or {}).get('reason') or 'Requested retry is unavailable')
            for key in ('projectId', 'repositoryId', 'workItemId', 'featureId', 'command'):
                if parent.get(key) != body.get(key):
                    raise ValueError('Retry must preserve its original project, repository, feature, task and command')
            if parent.get('sourceRevision'):
                if source_revision and source_revision != parent['sourceRevision']:
                    raise ValueError('--source-revision differs from the original retry source')
                body['sourceRevision'] = parent['sourceRevision']
        elif command in ('dk-specify', 'dk-clarify', 'dk-plan', 'dk-tasks'):
            query = urlencode({key: body[key] for key in ('projectId', 'repositoryId', 'workItemId')})
            context = call(bound, 'GET', 'runs/refinement-context?' + query)
            action = next((a for a in context.get('actions', []) if a.get('command') == command), None)
            if not action or not action.get('enabled'):
                raise ValueError((action or {}).get('reason') or 'Requested stage is unavailable')
            if action.get('sourceRevision'):
                if source_revision and source_revision != action['sourceRevision']:
                    raise ValueError('--source-revision differs from the verified predecessor')
                body['sourceRevision'] = action['sourceRevision']
            if action.get('predecessorRunId'):
                body['continuationRunId'] = action['predecessorRunId']
        emit_json(data=call(bound, 'POST', 'runs/dispatch', body))
    except (ValueError, TypeError, CredentialStoreError) as exc:
        console.print(str(exc))
        raise typer.Exit(1)


@runs_app.command('status')
def status(run_id: str, org: str = typer.Option(None, '--org'), profile: str = typer.Option(None, '--profile'),
           api_base: str = typer.Option(None, '--api-base')):
    try:
        bound = destination(Path.cwd(), org=org, profile=profile, api_base=api_base)
        emit_json(data=call(bound, 'GET', 'runs/' + _uuid(run_id)))
    except (ValueError, CredentialStoreError) as exc:
        console.print(str(exc))
        raise typer.Exit(1)


@runs_app.command('cancel')
def cancel(run_id: str, org: str = typer.Option(None, '--org'), profile: str = typer.Option(None, '--profile'),
           api_base: str = typer.Option(None, '--api-base')):
    try:
        bound = destination(Path.cwd(), org=org, profile=profile, api_base=api_base)
        path = 'runs/' + _uuid(run_id)
        current = call(bound, 'GET', path)
        action = current.get('cancelAction') or {}
        if not action.get('enabled'):
            raise ValueError(action.get('reason') or 'Cancellation is unavailable')
        emit_json(data=call(bound, 'PATCH', path + '/cancel', {}))
    except (ValueError, CredentialStoreError) as exc:
        console.print(str(exc))
        raise typer.Exit(1)


@runs_app.command('sync')
def sync(quiet: bool = typer.Option(False, '--quiet'),
         discard: list[str] = typer.Option(
             None, '--discard',
             help='Drop held runs instead of syncing: conflicted, rejected, unconfirmed, or stranded '
                  '(queued for another org than the one this checkout is enrolled with). Repeatable.'),
         retry: list[str] = typer.Option(
             None, '--retry',
             help='Re-queue held runs with their bytes unchanged, instead of syncing: rejected or '
                  'unconfirmed. Repeatable; the next `dkify runs sync` sends them.')):
    """Retry captured enrolled run mutations against their original destination.

    Exits 1 while any run is pending or held; the report's `remedy` and `held` say what
    clears each one."""
    from dkify import operational_sync
    if discard and retry:
        console.print('--discard and --retry are separate commands; pass one')
        raise typer.Exit(2)
    if discard or retry:
        try:
            result = (operational_sync.discard(Path.cwd(), discard) if discard
                      else operational_sync.retry(Path.cwd(), retry))
        except ValueError as exc:
            console.print(str(exc))
            raise typer.Exit(2)
        emit_json(data=result)
        return
    report = operational_sync.sync(Path.cwd())
    if not quiet:
        emit_json(data=report)
    if any(report[key] for key in ('pending', 'stranded', 'conflicted', 'rejected', 'unconfirmed')):
        raise typer.Exit(1)
