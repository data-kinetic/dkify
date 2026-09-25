"""The execution worker posts its events and result to DK-OS ingest (#403). [TESTE] [NOLOG]

Every test talks to a local HTTP server on 127.0.0.1; nothing leaves the machine.
`execute` is replaced with a stub that emits a known number of events, so what is under
test is `run_stdio`'s transport, not the engine behind it.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from dkify.execution import poster as poster_module
from dkify.execution import worker
from dkify.schemas import build_all

#: dk.execution.result.v2 as DK-OS pins it: the export before #403 added `deliveryError`.
PRE_403_RESULT_SCHEMA = Path(__file__).parent / "fixtures" / "dk.execution.result.v2.pre-403.json"

TOKEN = "dkit_" + "s3cr3tT0k3n" * 4

REQUEST = {
    "schema": "dk.execution.v2",
    "internalRunId": "00000000-0000-4000-8000-000000000001",
    "runId": "run-1",
    "orgId": "00000000-0000-4000-8000-000000000002",
    "attempt": 1,
    "repositoryId": "repo",
    "agent": "goose",
    "command": "dk-plan",
}


class Ingest:
    """A stub of DK-OS's two ingest routes, scripted per route."""

    def __init__(self):
        self.requests: list[dict] = []
        self.scripts: dict[str, list] = {"/events": [], "/result": []}
        self.release = threading.Event()
        self.lock = threading.Lock()

    def respond(self, handler):
        route = "/events" if handler.path.endswith("/events") else "/result"
        body = handler.rfile.read(int(handler.headers.get("Content-Length", 0)))
        with self.lock:
            self.requests.append(
                {
                    "route": route,
                    "headers": dict(handler.headers),
                    "body": json.loads(body),
                    "at": time.monotonic(),
                }
            )
            step = self.scripts[route].pop(0) if self.scripts[route] else 204
        if step == "hang":
            self.release.wait(30)
            return
        status, headers = (step, {}) if isinstance(step, int) else step
        handler.send_response(status)
        for key, value in headers.items():
            handler.send_header(key, value)
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    def of(self, route):
        with self.lock:
            return [r for r in self.requests if r["route"] == route]


@pytest.fixture
def ingest():
    state = Ingest()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state.respond(self)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.base = f"http://127.0.0.1:{server.server_address[1]}/v1/runs/{REQUEST['internalRunId']}"
    yield state
    state.release.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def fast(monkeypatch):
    """Short timings so retries and drains finish in test time."""
    monkeypatch.setattr(poster_module, "FLUSH_INTERVAL", 0.2)
    monkeypatch.setattr(poster_module, "BACKOFF_BASE", 0.05)
    monkeypatch.setattr(poster_module, "REQUEST_TIMEOUT", 2.0)
    monkeypatch.setattr(poster_module, "DRAIN_SECONDS", 5.0)
    monkeypatch.setattr(poster_module, "RESULT_SECONDS", 5.0)


def stub_execute(monkeypatch, events=250):
    def execute(request, root, emit):
        for i in range(events):
            emit("progress", {"i": i})
        return {
            "schema": "dk.execution.result.v2",
            **{k: request[k] for k in ("internalRunId", "runId", "orgId", "attempt")},
            "status": "failed",
            "outcome": "blocked",
            "artifacts": [],
            "tokensIn": None,
            "tokensOut": None,
            "costCents": None,
        }

    monkeypatch.setattr(worker, "execute", execute)


def connect(monkeypatch, ingest, token=TOKEN):
    monkeypatch.setenv("DK_EVENTS_URL", ingest.base + "/events")
    monkeypatch.setenv("DK_RESULT_URL", ingest.base + "/result")
    monkeypatch.setenv("DK_EVENTS_TOKEN", token)


def run(tmp_path, capsys):
    status = worker.run_stdio(dict(REQUEST), tmp_path)
    captured = capsys.readouterr()
    rows = [json.loads(line) for line in captured.out.splitlines()]
    return status, rows, captured


def without_time(rows):
    return [{k: v for k, v in row.items() if k != "timestamp"} for row in rows]


def test_events_arrive_in_batches_of_at_most_100_with_the_bearer(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    stub_execute(monkeypatch, 250)
    connect(monkeypatch, ingest)
    status, rows, _ = run(tmp_path, capsys)

    batches = ingest.of("/events")
    assert [len(b["body"]["events"]) for b in batches] == [100, 100, 50]
    for request in ingest.requests:
        assert request["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert request["headers"]["Content-Type"] == "application/json"
    posted = [e for b in batches for e in b["body"]["events"]]
    assert posted == rows[:-1]  # every stdout event, in order
    assert [e["seq"] for e in posted] == list(range(1, 251))
    assert status == 1  # the stub's own outcome, untouched


def test_the_result_is_posted_once_after_the_events(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    stub_execute(monkeypatch, 3)
    connect(monkeypatch, ingest)
    _, rows, _ = run(tmp_path, capsys)

    results = ingest.of("/result")
    assert len(results) == 1
    assert results[0]["body"] == rows[-1]
    assert "deliveryError" not in rows[-1]
    assert results[0]["at"] > max(r["at"] for r in ingest.of("/events"))


def test_stdout_is_unchanged_by_posting(tmp_path, capsys, monkeypatch, ingest, fast):
    stub_execute(monkeypatch, 120)
    _, plain, _ = run(tmp_path, capsys)
    connect(monkeypatch, ingest)
    _, posted, _ = run(tmp_path, capsys)
    assert without_time(posted) == without_time(plain)


def test_without_the_variables_nothing_is_posted(tmp_path, capsys, monkeypatch, ingest):
    for name in ("DK_EVENTS_URL", "DK_RESULT_URL", "DK_EVENTS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    stub_execute(monkeypatch, 5)
    _, rows, captured = run(tmp_path, capsys)
    assert ingest.requests == []
    assert len(rows) == 6 and captured.err == ""


def test_a_503_is_retried_and_then_succeeds(tmp_path, capsys, monkeypatch, ingest, fast):
    stub_execute(monkeypatch, 10)
    ingest.scripts["/events"] = [503, 503]
    ingest.scripts["/result"] = [503]
    connect(monkeypatch, ingest)
    _, rows, _ = run(tmp_path, capsys)

    events = ingest.of("/events")
    assert len(events) == 3
    assert events[0]["body"] == events[2]["body"]
    assert len(ingest.of("/result")) == 2
    assert "deliveryError" not in rows[-1]


def test_a_400_is_reported_not_retried_and_does_not_change_the_outcome(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    stub_execute(monkeypatch, 10)
    ingest.scripts["/events"] = [400]
    connect(monkeypatch, ingest)
    status, rows, captured = run(tmp_path, capsys)

    assert len(ingest.of("/events")) == 1
    assert "HTTP 400" in captured.err
    result = rows[-1]
    assert result["outcome"] == "blocked" and status == 1
    assert result["deliveryError"].startswith("10 of 10 events not delivered")
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(result, build_all()["dk.execution.result.v2"])


def test_the_posted_result_never_carries_delivery_error(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    """DK-OS pins dk.execution.result.v2 as it was before #403, closed to new fields."""
    jsonschema = pytest.importorskip("jsonschema")
    pinned = json.loads(PRE_403_RESULT_SCHEMA.read_text())
    assert "deliveryError" not in pinned["properties"]
    stub_execute(monkeypatch, 150)
    ingest.scripts["/events"] = [400]  # the first batch fails
    connect(monkeypatch, ingest)
    _, rows, _ = run(tmp_path, capsys)

    (posted,) = ingest.of("/result")
    assert "deliveryError" not in posted["body"]
    jsonschema.validate(posted["body"], pinned)
    assert rows[-1]["deliveryError"].startswith("100 of 150 events not delivered")
    assert {k: v for k, v in rows[-1].items() if k != "deliveryError"} == posted["body"]


def test_a_429_waits_for_retry_after(tmp_path, capsys, monkeypatch, ingest, fast):
    stub_execute(monkeypatch, 1)
    monkeypatch.setenv("DK_EVENTS_URL", "")
    monkeypatch.setenv("DK_RESULT_URL", ingest.base + "/result")
    monkeypatch.setenv("DK_EVENTS_TOKEN", TOKEN)
    ingest.scripts["/result"] = [(429, {"Retry-After": "1"})]
    _, rows, _ = run(tmp_path, capsys)

    first, second = ingest.of("/result")
    assert second["at"] - first["at"] >= 0.95
    assert ingest.of("/events") == []
    assert "deliveryError" not in rows[-1]


def test_a_hanging_endpoint_does_not_hold_the_worker_past_the_drain_bound(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    monkeypatch.setattr(poster_module, "REQUEST_TIMEOUT", 0.5)
    monkeypatch.setattr(poster_module, "DRAIN_SECONDS", 1.5)
    monkeypatch.setattr(poster_module, "RESULT_SECONDS", 1.0)
    stub_execute(monkeypatch, 5)
    ingest.scripts["/events"] = ["hang"] * 20
    ingest.scripts["/result"] = ["hang"] * 20
    connect(monkeypatch, ingest)

    started = time.monotonic()
    status, rows, _ = run(tmp_path, capsys)
    elapsed = time.monotonic() - started

    # Drain (1.5) + its join slack (one request timeout, 0.5) + result budget (1.0).
    assert elapsed < 1.5 + 0.5 + 1.0 + 1.0
    assert status == 1 and rows[-1]["outcome"] == "blocked"
    assert "events not delivered" in rows[-1]["deliveryError"]
    assert "result not delivered" in rows[-1]["deliveryError"]


def test_the_token_never_reaches_stdout_or_stderr(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    stub_execute(monkeypatch, 10)
    ingest.scripts["/events"] = [401]
    ingest.scripts["/result"] = [500, 500, 500, 500, 500]
    monkeypatch.setattr(poster_module, "MAX_ATTEMPTS", 3)
    connect(monkeypatch, ingest)
    _, _, captured = run(tmp_path, capsys)
    assert captured.err  # the failures were reported ...
    assert TOKEN not in captured.out and TOKEN not in captured.err  # ... without it
    assert TOKEN not in repr(poster_module.IngestPoster.from_env({"DK_RESULT_URL": "x", "DK_EVENTS_TOKEN": TOKEN}))


def test_a_crash_posts_a_failed_result(tmp_path, capsys, monkeypatch, ingest, fast):
    def execute(request, root, emit):
        emit("stage", {"stage": "verified"})
        raise RuntimeError("boom")

    monkeypatch.setattr(worker, "execute", execute)
    connect(monkeypatch, ingest)
    with pytest.raises(RuntimeError):
        worker.run_stdio(dict(REQUEST), tmp_path)
    assert len(ingest.of("/events")) == 1
    (result,) = ingest.of("/result")
    assert result["body"]["outcome"] == "failed"
    assert result["body"]["internalRunId"] == REQUEST["internalRunId"]


def test_retry_after_parses_seconds_and_dates():
    assert poster_module._retry_after("3") == 3.0
    assert poster_module._retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0
    assert poster_module._retry_after("soon") is None
    assert poster_module._retry_after(None) is None


def test_a_long_retry_after_on_events_neither_outlives_close_nor_drops_the_result(
    tmp_path, capsys, monkeypatch, ingest, fast
):
    """Bugbot on 57df3e2: a 60 s Retry-After outlived close's join, which then set the
    shared abort flag, and post_result refused without trying."""
    monkeypatch.setattr(poster_module, "DRAIN_SECONDS", 2.0)
    monkeypatch.setattr(poster_module, "REQUEST_TIMEOUT", 1.0)
    stub_execute(monkeypatch, 5)
    ran = worker.execute

    def execute(request, root, emit):
        result = ran(request, root, emit)
        # Stay "running" until the batch has had its 429, so the sender is asleep
        # on Retry-After, with no drain deadline yet, when close() arrives.
        waited = time.monotonic() + 10
        while not ingest.of("/events") and time.monotonic() < waited:
            time.sleep(0.02)
        time.sleep(0.2)
        return result

    monkeypatch.setattr(worker, "execute", execute)
    ingest.scripts["/events"] = [(429, {"Retry-After": "60"})]
    connect(monkeypatch, ingest)

    status, rows, _ = run(tmp_path, capsys)

    assert len(ingest.of("/events")) == 1
    (result,) = ingest.of("/result")  # posted despite the abandoned event batch ...
    # ... and promptly: close woke the 60 s Retry-After wait instead of joining it out.
    assert result["at"] - ingest.of("/events")[0]["at"] < 2.0
    assert "deliveryError" not in result["body"]
    assert rows[-1]["deliveryError"].startswith("5 of 5 events not delivered")
    assert status == 1


SIGTERM_SCRIPT = """
import sys, time
from pathlib import Path
from dkify.execution import poster, worker

poster.REQUEST_TIMEOUT = 30.0
poster.DRAIN_SECONDS = 60.0
poster.INTERRUPT_GRACE = 0.5

def execute(request, root, emit):
    for i in range(5):
        emit("progress", {"i": i})
    return {
        "schema": "dk.execution.result.v2",
        **{k: request[k] for k in ("internalRunId", "runId", "orgId", "attempt")},
        "status": "failed", "outcome": "blocked", "artifacts": [],
        "tokensIn": None, "tokensOut": None, "costCents": None,
    }

worker.execute = execute
request = %r
sys.exit(worker.run_stdio(request, Path(sys.argv[1])))
"""


def test_sigterm_during_a_slow_drain_still_posts_the_result_and_exits_143(
    tmp_path, ingest
):
    """Bugbot on 57df3e2: SIGTERM was restored before delivery, so a cancel during the
    drain killed the worker with no result posted."""
    import os
    import signal
    import subprocess
    import sys

    ingest.scripts["/events"] = ["hang"] * 5
    script = tmp_path / "worker.py"
    script.write_text(SIGTERM_SCRIPT % (REQUEST,))
    env = {
        **os.environ,
        "DK_EVENTS_URL": ingest.base + "/events",
        "DK_RESULT_URL": ingest.base + "/result",
        "DK_EVENTS_TOKEN": TOKEN,
    }
    process = subprocess.Popen(
        [sys.executable, str(script), str(tmp_path)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        waited = time.monotonic() + 30
        while not ingest.of("/events") and time.monotonic() < waited:
            time.sleep(0.05)
        assert ingest.of("/events"), "the drain never started"
        time.sleep(0.3)  # run_stdio is now inside close(), blocked on a hung batch
        sent = time.monotonic()
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=20)
        took = time.monotonic() - sent
    finally:
        if process.poll() is None:
            process.kill()

    assert process.returncode == 143, err
    assert took < 5.0
    (result,) = ingest.of("/result")
    assert result["body"]["outcome"] == "blocked"
    assert json.loads(out.splitlines()[-1])["deliveryError"].startswith("5 of 5 events")
    assert TOKEN not in out and TOKEN not in err


def test_sigterm_during_a_result_retry_after_wait_exits_within_the_bound(
    tmp_path, ingest
):
    """Bugbot on 9ce193c: the result post slept on a private Event interrupt() never
    set, so a Retry-After that fit the 30 s budget outlived a SIGTERM."""
    import os
    import signal
    import subprocess
    import sys

    ingest.scripts["/result"] = [(429, {"Retry-After": "20"})]
    script = tmp_path / "worker.py"
    script.write_text(SIGTERM_SCRIPT % (REQUEST,))
    env = {
        **os.environ,
        "DK_EVENTS_URL": ingest.base + "/events",
        "DK_RESULT_URL": ingest.base + "/result",
        "DK_EVENTS_TOKEN": TOKEN,
    }
    process = subprocess.Popen(
        [sys.executable, str(script), str(tmp_path)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        waited = time.monotonic() + 30
        while not ingest.of("/result") and time.monotonic() < waited:
            time.sleep(0.05)
        assert ingest.of("/result"), "the result was never posted"
        time.sleep(0.3)  # now asleep on the 20 s Retry-After
        sent = time.monotonic()
        process.send_signal(signal.SIGTERM)
        _, err = process.communicate(timeout=25)
        took = time.monotonic() - sent
    finally:
        if process.poll() is None:
            process.kill()

    assert process.returncode == 143, err
    assert took < 6.0
    # The 429, then exactly one immediate attempt after the signal.
    assert len(ingest.of("/result")) == 2
