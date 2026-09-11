"""Stamp a clean checkout, or verify its sealed Docker build inputs. [NOLOG]"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = Path("src/dkify/_build.json")
BUILD_FILES = (
    ".dockerignore",
    "LICENSE",
    "README.md",
    "pyproject.toml",
    "scripts/stamp-build.py",
    "deploy/dkify/Dockerfile",
)
BUILD_DIRECTORIES = ("src", "templates", "schemas")


def build_inputs(root: Path) -> dict[str, dict[str, str | bool]]:
    """Hash the inputs admitted by .dockerignore, including executable bits."""
    paths = [root / name for name in BUILD_FILES]
    for directory in BUILD_DIRECTORIES:
        paths.extend((root / directory).rglob("*"))
    inputs = {}
    for path in sorted(paths):
        relative = path.relative_to(root)
        if relative == MARKER or "__pycache__" in relative.parts or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise ValueError(f"Build input must not be a symlink: {relative}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Missing build input: {relative}")
        inputs[relative.as_posix()] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "executable": bool(path.stat().st_mode & 0o111),
        }
    return inputs


def input_digest(inputs: dict) -> str:
    encoded = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def git(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("Stamping requires a readable Git checkout; verify archives with --verify") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", help="Full checkout SHA supplied by the trusted build job")
    parser.add_argument("--verify", action="store_true", help="Verify pre-stamped inputs without Git")
    args = parser.parse_args()
    sha = args.sha
    if not args.verify:
        actual = git("rev-parse", "HEAD")
        sha = sha or actual
        if sha != actual:
            raise ValueError("Build SHA does not match the checked out revision")
        if git("status", "--porcelain", "--untracked-files=no"):
            raise ValueError("Refusing to stamp a dirty source checkout; commit or build the reviewed revision")
    if not sha or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("A full source commit SHA is required")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    inputs = build_inputs(ROOT)
    expected = {"sha": sha, "version": version, "source_digest": input_digest(inputs)}
    marker = ROOT / MARKER
    if args.verify:
        try:
            stamped = json.loads(marker.read_text())
        except (OSError, ValueError) as exc:
            raise ValueError("Missing or invalid build provenance; run scripts/stamp-build.py in the clean source checkout first") from exc
        if stamped != expected:
            raise ValueError("Build provenance does not match the requested SHA, version or source inputs")
        print(f"Verified dkify {version} at {sha}")
    else:
        tracked = set(git("ls-files", "-z").split("\0"))
        if any(path not in tracked for path in inputs):
            raise ValueError("Build inputs contain untracked files; use only the reviewed checkout")
        marker.write_text(json.dumps(expected, sort_keys=True) + "\n")
        print(f"Stamped dkify {version} at {sha}")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error)) from None
