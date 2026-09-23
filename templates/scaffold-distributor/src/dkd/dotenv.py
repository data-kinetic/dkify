"""Minimal .env.local loader — reads KEY=VALUE pairs into os.environ without overriding."""

from __future__ import annotations

import os
from pathlib import Path


def load_env_local(path: Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Read .env.local (or `path`) and merge into os.environ.

    Returns the dict of keys that were actually set (excludes keys already present
    when `override` is False).

    Format: one `KEY=VALUE` per line, optionally prefixed `export ` (stripped, as
    `dkify.scaffold.env.read_env_local` does). `#` starts a comment. Blank lines ignored.
    Quotes around the value are stripped if matched. No interpolation.
    """
    target = path if path is not None else Path.cwd() / ".env.local"
    if not target.is_file():
        return {}

    set_keys: dict[str, str] = {}
    with target.open(encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if line.startswith("export "):
                # `dkify distributor status/check` read this file too, and strip it.
                line = line[len("export "):].lstrip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if (value.startswith('"') and value.endswith('"')) or (
                value.startswith("'") and value.endswith("'")
            ):
                value = value[1:-1]
            if not key:
                continue
            if not override and key in os.environ:
                continue
            os.environ[key] = value
            set_keys[key] = value
    return set_keys
