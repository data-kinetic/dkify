"""Reading the project's `.env.local`.

Extracted from `check.py`, where it was an inline loop, because `doctor` needs exactly the same
answer to exactly the same question. Two readers of one credentials file is how the two commands
come to disagree about whether a variable is set — and "check says it's fine, doctor says it
isn't" is a bug report about the tools rather than about the project.

Deliberately not a dotenv library: this only ever needs to answer "is this name bound to
something non-empty", and the process environment always wins over the file (that is what an
operator means when they export a variable for one command).
"""

from __future__ import annotations

import os
from pathlib import Path


def read_env_local(project_root: Path) -> dict[str, str]:
    """Parse `.env.local` into a mapping. Missing file → empty mapping, never an error.

    Tolerates `export FOO=bar`, blank lines and `#` comments. Values are taken verbatim after
    the first `=`; quotes are stripped only when they wrap the whole value, because a password
    may legitimately contain one.
    """
    env: dict[str, str] = {}
    path = project_root / ".env.local"
    if not path.exists():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):]
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        env[key.strip()] = value
    return env


def env_set(var: str, env_local: dict[str, str]) -> bool:
    """Is `var` bound to a non-empty value, in the process environment or in `.env.local`?"""
    return bool(os.environ.get(var) or env_local.get(var))
