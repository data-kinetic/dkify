"""Mixed native/direct execution boundaries, without live provider calls. [NOLOG]"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import dkify

from dkify.agents.runtime import ArgvSpec, InvocationSpec, UnsupportedInvocation
from dkify.runtime.direct import DirectIntegration

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/'templates/scaffold-distributor/src'
sys.path.insert(0,str(SRC))


def direct_project(tmp_path):
    import shutil
    (tmp_path/'.dk').mkdir(exist_ok=True)
    shutil.copyfile(ROOT/'templates/scaffold/distributor.yaml',tmp_path/'.dk/distributor.yaml')
    return tmp_path


def central_runtime(tmp_path, monkeypatch):
    import venv
    import shutil
    generation = tmp_path / 'central-generation'
    venv.EnvBuilder(with_pip=False, symlinks=True, system_site_packages=True).create(generation)
    site = next((generation / 'lib').glob('python*/site-packages'))
    shutil.copytree(SRC / 'dkd', site / 'dkd')
    monkeypatch.setattr('dkify.dkd_runtime.ready', lambda: generation)
    return generation


def test_review_uses_selected_agent_without_reentering_router(tmp_path, monkeypatch):
    from dkify.runtime import invoke
    class Fake:
        def headless_invoke(self,spec):
            assert spec.command=='dk.review'
            return ArgvSpec(['chosen-reviewer'],cwd=tmp_path)
    monkeypatch.setattr(invoke,'integration_for',lambda agent:Fake())
    monkeypatch.setattr('dkify.routing.project_decision',lambda *a,**k:pytest.fail('review rerouted'))
    spec,argv,run=invoke.build('reviewer','dk.review',project_root=tmp_path,body='Review',model='review-pin')
    assert run.agent=='reviewer' and spec.model=='review-pin'


@pytest.mark.parametrize("decision", [None, SimpleNamespace(selected=SimpleNamespace(family=None))])
def test_native_unknown_family_fails_closed(decision):
    from dkd.config import DistributorConfig
    from dkd.registry import RegistryError
    from dkd.router import RouteDecision, resolve_reviewer
    from dkd.tasks import Task
    cfg=DistributorConfig.load(ROOT/'templates/scaffold/distributor.yaml')
    task=Task('T001','x','code','phase',False,'Implement')
    route=RouteDecision('T001','native-model','default',None,'test',agent='codex',
                        shared_decision=decision)
    with pytest.raises(RegistryError,match='known family'):
        resolve_reviewer(task,route,cfg)


def test_direct_invocation_payload_preserves_root_budget_scope(tmp_path, monkeypatch):
    direct_project(tmp_path)
    central_runtime(tmp_path, monkeypatch)
    spec=InvocationSpec(command='dk-plan',body='Plan this',run_id='child',
        result_path=tmp_path/'.dk/runs/child/result.json',cwd=tmp_path,model='flash',
        budget_usd=1, budget_scope='root-run',timeout_s=22)
    argv=DirectIntegration().headless_invoke(spec)
    data=json.loads(argv.stdin)
    assert data['budget_scope']=='root-run'
    assert data['timeout_s']==22
    assert data['command']=='dk-plan'


@pytest.mark.parametrize("command", ["dk-plan", "dk.review"])
def test_direct_child_phase_keeps_command_report_and_budget_scope(tmp_path,command):
    direct_project(tmp_path)
    result_path=tmp_path/'.dk/runs/child/result.json'
    payload={'command':command,'body':'Make a plan','arguments':'001-x','run_id':'child',
             'result_path':str(result_path),'model':'flash','budget_usd':1,
             'budget_scope':'root-run','timeout_s':17,'result_schema':None}
    # Launch a real child using the actual adapter/main. Only provider generation is
    # replaced; the result codec, phase dispatch, budget object and filesystem are real.
    script=r'''
import json,re,sys,os
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch
import dkd.agent
executor = ModuleType('dkd.agent.executor')
executor._client_for = lambda *args: SimpleNamespace()
executor._diff_since = lambda *args: ''
sys.modules['dkd.agent.executor'] = executor
dkd.agent.executor = executor
from dkd.agent.loop import LoopResult
from dkd.telemetry.schema import TokenUsage
from dkify.runtime.direct import main

def loop(**kwargs):
    path=Path(re.search(r'write (.+?/result.json) as JSON',kwargs['user_prompt'])[1])
    path.write_text(json.dumps({'schema':'dk.result.v1','command':os.environ['TEST_COMMAND'],'ok':True,'outcome':'done','summary':'plan'}))
    Path('observed.json').write_text(json.dumps({'timeout':kwargs['config'].timeout_s,'prompt':kwargs['user_prompt']}))
    return LoopResult(1,[],TokenUsage(),'',True)
with patch('dkd.agent.executor._client_for',return_value=SimpleNamespace()), patch('dkd.pipeline_adapter.run_loop',side_effect=loop):
    raise SystemExit(main())
'''
    result=subprocess.run([sys.executable,'-c',script],input=json.dumps(payload),text=True,
        capture_output=True,cwd=tmp_path,env={**os.environ,'TEST_COMMAND':command,'PYTHONPATH':os.pathsep.join([str(Path(dkify.__file__).resolve().parents[1]),str(SRC)])},timeout=30)
    assert result.returncode==0,result.stderr
    report=json.loads(result_path.read_text())
    assert report['command']==command
    observed=json.loads((tmp_path/'observed.json').read_text())
    assert observed['timeout']==17
    assert 'Make a plan' in observed['prompt']
    assert json.loads(result.stdout)['turns']==1


def test_direct_runtime_rejects_foreign_python_abi(tmp_path, monkeypatch):
    direct_project(tmp_path)
    venv=central_runtime(tmp_path, monkeypatch)
    (venv/'pyvenv.cfg').write_text('version = 2.7.18\n')
    spec=InvocationSpec(command='dk-plan',body='plan',run_id='child',result_path=tmp_path/'result.json',
                        cwd=tmp_path,model='flash')
    with pytest.raises(UnsupportedInvocation,match='ABI|Python|python|version'):
        DirectIntegration().headless_invoke(spec)


def test_native_and_api_budget_metadata_describe_actual_enforcement(tmp_path,monkeypatch):
    from dkify.runtime import invoke
    class Fake:
        def headless_invoke(self,spec):
            return ArgvSpec(['fake'],cwd=tmp_path)
    monkeypatch.setattr(invoke,'integration_for',lambda agent:Fake())
    monkeypatch.setattr('dkify.routing.project_decision',lambda *a,**k:None)
    for agent, enforcement in [('dkd','metered-reservations'),('claude','advisory')]:
        spec,_,run=invoke.build(agent,'dk-plan',project_root=tmp_path,body='plan',
                               parent_run_id='root-budget',budget_usd=3)
        assert run.result['budget']=={'scope':'root-budget','limit_usd':3,'enforcement':enforcement}
        assert spec.budget_scope=='root-budget'


def test_parent_observes_budget_halt_from_real_direct_child(tmp_path,monkeypatch):
    from dkify.runtime.invoke import run_headless
    direct_project(tmp_path)
    central_runtime(tmp_path, monkeypatch)
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test-value')
    monkeypatch.setenv('NVIDIA_API_KEY','offline-test-value')
    monkeypatch.setenv('OPENAI_API_KEY','offline-test-value')
    # Repository module names must not shadow the pinned engine in the child.
    (tmp_path/'dkify.py').write_text('raise RuntimeError("wrong engine")')
    # No price table: the capped metered call must refuse before contacting a provider.
    completed=run_headless('dkd','dk-plan',project_root=tmp_path,body='Prepare a plan',
                           model='flash',budget_usd=1,timeout_s=20,finalize_export=False)
    assert completed.run.outcome=='budget_halt',completed.stderr
    assert completed.result.outcome=='budget_halt'
    assert completed.run.result['budget']['enforcement']=='metered-reservations'


def test_budget_ancestry_uses_authoritative_store_without_archives(tmp_path,monkeypatch):
    from dkify.ledger import Ledger,Run
    from dkify.runtime import invoke
    ledger=Ledger(tmp_path)
    ledger.save(Run(run_id='grandparent',command='dk-auto'),export=False)
    ledger.save(Run(run_id='parent',command='dk-implement',parent_run_id='grandparent'),export=False)
    ledger.run_path('parent').unlink(missing_ok=True)
    ledger.run_path('grandparent').unlink(missing_ok=True)
    class Fake:
        def headless_invoke(self,spec):
            return ArgvSpec(['fake'],cwd=tmp_path)
    monkeypatch.setattr(invoke,'integration_for',lambda agent:Fake())
    monkeypatch.setattr('dkify.routing.project_decision',lambda *a,**k:None)
    spec,_,run=invoke.build('dkd','dk-plan',project_root=tmp_path,body='plan',
                           parent_run_id='parent',budget_usd=1)
    assert spec.budget_scope=='grandparent'
    assert run.result['budget']['scope']=='grandparent'


def test_direct_default_limit_is_inherited_into_parent_metadata(tmp_path,monkeypatch):
    import yaml
    from dkify.runtime import invoke
    direct_project(tmp_path)
    path=tmp_path/'.dk/distributor.yaml'
    config=yaml.safe_load(path.read_text())
    config['policy']['budget_usd_per_run']=2.5
    path.write_text(yaml.safe_dump(config))
    class Fake:
        def headless_invoke(self,spec):
            return ArgvSpec(['fake'],cwd=tmp_path)
    monkeypatch.setattr(invoke,'integration_for',lambda agent:Fake())
    monkeypatch.setattr('dkify.routing.project_decision',lambda *a,**k:None)
    spec,_,run=invoke.build('dkd','dk-plan',project_root=tmp_path,body='plan')
    assert spec.budget_usd==2.5
    assert run.budget_usd==2.5
    assert run.result['budget']['limit_usd']==2.5


@pytest.mark.parametrize('content', ['null', '[]', 'policy: []'])
def test_direct_rejects_malformed_budget_configuration(tmp_path, monkeypatch, content):
    from dkify.runtime import invoke
    direct_project(tmp_path)
    (tmp_path / '.dk/distributor.yaml').write_text(content)
    monkeypatch.setattr('dkify.routing.project_decision', lambda *a, **k: None)
    with pytest.raises(UnsupportedInvocation, match='must be mappings'):
        invoke.build('dkd', 'dk-plan', project_root=tmp_path, body='plan')


def test_a_missing_provider_sdk_names_itself(capsys):
    """An unbootstrapped runtime must not look like a provider failure.

    Reported bare, a missing import was indistinguishable from one: the parent
    recorded `model_error`, stderr said `ModuleNotFoundError` and nothing else, and
    identifying `openai` as the missing piece meant reconstructing the child's
    environment by hand. A module name is a package name — it carries none of what
    the redaction protects.
    """
    from dkify.runtime.direct import report_failure

    report_failure(ModuleNotFoundError(name="openai"))

    err = capsys.readouterr().err
    assert "openai" in err
    assert "bootstrap" in err, "it says what to DO, not just what broke"


def test_a_provider_error_is_still_redacted_to_its_type(capsys):
    """The protection the change above must not widen. [NOLOG]"""
    from dkify.runtime.direct import report_failure

    report_failure(RuntimeError("sk-live-abcdef provider rejected the request"))

    err = capsys.readouterr().err.strip()
    assert err == "RuntimeError", "type only — no message, no credential"
