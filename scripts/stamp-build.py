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

#: Directories a tool regenerates, which are never build inputs. MUST stay in step with
#: the trailing excludes in `.dockerignore` — this walk exists to reproduce what that
#: file admits, and a name present in one and absent from the other is the drift this
#: constant is here to prevent.
#:
#: `__pycache__` alone was not enough. ruff, mypy and pytest each write a cache that
#: contains its own `.gitignore` holding `*`, so `git status` reports a clean tree while
#: this walk sees four untracked files and refuses to stamp. Observed twice in one
#: session: a `.ruff_cache` under `templates/scaffold-distributor/` blocked a release
#: stamp for two weeks unnoticed, and a `.pytest_cache` produced by the project's own
#: `pytest templates/scaffold-distributor/tests` blocked the next one — leaving an
#: installed CLI whose `_build.json` named an earlier commit than the one installed.
#: A provenance marker that is wrong is worse than one that is missing.
CACHE_DIRECTORIES = ("__pycache__", ".ruff_cache", ".mypy_cache", ".pytest_cache")


def build_inputs(root: Path) -> dict[str, dict[str, str | bool]]:
    """Hash the inputs admitted by .dockerignore, including executable bits."""
    paths = [root / name for name in BUILD_FILES]
    for directory in BUILD_DIRECTORIES:
        paths.extend((root / directory).rglob("*"))
    inputs = {}
    for path in sorted(paths):
        relative = path.relative_to(root)
        if relative == MARKER or set(relative.parts) & set(CACHE_DIRECTORIES) or path.suffix == ".pyc":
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
        untracked = sorted(path for path in inputs if path not in tracked)
        if untracked:
            listed = "\n  ".join(untracked[:20])
            more = f"\n  ... and {len(untracked) - 20} more" if len(untracked) > 20 else ""
            raise ValueError(
                "Build inputs contain untracked files; use only the reviewed checkout:"
                f"\n  {listed}{more}"
            )
        marker.write_text(json.dumps(expected, sort_keys=True) + "\n")
        print(f"Stamped dkify {version} at {sha}")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error)) from None
