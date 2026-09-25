"""Acknowledged, checkout-local Carbon enrollment. Credentials stay in their profile. [NOLOG]"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, quote

from dkify import auth
from dkify.fleet_session import _remember, _workspace_key, _uuid, managed_session
from dkify.run_sync import content_hash
from dkify.task_sync import _request


class EnrollmentError(ValueError):
    pass


def _key(root):
    return 'enrollment:' + content_hash(str(Path(root).resolve()))


def load_binding(root, *, include_pending=False):
    # Reading an unenrolled checkout must not create a store or make network calls.
    from dkify.store.db import db_path
    if not db_path(Path(root)).exists():
        return None
    value = _remember(root, _key(root))
    return value if value and (include_pending or value.get('state') == 'registered') else None


def normalize_remote(remote):
    value = (remote or '').strip()
    if re.match(r'^[^/@:]+@[^/:]+:', value):
        value = 'ssh://' + value.replace(':', '/', 1)
    parsed = urlsplit(value)
    if parsed.scheme not in ('ssh', 'https', 'http', 'git') or not parsed.hostname:
        return None
    path = parsed.path.strip('/').removesuffix('.git')
    return f'{parsed.hostname.lower()}/{path.lower()}' if path else None


def call(binding, method, path, body=None):
    status, result = _request(binding['profile'], binding['org_id'], binding['api_base'], method, path, body=body)
    if status not in (200, 201, 202) or not isinstance(result, dict):
        raise EnrollmentError(f'Carbon request was not acknowledged (HTTP {status}); remote state is unconfirmed')
    return result


def enroll(root, *, name, tag, remote, agents, profile, org_id, api_base, repository_id=None, project_id=None):
    root = Path(root).resolve()
    binding = {'profile': profile, 'org_id': org_id, 'api_base': auth.normalize_api_base(api_base)}
    repositories = call(binding, 'GET', 'repositories').get('repositories', [])
    if repository_id:
        repository_id = _uuid(repository_id)
        matches = [r for r in repositories if r.get('id') == repository_id]
    else:
        normalized = normalize_remote(remote)
        # Carbon repositories are GitHub installations. Never match another host by path alone.
        matches = [r for r in repositories if normalized and normalized == 'github.com/' + str(r.get('fullName', '')).lower()]
    if len(matches) != 1:
        raise EnrollmentError('Select an existing Carbon repository with --repository UUID; the Git remote did not resolve uniquely')
    repository_id = _uuid(matches[0]['id'])
    projects = call(binding, 'GET', 'projects').get('projects', [])
    matches = [p for p in projects if any(r.get('id') == repository_id for r in p.get('repositories', []))]
    if project_id:
        project_id = _uuid(project_id)
        if not any(p.get('id') == project_id for p in matches):
            raise EnrollmentError('Selected project does not contain the selected repository')
    elif len(matches) > 1:
        raise EnrollmentError('Repository belongs to multiple projects; select --project UUID: ' + ', '.join(p['id'] for p in matches))
    elif matches:
        project_id = _uuid(matches[0]['id'])
    workspace_key = _workspace_key(root, [profile, org_id, binding['api_base'], repository_id])
    binding.update(repository_id=repository_id, project_id=project_id, workspace_key=workspace_key,
                   checkout_path=str(root), tag=tag, state='pending', mesh_acknowledged=False)
    _remember(root, _key(root), binding)
    mesh = call(binding, 'PUT', 'mesh/projects/' + quote(name, safe=''),
                {'tag': tag, 'repoRemote': remote, 'repoPath': str(root), 'agents': list(agents), 'repositoryId': repository_id})
    if mesh.get('repositoryId') != repository_id or mesh.get('name') != name:
        raise EnrollmentError('Mesh receipt does not match the requested repository; enrollment remains pending')
    binding['mesh_acknowledged'] = True
    _remember(root, _key(root), binding)
    workspace = call(binding, 'POST', 'fleet/workspaces/register',
                     {'workspace_key': workspace_key, 'repository_id': repository_id, 'tags': [tag]})
    row = workspace.get('workspace') or {}
    if (workspace.get('schema') != 'dk.workspace.receipt.v1' or row.get('orgId') != org_id
            or row.get('repositoryId') != repository_id or row.get('workspaceKey') != workspace_key):
        raise EnrollmentError('Workspace receipt does not match the requested checkout; enrollment remains pending')
    binding.update(workspace_id=_uuid(row.get('id')), state='registered', run_sync=run_sync_schema(binding))
    _remember(root, _key(root), binding)
    return binding


def run_sync_schema(binding):
    """The run-sync version this destination has said it accepts, captured once (#400).

    `dk.run.sync.v2` with a `feature` section is additive in the schema but not on an
    older receiver's pinned copy, whose envelope is `additionalProperties: false`. So
    the section is sent only where `dk.capabilities.v1` lists `dk.run.sync.v2` and sets
    `runSyncFeature`; anything else — including no answer — keeps v1, as before.
    """
    try:
        status, body = _request(binding['profile'], binding['org_id'], binding['api_base'], 'GET', 'capabilities')
    except Exception:
        return 'dk.run.sync.v1'
    accepts = (status == 200 and isinstance(body, dict) and body.get('schema') == 'dk.capabilities.v1'
               and body.get('orgId') == binding['org_id'] and isinstance(body.get('schemas'), list)
               and 'dk.run.sync.v2' in body['schemas'] and isinstance(body.get('capabilities'), dict)
               and body['capabilities'].get('runSyncFeature') is True)
    return 'dk.run.sync.v2' if accepts else 'dk.run.sync.v1'


def destination(root, *, repository=None, project=None, org=None, profile=None, api_base=None):
    binding = load_binding(root) or {}
    value = {'repository_id': repository or binding.get('repository_id'), 'project_id': project or binding.get('project_id'),
             'org_id': org or binding.get('org_id'), 'profile': profile or binding.get('profile', 'default'),
             'api_base': api_base or binding.get('api_base', auth.DEFAULT_API_BASE)}
    if not value['org_id']:
        raise EnrollmentError('Enroll this checkout or supply --org')
    return value


@contextmanager
def automatic_session(root, agent):
    """Explicit enrollment enables operational liveness; outages never block local execution."""
    import os
    from dkify.runtime.local_context import ENV_KEY
    binding = None if os.environ.get(ENV_KEY) else load_binding(root)
    if not binding:
        yield None
        return
    session = managed_session(root, repository_id=binding['repository_id'], agent=agent,
                              profile=binding['profile'], org_id=binding['org_id'], api_base=binding['api_base'],
                              workspace_key=binding['workspace_key'], tags=(binding['tag'],))
    try:
        session.__enter__()
    except Exception:
        _remember(root, 'fleet-sync:' + session.session_key, {'state': 'pending', 'repository_id': binding['repository_id']})
        sys.stderr.write('fleet: Registration was not acknowledged; local execution continues, synchronization pending\n')
        yield None
        return
    try:
        yield session
    except BaseException:
        session.__exit__(*sys.exc_info())
        raise
    else:
        session.__exit__(None, None, None)
