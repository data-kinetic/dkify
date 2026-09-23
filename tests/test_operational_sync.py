"""Operational sync is durable and independent of optional telemetry. [NOLOG]"""
from uuid import uuid4
from dkify import operational_sync as s
from dkify.ledger.schema import Run, utc_now
from dkify.store.db import open_store


def setup(monkeypatch):
    binding = {'repository_id': str(uuid4()), 'workspace_id': str(uuid4()), 'org_id': 'org_original',
               'api_base': 'https://api.datakinetic.com', 'profile': 'original'}
    monkeypatch.setattr(s, 'load_binding', lambda root: binding)
    run = Run(run_id='run-test', command='dk-plan', started_at=utc_now(), ended_at=utc_now(), outcome='done')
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
    def accepted(profile, org, api, method, path, *, body, idempotency_key):
        assert idempotency_key == body['mutation_id']
        calls.append((profile, org, body))
        return 200, {'schema': 'dk.run.receipt.v1', 'stored': True, 'replayed': False,
                     'id': str(uuid4()), 'mutation_id': body['mutation_id'],
                     'content_hash': body['content_hash'], 'run_id': body['run']['run_id']}
    monkeypatch.setattr(s, '_request', accepted)
    assert s.sync(tmp_path)['accepted'] == 1
    assert calls[0][0] == 'original'
    assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}


def test_config_and_auth_error_outcomes_enqueue_successfully(tmp_path, monkeypatch):
    """Minor 8 (DK-OS PR 3, silent failures): `config_error`/`auth_error` used to be
    outside the wire's fixed outcome lists, so `project_sync_run` raised inside
    `enqueue`, which the caller (`ledger.store.Ledger.save`) swallowed and reported as
    "fleet: Operational export is pending" — a false claim, since nothing was queued."""
    binding, run = setup(monkeypatch)
    for outcome in ("config_error", "auth_error"):
        run.run_id = f"run-{outcome}"
        run.outcome = outcome
        assert s.enqueue(tmp_path, run, detach=False)


def test_config_error_outcome_ledger_save_does_not_report_pending(tmp_path, monkeypatch, capsys):
    """`Ledger.save(run, export=True)` must not print the false "pending" message for a
    `config_error` run — the enqueue now succeeds instead of raising."""
    from dkify.ledger import Ledger

    binding, run = setup(monkeypatch)
    run.outcome = "config_error"
    ledger = Ledger(tmp_path)
    monkeypatch.setattr(ledger, "_export_telemetry", lambda run: None)
    ledger.save(run)
    captured = capsys.readouterr()
    assert "Operational export is pending" not in captured.err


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


def test_http_sync_uses_mutation_key_and_retries_identical_request(tmp_path, monkeypatch):
    """Real HTTP transport must satisfy Carbon's header/body identity contract."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from types import SimpleNamespace
    from dkify import task_sync

    binding, run = setup(monkeypatch)
    requests = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            key = self.headers.get('Idempotency-Key')
            requests.append((self.path, key, payload))
            if key != payload['mutation_id']:
                self.send_response(400)
                self.end_headers()
                return
            # First response is unavailable; retry must retain the same identity.
            if len(requests) == 1:
                self.send_response(503)
                self.end_headers()
                return
            receipt = {'schema': 'dk.run.receipt.v1', 'stored': True, 'replayed': True,
                       'id': str(uuid4()), 'mutation_id': key,
                       'content_hash': payload['content_hash'], 'run_id': payload['run']['run_id']}
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(receipt).encode())

    server = ThreadingHTTPServer(('127.0.0.1', 0), Receiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    binding['api_base'] = f'http://127.0.0.1:{server.server_port}'
    monkeypatch.setattr(task_sync.auth, 'bound_credential', lambda **_: SimpleNamespace(token='synthetic-test-token'))
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    try:
        assert s.enqueue(tmp_path, run, detach=False)
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 1, 'conflicted': 0}
        assert s.sync(tmp_path) == {'accepted': 1, 'pending': 0, 'conflicted': 0}
        assert requests[0] == requests[1]
        assert requests[0][0] == '/orgs/org_original/runs/sync'
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}
        assert len(requests) == 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
