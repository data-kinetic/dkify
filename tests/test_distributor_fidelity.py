"""Real dispatcher boundaries: decisions, reservations, preview and lifecycle. [NOLOG]"""
import json
import sqlite3
import sys
from dataclasses import replace
from datetime import date, datetime, UTC
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SRC = Path(__file__).resolve().parents[1] / 'templates/scaffold-distributor/src'
sys.path.insert(0, str(SRC))

# `dkd.providers.{nvidia,openai,openrouter}` all import `openai` at module scope, and
# `dkd.agent.executor` imports them, so without the package this module is unimportable.
# CI gets it from `pip install -e "templates/scaffold-distributor[dev]"`; a developer who
# ran only `pip install -e ".[dev]"` does not. Skip rather than fail — the same trade
# pyproject.toml already documents for SQLAlchemy. See issue #168.
pytest.importorskip(
    "openai",
    reason='requires `pip install -e "templates/scaffold-distributor[dev]"`',
)
from dkd.budget import Budget
from dkd.agent.loop import LoopHalt
from dkd.config import DistributorConfig
from dkd.tasks import parse_tasks_md
from dkd.telemetry.report import PriceRow
from dkd.registry import ModelAlias
from dkd.router import resolve, _ScoreLikeFixture


def config():
    return DistributorConfig.load(SRC.parents[1] / 'scaffold/distributor.yaml')


def test_recommendation_is_adaptive_but_pin_is_not():
    cfg = config()
    cfg = replace(cfg, routing=replace(cfg.routing, mode='hybrid', cold_start_min_runs=1))
    alias = cfg.routes.default
    other = next(a for a in cfg.registry.aliases() if a != alias)
    score = {(other,'code'): _ScoreLikeFixture(other,'code',20,1.0,0.01)}
    task = parse_tasks_md(f'- [ ] T001 [model-auto:{alias}] Implement helper', feature='x')[0]
    assert task.model_marker is None
    assert resolve(task, cfg, score_table=score).alias == other
    assert resolve(replace(task, model_marker=alias), cfg, score_table=score).alias == alias


def test_budget_reservations_block_concurrent_overspend_and_keep_unknown_usage():
    budget = Budget(1.0, {'x': PriceRow(1,1,1,date.today())})
    reservation = budget.reserve('x', 400_000, 200_000)
    with pytest.raises(LoopHalt):
        budget.reserve('x', 400_000, 200_000)
    budget.settle(reservation,'x',None)
    assert budget.spent == pytest.approx(.6)
    with pytest.raises(LoopHalt):
        budget.reserve('missing',1,1)


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -1])
def test_budget_rejects_invalid_cap(value):
    with pytest.raises(ValueError):
        Budget(value)


def test_stream_usage_settles_and_context_refuses_before_provider():
    calls=[]
    def create(**kwargs):
        calls.append(kwargs)
        return iter([SimpleNamespace(usage=SimpleNamespace(prompt_tokens=10,completion_tokens=20))])
    model=ModelAlias('x','p','model',False,100_000,('family:x',))
    budget=Budget(1, {'x':PriceRow(1,1,1,date.today())})
    client=budget.client(SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),model)
    list(client.chat.completions.create(messages=[{'role':'user','content':'hi'}],stream=True,max_tokens=30))
    assert budget.spent == pytest.approx(.00003)
    assert budget.reserved == 0
    assert calls[0]['stream_options']['include_usage'] is True
    with pytest.raises(LoopHalt):
        # ctx is 100k TOKENS: 400k ASCII chars is ~133k estimated tokens, over the window.
        client.chat.completions.create(messages=[{'role':'user','content':'x'*400_000}],max_tokens=30)
    assert len(calls)==1


def test_sqlite_preserves_kind_and_window_and_ignores_catalog(tmp_path):
    from dkd.score import build_table
    (tmp_path/'.dk').mkdir()
    with sqlite3.connect(tmp_path/'.dk/dkify.sqlite') as con:
        con.execute('CREATE TABLE model_scores (alias TEXT, kind TEXT, outcome TEXT, latency_s REAL, cost_usd REAL, reviewed_at TEXT)')
        con.executemany('INSERT INTO model_scores VALUES (?,?,?,?,?,?)', [
            ('x','docs','pass',1,.1,'2026-09-10T00:00:00Z'),
            ('x','code','fail',1,.1,'2026-01-01T00:00:00Z'),
            ('x','docs','unrunnable',0,None,'2026-09-11T00:00:00Z')])
    rows=build_table(tmp_path/'.dk/telemetry/runs',tmp_path/'.dk/specs',since=datetime(2026,9,1,tzinfo=UTC))
    assert list(rows)==[('x','docs')]
    assert rows[('x','docs')].n==1
    assert rows[('x','docs')].pass_rate==1


def test_plan_first_dry_run_never_calls_planner_or_writes(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    import dkd.cli as cli
    import dkd.planner as planner
    cfg=config()
    path=tmp_path/'tasks.md'
    path.write_text('- [ ] T001 Implement helper')
    monkeypatch.setattr(cli,'_repo_root',lambda:tmp_path)
    monkeypatch.setattr(cli,'_load_config_and_env',lambda root:cfg)
    monkeypatch.setattr(cli,'working_tree_clean',lambda root:True)
    monkeypatch.setattr(cli,'_find_tasks_file',lambda root,feature:(path,'x'))
    monkeypatch.setattr(planner,'plan_first',lambda *a,**kw:pytest.fail('planner called'))
    before=path.read_bytes()
    result=CliRunner().invoke(cli.app,['run','T001','--plan-first','--dry-run'])
    assert result.exit_code==0, result.output
    assert path.read_bytes()==before
    assert list(tmp_path.iterdir())==[path]


#: The passing gate writes an explicit `cfile` rather than relying on the default
#: `__pycache__` location. macOS ships its system python3 with
#: `sys.pycache_prefix = ~/Library/Caches/com.apple.python`, so the default redirects
#: bytecode out of the tree entirely and the "gate ran before the reviewer" assertion
#: below was false on every macOS host. An explicit cfile is deterministic on any
#: platform and under any interpreter. See issue #168.
_COMPILE_GATE = (
    "python3 -c \"import py_compile; "
    "py_compile.compile('src/helper.py', cfile='src/helper.pyc', doraise=True)\""
)


@pytest.mark.parametrize("reported,gate_cmd,expected", [("done",_COMPILE_GATE,"done"), ("done","false","gate_failed"), ("blocked","false","deferred"), ("no_result","false","failed")])
def test_real_provider_adapter_uses_shared_gates_review_and_commit(tmp_path, monkeypatch, reported, gate_cmd, expected):
    """Exercise provider adapter with fake generation and actual lifecycle/git/gates."""
    import subprocess
    import re
    from dkd.agent.executor import execute_task
    from dkify.pipeline.refinement import certify_refinement
    from dkify.ledger import Ledger
    from dkd.agent.loop import LoopResult
    from dkd.telemetry.schema import TokenUsage
    import dkd.pipeline_adapter as adapter

    def git(*args):
        result=subprocess.run(['git',*args],cwd=tmp_path,capture_output=True,text=True)
        assert result.returncode==0,result.stderr
        return result.stdout
    git('init','-b','main');git('config','user.name','Test');git('config','user.email','test@example.com')
    d=tmp_path/'.dk/specs/001-x';d.mkdir(parents=True)
    (tmp_path/'.gitignore').write_text('.dk/runs/\n.dk/telemetry/\n.dk/dkify.sqlite*\n')
    (tmp_path/'.dk/config.yaml').write_text('name: test\nai: []\n')
    (d/'spec.md').write_text('# Spec\n## Clarifications\nAccepted helper.\n')
    (d/'plan.md').write_text('# Plan\nImplement helper.\n')
    (d/'tasks.md').write_text('- [ ] T001 Implement `src/helper.py`\n')
    # The gate lives where every other runner reads it: `.dk/gates.yaml`, not distributor.yaml.
    (tmp_path/'.dk/gates.yaml').write_text(yaml.safe_dump({'gates':[{'name':'syntax','command':gate_cmd,'must_exit':0,'timeout_s':30}]}))
    certify_refinement(tmp_path,'001-x',adopted=True)
    git('add','-A');git('commit','-qm','base')
    cfg=config()
    (tmp_path/'personal-note.txt').write_text('private unrelated content')
    calls=[]
    monkeypatch.setattr('dkd.agent.executor._client_for',lambda *a:SimpleNamespace())
    def loop(**kwargs):
        calls.append('worker')
        root=kwargs['tool_ctx'].repo_root
        (root/'src').mkdir(exist_ok=True)
        (root/'src/helper.py').write_text('def answer():\n    return 42\n')
        path=Path(re.search(r'write (.+?/result.json) as JSON',kwargs['user_prompt'])[1])
        if reported != 'no_result':
            path.write_text(json.dumps({'schema':'dk.result.v1','ok':reported == 'done','outcome':reported,'summary':'helper implemented','blockers':['external approval required'] if reported == 'blocked' else []}))
        return LoopResult(1,[],TokenUsage(),'',True)
    def reviewer(*args,**kwargs):
        from dkd.telemetry.schema import ReviewerVerdict
        calls.append('review')
        assert 'return 42' in kwargs['prompt']
        assert 'private unrelated content' not in kwargs['prompt']
        assert (tmp_path/'src/helper.pyc').is_file()  # gate ran before reviewer
        return ReviewerVerdict(model='review',score=5,approved=True,blockers=[],nits=[])
    monkeypatch.setattr(adapter,'run_loop',loop)
    monkeypatch.setattr(adapter,'review',reviewer)
    task=parse_tasks_md((d/'tasks.md').read_text(),feature='001-x')[0]
    result=execute_task(task=task,config=cfg,repo_root=tmp_path,runs_dir=tmp_path/'.dk/telemetry/runs',feature='001-x')
    assert result.outcome==expected
    assert (tmp_path/'personal-note.txt').read_text()=='private unrelated content'
    assert '?? personal-note.txt' in git('status','--porcelain')
    if expected == 'done':
        assert calls==['worker','review']
        assert result.commit_sha
        assert '- [x] T001' in (d/'tasks.md').read_text()
        assert Ledger(tmp_path).load(result.run_id)['gates'][0]['exit_code']==0
    else:
        assert calls==['worker']
        assert '- [ ] T001' in (d/'tasks.md').read_text()
        assert (tmp_path/'src/helper.py').exists() == (expected == 'deferred')


def test_sidecar_preserves_certified_bytes_and_ignores_stale_recommendations(tmp_path):
    from dkd.allocator import allocate_feature
    from dkd.tasks import load_tasks_md
    path=tmp_path/'tasks.md'
    original='- [ ] T001 Implement a helper in `src/helper.py`\n'
    path.write_text(original)
    allocate_feature(path, config(), feature='x')
    assert path.read_text()==original
    assert load_tasks_md(path,feature='x')[0].model_recommendation
    path.write_text(original.replace('helper','different'))
    assert load_tasks_md(path,feature='x')[0].model_recommendation is None


def test_process_budget_reservations_survive_process_exit(tmp_path):
    import subprocess
    state=tmp_path/'budget.json'
    script='''
import sys
from datetime import date
from dkd.budget import Budget
from dkd.telemetry.report import PriceRow
from dkd.agent.loop import LoopHalt
b=Budget(1.0, {'x':PriceRow(1,1,1,date.today())}, state_path=sys.argv[1])
try:
    b.reserve('x',400000,200000)
except LoopHalt:
    sys.exit(3)
'''
    import os
    env={**os.environ,'PYTHONPATH':str(SRC)}
    children=[subprocess.Popen([sys.executable,'-c',script,str(state)],env=env) for _ in range(2)]
    assert sorted(c.wait(timeout=15) for c in children)==[0,3]
    saved=json.loads(state.read_text())
    assert saved['reserved']==pytest.approx(.6)
    with pytest.raises(LoopHalt):
        Budget(100,{'x':PriceRow(1,1,1,date.today())},state_path=state).reserve('x',400000,200000)


def _gated_task_project(tmp_path, monkeypatch, gates_yaml):
    """A certified one-task feature whose `.dk/gates.yaml` is `gates_yaml`, with the model and
    the reviewer stubbed. Returns the parsed task. [NOLOG]"""
    import subprocess
    import re
    from dkify.pipeline.refinement import certify_refinement
    from dkd.agent.loop import LoopResult
    from dkd.telemetry.schema import ReviewerVerdict, TokenUsage
    import dkd.pipeline_adapter as adapter

    def git(*args):
        result = subprocess.run(['git', *args], cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    git('init', '-b', 'main'); git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.com')
    d = tmp_path / '.dk/specs/001-x'; d.mkdir(parents=True)
    (tmp_path / '.gitignore').write_text('.dk/runs/\n.dk/telemetry/\n.dk/dkify.sqlite*\n')
    (tmp_path / '.dk/config.yaml').write_text('name: test\nai: []\n')
    (tmp_path / '.dk/gates.yaml').write_text(yaml.safe_dump(gates_yaml))
    (d / 'spec.md').write_text('# Spec\n## Clarifications\nAccepted helper.\n')
    (d / 'plan.md').write_text('# Plan\nImplement helper.\n')
    (d / 'tasks.md').write_text('- [ ] T001 Implement `src/helper.py`\n')
    certify_refinement(tmp_path, '001-x', adopted=True)
    git('add', '-A'); git('commit', '-qm', 'base')
    monkeypatch.setattr('dkd.agent.executor._client_for', lambda *a: SimpleNamespace())

    def loop(**kwargs):
        root = kwargs['tool_ctx'].repo_root
        (root / 'src').mkdir(exist_ok=True)
        (root / 'src/helper.py').write_text('def answer():\n    return 42\n')
        path = Path(re.search(r'write (.+?/result.json) as JSON', kwargs['user_prompt'])[1])
        path.write_text(json.dumps({'schema': 'dk.result.v1', 'ok': True, 'outcome': 'done', 'summary': 'helper', 'blockers': []}))
        return LoopResult(1, [], TokenUsage(), '', True)

    monkeypatch.setattr(adapter, 'run_loop', loop)
    monkeypatch.setattr(adapter, 'review', lambda *a, **k: ReviewerVerdict(model='review', score=5, approved=True, blockers=[], nits=[]))
    return parse_tasks_md((d / 'tasks.md').read_text(), feature='001-x')[0]


def _config_with_legacy_gates(command):
    """The shipped distributor.yaml plus a pre-PR-4 `gates:` block, as an old project has."""
    raw = yaml.safe_load((SRC.parents[1] / 'scaffold/distributor.yaml').read_text())
    raw['gates'] = [{'name': 'legacy', 'command': command, 'must_exit': 0, 'timeout_s': 30}]
    return DistributorConfig.from_dict(raw)


_CONTEXT_GATE = (
    'test "$DK_TASK_ID" = T001 && test "$DK_FEATURE" = 001-x '
    '&& test -n "$DK_PRE_SHA" && test -n "$DK_RUN_ID"'
)


@pytest.mark.parametrize('gate,legacy,expected', [
    # gates.yaml runs, with the task context #264 gives every gate; the legacy `false` does not.
    ({'name': 'ctx', 'command': _CONTEXT_GATE}, 'false', 'done'),
    # gates.yaml's policy keys are enforced; the legacy `true` would have waved it through.
    ({'name': 'quiet', 'command': 'echo boom', 'forbid_output': ['boom']}, 'true', 'gate_failed'),
    ({'name': 'count', 'command': "echo '0 passed'", 'min_tests': 1}, 'true', 'gate_failed'),
    ({'name': 'skips', 'command': "echo '3 passed, 1 skipped'", 'max_skips': 0}, 'true', 'gate_failed'),
])
def test_dkd_gates_come_from_gates_yaml_with_the_engine_semantics(tmp_path, monkeypatch, gate, legacy, expected):
    """One gate definition. dkd used to run distributor.yaml's bare `gates:` list — no policy
    keys, no changed-file scoping — while every other runner read `.dk/gates.yaml`."""
    from dkd.agent.executor import execute_task
    from dkify.ledger import Ledger

    task = _gated_task_project(tmp_path, monkeypatch, {'gates': [gate]})
    result = execute_task(task=task, config=_config_with_legacy_gates(legacy), repo_root=tmp_path,
                          runs_dir=tmp_path / '.dk/telemetry/runs', feature='001-x')

    assert result.outcome == expected
    assert [g['name'] for g in Ledger(tmp_path).load(result.run_id)['gates']] == [gate['name']]


def test_dkd_with_no_gates_yaml_gates_run_nothing_rather_than_the_legacy_list(tmp_path, monkeypatch):
    """An empty gates.yaml is a legitimate, reported state; it must not fall back to distributor.yaml."""
    from dkd.agent.executor import execute_task
    from dkify.ledger import Ledger

    task = _gated_task_project(tmp_path, monkeypatch, {'gates': []})
    result = execute_task(task=task, config=_config_with_legacy_gates('false'), repo_root=tmp_path,
                          runs_dir=tmp_path / '.dk/telemetry/runs', feature='001-x')

    assert result.outcome == 'done'
    assert Ledger(tmp_path).load(result.run_id)['gates'] == []
