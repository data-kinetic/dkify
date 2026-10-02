"""ARC admission, process isolation and bounded resource controls. [NOLOG]"""

import json
import marshal
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import threading

import pytest
from tests.test_execution_worker import execution_project as execution_project
from dkify.execution import server
from dkify.execution.resources import Limits, child_environment
from tests.conftest import requires_delegated_execution

#: The per-file ceiling these launcher tests run under. Small enough that a
#: real `.pyc` exceeds it, which is the whole point: a bigger number would
#: let the truncation bug pass unnoticed.
_FILE_LIMIT = 4096


def test_atomic_admission_refuses_without_creating_job(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    monkeypatch.setattr(server.ExecutionStore, "run", lambda *a: None)
    store = server.ExecutionStore(tmp_path / "store")
    barrier = threading.Barrier(8)

    def attempt(number):
        candidate = {**request, "internalRunId": f"job-{number}"}
        barrier.wait()
        try:
            return store.dispatch(candidate, {})
        except server.CapacityUnavailable:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(8))) == 1
    with store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
        payload = json.loads(
            connection.execute("SELECT request FROM jobs").fetchone()[0]
        )
    assert store.dispatch(payload, {}) is False  # duplicate still works while full
    store.cancel(store.key(payload))
    assert store.dispatch({**request, "internalRunId": "next"}, {})


def test_storage_refusal_preserves_empty_ledger(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    store = server.ExecutionStore(tmp_path / "store")
    monkeypatch.setattr(server, "storage_available", lambda *a: False)
    with pytest.raises(server.StorageUnavailable):
        store.dispatch(request, {})
    with store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0


@requires_delegated_execution
def test_http_capacity_and_storage_are_explicit(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    monkeypatch.setattr(server.ExecutionStore, "run", lambda *a: None)
    service = server.make_server(tmp_path / "service", "x" * 32, port=0)
    threading.Thread(target=service.serve_forever, daemon=True).start()

    def send(payload):
        return urlopen(
            Request(
                f"http://127.0.0.1:{service.server_port}/executions/{payload['internalRunId']}/1",
                data=json.dumps({"request": payload}).encode(),
                headers={"Authorization": "Bearer " + "x" * 32},
            )
        )

    try:
        assert send(request).status == 202
        assert send(request).status == 200
        with pytest.raises(HTTPError) as failure:
            send({**request, "internalRunId": "second"})
        assert failure.value.code == 429
        base = f"http://127.0.0.1:{service.server_port}/executions"
        headers = {"Authorization": "Bearer " + "x" * 32}
        urlopen(
            Request(
                f"{base}/{request['internalRunId']}/1", headers=headers, method="DELETE"
            )
        )
        monkeypatch.setattr(server, "storage_available", lambda *a: False)
        with pytest.raises(HTTPError) as failure:
            send({**request, "internalRunId": "second"})
        assert failure.value.code == 507
        with pytest.raises(HTTPError) as missing:
            urlopen(Request(f"{base}/second/1", headers=headers))
        assert missing.value.code == 404
    finally:
        service.shutdown()
        service.server_close()


def test_child_environment_has_no_control_credentials(tmp_path, monkeypatch):
    for key in (
        "ARC_EXECUTION_TOKEN",
        "DOPPLER_TOKEN",
        "DK_API_TOKEN",
        "DATABASE_URL",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.setenv(key, "control-secret")
    env = child_environment(tmp_path, {"OPENAI_API_KEY": "scoped-secret"})
    result = subprocess.check_output(
        [
            sys.executable,
            "-c",
            'import os,json; print(json.dumps({k:k in os.environ for k in ["ARC_EXECUTION_TOKEN","DOPPLER_TOKEN","DK_API_TOKEN","DATABASE_URL","ANTHROPIC_API_KEY","OPENAI_API_KEY"]}))',
        ],
        env=env,
        text=True,
    )
    assert json.loads(result) == {
        **{
            key: False
            for key in (
                "ARC_EXECUTION_TOKEN",
                "DOPPLER_TOKEN",
                "DK_API_TOKEN",
                "DATABASE_URL",
                "ANTHROPIC_API_KEY",
            )
        },
        "OPENAI_API_KEY": True,
    }
    assert env["HOME"] == str(tmp_path / "home")


@requires_delegated_execution
def test_runtime_watchdog_kills_term_ignoring_process(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    original = subprocess.Popen
    children = []

    def spawn(argv, **kwargs):
        child = original(
            [
                sys.executable,
                "-c",
                "import sys; from dkify.execution.process_guard import supervise; "
                "raise SystemExit(supervise([sys.executable, '-c', 'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)']))",
            ],
            **kwargs,
        )
        children.append(child)
        return child

    monkeypatch.setattr(server.subprocess, "Popen", spawn)
    store = server.ExecutionStore(
        tmp_path / "store", limits=replace(Limits(), max_runtime_seconds=1)
    )
    store.dispatch(request, {})
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        result = store.status(store.key(request), 0)
        if result["state"] == "finished":
            break
        time.sleep(0.05)
    assert result["state"] == "finished"
    assert "limit exceeded" in result["result"]["errorMessage"]
    assert children and all(child.poll() is not None for child in children)


@requires_delegated_execution
def test_singleton_server_lock(tmp_path):
    first = server.make_server(tmp_path / "server", "x" * 32, port=0)
    try:
        with pytest.raises(BlockingIOError):
            server.make_server(tmp_path / "server", "x" * 32, port=0)
    finally:
        first.server_close()
    second = server.make_server(tmp_path / "server", "x" * 32, port=0)
    second.server_close()


def test_invalid_limits_fail_closed():
    with pytest.raises(ValueError):
        Limits(max_concurrent=0)
    with pytest.raises(ValueError):
        Limits(max_file_bytes=3 * 1024**3)


def test_file_limit_is_kernel_enforced_in_child(tmp_path):
    target = tmp_path / "oversized"
    # Patches `os.execve` — the call the launcher makes to hand off to the
    # worker with a bytecode-free environment. Standing in for it with a real
    # oversized write is what exercises the *kernel* limit rather than a
    # reimplementation of it.
    code = f"""import os,runpy,sys
sys.argv = ['dkify.execution.limited', '{_FILE_LIMIT}', 'unused']
def write_large_file(*args):
    with open({str(target)!r}, 'wb') as stream:
        stream.write(b'x' * 8192)
os.execve = write_large_file
runpy.run_module('dkify.execution.limited', run_name='__main__')
"""
    # A real write in the launcher process exercises the actual kernel limit.
    result = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True)
    assert result.returncode != 0
    assert target.stat().st_size == _FILE_LIMIT


def test_storage_watchdog_stops_aggregate_growth(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    original = subprocess.Popen
    children = []

    def spawn(argv, **kwargs):
        child = original(
            [
                sys.executable,
                "-c",
                'import os,pathlib,time; p=pathlib.Path(os.environ["TMPDIR"]); '
                '[(p / str(i)).write_bytes(b"x"*4096) for i in range(32)]; time.sleep(30)',
            ],
            **kwargs,
        )
        children.append(child)
        return child

    monkeypatch.setattr(server.subprocess, "Popen", spawn)
    store = server.ExecutionStore(
        tmp_path / "store",
        limits=replace(Limits(), max_job_bytes=65536, max_file_bytes=16384),
    )
    store.dispatch(request, {})
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = store.status(store.key(request), 0)
        if result["state"] == "finished":
            break
        time.sleep(0.05)
    assert result["state"] == "finished"
    assert "limit exceeded" in result["result"]["errorMessage"]
    assert children and all(child.poll() is not None for child in children)


def test_shutdown_stops_child_before_releasing_ownership(
    execution_project, tmp_path, monkeypatch
):
    _, request = execution_project
    original = subprocess.Popen
    children = []

    def spawn(argv, **kwargs):
        child = original(
            [sys.executable, "-c", "import time; time.sleep(30)"], **kwargs
        )
        children.append(child)
        return child

    monkeypatch.setattr(server.subprocess, "Popen", spawn)
    store = server.ExecutionStore(tmp_path / "store")
    store.dispatch(request, {})
    deadline = time.monotonic() + 5
    while not children and time.monotonic() < deadline:
        time.sleep(0.01)
    assert children
    store.close()
    assert children[0].poll() is not None
    with pytest.raises(server.ServiceUnavailable):
        store.dispatch({**request, "internalRunId": "next"}, {})
    reopened = server.ExecutionStore(tmp_path / "store")
    assert reopened.status(store.key(request), 0)["result"]["outcome"] == "interrupted"
    assert reopened.dispatch(request, {}) is False


@requires_delegated_execution
def test_serve_sigterm_closes_cleanly(tmp_path):
    import os
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    directory = tmp_path / "service"
    process = subprocess.Popen(
        [
            sys.executable,
            "-P",
            "-m",
            "dkify.execution",
            "serve",
            "--directory",
            str(directory),
            "--port",
            str(port),
        ],
        env={**os.environ, "ARC_EXECUTION_TOKEN": "x" * 32},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        # Startup only: under -n auto on a 2-core runner, importing the CLI and
        # the check_support() probe took up to 7.7 s here. The SIGTERM wait
        # below stays at 10 s; a clean exit took at most 2.9 s at that load.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process.poll() is not None:
                pytest.fail(
                    f"ARC service exited {process.returncode} during startup: "
                    + process.stderr.read().decode(errors="replace")[-2000:]
                )
            try:
                urlopen(f"http://127.0.0.1:{port}/executions/check/1", timeout=0.5)
            except HTTPError as response:
                assert response.code == 401
                break
            except OSError:
                time.sleep(0.05)
        else:
            pytest.fail("ARC service did not start")
        process.terminate()
        assert process.wait(timeout=10) == 0
        replacement = server.make_server(directory, "x" * 32, port=0)
        replacement.server_close()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


@pytest.mark.parametrize("signum", ["SIGTERM", "SIGINT"])
def test_stop_signal_is_not_lost_when_delivered_inside_a_swallowing_callback(signum):
    """SIGTERM and SIGINT must stop the server wherever the main thread happens to be.

    Python runs a signal handler at the next bytecode boundary in the main
    thread, and that can be inside a weakref callback or a `__del__`. The
    release-run hang (#485) caught it in `WeakSet._remove` for
    `threading._dangling`, as a finished handler thread was collected. An
    exception raised there is printed as "Exception ignored in ..." and
    discarded. A handler that stops the server by raising `KeyboardInterrupt`
    therefore loses the signal, and `serve_forever` polls on indefinitely.

    This delivers a real signal, in the main thread, from inside a weakref
    callback on the serve loop. It does not depend on timing or load.
    """
    import signal
    import weakref
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    number = getattr(signal, signum)
    closed = threading.Event()
    delivered = threading.Event()

    class Tracked:
        pass

    class Probe(ThreadingHTTPServer):
        def service_actions(self):
            if not delivered.is_set():
                delivered.set()
                doomed = Tracked()
                # Keep the ref alive: a callback only fires if its ref outlives the referent.
                ref = weakref.ref(doomed, lambda _: signal.raise_signal(number))
                del doomed
                assert ref() is None

        def server_close(self):
            super().server_close()
            closed.set()

    probe = Probe(("127.0.0.1", 0), BaseHTTPRequestHandler)
    previous = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)}

    def safety_net():
        # Before the fix the signal is swallowed; do not hang the suite on it.
        if not closed.wait(10):
            probe.shutdown()

    net = threading.Thread(target=safety_net, daemon=True)
    started = time.monotonic()
    net.start()
    server.run_until_terminated(probe)
    elapsed = time.monotonic() - started
    net.join(timeout=15)

    assert delivered.is_set()
    assert closed.is_set()
    assert elapsed < 5, f"{signum} was lost; stopped only by the safety net after {elapsed:.1f}s"
    assert {n: signal.getsignal(n) for n in previous} == previous
    assert not [t for t in threading.enumerate() if t.name == "arc-sigterm"]


def test_inherited_sigint_ignore_is_respected():
    """Under nohup or `serve &` from a script, SIGINT is SIG_IGN and must not stop ARC.

    Only SIGTERM stops it then, and SIG_IGN is still in place afterwards.
    """
    import signal
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    calls = []

    class Probe(ThreadingHTTPServer):
        def service_actions(self):
            calls.append(True)
            if len(calls) == 1:
                signal.raise_signal(signal.SIGINT)
            elif len(calls) == 3:
                signal.raise_signal(signal.SIGTERM)

    probe = Probe(("127.0.0.1", 0), BaseHTTPRequestHandler)
    original = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        timer = threading.Timer(15, probe.shutdown)  # safety net only
        timer.start()
        try:
            server.run_until_terminated(probe)
        finally:
            timer.cancel()
        assert len(calls) >= 3, "SIGINT stopped the server despite SIG_IGN"
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, original)


def test_handlers_installed_outside_python_do_not_break_shutdown(monkeypatch):
    """A C extension's handler reads back as None, which signal.signal cannot restore.

    ARC must still stop on SIGTERM, leave SIGINT alone, and never raise TypeError.
    """
    import signal
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    real_signal, real_getsignal = signal.signal, signal.getsignal
    installed = []

    def fake_signal(signum, handler):
        installed.append((signum, handler))
        real_signal(signum, handler)
        return None  # what CPython reports for a handler it did not install

    def fake_getsignal(signum):
        return None if signum == signal.SIGINT else real_getsignal(signum)

    class Probe(ThreadingHTTPServer):
        def service_actions(self):
            signal.raise_signal(signal.SIGTERM)

    probe = Probe(("127.0.0.1", 0), BaseHTTPRequestHandler)
    original = real_getsignal(signal.SIGTERM)
    monkeypatch.setattr(signal, "signal", fake_signal)
    monkeypatch.setattr(signal, "getsignal", fake_getsignal)
    try:
        server.run_until_terminated(probe)
    finally:
        real_signal(signal.SIGTERM, original)
    assert [signum for signum, _ in installed] == [signal.SIGTERM]


def test_serve_loop_failure_releases_the_signal_waiter():
    """An in-process caller must not leak the waiter when serving ends without a signal."""
    import signal
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    shutdowns = []

    class Failing(ThreadingHTTPServer):
        def service_actions(self):
            raise RuntimeError("serve loop failed")

        def shutdown(self):
            shutdowns.append(True)
            super().shutdown()

    failing = Failing(("127.0.0.1", 0), BaseHTTPRequestHandler)
    previous = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)}

    with pytest.raises(RuntimeError, match="serve loop failed"):
        server.run_until_terminated(failing)

    assert not [t for t in threading.enumerate() if t.name == "arc-sigterm"]
    assert shutdowns == []  # already stopped: the waiter must not call shutdown()
    assert {n: signal.getsignal(n) for n in previous} == previous


def test_limited_launcher_leaves_no_truncated_bytecode(tmp_path):
    """The file limit must not reach the interpreter's bytecode cache.

    `RLIMIT_FSIZE` is inherited, and so is CPython's habit of caching bytecode.
    A worker started under the limit imports dkify, typer, rich and their
    dependencies, and every `.pyc` written for them is truncated at the limit —
    into the *shared* site-packages, not a private cache. The write succeeds
    silently. The next process to import one dies with
    `EOFError: marshal data too short`, and the corruption outlives the run: it
    is on disk until somebody deletes `__pycache__`.

    Before the fix, this exact invocation truncated 84 files, every one of them
    exactly `limit` bytes, while the launcher itself exited 0. That is the worst
    shape a defect can have — the thing that causes the damage passes, and the
    failures land on unrelated tests later in the session and in every session
    afterwards.

    `PYTHONPYCACHEPREFIX` redirects caching into `tmp_path`, so this test can
    assert on what the worker writes without touching (or depending on) the real
    venv. The assertion is *no corrupt bytecode*, not *no bytecode*: the
    launcher process writes legitimate, complete `.pyc` for its own imports
    before it ever sets the limit, and suppressing those is not the fix.
    """
    cache = tmp_path / "pycache"
    env = child_environment(tmp_path, {})
    env["PYTHONPYCACHEPREFIX"] = str(cache)

    result = subprocess.run(
        [sys.executable, "-P", "-m", "dkify.execution.limited", str(_FILE_LIMIT), "--help"],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    truncated = []
    for path in cache.rglob("*.pyc"):
        blob = path.read_bytes()
        try:
            marshal.loads(blob[16:])
        except Exception:
            truncated.append((path.name, len(blob)))

    assert not truncated, (
        f"the worker wrote {len(truncated)} unreadable .pyc under RLIMIT_FSIZE="
        f"{_FILE_LIMIT}; first few: {sorted(truncated)[:5]}"
    )


def test_limited_launcher_resolves_installed_harness_despite_cwd_shadow(tmp_path):
    (tmp_path / "dkify.py").write_text('raise RuntimeError("checkout shadow imported")')
    result = subprocess.run(
        [sys.executable, "-P", "-m", "dkify.execution.limited", str(_FILE_LIMIT), "--help"],
        env=child_environment(tmp_path, {}),
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "Pinned local and hosted execution worker" in result.stdout


def test_usage_tolerates_descendant_removed_before_descent(tmp_path, monkeypatch):
    import os
    import shutil
    from pathlib import Path
    from dkify.execution.resources import usage, storage_available

    stable = tmp_path / "retained.bin"
    stable.write_bytes(b"evidence" * 1024)
    transient = tmp_path / "agent-temp"
    transient.mkdir()
    (transient / "temporary").write_text("gone before descent")
    original = os.scandir

    def remove_before_scan(path):
        if not isinstance(path, int) and Path(path) == transient:
            shutil.rmtree(transient)
        return original(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", remove_before_scan)
        total, count = usage(tmp_path)
    assert total >= max(stable.stat().st_size, stable.stat().st_blocks * 512)
    assert count >= 1
    assert stable.read_bytes() == b"evidence" * 1024
    assert not transient.exists()
    # Benign churn must not weaken actual byte-limit enforcement.
    assert not storage_available(
        tmp_path, Limits(max_file_bytes=1, max_job_bytes=1, max_storage_bytes=1)
    )


@pytest.mark.parametrize("error_number", [13, 5])
def test_usage_rejects_unreadable_descendants(tmp_path, monkeypatch, error_number):
    import os
    from pathlib import Path
    from dkify.execution.resources import usage

    child = tmp_path / "unreadable"
    child.mkdir()
    original = os.scandir

    def unreadable(path):
        if not isinstance(path, int) and Path(path) == child:
            raise OSError(error_number, "unreadable", str(child))
        return original(path)

    monkeypatch.setattr(os, "scandir", unreadable)
    with pytest.raises(OSError) as failure:
        usage(tmp_path)
    assert failure.value.errno == error_number


def test_usage_rejects_missing_root(tmp_path):
    from dkify.execution.resources import usage

    with pytest.raises(FileNotFoundError):
        usage(tmp_path / "missing-root")


def test_nested_reviewers_get_trusted_headless_environment(tmp_path, monkeypatch):
    from dkify.execution.server import ALLOWED_CREDENTIALS

    monkeypatch.setenv("CODEX_API_KEY", "unrelated-control-key")
    monkeypatch.setenv("GOOSE_MODE", "interactive")
    monkeypatch.setenv("DISABLE_AUTOUPDATER", "0")
    env = child_environment(tmp_path, {"OPENAI_API_KEY": "scoped-job-key"})
    result = subprocess.check_output(
        [sys.executable, "-c", (
            'import json,os; print(json.dumps({'
            '"same_key":os.environ["CODEX_API_KEY"]==os.environ["OPENAI_API_KEY"],'
            '"goose":os.environ["GOOSE_MODE"],'
            '"updater":os.environ["DISABLE_AUTOUPDATER"]}))'
        )],
        env=env, text=True,
    )
    assert json.loads(result) == {"same_key": True, "goose": "auto", "updater": "1"}
    assert env["CODEX_API_KEY"] == "scoped-job-key"
    assert not {"CODEX_API_KEY", "GOOSE_MODE", "DISABLE_AUTOUPDATER"} & ALLOWED_CREDENTIALS


def test_missing_scoped_openai_key_never_inherits_control_alias(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated-control-openai")
    monkeypatch.setenv("CODEX_API_KEY", "unrelated-control-codex")
    env = child_environment(tmp_path, {"ANTHROPIC_API_KEY": "scoped-anthropic"})
    assert "OPENAI_API_KEY" not in env
    assert "CODEX_API_KEY" not in env
    assert env["GOOSE_MODE"] == "auto"
    assert env["DISABLE_AUTOUPDATER"] == "1"
