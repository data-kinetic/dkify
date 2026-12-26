"""dkify: the agent does the work; dkify reports and verifies."""

from __future__ import annotations

import json
from pathlib import Path

__version__ = "3.27.0"  # = pyproject.toml; scripts/bump_version.py writes both, a test holds them equal


def build_receipt(package: Path | None = None) -> dict | None:
    """None means an unstamped legacy build; an invalid stamp remains distinguishable as {}."""
    stamp = (package or Path(__file__).parent) / "_build.json"
    try:
        if stamp.is_symlink() or stamp.exists() and not stamp.is_file():
            return {}
        value = json.loads(stamp.read_text())
        sha = value.get("sha")
        if (isinstance(sha, str) and len(sha) == 40 and all(c in "0123456789abcdef" for c in sha)
                and isinstance(value.get("ref"), str)
                and ("repository" not in value or isinstance(value["repository"], str))):
            return value
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        pass
    return {}


def build_sha() -> str | None:
    """The commit install.sh stamped into the package, or None for an unstamped checkout."""
    return (build_receipt() or {}).get("sha")
