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


def service(monkeypatch, *, projects=1, fail_workspace=False, capabilities=None):
    repository, workspace = str(uuid4()), str(uuid4())
    project_ids = [str(uuid4()) for _ in range(projects)]
    calls = []
    def request(profile, org, base, method, path, *, body=None):
        calls.append((method, path, body))
        if path == 'repositories':
            return 200, {'repositories': [{'id': repository, 'fullName': 'data-kinetic/dkify'}]}
        if path == 'projects':
            return 200, {'projects': [{'id': p, 'repositories': [{'id': repository}]} for p in project_ids]}
        if path.startswith('mesh/'):
            return 200, {'name': 'dkify', **body}
        if path == 'fleet/workspaces/register':
            if fail_workspace:
                return 0, None
            return 200, {'schema': 'dk.workspace.receipt.v1', 'workspace': {'id': workspace, 'orgId': org,
                'repositoryId': repository, 'workspaceKey': body['workspace_key']}}
        if path == 'capabilities':
            return (200, capabilities) if capabilities is not None else (404, None)
        raise AssertionError(path)
    monkeypatch.setattr(e, '_request', request)
    return repository, project_ids, calls


def enroll(root, **kwargs):
    return e.enroll(root, name='dkify', tag='dk', remote='git@github.com:data-kinetic/dkify.git', agents=['codex'],
                    profile='default', org_id='org_test', api_base='https://api.datakinetic.com', **kwargs)


def test_enrollment_idempotent_without_sessions(tmp_path, monkeypatch):
    repo, projects, calls = service(monkeypatch)
    first = enroll(tmp_path)
    second = enroll(tmp_path)
    assert first == second == e.load_binding(tmp_path)
    assert first['project_id'] == projects[0]
    assert not any('agent-sessions' in path for _, path, _ in calls)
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
    return {'schema': 'dk.capabilities.v1', 'orgId': 'org_test', 'schemas': ['dk.run.sync.v2'],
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
