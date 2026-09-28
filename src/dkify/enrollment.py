"""Acknowledged, checkout-local enrollment with DK-OS. Credentials stay in their profile. [NOLOG]

Enrollment speaks DK-OS `/v1` with the org selected by `X-DKOS-Org` (#372): the project
and repository lists, the mesh project, the fleet workspace and the capabilities read.
`call` below still speaks the Carbon org path for `dkify runs`, which DK-OS does not
expose in that shape.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit, quote

from dkify import auth
from dkify.dkos import bound_request as _request_v1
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


def peek_binding(root):
    """The registered binding, read without writing anything — for `doctor`, which must
    leave the store's bytes and mtime alone. None when there is none or it is unreadable."""
    import json
    import sqlite3
    from dkify.store.db import db_path
    path = db_path(Path(root))
    if not path.exists():
        return None
    # Read-only, and no `open_store`: that connects AND migrates (WAL mode, schema, ALTERs,
    # a `schema_migrations` row). A read-only connection to a WAL database creates `-shm`
    # (and `-wal`) when they are absent — a write — so with no `-shm` there it is not
    # opened at all. Skipping DK056 is acceptable; a write or a torn read is not.
    try:
        with path.open('rb') as handle:
            header = handle.read(20)
    except OSError:
        return None
    in_wal = len(header) == 20 and header[18] == 2 and header[19] == 2
    if in_wal and not path.with_name(path.name + '-shm').exists():
        return None
    try:
        connection = sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)
        try:
            row = connection.execute('SELECT payload FROM fleet_client_state WHERE id=?', (_key(root),)).fetchone()
        finally:
            connection.close()
        value = json.loads(row[0]) if row else None
    except (sqlite3.Error, ValueError, TypeError):
        return None
    return value if isinstance(value, dict) and value.get('state') == 'registered' else None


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
    """A Carbon org-path call — `dkify runs` only; enrollment itself uses `_call`."""
    status, result = _request(binding['profile'], binding['org_id'], binding['api_base'], method, path, body=body)
    if status not in (200, 201, 202) or not isinstance(result, dict):
        raise EnrollmentError(f'Carbon request was not acknowledged (HTTP {status}); remote state is unconfirmed')
    return result


def _call(binding, method, path, body=None):
    status, result = _request_v1(binding['profile'], binding['org_id'], binding['api_base'], binding['org_slug'],
                                 method, path, body=body)
    if status not in (200, 201) or not isinstance(result, dict):
        raise EnrollmentError(f'DK-OS request was not acknowledged (HTTP {status}); remote state is unconfirmed')
    return result


def _pages(binding, path):
    """Every item of a cursor-paged DK-OS list, refusing a cursor that does not advance."""
    items, cursor, seen = [], None, set()
    while True:
        page = _call(binding, 'GET', path + ('?' + urlencode({'cursor': cursor, 'limit': 200}) if cursor else '?limit=200'))
        rows = page.get('items')
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise EnrollmentError('DK-OS list response is not a collection; remote state is unconfirmed')
        items.extend(rows)
        cursor = page.get('next_cursor')
        if not cursor:
            return items
        if cursor in seen:
            raise EnrollmentError('DK-OS pagination made no progress; remote state is unconfirmed')
        seen.add(cursor)


def enroll(root, *, name, tag, remote, agents, profile, org_id, org_slug, api_base, repository_id=None, project_id=None):
    root = Path(root).resolve()
    binding = {'profile': profile, 'org_id': org_id, 'org_slug': org_slug, 'api_base': auth.normalize_api_base(api_base)}
    # DK-OS has no org-wide repository list: a repository row belongs to one project.
    candidates = [(p, r) for p in _pages(binding, 'projects')
                  for r in _pages(binding, 'projects/' + quote(str(p.get('id', '')), safe='') + '/repositories')]
    if repository_id:
        repository_id = _uuid(repository_id)
        matches = [(p, r) for p, r in candidates if r.get('id') == repository_id]
    else:
        normalized = normalize_remote(remote)
        # DK-OS repositories are GitHub installations. Never match another host by path alone.
        matches = [(p, r) for p, r in candidates
                   if normalized and normalized == 'github.com/' + str(r.get('full_name', '')).lower()]
    if project_id:
        project_id = _uuid(project_id)
        if matches and not any(p.get('id') == project_id for p, _ in matches):
            raise EnrollmentError('Selected project does not contain the selected repository')
        matches = [(p, r) for p, r in matches if p.get('id') == project_id]
    if not matches:
        raise EnrollmentError('Select an existing DK-OS repository with --repository UUID; the Git remote did not resolve uniquely')
    if len(matches) > 1:
        raise EnrollmentError('Repository belongs to multiple projects; select --project UUID: '
                              + ', '.join(str(p.get('id')) for p, _ in matches))
    project, repository = matches[0]
    repository_id, project_id = _uuid(repository.get('id')), _uuid(project.get('id'))
    workspace_key = _workspace_key(root, [profile, org_id, binding['api_base'], repository_id])
    binding.update(repository_id=repository_id, project_id=project_id, workspace_key=workspace_key,
                   checkout_path=str(root), tag=tag, state='pending', mesh_acknowledged=False)
    _remember(root, _key(root), binding)
    mesh = _call(binding, 'PUT', 'mesh/projects/' + quote(name, safe=''),
                 {'tag': tag, 'repoRemote': remote, 'repoPath': str(root), 'agents': list(agents), 'repositoryId': repository_id})
    if mesh.get('repositoryId') != repository_id or mesh.get('name') != name:
        raise EnrollmentError('Mesh receipt does not match the requested repository; enrollment remains pending')
    binding['mesh_acknowledged'] = True
    _remember(root, _key(root), binding)
    workspace = _call(binding, 'POST', 'fleet/workspaces',
                      {'workspace_key': workspace_key, 'repository_id': repository_id, 'tags': [tag]})
    row = workspace.get('workspace') or {}
    # DK-OS answers `orgId` as the slug `X-DKOS-Org` selected.
    if (workspace.get('schema') != 'dk.workspace.receipt.v1' or row.get('orgId') != org_slug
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
        status, body = _request_v1(binding['profile'], binding['org_id'], binding['api_base'], binding['org_slug'],
                                   'GET', 'capabilities')
    except Exception:
        return 'dk.run.sync.v1'
    accepts = (status == 200 and isinstance(body, dict) and body.get('schema') == 'dk.capabilities.v1'
               and body.get('orgId') == binding['org_slug'] and isinstance(body.get('schemas'), list)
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
    if not binding.get('org_slug'):
        # Enrolled with Carbon before #372. Its fleet routes are gone from this endpoint, so
        # registering would only fail on every run; say what fixes it instead. (DK056)
        sys.stderr.write('fleet: this checkout was enrolled with Carbon; local execution continues, '
                         'but it is not registered with DK-OS — run `dkify mesh enroll`\n')
        yield None
        return
    session = managed_session(root, repository_id=binding['repository_id'], agent=agent,
                              profile=binding['profile'], org_id=binding['org_id'], api_base=binding['api_base'],
                              workspace_key=binding['workspace_key'], tags=(binding['tag'],),
                              org_slug=binding.get('org_slug'))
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
