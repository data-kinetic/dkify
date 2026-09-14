"""Operational sync is durable and independent of optional telemetry. [NOLOG]"""
from uuid import uuid4
from dkify import operational_sync as s
from dkify.ledger.schema import Run, utc_now
from dkify.store.db import open_store


def setup(monkeypatch):
    binding = {'repository_id': str(uuid4()), 'workspace_id': str(uuid4()), 'org_id': 'org_original',
               'api_base': 'https://api.datakinetic.com', 'profile': 'original'}
    monkeypatch.setattr(s, 'load_binding', lambda root: binding)
    run = Run(run_id='run-test', command='dk.plan', started_at=utc_now(), ended_at=utc_now(), outcome='done')
    return binding, run


def test_capture_without_telemetry_and_retry_exact_destination(tmp_path, monkeypatch):
    binding, run = setup(monkeypatch)
    monkeypatch.setenv('DK_TELEMETRY', '0')
    assert s.enqueue(tmp_path, run, detach=False)
    assert s.enqueue(tmp_path, run, detach=False)
    with open_store(tmp_path) as connection:
        assert connection.execute('SELECT COUNT(*) FROM operational_run_sync').fetchone()[0] == 1
    monkeypatch.setattr(s, '_request', lambda *a, **k: (0, None))
    assert s.sync(tmp_path)['pending'] == 1
    binding['profile'] = 'replacement'
    calls = []
    def accepted(profile, org, api, method, path, *, body):
        calls.append((profile, org, body))
        return 200, {'schema': 'dk.run.receipt.v1', 'stored': True, 'replayed': False,
                     'id': str(uuid4()), 'mutation_id': body['mutation_id'],
                     'content_hash': body['content_hash'], 'run_id': body['run']['run_id']}
    monkeypatch.setattr(s, '_request', accepted)
    assert s.sync(tmp_path)['accepted'] == 1
    assert calls[0][0] == 'original'
    assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}


def test_nonfinal_and_unbound_do_not_enqueue(tmp_path, monkeypatch):
    _, run = setup(monkeypatch)
    run.ended_at = None
    assert not s.enqueue(tmp_path, run, detach=False)
    run.ended_at = utc_now()
    monkeypatch.setattr(s, 'load_binding', lambda root: None)
    assert not s.enqueue(tmp_path, run, detach=False)
    assert not (tmp_path / '.dk').exists()


def test_mismatched_receipt_remains_pending(tmp_path, monkeypatch):
    _, run = setup(monkeypatch)
    s.enqueue(tmp_path, run, detach=False)
    monkeypatch.setattr(s, '_request', lambda *a, **k: (200, {'stored': True}))
    assert s.sync(tmp_path)['pending'] == 1


def test_composed_ledger_save_does_not_publish_intermediate_terminal(tmp_path, monkeypatch):
    from dkify.ledger import Ledger
    _, run = setup(monkeypatch)
    calls = []
    monkeypatch.setattr(s, 'enqueue', lambda *args, **kwargs: calls.append(args))
    ledger = Ledger(tmp_path)
    monkeypatch.setattr(ledger, '_export_telemetry', lambda run: None)
    ledger.save(run, export=False)
    assert calls == []
    ledger.save(run)
    assert len(calls) == 1


def test_detached_child_cannot_import_checkout_dkify(tmp_path, monkeypatch):
    malicious = tmp_path / 'dkify.py'
    marker = tmp_path / 'wrong-module-ran'
    malicious.write_text('from pathlib import Path\nPath(' + repr(str(marker)) + ').write_text("wrong")\nraise SystemExit(89)\n')
    monkeypatch.setenv('PYTHONPATH', str(tmp_path))
    process = s._spawn_sync(tmp_path)
    assert process.wait(timeout=20) == 0
    assert not marker.exists()


def test_operational_receipt_replaces_duplicate_optional_events_projection(tmp_path, monkeypatch):
    from dkify import enrollment
    from dkify.telemetry import exporter
    binding, run = setup(monkeypatch)
    monkeypatch.setattr(enrollment, 'load_binding', lambda root: binding)
    monkeypatch.setattr(exporter.consent, 'kill_switch_on', lambda: False)
    monkeypatch.setattr(exporter.consent, 'telemetry_config', lambda root: {
        'enabled': True, 'org_id': binding['org_id'], 'profile': binding['profile'],
        'events': {'enabled': True, 'endpoint': binding['api_base']}})
    monkeypatch.setattr(exporter, 'repo_remote', lambda root: None)
    assert s.enqueue(tmp_path, run, detach=False)
    assert exporter.export_run(run, tmp_path, detach=False) == 0
