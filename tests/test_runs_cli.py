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
            return {'actions': [{'command': 'dk-plan', 'enabled': True, 'sourceRevision': 'a' * 40, 'predecessorRunId': ids['predecessor']}]}
        return {'id': ids['run']}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['submit', '/dk.plan', '--work-item', ids['work'], '--target', 'local'])
    assert result.exit_code == 0, result.output
    body = calls[-1][2]
    assert body['command'] == 'dk-plan'
    assert body['continuationRunId'] == ids['predecessor']
    assert body['workspaceId'] == ids['workspace_id']
    assert body['sourceRevision'] == 'a' * 40


def test_ineligible_refinement_does_not_dispatch(monkeypatch):
    ids = setup(monkeypatch)
    calls = []
    def call(*args):
        calls.append(args)
        return {'actions': [{'command': 'dk-plan', 'enabled': False, 'reason': 'Clarification incomplete'}]}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['submit', 'dk-plan', '--work-item', ids['work']])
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


def test_implementation_requires_explicit_published_feature(monkeypatch):
    ids = setup(monkeypatch)
    calls = []
    monkeypatch.setattr(r, 'call', lambda *args: calls.append(args))
    result = CliRunner().invoke(r.runs_app, ['submit', 'dk-implement', '--work-item', ids['work']])
    assert result.exit_code == 1
    assert '--feature' in result.output
    assert calls == []


def retry_parent(ids, command='dk-implement'):
    return {'id': ids['run'], 'projectId': ids['project_id'], 'repositoryId': ids['repository_id'],
            'workItemId': ids['work'], 'featureId': ids['feature'], 'command': command,
            'sourceRevision': 'a'*40, 'actions': [{'command': command, 'enabled': True}]}


def test_explicit_local_retry_preserves_parent_feature_task_and_revision(monkeypatch):
    ids = setup(monkeypatch); ids['feature'] = str(uuid4())
    calls = []
    def call(bound, method, path, body=None):
        calls.append((method, path, body))
        return retry_parent(ids) if method == 'GET' else {'id': ids['run']}
    monkeypatch.setattr(r, 'call', call)
    result = CliRunner().invoke(r.runs_app, ['submit', 'dk-implement', '--work-item', ids['work'],
        '--feature', ids['feature'], '--parent-run', ids['run'], '--target', 'local', '--agent', 'codex'])
    assert result.exit_code == 0, result.output
    body = calls[-1][2]
    assert body['featureId'] == ids['feature'] and body['parentRunId'] == ids['run']
    assert body['sourceRevision'] == 'a'*40 and body['workspaceId'] == ids['workspace_id']
    assert body['workItemId'] == ids['work'] and body['agent'] == 'codex'
    assert 'continuationRunId' not in body


def test_refinement_retry_does_not_query_new_stage_continuation(monkeypatch):
    ids = setup(monkeypatch); ids['feature'] = str(uuid4())
    calls=[]
    def call(bound, method, path, body=None):
        calls.append((method,path,body))
        return retry_parent(ids,'dk-plan') if method=='GET' else {'id':ids['run']}
    monkeypatch.setattr(r,'call',call)
    result=CliRunner().invoke(r.runs_app,['submit','dk-plan','--work-item',ids['work'],
        '--feature',ids['feature'],'--parent-run',ids['run']])
    assert result.exit_code==0,result.output
    assert len(calls)==2 and not any('refinement-context' in c[1] for c in calls)
    assert calls[-1][2]['target']=='hosted' and 'workspaceId' not in calls[-1][2]


def test_retry_refuses_ineligible_identity_and_source_changes(monkeypatch):
    ids=setup(monkeypatch);ids['feature']=str(uuid4())
    for change in [{'actions':[{'command':'dk-implement','enabled':False,'reason':'Not eligible'}]},
                   {'repositoryId':str(uuid4())},{'workItemId':str(uuid4())},
                   {'featureId':str(uuid4())},{'sourceRevision':'b'*40}]:
        calls=[]
        def call(*args,**kwargs):
            calls.append(args)
            return retry_parent(ids)|change
        monkeypatch.setattr(r,'call',call)
        result=CliRunner().invoke(r.runs_app,['submit','dk-implement','--work-item',ids['work'],
            '--feature',ids['feature'],'--parent-run',ids['run'],'--source-revision','a'*40])
        assert result.exit_code==1,result.output
        assert len(calls)==1
