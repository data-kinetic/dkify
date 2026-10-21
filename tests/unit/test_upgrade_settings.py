"""Layered settings remain byte-preserved while target compatibility is fully reviewed."""
import json
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import config, paths, upgrade as u
from test_upgrade_inventory import snapshot
from test_upgrade_migrations import plan_for


@pytest.fixture
def repo(project):
    git(project, 'add', '.')
    git(project, 'commit', '-m', 'fixture')
    return project


def machine_plan(repo, monkeypatch):
    fixture = plan_for(repo)
    row = fixture['projects'][0]
    monkeypatch.setattr(u, 'machine_actions', lambda *args: [a for a in fixture['actions'] if a['scope'] == 'machine'])
    row['findings'] = []
    monkeypatch.setattr(u, 'inventory', lambda: [json.loads(json.dumps(row))])
    monkeypatch.setattr(u, 'target_preview', lambda target, root, previous=None, proven=None:
                        u.preview_v1({'root': str(root) if root else None, 'previous': previous}))
    target = u.receipt()
    target['source'].update(commit='a' * 40, repository=u.UPSTREAM)
    return u.build_plan(u.receipt(), target, [str(repo)] if row['format'] == 'modern-toml' else [])


def settings_action(plan):
    return next(a for a in plan['actions'] if a['migration_id'] == 'settings.review.v1')


def test_all_explicit_layers_are_classified_without_rewriting_or_leaking(repo, env, monkeypatch):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_bytes(b'# private machine\r\nagents=["claude"] # retain\r\n[nudge]\r\nopenrouter_model="my-secret-model"\r\n')
    ops = config.ops_dir(repo)
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('agents=["omp"]\n')
    (ops / 'locks.json').write_text('["agents"]')
    (repo / '.dk/config.local.toml').write_bytes(b'# keep multiline\r\nagents=[\r\n "codex",\r\n]\r\n[nudge]\r\nopenrouter_model="""user\r\nmodel"""\r\n')
    before = snapshot(env)
    review = config.review(repo)
    rows = [r for r in review['settings'] if r['key'] == 'agents']
    assert len(rows) == 1 and rows[0]['layer'] == 'server' and rows[0]['classification'] == 'locked'
    layers = [r for r in review['layer_settings'] if r['key'] == 'agents']
    assert {r['layer'] for r in layers} == {'machine', 'server', 'project', 'local'}
    assert all(r['classification'] == 'locked' and not r['explicit_change'] for r in layers)
    assert all(r['new_effective_json'] == '["omp"]' for r in layers)
    plan = machine_plan(repo, monkeypatch)
    payload = json.loads(settings_action(plan)['reason'])
    assert payload['project_layers'][str(repo)] == review['layer_settings']
    assert payload['layer_settings'] == config.review(None)['layer_settings']
    assert payload['project_choices'][str(repo)]['agents'] == list(config.CHOICES['agents'])
    assert 'my-secret-model' not in json.dumps(plan)
    assert snapshot(env) == before
    u.validate_plan(plan)
    digest = plan['action_digest']
    payload['project_layers'][str(repo)][0]['classification'] = 'unknown-review'
    settings_action(plan)['reason'] = u._json(payload)
    assert u.action_digest(plan) != digest


def test_hidden_invalid_agent_choice_is_manual_and_redacted(repo):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text('agents=["secret-hidden-provider"]\n')
    (repo / '.dk/config.local.toml').write_text('agents=["claude"]\n')
    before = snapshot(repo)
    review = config.review(repo)
    assert review['values']['agents']['json'] == '["claude"]'
    assert review['invalid'] == ['agents']
    hidden = next(r for r in review['layer_settings'] if r['key'] == 'agents' and r['layer'] == 'machine')
    assert hidden['redacted']
    result = u.preview_v1({'root': str(repo)})
    assert any(f['code'] == 'doctor.config-invalid' and f['key'] == 'agents' for f in result['findings'])
    assert not result['actions'] and 'secret-hidden-provider' not in json.dumps(result)
    assert snapshot(repo) == before


def test_inherited_default_and_retired_explicit_setting_are_not_materialized(repo, env, monkeypatch):
    (repo / '.dk/config.local.toml').write_text('[nudge]\nopenrouter_model="keep-private-model"\n')
    old = config.review(repo)
    defaults = env / 'target-defaults.toml'
    defaults.write_text(config.DEFAULTS.read_text().replace('preset = "auto"', 'preset = "none"'))
    # Remove the actual default independently of its current shipped spelling.
    defaults.write_text(config.edit_text(defaults.read_text(), 'nudge.openrouter_model', None))
    monkeypatch.setattr(config, 'DEFAULTS', defaults)
    before = snapshot(repo)
    review = config.review(repo, old['values'])
    rows = {r['key']: r for r in review['settings']}
    assert rows['gates.preset']['classification'] == 'inherited-change'
    assert rows['nudge.openrouter_model']['classification'] == 'deprecated-review'
    assert rows['nudge.openrouter_model']['redacted'] and 'keep-private-model' not in json.dumps(review)
    assert not any(r['explicit_change'] for r in review['settings'])
    assert snapshot(repo) == before


@pytest.mark.parametrize('agents,available,codes', [
    (['claude'], [], {'doctor.agent-missing'}),
    (['codex'], ['codex'], set()),
    (['omp'], ['omp'], set()),
])
def test_machine_agent_choices_missing_binaries_and_trust_stay_explicit(repo, monkeypatch, agents, available, codes):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text('agents=' + json.dumps(agents) + '\n')
    monkeypatch.setattr(u.shutil, 'which', lambda name: '/available/' + name if name in available else None)
    before = snapshot(home)
    result = u.preview_v1({})
    assert result['configured_agents'] == agents and result['available_agents'] == available
    assert result['choices']['agents'] == list(config.CHOICES['agents'])
    assert {f['code'] for f in result['findings']} - {'upgrade.validation-failed'} == codes
    assert snapshot(home) == before
    plan = machine_plan(repo, monkeypatch)
    assert u.settings_preserved(plan, settings_action(plan)) == (not codes)
    if 'codex' in agents:
        assert any(f['code'] == 'doctor.hook-trust-required' and f['root'] == str(repo) for f in plan['findings'])


def test_preserved_review_records_validation_without_file_actions_and_survives_resume(repo, monkeypatch):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text('agents=[]\n')
    plan = machine_plan(repo, monkeypatch)
    action = settings_action(plan)
    assert u.settings_preserved(plan, action)
    assert next(a for a in u.operation_review(plan, 'apply')['actions'] if a['id'] == action['id'])['outcome'] == 'preserved'
    before = snapshot(repo), (home / 'config.toml').read_bytes()
    journal = u.Journal.create(home, 'settings', plan)
    u.record_settings_review(journal)
    u.record_settings_review(journal)
    resumed = u.Journal(journal.directory)
    assert len(resumed.run['actions']) == 1
    record = resumed._record(action)
    assert record['state'] == 'verified' and record['before'] == record['after']
    assert record['backup_path'] is None and record['validations'][0]['status'] == 'passed'
    rollback = u.operation_review(plan, 'rollback', resumed)
    assert next(a for a in rollback['actions'] if a['id'] == action['id'])['outcome'] == 'untouched'
    assert (snapshot(repo), (home / 'config.toml').read_bytes()) == before


@pytest.mark.parametrize('body', ['unknown_setting="private-value"\n', 'agents="private-invalid"\n'])
def test_unresolved_machine_settings_stay_deferred(repo, monkeypatch, body):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text(body)
    plan = machine_plan(repo, monkeypatch)
    action = settings_action(plan)
    assert not u.settings_preserved(plan, action)
    assert 'private-' not in json.dumps(plan)
    review = u.operation_review(plan, 'apply')
    assert next(a for a in review['actions'] if a['id'] == action['id'])['outcome'] == 'deferred'
    journal = u.Journal.create(home, 'unresolved-settings', plan)
    u.record_settings_review(journal)
    assert not journal.run['actions']


def test_old_target_layer_review_capability_remains_manual(repo, monkeypatch):
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text('agents=[]\n')
    machine_plan(repo, monkeypatch)
    def old_target(target, root, previous=None, proven=None):
        result = u.preview_v1({'root': str(root) if root else None, 'previous': previous})
        result.pop('layer_settings')
        return result
    monkeypatch.setattr(u, 'target_preview', old_target)
    target = u.receipt()
    target['source'].update(commit='a' * 40, repository=u.UPSTREAM)
    plan = u.build_plan(u.receipt(), target, [])
    assert not u.settings_preserved(plan, settings_action(plan))
    assert {f['root'] for f in plan['findings'] if 'every explicit' in f['what']} == {None, str(repo)}
    assert json.loads(settings_action(plan)['reason'])['project_layers'][str(repo)] is None


@pytest.mark.parametrize('body', ['# retain malformed\nagents=[', '[unknown_empty_table]\n'])
def test_ambiguous_or_unknown_empty_tables_remain_manual_without_rebuild(repo, body):
    path = repo / '.dk/config.local.toml'
    path.write_text(body)
    before = snapshot(repo)
    result = u.preview_v1({'root': str(repo)})
    assert any(f['code'] in ('upgrade.ownership-conflict', 'doctor.config-unknown') for f in result['findings'])
    assert snapshot(repo) == before
    if body.startswith('['):
        assert next(r for r in result['settings'] if r['key'] == 'unknown_empty_table')['layer'] == 'local'
        assert any(r['key'] == 'unknown_empty_table' and r['classification'] == 'unknown-review'
                   for r in result['layer_settings'])


def test_target_process_transports_hidden_layer_review(repo, env):
    import shutil
    home = paths.dk_home()
    home.mkdir(exist_ok=True)
    (home / 'config.toml').write_text('[nudge]\nopenrouter_model="hidden-private-model"\n')
    (repo / '.dk/config.local.toml').write_text('[nudge]\nopenrouter_model="selected-private-model"\n')
    candidate = env / 'candidate'
    shutil.copytree(Path(u.__file__).parent, candidate / 'src/dkify', ignore=shutil.ignore_patterns('__pycache__'))
    target = u.receipt('checkout')
    target['source'].update(repository=u.UPSTREAM, commit='a' * 40)
    target.update(environment=str(candidate), artifact_digest=u._content_digest(candidate))
    before = snapshot(env)
    result = u.target_preview(target, repo, config.review(repo)['values'])
    rows = [r for r in result['layer_settings'] if r['key'] == 'nudge.openrouter_model']
    assert {r['layer'] for r in rows} == {'machine', 'local'}
    assert all(r['redacted'] for r in rows)
    assert 'private-model' not in json.dumps(result)
    assert snapshot(env) == before


@pytest.mark.parametrize('reason', ['null', '[]', 'false', '{}', '{bad'])
def test_malformed_informational_payload_never_counts_as_preserved(reason):
    assert not u.settings_preserved({'findings': []}, {'migration_id': 'settings.review.v1', 'reason': reason})


def test_parent_table_lock_classifies_every_effective_and_explicit_child(repo):
    ops = config.ops_dir(repo)
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('[nudge]\nmode="off"\nvia="claude"\n')
    (ops / 'locks.json').write_text('["nudge"]')
    (repo / '.dk/config.local.toml').write_text('[nudge]\nmode="auto"\nvia="codex"\n')
    before = snapshot(repo)
    review = config.review(repo)
    for key, value in [('nudge.mode', '"off"'), ('nudge.via', '"claude"')]:
        assert review['values'][key]['origin'] == 'server (locked)'
        effective = next(r for r in review['settings'] if r['key'] == key)
        assert effective['layer'] == 'server' and effective['classification'] == 'locked'
        assert effective['new_effective_json'] == value
        occurrences = [r for r in review['layer_settings'] if r['key'] == key]
        assert {r['layer'] for r in occurrences} == {'server', 'local'}
        assert all(r['classification'] == 'locked' for r in occurrences)
    assert review['rejected'] == ['nudge']
    assert snapshot(repo) == before


@pytest.mark.parametrize('hidden,classification,code', [
    ('via="codex"', 'locked', None),
    ('via="private-invalid"', 'locked', 'doctor.config-invalid'),
    ('unknown="private-unknown"', 'unknown-review', 'doctor.config-unknown'),
    ('unknown={}', 'unknown-review', 'doctor.config-unknown'),
])
def test_table_lock_hidden_children_remain_accounted_and_private(repo, hidden, classification, code):
    ops = config.ops_dir(repo)
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('[nudge]\nmode="off"\n')
    (ops / 'locks.json').write_text('["nudge"]')
    (repo / '.dk/config.local.toml').write_text('[nudge]\n' + hidden + '\n')
    before = snapshot(repo)
    result = u.preview_v1({'root': str(repo)})
    key = 'nudge.' + hidden.split('=')[0]
    row = next(r for r in result['layer_settings'] if r['key'] == key and r['layer'] == 'local')
    assert row['classification'] == classification and row['new_effective_json'] == 'null'
    assert row['old_effective_json'] == 'null' and row['redacted']
    assert key not in result['values']
    assert 'private-' not in json.dumps(result)
    if code:
        assert any(f['code'] == code and f['key'] == key for f in result['findings'])
    assert snapshot(repo) == before


@pytest.mark.parametrize('locked', ['nudge', 'nudge.unknown'])
def test_unknown_effective_server_locked_value_stays_manual_and_redacted(repo, locked):
    ops = config.ops_dir(repo)
    ops.mkdir(parents=True)
    (ops / 'config.toml').write_text('[nudge]\nunknown="private-server-value"\n')
    (ops / 'locks.json').write_text(json.dumps([locked]))
    before = snapshot(repo)
    result = u.preview_v1({'root': str(repo)})
    row = next(r for r in result['settings'] if r['key'] == 'nudge.unknown')
    assert row['classification'] == 'locked' and row['layer'] == 'server'
    assert any(f['code'] == 'doctor.config-unknown' and f['key'] == 'nudge.unknown' for f in result['findings'])
    assert 'private-server-value' not in json.dumps(result)
    assert snapshot(repo) == before
