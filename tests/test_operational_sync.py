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


def counts(**nonzero):
    """A sync report with no remedies or held rows: every count zero unless given."""
    return {'accepted': 0, 'pending': 0, 'stranded': 0, 'conflicted': 0, 'rejected': 0, 'unconfirmed': 0,
            'recovered': 0, **nonzero}


@pytest.fixture(autouse=True)
def _fresh_confirmations(monkeypatch):
    """Slug confirmations are remembered per process; each test starts with none."""
    dkos._CONFIRMED.clear()
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')
    yield
    dkos._CONFIRMED.clear()


def setup(monkeypatch, *, api_base='https://api.datakinetic.com', org_slug=SLUG, run_sync='dk.run.sync.v2'):
    binding = {'repository_id': str(uuid4()), 'workspace_id': str(uuid4()), 'org_id': CLERK_ORG,
               'api_base': api_base, 'profile': 'original', 'org_slug': org_slug, 'run_sync': run_sync,
               'state': 'registered'}
    if org_slug is None:
        del binding['org_slug']
    monkeypatch.setattr(s, 'load_binding', lambda root, include_pending=False: enrolled(binding, include_pending))
    run = Run(run_id='run-test', command='dk-plan', started_at=utc_now(), ended_at=utc_now(), outcome='done')
    return binding, run


def enrolled(binding, include_pending):
    """`enrollment.load_binding`'s contract: only a registered binding, unless asked."""
    return binding if binding and (include_pending or binding.get('state') == 'registered') else None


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
    assert s.sync(tmp_path) == counts(pending=1)
    [row] = rows(tmp_path)
    assert json.loads(row['binding']) == {key: binding[key] for key in ('profile', 'org_id', 'api_base')}


def test_retry_keeps_the_captured_profile(tmp_path, monkeypatch):
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        assert s.enqueue(tmp_path, run, detach=False)
        binding['profile'] = 'replacement'
        profiles = []
        credential(monkeypatch, profiles)
        assert s.sync(tmp_path) == counts(accepted=1)
        assert set(profiles) == {'original'}
        assert s.sync(tmp_path) == counts()
        assert len(dkos_os.posts()) == 1


@pytest.mark.parametrize('fault', ['DK-OS refuses (400)', 'content_hash altered in the queue'])
def test_bytes_dkos_refuses_are_rejected_not_resent_and_retry_requeues_them_unchanged(
        tmp_path, monkeypatch, capsys, fault):
    """A 400 holds the row as `rejected` with DK-OS's reason; the next drain sends nothing.
    `--retry rejected` puts the SAME bytes back: a DK-OS that has since stopped refusing
    them stores them, one that still refuses rejects them again."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        if fault == 'DK-OS refuses (400)':
            dkos_os.refused = 1
            reason = 'run.kind is not supported'
        else:
            [row] = rows(tmp_path)
            tampered = {**json.loads(row['payload']), 'content_hash': 'sha256:' + '0' * 64}
            with open_store(tmp_path) as connection:
                connection.execute('UPDATE operational_run_sync SET payload=?', (json.dumps(tampered),))
            reason = 'content_hash is not the digest of run'
        report = s.sync(tmp_path)
        assert report == {**counts(rejected=1), 'held': [{'run_id': 'run-test', 'state': 'rejected', 'reason': reason}]}
        err = capsys.readouterr().err
        assert '`dkify runs sync --retry rejected`' in err and '`dkify runs sync --discard rejected`' in err
        before = rows(tmp_path)[0]
        assert before['state'] == 'rejected'
        assert s.sync(tmp_path) == counts(rejected=1)
        assert len(dkos_os.posts()) == 1
        assert s.retry(tmp_path, ['unconfirmed']) == {'retried': []}
        assert s.retry(tmp_path, ['rejected']) == {'retried': [{'run_id': 'run-test', 'state': 'rejected',
                                                                 'reason': reason}]}
        after = rows(tmp_path)[0]
        assert after['state'] == 'pending' and after['payload'] == before['payload']
        second = s.sync(tmp_path)
        first_body, second_body = (p['body'] for p in dkos_os.posts())
        assert first_body == second_body
        if fault == 'DK-OS refuses (400)':
            assert second == counts(accepted=1)
        else:
            assert second['rejected'] == 1
        with pytest.raises(ValueError):
            s.retry(tmp_path, ['conflicted'])


def test_a_receipt_dkify_cannot_match_is_unconfirmed_never_terminal(tmp_path, monkeypatch, capsys):
    """A 200 whose receipt dkify cannot match is dkify's problem, not the bytes': the row
    is `unconfirmed` (not re-sent on its own), and `--retry unconfirmed` re-sends the same
    bytes, which DK-OS answers as a replay of what it already stored."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        dkos_os.garbled = 1
        report = s.sync(tmp_path)
        assert report['unconfirmed'] == 1 and report['rejected'] == 0
        assert report['held'][0]['state'] == 'unconfirmed'
        assert '`dkify runs sync --retry unconfirmed`' in capsys.readouterr().err
        assert s.sync(tmp_path) == counts(unconfirmed=1)
        assert len(dkos_os.posts()) == 1
        assert [r['run_id'] for r in s.retry(tmp_path, ['unconfirmed'])['retried']] == ['run-test']
        assert s.sync(tmp_path) == counts(accepted=1)
        [row] = rows(tmp_path)
        assert row['state'] == 'accepted' and json.loads(row['receipt'])['replayed'] is True
        assert len(dkos_os.stored) == 1


@pytest.mark.parametrize('fault', ['401', '403'])
def test_a_refused_credential_stops_the_destination_with_the_scope_remedy(tmp_path, monkeypatch, fault):
    """401/403 are not per-row: nothing more goes to that destination in the pass, the
    rows stay pending, and the remedy names `dkos:runs:write` and `dkify auth login`."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        for run_id in ('run-a', 'run-b', 'run-c'):
            run.run_id = run_id
            assert s.enqueue(tmp_path, run, detach=False)
        if fault == '401':
            s.sync(tmp_path)          # confirm the slug with the good token first
            dkos_os.token = 'rotated-server-side'
            dkos._CONFIRMED.clear()
            dkos_os.seen.clear()
            with open_store(tmp_path) as connection:
                connection.execute("UPDATE operational_run_sync SET state='pending', receipt=NULL")
            monkeypatch.setattr(s.dkos, 'resolve_org_slug', lambda *a, **k: SLUG)
        else:
            dkos_os.scopes = ['dkos:mesh:read']
        report = s.sync(tmp_path)
        assert report['pending'] == 3 and report['accepted'] == 0
        [remedy] = report['remedy']
        assert 'dkos:runs:write' in remedy and 'dkify auth login' in remedy
        assert ('HTTP 401 unauthorized' if fault == '401' else 'HTTP 403 forbidden dkos:runs:write') in remedy
        assert len(dkos_os.posts()) == 1      # the first refusal stops the destination
        assert TOKEN not in json.dumps(report)   # [NOLOG]


def test_http_sync_posts_v2_to_dkos_with_slug_key_and_canonical_bytes(tmp_path, monkeypatch):
    """The real transport: `/v1/run-sync`, `X-DKOS-Org`, `Idempotency-Key = mutation_id`,
    the RFC 8785 bytes `content_hash` describes, and an identical retry after an outage."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        dkos_os.outages = 1
        assert s.sync(tmp_path) == counts(pending=1)
        assert s.sync(tmp_path) == counts(accepted=1)
        assert s.sync(tmp_path) == counts()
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
        assert s.sync(tmp_path) == counts(accepted=1)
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
        assert report == counts(accepted=1)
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
        assert s.sync(tmp_path) == counts()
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
        assert report == {**counts(accepted=1, conflicted=1),
                          'held': [{'run_id': 'run-test', 'state': 'conflicted', 'reason': 'idempotency_key_reused'}]}
        err = capsys.readouterr().err
        assert 'run-test conflicted (idempotency_key_reused)' in err
        assert '`dkify runs sync --discard conflicted` drops it' in err
        states = {json.loads(r['payload'])['run']['run_id']: (r['state'], json.loads(r['receipt'])) for r in rows(tmp_path)}
        assert states['run-test'] == ('conflicted', {'error': 'conflict', 'reason': 'idempotency_key_reused'})
        assert states['run-other'][0] == 'accepted'
        posts = len(dkos_os.posts())
        assert s.sync(tmp_path) == counts(conflicted=1)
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


@pytest.mark.parametrize('fault', ['foreign-slug', 'dkos-down'])
def test_an_unconfirmed_slug_sends_nothing(tmp_path, monkeypatch, fault):
    """Fail closed (#479): a slug DK-OS refuses, or a DK-OS that cannot answer — the row
    stays pending and no run-sync request is made."""
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        if fault == 'foreign-slug':
            binding['org_slug'] = 'globex'
        else:
            dkos_os.session_status = 503
        report = s.sync(tmp_path)
        assert report['pending'] == 1 and len(report['remedy']) == 1
        assert dkos_os.posts() == []
        assert TOKEN not in json.dumps(report)   # [NOLOG]


def test_rows_for_an_org_no_longer_enrolled_are_stranded_and_can_be_discarded(tmp_path, monkeypatch, capsys):
    """Re-enrolling cannot send them (the enrollment is for another org), so the remedy
    is enrolling there again or discarding them — and discarding clears the exit status."""
    from typer.testing import CliRunner
    from dkify.cli import app

    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        binding['org_id'] = 'org_elsewhere'
        report = s.sync(tmp_path)
        assert {k: report[k] for k in counts()} == counts(stranded=1)
        [remedy] = report['remedy']
        assert 'org_contract' in remedy and '`dkify runs sync --discard stranded`' in remedy
        assert 'NOT the organization this checkout is enrolled with now (org_elsewhere' in remedy
        assert 'mesh enroll' not in remedy
        assert dkos_os.seen == []
        monkeypatch.chdir(tmp_path)
        assert CliRunner().invoke(app, ['runs', 'sync', '--quiet']).exit_code == 1
        result = CliRunner().invoke(app, ['runs', 'sync', '--discard', 'stranded'])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)['discarded'] == [
            {'run_id': 'run-test', 'state': 'stranded', 'reason': 'stranded'}]
        assert rows(tmp_path)[0]['state'] == 'discarded'
        assert CliRunner().invoke(app, ['runs', 'sync', '--quiet']).exit_code == 0
        assert CliRunner().invoke(app, ['runs', 'sync', '--discard', 'pending']).exit_code == 2


@pytest.mark.parametrize('enrollment', ['interrupted (state pending)', 'none (moved checkout)'])
def test_without_a_completed_enrollment_nothing_is_stranded_or_discardable(tmp_path, monkeypatch, enrollment):
    """`enroll()` records `state: pending` before its first DK-OS call, and a moved checkout
    has no binding at all. Neither says the queued runs belong elsewhere: they wait, the
    remedy is to enroll, and `--discard stranded` refuses rather than drop runs DK-OS
    never stored."""
    from typer.testing import CliRunner
    from dkify.cli import app

    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        if enrollment.startswith('interrupted'):
            binding.update(state='pending', org_id='org_elsewhere')    # a re-enroll that did not finish
        else:
            monkeypatch.setattr(s, 'load_binding', lambda root, include_pending=False: None)
        report = s.sync(tmp_path)
        assert {k: report[k] for k in counts()} == counts(pending=1)
        assert report['remedy'] == [s.UNENROLLED] and 'dkify mesh enroll' in s.UNENROLLED
        assert dkos_os.seen == []
        with pytest.raises(ValueError, match='nothing is stranded without a completed enrollment'):
            s.discard(tmp_path, ['stranded'])
        monkeypatch.chdir(tmp_path)
        assert CliRunner().invoke(app, ['runs', 'sync', '--discard', 'stranded']).exit_code == 2
        assert rows(tmp_path)[0]['state'] == 'pending'


def test_discard_never_overwrites_a_row_a_concurrent_sync_just_accepted(tmp_path, monkeypatch):
    """Interleaving: a detached `runs sync` holds the write lock and accepts the row while
    `--discard stranded` is starting. Discard takes BEGIN IMMEDIATE, so it waits, then reads
    the committed state and leaves the accepted row alone."""
    import sqlite3
    import threading
    import time
    from dkify.store.db import db_path

    binding, run = setup(monkeypatch)
    assert s.enqueue(tmp_path, run, detach=False)
    binding['org_id'] = 'org_elsewhere'          # the row now reads as stranded
    locked, done = threading.Event(), threading.Event()

    def concurrent_sync():
        connection = sqlite3.connect(db_path(tmp_path), timeout=30, isolation_level=None)
        connection.execute('BEGIN IMMEDIATE')
        connection.execute("UPDATE operational_run_sync SET state='accepted', receipt='{}' WHERE state='pending'")
        locked.set()
        time.sleep(0.5)
        connection.execute('COMMIT')
        connection.close()
        done.set()

    thread = threading.Thread(target=concurrent_sync)
    thread.start()
    assert locked.wait(10)
    assert s.discard(tmp_path, ['stranded']) == {'discarded': []}
    assert done.is_set()                          # discard waited for the other writer
    thread.join(10)
    assert rows(tmp_path)[0]['state'] == 'accepted'


def test_a_run_that_goes_x_y_x_sends_x(tmp_path, monkeypatch):
    """Tasks ticked, then unticked: the third save is X again. X's superseded row is
    revived and Y's is superseded, so the latest save is what reaches DK-OS."""
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)                     # X
        run.outcome = 'failed'
        assert s.enqueue(tmp_path, run, detach=False)                     # Y
        assert [r['state'] for r in rows(tmp_path)] == ['superseded', 'pending']
        run.outcome = 'done'
        assert s.enqueue(tmp_path, run, detach=False)                     # X again
        assert [r['state'] for r in rows(tmp_path)] == ['pending', 'superseded']
        assert len(rows(tmp_path)) == 2
        assert s.sync(tmp_path) == counts(accepted=1)
        [post] = dkos_os.posts()
        assert json.loads(post['body'])['run']['outcome'] == 'done'


def test_discarding_conflicted_rows_names_them_and_clears_the_exit_status(tmp_path, monkeypatch):
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        clashing = json.loads(rows(tmp_path)[0]['payload'])
        dkos_os.store({**clashing, 'run': {**clashing['run'], 'attempt': 9}})
        assert s.sync(tmp_path)['conflicted'] == 1
        assert s.discard(tmp_path, ['rejected']) == {'discarded': []}
        assert s.discard(tmp_path, ['conflicted']) == {'discarded': [
            {'run_id': 'run-test', 'state': 'conflicted', 'reason': 'idempotency_key_reused'}]}
        assert s.sync(tmp_path) == counts()


def test_a_newer_feature_snapshot_is_a_new_write_not_a_conflict(tmp_path, monkeypatch):
    """The review's reproduction (#480): an ended run saved again after its tasks.md
    changed — or after the first feature section failed to build — used to queue a
    second body under the same mutation_id, which DK-OS refuses with 409 forever. The key
    now covers the feature section, so the second save is a second write, and both land."""
    from dkify import feature_sync
    from tests.test_feature_sync import SLUG as FEATURE, _feature

    spec = _feature(tmp_path)
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        run.feature = FEATURE
        credential(monkeypatch)
        build = feature_sync.feature_section
        monkeypatch.setattr(feature_sync, 'feature_section', lambda *a: (_ for _ in ()).throw(TypeError('bug')))
        assert s.enqueue(tmp_path, run, detach=False)            # bare envelope
        assert s.sync(tmp_path) == counts(accepted=1)
        monkeypatch.setattr(feature_sync, 'feature_section', build)
        assert s.enqueue(tmp_path, run, detach=False)            # with the section
        assert s.sync(tmp_path) == counts(accepted=1)
        (spec / 'tasks.md').write_text((spec / 'tasks.md').read_text().replace('- [ ] T002', '- [x] T002'))
        assert s.enqueue(tmp_path, run, detach=False)            # tasks.md ticked since
        assert s.sync(tmp_path) == counts(accepted=1)
        sent = [json.loads(p['body']) for p in dkos_os.posts()]
        assert len({b['mutation_id'] for b in sent}) == 3
        assert len({b['content_hash'] for b in sent}) == 1        # one run, three snapshots
        assert [('feature' in b) for b in sent] == [False, True, True]
        assert len(dkos_os.stored) == 3
        states = [r['state'] for r in rows(tmp_path)]
        assert states == ['accepted', 'accepted', 'accepted']


def test_an_identical_save_never_queues_a_second_row(tmp_path, monkeypatch):
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        assert s.sync(tmp_path) == counts(accepted=1)
        assert s.enqueue(tmp_path, run, detach=False)             # after it was accepted
        assert s.enqueue(tmp_path, run, detach=False)
        assert len(rows(tmp_path)) == 1
        assert s.sync(tmp_path) == counts()
        assert len(dkos_os.posts()) == 1


def test_a_pending_v1_row_is_not_given_a_second_key_by_a_resave(tmp_path, monkeypatch):
    """A v1 row queued before #480 and the same run saved again after the upgrade: the
    save matches the row once the row is read as v2, so the row keeps its first key and
    no second row is queued. A save that says something NEW supersedes the pending row."""
    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base, run_sync=None)
        credential(monkeypatch)
        first = queue_as_before_480(tmp_path, binding, run)
        assert first['schema'] == 'dk.run.sync.v1'
        assert s.enqueue(tmp_path, run, detach=False)
        assert [r['state'] for r in rows(tmp_path)] == ['pending']
        run.outcome = 'failed'                                     # new news about the run
        assert s.enqueue(tmp_path, run, detach=False)
        assert [r['state'] for r in rows(tmp_path)] == ['superseded', 'pending']
        assert s.sync(tmp_path) == counts(accepted=1)
        [post] = dkos_os.posts()
        assert json.loads(post['body'])['run']['outcome'] == 'failed'
        assert post['headers']['Idempotency-Key'] != first['mutation_id']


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
    assert "operational export is pending" not in captured.err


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



# ---------- app runs stay local (spec 015 FR-029, A002) ----------

def _queued(root):
    """Every queued row; the queue table may not exist when nothing was ever queued."""
    with open_store(root) as connection:
        s._table(connection)
    return rows(root)


def _app_run(run_id='app-run'):
    return Run(run_id=run_id, command='dataset-onboard', started_at=utc_now(), ended_at=utc_now(),
               outcome='done')


def test_an_app_run_is_withheld_before_it_is_projected(tmp_path, monkeypatch, capsys):
    from tests.app_harness_fixtures import make_harness

    setup(monkeypatch)
    make_harness(tmp_path, 'dataset')
    monkeypatch.setattr(s, 'project_sync_run', lambda *a, **k: pytest.fail('an app run was projected'))
    assert s.enqueue(tmp_path, _app_run(), detach=False) is False
    assert _queued(tmp_path) == []
    assert 'pending' not in capsys.readouterr().err


def test_saving_an_app_run_says_nothing_misleading(tmp_path, monkeypatch, capsys):
    from dkify.ledger import Ledger
    from tests.app_harness_fixtures import make_harness

    setup(monkeypatch)
    monkeypatch.setenv('DK_TELEMETRY', '0')
    make_harness(tmp_path, 'dataset')
    Ledger(tmp_path).save(_app_run())
    assert 'operational export is pending' not in capsys.readouterr().err
    assert _queued(tmp_path) == []


def test_sync_reports_withheld_app_runs_from_the_ledger(tmp_path, monkeypatch):
    from dkify.command_registry import APP_COMMAND_LOCAL_ONLY
    from dkify.ledger import Ledger
    from tests.app_harness_fixtures import make_harness

    binding, run = setup(monkeypatch)
    monkeypatch.setenv('DK_TELEMETRY', '0')
    make_harness(tmp_path, 'dataset')
    ledger = Ledger(tmp_path)
    ledger.save(_app_run('a1'), export=False)
    ledger.save(_app_run('a2'), export=False)
    ledger.save(Run(run_id='dry', command='dataset-onboard', ended_at=utc_now(), dry_run=True), export=False)
    ledger.save(Run(run_id='open', command='dataset-onboard', started_at=utc_now()), export=False)
    assert s.enqueue(tmp_path, run, detach=False)
    monkeypatch.setattr(s.auth, 'bound_credential',
                        lambda **_: (_ for _ in ()).throw(OSError('offline')))
    report = s.sync(tmp_path)
    assert report == counts(pending=1, withheld=2, withheld_by={APP_COMMAND_LOCAL_ONLY: 2})


def test_core_runs_sync_unchanged_beside_a_harness(tmp_path, monkeypatch):
    from tests.app_harness_fixtures import make_harness

    with DkosRunSync() as dkos_os:
        binding, run = setup(monkeypatch, api_base=dkos_os.base)
        make_harness(tmp_path, 'dataset')
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)
        assert s.sync(tmp_path) == counts(accepted=1)


# ---------- withholding fails closed (review of #493) ----------

def _harness_gone(root, how):
    """The app run's harness is no longer registered at save time, in one of three ways."""
    import shutil

    import yaml

    if how == 'deleted':
        shutil.rmtree(root / 'harness')
    elif how == 'corrupt':
        (root / 'harness/dataset/harness.yaml').write_text('name: [broken\n')
    elif how == 'refused':
        # A pack installed since claims the `dataset` namespace, so the harness is refused.
        (root / '.dk').mkdir(exist_ok=True)
        (root / '.dk/config.yaml').write_text(yaml.safe_dump({'name': 'demo', 'packs': ['dataset']}))
        pack = root / '.dk/packs/dataset/pack.yaml'
        pack.parent.mkdir(parents=True)
        pack.write_text(yaml.safe_dump({'slug': 'dataset', 'commands': [{'name': 'dataset.other'}]}))


@pytest.mark.parametrize('how', ['deleted', 'corrupt', 'refused'])
@pytest.mark.parametrize('stamped', [True, False], ids=['stamped', 'unstamped'])
def test_an_app_run_whose_harness_is_gone_is_still_withheld_and_counted(tmp_path, monkeypatch, how, stamped):
    from dkify.command_registry import (APP_COMMAND_LOCAL_ONLY, OWNER_STAMP, Registry,
                                        UNOWNED_COMMAND_LOCAL_ONLY)
    from dkify.ledger import Ledger
    from tests.app_harness_fixtures import make_harness

    setup(monkeypatch)
    monkeypatch.setenv('DK_TELEMETRY', '0')
    make_harness(tmp_path, 'dataset')
    run = _app_run()
    if stamped:
        run.result[OWNER_STAMP] = 'app:dataset'
    _harness_gone(tmp_path, how)
    assert Registry.build(tmp_path).resolve('dataset-onboard').owner is None
    monkeypatch.setattr(s, 'project_sync_run', lambda *a, **k: pytest.fail('projected for the wire'))
    Ledger(tmp_path).save(run)
    assert s.enqueue(tmp_path, run, detach=False) is False
    assert _queued(tmp_path) == []
    name = APP_COMMAND_LOCAL_ONLY if stamped else UNOWNED_COMMAND_LOCAL_ONLY
    assert s.withheld(tmp_path) == {name: 1}
    assert s.sync(tmp_path)['withheld_by'] == {name: 1}


def test_a_failed_registry_build_withholds_an_app_run_but_still_sends_core(tmp_path, monkeypatch):
    """`reader_registry` falls back to an empty registry: nothing outside `dk` is sent."""
    from dkify.command_registry import Registry, UNOWNED_COMMAND_LOCAL_ONLY
    from tests.app_harness_fixtures import make_harness

    binding, core = setup(monkeypatch)
    make_harness(tmp_path, 'dataset')
    monkeypatch.setattr(Registry, 'build', classmethod(lambda cls, *a, **k: (_ for _ in ()).throw(OSError('x'))))
    monkeypatch.setattr(Registry, 'core', classmethod(lambda cls, *a, **k: (_ for _ in ()).throw(OSError('x'))))
    assert s.enqueue(tmp_path, _app_run(), detach=False) is False
    assert s._withheld(tmp_path, 'dataset-onboard').name == UNOWNED_COMMAND_LOCAL_ONLY
    assert s.enqueue(tmp_path, core, detach=False) is True
    assert [json.loads(r['payload'])['run']['command'] for r in _queued(tmp_path)] == ['dk-plan']


# ---------- Follow-ups (DKOSPLAT-75): #483 recurrence, #484 recovery ----------
#
# REPRODUCTION THEN REGRESSION. Both arrive (030 T038) carrying `xfail(strict=True)`,
# failing on origin/main b44744d as quoted in plan-480 "Follow-ups (DKOSPLAT-75)". The task
# that makes one pass turns the strict marker into a red suite and takes the marker off:
# T041 for #483, T042 + T043 for #484.

def test_the_stub_converges_a_feature_on_content_hash_change_as_dkos_does():
    """FR-038: the loopback DK-OS upserts a feature by slug when a stored mutation carries
    another `content_hash`, so X→Y→X converges on X — but only when X comes back as a new
    mutation. Re-sending X's first key replays X's receipt and stores nothing, which is
    exactly how #483 left DK-OS at Y."""
    from tests.test_feature_sync import SLUG as FEATURE

    now = utc_now()
    run = project_sync_run(Run(run_id='run-test', command='dk-plan', started_at=now, ended_at=now,
                               outcome='done'), version=2)

    def section(tasks):
        body = {'slug': FEATURE, 'number': 30, 'hashes': {'spec': None, 'plan': None, 'tasks': tasks},
                'graph': None, 'stage_status': None}
        return {**body, 'content_hash': content_hash(body)}

    x, y = section('sha256:' + '0' * 64), section('sha256:' + '1' * 64)
    first_x, then_y = envelope(run, feature=x, version=2), envelope(run, feature=y, version=2)
    dkos_os = DkosRunSync()
    assert dkos_os.feature_hash(FEATURE) is None
    assert dkos_os.store(first_x)[1]['replayed'] is False
    assert dkos_os.feature_hash(FEATURE) == x['content_hash']
    assert dkos_os.store(then_y)[1]['replayed'] is False
    assert dkos_os.feature_hash(FEATURE) == y['content_hash']
    assert dkos_os.store(first_x)[1]['replayed'] is True                     # X's first key: a replay
    assert dkos_os.feature_hash(FEATURE) == y['content_hash']
    assert dkos_os.store({**first_x, 'feature': y})[0] == 409                  # same key, other body
    again = envelope(run, feature=x, version=2, mutation_id=str(uuid4()))
    assert dkos_os.store(again)[1]['replayed'] is False                      # X as a new mutation
    assert dkos_os.feature_hash(FEATURE) == x['content_hash']
    assert dkos_os.store(envelope(run, version=2, mutation_id=str(uuid4())))[0] == 200
    assert dkos_os.feature_hash(FEATURE) == x['content_hash']                # featureless: untouched


def test_a_feature_state_that_returns_to_an_accepted_value_reaches_dkos(tmp_path, monkeypatch):
    """#483 (US-11): a task ticked, synced, then unticked. X and Y were both ACCEPTED, so
    the third save (X again) finds X's key accepted and used to queue nothing — DK-OS stayed
    at Y. The recurrence needs a new key, so DK-OS converges on X; an identical re-save
    after that queues nothing."""
    from tests.test_feature_sync import SLUG as FEATURE
    from tests.test_feature_sync import _feature

    tasks = _feature(tmp_path) / 'tasks.md'
    x_text = tasks.read_text()
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        run.feature = FEATURE
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)                          # X
        assert s.sync(tmp_path) == counts(accepted=1)
        x = json.loads(rows(tmp_path)[0]['payload'])
        tasks.write_text(x_text.replace('- [ ] T002', '- [x] T002'))          # Y: ticked
        assert s.enqueue(tmp_path, run, detach=False)
        assert s.sync(tmp_path) == counts(accepted=1)
        assert dkos_os.feature_hash(FEATURE) != x['feature']['content_hash']
        tasks.write_text(x_text)                                              # X again: unticked
        assert s.enqueue(tmp_path, run, detach=False)
        assert len(rows(tmp_path)) == 3, 'X after an accepted Y queued nothing, so DK-OS stays at Y'
        assert s.sync(tmp_path) == counts(accepted=1)
        latest = json.loads(dkos_os.posts()[-1]['body'])
        assert latest['mutation_id'] != x['mutation_id']
        assert latest['feature'] == x['feature']
        assert dkos_os.feature_hash(FEATURE) == x['feature']['content_hash']
        assert s.enqueue(tmp_path, run, detach=False)                          # identical re-save
        assert len(rows(tmp_path)) == 3
        assert s.sync(tmp_path) == counts()



def test_each_recurrence_gets_its_own_key_and_an_unaccepted_state_is_not_one(tmp_path, monkeypatch):
    """FR-035: a recurrence counts ACCEPTED states only. X, then Y queued but never sent, then
    X again is no recurrence: Y is superseded and nothing new is queued. X, Y, X, Y, X with
    each accepted gives every return a fresh key, and DK-OS ends at the last save."""
    from tests.test_feature_sync import SLUG as FEATURE
    from tests.test_feature_sync import _feature

    tasks = _feature(tmp_path) / 'tasks.md'
    x_text = tasks.read_text()
    y_text = x_text.replace('- [ ] T002', '- [x] T002')
    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        run.feature = FEATURE
        credential(monkeypatch)
        assert s.enqueue(tmp_path, run, detach=False)                          # X, accepted
        assert s.sync(tmp_path) == counts(accepted=1)
        x = json.loads(rows(tmp_path)[0]['payload'])
        tasks.write_text(y_text)
        assert s.enqueue(tmp_path, run, detach=False)                          # Y, never sent
        tasks.write_text(x_text)
        assert s.enqueue(tmp_path, run, detach=False)                          # X: no recurrence
        assert sorted(r['state'] for r in rows(tmp_path)) == ['accepted', 'superseded']
        assert s.sync(tmp_path) == counts()
        keys = {x['mutation_id']}
        for text in (y_text, x_text, y_text, x_text):
            tasks.write_text(text)
            assert s.enqueue(tmp_path, run, detach=False)
            assert s.enqueue(tmp_path, run, detach=False)                      # the same save again
            assert s.sync(tmp_path) == counts(accepted=1)
            keys.add(json.loads(dkos_os.posts()[-1]['body'])['mutation_id'])
        assert len(keys) == 5
        assert dkos_os.feature_hash(FEATURE) == x['feature']['content_hash']
        assert [r['state'] for r in rows(tmp_path)].count('accepted') == 5

def test_sync_recovers_every_finished_run_the_queue_never_saw_exactly_once(tmp_path, monkeypatch):
    """FR-036 (#484): a run in the ledger with no queue row for the bound destination is
    queued by the next `sync` and sent — `recovered: 1` — and the pass after that recovers
    nothing. A run still running, a dry run and a withheld app run are not candidates."""
    from dkify.command_registry import UNOWNED_COMMAND_LOCAL_ONLY
    from dkify.ledger import Ledger

    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        ledger = Ledger(tmp_path)
        monkeypatch.setattr(ledger, '_export_telemetry', lambda run: None)
        ledger.save(run, export=False)                                        # never queued
        ledger.save(Run(run_id='running', command='dk-plan', started_at=utc_now()), export=False)
        ledger.save(Run(run_id='dry', command='dk-auto', started_at=utc_now(), ended_at=utc_now(),
                        outcome='done', dry_run=True), export=False)
        ledger.save(_app_run(), export=False)
        assert s.sync(tmp_path) == {**counts(accepted=1, recovered=1), 'withheld': 1,
                                    'withheld_by': {UNOWNED_COMMAND_LOCAL_ONLY: 1}}
        assert [json.loads(p['body'])['run']['run_id'] for p in dkos_os.posts()] == ['run-test']
        assert s.recover(tmp_path) == 0
        assert s.sync(tmp_path)['recovered'] == 0
        assert len(dkos_os.posts()) == 1


@pytest.mark.parametrize('state', ['discarded', 'superseded'])
def test_recovery_leaves_a_run_alone_once_it_has_any_row_for_this_destination(tmp_path, monkeypatch, state):
    """A discarded or superseded row is a decision already made, not a lost run: `recover`
    never re-queues a run with a row in any state. `enqueue` takes the ledger row `recover` reads
    back and queues the same run as the `Run` would."""
    from dkify.ledger import Ledger
    from dkify.store.runs import load_run

    binding, run = setup(monkeypatch)
    Ledger(tmp_path).save(run, export=False)
    assert s.enqueue(tmp_path, load_run(tmp_path, run.run_id), detach=False)
    from_ledger = json.loads(rows(tmp_path)[0]['payload'])['run']
    assert from_ledger['run_id'] == run.run_id and from_ledger['command'] == 'dk-plan'
    with open_store(tmp_path) as connection:
        connection.execute('UPDATE operational_run_sync SET state=?', (state,))
    assert s.recover(tmp_path) == 0
    assert [r['state'] for r in rows(tmp_path)] == [state]
    monkeypatch.setattr(s, 'load_binding', lambda root, include_pending=False: {**binding, 'org_id': 'org_other'})
    assert s.recover(tmp_path) == 1                                           # another destination: no row


#: A second process that takes the store's write lock and holds it past `busy_timeout` (5 s).
LOCK_HOLDER = '''
import sqlite3, sys, time
connection = sqlite3.connect(sys.argv[1], timeout=30, isolation_level=None)
connection.execute('BEGIN IMMEDIATE')
print('locked', flush=True)
time.sleep(float(sys.argv[2]))
connection.execute('COMMIT')
'''


def test_a_run_saved_while_another_process_holds_the_store_reaches_dkos_once(tmp_path, monkeypatch, capsys):
    """#484 (US-12): the run commits to the ledger, then another process holds `BEGIN
    IMMEDIATE` for longer than `busy_timeout` while `save` enqueues it. The local run is
    kept, stderr names the remedy (the exception class only, [NOLOG]), and the next
    `dkify runs sync` recovers it — sent exactly once, `recovered: 1`, then `recovered: 0`."""
    import subprocess
    import sys

    from dkify.ledger import Ledger
    from dkify.store.db import db_path
    from dkify.store.runs import load_run

    with DkosRunSync() as dkos_os:
        _, run = setup(monkeypatch, api_base=dkos_os.base)
        credential(monkeypatch)
        ledger = Ledger(tmp_path)
        monkeypatch.setattr(ledger, '_export_telemetry', lambda run: None)
        project, holders = ledger._project_saved_run, []

        def then_lock(run_id):                 # after the ledger commit, before the enqueue
            project(run_id)
            holder = subprocess.Popen([sys.executable, '-c', LOCK_HOLDER, str(db_path(tmp_path)), '7'],
                                      stdout=subprocess.PIPE, text=True)
            holders.append(holder)
            assert holder.stdout.readline().strip() == 'locked'

        monkeypatch.setattr(ledger, '_project_saved_run', then_lock)
        ledger.save(run)
        err = capsys.readouterr().err
        assert holders[0].wait(30) == 0
        assert load_run(tmp_path, run.run_id) is not None                      # the local run is kept
        assert ('fleet: operational export is pending (OperationalError); local run retained '
                '— run `dkify runs sync` to send it') in err
        assert 'database is locked' not in err
        assert s.sync(tmp_path) == {**counts(accepted=1), 'recovered': 1}
        assert len(dkos_os.posts()) == 1
        assert s.sync(tmp_path) == {**counts(), 'recovered': 0}
        assert len(dkos_os.posts()) == 1


# ---------- Exit gate (DKOSPLAT-75, 030 T048): negative controls ----------
#
# Each control plants the defect a regression test exists to catch and requires that test
# to fail on it. A test that stays green with its fix taken out proves nothing.

def test_an_envelope_without_the_recurrence_counter_fails_the_x_y_x_test(tmp_path, monkeypatch):
    """#483: without the counter the recurrence is re-enveloped under X's first key, which
    is already accepted, so nothing is queued and DK-OS stays at Y."""
    monkeypatch.setattr(s, 'envelope', lambda *a, recurrence=0, **k: envelope(*a, **k))
    with pytest.raises(AssertionError, match='DK-OS stays at Y'):
        test_a_feature_state_that_returns_to_an_accepted_value_reaches_dkos(tmp_path, monkeypatch)


def test_a_sync_that_skips_the_recovery_pass_fails_the_locked_save_test(tmp_path, monkeypatch, capsys):
    """#484: the run the locked save could not queue is never sent without `recover`."""
    monkeypatch.setattr(s, 'recover', lambda root: 0)
    with pytest.raises(AssertionError, match='recovered'):
        test_a_run_saved_while_another_process_holds_the_store_reaches_dkos_once(tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize('state', ['superseded', 'discarded'])
def test_a_recovery_pass_blind_to_superseded_rows_fails_the_any_row_test(tmp_path, monkeypatch, state):
    """#484: a recovery that skips `superseded` (or `discarded`) rows when it asks "does this
    run have a row?" re-queues a run the queue already decided on."""
    real = s.recover

    def blind(root):                           # the planted defect: rows in `state` are not seen
        with open_store(root) as connection:
            connection.execute("UPDATE operational_run_sync SET binding='hidden:'||binding WHERE state=?",
                               (state,))
        try:
            return real(root)
        finally:
            with open_store(root) as connection:
                connection.execute("UPDATE operational_run_sync SET binding=substr(binding, 8) "
                                   "WHERE binding LIKE 'hidden:%'")

    monkeypatch.setattr(s, 'recover', blind)
    with pytest.raises(AssertionError):
        test_recovery_leaves_a_run_alone_once_it_has_any_row_for_this_destination(tmp_path, monkeypatch, state)
