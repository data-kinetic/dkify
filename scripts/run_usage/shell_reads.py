"""Which files a shell command read, when that can be known for certain (DKOSPLAT-87).

Port of data-kinetic/dkify#537 at 2a80cc75 (src/dkify/agents/shell_reads.py), DKOSPLAT-87;
one copy in 3.6 (brief reuse row 17); parity: tests/fixtures/shell-reads/pr537-vectors.json.
Behaviour is unchanged; `ToolCall` and `files_read` come from the same head's runtime.py.

Headless agents read through the shell as much as through their read tool: in one
project's 248 headless Claude runs, 196 used `cat`, `sed` or `head` on files. A scorer
that counts only the read tool under-reports CTXBG and REREAD for exactly those runs.
This module counts the plain cases and refuses everything else.

A READ is a pipeline whose first stage is `cat`, `nl`, `head`, `tail` or
`sed -n '<line range>p'` naming literal paths. The stages after it may only narrow text:

  * `head`, `tail`, `sed -n '<range>p'`, `cat`, `nl` keep a line range anyone can name,
    so the read keeps it: `cat f | head -50` is lines 1-50 of `f`.
  * `grep`, `cut`, `sort`, `uniq`, `tr`, `column` keep a part nobody can name. The file
    counts as read (CTXBG) but never as a re-read (REREAD).
  * `wc` keeps counts only. The file never reached the context, so it is no read.
  * anything else (`tee`, `xargs`, `sh`, `python`) may write: no read is counted.

REFUSED outright, with no read counted from the whole line: a redirect other than
`2>&1` and `2>/dev/null` (so `cat a > b`, `<` and heredocs), `$` or a backtick outside
single quotes (variables, command substitution; a backslash inside double quotes is fine), an unquoted glob or brace
(`* ? [ ] { }`), `~`, `!`, `(` `)`, `\\`, a background `&`, an unterminated quote. A
stage is not a read with `sed -i` or a sed script other than a line range, `head -c`,
`tail -f`, `head -n -5`, or `sed` over several files (its line numbers run across them).

CLASSIFIED means every command in the line was accounted for. A command can be a read;
`cd <literal>`; or a command that prints no file's contents, the shell's side of tools
the scorer already does not count as reads: `grep`/`rg` (Grep), `ls`/`find` without
`-exec` or `-delete` (Glob), `wc`, `pwd`, `echo`, `printf`, `true`. An unclassified line
(`npm test`, `git diff`, `python3 x.py`) may have read files, so a score holding one
stays a lower bound.

Ranges are `(first, last)` lines, 1-based and inclusive. `last` None runs to the end,
and a negative `first` counts from the end (`tail -n 20` is `(-20, None)`). None is the
whole file. Relative paths resolve against `cwd` and any `cd` before them. Names, paths
and integer ranges only: no argument other than a path or a count is kept. [PRIVY] [NOLOG]
"""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Iterable
from dataclasses import dataclass

Span = tuple[int, int | None] | None

#: Pipe stages that keep some of the text but no range of it anyone can name.
NARROWERS = frozenset({"grep", "egrep", "fgrep", "rg", "cut", "sort", "uniq", "tr", "column"})
#: Commands that print no file's contents.
QUIET = frozenset({"grep", "egrep", "fgrep", "rg", "ls", "find", "wc", "pwd", "echo",
                   "printf", "true"})
#: `find` actions that run or write something.
FIND_ACTIONS = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint",
                          "-fprint0", "-fprintf", "-fls"})
#: Builtins that change the shell in ways reading line by line cannot follow.
STATEFUL = frozenset({"source", ".", "eval", "exec", "pushd", "popd", "builtin",
                      "command", "alias", "function"})

_STDERR = re.compile(r"2>(?:&1|\s*/dev/null)(?=[\s;|&]|$)")
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_SED_RANGE = re.compile(r"\s*(\d+)\s*(?:,\s*(\d+|\$)\s*)?p\s*")
_CAT_FLAGS = re.compile(r"-[AbeElnstTuv]+")
_NL_FLAGS = re.compile(r"-(?:b[atn]|n(?:ln|rn|rz))")
_UNKNOWN = "unknown"
_COUNTED = "counted"  # a read piped into `wc`: understood, and nothing reached the context
_UNSET = object()  # cwd after `cd -` or a bare `cd`: relative paths cannot be resolved


@dataclass(frozen=True)
class ShellReads:
    #: Files read with a nameable range, as `(path, span)`.
    reads: tuple[tuple[str, Span], ...] = ()
    #: Files read in part, through a filter that keeps no nameable range.
    partial: tuple[str, ...] = ()
    #: Every command in the line was accounted for.
    classified: bool = False


def shell_reads(command: str, cwd: str | None = None) -> ShellReads:
    """The files `command` read. Refused lines read nothing and are unclassified."""
    tokens = _tokens(command)
    if tokens is None:
        return ShellReads()
    reads: list[tuple[str, Span]] = []
    partial: list[str] = []
    classified = True
    here: object = cwd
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
            if narrowed:
                partial.append(path)
            else:
                reads.append((path, span))
    return ShellReads(tuple(reads), tuple(partial), classified)


# ---------- the line ----------

def _tokens(command: str) -> list[str] | None:
    """Words and the operators `;` `&&` `||` `|`, or None for anything refused."""
    text = command.replace("\\\n", "")
    out: list[str] = []
    quote = None
    i = 0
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
        elif c == "2" and (not out or out[-1] in " \t") and _STDERR.match(text, i):
            i = _STDERR.match(text, i).end()
            continue
        elif c == "&":
            if text[i:i + 2] != "&&":
                return None
            out.append("&&")
            i += 2
            continue
        elif c == "|" and text[i:i + 2] == "|&":
            return None
        elif c == "\n":
            c = ";"
        elif c in "$`*?[]{}()<>~\\!":
            return None
        out.append(c)
        i += 1
    if quote is not None:
        return None
    lexer = shlex.shlex("".join(out), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    operators = {";", "&&", "||", "|"}
    if any(set(t) <= set(";&|") and t not in operators for t in tokens):
        return None  # `;;`, `|||` and other operators this does not model
    return tokens


def _split(tokens: list[str], separators: tuple[str, ...], *, keep_empty: bool = False):
    parts, current = [], []
    for token in tokens:
        if token in separators:
            if current or keep_empty:
                parts.append(current)
            current = []
        else:
            current.append(token)
    if current or keep_empty:
        parts.append(current)
    return parts


def _strip_assignments(words: list[str]) -> list[str]:
    i = 0
    while i < len(words) and _ASSIGNMENT.match(words[i]):
        i += 1
    return words[i:]


# ---------- one pipeline ----------

def _read(stages: list[list[str]]):
    """`(files, span, narrowed)` when the pipeline reads files into the output.

    `_COUNTED` when it reads them only to count (`| wc`), None when it is no plain read.
    """
    first = _stage(stages[0])
    if first is None or not first[0]:
        return None
    files, op = first
    if len(files) > 1 and op[0] != "all":
        return None  # head/tail print per-file headers and ranges; keep it simple
    span = _apply(op, None)
    narrowed = span is _UNKNOWN
    for words in stages[1:]:
        name = os.path.basename(words[0])
        if name == "wc":
            return _COUNTED  # counts only: none of the file reached the context
        if name in NARROWERS:
            narrowed = True
            continue
        step = _stage(words)
        if step is None or step[0]:
            return None  # a writer, something unknown, or a stage naming its own files
        if len(files) > 1 and step[1][0] != "all":
            narrowed = True  # a range over the files joined is no range of either
            continue
        if not narrowed:
            span = _apply(step[1], span)
            narrowed = span is _UNKNOWN
    return files, (None if narrowed else span), narrowed


def _stage(words: list[str]):
    """`(files, op)` for a plain reading stage, else None.

    `op` is `("all",)`, `("head", n)`, `("tail", n)`, `("tail_from", k)` or
    `("lines", first, last_or_None)`.
    """
    name = os.path.basename(words[0])
    args = words[1:]
    files: list[str] = []
    op: tuple = ("all",)
    script = None
    quiet = False
    options = True
    i = 0
    while i < len(args):
        arg = args[i]
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-") and arg != "-":
            if name == "cat":
                if not _CAT_FLAGS.fullmatch(arg):
                    return None
            elif name == "nl":
                if arg in ("-b", "-n") and i + 1 < len(args):
                    if not _NL_FLAGS.fullmatch(arg + args[i + 1]):
                        return None
                    i += 1
                elif not _NL_FLAGS.fullmatch(arg):
                    return None
            elif name in ("head", "tail"):
                parsed = _count(name, args, i)
                if parsed is None:
                    return None
                found, i = parsed
                op = found or op
            elif name == "sed":
                if arg in ("--quiet", "--silent") or re.fullmatch(r"-[nEr]+", arg):
                    quiet = quiet or "n" in arg or arg.startswith("--")
                elif arg == "-e" and i + 1 < len(args) and script is None:
                    script = args[i + 1]
                    i += 1
                else:
                    return None  # -i, -f, -s, --in-place, anything unknown
            else:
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
        if not quiet or lines is None or len(files) > 1:
            return None  # without -n sed prints every line; other scripts may write
        first, last = int(lines.group(1)), lines.group(2)
        if first < 1:
            return None
        end = first if last is None else (None if last == "$" else int(last))
        if end is not None and end < first:
            return None
        op = ("lines", first, end)
    elif name in ("head", "tail"):
        if op == ("all",):
            op = ("head", 10) if name == "head" else ("tail", 10)
    elif name not in ("cat", "nl"):
        return None
    if any(f.startswith(("/dev/", "/proc/")) for f in files):
        return None
    return files, op


def _count(name: str, args: list[str], i: int):
    """head/tail's option at `args[i]`: `(op or None for a no-op flag, index)`, or None."""
    arg = args[i]
    if arg in ("-q", "-v", "--quiet", "--silent", "--verbose"):
        return None, i
    if arg in ("-n", "--lines") and i + 1 < len(args):
        value, i = args[i + 1], i + 1
    elif arg.startswith("--lines="):
        value = arg.split("=", 1)[1]
    elif arg.startswith("-n") and len(arg) > 2:
        value = arg[2:]
    elif arg[1:].isdigit():
        value = arg[1:]
    else:
        return None  # -c (bytes), -f (follow), -F, anything else
    if name == "tail" and value.startswith("+") and value[1:].isdigit() and int(value[1:]) > 0:
        return ("tail_from", int(value[1:])), i
    if value.isdigit() and int(value) > 0:
        return (name, int(value)), i
    return None  # `head -n -5`: all but the last five, no nameable range


def _apply(op: tuple, span: Span):
    """The part of `span` (None for the whole file) that `op` keeps, or `_UNKNOWN`."""
    kind = op[0]
    if kind == "all":
        return span
    first, last = (1, None) if span is None else span
    if first < 0:  # the last -first lines, whose line numbers nobody knows
        if kind == "tail":
            return (-min(-first, op[1]), None)
        return _UNKNOWN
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
    for words in stages[1:]:
        step = os.path.basename(words[0])
        if step in NARROWERS or step == "wc":
            continue
        found = _stage(words)
        if found is None or found[0]:
            return False
    return True


def _resolve(path: str, cwd) -> str:
    if os.path.isabs(path) or not cwd:
        return os.path.normpath(path)
    return os.path.normpath(os.path.join(cwd, path))


# ---------- the files a run read ----------

@dataclass(frozen=True)
class ToolCall:
    """One tool call a run made: its name, and the files it read. Nothing else. [PRIVY]

    `read` is the path the agent's read tool named, None for every other call. `span`
    is the part of that file it asked for, in the same `(first, last)` convention as
    the shell reads. `shell` marks a shell command; `shell_reads` holds the files it
    plainly read, `shell_partial` the files read through a filter that keeps no
    nameable range, and `classified` says the whole command was accounted for.
    """

    name: str
    read: str | None = None
    span: tuple[int, int | None] | None = None
    shell: bool = False
    shell_reads: tuple[tuple[str, tuple[int, int | None] | None], ...] = ()
    shell_partial: tuple[str, ...] = ()
    classified: bool = False


def files_read(calls: Iterable[ToolCall]) -> frozenset[str]:
    """The distinct files the calls read, spans dropped: every read-tool path, every
    plain shell read and every filtered one (`cat f | grep x`)."""
    calls = tuple(calls)
    paths = {call.read for call in calls if call.read}
    paths.update(path for call in calls for path, _span in call.shell_reads)
    paths.update(path for call in calls for path in call.shell_partial)
    return frozenset(paths)


def line_span(first, last) -> Span:
    """A read's range as 1-based inclusive lines, from integers only: a range is not
    content. A missing `first` is line 1, and the whole file is None. (Port of
    dkify 3.0 agents/runtime.py `line_span`.)"""
    first = first if type(first) is int and first >= 1 else None
    last = last if type(last) is int and last >= 1 else None
    if first is None and last is None:
        return None
    span = (first or 1, last)
    return None if span == (1, None) else span


def offset_span(offset, limit) -> Span:
    """Claude's `Read(offset, limit)` as lines: line `offset` and the `limit` after it."""
    first = offset if type(offset) is int and offset >= 1 else 1
    count = limit if type(limit) is int and limit >= 1 else None
    return line_span(first, None if count is None else first + count - 1)
