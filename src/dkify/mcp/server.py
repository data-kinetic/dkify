"""A stdio MCP server for dkify, hand-rolled over JSON-RPC 2.0.

NO SDK DEPENDENCY, on purpose. dkify's whole runtime dependency list is typer, pyyaml,
tomli-w and rich, and the surface an MCP stdio server needs is four methods and a
newline-delimited framing. Taking an SDK for that would put a transitive tree behind
`pip install dkify` in exchange for about a hundred lines.

TWO RULES THE FRAMING IMPOSES, and both are easy to break by accident:

  STDOUT IS THE WIRE. Anything that prints to stdout corrupts the stream — a stray
  `print`, a rich console, a library banner. Every diagnostic here goes to stderr, and
  `serve()` redirects `sys.stdout` for the duration so that a tool that prints somewhere
  deep in dkify cannot break the session. That has happened to enough MCP servers to be
  worth defending against rather than trusting.

  A NOTIFICATION GETS NO REPLY. A JSON-RPC message with no `id` is a notification, and
  answering one is a protocol error rather than a harmless extra. `notifications/initialized`
  is the one every client sends.
"""

from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, TextIO

from dkify import __version__
from dkify.mcp import tools

#: Revisions this server implements. Newest first. The handshake echoes the client's
#: choice when it is one of these and otherwise answers with the newest — which is what
#: the spec asks for, and is why the list is a list rather than a constant.
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603


def _result(request_id: Any, payload: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": payload}


def _error(request_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle(message: dict, *, project_root: Path) -> dict | None:
    """One request in, one response out — or None for a notification.

    Pure apart from what the tools themselves read, so the whole protocol is testable
    without pipes.
    """
    if message.get("jsonrpc") != "2.0":
        return _error(message.get("id"), INVALID_REQUEST, "not a JSON-RPC 2.0 message")

    method = message.get("method")
    request_id = message.get("id")
    is_notification = "id" not in message

    if method == "initialize":
        requested = (message.get("params") or {}).get("protocolVersion")
        version = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
        return _result(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "dkify", "version": __version__},
            "instructions": (
                "Project state for this dkify repository. Prefer these over reading "
                "`.dk/` by hand or shelling out to `.dk/scripts/bash/*` — they answer "
                "from the same parsers the commands use, and `dk_feature_context` will "
                "tell you when the current feature was GUESSED rather than known."
            ),
        })

    if is_notification:
        # `notifications/initialized`, `notifications/cancelled`, anything else: no reply
        # is the correct reply. Sending one is a protocol violation, not a courtesy.
        return None

    if method == "ping":
        return _result(request_id, {})

    if method == "tools/list":
        return _result(request_id, {"tools": tools.list_tools()})

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name", "")
        try:
            payload = tools.call_tool(
                name, params.get("arguments") or {}, project_root=project_root
            )
        except KeyError:
            return _error(request_id, METHOD_NOT_FOUND, f"no such tool: {name}")
        except Exception as exc:  # noqa: BLE001
            # REPORTED AS A TOOL FAILURE, NOT A PROTOCOL ERROR. A tool that raises is a
            # bad answer the model can read and react to; a JSON-RPC error is a broken
            # server, and clients treat the two very differently — the second tends to
            # end the session.
            return _result(request_id, {
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                "isError": True,
            })
        return _result(request_id, {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2, default=str)}],
            "structuredContent": payload,
            "isError": bool(isinstance(payload, dict) and payload.get("error")),
        })

    return _error(request_id, METHOD_NOT_FOUND, f"unknown method: {method}")


def serve(
    project_root: Path,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Read requests until stdin closes. Returns a process exit code."""
    source = stdin or sys.stdin
    sink = stdout or sys.stdout

    def emit(payload: dict) -> None:
        sink.write(json.dumps(payload) + "\n")
        sink.flush()

    for line in source:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            emit(_error(None, PARSE_ERROR, f"invalid JSON: {exc}"))
            continue
        if not isinstance(message, dict):
            emit(_error(None, INVALID_REQUEST, "expected a JSON object"))
            continue

        # Everything a tool might print goes to a buffer that is then forwarded to
        # stderr. One `print` in a code path a tool touches would otherwise interleave
        # with the protocol and end the session with a parse error the user cannot
        # attribute to anything.
        captured = io.StringIO()
        try:
            with redirect_stdout(captured):
                response = handle(message, project_root=project_root)
        except Exception as exc:  # noqa: BLE001 — a server that dies takes the session with it
            response = _error(message.get("id"), INTERNAL_ERROR, f"{type(exc).__name__}: {exc}")
        noise = captured.getvalue()
        if noise:
            print(noise, file=sys.stderr, end="")
        if response is not None:
            emit(response)

    return 0
