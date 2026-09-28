"""Detect a project's stack from the files at its root. Re-run on every sync, never only at init."""

from __future__ import annotations

import tomllib
from pathlib import Path

STACKS = ("uv-workspace", "python", "node", "go", "rust", "none")


def detect(root: Path) -> str:
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text())
        except (tomllib.TOMLDecodeError, OSError):
            data = {}
        if data.get("tool", {}).get("uv", {}).get("workspace"):
            return "uv-workspace"
        return "python"
    if (root / "requirements.txt").is_file() or (root / "setup.py").is_file():
        return "python"
    if (root / "package.json").is_file():
        return "node"
    if (root / "go.mod").is_file():
        return "go"
    if (root / "Cargo.toml").is_file():
        return "rust"
    return "none"


def node_runner(root: Path) -> str:
    if (root / "pnpm-lock.yaml").is_file() or (root / "pnpm-workspace.yaml").is_file():
        return "pnpm"
    if (root / "yarn.lock").is_file():
        return "yarn"
    if (root / "bun.lockb").is_file() or (root / "bun.lock").is_file():
        return "bun"
    return "npm"


def effective(root: Path, configured: object) -> str:
    return configured if isinstance(configured, str) and configured in STACKS else detect(root)
