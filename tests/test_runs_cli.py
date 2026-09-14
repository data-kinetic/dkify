"""CLI delegates eligibility and pins continuation evidence. [NOLOG]"""
from uuid import uuid4
from typer.testing import CliRunner
from dkify import runs_cli as r


def setup(monkeypatch):
    ids = {k: str(uuid4()) for k in ('repository_id', 'project_id', 'workspace_id', 'run', 'predecessor', 'work')}
    monkeypatch.setattr(r, 'destination', lambda *a, **k: {**ids, 'org_id': 'org_x', 'profile': 'default', 'api_base': 'https://api.datakinetic.com'})
    monkeypatch.setattr(r, 'load_binding', lambda *a: ids)
    return ids


def test_submit_uses_predecessor_and_local_workspace(monkeypatch):
    ids = setup(monkeypatch)
    calls = []
    def call(bound, method, path, body=None):
        calls.append((method, path, body))
        if path.startswith('runs/refinement-context'):
            return {'actions': [{'command': 'dk.plan', 'enabled': True, 'sourceRevision': 'a' * 40, 'predecessorRunId': ids['predecessor']}]}
        return {'id': ids['run']}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['submit', 'dk.plan', '--work-item', ids['work'], '--target', 'local'])
    assert result.exit_code == 0, result.output
    body = calls[-1][2]
    assert body['continuationRunId'] == ids['predecessor']
    assert body['workspaceId'] == ids['workspace_id']
    assert body['sourceRevision'] == 'a' * 40


def test_ineligible_refinement_does_not_dispatch(monkeypatch):
    ids = setup(monkeypatch)
    calls = []
    def call(*args):
        calls.append(args)
        return {'actions': [{'command': 'dk.plan', 'enabled': False, 'reason': 'Clarification incomplete'}]}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['submit', 'dk.plan', '--work-item', ids['work']])
    assert result.exit_code == 1
    assert 'Clarification incomplete' in result.output
    assert len(calls) == 1


def test_cancel_requires_server_eligibility(monkeypatch):
    ids = setup(monkeypatch)
    calls = []
    def call(*args):
        calls.append(args)
        return {'cancelAction': {'enabled': False, 'reason': 'Already terminal'}}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['cancel', ids['run']])
    assert result.exit_code == 1
    assert len(calls) == 1
