#!/usr/bin/env python3
"""Regenerate retired vendored-file hashes from pinned release histories. [NOLOG]

Requires complete local Git history. Runtime and ordinary tests only read the JSON.
"""

from __future__ import annotations

import hashlib
import argparse
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/dkify/packs/retired_vendored.json"
TREES = {
    "runtime-base": "scaffold-runtime-base",
    "distributor": "scaffold-distributor",
    "plane": "scaffold-orchestrate",
}
# These are immutable release commits; local branches and arbitrary refs are excluded.
RELEASES = {
    "v2.5.1": "744e5088508812a4016669d65676db74afaebc0a",
    "v2.6.0": "74b6d0fe56269994107d4fd8d308c9f4a9007d1b",
    "v3.0.0rc1": "1008caa458a6fa5289950936c2be37e688a00551",
}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with committed JSON without writing")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="write to a separate output path")
    args = parser.parse_args()
    for name, expected in RELEASES.items():
        actual = git("rev-parse", name).decode().strip()
        if not actual.startswith(expected):
            raise SystemExit(f"{name} moved: expected {expected}, got {actual}")

    result: dict[str, dict[str, list[str]]] = {}
    for tree, template in TREES.items():
        prefix = f"templates/{template}/"
        paths: set[str] = set()
        for release in RELEASES:
            lines = git("log", release, "--format=", "--name-only", "--", prefix).decode().splitlines()
            paths.update(line for line in lines if line.startswith(prefix))
        retired: dict[str, list[str]] = {}
        for path in sorted(paths):
            # Distributor source remains package data, but no longer ships as a vendor tree.
            if tree != "distributor" and (ROOT / path).is_file():
                continue
            hashes: set[str] = set()
            for release in RELEASES:
                commits = git("log", release, "--format=%H", "--", path).decode().splitlines()
                for commit in commits:
                    try:
                        blob = git("show", f"{commit}:{path}")
                    except subprocess.CalledProcessError:
                        continue  # deletion commit
                    hashes.add(hashlib.sha256(blob).hexdigest())
            if hashes:
                retired[path.removeprefix(prefix)] = sorted(hashes)
        if retired:
            result[tree] = retired
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.check:
        if args.output.read_text() != rendered:
            raise SystemExit(f"retired vendored register differs: {args.output}")
    else:
        args.output.write_text(rendered)


if __name__ == "__main__":
    main()
