"""Durable operational run receipts for explicitly enrolled checkouts. [NOLOG]

This is enrollment's lifecycle synchronization, independent of optional telemetry.
Capture destination once; retry the exact envelope, never adopt a new profile binding.

The destination is DK-OS `POST {api_base}/v1/run-sync` (#480), with the org named by
`X-DKOS-Org` and the envelope's `mutation_id` as its `Idempotency-Key`. A queued row
names its org by the Clerk org id it was captured for; the slug comes from the registered
enrollment for that org and endpoint, and is confirmed by DK-OS before anything is sent
under it.

A row is `pending` until DK-OS acknowledges it (`accepted`, a replayed receipt
included). Rows that can never succeed as they are are HELD, and each held kind names
the command that clears it:

- `conflicted` — DK-OS holds other bytes under this key (409); never re-sent.
- `rejected` — DK-OS refused these bytes (400) or answered with a receipt that does not
  describe them; not re-sent, since only new bytes (a new mutation) could succeed.
- `stranded` — still `pending` in the store, but queued for an org or endpoint this
  checkout is no longer enrolled with; they drain if it is enrolled there again.

`dkify runs sync --discard conflicted|rejected|stranded` drops them (state `discarded`).
"""
from pathlib import Path
import json
import os
import subprocess
import sys
from dkify import auth, dkos
from dkify.credential_store import CredentialStoreError
from dkify.enrollment import load_binding
from dkify.run_sync import as_v2, project_sync_run, envelope, content_hash, valid_receipt
from dkify.store.db import open_store

#: DK056's remedy: an enrollment made before #372 has no DK-OS org slug.
REENROLL = 'dkify mesh init --mode on-http && dkify mesh enroll'
#: The scope DK-OS requires for `POST /v1/run-sync`.
SCOPE = 'dkos:runs:write'
HELD = ('conflicted', 'rejected', 'stranded')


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
    with open_store(Path(root)) as connection:
        _table(connection)
        if _already_queued(connection, json.dumps(destination), payload):
            return True
        connection.execute('INSERT OR IGNORE INTO operational_run_sync(id,binding,payload) VALUES(?,?,?)',
                           (content_hash([destination, payload]), json.dumps(destination), json.dumps(payload)))
    if detach:
        try:
            _spawn_sync(root)
        except OSError:
            sys.stderr.write('fleet: Operational synchronization is pending; run dkify runs sync\n')
    return True


def _already_queued(connection, destination, payload):
    """True when this save needs no new row; supersedes older pending saves of the run.

    One key must name one envelope, and one run must not wait under two keys. So: the
    same `mutation_id` for this destination, in any state, is this save already queued.
    A pending row for the same run that says the same thing — including a v1 row queued
    before #480, compared as the v2 it will be sent as — keeps its key and is enough. A
    pending row for the same run that says something else is older news: it is marked
    `superseded` and the new save is queued; DK-OS's upsert converges on the run.
    """
    rows = connection.execute(
        "SELECT id, state, payload FROM operational_run_sync WHERE binding=? AND "
        "(json_extract(payload,'$.mutation_id')=? OR (state='pending' AND json_extract(payload,'$.run.run_id')=?))",
        (destination, payload['mutation_id'], payload['run']['run_id'])).fetchall()
    superseded = []
    for row in rows:
        queued = json.loads(row['payload'])
        if queued['mutation_id'] == payload['mutation_id']:
            return True
        try:
            upgraded = as_v2(queued)
        except ValueError:
            upgraded = None
        if upgraded and upgraded['run'] == payload['run'] and upgraded.get('feature') == payload.get('feature'):
            return True
        superseded.append(row['id'])
    for row_id in superseded:
        connection.execute("UPDATE operational_run_sync SET state='superseded' WHERE id=? AND state='pending'", (row_id,))
    return False


def _spawn_sync(root):
    # Pin this installed package before imports and exclude the task checkout from
    # Python's implicit path; a repository's dkify.py must never replace our CLI.
    source = str(Path(__file__).resolve().parents[1])
    return subprocess.Popen([sys.executable, '-P', '-m', 'dkify', 'runs', 'sync', '--quiet'], cwd=str(root),
                            env={**os.environ, 'PYTHONPATH': source}, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class _Refused(Exception):
    """Nothing more may be sent to this destination in this pass; the message is the
    one-line remedy. Its rows stay pending."""


def _enrolled_with(binding, bound):
    return (bool(binding) and binding.get('org_id') == bound['org_id']
            and str(binding.get('api_base') or '').rstrip('/') == bound['api_base'].rstrip('/'))


def _slug(binding, bound, credential):
    """The DK-OS slug for a queued row's org, confirmed by DK-OS. Fail closed (#479).

    The row names its org by Clerk id; the registered enrollment for that org and endpoint
    carries the slug. `resolve_org_slug` then holds it to the credential's org — one
    `GET /v1/session` per process, remembered — and anything short of a confirmation
    refuses, so nothing is ever sent under a slug DK-OS has not vouched for.
    """
    if not binding.get('org_slug'):
        raise _Refused(f"run sync: this checkout was enrolled with organization {bound['org_id']} before DK-OS "
                       f"and has no DK-OS org slug — run `{REENROLL}`")
    try:
        return dkos.resolve_org_slug(bound['api_base'], credential.token, clerk_org_id=bound['org_id'],
                                     explicit=binding['org_slug'], api_key=dkos.is_org_api_key(credential))
    except dkos.OrgSlugError as exc:
        raise _Refused(f'run sync: {exc}') from None


def _send(binding, bound, payload, slugs):
    """`(status, body, slug)` from DK-OS for one row; raises `_Refused` when nothing may be
    sent to this destination."""
    try:
        credential = auth.bound_credential(profile=bound['profile'], org_id=bound['org_id'],
                                           api_base=bound['api_base'])
    except CredentialStoreError as exc:
        raise _Refused(f"run sync: no usable credential in profile {bound['profile']!r} ({exc}) — "
                       "run `dkify auth login`") from None
    key = _destination(bound)
    if key not in slugs:
        slugs[key] = _slug(binding, bound, credential)
    status, body = dkos.request(bound['api_base'], credential.token, 'POST', 'run-sync', org_slug=slugs[key],
                                body=payload, idempotency_key=payload['mutation_id'], canonical=True)
    return status, body, slugs[key]


def _denied(status, body, slug):
    """The remedy for a 401/403 from `/v1/run-sync`, with DK-OS's own words."""
    said = [str(body[k]) for k in ('error', 'scope', 'reason') if isinstance(body, dict) and body.get(k)]
    detail = f"HTTP {status}" + (f" {' '.join(said)}" if said else '')
    what = 'rejected the credential' if status == 401 else f'refused run sync for org {slug!r}'
    return (f"run sync: DK-OS {what} ({detail}) — run sync needs scope {SCOPE}: run `dkify auth login`, "
            f"or use an org API key that carries {SCOPE}")


def _reason(body, fallback):
    if isinstance(body, dict):
        for key in ('reason', 'detail', 'error'):
            if isinstance(body.get(key), str) and body[key]:
                return body[key]
    return fallback


def _destination(bound):
    return (bound['profile'], bound['org_id'], bound['api_base'].rstrip('/'))


def _outcome(status, body, payload):
    """`(state, receipt)` for a DK-OS answer; None while the row should stay pending."""
    if status in (200, 201):
        if valid_receipt(body, payload):
            return 'accepted', body
        return 'rejected', {'error': 'invalid_receipt', 'reason': 'the receipt does not describe the envelope sent'}
    if status == 409:
        return 'conflicted', body if isinstance(body, dict) else {'error': 'conflict'}
    if status == 400:
        return 'rejected', body if isinstance(body, dict) else {'error': 'invalid_request'}
    return None


def sync(root):
    """Drain pending rows to DK-OS.

    Returns counts — `accepted` (this call), `pending`, `stranded`, and the totals held as
    `conflicted` and `rejected` — plus, when there are any, `remedy` (one line per
    destination that nothing more was sent to) and `held` (`{run_id, state, reason}` for
    each row this call conflicted or rejected). Every remedy is also written to stderr.

    A receipt with `replayed: true` is DK-OS answering a mutation it already stored — the
    row is synced. A 409 is final for its row (`conflicted`), as is a 400 or a receipt
    that does not describe the bytes sent (`rejected`); the other rows keep syncing. A
    401/403 stops this pass for that destination, and its rows stay pending.
    """
    from dkify.store.db import db_path
    report = {'accepted': 0, 'pending': 0, 'stranded': 0, 'conflicted': 0, 'rejected': 0}
    if not db_path(Path(root)).exists():
        return report
    with open_store(Path(root)) as connection:
        _table(connection)
        for state in ('conflicted', 'rejected'):
            report[state] = connection.execute("SELECT COUNT(*) FROM operational_run_sync WHERE state=?",
                                               (state,)).fetchone()[0]
        rows = connection.execute("SELECT id,binding,payload FROM operational_run_sync WHERE state='pending'").fetchall()
    binding = load_binding(root)
    slugs, stopped, stranded, remedies, held = {}, set(), {}, [], []
    for row in rows:
        bound, queued = json.loads(row['binding']), json.loads(row['payload'])
        key = _destination(bound)
        if not _enrolled_with(binding, bound):
            stranded[key] = stranded.get(key, 0) + 1
            continue
        if key in stopped:
            report['pending'] += 1
            continue
        try:
            payload = as_v2(queued)
        except ValueError as exc:
            outcome = 'rejected', {'error': 'unsendable', 'reason': str(exc)}
        else:
            if payload != queued:
                # A row queued as v1 goes out as v2 under the same key. The row is updated
                # first, so its receipt describes the bytes that were actually sent.
                with open_store(Path(root)) as connection:
                    connection.execute("UPDATE operational_run_sync SET payload=? WHERE id=? AND state='pending'",
                                       (json.dumps(payload), row['id']))
            try:
                status, body, slug = _send(binding, bound, payload, slugs)
            except _Refused as exc:
                stopped.add(key)
                remedies.append(str(exc))
                report['pending'] += 1
                continue
            except Exception:  # noqa: BLE001 — anything else is transient: retry next pass
                report['pending'] += 1
                continue
            if status in (401, 403):
                stopped.add(key)
                remedies.append(_denied(status, body, slug))
                report['pending'] += 1
                continue
            outcome = _outcome(status, body, payload)
            if outcome is None:
                report['pending'] += 1
                continue
        state, receipt = outcome
        with open_store(Path(root)) as connection:
            connection.execute("UPDATE operational_run_sync SET state=?,receipt=? WHERE id=? AND state='pending'",
                               (state, json.dumps(receipt), row['id']))
        report[state] += 1
        if state != 'accepted':
            reason = _reason(receipt, state)
            held.append({'run_id': queued['run']['run_id'], 'state': state, 'reason': reason})
            what = ('DK-OS holds other bytes under its key' if state == 'conflicted'
                    else 'DK-OS will not take these bytes')
            sys.stderr.write(f"run sync: {queued['run']['run_id']} {state} ({reason}): {what}, so it is not "
                             f"re-sent — `dkify runs sync --discard {state}` drops it\n")
    for (_, org_id, api_base), count in stranded.items():
        report['stranded'] += count
        remedies.append(f"run sync: {count} run(s) queued for organization {org_id} at {api_base}, which this "
                        f"checkout is not enrolled with — enroll it there again to send them, or "
                        f"`dkify runs sync --discard stranded` to drop them")
    for line in remedies:
        sys.stderr.write(line + '\n')
    if remedies:
        report['remedy'] = remedies
    if held:
        report['held'] = held
    return report


def discard(root, kinds):
    """Drop held rows of the given kinds (`conflicted`, `rejected`, `stranded`): their
    state becomes `discarded` and they are never sent. Returns what was dropped."""
    from dkify.store.db import db_path
    unknown = set(kinds) - set(HELD)
    if unknown:
        raise ValueError(f"cannot discard {', '.join(sorted(unknown))}; choose from {', '.join(HELD)}")
    dropped = []
    if not db_path(Path(root)).exists():
        return {'discarded': dropped}
    binding = load_binding(root)
    with open_store(Path(root)) as connection:
        _table(connection)
        rows = connection.execute("SELECT id,binding,payload,state,receipt FROM operational_run_sync "
                                  "WHERE state IN ('conflicted','rejected','pending')").fetchall()
        for row in rows:
            kind = row['state']
            if kind == 'pending':
                if _enrolled_with(binding, json.loads(row['binding'])):
                    continue
                kind = 'stranded'
            if kind not in kinds:
                continue
            connection.execute("UPDATE operational_run_sync SET state='discarded' WHERE id=?", (row['id'],))
            receipt = json.loads(row['receipt']) if row['receipt'] else None
            dropped.append({'run_id': json.loads(row['payload'])['run']['run_id'], 'state': kind,
                            'reason': _reason(receipt, kind)})
    return {'discarded': dropped}
