"""Durable operational run receipts for explicitly enrolled checkouts. [NOLOG]

This is enrollment's lifecycle synchronization, independent of optional telemetry.
Capture destination once; retry the exact envelope, never adopt a new profile binding.

The destination is DK-OS `POST {api_base}/v1/run-sync` (#480), with the org named by
`X-DKOS-Org` and the envelope's `mutation_id` as its `Idempotency-Key`. A queued row
names its org by the Clerk org id it was captured for; the slug comes from the registered
enrollment for that org and endpoint, and is confirmed by DK-OS before anything is sent
under it. A row with no confirmable slug stays pending and says how to fix it.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
from dkify import auth, dkos
from dkify.enrollment import load_binding
from dkify.run_sync import as_v2, project_sync_run, envelope, content_hash, valid_receipt
from dkify.store.db import open_store

#: DK056's remedy: an enrollment made before #372 has no DK-OS org slug.
REENROLL = 'dkify mesh init --mode on-http && dkify mesh enroll'


def _table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS operational_run_sync (
        id TEXT PRIMARY KEY, binding TEXT NOT NULL, payload TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending', receipt TEXT)''')


def enqueue(root, run, *, detach=True):
    binding = load_binding(root)
    if not binding or run.ended_at is None or run.dry_run:
        return False
    # DK-OS's /v1/run-sync accepts only v2 (#480). The `feature` section goes only where
    # enrollment recorded that the destination advertises it (`runSyncFeature`, #400).
    feature_accepted = binding.get('run_sync') == 'dk.run.sync.v2'
    projection = project_sync_run(run, version=2)
    if projection.get('repository_id') not in (None, binding['repository_id']):
        return False
    projection['repository_id'] = binding['repository_id']
    projection['workspace_id'] = projection.get('workspace_id') or binding['workspace_id']
    destination = {key: binding[key] for key in ('profile', 'org_id', 'api_base')}
    bound = f"{binding['api_base']}|{binding['org_id']}|{binding['profile']}"
    payload = None
    if feature_accepted:
        # The run is the evidence; the feature snapshot is context. Building OR validating
        # the section may fail in any way (a parser bug, a pathological graph), and losing
        # the second must never lose the first, so every failure falls back to the bare run.
        try:
            from dkify.feature_sync import feature_section
            feature = feature_section(root, run.feature)
            if feature is not None:
                payload = envelope(projection, binding=bound, version=2, feature=feature)
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            sys.stderr.write(f'fleet: feature section omitted from run sync '
                             f'({type(exc).__name__}: {exc})\n')
    if payload is None:
        payload = envelope(projection, binding=bound, version=2)
    identity = content_hash([destination, payload])
    with open_store(Path(root)) as connection:
        _table(connection)
        connection.execute('INSERT OR IGNORE INTO operational_run_sync(id,binding,payload) VALUES(?,?,?)',
                           (identity, json.dumps(destination), json.dumps(payload)))
    if detach:
        try:
            _spawn_sync(root)
        except OSError:
            sys.stderr.write('fleet: Operational synchronization is pending; run dkify runs sync\n')
    return True


def _spawn_sync(root):
    # Pin this installed package before imports and exclude the task checkout from
    # Python's implicit path; a repository's dkify.py must never replace our CLI.
    source = str(Path(__file__).resolve().parents[1])
    return subprocess.Popen([sys.executable, '-P', '-m', 'dkify', 'runs', 'sync', '--quiet'], cwd=str(root),
                            env={**os.environ, 'PYTHONPATH': source}, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class _Refused(Exception):
    """No slug may be used for this destination; the message is the one-line remedy."""


def _slug(root, bound, credential):
    """The DK-OS slug for a queued row's org, confirmed by DK-OS. Fail closed (#479).

    The row names its org by Clerk id; the registered enrollment for that org and endpoint
    carries the slug. `resolve_org_slug` then holds it to the credential's org — one
    `GET /v1/session` per process, remembered — and anything short of a confirmation
    refuses, so nothing is ever sent under a slug DK-OS has not vouched for.
    """
    binding = load_binding(root) or {}
    same = (binding.get('org_id') == bound['org_id']
            and str(binding.get('api_base') or '').rstrip('/') == bound['api_base'].rstrip('/'))
    slug = binding.get('org_slug') if same else None
    if not slug:
        raise _Refused(f"run sync: no DK-OS org slug for organization {bound['org_id']} (enrolled before DK-OS, "
                       f"or not enrolled here) — run `{REENROLL}`")
    try:
        return dkos.resolve_org_slug(bound['api_base'], credential.token, clerk_org_id=bound['org_id'],
                                     explicit=slug, api_key=dkos.is_org_api_key(credential))
    except dkos.OrgSlugError as exc:
        raise _Refused(f'run sync: {exc}') from None


def _send(root, bound, payload, slugs):
    """`(status, body)` from DK-OS for one row. Raises `_Refused`, or the credential's error."""
    key = (bound['profile'], bound['org_id'], bound['api_base'].rstrip('/'))
    credential = auth.bound_credential(profile=bound['profile'], org_id=bound['org_id'], api_base=bound['api_base'])
    if key not in slugs:
        try:
            slugs[key] = _slug(root, bound, credential)
        except _Refused as exc:
            slugs[key] = exc
    if isinstance(slugs[key], _Refused):
        raise slugs[key]
    return dkos.request(bound['api_base'], credential.token, 'POST', 'run-sync', org_slug=slugs[key],
                        body=payload, idempotency_key=payload['mutation_id'], canonical=True)


def _conflict(receipt):
    reason = receipt.get('reason') if isinstance(receipt, dict) else None
    return reason if isinstance(reason, str) and reason else 'HTTP 409'


def sync(root):
    """Drain pending rows to DK-OS: `{accepted, pending, conflicted}`, plus `remedy` (one
    line per refused destination) and `conflicts` (`{run_id, reason}` for each row this
    call found conflicted) when there are any.

    A receipt with `replayed: true` is DK-OS answering a mutation it already stored — the
    row is synced, not failed. A 409 is final for its row: it is marked `conflicted` with
    DK-OS's reason (`idempotency_key_reused`: this key was stored with other bytes) and is
    never sent again; the other rows keep syncing.
    """
    from dkify.store.db import db_path
    report = {'accepted': 0, 'pending': 0, 'conflicted': 0}
    if not db_path(Path(root)).exists():
        return report
    with open_store(Path(root)) as connection:
        _table(connection)
        report["conflicted"] = connection.execute("SELECT COUNT(*) FROM operational_run_sync WHERE state='conflicted'").fetchone()[0]
        rows = connection.execute("SELECT id,binding,payload FROM operational_run_sync WHERE state='pending'").fetchall()
    slugs, remedies, conflicts = {}, [], []
    for row in rows:
        bound, queued = json.loads(row['binding']), json.loads(row['payload'])
        try:
            payload = as_v2(queued)
            if payload != queued:
                # A row queued as v1 goes out as v2 under the same key. The row is updated
                # first, so its receipt describes the bytes that were actually sent.
                with open_store(Path(root)) as connection:
                    connection.execute("UPDATE operational_run_sync SET payload=? WHERE id=? AND state='pending'",
                                       (json.dumps(payload), row['id']))
            status, receipt = _send(root, bound, payload, slugs)
        except _Refused as exc:
            if str(exc) not in remedies:
                remedies.append(str(exc))
            report['pending'] += 1
            continue
        except Exception:
            report['pending'] += 1
            continue
        if status in (200, 201) and valid_receipt(receipt, payload):
            state = 'accepted'
        elif status == 409:
            state = 'conflicted'
            conflicts.append({'run_id': payload['run']['run_id'], 'reason': _conflict(receipt)})
            sys.stderr.write(f"run sync: {payload['run']['run_id']} conflicted ({conflicts[-1]['reason']}); "
                             "it is not retried\n")
        else:
            report['pending'] += 1
            continue
        with open_store(Path(root)) as connection:
            connection.execute("UPDATE operational_run_sync SET state=?,receipt=? WHERE id=? AND state='pending'",
                               (state, json.dumps(receipt), row['id']))
        report[state] += 1
    for line in remedies:
        sys.stderr.write(line + '\n')
    if remedies:
        report['remedy'] = remedies
    if conflicts:
        report['conflicts'] = conflicts
    return report
