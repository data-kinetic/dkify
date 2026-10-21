#!/usr/bin/env python3
"""What a planning session spent before its spec existed: the tokens from the session's first prompt to the first
write of `.dk/specs/<feature>/spec.md` (#710). A repository script, outside `src/dkify`, so core grows by nothing.
Claude Code only: it reads the session's transcripts the way `dkify usage` does, and nothing from them but counts,
model ids, the version and timestamps enters the record.

    uv run --frozen --project <dkify checkout> python <dkify checkout>/scripts/ground_cost.py \\
        --session <agent session id> --feature <NNN-name> [--recompute] [--json]

Run it from the measured project's root. It appends one `ground.usage` (`dk.ground-usage.v1`) to
`.dk/runs/events.jsonl`, once per feature and session unless --recompute (the next revision). Exit 0 measured,
1 unmeasured (the record says why), 2 bad input (nothing written).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from dkify import emit, hooks, paths, runlog, usage

SCHEMA = "dk.ground-usage.v1"
WRITERS = ("Write", "Edit", "MultiEdit")
_tool_uses, _shell_commands = usage._tool_uses, usage._shell_commands  # dkify.usage's two private readers, used here only


def _text(line: dict) -> object:
    message = line.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _is_prompt(line: dict) -> bool:
    """A user line with text and no tool result: the headless prompt, not an answer to a tool call."""
    content = _text(line)
    if line.get("type") != "user" or line.get("isSidechain") is True:
        return False
    if isinstance(content, str):
        return bool(content.strip())
    blocks = [b.get("type") for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    return "text" in blocks and "tool_result" not in blocks


def _writes_spec(line: dict, target: str) -> bool:
    """Whether a line's tool call writes the spec: an edit tool on its path, or a shell call that names it."""
    return any(b.get("name") in WRITERS and str((b.get("input") or {}).get("file_path", "")).endswith(target)
               for b in _tool_uses(line)) or any(t.endswith(target) for c in _shell_commands(line) for t in hooks.shell_targets(c))


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def measure(project: Path, feature: str, session: str, root: Path) -> dict:
    """The record's body for one session: the count, or `unmeasured` with the reason and every token null."""
    record = {"schema": SCHEMA, "revision": 1, "feature": feature, "agent_session_id": session, "window": None, "messages": None,
              "tokens": dict.fromkeys(usage.BUCKETS), "model_id": None, "models": None, "claude_version": None,
              "usage_basis": usage.USAGE_BASIS, "unmeasured": None}
    mains, subs = usage.session_files(root, session)
    if not mains:
        return {**record, "unmeasured": "transcript-missing"}
    files = {path: usage.read_lines(path) for path in [*mains, *subs]}
    prompts = [t for line in files[mains[0]] if _is_prompt(line) and (t := usage.parse_ts(line.get("timestamp")))]
    if not prompts:
        return {**record, "unmeasured": "prompt-not-found"}
    target = f".dk/specs/{feature}/spec.md"
    ends = [t for lines in files.values() for line in lines if (t := usage.parse_ts(line.get("timestamp"))) and t >= prompts[0]
            and _writes_spec(line, target)]
    if not ends:
        return {**record, "unmeasured": "spec-write-not-found"}
    window = (prompts[0], min(ends))
    parts = [p for path, lines in files.items() if (p := usage.usage(lines, window, main=path in mains))["messages"]]
    record["window"] = {"started_at": _iso(window[0]), "ended_at": _iso(window[1])}
    if not parts:
        return {**record, "unmeasured": "window-empty"}
    tokens = {b: sum(p["tokens"][b] for p in parts) if all(isinstance(p["tokens"][b], int) for p in parts) else None
              for b in usage.BUCKETS}
    models = sorted({m for p in parts for m in p["models"]})
    return {**record, "messages": sum(p["messages"] for p in parts), "tokens": tokens, "models": models,
            "model_id": parts[0]["model_id"], "claude_version": parts[0]["claude_version"]}


def _human(record: dict) -> str:
    if record["unmeasured"]:
        return f"{record['feature']} grounding cost: unmeasured ({record['unmeasured']})"
    t = record["tokens"]
    prompt = t["prompt"] if isinstance(t["prompt"], int) else 0
    total = prompt + sum(t[b] for b in ("cache_read", "cache_write") if isinstance(t[b], int))
    return f"{record['feature']} grounding cost: {total} input ({prompt} uncached), {t['completion']} output"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tokens a planning session spent before its spec existed (Claude Code only).")
    parser.add_argument("--session", required=True, help="the Claude Code session id to measure")
    parser.add_argument("--feature", required=True, help="the feature whose spec.md ends the window, NNN-name")
    parser.add_argument("--recompute", action="store_true", help="append the next revision of a record that already exists")
    parser.add_argument("--json", action="store_true", help="print the record as one JSON line")
    args = parser.parse_args(argv)
    project = paths.require_project()
    emit.configure(json_mode=args.json, project=project)
    if not usage.SESSION_ID.fullmatch(args.session) or not args.feature.strip():
        emit.event("error", "give a session id ([A-Za-z0-9_-]+) and a feature name", log=False)
        return 2
    seen = [r for r in runlog.read_jsonl(runlog.runs_dir(project) / "events.jsonl")
            if r.get("event") == "ground.usage" and r.get("feature") == args.feature and r.get("agent_session_id") == args.session]
    if seen and not args.recompute:
        print(json.dumps(seen[-1]) if args.json else _human(seen[-1]))
        return 1 if seen[-1]["unmeasured"] else 0
    record = measure(project, args.feature, args.session, usage.projects_root())
    record["revision"] = max((r.get("revision", 1) for r in seen), default=0) + 1
    emit.event("ground.usage", _human(record), **record)
    return 1 if record["unmeasured"] else 0


if __name__ == "__main__":
    sys.exit(main())
