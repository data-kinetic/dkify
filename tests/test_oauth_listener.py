"""Tests for the OAuth callback listener.

A real loopback socket, which is legitimate: NFR-003 forbids a REMOTE call, not a
socket, and `tests/test_mesh_backends.py:329-341` already stands up an `HTTPServer` on
127.0.0.1. Nothing here talks to Clerk.
"""

from __future__ import annotations

import queue
import socket
import threading
import urllib.error
import urllib.request

import pytest

from dkify import oauth, oauth_listener


@pytest.fixture()
def listener():
    slot: queue.Queue = queue.Queue(maxsize=1)
    servers, port = oauth_listener.bind_loopback(0, slot)
    oauth_listener.serve(servers)
    yield slot, servers, port
    oauth_listener.shutdown(servers)


def get(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def test_a_callback_over_ipv4_is_answered(listener):
    slot, _servers, port = listener
    assert get(f"http://127.0.0.1:{port}/callback?code=abc&state=s1") == 200
    assert oauth_listener.wait_for_callback(slot, "s1", timeout=5) == "abc"


@pytest.mark.skipif(not socket.has_ipv6, reason="no IPv6 on this machine")
def test_a_callback_over_ipv6_is_answered(listener):
    # The case an IPv4-only listener loses: `localhost` resolves to ::1 first on macOS,
    # so the browser's very first attempt arrives here.
    slot, servers, port = listener
    if not any(s.address_family == socket.AF_INET6 for s in servers):
        pytest.skip("IPv6 loopback did not bind in this environment")
    assert get(f"http://[::1]:{port}/callback?code=abc6&state=s1") == 200
    assert oauth_listener.wait_for_callback(slot, "s1", timeout=5) == "abc6"


def test_both_families_share_one_port(listener):
    _slot, servers, port = listener
    families = {s.address_family for s in servers}
    assert socket.AF_INET in families
    for server in servers:
        assert server.server_address[1] == port


def test_the_redirect_is_never_bound_on_a_wildcard(listener):
    # RFC 8252 §8.3. A wildcard bind hands the authorization code to whoever answers.
    _slot, servers, _port = listener
    for server in servers:
        host = server.server_address[0]
        assert host in ("127.0.0.1", "::1"), f"bound on {host!r}, which is not loopback"


def test_a_path_that_is_not_the_callback_404s_without_consuming_the_slot(listener):
    slot, _servers, port = listener
    assert get(f"http://127.0.0.1:{port}/favicon.ico") == 404
    assert slot.empty()
    # …and the real callback still lands afterwards.
    assert get(f"http://127.0.0.1:{port}/callback?code=abc&state=s1") == 200
    assert oauth_listener.wait_for_callback(slot, "s1", timeout=5) == "abc"


def test_the_success_page_never_contains_the_authorization_code(listener):
    _slot, _servers, port = listener
    with urllib.request.urlopen(
        f"http://127.0.0.1:{port}/callback?code=SUPERSECRETCODE&state=s1", timeout=5
    ) as response:
        body = response.read().decode()
    assert "SUPERSECRETCODE" not in body


def test_the_handler_logs_nothing_because_the_request_line_carries_the_code(listener, capfd):
    # The single easiest way to violate NFR-001 in this feature: BaseHTTPRequestHandler
    # writes `GET /callback?code=...` to stderr by default.
    _slot, _servers, port = listener
    get(f"http://127.0.0.1:{port}/callback?code=LEAKYCODE&state=s1")
    captured = capfd.readouterr()
    assert "LEAKYCODE" not in captured.err
    assert "LEAKYCODE" not in captured.out


def test_a_mismatched_state_is_refused_by_the_waiter(listener):
    slot, _servers, port = listener
    get(f"http://127.0.0.1:{port}/callback?code=attacker&state=WRONG")
    with pytest.raises(oauth.OAuthError, match="state did not match"):
        oauth_listener.wait_for_callback(slot, "s1", timeout=5)


def test_a_timeout_is_a_sentence_not_a_hang():
    slot: queue.Queue = queue.Queue(maxsize=1)
    with pytest.raises(oauth_listener.ListenerError, match="No callback arrived"):
        oauth_listener.wait_for_callback(slot, "s1", timeout=1)


def test_a_port_held_on_both_families_names_the_port():
    slot: queue.Queue = queue.Queue(maxsize=1)
    servers, port = oauth_listener.bind_loopback(0, slot)
    try:
        with pytest.raises(oauth_listener.ListenerError) as caught:
            oauth_listener.bind_loopback(port, queue.Queue(maxsize=1))
        message = str(caught.value)
        assert str(port) in message
        assert "lsof" in message
    finally:
        oauth_listener.shutdown(servers)


def test_open_browser_never_raises(monkeypatch):
    def explode(_url):
        raise RuntimeError("no display")

    monkeypatch.setattr(oauth_listener.webbrowser, "open", explode)
    assert oauth_listener.open_browser("https://example.invalid") is False


def test_shutdown_is_safe_on_a_server_that_was_never_served():
    """The ordinary failure path of a login, and it used to hang forever.

    `socketserver.shutdown()` waits on an event only `serve_forever` sets when it exits,
    so calling it on a never-started server blocks with no timeout and no error. Bind
    both families, then have anything go wrong before serving — a refused client id, a
    Ctrl-C at the browser prompt — and cleanup hangs the CLI with no output at all.

    Run on a THREAD and joined with a timeout, because the failure mode is a hang and a
    test must fail rather than hang. `signal.alarm` looks like the obvious tool and is
    the wrong one: the block is a C-level lock acquire, which SIGALRM does not interrupt,
    so an alarm-based version of this test hangs CI instead of reporting a failure.
    """
    slot: queue.Queue = queue.Queue(maxsize=1)
    servers, _port = oauth_listener.bind_loopback(0, slot)  # bound, never served

    done = threading.Event()

    def close() -> None:
        oauth_listener.shutdown(servers)
        done.set()

    worker = threading.Thread(target=close, daemon=True)
    worker.start()
    assert done.wait(timeout=5), (
        "shutdown() blocked on a server that was never served — the _SERVING guard is gone"
    )
