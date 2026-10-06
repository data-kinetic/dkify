"""Claude Code transcripts on a developer machine, verified 2.1.278–2.1.291 (fixtures recorded on 2.1.288–2.1.290).

Pure functions over a session's JSONL transcript lines; the record they feed is
``contracts/task-usage.md`` (feature 002-context-mode-36, FR-004–FR-007, FR-009).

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

Nothing here logs or returns a command, a message text or a tool input. [PRIVY] [NOLOG]
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
    """The ``command`` of every ``Bash`` tool_use block on an assistant line."""
    if line.get("type") != "assistant":
        return
    message = line.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("name") != "Bash":
            continue
        tool_input = block.get("input")
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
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


def usage(lines: list[dict], window: Window, *, main: bool) -> dict:
    """Usage of the API messages in ``window``, once per ``message.id`` (its last line).

    ``main`` skips ``isSidechain`` lines (a main session file); a subagent file counts every line.
    Returns ``{messages, tokens{prompt, completion, thinking, cache_read, cache_write}, model_id,
    models, claude_version}``. Zero counted messages gives ``messages: 0`` with every token null
    (the caller records ``window-empty``).
    """
    last: dict[str, tuple[int, dict]] = {}
    for index, line in enumerate(lines):
        if line.get("type") != "assistant" or (main and line.get("isSidechain") is True):
            continue
        message = line.get("message")
        if not isinstance(message, dict):
            continue
        message_id, message_usage = message.get("id"), message.get("usage")
        if not isinstance(message_id, str) or not message_id or not isinstance(message_usage, dict):
            continue
        if not _in(window, parse_ts(line.get("timestamp"))):
            continue
        last[message_id] = (index, line)

    counted = sorted(last.values(), key=lambda pair: pair[0])
    per_message = [_message_tokens(line["message"]["usage"]) for _, line in counted]
    tokens = {
        bucket: sum(t[bucket] for t in per_message)
        if per_message and all(_count(t[bucket]) for t in per_message) else None
        for bucket in _BUCKETS
    }

    output_by_model: dict[str, int] = {}
    for _, line in counted:
        model = line["message"].get("model")
        if isinstance(model, str) and model:
            output = line["message"]["usage"].get("output_tokens")
            output_by_model[model] = output_by_model.get(model, 0) + (output if _count(output) else 0)
    models = sorted(output_by_model)
    model_id = max(models, key=lambda m: output_by_model[m]) if models else None

    version = counted[-1][1].get("version") if counted else None
    return {
        "messages": len(counted),
        "tokens": tokens,
        "model_id": model_id,
        "models": models,
        "claude_version": version if isinstance(version, str) and version else None,
    }
