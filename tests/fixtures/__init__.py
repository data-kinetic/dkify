"""Fixture trees, and the one helper that applies them.

A fixture here is an *overlay*: the subset of a project that a test cares about,
copied over a project that `dkify init` scaffolded for real. The alternative —
checking in a whole scaffolded project — rots the moment the scaffold gains an
artifact, and then the fixture is testing the scaffold of the day it was
committed rather than the defect it was cut for.
"""
from __future__ import annotations

import shutil
from pathlib import Path

FIXTURES = Path(__file__).parent


def overlay(name: str, project_root: Path) -> Path:
    """Copy the fixture tree `name` over `project_root`, replacing what it names.

    Returns the project root, so a test can use it inline. Everything the
    overlay does not mention is left exactly as the scaffold wrote it.
    """
    source = FIXTURES / name
    if not source.is_dir():
        raise FileNotFoundError(f"no fixture tree named {name!r} in {FIXTURES}")
    # A fixture's own README documents it for a human reading the repo; it is not
    # part of the tree under test, and copying it would clobber the project's.
    shutil.copytree(
        source, project_root, dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("README.md"),
    )
    return Path(project_root)
