"""Enrollment confirms both records and keeps standalone isolated. [NOLOG]"""
from uuid import uuid4
import pytest
from dkify import enrollment as e
from dkify.mesh.records import MeshProject


def test_remote_hosts_and_transports():
    assert e.normalize_remote('git@github.com:Data-Kinetic/dkify.git') == e.normalize_remote('https://github.com/data-kinetic/dkify')
    assert e.normalize_remote('https://other.example/data-kinetic/dkify') != e.normalize_remote('https://github.com/data-kinetic/dkify')
    assert e.normalize_remote('/local/path') is None


def test_repository_round_trip():
    identity = str(uuid4())
    assert MeshProject.from_dict({'name': 'x', 'repositoryId': identity}).to_dict()['repository_id'] == identity


def service(monkeypatch, *, projects=1, fail_workspace=False, capabilities=None, paged=False):
    """DK-OS `/v1` (#372): projects, then each project's repositories, cursor paged; one
    repository row per project link, so the same GitHub repo has a row id per project."""
    workspace = str(uuid4())
    project_ids = [str(uuid4()) for _ in range(projects)]
    repositories = {p: str(uuid4()) for p in project_ids}
    calls = []
    def request(profile, org, base, slug, method, path, *, body=None):
        assert slug == 'acme' and org == 'org_test'
        calls.append((method, path, body))
        if path.startswith('projects?'):
            if paged and 'cursor=' not in path:
                return 200, {'items': [], 'next_cursor': 'page-2'}
            return 200, {'items': [{'id': p, 'slug': f'p{i}', 'name': 'P'} for i, p in enumerate(project_ids)],
                         'next_cursor': None}
        for p, r in repositories.items():
            if path.startswith(f'projects/{p}/repositories?'):
                return 200, {'items': [{'id': r, 'project_id': p, 'full_name': 'data-kinetic/dkify'}], 'next_cursor': None}
        if path.startswith('mesh/'):
            return 200, {'name': 'dkify', **body}
        if path == 'fleet/workspaces':
            if fail_workspace:
                return 0, None
            return 200, {'schema': 'dk.workspace.receipt.v1', 'workspace': {'id': workspace, 'orgId': slug,
                'repositoryId': body['repository_id'], 'workspaceKey': body['workspace_key']}}
        if path == 'capabilities':
            return (200, capabilities) if capabilities is not None else (404, None)
        raise AssertionError(path)
    monkeypatch.setattr(e, '_request_v1', request)
    return repositories, project_ids, calls


def enroll(root, **kwargs):
    return e.enroll(root, name='dkify', tag='dk', remote='git@github.com:data-kinetic/dkify.git', agents=['codex'],
                    profile='default', org_id='org_test', org_slug='acme', api_base='https://api.datakinetic.com',
                    **kwargs)


def test_enrollment_idempotent_without_sessions(tmp_path, monkeypatch):
    repo, projects, calls = service(monkeypatch)
    first = enroll(tmp_path)
    second = enroll(tmp_path)
    assert first == second == e.load_binding(tmp_path)
    assert first['project_id'] == projects[0] and first['repository_id'] == repo[projects[0]]
    assert first['org_slug'] == 'acme'
    assert not any('agent-sessions' in path for _, path, _ in calls)
    assert [(m, p.split('?')[0]) for m, p, _ in calls[:5]] == [
        ('GET', 'projects'), ('GET', f'projects/{projects[0]}/repositories'),
        ('PUT', 'mesh/projects/dkify'), ('POST', 'fleet/workspaces'), ('GET', 'capabilities')]


def test_enrollment_walks_every_page(tmp_path, monkeypatch):
    _, projects, calls = service(monkeypatch, paged=True)
    assert enroll(tmp_path)['project_id'] == projects[0]
    assert any('cursor=page-2' in path for _, path, _ in calls)


def test_explicit_repository_must_be_in_the_selected_project(tmp_path, monkeypatch):
    repositories, projects, _ = service(monkeypatch, projects=2)
    with pytest.raises(e.EnrollmentError, match='does not contain'):
        enroll(tmp_path, repository_id=repositories[projects[0]], project_id=projects[1])
    assert enroll(tmp_path, repository_id=repositories[projects[1]])['project_id'] == projects[1]
    assert e.load_binding(tmp_path / 'another-checkout') is None


def test_partial_registration_is_not_enrolled(tmp_path, monkeypatch):
    service(monkeypatch, fail_workspace=True)
    with pytest.raises(e.EnrollmentError, match='unconfirmed'):
        enroll(tmp_path)
    assert e.load_binding(tmp_path) is None
    pending = e.load_binding(tmp_path, include_pending=True)
    assert pending['state'] == 'pending' and pending['mesh_acknowledged']


def test_ambiguous_project_requires_selection(tmp_path, monkeypatch):
    _, projects, calls = service(monkeypatch, projects=2)
    with pytest.raises(e.EnrollmentError, match='multiple projects'):
        enroll(tmp_path)
    assert all(method == 'GET' for method, _, _ in calls)
    assert enroll(tmp_path, project_id=projects[1])['project_id'] == projects[1]


def test_standalone_does_not_contact_carbon_or_create_store(tmp_path, monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError('network forbidden')
    monkeypatch.setattr(e, '_request', reject)
    monkeypatch.setattr(e, '_request_v1', reject)
    with e.automatic_session(tmp_path, 'codex') as session:
        assert session is None
    assert not (tmp_path / '.dk').exists()


def test_offline_registered_checkout_still_executes(tmp_path, monkeypatch):
    service(monkeypatch)
    enroll(tmp_path)
    class Offline:
        session_key = 'offline-session'
        def __enter__(self):
            raise OSError('offline')
    monkeypatch.setattr(e, 'managed_session', lambda *a, **kw: Offline())
    with e.automatic_session(tmp_path, 'codex') as session:
        assert session is None
    assert e._remember(tmp_path, 'fleet-sync:offline-session')['state'] == 'pending'


def test_session_uses_routed_executor_not_requested_agent(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from dkify.runtime import invoke
    from dkify.ledger.schema import Run
    selected = Run(run_id='routed', command='dk-plan', agent='dkd')
    monkeypatch.setattr(invoke, 'build', lambda *a, **kw: (None, None, selected))
    seen = []
    @contextmanager
    def session(root, agent):
        seen.append(agent)
        yield None
    monkeypatch.setattr(e, 'automatic_session', session)
    completed = SimpleNamespace(result=SimpleNamespace(outcome='done'))
    monkeypatch.setattr(invoke, '_execute_headless', lambda *a, **kw: completed)
    assert invoke._run_headless('codex', 'dk-plan', project_root=tmp_path) is completed
    assert seen == ['dkd']


def _capabilities(**flags):
    return {'schema': 'dk.capabilities.v1', 'orgId': 'acme', 'schemas': ['dk.run.sync.v2'],
            'capabilities': flags}


@pytest.mark.parametrize('capabilities,expected', [
    (_capabilities(runSyncFeature=True), 'dk.run.sync.v2'),
    (_capabilities(runSyncFeature=False), 'dk.run.sync.v1'),
    ({**_capabilities(runSyncFeature=True), 'orgId': 'org_other'}, 'dk.run.sync.v1'),
    (None, 'dk.run.sync.v1'),
])
def test_enrollment_records_whether_the_destination_accepts_a_feature(tmp_path, monkeypatch, capabilities, expected):
    """#400: `feature` rides v2 only where the destination has said it can take it; an
    older receiver's pinned v2 envelope is `additionalProperties: false`."""
    service(monkeypatch, capabilities=capabilities)
    assert enroll(tmp_path)['run_sync'] == expected


def _carbon_era_binding(root):
    """An enrollment made before #372: registered, with no DK-OS org slug."""
    binding = {'profile': 'default', 'org_id': 'org_test', 'api_base': 'https://api.datakinetic.com',
               'repository_id': str(uuid4()), 'project_id': str(uuid4()), 'workspace_key': str(uuid4()),
               'workspace_id': str(uuid4()), 'tag': 'dk', 'state': 'registered'}
    e._remember(root, e._key(root), binding)
    return binding


def test_a_carbon_era_enrollment_names_the_fix_instead_of_failing_every_run(tmp_path, monkeypatch, capsys):
    _carbon_era_binding(tmp_path)
    def reject(*args, **kwargs):
        raise AssertionError('network forbidden')
    monkeypatch.setattr(e, 'managed_session', reject)
    with e.automatic_session(tmp_path, 'codex') as session:
        assert session is None
    err = capsys.readouterr().err
    assert 'enrolled with Carbon' in err and 'dkify mesh enroll' in err


def test_doctor_reports_a_carbon_era_enrollment_without_writing(tmp_path):
    from types import SimpleNamespace
    from dkify.doctor_checks.mesh import mesh
    from dkify.store.db import db_path
    import sqlite3
    _carbon_era_binding(tmp_path)
    path = db_path(tmp_path)

    def evidence():
        # Existence of every sidecar, the main file's bytes and mtime, and the table list
        # (read immutably, so the observation itself cannot write).
        with sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro&immutable=1', uri=True) as con:
            tables = sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        return ({s: path.with_name(path.name + s).exists() for s in ('-wal', '-shm', '-journal')},
                path.read_bytes(), path.stat().st_mtime_ns, tables)

    ctx = SimpleNamespace(config={'mesh': {'mode': 'off'}}, project_root=tmp_path, project_name='dkify')
    assert path.read_bytes()[18:20] == bytes([2, 2])  # the store is in WAL mode

    # No `-shm`: a read-only connection would create one — a write — so it is not opened,
    # and DK056 is skipped rather than bought with a write.
    before = evidence()
    assert not any(before[0].values())
    assert e.peek_binding(tmp_path) is None and not [f for f in mesh(ctx) if f.code == 'DK056']
    assert evidence() == before

    # With a live writer holding `-wal`/`-shm`, the read-only SELECT sees the binding and
    # still changes nothing.
    writer = sqlite3.connect(path)
    try:
        writer.execute('SELECT 1 FROM fleet_client_state').fetchall()
        before = evidence()
        assert before[0]['-wal'] and before[0]['-shm']
        [finding] = [f for f in mesh(ctx) if f.code == 'DK056']
        assert finding.remedy == 'dkify mesh init --mode on-http --tag dk && dkify mesh enroll'
        assert e.peek_binding(tmp_path)['org_id'] == 'org_test'
        assert evidence() == before
    finally:
        writer.close()
    fresh = SimpleNamespace(config={'mesh': {'mode': 'off'}}, project_root=tmp_path / 'fresh', project_name='x')
    assert not [f for f in mesh(fresh) if f.code == 'DK056']
