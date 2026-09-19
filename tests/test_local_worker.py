"""Leased worker process, durable restart and isolated checkout evidence. [NOLOG][TESTE]"""
from datetime import datetime, timezone, timedelta
import copy
import importlib.metadata
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from dkify.local_worker import LocalWorker, WorkerError
from dkify.run_sync import content_hash
from tests.test_execution_worker import execution_project, git
from tests.conftest import requires_delegated_execution


@pytest.fixture
def setup_worker(execution_project, tmp_path):
    root, request = execution_project
    request = copy.deepcopy(request)
    workspace = str(uuid4())
    request['workspaceId'] = workspace
    request['runner'] = {'version': importlib.metadata.version('dkify'), 'pin': 'git:' + 'a' * 40}
    binding = {'profile': 'test', 'org_id': request['orgId'], 'api_base': 'https://carbon.invalid',
               'repository_id': request['repositoryId'], 'workspace_id': workspace}
    installation = {'version': request['runner']['version'], 'sha': 'a'*40, 'dirty': False, 'provenance': 'packaged-build'}
    lease = {'id': str(uuid4()), 'expiresAt': '2099-01-01T00:00:00Z', 'request': request}
    worker_id = str(uuid4())
    calls = []
    results = []
    def transport(profile, org, base, method, path, *, body):
        calls.append((path, body))
        if path == 'fleet/agent-sessions/register':
            return 201, {'schema':'dk.session.receipt.v1','session':{'id':str(uuid4()),
                'orgId':org,'workspaceId':workspace,'sessionKey':body['session_key'],
                'agent':request['agent'],'runId':request['runId'],'state':'running'}}
        if path.endswith('/register'):
            return 201, {'schema': 'dk.worker.receipt.v1', 'worker': {'id': worker_id},
                         'heartbeat': {'intervalSeconds':30, 'staleAfterSeconds':120}}
        if path.endswith('/claim'):
            return 200, {'schema': 'dk.worker.claim.v1', 'lease': lease}
        if path.endswith('/renew'):
            return 200, {'leaseId': lease['id'], 'expiresAt': (datetime.now(timezone.utc)+timedelta(seconds=120)).isoformat(), 'cancelRequested': False}
        if path.endswith('/events'):
            return 200, {'accepted': True, 'replayed':False}
        if path.endswith('/result'):
            results.append(body['result'])
            return 200, {'schema':'dk.worker.result.receipt.v1', 'leaseId':lease['id'],
                         'runId':request['internalRunId'], 'resultHash':content_hash(body['result'])}
        if path.endswith('/abandon'):
            return 200, {'schema':'dk.worker.abandon.receipt.v1', 'leaseId':lease['id']}
        raise AssertionError(path)
    worker = LocalWorker(root, binding, ['goose'], transport=transport,
                         installation=installation, state_home=tmp_path/'state')
    return worker, lease, calls, results


@requires_delegated_execution
def test_real_worker_executes_isolated_checkout_and_receives_terminal_receipt(setup_worker):
    worker, lease, calls, results = setup_worker
    original = git(worker.root, 'rev-parse', 'HEAD')
    (worker.root / 'preexisting.txt').write_text('keep')
    worker.run(once=True)
    assert results[-1]['outcome'] == 'done', results[-1]
    assert results[-1]['gates']
    assert git(worker.root, 'rev-parse', 'HEAD') == original
    assert not (worker.root / 'greeting.txt').exists()
    assert (worker.root / 'preexisting.txt').read_text() == 'keep'
    assert 'attempt' not in worker.state
    checkout = Path(worker.state['last_attempt']['checkout'])
    assert (checkout/'greeting.txt').read_text() == 'hello'
    assert worker.path.stat().st_mode & 0o777 == 0o600
    assert any(path.endswith('/events') for path, _ in calls)
    assert any(path == 'fleet/agent-sessions/register' for path, _ in calls)
    assert worker.state['last_attempt']['session_id']
    assert 'agentSessionId' not in lease['request']  # immutable lease request stays unchanged


@requires_delegated_execution
def test_wrong_repository_or_pin_claim_never_executes(setup_worker):
    worker, lease, _, _ = setup_worker
    worker.register()
    lease['request']['runner']['pin'] = 'git:' + 'b'*40
    with pytest.raises(WorkerError, match='Claim does not match'):
        worker.claim()
    assert not list(worker.directory.glob('attempt-*'))


@requires_delegated_execution
def test_uncertain_started_attempt_abandoned_before_new_claim(setup_worker, monkeypatch):
    worker, lease, calls, _ = setup_worker
    worker.state['attempt'] = {'lease':lease,'events':[],'started':True}
    worker.save()
    monkeypatch.setattr(worker, 'claim', lambda: None)
    worker.run(once=True)
    assert any(path.endswith('/abandon') for path, _ in calls)
    assert 'attempt' not in worker.state
    assert worker.state['last_attempt']['started'] is True


@requires_delegated_execution
def test_durable_result_replayed_without_reexecution(setup_worker, monkeypatch):
    worker, lease, calls, results = setup_worker
    result = {'schema':'dk.execution.result.v1', 'outcome':'done'}
    worker.state['attempt'] = {'lease':lease,'events':[], 'result':result}
    worker.save()
    monkeypatch.setattr(worker, 'claim', lambda: None)
    monkeypatch.setattr(worker, 'prepare', lambda _: pytest.fail('reexecuted'))
    worker.run(once=True)
    assert results == [result]
    assert not any(path.endswith('/abandon') for path, _ in calls)


@requires_delegated_execution
def test_invalid_receipt_retains_result_for_replay(setup_worker):
    worker, lease, _, _ = setup_worker
    worker.register()
    worker.state['attempt'] = {'lease':lease,'events':[], 'result':{'outcome':'done'}}
    worker.transport = lambda *a, **k: (200, {'schema':'dk.worker.result.receipt.v1'})
    with pytest.raises(WorkerError, match='receipt'):
        worker.flush(lease)
    assert worker.state['attempt']['result']


def test_existing_checkout_never_overwritten(setup_worker):
    worker, lease, _, _ = setup_worker
    checkout = worker.prepare(lease)
    (checkout/'valuable.txt').write_text('keep')
    with pytest.raises(WorkerError, match='checkout exists'):
        worker.prepare(lease)
    assert (checkout/'valuable.txt').read_text() == 'keep'


@requires_delegated_execution
def test_watchdog_kills_child_on_supervisor_pipe_close(tmp_path):
    read_fd, write_fd = os.pipe()
    code = ('import os,sys; from dkify.execution.process_guard import supervise; '
            'raise SystemExit(supervise([sys.executable,"-c",'
            '\'import time;print("ready",flush=True);time.sleep(60)\'],'
            'watchdog_fd=int(os.environ["WATCH_FD"])))')
    process = subprocess.Popen([sys.executable,'-c',code], pass_fds=(read_fd,),
            env={**os.environ,'WATCH_FD':str(read_fd)}, start_new_session=True,
            stdout=subprocess.PIPE, text=True)
    os.close(read_fd)
    try:
        os.write(write_fd, (str(time.monotonic()+30)+'\n').encode())
        assert process.stdout.readline().strip() == 'ready'
        os.close(write_fd)
        write_fd = -1
        assert process.wait(timeout=5) == 125
    finally:
        if write_fd >= 0: os.close(write_fd)
        if process.poll() is None: process.kill()


def test_second_worker_cannot_acquire_same_checkout_lock(setup_worker):
    worker, *_ = setup_worker
    with worker.lock():
        with pytest.raises(WorkerError, match='already has'):
            with worker.lock(): pass


@requires_delegated_execution
def test_renewal_requires_matching_identity_and_valid_expiry(setup_worker):
    worker, lease, _, _ = setup_worker
    worker.register()
    for response in [{}, {'leaseId':str(uuid4()),'cancelRequested':False},
            {'leaseId':lease['id'],'cancelRequested':False,'expiresAt':'2099-01-01T00:00:00Z'}]:
        worker.transport = lambda *a, **k: (200,response)
        with pytest.raises(WorkerError): worker.renew(lease)


@requires_delegated_execution
def test_event_backlog_yields_after_one_network_operation(setup_worker):
    worker, lease, calls, _ = setup_worker
    worker.register()
    worker.state['attempt'] = {'lease':lease, 'events':[{'seq':n} for n in range(20)]}
    before=len(calls)
    worker.flush(lease)
    assert len(calls)==before+1
    assert len(worker.state['attempt']['events'])==19


@requires_delegated_execution
def test_preparation_failure_is_durable_and_reconciled(setup_worker, monkeypatch):
    worker, lease, calls, _ = setup_worker
    worker.register()
    def fail(_):
        raise WorkerError('preparation failed')
    monkeypatch.setattr(worker, 'prepare', fail)
    with pytest.raises(WorkerError, match='preparation'):
        worker.execute(lease)
    assert json.loads(worker.path.read_text())['attempt']['started'] is False
    worker.recover(lease)
    assert 'attempt' not in worker.state
    assert any(path.endswith('/abandon') for path, _ in calls)


@requires_delegated_execution
def test_expired_result_backlog_reconciles_without_losing_local_evidence(setup_worker):
    worker, lease, calls, _ = setup_worker
    worker.register()
    result={'outcome':'done'}
    worker.state['attempt']={'lease':lease,'result':result,'events':[{'seq':1}]}
    original=worker.transport
    def transport(*args, **kwargs):
        if args[4].endswith('/result'):
            return 409, None
        return original(*args, **kwargs)
    worker.transport=transport
    worker.recover(lease)
    assert 'attempt' not in worker.state
    assert worker.state['last_attempt']['result']==result
    assert worker.state['last_attempt']['events']==[{'seq':1}]
    assert not any(path.endswith('/events') for path, _ in calls)


@requires_delegated_execution
def test_result_transport_outage_never_abandons(setup_worker):
    worker, lease, calls, _ = setup_worker
    worker.register()
    worker.state['attempt']={'lease':lease,'result':{'outcome':'done'},'events':[]}
    worker.transport=lambda *args, **kwargs:(503,None)
    with pytest.raises(WorkerError): worker.recover(lease)
    assert 'attempt' in worker.state
    assert not any(path.endswith('/abandon') for path, _ in calls)


def test_control_identity_does_not_require_clean_current_installation(setup_worker, tmp_path):
    worker, *_ = setup_worker
    control=LocalWorker(worker.root,worker.binding,['control'],installation={},
                        state_home=tmp_path/'state',require_installation=False)
    assert control.path==worker.path


def test_worker_does_not_register_without_process_ownership(setup_worker, monkeypatch):
    from dkify.execution import process_guard
    worker, _, calls, _ = setup_worker
    def unavailable():
        raise RuntimeError('unsupported ownership primitives')
    monkeypatch.setattr(process_guard, 'check_support', unavailable)
    with pytest.raises(WorkerError, match='Linux subreaper and pidfd'):
        worker.register()
    assert calls == []


@requires_delegated_execution
def test_terminal_result_waits_for_real_guard_exit(setup_worker):
    worker, lease, calls, results = setup_worker
    worker.register()
    result = {'schema':'dk.execution.result.v1', 'outcome':'done'}
    worker.state['attempt'] = {'lease':lease,'events':[], 'result':result}
    # A real still-running ownership boundary models delayed orphan drainage.
    worker.process = subprocess.Popen([sys.executable, '-c', 'import time;time.sleep(.3)'])
    try:
        worker.flush(lease)
        assert results == []
        assert 'attempt' in worker.state
        worker.process.wait(timeout=3)
        worker.flush(lease)
        assert results == []  # Process exit alone does not prove complete wire output.
        worker.state['attempt']['protocol_complete'] = True
        worker.flush(lease)
        assert results == [result]
        assert 'attempt' not in worker.state
    finally:
        if worker.process.poll() is None:worker.process.kill();worker.process.wait()


@requires_delegated_execution
def test_unvalidated_terminal_after_crash_is_abandoned_not_replayed(setup_worker):
    worker, lease, calls, results = setup_worker
    worker.register()
    worker.state['attempt'] = {'lease':lease,'events':[], 'started':True, 'result':{'outcome':'done'}}
    with worker.lock():
        assert worker.recover(lease)
    assert results == []
    assert any(path.endswith('/abandon') for path, _ in calls)


@pytest.mark.parametrize('trailer', ['duplicate', 'partial'])
@requires_delegated_execution
def test_actual_pipe_trailer_prevents_terminal_acknowledgement(setup_worker, monkeypatch, trailer):
    worker, lease, calls, results = setup_worker
    original = subprocess.Popen
    request=lease['request']
    row={'schema':'dk.execution.result.v1', **{k:request[k] for k in ('internalRunId','runId','orgId','attempt')}, 'outcome':'done'}
    text=json.dumps(row)
    suffix=text+'\n' if trailer=='duplicate' else '{"partial":'
    def spawn(argv, **kwargs):
        if 'dkify.local_worker_process' not in argv:
            return original(argv, **kwargs)
        # Real pipe exceeds one read buffer so a terminal can arrive before its trailer.
        code='import sys;sys.stdout.write('+repr(text+'\n'+(' '*70000)+suffix)+');sys.stdout.flush()'
        return original([sys.executable,'-c',code], **kwargs)
    monkeypatch.setattr(subprocess,'Popen',spawn)
    with pytest.raises(WorkerError):worker.run(once=True)
    assert results == []
    assert 'attempt' in worker.state
