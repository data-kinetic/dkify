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


# ---------- spec 015: app runs are local; `runs list` is the local listing (D029) ----------

def _app_project(tmp_path, monkeypatch):
    from tests.app_harness_fixtures import make_harness

    make_harness(tmp_path, 'dataset')
    (tmp_path / '.dk').mkdir(exist_ok=True)
    (tmp_path / '.dk/config.yaml').write_text('name: demo\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_submit_from_a_subdirectory_resolves_the_project_and_refuses_an_app_id(tmp_path, monkeypatch):
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY

    ids = setup(monkeypatch)
    root = _app_project(tmp_path, monkeypatch)
    (root / 'src/deep').mkdir(parents=True)
    monkeypatch.chdir(root / 'src/deep')
    monkeypatch.setattr(r, 'call', lambda *a, **k: (_ for _ in ()).throw(AssertionError('HTTP call made')))
    result = CliRunner().invoke(r.runs_app, ['submit', 'dataset-onboard', '--work-item', ids['work']])
    assert result.exit_code == 2, result.output
    assert APP_COMMAND_LOCAL_ONLY in result.output


def test_submit_fails_closed_on_an_id_no_core_or_pack_owner_resolves(tmp_path, monkeypatch):
    """A deleted or invalid harness must not let its ID reach the wire as `dk-<id>`."""
    from dkify.command_registry import UNOWNED_COMMAND_LOCAL_ONLY

    ids = setup(monkeypatch)
    root = _app_project(tmp_path, monkeypatch)
    (root / 'harness/dataset/harness.yaml').write_text('name: [broken\n')
    monkeypatch.setattr(r, 'call', lambda *a, **k: (_ for _ in ()).throw(AssertionError('HTTP call made')))
    result = CliRunner().invoke(r.runs_app, ['submit', 'dataset-onboard', '--work-item', ids['work']])
    assert result.exit_code == 2, result.output
    assert UNOWNED_COMMAND_LOCAL_ONLY in result.output


def test_runs_list_outside_a_project_or_without_a_ledger_creates_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(r.runs_app, ['list'])
    assert result.exit_code == 1 and 'No dkify project' in result.output
    (tmp_path / '.dk').mkdir()
    (tmp_path / '.dk/config.yaml').write_text('name: demo\n')
    (tmp_path / 'sub').mkdir()
    monkeypatch.chdir(tmp_path / 'sub')
    result = CliRunner().invoke(r.runs_app, ['list', '--json'])
    assert result.exit_code == 1 and 'No run ledger' in result.output
    assert sorted(p.name for p in (tmp_path / '.dk').iterdir()) == ['config.yaml']
    assert not (tmp_path / 'sub/.dk').exists()


def test_runs_list_from_a_subdirectory_reads_the_project_ledger(tmp_path, monkeypatch):
    import json

    from dkify.ledger import Ledger, Run, utc_now

    root = _app_project(tmp_path, monkeypatch)
    Ledger(root).save(Run('r1', 'dataset-onboard', outcome='done', ended_at=utc_now()), export=False)
    (root / 'sub').mkdir()
    monkeypatch.chdir(root / 'sub')
    result = CliRunner().invoke(r.runs_app, ['list', '--json'])
    assert result.exit_code == 0, result.output
    assert [row['command'] for row in json.loads(result.stdout)] == ['dataset-onboard']


def test_submit_refuses_an_app_id_before_normalizing_or_any_network_call(tmp_path, monkeypatch):
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY

    ids = setup(monkeypatch)
    _app_project(tmp_path, monkeypatch)
    monkeypatch.setattr(r, 'call', lambda *a, **k: (_ for _ in ()).throw(AssertionError('HTTP call made')))
    monkeypatch.setattr(r, 'destination', lambda *a, **k: (_ for _ in ()).throw(AssertionError('destination read')))
    monkeypatch.setattr(r, 'normalize_command', lambda v: (_ for _ in ()).throw(AssertionError(f'normalized {v}')))
    result = CliRunner().invoke(r.runs_app, ['submit', 'dataset-onboard', '--work-item', ids['work']])
    assert result.exit_code == 2, result.output
    assert APP_COMMAND_LOCAL_ONLY in result.output


def _ledger(root):
    from dkify.ledger import Ledger, Run, utc_now

    ledger = Ledger(root)
    for rid, command in (('r1', 'dk-plan'), ('r2', 'dataset-onboard'), ('r3', 'cap.setup')):
        ledger.save(Run(rid, command, outcome='done', ended_at=utc_now()), export=False)
    return ledger


def test_runs_list_shows_stored_ids_verbatim(tmp_path, monkeypatch):
    import json

    _ledger(_app_project(tmp_path, monkeypatch))
    result = CliRunner().invoke(r.runs_app, ['list', '--json'])
    assert result.exit_code == 0, result.output
    assert [row['command'] for row in json.loads(result.stdout)] == ['dk-plan', 'dataset-onboard', 'cap.setup']
    table = CliRunner().invoke(r.runs_app, ['list'])
    assert table.exit_code == 0, table.output
    assert 'dataset-onboard' in table.output and 'dk-dataset-onboard' not in table.output


def test_runs_list_filters_by_resolved_id_and_registry_aliases(tmp_path, monkeypatch):
    import json

    import yaml

    root = _app_project(tmp_path, monkeypatch)
    (root / '.dk').mkdir(exist_ok=True)
    (root / '.dk/config.yaml').write_text(yaml.safe_dump({'name': 'demo', 'packs': ['cap']}))
    pack = root / '.dk/packs/cap/pack.yaml'
    pack.parent.mkdir(parents=True)
    pack.write_text(yaml.safe_dump({'slug': 'cap', 'commands': [{'name': 'cap.setup'}]}))
    _ledger(root)

    def ids(command):
        result = CliRunner().invoke(r.runs_app, ['list', '--command', command, '--json'])
        assert result.exit_code == 0, result.output
        return [(row['run_id'], row['command']) for row in json.loads(result.stdout)]

    assert ids('dataset-onboard') == [('r2', 'dataset-onboard')]
    assert ids('cap-setup') == ids('cap.setup') == [('r3', 'cap.setup')]
    assert ids('dk.plan') == ids('plan') == [('r1', 'dk-plan')]
    assert ids('nope-x') == []


def test_runs_sync_prints_the_withheld_count(tmp_path, monkeypatch):
    from dkify import operational_sync
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY

    monkeypatch.chdir(tmp_path)
    report = {'accepted': 0, 'pending': 0, 'stranded': 0, 'conflicted': 0, 'rejected': 0,
              'unconfirmed': 0, 'withheld': 2, 'withheld_by': {APP_COMMAND_LOCAL_ONLY: 2}}
    monkeypatch.setattr(operational_sync, 'sync', lambda root: report)
    result = CliRunner().invoke(r.runs_app, ['sync'])
    assert result.exit_code == 0, result.output
    assert f'withheld: 2 ({APP_COMMAND_LOCAL_ONLY})' in result.output
    del report['withheld'], report['withheld_by']
    assert 'withheld' not in CliRunner().invoke(r.runs_app, ['sync']).output
