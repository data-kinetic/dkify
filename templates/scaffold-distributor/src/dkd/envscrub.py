"""The environment for a dkd child that runs PROJECT code: dkd's, minus the engine's paths.

`dkify distributor run` launches dkd with `PYTHONPATH` = the dkify engine package plus the
engine's `sys.path`, and lists those same entries as JSON in `DKIFY_ENGINE_PATHS`. dkd
needs them: it imports the engine in-process. Nothing dkd SPAWNS does — every child is
the project's (an agent's `run_bash`, `grep`, `git apply`/`commit`/`worktree` and their
hooks, a bench success check). Inheriting them put the engine's stdlib and site-packages
ahead of the project venv's own: a 3.13 `.dk/.venv` mypy loading the engine's 3.12 stdlib
dies with `AssertionError: SRE module mismatch`, and even on one Python a tool could import
the engine's copy of a library instead of the project's.

This mirrors dkify's `dkify.pipeline.gates.project_environment` (which the engine applies
to gates and headless agent CLIs). dkd cannot import dkify at runtime — the vendored tree
must work without it — so the rule is duplicated here. Keep the two in step.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path


def _key(entry: str) -> str:
    try:
        return str(Path(entry).resolve())
    except (OSError, RuntimeError, ValueError):  # ValueError: an embedded NUL
        return entry


def project_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """`base` (default `os.environ`) without the entries `DKIFY_ENGINE_PATHS` lists.

    Exactly the listed entries leave `PYTHONPATH` (compared resolved); anything else the
    user had stays, and `PYTHONPATH` is deleted when nothing remains. `PYTHONHOME` goes
    too. With no (or an unparseable) `DKIFY_ENGINE_PATHS` the env is returned unchanged.
    `DKIFY_ENGINE_PATHS`/`DKIFY_PYTHON` themselves are kept, so a descendant that DOES run
    engine code can rebuild its path from them.
    """
    env = dict(os.environ if base is None else base)
    raw = env.get("DKIFY_ENGINE_PATHS")
    if not raw:
        return env
    try:
        listed = json.loads(raw)
    except ValueError:
        return env
    if not isinstance(listed, list):
        return env
    engine = {_key(p) for p in listed if isinstance(p, str) and p}
    env.pop("PYTHONHOME", None)
    if "PYTHONPATH" in env:
        kept = [p for p in env["PYTHONPATH"].split(os.pathsep) if p and _key(p) not in engine]
        if kept:
            env["PYTHONPATH"] = os.pathsep.join(kept)
        else:
            del env["PYTHONPATH"]
    return env
