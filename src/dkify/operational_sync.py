"""Durable operational run receipts for explicitly enrolled checkouts. [NOLOG]

This is enrollment's lifecycle synchronization, independent of optional telemetry.
Capture destination once; retry the exact envelope, never adopt a new profile binding.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
from dkify.enrollment import load_binding
from dkify.run_sync import project_sync_run, envelope, content_hash, valid_receipt
from dkify.store.db import open_store
from dkify.task_sync import _request


def _table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS operational_run_sync (
        id TEXT PRIMARY KEY, binding TEXT NOT NULL, payload TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending', receipt TEXT)''')


def enqueue(root, run, *, detach=True):
    binding = load_binding(root)
    if not binding or run.ended_at is None or run.dry_run:
        return False
    # v2 + `feature` only where enrollment recorded that the destination accepts it (#400);
    # a binding from before that stays on v1, byte-for-byte what it sent before.
    version = 2 if binding.get('run_sync') == 'dk.run.sync.v2' else 1
    projection = project_sync_run(run, version=version)
    if projection.get('repository_id') not in (None, binding['repository_id']):
        return False
    projection['repository_id'] = binding['repository_id']
    projection['workspace_id'] = projection.get('workspace_id') or binding['workspace_id']
    destination = {key: binding[key] for key in ('profile', 'org_id', 'api_base')}
    bound = f"{binding['api_base']}|{binding['org_id']}|{binding['profile']}"
    payload = None
    if version == 2:
        # The run is the evidence; the feature snapshot is context. Building OR validating
        # the section may fail in any way (a parser bug, a pathological graph), and losing
        # the second must never lose the first, so every failure falls back to the bare run.
        try:
            from dkify.feature_sync import feature_section
            feature = feature_section(root, run.feature)
            if feature is not None:
                payload = envelope(projection, binding=bound, version=version, feature=feature)
        except Exception as exc:  # noqa: BLE001 — best effort by contract
            sys.stderr.write(f'fleet: feature section omitted from run sync '
                             f'({type(exc).__name__}: {exc})\n')
    if payload is None:
        payload = envelope(projection, binding=bound, version=version)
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


def sync(root):
    from dkify.store.db import db_path
    report = {'accepted': 0, 'pending': 0, 'conflicted': 0}
    if not db_path(Path(root)).exists():
        return report
    with open_store(Path(root)) as connection:
        _table(connection)
        report["conflicted"] = connection.execute("SELECT COUNT(*) FROM operational_run_sync WHERE state='conflicted'").fetchone()[0]
        rows = connection.execute("SELECT id,binding,payload FROM operational_run_sync WHERE state='pending'").fetchall()
    for row in rows:
        bound, payload = json.loads(row['binding']), json.loads(row['payload'])
        try:
            status, receipt = _request(bound['profile'], bound['org_id'], bound['api_base'], 'POST', 'runs/sync', body=payload,
                                       idempotency_key=payload['mutation_id'])
        except Exception:
            report['pending'] += 1
            continue
        if status in (200, 201) and valid_receipt(receipt, payload):
            state = 'accepted'
        elif status == 409:
            state = 'conflicted'
        else:
            report['pending'] += 1
            continue
        with open_store(Path(root)) as connection:
            connection.execute("UPDATE operational_run_sync SET state=?,receipt=? WHERE id=? AND state='pending'",
                               (state, json.dumps(receipt), row['id']))
        report[state] += 1
    return report
