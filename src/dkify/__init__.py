"""dkify: the agent does the work; dkify reports and verifies."""

from __future__ import annotations

import json
from pathlib import Path

__version__ = "3.10.1"  # = pyproject.toml; scripts/bump_version.py writes both, a test holds them equal


def build_sha() -> str | None:
    """The commit install.sh stamped into the package, or None for an unstamped checkout."""
    stamp = Path(__file__).with_name("_build.json")
    try:
        return json.loads(stamp.read_text()).get("sha")
    except (OSError, ValueError):
        return None
