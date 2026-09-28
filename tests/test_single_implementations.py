"""Shared standalone helpers and deliberate consumer contracts. [NOLOG]"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import ModuleType, SimpleNamespace

import pytest

from dkify.pipeline.retry_policy import packaged_dkd_module


def test_redaction_union_and_leaves(monkeypatch):
    from dkify.ledger import store
    values = ['sk_live_' + 'a' * 20, 'dk_' + 'b' * 28, 'abcdefgh+/==', 'ijklmnop+/==']
    text = f'{values[0]} {values[1]} Authorization: Basic {values[2]} Bearer {values[3]} redis://:password@host'
    for redact in (store.redact,):
        result = redact(text)
        assert all(value not in result for value in values)
        assert 'redis://:***@host' in result
    monkeypatch.setenv('SERVICE_TOKEN', 'long-secret-value')
    monkeypatch.setenv('OTHER_TOKEN', 'long-secret')
    monkeypatch.setenv('X_API_TOKEN', '1234567890')
    monkeypatch.setenv('SSH_KEY_PATH', '/tmp/private-key')
    obj = {'long-secret-value': ['long-secret-value long-secret', 1234567890, '/tmp/private-key']}
    assert store.redact_leaves(obj) == {'long-secret-value': ['REDACTED REDACTED', 1234567890, '/tmp/private-key']}


def test_atomic_aliases_and_adapters(monkeypatch, tmp_path):
    from dkify.ledger import store
    from dkify.mesh.backends import local
    from dkify.telemetry import outbox
    writer = packaged_dkd_module('fsutil').atomic_write
    assert store._atomic_write is writer
    calls = []
    monkeypatch.setattr(packaged_dkd_module('fsutil'), 'atomic_write',
                        lambda path, payload: calls.append((path, payload)))
    local._atomic_write(tmp_path / 'mesh', text='local')
    outbox._atomic_write(tmp_path / 'outbox', text='outbox')
    assert calls == [(tmp_path / 'mesh', 'local'), (tmp_path / 'outbox', 'outbox')]


@pytest.mark.parametrize('failure', ['write', 'file_fsync', 'replace', 'directory_fsync', None])
def test_atomic_durability_and_failure_cleanup(tmp_path, monkeypatch, failure):
    fs = packaged_dkd_module('fsutil')
    path = tmp_path / 'record'
    path.write_text('old')
    events = []
    original_fsync, original_replace = fs.os.fsync, fs.os.replace
    original_close = fs.os.close
    def fsync(fd):
        kind = 'directory_fsync' if events.count('file_fsync') else 'file_fsync'
        events.append(kind)
        if failure == kind:
            raise OSError(kind)
        original_fsync(fd)
    def replace(src, dst):
        events.append('replace')
        if failure == 'replace':
            raise OSError('replace')
        original_replace(src, dst)
    def close(fd):
        events.append('close')
        original_close(fd)
    monkeypatch.setattr(fs.os, 'fsync', fsync)
    monkeypatch.setattr(fs.os, 'replace', replace)
    monkeypatch.setattr(fs.os, 'close', close)
    # A text encoder failure exercises the actual temporary-file write, before fsync.
    payload = '\ud800' if failure == 'write' else 'new'
    if failure:
        with pytest.raises((OSError, UnicodeEncodeError)):
            fs.atomic_write(path, payload)
    else:
        fs.atomic_write(path, payload)
    assert path.read_text() == ('new' if failure in (None, 'directory_fsync') else 'old')
    assert list(tmp_path.iterdir()) == [path]
    if failure in (None, 'directory_fsync'):
        assert events == ['file_fsync', 'replace', 'directory_fsync', 'close']


def test_deprecated_rollback_never_mutates(tmp_path, monkeypatch):
    from dkify.pipeline import gitops
    calls = []
    monkeypatch.setattr(gitops, '_git', lambda *a, **kw: calls.append((a, kw)))
    assert gitops.rollback_to(tmp_path, None) is None
    with pytest.raises(RuntimeError, match='[Uu]nscoped'):
        gitops.rollback_to(tmp_path, 'a' * 40)
    assert calls == []


def test_ids_preserve_both_formats():
    from dkify.ledger.schema import make_run_id
    ids = packaged_dkd_module('run_ids')
    when = datetime(2026, 9, 27, 12, 30, 1, tzinfo=UTC)
    first = make_run_id('dk/test command', when=when)
    assert first.startswith('2026-09-27T12-30-01Z-dk-test-command-000000')
    assert len(first.rsplit('-', 1)[1]) == 12
    assert first != make_run_id('dk/test command', when=when)
    legacy = ids.distributor_run_id('T/001', 'private-model', when=when)
    assert legacy.startswith('2026-09-27T12-30-01Z-T/001-')
    assert len(legacy.rsplit('-', 1)[1]) == 8
    assert legacy == ids.distributor_run_id('T/001', 'private-model', when=when)
    assert 'private-model' not in make_run_id('dk-run', 'private-model', when=when) + legacy


def test_dependency_policies():
    from dkify.pipeline.implement import unmet_dependencies
    needs = {'T3': ['T2', 'T404'], 'T2': ['T1'], 'T1': ['T3']}
    assert unmet_dependencies('T3', needs, lambda dep: 'missing') == [('T1', 'missing'), ('T2', 'missing'), ('T404', 'missing')]
    assert unmet_dependencies('T3', needs, lambda dep: None if dep == 'T2' else 'unknown') == [('T404', 'unknown')]
    dkd = packaged_dkd_module('tasks')
    tasks = [dkd.Task(task_id=t, feature='x', kind='code', phase_label='', parallelizable=False, description='', needs=n) for t, n in needs.items()]
    assert dkd.unmet_dependencies(tasks, 'T3', landed={'T2'}, latest={}) == []


def test_held_rows_adapt_phase_and_needs():
    from dkify.graph.fingerprint import parse_rows, held_back
    dkd = packaged_dkd_module('tasks')
    text = '## Phase 1 — First\n- [ ] ⏸ T10 held\n- [ ] ⛔ T2 held\n- [x] T4 [needs:T10] done\n- [ ] T3 [needs:T10,T2] waits\n## Phase 2 — Next\n- [ ] T20 later\n'
    rows = parse_rows(text)
    expected = {'T3': ['T2', 'T10'], 'T20': ['T2', 'T10']}
    assert held_back(rows) == expected
    tasks = [dkd.Task(task_id=r.task_id, feature='x', kind='code', phase_label=r.phase, parallelizable=False, description=r.rest, done=r.done, held=r.held, hold=r.status, needs=['T10', 'T2'] if r.task_id == 'T3' else []) for r in rows]
    assert dkd.held_back(tasks) == expected


@pytest.mark.parametrize('change', [{'extra': 1}, {'score': 3.0}, {'score': True}, {'nits': [2]}, {'approved': True, 'blockers': ['bad']}, {'score': 2, 'approved': True}])
def test_reviewer_contract_variants(change):
    from dkify.pipeline.reviewer import validate_verdict
    core = packaged_dkd_module('verdict')
    value = {'score': 3, 'approved': False, 'blockers': [], 'nits': [], **change}
    with pytest.raises(ValueError):
        validate_verdict(value)
    if 'extra' in change or type(change.get('score')) is float:
        assert core.validate_fields(value, strict=False)['score'] == 3
    else:
        with pytest.raises(ValueError):
            core.validate_fields(value, strict=False)


def test_loader_identity_provenance_and_public_namespace(monkeypatch):
    loader = importlib.import_module('dkify.dkd_loader')
    foreign = ModuleType('dkd')
    foreign.marker = 'foreign'
    monkeypatch.setitem(sys.modules, 'dkd', foreign)
    before_path = list(sys.path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        modules = list(pool.map(lambda _: loader.packaged_dkd_module('tasks'), range(16)))
    assert all(m is modules[0] for m in modules)
    assert modules[0].Task.__module__ == modules[0].__name__
    assert Path(modules[0].__file__).resolve() == loader.packaged_dkd_path('tasks').resolve()
    assert sys.modules['dkd'] is foreign
    assert sys.path == before_path


def test_loader_failure_cleanup_retry(tmp_path, monkeypatch):
    loader = importlib.import_module('dkify.dkd_loader')
    (tmp_path / '__init__.py').write_text('')
    (tmp_path / 'tasks.py').write_text('from . import lanes\nraise RuntimeError("deliberate")\n')
    (tmp_path / 'lanes.py').write_text('VALUE = 1\n')
    monkeypatch.setattr(loader, 'packaged_dkd_path', lambda stem: tmp_path / (stem + '.py'))
    before = set(sys.modules)
    with pytest.raises(RuntimeError, match='deliberate'):
        loader.packaged_dkd_module('tasks')
    assert not {name for name in set(sys.modules) - before if name.startswith('_dkify_packaged_dkd_')}
    (tmp_path / 'tasks.py').write_text('from dataclasses import dataclass\n@dataclass\nclass Task:\n    value: int\n')
    module = loader.packaged_dkd_module('tasks')
    assert module.Task(1).value == 1


def test_head_sha_keeps_git_seam(monkeypatch, tmp_path):
    from dkify.pipeline import gitops
    calls = []
    def git(root, *args, **kwargs):
        calls.append((root, args, kwargs))
        return SimpleNamespace(returncode=1, stdout='no head')
    monkeypatch.setattr(gitops, '_git', git)
    assert gitops.head_sha(tmp_path) is None
    assert calls == [(tmp_path, ('rev-parse', 'HEAD'), {'check': False})]
    monkeypatch.setattr(gitops, '_git', lambda *a, **kw: (_ for _ in ()).throw(OSError('git missing')))
    with pytest.raises(OSError, match='git missing'):
        gitops.head_sha(tmp_path)


def test_shared_helpers_standalone_without_dkify(tmp_path):
    source = Path(__file__).resolve().parents[1] / 'templates/scaffold-distributor/src'
    code = '''
import sys
sys.path.insert(0, sys.argv[1])
import importlib.util
assert importlib.util.find_spec('dkify') is None
from dkd.redaction import redact
from dkd.fsutil import atomic_write
from dkd.run_ids import engine_run_id, distributor_run_id
from dkd.verdict import validate_fields
from dkd.git_primitives import head_from_result, refuse_unscoped_rollback
from dkd.tasks import Task
assert redact('Bearer abcdefgh+/==') == 'Bearer REDACTED'
assert engine_run_id('run') != engine_run_id('run')
assert validate_fields(dict(score=3.0, approved=False, blockers=[], nits=[]), strict=False)['score'] == 3
from pathlib import Path
atomic_write(Path(sys.argv[2]), 'complete')
'''
    proc = subprocess.run([sys.executable, '-I', '-S', '-c', code, str(source), str(tmp_path / 'record')], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / 'record').read_text() == 'complete'


def test_loader_cold_concurrent_dataclass_and_missing_dependency(tmp_path, monkeypatch):
    loader = importlib.import_module('dkify.dkd_loader')
    (tmp_path / '__init__.py').write_text('')
    (tmp_path / 'tasks.py').write_text('from dataclasses import dataclass\nimport time\ntime.sleep(0.03)\n@dataclass\nclass Task:\n    value: int\n')
    monkeypatch.setattr(loader, 'packaged_dkd_path', lambda stem: tmp_path / (stem + '.py'))
    with ThreadPoolExecutor(max_workers=8) as pool:
        loaded = list(pool.map(lambda _: loader.packaged_dkd_module('tasks'), range(8)))
    assert all(module is loaded[0] for module in loaded)
    assert loaded[0].Task(3).value == 3
    (tmp_path / 'lanes.py').write_text('import deliberately_absent_task17_dependency\n')
    with pytest.raises(ModuleNotFoundError) as error:
        loader.packaged_dkd_module('lanes')
    assert error.value.name == 'deliberately_absent_task17_dependency'
    assert loaded[0] is loader.packaged_dkd_module('tasks')
    assert not hasattr(sys.modules[loaded[0].__package__], 'lanes')


def test_public_dkd_adapters_standalone(tmp_path):
    """Only source + stdlib + PyYAML are importable, no provider SDK or dkify."""
    import yaml
    source = Path(__file__).resolve().parents[1] / 'templates/scaffold-distributor/src'
    code = '''
import sys
sys.path[:0] = sys.argv[1:3]
import importlib.util
assert importlib.util.find_spec('dkify') is None
from dkd.telemetry import recorder, schema
from dkd import redaction, fsutil
assert recorder._atomic_write is fsutil.atomic_write
assert recorder.redact is redaction.redact
from dkd.verify.reviewer import validate_verdict, ReviewerContractError
from dkd.telemetry.schema import ReviewerVerdict
v = dict(score=3.0, approved=True, blockers=[], nits=[], extra='allowed')
result = validate_verdict(v, 'alias', 'raw')
assert isinstance(result, ReviewerVerdict) and type(result.score) is int
assert result.model == 'alias' and result.raw_response_id == 'raw'
for bad in [dict(v, score=True), dict(v, score=2), dict(v, blockers=['bad']), dict(v, nits=[1]), {}]:
    try: validate_verdict(bad, 'alias', 'raw')
    except ReviewerContractError: pass
    else: raise AssertionError(bad)
from dkd.git import rollback
from pathlib import Path
root = Path(sys.argv[3])
for location in [root, root / 'unborn']:
    try: rollback.head_sha(location)
    except RuntimeError: pass
    else: raise AssertionError('missing HEAD accepted')
assert len(rollback.head_sha(root / 'committed')) == 40
rollback._run = lambda *a, **kw: (_ for _ in ()).throw(AssertionError('mutated'))
try: rollback.rollback_to('a' * 40, root)
except RuntimeError: pass
else: raise AssertionError('unsafe rollback accepted')
'''
    for name in ('unborn', 'committed'):
        repo = tmp_path / name
        repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    subprocess.run(['git', '-C', str(tmp_path / 'committed'), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', 'commit', '--allow-empty', '-qm', 'fixture'], check=True)
    # Copy only yaml, not the environment's site-packages or editable dkify hook.
    import shutil
    yaml_root = tmp_path / 'dependencies'
    shutil.copytree(Path(yaml.__file__).parent, yaml_root / 'yaml')
    proc = subprocess.run([sys.executable, '-I', '-S', '-c', code, str(source), str(yaml_root), str(tmp_path)], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    from dkify.pipeline.gitops import head_sha
    assert head_sha(tmp_path) is None
    assert head_sha(tmp_path / 'unborn') is None
    assert len(head_sha(tmp_path / 'committed')) == 40


def test_phase_waves_are_not_graph_waves():
    tasks = packaged_dkd_module('tasks')
    scheduler = packaged_dkd_module('agent.scheduler')
    rows = [tasks.Task(task_id=f'T{i}', feature='x', kind='code', phase_label=phase,
                       parallelizable=parallel, description='')
            for i, (phase, parallel) in enumerate([('a', True), ('a', True), ('a', False), ('a', True), ('b', True)])]
    assert [[t.task_id for t in wave.tasks] for wave in scheduler.plan_waves(rows, max_parallel=2)] == [['T0', 'T1'], ['T2'], ['T3'], ['T4']]
    with pytest.raises(ValueError):
        scheduler.plan_waves(rows, max_parallel=0)


def test_warning_console_adapters_keep_spacing_and_filters(monkeypatch):
    from dkify import implement_cli
    calls = []
    monkeypatch.setattr(implement_cli, 'console', SimpleNamespace(print=lambda *a, **kw: calls.append((a, kw))))
    implement_cli._print_untouched_declared([('T1', []), ('T2', ['[red]file.py'])])
    assert len(calls) == 1
    assert calls[0][0][0].startswith('  [yellow]warning:')
    assert '\\[red]' in calls[0][0][0]
    assert calls[0][1] == {'soft_wrap': True, 'highlight': False}
    # dkd CLI has UI dependencies and belongs only in this UI test, never the loader.
    source = Path(__file__).resolve().parents[1] / 'templates/scaffold-distributor/src'
    monkeypatch.syspath_prepend(str(source))
    from dkd import cli
    calls.clear()
    monkeypatch.setattr(cli, 'console', SimpleNamespace(print=lambda *a, **kw: calls.append((a, kw))))
    run = SimpleNamespace(task_id='T2', untouched_declared=['[red]file.py'])
    cli._print_untouched_declared(SimpleNamespace(outcome='failed', run=run))
    assert not calls
    cli._print_untouched_declared(SimpleNamespace(outcome='done', run=run))
    assert len(calls) == 1 and calls[0][0][0].startswith('    [yellow]warning:')
    assert '\\[red]' in calls[0][0][0]
    assert calls[0][1] == {'soft_wrap': True, 'highlight': False}


def test_atomic_writer_keyword_contracts(tmp_path):
    from dkify.ledger import store
    from dkify.mesh.backends import local
    from dkify.telemetry import outbox
    store._atomic_write(tmp_path / 'ledger', payload='ledger')
    local._atomic_write(tmp_path / 'mesh', text='mesh')
    outbox._atomic_write(tmp_path / 'outbox', text='outbox')
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == {'ledger': 'ledger', 'mesh': 'mesh', 'outbox': 'outbox'}


def test_template_locator_preserves_override_editable_and_wheel(tmp_path, monkeypatch):
    from dkify import template_paths
    from dkify.scaffold.init import _find_templates_dir
    assert _find_templates_dir is template_paths.find_templates_dir
    override = tmp_path / 'override'
    override.mkdir()
    monkeypatch.setenv('DK_TEMPLATES_DIR', str(override))
    assert _find_templates_dir() == override
    monkeypatch.delenv('DK_TEMPLATES_DIR')
    # Editable: the module sits inside this checkout, so the repo tree wins. Simulated, because
    # under a non-editable wheel the real module lives in site-packages.
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.setattr(template_paths, '__file__', str(repo / 'src' / 'dkify' / 'template_paths.py'))
    assert _find_templates_dir() == repo / 'templates'
    installed = tmp_path / 'installed' / 'dkify'
    packaged = installed / 'templates'
    packaged.mkdir(parents=True)
    monkeypatch.setattr(template_paths, '__file__', str(installed / 'template_paths.py'))
    monkeypatch.setattr(template_paths.resources, 'files', lambda package: installed)
    assert _find_templates_dir() == packaged
    packaged.rmdir()
    with pytest.raises(FileNotFoundError, match='DK_TEMPLATES_DIR'):
        _find_templates_dir()


def test_held_dependency_cycle_is_safe_and_preserves_both_rows():
    from dkify.graph.fingerprint import parse_rows, held_back
    tasks = packaged_dkd_module('tasks')
    text = '- [ ] ⏸ T1 held\n- [ ] T2 [needs:T3,T1] waits\n- [ ] T3 [needs:T2,T1] waits\n'
    expected = {'T2': ['T1'], 'T3': ['T1']}
    assert held_back(parse_rows(text)) == expected
    assert tasks.held_back(tasks.parse_tasks_md(text, feature='x')) == expected


@pytest.mark.parametrize('secret_kind', ['shape', 'environment'])
def test_reviewer_diagnostics_redact_the_entire_exception_chain(monkeypatch, secret_kind):
    """[NOLOG] Translating validation errors must not retain a raw secret cause."""
    import traceback
    source = Path(__file__).resolve().parents[1] / 'templates/scaffold-distributor/src'
    monkeypatch.syspath_prepend(str(source))
    from dkd.verify.reviewer import ReviewerContractError, validate_verdict
    from dkify.pipeline.reviewer import validate_verdict as engine_validate
    token = 'sk-' + 'synthetic' * 4 if secret_kind == 'shape' else 'synthetic-review-diagnostic-value'
    if secret_kind == 'environment':
        monkeypatch.setenv('TASK17_REVIEW_TOKEN', token)
    value = {'score': token, 'approved': False, 'blockers': [], 'nits': []}
    validators = [
        (lambda: validate_verdict(value, 'alias', 'raw'), ReviewerContractError),
        (lambda: packaged_dkd_module('verdict').validate_fields(value, strict=False), ValueError),
        (lambda: engine_validate(value), ValueError),
    ]
    for validate, exception_type in validators:
        with pytest.raises(exception_type) as captured:
            validate()
        error = captured.value
        assert token not in str(error)
        assert token not in ''.join(traceback.format_exception(error))
        pending, seen = [error], set()
        while pending:
            current = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            assert token not in str(current)
            pending.extend(item for item in (current.__cause__, current.__context__) if item is not None)
