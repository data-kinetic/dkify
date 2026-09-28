"""Machine-readable output — the one writer every `--json` path goes through. [NOLOG]

`--json` is a serialization flag: its output exists to be piped into `json.loads`,
so it must parse regardless of what the environment says about colour. Rich honours
`FORCE_COLOR` even when stdout is not a TTY, and `Console.print_json` then wraps the
payload in ANSI escapes and syntax highlighting — right for prose, fatal for a
serialization. A caller inside a Makefile, a CI wrapper or a coding-agent harness
that exports `FORCE_COLOR` got `JSONDecodeError: Expecting value: line 1 column 1`,
which reads like empty output rather than coloured output. See issue #179.

So machine output never touches a styled console. `emit_json` mirrors the argument
shape of `Console.print_json` — including its `indent=2`, `ensure_ascii=False`
defaults — so call sites swap one name for the other and the bytes stay the same,
minus the escapes.
"""

from __future__ import annotations

import json
import sys
from typing import IO, Any, Callable

from rich.console import Console
from rich.markup import escape


# Keep one stdout console for CLI prose. Rich resolves the active stream on print,
# which lets CliRunner capture output even when modules were imported earlier.
console = Console()


def _prose(value: object, style: str, *, console: Console | None = None,
           soft_wrap: bool = False) -> None:
    target = globals()["console"] if console is None else console
    target.print(f"[{style}]{escape(str(value))}[/{style}]", soft_wrap=soft_wrap)


def error(exc_or_text: object, *, console: Console | None = None,
          soft_wrap: bool = False) -> None:
    """Print an untrusted error as literal text with presentation styling."""
    _prose(exc_or_text, "red", console=console, soft_wrap=soft_wrap)


def warn(text: object, *, console: Console | None = None) -> None:
    """Print an untrusted warning as literal text with presentation styling."""
    _prose(text, "yellow", console=console)


def info(text: object, *, console: Console | None = None) -> None:
    """Print an untrusted informational message as literal text."""
    _prose(text, "cyan", console=console)


def render_json(
    json_text: str | None = None,
    *,
    data: Any = None,
    indent: int | str | None = 2,
    default: Callable[[Any], Any] | None = None,
    sort_keys: bool = False,
) -> str:
    """Serialize `data` (or re-format an existing `json_text`) with no styling applied."""
    if json_text is not None:
        data = json.loads(json_text)
    return json.dumps(data, indent=indent, ensure_ascii=False, default=default, sort_keys=sort_keys)


def emit_json(
    json_text: str | None = None,
    *,
    data: Any = None,
    indent: int | str | None = 2,
    default: Callable[[Any], Any] | None = None,
    sort_keys: bool = False,
    file: IO[str] | None = None,
) -> None:
    """Write one JSON document to stdout as plain text, terminated by a newline."""
    stream = sys.stdout if file is None else file
    stream.write(render_json(json_text, data=data, indent=indent, default=default, sort_keys=sort_keys) + "\n")
    stream.flush()
