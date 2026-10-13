"""Claude Code transcripts on a developer machine, verified 2.1.278–2.1.291 (fixtures recorded on 2.1.288–2.1.290).

Pure functions over a session's JSONL transcript lines; the record they feed is
``contracts/task-usage.md`` (feature 004-context-mode-36, FR-004–FR-007, FR-009).

Layout (Claude Code's own): ``<root>/<encoded-cwd>/<session>.jsonl`` is the main file and
``<root>/<encoded-cwd>/<session>/subagents/agent-<id>.jsonl`` holds one subagent each, where
``<root>`` is ``$CLAUDE_CONFIG_DIR/projects`` or ``~/.claude/projects``.

* **Locate** (R-01): a session's files are found by its id only, by listing directories; a
  malformed id finds nothing and is never globbed. The attempt's file is the one holding the
  latest ``task verify|abandon <T>`` shell call inside the attempt's window.
* **One usage per message** (R-02): one API message is written as several lines (one per
  content block), each repeating its usage, the early ones with a placeholder ``output_tokens``.
  The last line written for a ``message.id`` is the message's usage; a per-line sum over-counts.
* **Scope is the file** (R-03): every line of a subagent file counts (all of them are
  ``isSidechain``); only a main file skips sidechain lines (older releases wrote subagent turns
  inline).
* **Unknown is null** (FR-007, FR-009): a bucket is an int only when every counted message
  carries it as an int >= 0 (``bool`` is not one); never 0 for "unknown".

* **Re-reads are a lower bound for the Context Mode cohort**: `tool_calls` does not count reads
  made through Context Mode's tools, so ``rereads_after`` under-counts a ``with`` session.

Nothing here logs or returns a command, a message text or a tool input. [PRIVY] [NOLOG]
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .shell_reads import ToolCall, files_read, offset_span, shell_reads

#: A session id that may name files. Anything else finds no file (`transcript-missing`).
SESSION_ID = re.compile(r"[A-Za-z0-9_-]+")
#: The closed list of reasons an attempt is not measured (FR-009).
UNMEASURED = ("no-session-id", "transcript-missing", "verify-call-not-found", "window-empty")

Window = tuple[datetime, datetime]

#: Token buckets in record order (`data-model.md` §2).
_BUCKETS = ("prompt", "completion", "thinking", "cache_read", "cache_write")
#: Usage keys summed as they stand, per bucket (contract rule 5).
_PLAIN = (("prompt", "input_tokens"), ("cache_read", "cache_read_input_tokens"),
          ("cache_write", "cache_creation_input_tokens"))
_TS = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt ]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?"
    r"(?:([Zz])|([+-])([0-9]{2}):?([0-9]{2}))?",
    re.ASCII,
)


def projects_root(env: Mapping[str, str] | None = None) -> Path:
    """Where Claude Code keeps transcripts: ``$CLAUDE_CONFIG_DIR/projects``, else ``~/.claude/projects``."""
    env = os.environ if env is None else env
    config = env.get("CLAUDE_CONFIG_DIR")
    if config:
        return Path(config) / "projects"
    return Path.home() / ".claude" / "projects"


def parse_ts(value: object) -> datetime | None:
    """A timezone-aware instant from ``Z``, ``+00:00`` or dkify's ``+0000`` form; naive is UTC; else None."""
    if not isinstance(value, str):
        return None
    m = _TS.fullmatch(value)
    if m is None:
        return None
    year, month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 7))
    micro = int((m.group(7) or "0")[:6].ljust(6, "0"))
    tz = timezone.utc
    if m.group(9):
        off_h, off_m = int(m.group(10)), int(m.group(11))
        if off_h > 23 or off_m > 59:
            return None
        offset = timedelta(hours=off_h, minutes=off_m)
        tz = timezone(-offset if m.group(9) == "-" else offset)
    try:
        return datetime(year, month, day, hour, minute, second, micro, tzinfo=tz)
    except ValueError:
        return None


def _count(value: object) -> bool:
    """An int >= 0 that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def attempt_window(attempt: Mapping) -> Window | None:
    """``[ts − duration_ms, ts]`` of a ``dk.task-attempt.v1`` line; None when either is unusable."""
    if not isinstance(attempt, Mapping):
        return None
    end = parse_ts(attempt.get("ts"))
    duration = attempt.get("duration_ms")
    if end is None or not _count(duration):
        return None
    return end - timedelta(milliseconds=duration), end


def session_files(root: Path, session_id: str) -> tuple[list[Path], list[Path]]:
    """``(main files, subagent files)`` of one session, by directory listing only; opens nothing."""
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        return [], []
    root = Path(root)
    main = sorted(p for p in root.glob(f"*/{session_id}.jsonl") if p.is_file())
    subagents = sorted(p for p in root.glob(f"*/{session_id}/subagents/agent-*.jsonl") if p.is_file())
    return main, subagents


def read_lines(path: Path, opener: Callable = open) -> list[dict]:
    """Every JSON object line of ``path``; a torn or non-JSON line is skipped. OSError propagates."""
    out: list[dict] = []
    with opener(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                line = json.loads(raw)
            except (ValueError, RecursionError):
                continue
            if isinstance(line, dict):
                out.append(line)
    return out


def _is_subagent(path: Path) -> bool:
    return Path(path).parent.name == "subagents"


def _in(window: Window, ts: datetime | None) -> bool:
    return ts is not None and window[0] <= ts <= window[1]


def _shell_commands(line: dict) -> Iterable[str]:
    """Shell command text of an assistant line: ``Bash`` ``command``, and Context Mode's shell tools.

    The latter are ``ctx_execute`` with ``language == "shell"`` (its ``code``) and
    ``ctx_batch_execute`` (each ``commands`` entry: a dict's ``command`` or a plain string; anything
    else is ignored). ``ctx_execute_file`` runs code over a file and is not a shell call.
    """
    if line.get("type") != "assistant":
        return
    message = line.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        name = block.get("name")
        tool_input = block.get("input")
        if not isinstance(tool_input, dict):
            continue
        if name == "Bash":
            command = tool_input.get("command")
            if isinstance(command, str):
                yield command
        elif name == CONTEXT_MODE_PREFIX + "ctx_execute":
            code = tool_input.get("code")
            if tool_input.get("language") == "shell" and isinstance(code, str):
                yield code
        elif name == CONTEXT_MODE_PREFIX + "ctx_batch_execute":
            commands = tool_input.get("commands")
            for entry in commands if isinstance(commands, list) else ():
                command = entry.get("command") if isinstance(entry, dict) else entry
                if isinstance(command, str):
                    yield command


def find_verify_file(files: list[Path], task: str, window: Window,
                     opener: Callable = open) -> tuple[Path, str] | None:
    """The file holding the latest ``task verify|abandon <task>`` shell call inside ``window``.

    Returns ``(path, "subagent" | "session")``, or None when no file holds such a call. In a main
    file sidechain lines are skipped; a file that cannot be read cannot hold the call.
    """
    if not isinstance(task, str) or not task:
        return None
    call = re.compile(rf"\btask\s+(?:verify|abandon)\s+(?i:{re.escape(task)})\b")
    best: tuple[datetime, Path] | None = None
    for path in files:
        main = not _is_subagent(path)
        try:
            lines = read_lines(path, opener)
        except OSError:
            continue
        for line in lines:
            if main and line.get("isSidechain") is True:
                continue
            ts = parse_ts(line.get("timestamp"))
            if not _in(window, ts):
                continue
            if any(call.search(c) for c in _shell_commands(line)) and (best is None or ts > best[0]):
                best = (ts, Path(path))
    if best is None:
        return None
    return best[1], "subagent" if _is_subagent(best[1]) else "session"


def _message_tokens(usage: dict) -> dict:
    """One message's five buckets; a value that is not a count stays as it is (it nulls its bucket)."""
    tokens = {bucket: usage.get(key) for bucket, key in _PLAIN}
    output = usage.get("output_tokens")
    details = usage.get("output_tokens_details")
    thinking = details.get("thinking_tokens") if isinstance(details, dict) else None
    if _count(output) and _count(thinking) and thinking <= output:
        tokens["completion"], tokens["thinking"] = output - thinking, thinking
    else:
        tokens["completion"], tokens["thinking"] = output, None
    return tokens


def _counted(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """The lines ``usage`` counts, in file order: per ``message.id``, its last line in ``window``.

    ``main`` skips ``isSidechain`` lines; ``<synthetic>`` messages and lines without an id or a
    usage object are not API messages.
    """
    last: dict[str, tuple[int, dict]] = {}
    for index, line in enumerate(lines):
        if line.get("type") != "assistant" or (main and line.get("isSidechain") is True):
            continue
        message = line.get("message")
        if not isinstance(message, dict) or message.get("model") == "<synthetic>":
            continue
        message_id, message_usage = message.get("id"), message.get("usage")
        if not isinstance(message_id, str) or not message_id or not isinstance(message_usage, dict):
            continue
        if not _in(window, parse_ts(line.get("timestamp"))):
            continue
        last[message_id] = (index, line)
    return [line for _, line in sorted(last.values(), key=lambda pair: pair[0])]


def message_tokens(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """Each counted API message's five buckets, in file order: the very messages ``usage`` sums.

    A value that is not a count stays as it is, for the caller to treat as unknown. The replay's
    ``peak_context`` is the largest per-message ``prompt + cache_read + cache_write`` of this list.
    """
    return [_message_tokens(line["message"]["usage"]) for line in _counted(lines, window, main=main)]


def usage(lines: list[dict], window: Window, *, main: bool) -> dict:
    """Usage of the API messages in ``window``, once per ``message.id`` (its last line).

    ``main`` skips ``isSidechain`` lines (a main session file); a subagent file counts every line.
    Claude Code's own ``<synthetic>`` messages (``message.model``) are not API messages and are
    left out of everything.
    Returns ``{messages, tokens{prompt, completion, thinking, cache_read, cache_write}, model_id,
    models, claude_version}``. Zero counted messages gives ``messages: 0`` with every token null
    (the caller records ``window-empty``).
    """
    counted = _counted(lines, window, main=main)
    per_message = [_message_tokens(line["message"]["usage"]) for line in counted]
    tokens = {
        bucket: sum(t[bucket] for t in per_message)
        if per_message and all(_count(t[bucket]) for t in per_message) else None
        for bucket in _BUCKETS
    }

    output_by_model: dict[str, int] = {}
    for line in counted:
        model = line["message"].get("model")
        if isinstance(model, str) and model:
            output = line["message"]["usage"].get("output_tokens")
            output_by_model[model] = output_by_model.get(model, 0) + (output if _count(output) else 0)
    models = sorted(output_by_model)
    model_id = max(models, key=lambda m: output_by_model[m]) if models else None

    version = counted[-1].get("version") if counted else None
    return {
        "messages": len(counted),
        "tokens": tokens,
        "model_id": model_id,
        "models": models,
        "claude_version": version if isinstance(version, str) and version else None,
    }


#: A compaction's two triggers (3.0 `compaction.py` TRIGGERS).
_TRIGGERS = ("auto", "manual")


def compactions(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """Completed compactions in ``window``: the ``compact_boundary`` system lines, validated.

    A boundary needs a timezone-aware ``timestamp``, ``compactMetadata.trigger`` of auto|manual
    and ``preTokens``/``postTokens`` counts; an invalid one is dropped, never raised. ``main``
    skips ``isSidechain`` lines (a main file); a subagent file counts every line (scope is the
    file, R-03). Entries are in time order with ``rereads_after`` None (see `measure_compactions`).
    """
    found: list[tuple[datetime, int, dict]] = []
    for index, line in enumerate(lines):
        if line.get("type") != "system" or line.get("subtype") != "compact_boundary":
            continue
        if main and line.get("isSidechain") is True:
            continue
        at = parse_ts(line.get("timestamp"))
        raw = line.get("timestamp")
        if at is None or not _in(window, at) or not isinstance(raw, str) or not _aware(raw):
            continue
        meta = line.get("compactMetadata")
        meta = meta if isinstance(meta, dict) else {}
        if meta.get("trigger") not in _TRIGGERS or not (_count(meta.get("preTokens"))
                                                        and _count(meta.get("postTokens"))):
            continue
        found.append((at, index, {
            "at": at.astimezone(timezone.utc).isoformat(),
            "trigger": meta["trigger"],
            "tokens_before": meta["preTokens"],
            "tokens_after": meta["postTokens"],
            "rereads_after": None,
        }))
    found.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in found]


def _aware(value: str) -> bool:
    """True when the timestamp text carries a zone (``Z`` or an offset): a naive one is no instant here."""
    m = _TS.fullmatch(value)
    return m is not None and (m.group(8) is not None or m.group(9) is not None)


def tool_calls(lines: list[dict], window: Window, *, main: bool) -> list[tuple[datetime, ToolCall]]:
    """Each ``tool_use`` block of the assistant lines in ``window``, once by its id, with its line's time.

    A tool whose lower-cased name holds ``read`` and whose input names a file is a read
    (``ToolCall.read``/``span``); ``Bash`` goes through ``shell_reads`` against the line's ``cwd``;
    anything else is a bare ``ToolCall(name)``. Port of dkify#537's Claude reader. Paths leave
    only through `rereads`' counting, never into a record. [PRIVY] [NOLOG]
    """
    calls: list[tuple[datetime, ToolCall]] = []
    seen: set[str] = set()
    for line in lines:
        if line.get("type") != "assistant" or (main and line.get("isSidechain") is True):
            continue
        ts = parse_ts(line.get("timestamp"))
        if not _in(window, ts):
            continue
        message = line.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else ():
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            block_id = block.get("id")
            if block_id is not None:
                if not isinstance(block_id, str) or block_id in seen:
                    continue
                seen.add(block_id)
            name = block.get("name") if isinstance(block.get("name"), str) else ""
            args = block.get("input") if isinstance(block.get("input"), dict) else {}
            path = next((args[k] for k in ("file_path", "notebook_path", "path")
                         if isinstance(args.get(k), str) and args[k]), None)
            if "read" in name.lower() and path:
                calls.append((ts, ToolCall(name, read=path, span=offset_span(args.get("offset"), args.get("limit")))))
            elif name == "Bash":
                command = args.get("command")
                cwd = line.get("cwd") if isinstance(line.get("cwd"), str) else None
                found = shell_reads(command if isinstance(command, str) else "", cwd=cwd)
                calls.append((ts, ToolCall(name, shell=True, shell_reads=found.reads,
                                           shell_partial=found.partial, classified=found.classified)))
            else:
                calls.append((ts, ToolCall(name)))
    return calls


def rereads(calls: list[tuple[datetime, ToolCall]], boundaries: list[datetime]) -> list[int]:
    """Per boundary B: how many distinct files read at or before B are read again after B.

    A file read twice after B counts once (per distinct path, as dkify#537 counts).
    """
    out = []
    for boundary in boundaries:
        before = files_read(c for t, c in calls if t <= boundary)
        after = files_read(c for t, c in calls if t > boundary)
        out.append(len(before & after))
    return out


def measure_compactions(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """`compactions` with ``rereads_after`` counted from the same window's tool calls."""
    entries = compactions(lines, window, main=main)
    counts = rereads(tool_calls(lines, window, main=main), [parse_ts(e["at"]) for e in entries])
    return [{**entry, "rereads_after": count} for entry, count in zip(entries, counts)]


#: Context Mode's MCP tool prefix and server name (contract rule 8).
CONTEXT_MODE_PREFIX = "mcp__plugin_context-mode_context-mode__"
CONTEXT_MODE_SERVER = "plugin_context-mode_context-mode"
_REQUEST_SCHEMA = "dk.context-mode-request.v1"


def _server_name(entry: object) -> str | None:
    """A ``failedMcpServers`` entry's name (a string, or a dict with ``name``), ``:`` read as ``_``."""
    name = entry.get("name") if isinstance(entry, dict) else entry
    return name.replace(":", "_") if isinstance(name, str) else None


def load_state(main_lines: list[dict]) -> str:
    """``"loaded"``, ``"failed"`` or ``"absent"`` for Context Mode, from a session's MAIN transcript.

    An MCP server belongs to the session, not to a subagent, so only main-file lines are given.
    Each ``deferred_tools_delta`` attachment that mentions the server (an ``addedNames`` entry with
    the Context Mode prefix, or the server in ``failedMcpServers``) is a verdict; the LAST such
    attachment decides, and one that both adds a tool and lists the server as failed is a failure.
    No such attachment is ``"absent"``. Claude Code spells the server ``plugin:context-mode:context-mode``
    in ``failedMcpServers``; ``:`` is compared as ``_``.
    """
    state = "absent"
    for line in main_lines:
        attachment = line.get("attachment") if line.get("type") == "attachment" else None
        if not isinstance(attachment, dict) or attachment.get("type") != "deferred_tools_delta":
            continue
        added = attachment.get("addedNames")
        failed = attachment.get("failedMcpServers")
        names = {_server_name(e) for e in failed} if isinstance(failed, list) else set()
        if CONTEXT_MODE_SERVER in names:
            state = "failed"
        elif isinstance(added, list) and any(isinstance(n, str) and n.startswith(CONTEXT_MODE_PREFIX)
                                             for n in added):
            state = "loaded"
    return state


def read_request(project: Path, session_id: str) -> dict | None:
    """``<project>/.dk/runs/context-mode/<sid>/request.json`` when it is a v1 request object, else None."""
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        return None
    path = Path(project) / ".dk" / "runs" / "context-mode" / session_id / "request.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == _REQUEST_SCHEMA else None


def cohort(session_id: str | None, root: Path, request: dict | None, *,
           opener: Callable = open) -> tuple[list[dict] | None, dict | None, str | None]:
    """``(extensions, context_mode, warning)`` of an attempt's session (contract rule 8, FR-012).

    ``extensions`` is stamped only on proof of load, ``[]`` when the session did not load Context
    Mode, and None (cohort unknown) when the main transcript cannot be read. Reads the main file
    only, never a subagent file. ``request`` is the session's request record, if any.
    """
    if not isinstance(session_id, str) or not session_id:
        return [], None, None
    asked_on = request is not None and request.get("arm") == "on"
    main = session_files(root, session_id)[0]
    lines: list[dict] | None = None
    if main:
        try:
            lines = [line for path in main for line in read_lines(path, opener)]
        except OSError:
            lines = None
    if lines is None:
        context_mode = None if request is None else {"requested": asked_on, "loaded": False}
        return None, context_mode, "cohort unknown: the session's main transcript cannot be read"
    if load_state(lines) == "loaded":
        if request is None:
            return [{"name": "context-mode", "version": "unknown", "patch_sha": None}], None, None
        extension = {"name": "context-mode", "version": request.get("version"),
                     "patch_sha": request.get("patch_sha")}
        return [extension], {"requested": asked_on, "loaded": True}, None
    if request is None:
        return [], None, None
    if asked_on:
        return [], {"requested": True, "loaded": False}, (
            f"Context Mode was requested for session {session_id} but did not load")
    return [], {"requested": False, "loaded": False}, None
