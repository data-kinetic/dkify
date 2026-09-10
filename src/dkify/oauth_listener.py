"""`dkify.oauth_listener` — the loopback socket the OAuth callback lands on.

Separate from `dkify.oauth` on purpose. That module's docstring promises everything in
it is pure but for two injected-transport functions, "so the tests need no socket"; a
socket binder living there would make that false and let `tests/test_oauth.py` import a
module that can open ports.

TWO SOCKETS, ONE PORT. `localhost` resolves to `::1` before `127.0.0.1` on macOS, so an
IPv4-only listener loses the browser's first attempt every time. The obvious fix — one
AF_INET6 socket with `IPV6_V6ONLY=0` — does not work: measured, a `V6ONLY=0` socket bound
to `::1` still refuses IPv4. Accepting v4-mapped traffic requires binding the WILDCARD
`::`, which would put the OAuth callback on every interface on the machine and hand the
authorization code to whoever answered first. That is the bind RFC 8252 §8.3 forbids.

So: bind both loopback literals on the same port, and let whichever one the browser
reaches deliver the callback. Verified to work on macOS.

[NOLOG] The request line is `GET /callback?code=<the authorization code>&state=...`, and
`BaseHTTPRequestHandler` logs it to stderr by default. `log_message` is overridden to a
no-op for that reason alone — it is the single easiest way to put a live credential on a
terminal and into a captured CI log.
"""

from __future__ import annotations

import queue
import socket
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dkify import oauth

#: How long to wait for the person to finish in the browser. Long enough for a password
#: manager, an MFA prompt and a consent screen; short enough that a forgotten terminal
#: does not hold the port all day.
DEFAULT_TIMEOUT_S = 180

_OK_PAGE = b"""<!doctype html><meta charset="utf-8"><title>dkify</title>
<body style="font-family:system-ui;max-width:32rem;margin:4rem auto;line-height:1.5">
<h1>Signed in</h1><p>You can close this tab and go back to the terminal.</p></body>"""

_BAD_PAGE = b"""<!doctype html><meta charset="utf-8"><title>dkify</title>
<body style="font-family:system-ui;max-width:32rem;margin:4rem auto;line-height:1.5">
<h1>That callback was refused</h1><p>The terminal has the details. Nothing was saved.</p>
</body>"""


class ListenerError(RuntimeError):
    """A binding or waiting failure, phrased as something the user can act on."""


class _V6Server(ThreadingHTTPServer):
    """IPv6, and explicitly v6-only.

    `IPV6_V6ONLY` is set rather than left to the platform default: if it defaulted to 0
    somewhere, this bind and the IPv4 one would collide on the same port and the second
    would fail for a reason nobody would guess from the error.
    """

    address_family = socket.AF_INET6
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self) -> None:  # noqa: D102
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        super().server_bind()


class _V4Server(ThreadingHTTPServer):
    address_family = socket.AF_INET
    daemon_threads = True
    allow_reuse_address = True


def _make_handler(slot: "queue.Queue[tuple[str, str]]"):
    class CallbackHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_GET(self) -> None:  # noqa: N802
            # Anything that is not the callback — a favicon probe, a stray reload — is a
            # 404 that does NOT consume the single-shot slot.
            if not self.path.startswith("/callback"):
                self.send_response(404)
                self.send_header("Connection", "close")
                self.end_headers()
                return
            try:
                slot.put_nowait(("path", self.path))
                body, status = _OK_PAGE, 200
            except queue.Full:
                body, status = _BAD_PAGE, 409
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            # The page never echoes a query parameter: that would reflect the
            # authorization code into the document, and is an XSS sink besides.
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:  # noqa: D102
            """Silence. See the module docstring — the request line carries the code."""

    return CallbackHandler


def bind_loopback(port: int, slot: "queue.Queue[tuple[str, str]]") -> tuple[list, int]:
    """Bind 127.0.0.1 and ::1 on `port`. Returns the servers and the port actually used.

    `port=0` binds IPv4 first, reads the port the OS chose, then binds IPv6 on THAT port
    — otherwise the two families would land on different ports and the redirect could
    only ever name one of them.

    Binding on one family only is fine and silent: an IPv6-disabled container is normal.
    Failing on BOTH is an error, and it names the port, because the port is fixed by the
    Clerk registration and dkify genuinely cannot pick another.
    """
    handler = _make_handler(slot)
    servers: list = []
    chosen = port
    try:
        v4 = _V4Server(("127.0.0.1", port), handler)
        servers.append(v4)
        chosen = v4.server_address[1]
    except OSError:
        pass
    try:
        servers.append(_V6Server(("::1", chosen, 0, 0), handler))
    except OSError:
        pass
    if not servers:
        raise ListenerError(
            f"Port {port} is already in use, and dkify cannot pick another: Clerk matches "
            f"`http://localhost:{port}/callback` exactly, so the port is part of the "
            f"registration. Find what holds it with:\n"
            f"    lsof -nP -iTCP:{port} -sTCP:LISTEN"
        )
    return servers, chosen


#: Set on a server once its `serve_forever` loop is running. `shutdown()` must consult
#: it — see the warning there.
_SERVING = "_dk_serving"


def serve(servers: list) -> list[threading.Thread]:
    """Start every bound server on a daemon thread."""
    threads = []
    for server in servers:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        setattr(server, _SERVING, True)
        threads.append(thread)
    return threads


def shutdown(servers: list) -> None:
    """Stop and close every server. Safe on one that was never served.

    `socketserver.shutdown()` blocks on an event that only `serve_forever` sets when it
    EXITS — so calling it on a server whose loop was never started waits forever, with no
    timeout and no error. That is not a theoretical edge: it is the ordinary failure path
    of a login. Bind both families, then have anything go wrong before `serve()` — a
    refused client id, a Ctrl-C at the browser prompt — and the cleanup hangs the CLI
    with no output at all.

    So a server is only told to `shutdown()` if it was actually started; every server is
    closed either way.
    """
    for server in servers:
        try:
            if getattr(server, _SERVING, False):
                server.shutdown()
        except Exception:  # noqa: BLE001 — teardown must never mask the real outcome
            pass
        try:
            server.server_close()
        except Exception:  # noqa: BLE001
            pass


def wait_for_callback(
    slot: "queue.Queue[tuple[str, str]]", expected_state: str, timeout: int = DEFAULT_TIMEOUT_S
) -> str:
    """Block until one callback arrives, and return its authorization code.

    The state check is `oauth.parse_callback`'s, not this module's — the security
    property lives in the pure function that has tests, and this only feeds it.
    """
    try:
        _kind, path = slot.get(timeout=timeout)
    except queue.Empty:
        raise ListenerError(
            f"No callback arrived within {timeout} seconds. If the browser never opened, "
            f"open the URL above by hand. Over SSH, forward the port first:\n"
            f"    ssh -L {oauth.DEFAULT_REDIRECT_PORT}:localhost:{oauth.DEFAULT_REDIRECT_PORT} <host>"
        ) from None
    return oauth.parse_callback(path, expected_state)


def open_browser(url: str) -> bool:
    """Best effort. A False here is never fatal — the caller prints the URL regardless."""
    try:
        return bool(webbrowser.open(url))
    except Exception:  # noqa: BLE001
        return False
