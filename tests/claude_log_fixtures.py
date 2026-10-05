"""Claude Code session logs, built the way `claude -p` writes them. [PRIVY] [NODUP]

DKOSPLAT-87's builder, hoisted out of `tests/test_tags.py` unchanged so the compaction
reader's tests (017, `tests/test_compaction_capture.py`) build their session logs with the
same code the tool-call reader's tests do, rather than a second hand-written shape.

The one addition is `compact_boundary`, and an `extra` argument to `_claude_log` that appends
raw lines after the calls: a `system`/`compact_boundary` line is what Claude Code writes when
a compaction completes, and its `timestamp` is the boundary time that splits a log into its
"before" and "after" reads.
"""

from __future__ import annotations

import json

SESSION = "0b7f6c1e-5d2a-4c3b-9e8f-1a2b3c4d5e6f"
#: Planted in tool inputs, outputs and messages. Names and paths only may survive. [PRIVY]
CONTENT = "FILE-CONTENT-NEVER-LEAVES"
IN_RUN = "2026-10-05T10:05:00.000Z"


def _read(path, **span):
    return {"name": "Read", "input": {"file_path": path, **span}}


def _bash(command):
    return {"name": "Bash", "input": {"command": command, "description": CONTENT}}


def compact_boundary(at, trigger, pre, post, *, session=SESSION):
    """The `system` line Claude Code writes when a compaction completes.

    `pre`/`post` land as `compactMetadata.preTokens`/`postTokens` verbatim, so a test can
    plant a wrong type. The summary text carries CONTENT: it must never be read. [PRIVY]
    """
    return {"type": "system", "subtype": "compact_boundary", "sessionId": session,
            "timestamp": at, "isSidechain": False, "content": "Conversation compacted",
            "level": "info", "isMeta": False,
            "compactMetadata": {"trigger": trigger, "preTokens": pre, "postTokens": post},
            "summary": CONTENT}


def _claude_log(calls, *, session=SESSION, cwd="/work/wt/T001", subdir=None, extra=()):
    """A session log as `claude -p` writes it, under `~/.claude/projects/<cwd>/`.

    One `assistant` entry per content block; each `tool_use` is followed by the `user`
    entry carrying its result. Every input other than a path, every result and every
    message carries CONTENT. `extra` lines (e.g. `compact_boundary(...)`) are appended
    raw, after the calls; readers order by `timestamp`, not by position.
    """
    import re
    from pathlib import Path

    folder = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    path = folder / (subdir or "") / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)

    def entry(kind, block, at, sidechain=False):
        return {"type": kind, "sessionId": session, "timestamp": at, "cwd": cwd,
                "entrypoint": "sdk-cli", "isSidechain": sidechain,
                "message": {"role": kind, "content": [block]}}

    lines = [{"type": "queue-operation", "operation": "enqueue", "content": CONTENT},
             entry("user", {"type": "text", "text": CONTENT}, IN_RUN)]
    for i, call in enumerate(calls):
        at = call.get("at", IN_RUN)
        lines.append(entry("assistant", {"type": "text", "text": CONTENT}, at))
        lines.append(entry("assistant", {"type": "tool_use", "id": f"toolu_{i}",
                                         "name": call["name"], "input": call["input"]},
                           at, call.get("sidechain", False)))
        lines.append(entry("user", {"type": "tool_result", "tool_use_id": f"toolu_{i}",
                                    "content": CONTENT}, at))
    lines.extend(extra)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path
