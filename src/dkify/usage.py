"""Token usage per task attempt from Claude Code transcripts, and its `dk.run.v3` export (#615, FR-025).

`task verify` appends one `task.usage` (`dk.task-usage.v1`) per attempt it records, best effort; `dkify usage
capture|export|show` backfills, projects and reads them (004's contracts/task-usage.md, run-usage-export.md:
export prints records only on stdout or --out, diagnostics on stderr, and writes nothing under .dk/).
Transcripts: `<root>/<cwd>/<sid>.jsonl` (main) and `<root>/<cwd>/<sid>/subagents/agent-*.jsonl`, found by the
session id only; the last line per `message.id` counts; a main file skips sidechain lines; unknown is null,
never 0. No path, command or text from a transcript enters a record or a diagnostic. [PRIVY] [NOLOG]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TextIO

from dkify import __version__, emit, paths, runlog
from dkify.stack import STACKS

SESSION_ID = re.compile(r"[A-Za-z0-9_-]+")  # anything else names no file: `transcript-missing`
UNMEASURED = ("no-session-id", "transcript-missing", "verify-call-not-found", "window-empty")
CONTEXT_MODE_PREFIX = "mcp__plugin_context-mode_context-mode__"
CONTEXT_MODE_SERVER = "plugin_context-mode_context-mode"
USAGE_BASIS = "api-messages; compaction calls not included"
BUCKETS = ("prompt", "completion", "thinking", "cache_read", "cache_write")
_PLAIN = (("prompt", "input_tokens"), ("cache_read", "cache_read_input_tokens"), ("cache_write", "cache_creation_input_tokens"))
_TS = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?([Zz]|[+-][0-9]{2}:?[0-9]{2})?", re.ASCII)
Window = tuple[datetime, datetime]


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _count(value: object) -> bool:
    return _int(value) and value >= 0


# ----------------------------------------------------------------------------- transcripts

def projects_root(env: Mapping[str, str] | None = None) -> Path:
    """Where Claude Code keeps transcripts: `$CLAUDE_CONFIG_DIR/projects`, else `~/.claude/projects`."""
    config = (os.environ if env is None else env).get("CLAUDE_CONFIG_DIR")
    return Path(config) / "projects" if config else Path.home() / ".claude" / "projects"


def parse_ts(value: object) -> datetime | None:
    """An aware instant from `Z`, `+00:00` or dkify's `+0000` (naive is UTC); None for anything else."""
    if not isinstance(value, str) or not _TS.fullmatch(value):
        return None
    try:
        ts = datetime.fromisoformat(value.upper())
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def attempt_window(attempt: Mapping) -> Window | None:
    """`[ts - duration_ms, ts]` of a `dk.task-attempt.v1` line; None when either is unusable."""
    end = parse_ts(attempt.get("ts")) if isinstance(attempt, Mapping) else None
    duration = attempt.get("duration_ms") if end else None
    return (end - timedelta(milliseconds=duration), end) if end and _count(duration) else None


def session_files(root: Path, session_id: str) -> tuple[list[Path], list[Path]]:
    """`(main files, subagent files)` of one session, by directory listing only (it opens nothing)."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return [], []
    return tuple(sorted(p for p in Path(root).glob(pattern) if p.is_file())  # type: ignore[return-value]
                 for pattern in (f"*/{session_id}.jsonl", f"*/{session_id}/subagents/agent-*.jsonl"))


def read_lines(path: Path, opener: Callable = open) -> list[dict]:
    """Every JSON object line of `path`; a torn or non-JSON line is skipped. OSError propagates."""
    out = []
    with opener(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            try:
                line = json.loads(raw) if raw.strip() else None
            except (ValueError, RecursionError):
                continue
            if isinstance(line, dict):
                out.append(line)
    return out


def _is_subagent(path: Path) -> bool:
    return Path(path).parent.name == "subagents"


def _in_window(lines: list[dict], window: Window, main: bool, kind: str = "assistant") -> Iterable[tuple[datetime, dict]]:
    """`(time, line)` of each `kind` line inside `window`, in file order; `main` skips sidechain lines."""
    for line in lines:
        if line.get("type") == kind and not (main and line.get("isSidechain") is True):
            ts = parse_ts(line.get("timestamp"))
            if ts is not None and window[0] <= ts <= window[1]:
                yield ts, line


def _tool_uses(line: dict) -> Iterable[dict]:
    message = line.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    yield from (b for b in (content if isinstance(content, list) else ()) if isinstance(b, dict) and b.get("type") == "tool_use")


def _shell_commands(line: dict) -> Iterable[str]:
    """Shell text of a line's calls: `Bash` `command`, Context Mode's `ctx_execute` shell `code`, each
    `ctx_batch_execute` command (a dict's `command` or a string). `ctx_execute_file` is not a shell call."""
    for block in _tool_uses(line):
        name, args = block.get("name"), block.get("input")
        if not isinstance(args, dict):
            continue
        batch = args.get("commands") if name == CONTEXT_MODE_PREFIX + "ctx_batch_execute" else None
        found = ([args.get("command")] if name == "Bash" else
                 [args.get("code")] if name == CONTEXT_MODE_PREFIX + "ctx_execute" and args.get("language") == "shell" else
                 [e.get("command") if isinstance(e, dict) else e for e in batch] if isinstance(batch, list) else [])
        yield from (c for c in found if isinstance(c, str))


def find_verify_file(files: list[Path], task: str, window: Window, opener: Callable = open) -> tuple[Path, str] | None:
    """`(path, "subagent" | "session")` of the file holding the latest `task verify|abandon <task>` call in
    `window`; None when no readable file holds one."""
    if not isinstance(task, str) or not task:
        return None
    call = re.compile(rf"\btask\s+(?:verify|abandon)\s+(?i:{re.escape(task)})\b")
    best: tuple[datetime, Path] | None = None
    for path in files:
        try:
            lines = read_lines(path, opener)
        except OSError:
            continue
        for ts, line in _in_window(lines, window, not _is_subagent(path)):
            if (best is None or ts > best[0]) and any(call.search(c) for c in _shell_commands(line)):
                best = (ts, Path(path))
    return None if best is None else (best[1], "subagent" if _is_subagent(best[1]) else "session")


def _message_tokens(used: dict) -> dict:
    """One message's five buckets; a value that is not a count stays as it is (it nulls its bucket)."""
    tokens = {bucket: used.get(key) for bucket, key in _PLAIN}
    output, details = used.get("output_tokens"), used.get("output_tokens_details")
    thinking = details.get("thinking_tokens") if isinstance(details, dict) else None
    split = _count(output) and _count(thinking) and thinking <= output
    tokens["completion"], tokens["thinking"] = (output - thinking, thinking) if split else (output, None)
    return tokens


def _counted(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """The API-message lines `usage` counts, in file order: per `message.id`, its last line in `window`
    (`<synthetic>` messages and lines without an id or a usage object are no API messages)."""
    last: dict[str, tuple[int, dict]] = {}
    for index, (_, line) in enumerate(_in_window(lines, window, main)):
        message = line.get("message")
        if isinstance(message, dict) and message.get("model") != "<synthetic>" and isinstance(message.get("usage"), dict) \
                and isinstance(message.get("id"), str) and message["id"]:
            last[message["id"]] = (index, line)
    return [line for _, line in sorted(last.values(), key=lambda pair: pair[0])]


def message_tokens(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """Each counted message's five buckets, in file order: the very messages `usage` sums."""
    return [_message_tokens(line["message"]["usage"]) for line in _counted(lines, window, main=main)]


def usage(lines: list[dict], window: Window, *, main: bool) -> dict:
    """`{messages, tokens, model_id, models, claude_version}` of the API messages in `window`, once per
    message; zero messages gives `messages: 0` with every token null (`window-empty`)."""
    counted = _counted(lines, window, main=main)
    per = [_message_tokens(line["message"]["usage"]) for line in counted]
    tokens = {b: sum(t[b] for t in per) if per and all(_count(t[b]) for t in per) else None for b in BUCKETS}
    by_model: dict[str, int] = {}
    for line in counted:
        model, output = line["message"].get("model"), line["message"]["usage"].get("output_tokens")
        if isinstance(model, str) and model:
            by_model[model] = by_model.get(model, 0) + (output if _count(output) else 0)
    models = sorted(by_model)
    version = counted[-1].get("version") if counted else None
    return {"messages": len(counted), "tokens": tokens, "model_id": max(models, key=by_model.__getitem__) if models else None,
            "models": models, "claude_version": version if isinstance(version, str) and version else None}


def compactions(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """Completed compactions in `window` (`compact_boundary` lines with a zoned timestamp, an auto|manual
    trigger and pre/post token counts; an invalid one is dropped), in time order, `rereads_after` None."""
    found = []
    for index, (at, line) in enumerate(_in_window(lines, window, main, kind="system")):
        meta = line.get("compactMetadata") if isinstance(line.get("compactMetadata"), dict) else {}
        if line.get("subtype") == "compact_boundary" and _TS.fullmatch(line["timestamp"])[2] \
                and meta.get("trigger") in ("auto", "manual") and _count(meta.get("preTokens")) and _count(meta.get("postTokens")):
            found.append((at, index, {"at": at.astimezone(timezone.utc).isoformat(), "trigger": meta["trigger"],
                                      "tokens_before": meta["preTokens"], "tokens_after": meta["postTokens"], "rereads_after": None}))
    return [entry for _, _, entry in sorted(found, key=lambda item: item[:2])]


def tool_calls(lines: list[dict], window: Window, *, main: bool) -> list[tuple[datetime, ToolCall]]:
    """Each `tool_use` in `window`, once by its id, with its line's time: a `*read*` tool naming a file is a
    read, `Bash` goes through `shell_reads` against the line's `cwd`, anything else is a bare call (#537)."""
    calls: list[tuple[datetime, ToolCall]] = []
    seen: set = set()
    for ts, line in _in_window(lines, window, main):
        for block in _tool_uses(line):
            bid = block.get("id")
            if bid is not None and (not isinstance(bid, str) or bid in seen):
                continue
            seen.add(bid)
            name = block.get("name") if isinstance(block.get("name"), str) else ""
            args = block.get("input") if isinstance(block.get("input"), dict) else {}
            path = next((args[k] for k in ("file_path", "notebook_path", "path") if isinstance(args.get(k), str) and args[k]), None)
            if "read" in name.lower() and path:
                calls.append((ts, ToolCall(name, read=path, span=offset_span(args.get("offset"), args.get("limit")))))
            elif name == "Bash":
                cwd, command = line.get("cwd"), args.get("command")
                got = shell_reads(command if isinstance(command, str) else "", cwd=cwd if isinstance(cwd, str) else None)
                calls.append((ts, ToolCall(name, shell=True, shell_reads=got.reads, shell_partial=got.partial, classified=got.classified)))
            else:
                calls.append((ts, ToolCall(name)))
    return calls


def rereads(calls: list[tuple[datetime, ToolCall]], boundaries: list[datetime]) -> list[int]:
    """Per boundary: how many distinct files read at or before it are read again after it."""
    return [len(files_read(c for t, c in calls if t <= b) & files_read(c for t, c in calls if t > b)) for b in boundaries]


def measure_compactions(lines: list[dict], window: Window, *, main: bool) -> list[dict]:
    """`compactions` with `rereads_after` counted from the same window's tool calls."""
    entries = compactions(lines, window, main=main)
    counts = rereads(tool_calls(lines, window, main=main), [parse_ts(e["at"]) for e in entries])
    return [{**entry, "rereads_after": count} for entry, count in zip(entries, counts)]


def load_state(main_lines: list[dict]) -> str:
    """`loaded`, `failed` or `absent` for Context Mode, from a session's main lines: the last
    `deferred_tools_delta` that mentions the server decides; listing it as failed wins over adding a tool."""
    state = "absent"
    for line in main_lines:
        att = line.get("attachment") if line.get("type") == "attachment" else None
        if not isinstance(att, dict) or att.get("type") != "deferred_tools_delta":
            continue
        added, failed = att.get("addedNames"), att.get("failedMcpServers")
        if isinstance(failed, list) and any(isinstance(n := (e.get("name") if isinstance(e, dict) else e), str)
                                            and n.replace(":", "_") == CONTEXT_MODE_SERVER for e in failed):
            state = "failed"
        elif isinstance(added, list) and any(isinstance(n, str) and n.startswith(CONTEXT_MODE_PREFIX) for n in added):
            state = "loaded"
    return state


def read_request(project: Path, session_id: str) -> dict | None:
    """`.dk/runs/context-mode/<sid>/request.json` when it is a v1 request object, else None."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return None
    try:
        data = json.loads((Path(project) / ".dk/runs/context-mode" / session_id / "request.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == "dk.context-mode-request.v1" else None


def cohort(session_id: str | None, root: Path, request: dict | None, *,
           opener: Callable = open) -> tuple[list[dict] | None, dict | None, str | None]:
    """`(extensions, context_mode, warning)`: `extensions` names Context Mode only on proof of load, is `[]`
    when the session did not load it, and None (cohort unknown) when its main transcript cannot be read."""
    if not isinstance(session_id, str) or not session_id:
        return [], None, None
    asked_on = request is not None and request.get("arm") == "on"
    lines: list[dict] | None = None
    if main := session_files(root, session_id)[0]:
        try:
            lines = [line for path in main for line in read_lines(path, opener)]
        except OSError:
            lines = None
    if lines is None:
        return None, None if request is None else {"requested": asked_on, "loaded": False}, \
            "cohort unknown: the session's main transcript cannot be read"
    if load_state(lines) == "loaded":
        if request is None:
            return [{"name": "context-mode", "version": "unknown", "patch_sha": None}], None, None
        return [{"name": "context-mode", "version": request.get("version"), "patch_sha": request.get("patch_sha")}], \
            {"requested": asked_on, "loaded": True}, None
    if request is None:
        return [], None, None
    warning = f"Context Mode was requested for session {session_id} but did not load" if asked_on else None
    return [], {"requested": asked_on, "loaded": False}, warning


# ----------------------------------------------------------------------------- shell reads (#537 at 2a80cc75)
# A read is `cat|nl|head|tail|sed -n '<range>p'` on literal paths, piped only into narrowers; anything that may
# expand, redirect or write refuses the whole line (pinned by tests/fixtures/shell-reads/pr537-vectors.json).
# Spans are 1-based inclusive `(first, last)`: `last` None runs to the end, a negative `first` counts from it.

Span = tuple[int, int | None] | None
NARROWERS = frozenset({"grep", "egrep", "fgrep", "rg", "cut", "sort", "uniq", "tr", "column"})
QUIET = frozenset({"grep", "egrep", "fgrep", "rg", "ls", "find", "wc", "pwd", "echo", "printf", "true"})
FIND_ACTIONS = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"})
STATEFUL = frozenset({"source", ".", "eval", "exec", "pushd", "popd", "builtin", "command", "alias", "function"})
_STDERR = re.compile(r"2>(?:&1|\s*/dev/null)(?=[\s;|&]|$)")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_SED_RANGE = re.compile(r"\s*(\d+)\s*(?:,\s*(\d+|\$)\s*)?p\s*")
_CAT_FLAGS = re.compile(r"-[AbeElnstTuv]+")
_NL_FLAGS = re.compile(r"-(?:b[atn]|n(?:ln|rn|rz))")
_UNKNOWN, _COUNTED, _UNSET = "unknown", "counted", object()  # _COUNTED: piped into `wc`; _UNSET: cwd after `cd -`


@dataclass(frozen=True)
class ShellReads:
    reads: tuple[tuple[str, Span], ...] = ()  # files read with a nameable range
    partial: tuple[str, ...] = ()  # files read through a filter that keeps no nameable range
    classified: bool = False  # every command in the line was accounted for


@dataclass(frozen=True)
class ToolCall:
    """One tool call: its name and the files it read, nothing else. [PRIVY]"""
    name: str
    read: str | None = None
    span: tuple[int, int | None] | None = None
    shell: bool = False
    shell_reads: tuple[tuple[str, tuple[int, int | None] | None], ...] = ()
    shell_partial: tuple[str, ...] = ()
    classified: bool = False


def shell_reads(command: str, cwd: str | None = None) -> ShellReads:
    """The files `command` read. Refused lines read nothing and are unclassified."""
    tokens = _tokens(command)
    if tokens is None:
        return ShellReads()
    reads: list[tuple[str, Span]] = []
    partial: list[str] = []
    classified, here = True, cwd
    for words in _split(tokens, (";", "&&", "||")):
        stages = [_strip_assignments(s) for s in _split(words, ("|",), keep_empty=True)]
        if not all(stages):
            classified = False
            continue
        name = os.path.basename(stages[0][0])
        if name in STATEFUL:
            return ShellReads(tuple(reads), tuple(partial), False)
        if name == "cd" and len(stages) == 1:
            target = stages[0][1:]
            if len(target) == 1 and target[0] != "-" and here is not _UNSET:
                here = _resolve(target[0], here)
            else:
                here, classified = _UNSET, False
            continue
        found = _read(stages)
        if found is _COUNTED:
            continue
        if found is None:
            classified = classified and _quiet(stages)
            continue
        files, span, narrowed = found
        if here is _UNSET and not all(os.path.isabs(f) for f in files):
            classified = False
            continue
        for f in files:
            path = _resolve(f, None if here is _UNSET else here)
            partial.append(path) if narrowed else reads.append((path, span))
    return ShellReads(tuple(reads), tuple(partial), classified)


def _tokens(command: str) -> list[str] | None:
    """Words and the operators `;` `&&` `||` `|`, or None for anything refused."""
    text, out, quote, i = command.replace("\\\n", ""), [], None, 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            quote = None if c == "'" else quote
        elif quote == '"':
            if c == "\\":  # `"a\\|b"`: an escape, or a literal backslash; never an expansion
                out.append(text[i:i + 2])
                i += 2
                continue
            if c in "$`":
                return None
            quote = None if c == '"' else quote
        elif c in "'\"":
            quote = c
        elif c == "#" and (not out or out[-1] in " \t;|&"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        elif c == "2" and (not out or out[-1] in " \t") and (m := _STDERR.match(text, i)):
            i = m.end()
            continue
        elif c == "&":
            if text[i:i + 2] != "&&":
                return None
            out.append("&&")
            i += 2
            continue
        elif c in "$`*?[]{}()<>~\\!" or c == "|" and text[i:i + 2] == "|&":
            return None
        out.append(";" if c == "\n" and quote is None else c)
        i += 1
    if quote is not None:
        return None
    lexer = shlex.shlex("".join(out), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    return None if any(set(t) <= set(";&|") and t not in (";", "&&", "||", "|") for t in tokens) else tokens


def _split(tokens: list[str], separators: tuple[str, ...], *, keep_empty: bool = False) -> list[list[str]]:
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token not in separators:
            parts[-1].append(token)
        elif parts[-1] or keep_empty:
            parts.append([])
    return [p for p in parts[:-1] if p or keep_empty] + ([parts[-1]] if parts[-1] or keep_empty else [])


def _strip_assignments(words: list[str]) -> list[str]:
    i = 0
    while i < len(words) and _ASSIGNMENT.match(words[i]):
        i += 1
    return words[i:]


def _read(stages: list[list[str]]):
    """`(files, span, narrowed)` when the pipeline reads files into the output; `_COUNTED` when it reads
    them only to count (`| wc`); None when it is no plain read."""
    first = _stage(stages[0])
    if first is None or not first[0]:
        return None
    files, op = first
    if len(files) > 1 and op[0] != "all":
        return None  # head/tail print per-file headers and ranges
    span = _apply(op, None)
    narrowed = span is _UNKNOWN
    for words in stages[1:]:
        name = os.path.basename(words[0])
        if name == "wc":
            return _COUNTED
        if name in NARROWERS:
            narrowed = True
            continue
        step = _stage(words)
        if step is None or step[0]:
            return None  # a writer, something unknown, or a stage naming its own files
        if len(files) > 1 and step[1][0] != "all":
            narrowed = True  # a range over the files joined is no range of either
        elif not narrowed:
            span = _apply(step[1], span)
            narrowed = span is _UNKNOWN
    return files, (None if narrowed else span), narrowed


def _stage(words: list[str]):
    """`(files, op)` for a plain reading stage, else None; `op` is `("all",)`, `("head", n)`, `("tail", n)`,
    `("tail_from", k)` or `("lines", first, last_or_None)`."""
    name, args = os.path.basename(words[0]), words[1:]
    files: list[str] = []
    op: tuple = ("all",)
    script, quiet, options, i = None, False, True, 0
    while i < len(args):
        arg = args[i]
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-") and arg != "-":
            if name == "cat" and not _CAT_FLAGS.fullmatch(arg):
                return None
            if name == "nl":
                pair = arg in ("-b", "-n") and i + 1 < len(args)
                if not _NL_FLAGS.fullmatch(arg + args[i + 1] if pair else arg):
                    return None
                i += pair
            elif name in ("head", "tail"):
                if (parsed := _lines_option(name, args, i)) is None:
                    return None
                op, i = parsed[0] or op, parsed[1]
            elif name == "sed":
                if arg in ("--quiet", "--silent") or re.fullmatch(r"-[nEr]+", arg):
                    quiet = quiet or "n" in arg or arg.startswith("--")
                elif arg == "-e" and i + 1 < len(args) and script is None:
                    script, i = args[i + 1], i + 1
                else:
                    return None  # -i, -f, -s, --in-place, anything unknown
            elif name != "cat":
                return None
        elif arg == "-":
            return None
        elif name == "sed" and script is None:
            script = arg
        else:
            files.append(arg)
        i += 1
    if name == "sed":
        lines = _SED_RANGE.fullmatch(script or "")
        if not quiet or lines is None or len(files) > 1 or int(lines.group(1)) < 1:
            return None  # without -n sed prints every line; other scripts may write
        first, last = int(lines.group(1)), lines.group(2)
        end = first if last is None else (None if last == "$" else int(last))
        if end is not None and end < first:
            return None
        op = ("lines", first, end)
    elif name in ("head", "tail"):
        op = (name, 10) if op == ("all",) else op
    elif name not in ("cat", "nl"):
        return None
    return None if any(f.startswith(("/dev/", "/proc/")) for f in files) else (files, op)


def _lines_option(name: str, args: list[str], i: int):
    """head/tail's option at `args[i]`: `(op, or None for a no-op flag, index)`, or None."""
    arg = args[i]
    if arg in ("-q", "-v", "--quiet", "--silent", "--verbose"):
        return None, i
    if arg in ("-n", "--lines") and i + 1 < len(args):
        value, i = args[i + 1], i + 1
    elif arg.startswith(("--lines=", "-n")) and arg not in ("--lines=", "-n"):
        value = arg.split("=", 1)[1] if arg.startswith("--lines=") else arg[2:]
    elif arg[1:].isdigit():
        value = arg[1:]
    else:
        return None  # -c (bytes), -f (follow), anything else
    if name == "tail" and value.startswith("+") and value[1:].isdigit() and int(value[1:]) > 0:
        return ("tail_from", int(value[1:])), i
    return ((name, int(value)), i) if value.isdigit() and int(value) > 0 else None  # `head -n -5`: no nameable range


def _apply(op: tuple, span: Span):
    """The part of `span` (None for the whole file) that `op` keeps, or `_UNKNOWN`."""
    kind = op[0]
    if kind == "all":
        return span
    first, last = (1, None) if span is None else span
    if first < 0:  # the last -first lines, whose line numbers nobody knows
        return (-min(-first, op[1]), None) if kind == "tail" else _UNKNOWN
    if kind == "head":
        new = (first, first + op[1] - 1)
    elif kind == "tail_from":
        new = (first + op[1] - 1, None)
    elif kind == "lines":
        new = (first + op[1] - 1, None if op[2] is None else first + op[2] - 1)
    elif last is None:  # tail of a range that runs to the end of the file
        return (-op[1], None) if first == 1 else _UNKNOWN
    else:
        new = (max(first, last - op[1] + 1), last)
    if last is not None:
        new = (new[0], last if new[1] is None else min(new[1], last))
    if new[1] is not None and new[1] < new[0]:
        return _UNKNOWN
    return None if new == (1, None) else new


def _quiet(stages: list[list[str]]) -> bool:
    """A pipeline that prints no file's contents: `grep -rn x src | head`, `ls | wc -l`."""
    name = os.path.basename(stages[0][0])
    if name not in QUIET or (name == "find" and FIND_ACTIONS & set(stages[0])):
        return False
    return all(os.path.basename(w[0]) in NARROWERS | {"wc"} or ((s := _stage(w)) is not None and not s[0]) for w in stages[1:])


def _resolve(path: str, cwd) -> str:
    return os.path.normpath(path if os.path.isabs(path) or not cwd else os.path.join(cwd, path))


def files_read(calls: Iterable[ToolCall]) -> frozenset[str]:
    """The distinct files the calls read, spans dropped: read-tool paths, plain and filtered shell reads."""
    calls = tuple(calls)
    return frozenset({c.read for c in calls if c.read} | {p for c in calls for p, _ in c.shell_reads}
                     | {p for c in calls for p in c.shell_partial})


def offset_span(offset, limit) -> Span:
    """Claude's `Read(offset, limit)` as lines, from integers only; the whole file is None."""
    first = offset if type(offset) is int and offset >= 1 else 1
    count = limit if type(limit) is int and limit >= 1 else None
    return None if (first, count) == (1, None) else (first, None if count is None else first + count - 1)


# ----------------------------------------------------------------------------- capture: task.usage

def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def measure(project: Path, attempt: dict, *, root: Path, opener: Callable = open) -> dict:
    """The `task.usage` body of one attempt line (all but `ts`/`event`/`message`), `_warning` included."""
    sid = attempt.get("agent_session_id") if isinstance(attempt.get("agent_session_id"), str) and attempt["agent_session_id"] else None
    window = attempt_window(attempt)
    extensions, context_mode, warning = cohort(sid, root, read_request(project, sid) if sid else None, opener=opener)
    record = {"schema": "dk.task-usage.v1", "revision": 1, **{k: attempt.get(k) for k in ("run_id", "feature", "task", "attempt", "agent")},
              "agent_session_id": sid, "context": None, "claude_version": None,
              "window": {"started_at": _iso(window[0]), "ended_at": _iso(window[1])} if window else None,
              "model_id": None, "models": None, "messages": None, "tokens": dict.fromkeys(BUCKETS), "usage_source": "transcript",
              "usage_basis": USAGE_BASIS, "compactions": None, "extensions": extensions, "context_mode": context_mode, "unmeasured": None}
    record["unmeasured"] = _locate(record, sid, window, root, opener, attempt.get("task"))
    record["_warning"] = warning  # the caller pops it; it never reaches the log
    return record


def _opens(path: Path, opener: Callable) -> bool:
    try:
        with opener(path, encoding="utf-8", errors="replace"):
            return True
    except OSError:
        return False


def _locate(record: dict, sid: str | None, window, root: Path, opener: Callable, task) -> str | None:
    """Fill the measured fields of `record` in place; the reason it cannot, or None."""
    if sid is None:
        return "no-session-id"
    files = [p for group in session_files(root, sid) for p in group] if window else []
    if not any(map(lambda path: _opens(path, opener), files)):
        return "transcript-missing"
    if (found := find_verify_file(files, task if isinstance(task, str) else "", window, opener)) is None:
        return "verify-call-not-found"
    try:
        lines = read_lines(found[0], opener)
    except OSError:
        return "transcript-missing"
    main = found[1] == "session"
    used = usage(lines, window, main=main)
    if used["messages"] == 0:
        return "window-empty"
    record.update(context=found[1], compactions=measure_compactions(lines, window, main=main),
                  **{k: used[k] for k in ("claude_version", "model_id", "models", "messages", "tokens")})
    return None


def _human(n: int) -> str:
    return f"{n / 1_000_000:.2f}M" if n >= 1_000_000 else f"{n / 1_000:.0f}k" if n >= 1_000 else str(n)


def _message(record: dict) -> str:
    task, t = record["task"], record["tokens"]
    if record["unmeasured"]:
        return f"{task} usage: unmeasured ({record['unmeasured']})"
    known = [t[k] for k in ("prompt", "cache_read", "cache_write")]
    total = _human(sum(known)) if all(_int(p) for p in known) else "unknown"
    prompt, completion = (_human(t[k]) if _int(t[k]) else "unknown" for k in ("prompt", "completion"))
    n = len(record["compactions"])
    return f"{task} usage: {total} input ({prompt} uncached), {completion} output, {n} compaction{'' if n == 1 else 's'}"


def parse_since(text: str) -> datetime | None:
    """A bare `YYYY-MM-DD` is its UTC midnight; else an RFC 3339 instant; None when neither."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return parse_ts(text)
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


def _events(project: Path) -> list[dict]:
    return [r for r in runlog.read_jsonl(runlog.runs_dir(project) / "events.jsonl") if r.get("event") == "task.usage"]


def _scope(project: Path, since: datetime | None, feature: str | None) -> Iterable[dict]:
    """Attempt lines (`merged` dropped) of `feature`, at or after `since` (on the attempt `ts`)."""
    from dkify import report

    for attempt in report.attempt_lines(runlog.attempts(project)):
        if (feature is None or attempt.get("feature") == feature) and \
                (since is None or ((ts := parse_ts(attempt.get("ts"))) is not None and ts >= since)):
            yield attempt


def _append(project: Path, attempt: dict, root: Path, revision: int) -> tuple[dict, str | None]:
    record = measure(project, attempt, root=root)
    warning, record["revision"] = record.pop("_warning"), revision
    emit.event("task.usage", _message(record), **record)
    if warning:
        emit.warn(warning, run_id=record["run_id"], session=record["agent_session_id"])
    return record, warning


def after_attempt(project: Path, attempt: dict, env: Mapping[str, str] | None = None) -> None:
    """`task verify`'s capture of the attempt line it just recorded: one `task.usage` (revision 1: the run id
    is new), best effort. It never raises and never emits a result; no transcript records `unmeasured`."""
    environ = os.environ if env is None else env
    try:
        if environ.get("DKIFY_NO_EVENTS") or not attempt.get("run_id"):
            return
        _append(project, attempt, projects_root(environ), 1)
    except Exception as exc:  # noqa: BLE001 — usage is a measurement, never part of the verdict
        emit.warn(f"usage capture skipped for {attempt.get('task')}: {type(exc).__name__}")


def capture(project: Path, *, since: str | None = None, feature: str | None = None,
            session: str | None = None, recompute: bool = False, env: Mapping[str, str] | None = None) -> int:
    """Append a `task.usage` per attempt in scope that has none (all of them with `recompute`, as a new
    revision); 1 when a requested Context Mode did not load or `session` matched nothing, 2 on bad input."""
    environ = os.environ if env is None else env
    if environ.get("DKIFY_NO_EVENTS"):
        emit.warn("DKIFY_NO_EVENTS is set: emit would drop the usage records silently; unset it and run again")
        return 2
    if since is not None and (since_at := parse_since(since)) is None:
        emit.warn(f"--since {since!r} is neither YYYY-MM-DD nor an RFC 3339 time")
        return 2
    root, scope = projects_root(environ), []
    for attempt in _scope(project, since_at if since is not None else None, feature):
        if session is not None and attempt.get("agent_session_id") != session:
            continue
        if not attempt.get("run_id"):
            emit.warn(f"attempt {attempt.get('task')} has no run_id; it cannot be keyed and is skipped")
            continue
        scope.append(attempt)
    revisions: dict[str, int] = {}
    for row in _events(project):
        if isinstance(rid := row.get("run_id"), str) and _int(row.get("revision")):
            revisions[rid] = max(revisions.get(rid, 0), row["revision"])
    code = 0
    if session is not None and not scope:
        emit.warn(f"no attempt in this project carries session {session}")
        code = 1
    measured, unmeasured, warnings = 0, {}, 0
    for attempt in scope:
        rid = attempt["run_id"]
        if rid in revisions and not recompute:
            continue
        record, warning = _append(project, attempt, root, revisions.get(rid, 0) + 1)
        if reason := record["unmeasured"]:
            unmeasured[reason] = unmeasured.get(reason, 0) + 1
        else:
            measured += 1
        warnings += bool(warning)
        if (cm := record["context_mode"]) and cm.get("requested") and not cm.get("loaded"):
            code = 1
    after = {r.get("run_id") for r in _events(project)}
    without = sum(1 for a in scope if a["run_id"] not in after)
    detail = ", ".join(f"{reason}: {n}" for reason, n in sorted(unmeasured.items()))
    emit.result({"measured": measured, "unmeasured": unmeasured, "without_usage": without, "warnings": warnings},
                f"measured {measured}, unmeasured {sum(unmeasured.values())}{f' ({detail})' if detail else ''}, without usage {without}")
    return code


def show(project: Path, *, run: str | None = None) -> int:
    """The latest revision per `run_id` (or of one run): a human line each, or the records as JSON."""
    latest: dict[str, dict] = {}
    for row in _events(project):
        rid = row.get("run_id")
        if isinstance(rid, str) and run in (None, rid) and (row.get("revision") or 0) >= (latest.get(rid, {}).get("revision") or 0):
            latest[rid] = row
    if run is not None and not latest:
        emit.warn(f"no task.usage record for run {run}")
        return 1
    if emit.JSON:
        emit.result({"records": list(latest.values())})
    for row in latest.values() if not emit.JSON else ():
        emit.say(f"{row.get('run_id')} r{row.get('revision')}: {row.get('message', '')}")
    return 0


# ----------------------------------------------------------------------------- dk.run.v3: projection, check, export

#: `dk.task-attempt.v1` outcome -> `dk.run.v3` outcome (`merged` is no attempt and projects nothing).
OUTCOME = {"done": "done", "gate_failed": "gate_failed", "blocked": "blocked", "timeout": "timeout",
           "env_failed": "blocked", "abandoned": "cancelled", "awaiting_merge": "done"}
NEVER_RAN_EXIT = 2  # a gate recorded with `exit: null` never ran: this exit code, `passed: false`
_COMPACTION = ("at", "trigger", "tokens_before", "tokens_after", "rereads_after")
_DKIFY_TS = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?)([+-])([0-9]{2})([0-9]{2})", re.ASCII)


def rfc3339(ts: str) -> str:
    """dkify's `...+0000` time as RFC 3339 (`...+00:00`); anything else unchanged, for validation to judge."""
    return f"{m[1]}{m[2]}{m[3]}:{m[4]}" if (m := _DKIFY_TS.fullmatch(ts)) else ts


def _pick(value: object, keys: tuple[str, ...]) -> object:
    """`value` rebuilt with exactly `keys` (absent -> null); a non-object passes through for validation to name."""
    return {key: value.get(key) for key in keys} if isinstance(value, dict) else value


def _gate(entry: object) -> object:
    if not isinstance(entry, dict):
        return entry
    code, passed, command = entry.get("exit"), entry.get("passed"), entry.get("command")
    return {"name": entry.get("name"), "command": command if isinstance(command, str) else "",  # "" = not recorded (pre-3.6)
            "exit_code": NEVER_RAN_EXIT if code is None else code, "elapsed_ms": entry.get("ms"),
            "passed": False if code is None else passed if isinstance(passed, bool) else code == 0}


def project_run(attempt: dict, usage: dict) -> dict:
    """The `dk.run.v3` document of one attempt line and one of its `task.usage` revisions (contract §10)."""
    ts, duration, gates, files = attempt.get("ts"), attempt.get("duration_ms"), attempt.get("gates"), attempt.get("files")
    ended_at = rfc3339(ts) if isinstance(ts, str) else ts
    end = parse_ts(ended_at) if isinstance(ts, str) else None
    started_at = None
    if end is not None and _int(duration):
        moment, micro = end - timedelta(milliseconds=duration), (end - timedelta(milliseconds=duration)).microsecond
        started_at = moment.isoformat(timespec="seconds" if micro == 0 else "milliseconds" if micro % 1000 == 0 else "microseconds")
    rebuilt = lambda value, keys: [_pick(i, keys) for i in value] if isinstance(value, list) else value  # noqa: E731
    return {
        "schema": "dk.run.v3", "run_id": attempt.get("run_id"), "feature": attempt.get("feature"), "task_id": attempt.get("task"),
        "attempt": attempt.get("attempt"), "command": "dk-swarm" if attempt.get("swarm_run") else "dk-implement", "kind": "task",
        "outcome": OUTCOME.get(attempt.get("outcome")), "dry_run": False, "revision": usage.get("revision"),
        "files_touched_count": 0 if files is None else len(files) if isinstance(files, list) else None,
        "gates": [_gate(g) for g in gates] if isinstance(gates, list) else [] if gates is None else gates,
        "agent": attempt.get("agent"), "agent_session_id": attempt.get("agent_session_id"), "agent_profile": None,
        "model_id": usage.get("model_id"), "model_alias": attempt.get("model"), "commit_sha": attempt.get("commit"),
        "started_at": started_at, "ended_at": ended_at, "tokens": _pick(usage.get("tokens"), BUCKETS),
        "compactions": rebuilt(usage.get("compactions"), _COMPACTION),
        "extensions": rebuilt(usage.get("extensions"), ("name", "version", "patch_sha")),
        "cost_actual_usd": None, "cost_estimate_usd": None, "cost_is_stale": None, "turns": None, "parent_run_id": None,
        "result_channel": None, "workspace_id": None, "repository_id": None, "source_revision": None, "remote_hash": None,
    }


def line(document: dict) -> str:
    """One NDJSON record: compact JSON, sorted keys, ASCII, `\\n`."""
    return json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n"


class UnsupportedKeyword(Exception):
    """The schema uses a keyword, form or format `problems` does not implement: a schema change never passes unchecked."""


def _regex(value: object) -> bool:
    try:
        return isinstance(value, str) and re.compile(value) is not None
    except re.error:
        return False


_SCALAR_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
_FORMS: dict[str, Callable[[object], bool]] = {
    **dict.fromkeys(("$schema", "$id", "title", "description", "const"), lambda v: True),
    "type": lambda v: v != [] and all(isinstance(n, str) and n in (*_SCALAR_TYPES, "integer", "number") for n in (v if isinstance(v, list) else [v])),
    "enum": lambda v: isinstance(v, list), "required": lambda v: isinstance(v, list) and all(isinstance(n, str) for n in v),
    "properties": lambda v: isinstance(v, dict), "additionalProperties": lambda v: isinstance(v, bool),
    "items": lambda v: isinstance(v, dict), "minimum": lambda v: _int(v) or isinstance(v, float),
    "minLength": _int, "maxLength": _int, "pattern": _regex, "format": lambda v: v == "date-time",
}
_DATE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})", re.ASCII)


def load_run_v3() -> dict:
    """The shipped `dk.run.v3` schema (share/data, byte for byte `schemas/dk.run.v3.json`); never overridden."""
    return paths.data("dk.run.v3")


def _esc(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _check_schema(schema: object, at: str) -> None:
    if not isinstance(schema, dict):
        raise UnsupportedKeyword(f"schema must be an object (schema pointer {at!r})")
    for key, val in schema.items():
        here = f"{at}/{_esc(key)}"
        if key not in _FORMS or not _FORMS[key](val):
            raise UnsupportedKeyword(f"{'unsupported form of' if key in _FORMS else 'unsupported keyword'} {key!r} (schema pointer {here!r})")
        for name, sub in val.items() if key == "properties" else ():
            _check_schema(sub, f"{here}/{_esc(name)}")
        if key == "items":
            _check_schema(val, here)


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _same(a: object, b: object) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return a == b if _number(a) and _number(b) else type(a) is type(b) and a == b


def _type_ok(value: object, name: str) -> bool:
    if name in ("integer", "number"):
        return _number(value) and (name == "number" or isinstance(value, int) or value.is_integer())
    return isinstance(value, _SCALAR_TYPES[name])


def _walk(inst: object, schema: dict, ptr: str, out: list[tuple[str, str]]) -> None:
    names = schema["type"] if isinstance(schema.get("type"), list) else [schema["type"]] if "type" in schema else []
    if names and not any(_type_ok(inst, n) for n in names):
        out.append((ptr, f"expected type {' or '.join(names)}, got {type(inst).__name__}"))
    if "enum" in schema and not any(_same(inst, c) for c in schema["enum"]):
        out.append((ptr, f"{inst!r} is not one of {schema['enum']!r}"))
    if "const" in schema and not _same(inst, schema["const"]):
        out.append((ptr, f"expected const {schema['const']!r}, got {inst!r}"))
    if isinstance(inst, dict):
        out += [(ptr, f"missing required property {n!r}") for n in schema.get("required", ()) if n not in inst]
        for key, val in inst.items():
            if key in schema.get("properties", {}):
                _walk(val, schema["properties"][key], f"{ptr}/{_esc(key)}", out)
            elif schema.get("additionalProperties") is False:
                out.append((f"{ptr}/{_esc(key)}", f"additional property {key!r} is not allowed"))
    elif isinstance(inst, list) and "items" in schema:
        for i, val in enumerate(inst):
            _walk(val, schema["items"], f"{ptr}/{i}", out)
    elif isinstance(inst, str):
        if len(inst) < schema.get("minLength", 0) or len(inst) > schema.get("maxLength", len(inst)):
            out.append((ptr, f"length {len(inst)} is outside minLength/maxLength"))
        if "pattern" in schema and not re.search(schema["pattern"], inst):
            out.append((ptr, f"{inst!r} does not match pattern {schema['pattern']!r}"))
        if schema.get("format") == "date-time" and not (_DATE_TIME.fullmatch(inst) and parse_ts(inst)):
            out.append((ptr, f"{inst!r} is not an RFC 3339 date-time with an offset"))
    if _number(inst) and "minimum" in schema and inst < schema["minimum"]:
        out.append((ptr, f"{inst!r} is less than minimum {schema['minimum']!r}"))


def problems(instance: object, schema: dict) -> list[tuple[str, str]]:
    """Every violation as `(json_pointer, message)` (`""` is the root), over exactly the keywords `dk.run.v3`
    uses; any other keyword, form or format anywhere in `schema` raises `UnsupportedKeyword`."""
    _check_schema(schema, "")
    out: list[tuple[str, str]] = []
    _walk(instance, schema, "", out)
    return out


def first_problem(instance: object, schema: dict) -> tuple[str, str] | None:
    return next(iter(problems(instance, schema)), None)


def export(project: Path, *, since: str | None = None, feature: str | None = None, out: Path | None = None,
           stdout: TextIO | None = None, stderr: TextIO | None = None, transform: Callable | None = None) -> int:
    """One validated `dk.run.v3` line per attempt x `task.usage` revision, in attempt time, run_id, revision
    order; 0, 1 when an attempt is withheld (invalid or cohort-unknown), 2 on bad input (contract §3)."""
    stdout, stderr = stdout or sys.stdout, stderr or sys.stderr

    def say(text: str) -> None:
        print(text, file=stderr, flush=True)

    if since is not None and (since_at := parse_since(since)) is None:
        say(f"export: --since {since!r} is neither YYYY-MM-DD nor an RFC 3339 time")
        return 2
    if out is not None and (not out.parent.is_dir() or out.is_dir()):
        say(f"export: --out {out}: {'is a directory' if out.is_dir() else 'its directory does not exist'}")
        return 2
    try:
        schema = load_run_v3()
        problems({}, schema)  # the schema itself, before any attempt is read
    except (OSError, ValueError, UnsupportedKeyword) as exc:
        say(f"export: the shipped dk.run.v3 schema cannot be used: {exc}")
        return 2
    by_run: dict[str, list[dict]] = {}
    for row in _events(project):
        if isinstance(row.get("run_id"), str) and row["run_id"]:
            by_run.setdefault(row["run_id"], []).append(row)
    pairs, without = [], 0
    for attempt in _scope(project, since_at if since is not None else None, feature):
        rid = attempt.get("run_id")
        if not (isinstance(rid, str) and rid):
            say(f"warning: attempt {attempt.get('task')} ({attempt.get('feature')}) has no run_id; "
                "it cannot be joined to a task.usage record")
            without += 1
            continue
        revisions: dict[str, dict] = {}  # a swarm's setup-failure lines share a run id: the task must match too
        for row in by_run.get(rid, ()):
            if row.get("task") != attempt.get("task"):
                continue
            if (key := json.dumps(row.get("revision"), default=str)) in revisions:
                say(f"warning: {rid} revision {row.get('revision')}: more than one task.usage record; exporting the first")
                continue
            revisions[key] = row
        without += not revisions
        end = parse_ts(attempt.get("ts"))
        for row in revisions.values():
            rev = row.get("revision")
            pairs.append(((end is None, end.timestamp() if end else 0.0, rid,
                           (0, rev, "") if _int(rev) else (1, 0, json.dumps(rev, default=str))), attempt, row))
    pairs.sort(key=lambda pair: pair[0])
    lines, cohort_unknown, invalid = [], 0, 0
    for _, attempt, row in pairs:
        what = f"{attempt['run_id']} revision {row.get('revision')} ({attempt.get('task')})"
        if row.get("extensions") is None:
            cohort_unknown += 1
            say(f"withheld {what}: cohort-unknown; the session's main transcript cannot be read, so whether "
                "Context Mode was loaded cannot be proved")
        elif (problem := first_problem(document := project_run(attempt, row), schema)) is not None:
            invalid += 1
            say(f"withheld {what}: invalid at {problem[0] or '(document root)'}: {problem[1]}")
        else:
            lines.append(line(transform(attempt, document) if transform else document))  # transform: `usage digest`
    if out is None:
        try:
            stdout.write("".join(lines))
            stdout.flush()
        except BrokenPipeError:
            pass
    elif (error := _write_atomic(out, "".join(lines).encode("utf-8"))) is not None:
        say(f"export: --out {out}: {error}")
        return 2
    say(f"exported {len(lines)}, withheld {cohort_unknown + invalid} (cohort-unknown: {cohort_unknown}, "
        f"invalid: {invalid}), without usage {without}")
    return 1 if cohort_unknown + invalid else 0


def _write_atomic(target: Path, data: bytes) -> str | None:
    """`data` to a temp file beside `target`, then `os.replace`: never half-written. The error, or None."""
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        return str(exc)
    return None


# ----------------------------------------------------------------------------- dk.telemetry-digest.v1 (FR-031) [PRIVY]

GATE_CATEGORY = {**dict.fromkeys(("ruff", "lint", "go-vet"), "lint"), **dict.fromkeys(("mypy", "tsc", "cargo-check"), "typecheck"), **dict.fromkeys(("pytest", "test", "go-test", "cargo-test"), "test")}
_FP = re.compile(r"[0-9a-f]{16}", re.ASCII)  # a dkify incident fingerprint (feedback.fingerprint)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@\[\]-]{0,127}", re.ASCII)  # a lane or model name, else null


def salt() -> bytes:
    """`~/.dk/salt`: 64 random hex characters, created once with mode 0600 (never replaced); it never leaves."""
    if not (path := paths.dk_home() / "salt").is_file():
        import secrets
        from contextlib import suppress

        path.parent.mkdir(parents=True, exist_ok=True)
        os.write(fd := os.open(tmp := path.with_name(f".salt.{os.getpid()}.tmp"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
                 secrets.token_hex(32).encode())
        os.close(fd)
        with suppress(FileExistsError):
            os.link(tmp, path)  # never over a salt another process made first
        tmp.unlink()
    return path.read_text(encoding="utf-8").strip().encode()


def digest(run: dict, key: bytes, *, lane: object = None, stack: object = None, root: Path | None = None,
           occurrences: Iterable[tuple] = ()) -> dict:
    """The `dk.telemetry-digest.v1` of one `dk.run.v3` record: counts, enums, salted HMACs and the run's `(time, fp)` incidents."""
    import hmac

    from dkify.validate import is_secret

    seal = lambda text: "hmac-sha256:" + hmac.new(key, text.encode(), "sha256").hexdigest()  # noqa: E731
    token = lambda v: v if isinstance(v, str) and _TOKEN.fullmatch(v) and not is_secret(v) else None  # noqa: E731
    start, end = (parse_ts(run.get(k)) for k in ("started_at", "ended_at"))
    failed = next((g.get("name") for g in run.get("gates") or () if isinstance(g, dict) and g.get("passed") is not True), None)
    found = run.get("compactions") if isinstance(run.get("compactions"), list) else None
    counts = [c["rereads_after"] for c in found or () if _count(c.get("rereads_after"))]
    return {"schema": "dk.telemetry-digest.v1", "digest_id": seal(f"{run.get('run_id')}#{run.get('revision')}"),
            "workspace": seal(str(root)) if root else None, "repository": seal(root.name) if root else None,
            "dkify_version": __version__, "stack": stack if stack in STACKS else None, "lane": token(lane),
            "model": token((run.get("model_id") or run.get("model_alias") or "").rsplit("/", 1)[-1]),
            "outcome": run.get("outcome"), "duration_ms": (end - start) // timedelta(milliseconds=1) if start and end else None,
            "tokens": _pick(run.get("tokens"), BUCKETS), "compactions": None if found is None else len(found),
            "rereads_after": sum(counts) if counts else None, "signatures": sorted({f"dkfp{fp}" for at, fp in occurrences
                                                                    if start and end and at and start <= at <= end and _FP.fullmatch(str(fp))}),
            "failed_gate": None if failed is None else GATE_CATEGORY.get(str(failed).split(":")[0], "other")}


def digests(project: Path, *, since: str | None = None, feature: str | None = None) -> int:
    """`usage digest`: export's records, each as its digest, with export's diagnostics and exit codes (sent on opt-in)."""
    from dkify import config, feedback, stack

    key, root, kind = salt(), paths.connection_root(project), stack.effective(project, config.load(project)[0].get("stack"))
    seen = [(parse_ts(o.get("ts")), o.get("fp")) for o in runlog.read_jsonl(feedback.store() / "occurrences.jsonl")]
    return export(project, since=since, feature=feature, transform=lambda attempt, run: digest(
        run, key, lane=attempt.get("lane"), stack=kind, root=root, occurrences=seen))


# ----------------------------------------------------------------------------- command

_FLAGS = {
    "since": {"help": "only attempts at or after this time (YYYY-MM-DD is UTC midnight, or RFC 3339)"},
    "feature": {"help": "only attempts of this feature"},
    "session": {"help": "only attempts of this agent session id"},
    "recompute": {"action": "store_true", "help": "append a new revision for every attempt in scope, keeping the earlier ones"},
    "out": {"metavar": "FILE", "help": "write the lines to FILE instead of stdout (a temp file beside it, then renamed over it)"},
    "run": {"help": "only this run_id (exit 1 when it has no record)"},
}


def cmd_usage(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if args.action in ("export", "digest"):  # stdout carries record lines only: nothing of either goes through emit
        if project is None:
            print(f"{args.action}: not inside a dkify project (no .dk/config.toml found)", file=sys.stderr)
            return 2
        if args.action == "digest":
            return digests(project, since=args.since, feature=args.feature)
        return export(project, since=args.since, feature=args.feature, out=Path(args.out) if args.out else None)
    if project is None:
        emit.warn("not inside a dkify project (no .dk/config.toml found)")
        return 2
    if args.action == "capture":
        return capture(project, since=args.since, feature=args.feature, session=args.session, recompute=args.recompute)
    return show(project, run=args.run)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("usage", help="token usage per task attempt from Claude Code transcripts (task.usage), and its dk.run.v3 export")
    actions = p.add_subparsers(dest="action", required=True, metavar="<action>")
    for name, text, flags in (
            ("capture", "append one task.usage record per attempt that has none (task verify does this for each attempt)",
             "since feature session recompute"),
            ("export", "print one validated dk.run.v3 line per attempt and task.usage revision (NDJSON on stdout, or --out; "
                       "diagnostics on stderr; exit 1 when an attempt is withheld). The record lines dkify-ops pulls",
             "since feature out"),
            ("digest", "print one anonymized dk.telemetry-digest.v1 line per record export prints (identity salted with "
                       "~/.dk/salt; no path, name or command; export's diagnostics on stderr)", "since feature"),
            ("show", "print the latest task.usage record per run", "run")):
        q = actions.add_parser(name, help=text, description=text)
        for flag in flags.split():
            q.add_argument(f"--{flag}", **_FLAGS[flag])
        q.set_defaults(fn=cmd_usage)
