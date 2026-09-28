"""Operational sync is durable and independent of optional telemetry. [NOLOG]

Run sync goes to DK-OS `POST /v1/run-sync` (#480): `X-DKOS-Org` names the org by a slug
DK-OS has confirmed, `Idempotency-Key` is the envelope's `mutation_id`, and a replayed
receipt is a synced row. The HTTP tests run against `tests/dkos_run_sync_stub.py`, a
loopback DK-OS with T028's replay semantics.
"""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from dkify import dkos
from dkify import operational_sync as s
from dkify.ledger.schema import Run, utc_now
from dkify.run_sync import canonical_bytes, content_hash, envelope, project_sync_run
from dkify.store.db import open_store
from tests.dkos_run_sync_stub import CLERK_ORG, SLUG, TOKEN, DkosRunSync

AT = '2026-09-28T12:00:00+00:00'


@pytest.fixture(autouse=True)
def _fresh_confirmations(monkeypatch):
    """Slug confirmations are remembered per process; each test starts with none."""
    dkos._CONFIRMED.clear()
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    yield
    dkos._CONFIRMED.clear()


def setup(monkeypatch, *, api_base='https://api.datakinetic.com', org_slug=SLUG, run_sync='dk.run.sync.v2'):
    binding = {'repository_id': str(uuid4()), 'workspace_id': str(uuid4()), 'org_id': CLERK_ORG,
               'api_base': api_base, 'profile': 'original', 'org_slug': org_slug, 'run_sync': run_sync}
    if org_slug is None:
        del binding['org_slug']
    monkeypatch.setattr(s, 'load_binding', lambda root: binding)
    run = Run(run_id='run-test', command='dk-plan', started_at=utc_now(), ended_at=utc_now(), outcome='done')
    return binding, run


def credential(monkeypatch, calls=None):
    """Any profile resolves to one bearer for the stub's org; `calls` records the profiles."""
    def bound(*, profile, org_id=None, api_base=None):
        if calls is not None:
            calls.append(profile)
        return SimpleNamespace(token=TOKEN, org_id=org_id, api_base=api_base, source='oauth')
    monkeypatch.setattr(s.auth, 'bound_credential', bound)


def rows(root):
    with open_store(root) as connection:
        return [dict(r) for r in connection.execute('SELECT * FROM operational_run_sync ORDER BY rowid')]


def queue_as_before_480(root, binding, run):
    """Queue a row exactly as dkify did before #480, when it posted to Carbon's
    `/orgs/:org/runs/sync`: the destination names only profile, Clerk org id and endpoint
    (no slug), and the envelope is v1 unless enrollment recorded `dk.run.sync.v2`."""
    version = 2 if binding.get('run_sync') == 'dk.run.sync.v2' else 1
    projection = project_sync_run(run, version=version)
    projection['repository_id'] = binding['repository_id']
    projection['workspace_id'] = projection.get('workspace_id') or binding['workspace_id']
    destination = {key: binding[key] for key in ('profile', 'org_id', 'api_base')}
    bound = f"{binding['api_base']}|{binding['org_id']}|{binding['profile']}"
    payload = envelope(projection, binding=bound, version=version)
    with open_store(root) as connection:
        s._table(connection)
        connection.execute('INSERT INTO operational_run_sync(id,binding,payload) VALUES(?,?,?)',
                           (content_hash([destination, payload]), json.dumps(destination), json.dumps(payload)))
    return payload


def test_capture_without_telemetry_and_retry_exact_destination(tmp_path, monkeypatch):
    binding, run = setup(monkeypatch)
    monkeypatch.setenv('DK_TELEMETRY', '0')
    assert s.enqueue(tmp_path, run, detach=False)
    assert s.enqueue(tmp_path, run, detach=False)
    assert len(rows(tmp_path)) == 1
    def offline(**_):
        raise OSError('credential store unavailable')
    monkeypatch.setattr(s.auth, 'bound_credential', offline)
    assert s.sync(tmp_path) == {'accepted': 0, 'pending': 1, 'conflicted': 0}
    [row] = rows(tmp_path)
    assert json.loads(row['binding']) == {key: binding[key] for key in ('profile', 'org_id', 'api_base')}


def test_retry_keeps_the_captured_profile(tmp_path, monkeypatch):
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        assert s.enqueue(tmp_path, run, detach=False)
        binding['profile'] = 'replacement'
        profiles = []
        credential(monkeypatch, profiles)
        assert s.sync(tmp_path) == {'accepted': 1, 'pending': 0, 'conflicted': 0}
        assert set(profiles) == {'original'}
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}
        assert len(dkos_os.posts()) == 1


def test_mismatched_receipt_remains_pending(tmp_path, monkeypatch):
    _, run = setup(monkeypatch)
    s.enqueue(tmp_path, run, detach=False)
    credential(monkeypatch)
    monkeypatch.setattr(s.dkos, 'resolve_org_slug', lambda *a, **k: SLUG)
    monkeypatch.setattr(s.dkos, 'request', lambda *a, **k: (200, {'stored': True}))
    assert s.sync(tmp_path)['pending'] == 1


def test_http_sync_posts_v2_to_dkos_with_slug_key_and_canonical_bytes(tmp_path, monkeypatch):
    """The real transport: `/v1/run-sync`, `X-DKOS-Org`, `Idempotency-Key = mutation_id`,
    the RFC 8785 bytes `content_hash` describes, and an identical retry after an outage."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        dkos_os.outages = 1
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 1, 'conflicted': 0}
        assert s.sync(tmp_path) == {'accepted': 1, 'pending': 0, 'conflicted': 0}
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}
        first, second = dkos_os.posts()
        payload = json.loads(rows(tmp_path)[0]['payload'])
        for sent in (first, second):
            assert sent['path'] == '/v1/run-sync'
            assert sent['headers']['X-DKOS-Org'] == SLUG
            assert sent['headers']['Idempotency-Key'] == payload['mutation_id']
            assert sent['body'] == canonical_bytes(payload)
        assert json.loads(first['body'])['schema'] == 'dk.run.sync.v2'
        assert json.loads(first['body'])['content_hash'] == content_hash(payload['run'])
        # One confirmation of the slug for the whole process, not one per send.
        assert [r['path'] for r in dkos_os.seen if r['method'] == 'GET'] == ['/v1/session']
        assert not any('/orgs/' in r['path'] for r in dkos_os.seen)


def test_a_lost_receipt_is_replayed_and_counts_as_synced(tmp_path, monkeypatch):
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        dkos_os.lost = 1   # stored, but the answer never arrives
        assert s.sync(tmp_path)['pending'] == 1
        assert s.sync(tmp_path) == {'accepted': 1, 'pending': 0, 'conflicted': 0}
        [row] = rows(tmp_path)
        assert row['state'] == 'accepted' and json.loads(row['receipt'])['replayed'] is True
        assert len(dkos_os.stored) == 1


@pytest.mark.parametrize('queued_as', ['dk.run.sync.v2', 'dk.run.sync.v1'])
def test_rows_queued_for_carbon_drain_to_dkos_with_their_first_key(tmp_path, monkeypatch, queued_as):
    """#480 acceptance: the offline queue drains idempotently across the switch. A row
    queued by the Carbon-era sender goes to `/v1/run-sync` under the confirmed slug with
    the Idempotency-Key it was first sent with; DK-OS already holds it, so it answers
    `replayed: true` and nothing is stored twice."""
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base,
                             run_sync='dk.run.sync.v2' if queued_as == 'dk.run.sync.v2' else None)
        credential(monkeypatch)
        first = queue_as_before_480(tmp_path, binding, run)
        assert first['schema'] == queued_as
        if queued_as == 'dk.run.sync.v2':
            dkos_os.store(first)   # DK-OS already has it: the first send's answer was lost
        report = s.sync(tmp_path)
        assert report == {'accepted': 1, 'pending': 0, 'conflicted': 0}
        [post] = dkos_os.posts()
        assert post['path'] == '/v1/run-sync' and post['headers']['X-DKOS-Org'] == SLUG
        assert post['headers']['Idempotency-Key'] == first['mutation_id']
        [row] = rows(tmp_path)
        sent = json.loads(post['body'])
        assert json.loads(row['payload']) == sent and sent['schema'] == 'dk.run.sync.v2'
        assert sent['mutation_id'] == first['mutation_id']
        receipt = json.loads(row['receipt'])
        assert receipt['replayed'] is (queued_as == 'dk.run.sync.v2')
        assert len(dkos_os.stored) == 1
        # Draining again sends nothing: the row is synced.
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 0}
        assert len(dkos_os.posts()) == 1


def test_a_reused_key_is_a_conflict_reported_once_and_never_retried(tmp_path, monkeypatch, capsys):
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        clashing = json.loads(rows(tmp_path)[0]['payload'])
        dkos_os.store({**clashing, 'run': {**clashing['run'], 'attempt': 9}})   # same key, other bytes
        other = Run(run_id='run-other', command='dk-plan', started_at=utc_now(), ended_at=utc_now(), outcome='done')
        assert s.enqueue(tmp_path, other, detach=False)
        report = s.sync(tmp_path)
        assert report == {'accepted': 1, 'pending': 0, 'conflicted': 1,
                          'conflicts': [{'run_id': 'run-test', 'reason': 'idempotency_key_reused'}]}
        assert 'run-test conflicted (idempotency_key_reused)' in capsys.readouterr().err
        states = {json.loads(r['payload'])['run']['run_id']: (r['state'], json.loads(r['receipt'])) for r in rows(tmp_path)}
        assert states['run-test'] == ('conflicted', {'error': 'conflict', 'reason': 'idempotency_key_reused'})
        assert states['run-other'][0] == 'accepted'
        posts = len(dkos_os.posts())
        assert s.sync(tmp_path) == {'accepted': 0, 'pending': 0, 'conflicted': 1}
        assert len(dkos_os.posts()) == posts


def test_an_enrollment_without_a_slug_leaves_rows_pending_with_the_remedy(tmp_path, monkeypatch, capsys):
    """An enrollment made before #479 has no DK-OS slug (DK056). Its rows are never posted
    anywhere — least of all to Carbon's `/orgs/:org/runs/sync` on the DK-OS endpoint."""
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base, org_slug=None, run_sync=None)
        credential(monkeypatch)
        queue_as_before_480(tmp_path, binding, run)
        report = s.sync(tmp_path)
        assert report['pending'] == 1 and report['accepted'] == 0
        [remedy] = report['remedy']
        assert 'dkify mesh init --mode on-http' in remedy and 'dkify mesh enroll' in remedy
        assert remedy in capsys.readouterr().err
        assert dkos_os.seen == []
        assert rows(tmp_path)[0]['state'] == 'pending'


@pytest.mark.parametrize('fault', ['foreign-slug', 'dkos-down', 'other-org'])
def test_an_unconfirmed_slug_sends_nothing(tmp_path, monkeypatch, fault):
    """Fail closed (#479): a slug DK-OS refuses, a DK-OS that cannot answer, or an
    enrollment for another org — the row stays pending and no run-sync request is made."""
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        if fault == 'foreign-slug':
            binding['org_slug'] = 'globex'
        elif fault == 'dkos-down':
            dkos_os.session_status = 503
        else:
            binding['org_id'] = 'org_elsewhere'
        report = s.sync(tmp_path)
        assert report['pending'] == 1 and len(report['remedy']) == 1
        assert dkos_os.posts() == []
        assert TOKEN not in json.dumps(report)   # [NOLOG]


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

