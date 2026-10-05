#!/usr/bin/env python3
"""Every `astral-sh/setup-uv` step installs the one pinned uv (DKOSPLAT-96).

With neither `version:` nor `version-file:`, setup-uv falls back to the newest uv release,
so the same commit built on two days could install two different uvs, and a uv release
could change what `uv lock --check` or `uv sync --locked` decides. The pin lives in one
file, `.github/uv-version.toml`, and every step reads it through `version-file:`.
release/3.0 and main carry this script and that file byte for byte; keep them in step.

This check fails when:
  - the pin file is missing, unreadable, or holds anything but an exact `==X.Y.Z`
    (setup-uv resolves a range to the newest match, which floats again);
  - a setup-uv step sets neither input, so it installs the newest uv;
  - a step sets `version:` inline (that wins over the file and starts a second source);
  - a step's `version-file:` names any other file.

It scans `.github/workflows/*.yml|yaml` and composite actions under `.github/actions/`.

    python3 .github/scripts/check-uv-pinned.py [--root PATH]
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

import yaml

PIN_FILE = ".github/uv-version.toml"
EXACT = re.compile(r"==\d+\.\d+\.\d+")


def _scalar(node: yaml.Node | None) -> str | None:
    return node.value if isinstance(node, yaml.ScalarNode) else None


def _setup_uv_steps(node: yaml.Node):
    """Yield (line, with-inputs) for each mapping whose `uses:` is astral-sh/setup-uv."""
    if isinstance(node, yaml.MappingNode):
        fields = {_scalar(k): (k, v) for k, v in node.value}
        uses = _scalar(fields.get("uses", (None, None))[1]) or ""
        ref = uses.strip().lower()
        if ref == "astral-sh/setup-uv" or ref.startswith("astral-sh/setup-uv@"):
            key, _ = fields["uses"]
            inputs: dict[str, str | None] = {}
            with_node = fields.get("with", (None, None))[1]
            if isinstance(with_node, yaml.MappingNode):
                inputs = {_scalar(k): _scalar(v) for k, v in with_node.value}
            yield key.start_mark.line + 1, inputs
        for _, value in node.value:
            yield from _setup_uv_steps(value)
    elif isinstance(node, yaml.SequenceNode):
        for value in node.value:
            yield from _setup_uv_steps(value)


def _pinned_version(root: Path) -> tuple[str | None, str | None]:
    """(version, problem): the exact uv the pin file names, or why it names none."""
    path = root / PIN_FILE
    if not path.is_file():
        return None, f"{PIN_FILE}: missing — it is the one place the uv version is pinned"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return None, f"{PIN_FILE}: unreadable ({exc})"
    value = data.get("required-version")
    if not isinstance(value, str) or not EXACT.fullmatch(value.strip()):
        return None, (f"{PIN_FILE}: required-version is {value!r}; it must be an exact "
                      "'==X.Y.Z' (setup-uv resolves a range to the newest match)")
    return value.strip()[2:], None


def _workflow_files(root: Path) -> list[Path]:
    github = root / ".github"
    files = [p for p in (github / "workflows").glob("*") if p.suffix in (".yml", ".yaml")]
    files += [p for p in (github / "actions").rglob("action.*") if p.suffix in (".yml", ".yaml")]
    return sorted(p for p in files if p.is_file())


def check(root: Path) -> tuple[list[str], int, str | None]:
    """(problems, setup-uv steps seen, pinned version)."""
    problems: list[str] = []
    version, problem = _pinned_version(root)
    if problem:
        problems.append(problem)
    files = _workflow_files(root)
    if not files:
        problems.append(f"no workflow files under {root / '.github'} — wrong --root?")
    steps = 0
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            document = yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            problems.append(f"{rel}: unreadable ({exc})")
            continue
        if document is None:
            continue
        for line, inputs in _setup_uv_steps(document):
            steps += 1
            where = f"{rel}:{line}"
            source = inputs.get("version-file")
            if "version" in inputs:
                problems.append(f"{where}: sets `version:` inline; read the pin from {PIN_FILE} "
                                f"with `version-file: {PIN_FILE}` instead")
            elif source is None:
                problems.append(f"{where}: no `version-file:`, so setup-uv installs the newest "
                                f"uv on the day; add `version-file: {PIN_FILE}`")
            elif source.strip().removeprefix("./") != PIN_FILE:
                problems.append(f"{where}: `version-file: {source}`; the pin is {PIN_FILE}")
    return problems, steps, version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root to check (default: this script's repository)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    problems, steps, version = check(root)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"uv is not pinned everywhere: {len(problems)} problem(s), "
              f"{steps} setup-uv step(s) scanned", file=sys.stderr)
        return 1
    print(f"uv pinned: {steps} setup-uv step(s) read {PIN_FILE} (uv {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
