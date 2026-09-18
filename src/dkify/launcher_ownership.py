"""Resolve console-script ownership from uv receipts without exposing installer output."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LauncherClaim:
    tool: str
    distribution: str
    receipt: Path


def uv_tool_dir() -> Path:
    configured = os.environ.get("UV_TOOL_DIR")
    return Path(configured).expanduser() if configured else Path.home() / ".local/share/uv/tools"


def claims_for(launcher: Path, *, tool_dir: Path | None = None) -> list[LauncherClaim]:
    """Return every uv tool receipt claiming *launcher*; malformed receipts are ignored."""
    expected = launcher.expanduser().absolute()
    claims: list[LauncherClaim] = []
    root = tool_dir or uv_tool_dir()
    if not root.is_dir():
        return claims
    for receipt in sorted(root.glob("*/uv-receipt.toml")):
        try:
            tool = tomllib.loads(receipt.read_text()).get("tool", {})
        except (OSError, tomllib.TOMLDecodeError):
            continue
        requirements = tool.get("requirements") or []
        default_distribution = requirements[0].get("name", receipt.parent.name) if requirements else receipt.parent.name
        for entrypoint in tool.get("entrypoints") or []:
            install_path = entrypoint.get("install-path")
            if isinstance(install_path, str) and Path(install_path).expanduser().absolute() == expected:
                claims.append(LauncherClaim(receipt.parent.name, str(entrypoint.get("from") or default_distribution), receipt))
    return claims


def foreign_claims(launcher: Path) -> list[LauncherClaim]:
    return [claim for claim in claims_for(launcher) if claim.distribution != "dkify"]
