"""Durable operational run receipts for explicitly enrolled checkouts. [NOLOG]

This is enrollment's lifecycle synchronization, independent of optional telemetry.
Capture destination once; retry the exact envelope, never adopt a new profile binding.

The destination is DK-OS `POST {api_base}/v1/run-sync` (#480), with the org named by
`X-DKOS-Org` and the envelope's `mutation_id` as its `Idempotency-Key`. A queued row
names its org by the Clerk org id it was captured for; the slug comes from the registered
enrollment for that org and endpoint, and is confirmed by DK-OS before anything is sent
under it.

A row is `pending` until DK-OS acknowledges it (`accepted`, a replayed receipt
included). Rows that are not re-sent on their own are HELD, and each held kind names the
command that clears it:

- `conflicted` — DK-OS holds other bytes under this key (409). Only discarding clears it.
- `rejected` — DK-OS refused these bytes (400). `--retry rejected` re-queues the same
  bytes, for when a later dkify or DK-OS has fixed the disagreement.
- `unconfirmed` — DK-OS answered 200, but dkify could not match the receipt to what it
  sent. Re-sending the same bytes is a replay, so `--retry unconfirmed` is always safe.
- `stranded` — still `pending` in the store, but queued for an org or endpoint other than
  the one this checkout's COMPLETED enrollment names; they drain if it is enrolled with
  that org again. With no completed enrollment (never enrolled, moved, or an enrollment
  that did not finish) nothing is stranded: rows wait, and the remedy is to enroll.

`dkify runs sync --discard <kind>` drops held rows (state `discarded`); `--retry
rejected|unconfirmed` moves them back to `pending` with their bytes unchanged. Both run
in one `BEGIN IMMEDIATE` transaction and change a row only from the state they read, so
a concurrent `runs sync` that has just accepted a row is never overwritten.
"""
from collections.abc import Mapping
from pathlib import Path
import json
import os
import subprocess
import sys
from dkify import auth, dkos
from dkify.credential_store import CredentialStoreError
from dkify.enrollment import load_binding
from dkify.command_registry import OWNER_STAMP
from dkify.run_sync import as_v2, project_sync_run, envelope, content_hash, valid_receipt
from dkify.store.db import open_store

#: DK056's remedy: an enrollment made before #372 has no DK-OS org slug.
REENROLL = 'dkify mesh init --mode on-http && dkify mesh enroll'
#: The scope DK-OS requires for `POST /v1/run-sync`.
SCOPE = 'dkos:runs:write'
HELD = ('conflicted', 'rejected', 'unconfirmed', 'stranded')
RETRYABLE = ('rejected', 'unconfirmed')


def _table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS operational_run_sync (
        id TEXT PRIMARY KEY, binding TEXT NOT NULL, payload TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending', receipt TEXT)''')


def _field(run, name):
    """`name` of a `Run`, or of a ledger row as `store.runs.load_run` returns it."""
    return run.get(name) if isinstance(run, Mapping) else getattr(run, name)


def enqueue(root, run, *, detach=True):
    """Queue `run` (a `Run`, or a ledger row read back by `recover`) for this checkout's
    bound destination. True when it is queued or already was."""
    binding = load_binding(root)
    if not binding or _field(run, 'ended_at') is None or _field(run, 'dry_run'):
        return False
    if _withheld(root, _field(run, 'command'), (_field(run, 'result') or {}).get(OWNER_STAMP)) is not None:
        # App runs stay local (spec 015 FR-029, A002): nothing is projected or queued, so
        # nothing reports a pending export. The ledger row is the record; `sync()` counts
        # it under the named refusal as `withheld`.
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
            feature = feature_section(root, _field(run, 'feature'))
            if feature is not None:
                payload = envelope(projection, binding=bound, version=2, feature=feature)
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            sys.stderr.write(f'fleet: feature section omitted from run sync '
                             f'({type(exc).__name__}: {exc})\n')
    if payload is None:
        payload = envelope(projection, binding=bound, version=2)
    with open_store(Path(root)) as connection:
        _table(connection)
        connection.execute('BEGIN IMMEDIATE')
        verdict = _already_queued(connection, json.dumps(destination), payload)
        if isinstance(verdict, int):
            # X after an accepted Y (#483): X's own key would be replayed and DK-OS would stay
            # at Y, so the recurrence goes out under a key of its own, deduped by that key.
            payload = envelope(projection, binding=bound, version=2, feature=payload.get('feature'),
                               recurrence=verdict)
            verdict = _already_queued(connection, json.dumps(destination), payload)
        if verdict != 'new':
            return True
        connection.execute('INSERT OR IGNORE INTO operational_run_sync(id,binding,payload) VALUES(?,?,?)',
                           (content_hash([destination, payload]), json.dumps(destination), json.dumps(payload)))
    if detach:
        try:
            _spawn_sync(root)
        except OSError:
            sys.stderr.write('fleet: Operational synchronization is pending; run dkify runs sync\n')
    return True


def recover(root):
    """Queue every ended, non-dry-run ledger run that has no row, in any state, for the
    bound destination (#484); the count queued. Idempotent: a recovered run has a row.

    `save` enqueues after the ledger commit, so an enqueue that fails (the store locked
    past `busy_timeout`, a crash in between) leaves a run that nothing would ever send.
    Any row counts as one — a `discarded` or `superseded` run is never re-queued from here.
    Withheld runs are skipped before they are read. One run that cannot be queued is
    named on stderr by its exception class only ([NOLOG]) and does not stop the others.
    """
    from dkify.store.db import db_path
    from dkify.store.runs import load_run
    binding = load_binding(root)
    if not binding or not db_path(Path(root)).exists():
        return 0
    destination = json.dumps({key: binding[key] for key in ('profile', 'org_id', 'api_base')})
    with open_store(Path(root)) as connection:
        _table(connection)
        candidates = connection.execute(
            "SELECT run_id, command, json_extract(payload, ?) AS owner FROM runs "
            "WHERE ended_at IS NOT NULL AND COALESCE(json_extract(payload, '$.dry_run'), 0) != 1 "
            "AND run_id NOT IN (SELECT json_extract(payload, '$.run.run_id') FROM operational_run_sync "
            "WHERE binding=? AND json_extract(payload, '$.run.run_id') IS NOT NULL) ORDER BY rowid",
            (f'$.result.{OWNER_STAMP}', destination)).fetchall()
    recovered = 0
    for row in candidates:
        if _withheld(root, row['command'], row['owner']) is not None:
            continue
        try:
            run = load_run(Path(root), row['run_id'])
            if run is not None and enqueue(root, run, detach=False):
                recovered += 1
        except Exception as exc:  # noqa: BLE001 — one unreadable run must not block the rest
            sys.stderr.write(f"run sync: could not recover {row['run_id']} ({type(exc).__name__})\n")
    return recovered


def _withheld(root, command, owner=None):
    """The named refusal that keeps this run off the wire, or None. Fails closed: see
    `command_registry.wire_refusal`."""
    from dkify.command_registry import reader_registry, wire_refusal
    return wire_refusal(command, reader_registry(Path(root)), owner)


def withheld(root):
    """`{refusal: count}` of finished, non-dry runs in the ledger that are kept local.

    Computed from the ledger rather than from the queue, because a withheld run is never
    queued: this is the only place it is counted. It applies `enqueue`'s rule, stamp
    included, so a run withheld at save time is still counted after its harness is gone.
    """
    from dkify.command_registry import OWNER_STAMP, reader_registry, wire_refusal
    from dkify.store.db import db_path
    if not db_path(Path(root)).exists():
        return {}
    with open_store(Path(root)) as connection:
        rows = connection.execute(
            "SELECT command, json_extract(payload, ?) AS owner, COUNT(*) AS n FROM runs "
            "WHERE ended_at IS NOT NULL AND COALESCE(json_extract(payload, '$.dry_run'), 0) != 1 "
            "GROUP BY command, owner", (f'$.result.{OWNER_STAMP}',)).fetchall()
    registry = reader_registry(Path(root))
    counts = {}
    for row in rows:
        refusal = wire_refusal(row['command'], registry, row['owner'])
        if refusal is not None:
            counts[refusal.name] = counts.get(refusal.name, 0) + row['n']
    return counts


def _already_queued(connection, destination, payload):
    """`'queued'` when this save needs no new row, `'new'` when it does, or the recurrence
    count `n` (an int) when it must be re-enveloped with `recurrence=n` first. Supersedes
    older pending saves of the run, except on a recurrence, which is decided again under
    its own key.

    One key must name one envelope, and one run must not wait under two keys. The latest
    save of a run is what should reach DK-OS, so:

    - a pending row for the same run with another key is older news: it is marked
      `superseded` (DK-OS's upsert converges on the run) — unless it says the same thing
      (a v1 row queued before #480, compared as the v2 it will be sent as), in which case
      it keeps its first key and is enough;
    - the same key already queued for this destination is this save, and needs no row;
      if that row was `superseded` (a run that went X, Y, then X again), it is revived,
      so X — the latest save — is what gets sent;
    - the same key already ACCEPTED is this save only while the latest accepted save of the
      run says the same thing. When a different state was accepted after it (X, Y, both
      accepted, then X again: #483), X's key would be replayed and DK-OS would stay at Y, so
      the answer is the recurrence count — the run's accepted rows for this destination
      (A-005). An identical re-save with no accepted state in between is still deduplicated.
    """
    rows = connection.execute(
        "SELECT rowid, id, state, payload FROM operational_run_sync WHERE binding=? AND "
        "(json_extract(payload,'$.mutation_id')=? OR "
        "(state IN ('pending','superseded') AND json_extract(payload,'$.run.run_id')=?))",
        (destination, payload['mutation_id'], payload['run']['run_id'])).fetchall()
    present, revive, stale, accepted = False, None, [], False
    for row in rows:
        queued = json.loads(row['payload'])
        if queued['mutation_id'] == payload['mutation_id']:
            if row['state'] == 'superseded':
                revive = row['id']
            elif row['state'] == 'accepted':
                accepted = True
            else:
                present = True
            continue
        if row['state'] != 'pending':
            continue
        try:
            upgraded = as_v2(queued)
        except ValueError:
            upgraded = None
        if upgraded and upgraded['run'] == payload['run'] and upgraded.get('feature') == payload.get('feature'):
            present = True
            continue
        stale.append(row['id'])
    if accepted and not present:
        recurrence = _recurrence(connection, destination, payload)
        if recurrence:
            return recurrence
        present = True
    for row_id in stale:
        connection.execute("UPDATE operational_run_sync SET state='superseded' WHERE id=? AND state='pending'", (row_id,))
    if revive and not present:
        connection.execute("UPDATE operational_run_sync SET state='pending' WHERE id=? AND state='superseded'", (revive,))
        present = True
    return 'queued' if present else 'new'


def _says(queued):
    """`(run, feature)` of a stored envelope, compared as the v2 it was or will be sent as."""
    try:
        queued = as_v2(queued)
    except ValueError:
        pass
    return queued['run'], queued.get('feature')


def _recurrence(connection, destination, payload):
    """The count of the run's accepted rows for this destination when the latest of them
    says something other than `payload`, else 0: nothing was accepted in between."""
    accepted = connection.execute(
        "SELECT payload FROM operational_run_sync WHERE binding=? AND state='accepted' AND "
        "json_extract(payload,'$.run.run_id')=? ORDER BY rowid DESC",
        (destination, payload['run']['run_id'])).fetchall()
    if not accepted or _says(json.loads(accepted[0]['payload'])) == _says(payload):
        return 0
    return len(accepted)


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


#: No completed enrollment: rows wait. Never "stranded" — nothing says they belong elsewhere.
UNENROLLED = ('run sync: this checkout has no completed DK-OS enrollment (never enrolled here, moved since, '
              f'or an enrollment that did not finish), so its queued runs wait — run `{REENROLL}`')

_NEXT = {
    'conflicted': 'DK-OS holds other bytes under its key, so it is not re-sent — '
                  '`dkify runs sync --discard conflicted` drops it',
    'rejected': 'DK-OS will not take these bytes, so they are not re-sent — `dkify runs sync --retry rejected` '
                'once dkify or DK-OS is fixed, or `dkify runs sync --discard rejected`',
    'unconfirmed': 'DK-OS answered, but dkify could not match its receipt — `dkify runs sync --retry unconfirmed` '
                   're-sends the same bytes, which DK-OS replays',
}


def _registered(root):
    """This checkout's COMPLETED enrollment, or None — including while one is pending."""
    binding = load_binding(root, include_pending=True)
    return binding if binding and binding.get('state') == 'registered' else None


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
        # DK-OS took it; dkify cannot read the receipt. That is dkify's problem to fix, and
        # never terminal: the same bytes re-sent are a replay.
        return 'unconfirmed', {'error': 'unconfirmed',
                               'reason': 'DK-OS answered 200 with a receipt that does not match the envelope sent'}
    if status == 409:
        return 'conflicted', body if isinstance(body, dict) else {'error': 'conflict'}
    if status == 400:
        return 'rejected', body if isinstance(body, dict) else {'error': 'invalid_request'}
    return None


def sync(root):
    """Drain pending rows to DK-OS.

    First `recover`s every finished ledger run that was never queued (#484). Returns
    counts — `accepted` (this call), `pending`, `stranded`, the totals held as
    `conflicted`, `rejected` and `unconfirmed`, `recovered` (runs `recover` queued) — plus, when there are any, `withheld`
    (finished runs kept local under a named refusal) with `withheld_by` naming each,
    `remedy` (one line per destination that nothing more was sent to) and `held` (`{run_id, state, reason}` for
    each row this call held). Every remedy is also written to stderr.

    A receipt with `replayed: true` is DK-OS answering a mutation it already stored — the
    row is synced. A 409 holds its row as `conflicted`, a 400 as `rejected`, and a 200
    whose receipt dkify cannot match as `unconfirmed`; the other rows keep syncing. A
    401/403 stops this pass for that destination, and its rows stay pending. Rows wait,
    with the enroll remedy, while this checkout has no completed enrollment.
    """
    from dkify.store.db import db_path
    report = {'accepted': 0, 'pending': 0, 'stranded': 0, 'conflicted': 0, 'rejected': 0, 'unconfirmed': 0,
              'recovered': 0}
    if not db_path(Path(root)).exists():
        return report
    report['recovered'] = recover(root)
    kept = withheld(root)
    if kept:
        # Only when there are any, so a report with nothing withheld keeps the bytes the
        # pinned DK-OS run-sync fixture records.
        report['withheld'] = sum(kept.values())
        report['withheld_by'] = kept
    with open_store(Path(root)) as connection:
        _table(connection)
        for state in ('conflicted', 'rejected', 'unconfirmed'):
            report[state] = connection.execute("SELECT COUNT(*) FROM operational_run_sync WHERE state=?",
                                               (state,)).fetchone()[0]
        rows = connection.execute("SELECT id,binding,payload FROM operational_run_sync WHERE state='pending'").fetchall()
    binding = _registered(root)
    slugs, stopped, stranded, remedies, held = {}, set(), {}, [], []
    for row in rows:
        bound, queued = json.loads(row['binding']), json.loads(row['payload'])
        key = _destination(bound)
        if binding is None:
            if UNENROLLED not in remedies:
                remedies.append(UNENROLLED)
            report['pending'] += 1
            continue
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
            sys.stderr.write(f"run sync: {queued['run']['run_id']} {state} ({reason}): {_NEXT[state]}\n")
    for (_, org_id, api_base), count in stranded.items():
        report['stranded'] += count
        remedies.append(f"run sync: {count} run(s) were queued for organization {org_id} at {api_base} — NOT the "
                        f"organization this checkout is enrolled with now ({binding['org_id']} at "
                        f"{binding['api_base']}). Enroll this checkout with {org_id} again to send them, or "
                        f"`dkify runs sync --discard stranded` to drop them")
    for line in remedies:
        sys.stderr.write(line + '\n')
    if remedies:
        report['remedy'] = remedies
    if held:
        report['held'] = held
    return report


def _move(root, kinds, allowed, target):
    """Move held rows of `kinds` to `target`, in one BEGIN IMMEDIATE transaction, each
    only from the state it was read in. Returns `[{run_id, state, reason}]` moved."""
    from dkify.store.db import db_path
    unknown = set(kinds) - set(allowed)
    if unknown:
        raise ValueError(f"cannot move {', '.join(sorted(unknown))}; choose from {', '.join(allowed)}")
    if not db_path(Path(root)).exists():
        return []
    binding = _registered(root)
    if 'stranded' in kinds and binding is None:
        raise ValueError('nothing is stranded without a completed enrollment — these runs are waiting for one; '
                         f'run `{REENROLL}` instead of discarding them')
    moved = []
    with open_store(Path(root)) as connection:
        _table(connection)
        connection.execute('BEGIN IMMEDIATE')
        rows = connection.execute("SELECT id,binding,payload,state,receipt FROM operational_run_sync "
                                  "WHERE state IN ('conflicted','rejected','unconfirmed','pending')").fetchall()
        for row in rows:
            kind = row['state']
            if kind == 'pending':
                if binding is None or _enrolled_with(binding, json.loads(row['binding'])):
                    continue
                kind = 'stranded'
            if kind not in kinds:
                continue
            changed = connection.execute(
                "UPDATE operational_run_sync SET state=?, receipt=? WHERE id=? AND state=?",
                (target, row['receipt'] if target == 'discarded' else None, row['id'], row['state'])).rowcount
            if changed:
                receipt = json.loads(row['receipt']) if row['receipt'] else None
                moved.append({'run_id': json.loads(row['payload'])['run']['run_id'], 'state': kind,
                              'reason': _reason(receipt, kind)})
    return moved


def discard(root, kinds):
    """Drop held rows (`conflicted`, `rejected`, `unconfirmed`, `stranded`): state
    `discarded`, never sent. `stranded` needs a completed enrollment to be stranded from."""
    return {'discarded': _move(root, kinds, HELD, 'discarded')}


def retry(root, kinds):
    """Re-queue `rejected` or `unconfirmed` rows as `pending`, bytes unchanged."""
    return {'retried': _move(root, kinds, RETRYABLE, 'pending')}
