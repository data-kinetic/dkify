"""Opt-in leased local execution; no inbound port or automatic reassignment. [NOLOG]"""
from __future__ import annotations

import fcntl
import json
import os
import selectors
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from dkify import attribution
from dkify.execution.contract import identity, validate
from dkify.release_baseline import installed_identity
from dkify.run_sync import content_hash
from dkify.task_sync import _request


class WorkerError(RuntimeError):
    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError):
        raise WorkerError("Worker receipt contains an invalid identity") from None


def _save(path, data):
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as handle:
        json.dump(data, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _git(root, *args):
    try:
        result = subprocess.run(['git', '-C', str(root), *args], capture_output=True,
                                text=True, timeout=60, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
    except (OSError, subprocess.SubprocessError):
        raise WorkerError("Isolated checkout preparation failed") from None
    if result.returncode:
        raise WorkerError("Isolated checkout preparation failed")
    return result.stdout.strip()


class LocalWorker:
    def __init__(self, root, binding, agents, *, transport=_request, installation=None, state_home=None, require_installation=True):
        self.root = Path(root).resolve()
        self.binding = binding
        self.agents = sorted(set(agents))
        self.transport = transport
        self.installed = installation if installation is not None else installed_identity()
        if require_installation and (self.installed.get('dirty') is not False or not self.installed.get('sha')
                or not self.installed.get('version')):
            raise WorkerError("Local workers require a clean, provenance-identified dkify installation")
        if not self.agents:
            raise WorkerError("Select at least one installed agent")
        key = content_hash([str(self.root), binding['api_base'], binding['profile'],
                            binding['org_id'], binding['repository_id'], binding['workspace_id']])[7:]
        base = Path(state_home or os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state'))
        self.directory = base / 'dkify/workers' / key
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        self.path = self.directory / 'state.json'
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {'worker_key': str(uuid4())}
        self.stop_requested = False
        self.process = None

    @contextmanager
    def lock(self):
        with (self.directory / 'lock').open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise WorkerError("This checkout already has a local worker") from None
            self.ownership_fd = handle.fileno()
            try:
                yield
            finally:
                self.ownership_fd = None
                # Close this descriptor only; an inherited guard may still own
                # the same flock while draining after controller failure.

    def call(self, path, body):
        return self.api_call('fleet/workers/' + path, body)

    def api_call(self, path, body):
        b = self.binding
        status, response = self.transport(b['profile'], b['org_id'], b['api_base'], 'POST',
                                           path, body=body)
        if status not in (200, 201) or not isinstance(response, dict):
            raise WorkerError(f"Worker request unconfirmed (HTTP {status})", status=status)
        return response

    def save(self):
        _save(self.path, self.state)

    def register(self):
        from dkify.execution.process_guard import check_support
        try:
            check_support()
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            raise WorkerError("Delegated execution requires Linux subreaper and pidfd support") from exc
        result = self.call('register', {'worker_key': self.state['worker_key'],
            'workspace_id': self.binding['workspace_id'], 'agents': self.agents, 'installed': self.installed})
        if result.get('schema') != 'dk.worker.receipt.v1':
            raise WorkerError("Invalid worker registration receipt")
        self.worker_id = _uuid(result['worker']['id'])
        policy = result.get('heartbeat', {})
        if policy.get('intervalSeconds') != 30 or policy.get('staleAfterSeconds') != 120:
            raise WorkerError("Unsupported worker lease policy")
        self.state['worker_id'] = self.worker_id
        self.save()
        return result

    def lease_call(self, lease, action, body):
        return self.call(f'{self.worker_id}/leases/{_uuid(lease["id"])}/{action}', body)

    def claim(self):
        result = self.call(f'{self.worker_id}/claim', {})
        if result.get('schema') != 'dk.worker.claim.v1':
            raise WorkerError("Invalid worker claim receipt")
        lease = result.get('lease')
        if lease is None:
            return None
        _uuid(lease['id'])
        request = validate(lease['request'])
        if (request['repositoryId'] != self.binding['repository_id']
                or request['orgId'] != self.binding['org_id']
                or request.get('workspaceId') != self.binding['workspace_id']
                or request['agent'] not in self.agents
                or request['runner'] != {'version': self.installed['version'], 'pin': 'git:' + self.installed['sha']}):
            raise WorkerError("Claim does not match enrolled workspace or installed runner")
        return lease

    def prepare(self, lease):
        request = lease['request']
        checkout = self.directory / ('attempt-' + _uuid(lease['id']))
        # Refuse existing paths: a restarted attempt must never be executed twice.
        if checkout.exists():
            raise WorkerError("Attempt checkout exists; reconcile the previous attempt before retrying")
        _git(self.root, 'clone', '--shared', '--no-checkout', '--local', str(self.root), str(checkout))
        _git(checkout, 'remote', 'set-url', 'origin', request['repositoryUrl'])
        try:
            _git(checkout, 'cat-file', '-e', request['sourceRevision'] + '^{commit}')
        except WorkerError:
            _git(checkout, 'fetch', '--no-tags', 'origin', request['sourceRevision'])
        _git(checkout, 'checkout', '--detach', request['sourceRevision'])
        # D302 keeps `git config` HERE and only here: a detached checkout needs a
        # committer identity of its own. It reads the same source as everything else.
        _name, _email = attribution.name_email(checkout)
        _git(checkout, 'config', 'user.name', _name)
        _git(checkout, 'config', 'user.email', _email)
        return checkout

    def recover(self, lease):
        previous = self.state.get('attempt')
        if not previous:
            return False
        if previous['lease']['id'] != lease['id']:
            raise WorkerError("Previous attempt needs reconciliation; no new execution started")
        if previous.get('result') and (not previous.get('started') or previous.get('protocol_complete')):
            # A terminal receipt may exist even when the acknowledgement or final
            # event was lost. Submit the immutable result first during recovery.
            try:
                self.flush_result(lease)
                return True
            except WorkerError as error:
                if error.status not in (409, 422):
                    raise
                # Expiry/cancellation or an incomplete canonical result is final
                # for this attempt. Preserve submitted bytes with abandonment.
        # A crash after durable start is ambiguous even if it preceded Popen. Never
        # infer success or rerun. Cancellation lets the server retain the evidence.
        receipt = self.lease_call(lease, 'abandon', {})
        if (receipt.get('leaseId') != lease['id']
                or receipt.get('schema') not in ('dk.worker.abandon.receipt.v1', 'dk.worker.result.receipt.v1')):
            raise WorkerError("Interrupted attempt reconciliation is unconfirmed")
        previous['receipt'] = receipt
        self.state['last_attempt'] = previous
        self.state.pop('attempt')
        self.save()
        return True

    def flush(self, lease):
        attempt = self.state['attempt']
        # At most one network operation per loop so a queued event backlog cannot
        # starve lease renewal or process cancellation.
        if attempt.get('events'):
            event = attempt['events'][0]
            receipt = self.lease_call(lease, 'events', {'event': event})
            if receipt.get('accepted') is not True or type(receipt.get('replayed')) is not bool:
                raise WorkerError("Execution event was not acknowledged")
            attempt['events'].pop(0)
            self.save()
            return
        if attempt.get('result'):
            self.flush_result(lease)

    def flush_result(self, lease):
        attempt = self.state['attempt']
        if attempt.get('result'):
            if self.process is not None and (self.process.poll() is None or not attempt.get('protocol_complete')):
                return  # Terminal bytes are provisional until the ownership guard drains.
            receipt = self.lease_call(lease, 'result', {'result': attempt['result']})
            if (receipt.get('schema') != 'dk.worker.result.receipt.v1'
                    or receipt.get('leaseId') != lease['id']
                    or receipt.get('runId') != lease['request']['internalRunId']
                    or receipt.get('resultHash') != content_hash(attempt['result'])):
                raise WorkerError("Execution result receipt does not match submitted evidence")
            attempt['receipt'] = receipt
            self.state['last_attempt'] = attempt
            self.state.pop('attempt')
            self.save()

    def register_session(self, lease):
        attempt = self.state['attempt']
        request = lease['request']
        response = self.api_call('fleet/agent-sessions/register', {
            'session_key': attempt['session_key'], 'workspace_id': self.binding['workspace_id'],
            'agent': request['agent'], 'run_id': request['runId'], 'installed': self.installed})
        session = response.get('session') or {}
        if (response.get('schema') != 'dk.session.receipt.v1'
                or session.get('orgId') != self.binding['org_id']
                or session.get('workspaceId') != self.binding['workspace_id']
                or session.get('sessionKey') != attempt['session_key']
                or session.get('runId') != request['runId']
                or session.get('agent') != request['agent']
                or session.get('state') != 'running'):
            raise WorkerError('Agent session registration is unconfirmed')
        attempt['session_id'] = _uuid(session.get('id'))
        self.save()

    def renew(self, lease):
        response = self.lease_call(lease, 'renew', {})
        if (response.get('leaseId') != lease['id']
                or type(response.get('cancelRequested')) is not bool):
            raise WorkerError("Invalid lease renewal receipt")
        try:
            expiry = datetime.fromisoformat(response['expiresAt'].replace('Z', '+00:00'))
            remaining = (expiry - datetime.now(timezone.utc)).total_seconds()
        except (KeyError, TypeError, ValueError):
            raise WorkerError("Invalid lease expiry receipt") from None
        if response['cancelRequested']:
            return None
        if not 15 < remaining <= 125:
            raise WorkerError("Lease expiry is outside the supported clock window")
        return time.monotonic() + min(105, remaining - 15)

    def terminate(self):
        from dkify.execution.resources import stop_process
        stop_process(self.process)

    def execute(self, lease):
        if self.recover(lease):
            return
        # Persist ownership before checkout I/O: even a preparation crash must
        # reconcile this lease instead of attempting the same checkout again.
        self.state['attempt'] = {'lease': lease, 'events': [], 'started': False,
                                 'session_key': str(uuid4())}
        self.save()
        # Renew after preparation too, before launching a potentially expensive agent.
        checkout = self.prepare(lease)
        initial_deadline = self.renew(lease)
        if initial_deadline is None:
            raise WorkerError("Attempt cancelled before execution")
        self.state['attempt'].update({'checkout': str(checkout), 'started': True})
        self.save()
        request_path = self.directory / ('request-' + _uuid(lease['id']) + '.json')
        _save(request_path, lease['request'])
        read_fd, write_fd = os.pipe()
        env = {**os.environ, 'DK_EXECUTION_RUNNER_PIN': 'git:' + self.installed['sha'],
               'DK_WORKER_WATCHDOG_FD': str(read_fd),
               'DK_EXECUTION_OWNERSHIP_FD': str(self.ownership_fd)}
        # Ensure subprocess imports this installation, never modules in the job repo.
        env['PYTHONPATH'] = str(Path(__file__).resolve().parent.parent)
        deadline = initial_deadline
        renew_at = time.monotonic() + 30
        try:
            self.process = subprocess.Popen([sys.executable, '-P', '-m', 'dkify.local_worker_process', 'run',
                '--request', str(request_path), '--root', str(checkout)], env=env,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
                pass_fds=(read_fd, self.ownership_fd))
            os.close(read_fd)
            read_fd = -1
            os.write(write_fd, (str(deadline) + '\n').encode())
            self.register_session(lease)
            selector = selectors.DefaultSelector()
            selector.register(self.process.stdout, selectors.EVENT_READ)
            buffer = b''
            while True:
                now = time.monotonic()
                if self.stop_requested or now >= deadline:
                    self.terminate()
                    raise WorkerError("Execution stopped before lease expiry; attempt retained for reconciliation")
                if now >= renew_at:
                    try:
                        renewed_deadline = self.renew(lease)
                        if renewed_deadline is None:
                            self.terminate()
                            raise WorkerError("Execution cancelled; attempt retained")
                        deadline = renewed_deadline
                        os.write(write_fd, (str(deadline) + '\n').encode())
                        renew_at = time.monotonic() + 30
                    except WorkerError:
                        renew_at = time.monotonic() + 5
                for key, _ in selector.select(timeout=.25):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    buffer += chunk
                    if len(buffer) > 16 * 1024 * 1024:
                        raise WorkerError("Execution output exceeds protocol limit")
                    while b'\n' in buffer:
                        raw, buffer = buffer.split(b'\n', 1)
                        row = json.loads(raw)
                        if any(row.get(k) != v for k, v in identity(lease['request']).items()):
                            raise WorkerError("Execution output identity mismatch")
                        if row.get('schema') in ('dk.execution.event.v1', 'dk.execution.event.v2'):
                            self.state['attempt']['events'].append(row)
                        elif row.get('schema') in ('dk.execution.result.v1', 'dk.execution.result.v2'):
                            if self.state['attempt'].get('result'):
                                raise WorkerError("Execution emitted more than one terminal result")
                            self.state['attempt']['result'] = row
                        else:
                            raise WorkerError("Execution emitted an unsupported record")
                        self.save()
                if self.process.poll() is not None and not selector.get_map():
                    if buffer or not self.state['attempt'].get('result'):
                        raise WorkerError("Execution ended without a complete terminal record; attempt retained")
                    self.state['attempt']['protocol_complete'] = True
                    self.save()
                try:
                    self.flush(lease)
                except WorkerError:
                    time.sleep(.25)
                if 'attempt' not in self.state:
                    self.terminate()
                    return
        finally:
            self.terminate()
            if read_fd >= 0:
                os.close(read_fd)
            os.close(write_fd)
            self.process = None

    def run(self, *, once=False, poll_seconds=5):
        with self.lock():
            self.register()
            if self.state.get('attempt'):
                self.recover(self.state['attempt']['lease'])
            while not self.stop_requested:
                lease = self.claim()
                if lease:
                    self.execute(lease)
                elif self.state.get('attempt'):
                    raise WorkerError("Server no longer offers the retained attempt; inspect its terminal state before retrying")
                if once:
                    return
                time.sleep(poll_seconds)
