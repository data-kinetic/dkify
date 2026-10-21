"""Installed-target fleet proof, with isolated tool/home and no provider execution."""
from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import snapshot
from test_upgrade_cli import actual_cli, upstream, read
from dkify import doctor, upgrade as u


def clean_preview():
    return {'supported': True, 'format': 'modern-toml', 'ownership_valid': True,
            'actions': [], 'findings': [u._finding('upgrade.validation-failed', None, 'assessment omitted execution')]}


@pytest.mark.parametrize('problem', ['actions', 'ownership', 'cache', 'unsupported'])
def test_pure_validation_missing_proof_retains_unchecked(monkeypatch, tmp_path, problem):
    preview = clean_preview()
    if problem == 'actions':
        preview['actions'] = [{'path': '.dk/.sync.json'}]
    elif problem == 'ownership':
        preview['ownership_valid'] = False
    elif problem == 'cache':
        preview['findings'].append(u._finding('doctor.sync-unchecked', tmp_path, 'missing cache'))
    else:
        preview['supported'] = False
    monkeypatch.setattr(u, 'preview_v1', lambda request: preview)
    def collect(root, *, include_sync):
        assert include_sync is False
        return [doctor.Finding('doctor.sync-unchecked', 'warn', 'agent surfaces were not checked', 'review', validation_required=('sync',))]
    monkeypatch.setattr(doctor, 'collect', collect)
    result = u.validation_v1(str(tmp_path))
    assert result['validations'][1]['status'] == 'not-run'
    assert {'doctor.sync-unchecked', 'doctor.sync-drift'} <= {f['code'] for f in result['findings']}


def test_validation_redacts_before_serialization_and_observes_actual_trust(monkeypatch, tmp_path):
    secret = 'private-token-NEVER-EMIT'
    preview = clean_preview()
    preview['findings'].append(u._finding('doctor.hook-trust-required', tmp_path, 'preview reminder'))
    monkeypatch.setattr(u, 'preview_v1', lambda request: preview)
    monkeypatch.setattr(doctor, 'collect', lambda *a, **k: [
        doctor.Finding('doctor.sync-unchecked', 'warn', 'unchecked', 'review'),
        doctor.Finding('doctor.config-locked', 'warn', secret, secret, key='models.worker', evidence=(secret,))])
    result = u.validation_v1(str(tmp_path))
    assert secret not in json.dumps(result)
    assert {f['code'] for f in result['findings']} == {'doctor.config-locked'}
    finding = result['findings'][0]
    assert finding['key'] == 'models.worker' and finding['evidence'][0].startswith('sha256:')
    assert result['validations'][1]['status'] == 'passed'


@pytest.mark.parametrize(('code', 'severity', 'expected'), [
    ('doctor.ci-missing', 'warning', 'verified'),
    ('doctor.hook-trust-required', 'warning', 'awaiting-trust'),
    ('doctor.agent-missing', 'warning', 'blocked'),
    ('doctor.config-invalid', 'error', 'blocked'),
    ('doctor.shim-missing', 'error', 'blocked'),
    ('doctor.shim-mismatch', 'warning', 'failed'),
])
def test_project_classification_and_retained_warnings(monkeypatch, tmp_path, code, severity, expected):
    root = str(tmp_path)
    finding = u._finding(code, tmp_path, 'observed warning', severity=severity)
    result = {'findings': [finding], 'validations': [
        {'id': name, 'status': 'passed', 'evidence': ['observed'], 'findings': []} for name in ('doctor', 'sync')]}
    journal = SimpleNamespace(ordered=[], plan={}, run={'projects': [{'root': root}]}, save=lambda: None)
    monkeypatch.setattr(u, 'installed_validation', lambda *a: copy.deepcopy(result))
    u.validate_projects(journal)
    row = journal.run['projects'][0]
    assert row['status'] == expected and finding in row['findings']
    assert row['validations'][0]['status'] == ('failed' if expected == 'failed' else
        'not-run' if expected == 'blocked' else 'awaiting-trust' if expected == 'awaiting-trust' else 'passed')
    first = copy.deepcopy(row)
    u.validate_projects(journal)
    assert first == journal.run['projects'][0]


def test_per_root_missing_proof_does_not_lose_other_roots(monkeypatch, tmp_path):
    roots = [str(tmp_path / name) for name in ('clean', 'missing')]
    result = {'findings': [], 'validations': [
        {'id': name, 'status': 'passed', 'evidence': ['observed'], 'findings': []} for name in ('doctor', 'sync')]}
    def validation(journal, root):
        if root == roots[1]:
            raise ValueError('secret failure text')
        return copy.deepcopy(result)
    monkeypatch.setattr(u, 'installed_validation', validation)
    journal = SimpleNamespace(ordered=[], plan={}, run={'projects': [{'root': root} for root in roots]}, save=lambda: None)
    u.validate_projects(journal)
    assert [row['status'] for row in journal.run['projects']] == ['verified', 'blocked']
    assert 'secret failure text' not in json.dumps(journal.run)


def test_actual_installed_fleet_completion_inventory_and_repeat(actual_cli, dk, make_repo, tmp_path):
    invoke, _, _ = actual_cli
    root = make_repo('empty')
    dk.init(root, agents='codex')
    config = root / '.dk/config.toml'
    config.write_text('agents = []\n')
    assert dk('sync', cwd=root).returncode == 0
    machine = dk.home / 'config.toml'
    machine.write_text('agents = []\n')
    (dk.home / 'bin/dkify').unlink(missing_ok=True)
    unreachable = tmp_path / 'offline-project'
    registry = dk.home / 'projects.txt'
    registry.write_text(registry.read_text() + str(unreachable) + '\n')
    before = snapshot(root)
    destination = tmp_path / 'review/plan.json'
    planned = invoke('--plan', str(destination), '--all')
    assert destination.exists(), planned.stdout + planned.stderr
    plan = read(destination)
    assert plan['selected_roots'] == [str(root)]
    assert str(unreachable) in {row['root'] for row in plan['excluded_roots']}
    applied = invoke('--apply', str(destination), '--yes')
    result = json.loads(applied.stdout.splitlines()[-1])
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert result['state'] == 'complete' and result['projects'][0]['status'] == 'verified'
    assert {v['id'] for v in result['projects'][0]['validations'] if v['status'] == 'passed'} == {'doctor', 'sync'}
    assert 'doctor.ci-missing' in {f['code'] for f in result['projects'][0]['findings']}
    assert len([*result['projects'], *result['excluded_roots']]) == len({r['root'] for r in [*result['projects'], *result['excluded_roots']]})
    run_id = result['run_id']
    journal = dk.home / 'upgrades' / run_id
    persisted = read(journal / 'run.json')
    u.validate_document(persisted, 'run')
    for operation, target in [('--resume', run_id), ('--apply', str(destination))]:
        repeated = invoke(operation, target, '--yes')
        repeated_result = json.loads(repeated.stdout.splitlines()[-1])
        assert repeated.returncode == 0, repeated.stdout + repeated.stderr
        assert repeated_result['changed'] is False and repeated_result['projects'] == result['projects']
    # A fresh runtime failure must invalidate a prior successful project's proof.
    command = u.controller_command(u.Journal(journal), 'resume')
    command[4] = command[4].replace('raise SystemExit(controller_main',
        "import dkify.upgrade_bootstrap as b\nb.environment_image=lambda *a: {}\nraise SystemExit(controller_main")
    failed = subprocess.run(command, cwd=dk.user_home, env=dict(dk.env, DKIFY_UPGRADE_JSON='1'),
                            text=True, capture_output=True, timeout=180)
    failure = json.loads(failed.stdout.splitlines()[-1])
    assert failed.returncode == 1 and failure['state'] == 'recovery-required', failed.stdout + failed.stderr
    assert failure['projects'][0]['status'] == 'failed'
    assert all(v['status'] == 'not-run' for v in failure['projects'][0]['validations'])
    assert failure['excluded_roots'] == result['excluded_roots']
    resumed = invoke('--resume', run_id, '--yes')
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert json.loads(resumed.stdout.splitlines()[-1])['projects'][0]['status'] == 'verified'
    command = u.controller_command(u.Journal(journal), 'rollback')
    command[4] = command[4].replace('raise SystemExit(controller_main',
        "import dkify.upgrade as u\ndef stop(*a, **k): raise KeyboardInterrupt()\nu.publish_machine=stop\nraise SystemExit(controller_main")
    interrupted = subprocess.run(command, cwd=dk.user_home, env=dict(dk.env, DKIFY_UPGRADE_JSON='1'),
                                text=True, capture_output=True, timeout=180)
    interruption = json.loads(interrupted.stdout.splitlines()[-1])
    assert interrupted.returncode == 130 and interruption['state'] == 'recovery-required', interrupted.stdout + interrupted.stderr
    assert interruption['projects'][0]['status'] == 'failed'
    assert all(v['status'] == 'not-run' for v in interruption['projects'][0]['validations'])
    restored = invoke('--rollback', run_id, '--yes')
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert snapshot(root) == before
    restored_run = read(journal / 'run.json')
    assert restored_run['projects'][0]['status'] == 'deferred'
    assert all(v['status'] == 'not-run' for v in restored_run['projects'][0]['validations'])


def test_actual_mixed_fleet_trust_conflict_secrets_and_inventory(actual_cli, dk, make_repo, tmp_path):
    invoke, _, _ = actual_cli
    roots = [make_repo('empty', name=name) for name in ('clean', 'trust', 'edited')]
    for root in roots:
        dk.init(root, agents='codex')
    for root in (roots[0], roots[2]):
        (root / '.dk/config.toml').write_text('agents = []\n')
        assert dk('sync', cwd=root).returncode == 0
    secret = 'fleet-private-explicit-value'
    edited = roots[2] / 'AGENTS.md'
    edited.write_text(edited.read_text().replace('<!-- dk:generated:start -->', '<!-- dk:generated:start -->\nuser-owned edit'))
    (roots[2] / '.dk/config.toml').write_text('agents = []\nunknown_setting = "' + secret + '"\n')
    preserved = snapshot(roots[2])
    provider_marker = tmp_path / 'provider-was-executed'
    provider = tmp_path / 'bin/codex'
    provider.write_text('#!/bin/sh\ntouch ' + str(provider_marker) + '\nexit 91\n')
    provider.chmod(0o755)
    (dk.home / 'config.toml').write_text('agents = []\n')
    (dk.home / 'bin/dkify').unlink(missing_ok=True)
    offline = tmp_path / 'unreachable'
    registry = dk.home / 'projects.txt'
    registry.write_text(registry.read_text() + str(offline) + '\n')
    destination = tmp_path / 'review/mixed.json'
    planned = invoke('--plan', str(destination), '--all')
    assert destination.exists(), planned.stdout + planned.stderr
    applied = invoke('--apply', str(destination), '--yes')
    result = json.loads(applied.stdout.splitlines()[-1])
    assert applied.returncode == 1 and result['state'] == 'partial', applied.stdout + applied.stderr
    assert {row['root']: row['status'] for row in result['projects']} == {
        str(roots[0]): 'verified', str(roots[1]): 'awaiting-trust', str(roots[2]): 'blocked'}
    inventory = [row['root'] for row in [*result['projects'], *result['excluded_roots']]]
    assert sorted(inventory) == sorted([str(root) for root in roots] + [str(offline)])
    assert secret not in planned.stdout + applied.stdout + applied.stderr
    journal = dk.home / 'upgrades' / result['run_id']
    assert secret not in (journal / 'run.json').read_text() + (journal / 'events.jsonl').read_text()
    assert snapshot(roots[2]) == preserved
    assert not provider_marker.exists()
    assert {row['reference'] for row in result['next_actions'] if row['kind'] == 'manual'} == {str(root) for root in roots[1:]}
    repeated = invoke('--resume', result['run_id'], '--yes')
    again = json.loads(repeated.stdout.splitlines()[-1])
    assert repeated.returncode == 1 and again['changed'] is False, repeated.stdout + repeated.stderr
    assert again['projects'] == result['projects']


def test_installed_identity_mismatch_refuses_before_child(monkeypatch, tmp_path):
    from dkify import upgrade_bootstrap as b
    current = {'environment': str(tmp_path / 'tool'), 'executable': str(tmp_path / 'bin/dkify')}
    journal = SimpleNamespace(directory=tmp_path, plan={'current': current})
    monkeypatch.setattr(b, 'load_evidence', lambda p: {'candidate': {'environment_image': 'approved'}})
    monkeypatch.setattr(u, 'installed_site', lambda c: tmp_path / 'site')
    monkeypatch.setattr(b, 'environment_image', lambda *a: 'changed')
    monkeypatch.setattr(u.proc, 'run', lambda *a, **k: pytest.fail('unverified child executed'))
    with pytest.raises(u.DiscoveryError, match='runtime identity differs'):
        u.installed_validation(journal, str(tmp_path / 'root'))


@pytest.mark.parametrize(('manual', 'expected'), [(True, 'deferred'), (False, 'blocked')])
def test_manual_and_missing_postimage_outcomes(monkeypatch, tmp_path, manual, expected):
    action = {'root': str(tmp_path), 'kind': 'manual' if manual else 'write',
              'after': {'identity': str(tmp_path / 'missing')}, 'id': 'unapplied'}
    journal = SimpleNamespace(ordered=[action], plan={}, run={'projects': [{'root': str(tmp_path)}]},
                              _record=lambda a: None, save=lambda: None)
    monkeypatch.setattr(u, 'installed_validation', lambda *a: {'findings': [], 'validations': [
        {'id': name, 'status': 'passed', 'evidence': ['observed'], 'findings': []} for name in ('doctor', 'sync')]})
    u.validate_projects(journal)
    assert journal.run['projects'][0]['status'] == expected


@pytest.mark.parametrize('restored', [False, True])
def test_stale_shared_runtime_and_rollback_invalidate_current_proof(monkeypatch, tmp_path, restored):
    proof = {'id': 'doctor', 'status': 'passed', 'evidence': ['old installed proof'], 'findings': []}
    row = {'root': str(tmp_path), 'status': 'verified', 'completed_actions': ['rendered'],
           'findings': [], 'validations': [copy.deepcopy(proof)]}
    record = {'action_id': 'rendered', 'state': 'restored' if restored else 'verified',
              'validations': [copy.deepcopy(proof)]}
    journal = SimpleNamespace(ordered=[{'id': 'rendered', 'scope': 'project'}],
                              run={'projects': [row], 'actions': [record]})
    history = []
    monkeypatch.setattr(u, 'mutation_event', lambda j, kind, **data: history.append(copy.deepcopy(data)))
    u.invalidate_project_proof(journal, u._finding('upgrade.validation-failed', None, 'Runtime unavailable'), restored=restored)
    assert history[0]['projects'][0]['status'] == 'verified'
    assert row['status'] == ('deferred' if restored else 'failed')
    assert row['completed_actions'] == ['rendered']
    assert record['state'] == ('restored' if restored else 'applied')
    assert row['validations'][0]['status'] == record['validations'][0]['status'] == 'not-run'
