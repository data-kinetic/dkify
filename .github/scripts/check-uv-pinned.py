#!/usr/bin/env python3
"""Every setup-uv and setup-bun step installs its one pinned version (DKOSPLAT-96, -100).

With no version input, `astral-sh/setup-uv` and `oven-sh/setup-bun` both fall back to the
newest release, so the same commit built on two days could install two different tools,
and a release could change what `uv lock --check`, `uv sync --locked` or a bun-run test
decides. Each tool's pin lives in one file, and every step reads it through its version-file
input:

    uv    .github/uv-version.toml   `required-version = "==X.Y.Z"` (uv.toml's key)
    bun   .github/.bun-version      `X.Y.Z` and nothing else (setup-bun reads the whole file)

Only main carries this script and the uv pin: release/3.0's twin (#539) was closed unmerged.

This check fails when, for either tool:
  - a step sets no version-file input, so it installs the newest release on the day;
  - a step sets the inline version input (that wins over the file and starts a second
    source), or names any other version file;
  - a step exists and the pin file is missing, or a pin file is unreadable or holds
    anything but one exact X.Y.Z (a range, `latest` or an empty file floats again).

It scans `.github/workflows/*.yml|yaml` and composite actions under `.github/actions/`.

    python3 .github/scripts/check-uv-pinned.py [--root PATH]
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml


def _uv_version(text: str) -> tuple[str | None, str]:
    value = tomllib.loads(text).get("required-version")
    if isinstance(value, str) and re.fullmatch(r"==\d+\.\d+\.\d+", value.strip()):
        return value.strip()[2:], ""
    return None, (f"required-version is {value!r}; it must be an exact "
                  "'==X.Y.Z' (setup-uv resolves a range to the newest match)")


def _bun_version(text: str) -> tuple[str | None, str]:
    value = text.strip()
    if re.fullmatch(r"\d+\.\d+\.\d+", value):
        return value, ""
    return None, (f"holds {value!r}; it must be one exact X.Y.Z and nothing else (setup-bun "
                  "reads the whole file, and resolves `latest`, a range or nothing to the newest bun)")


@dataclass(frozen=True)
class Pin:
    tool: str
    action: str          # `uses:` without the @ref
    file: str            # the one pin, relative to the repository root
    file_input: str      # the step input that reads it
    inline_input: str    # the step input that would bypass it
    read: Callable[[str], tuple[str | None, str]]


PINS = (
    Pin("uv", "astral-sh/setup-uv", ".github/uv-version.toml", "version-file", "version", _uv_version),
    Pin("bun", "oven-sh/setup-bun", ".github/.bun-version", "bun-version-file", "bun-version", _bun_version),
)


def _scalar(node: yaml.Node | None) -> str | None:
    return node.value if isinstance(node, yaml.ScalarNode) else None


def _setup_steps(node: yaml.Node):
    """Yield (pin, line, with-inputs) for each mapping whose `uses:` is a pinned action."""
    if isinstance(node, yaml.MappingNode):
        fields = {_scalar(k): (k, v) for k, v in node.value}
        ref = (_scalar(fields.get("uses", (None, None))[1]) or "").strip().lower()
        for pin in PINS:
            if ref == pin.action or ref.startswith(pin.action + "@"):
                key, _ = fields["uses"]
                inputs: dict[str, str | None] = {}
                with_node = fields.get("with", (None, None))[1]
                if isinstance(with_node, yaml.MappingNode):
                    inputs = {_scalar(k): _scalar(v) for k, v in with_node.value}
                yield pin, key.start_mark.line + 1, inputs
        for _, value in node.value:
            yield from _setup_steps(value)
    elif isinstance(node, yaml.SequenceNode):
        for value in node.value:
            yield from _setup_steps(value)


def _pinned_version(root: Path, pin: Pin) -> tuple[str | None, str | None]:
    """(version, problem): the exact version the pin file names, or why it names none."""
    path = root / pin.file
    if not path.is_file():
        return None, f"{pin.file}: missing — it is the one place the {pin.tool} version is pinned"
    try:
        version, problem = pin.read(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return None, f"{pin.file}: unreadable ({exc})"
    return version, (f"{pin.file}: {problem}" if problem else None)


def _workflow_files(root: Path) -> list[Path]:
    github = root / ".github"
    files = [p for p in (github / "workflows").glob("*") if p.suffix in (".yml", ".yaml")]
    files += [p for p in (github / "actions").rglob("action.*") if p.suffix in (".yml", ".yaml")]
    return sorted(p for p in files if p.is_file())


def check(root: Path) -> tuple[list[str], dict[str, int], dict[str, str | None]]:
    """(problems, steps seen per tool, pinned version per tool)."""
    files = _workflow_files(root)
    scan_problems: list[str] = []
    step_problems: list[str] = []
    if not files:
        scan_problems.append(f"no workflow files under {root / '.github'} — wrong --root?")
    steps = {pin.tool: 0 for pin in PINS}
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            document = yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            scan_problems.append(f"{rel}: unreadable ({exc})")
            continue
        if document is None:
            continue
        for pin, line, inputs in _setup_steps(document):
            steps[pin.tool] += 1
            where = f"{rel}:{line}"
            source = inputs.get(pin.file_input)
            if pin.inline_input in inputs:
                step_problems.append(f"{where}: sets `{pin.inline_input}:` inline; read the pin "
                                     f"from {pin.file} with `{pin.file_input}: {pin.file}` instead")
            elif source is None:
                step_problems.append(f"{where}: no `{pin.file_input}:`, so setup-{pin.tool} installs "
                                     f"the newest {pin.tool} on the day; add `{pin.file_input}: {pin.file}`")
            elif source.strip().removeprefix("./") != pin.file:
                step_problems.append(f"{where}: `{pin.file_input}: {source}`; the pin is {pin.file}")
    # A pin is checked when a step reads it, and whenever the file exists: a loose pin is a
    # problem even before the first step that would float on it.
    pin_problems: list[str] = []
    versions: dict[str, str | None] = {}
    for pin in PINS:
        if steps[pin.tool] or (root / pin.file).exists():
            versions[pin.tool], problem = _pinned_version(root, pin)
            if problem:
                pin_problems.append(problem)
    return pin_problems + scan_problems + step_problems, steps, versions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2],
                        help="repository root to check (default: this script's repository)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    problems, steps, versions = check(root)
    scanned = ", ".join(f"{n} setup-{tool}" for tool, n in steps.items())
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"not pinned everywhere: {len(problems)} problem(s), step(s) scanned: {scanned}",
              file=sys.stderr)
        return 1
    for pin in PINS:
        if steps[pin.tool]:
            print(f"{pin.tool} pinned: {steps[pin.tool]} setup-{pin.tool} step(s) read {pin.file} "
                  f"({pin.tool} {versions[pin.tool]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
