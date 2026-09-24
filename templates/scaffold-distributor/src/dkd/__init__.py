"""dkd — multi-model task distributor for dk-managed repos."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

__version__ = "0.1.0"

#: The import-path variables a child running PROJECT code must not inherit from the engine.
_ENGINE_PATH_VARS = ("PYTHONPATH", "MYPYPATH")


def _key(entry: str) -> str:
    try:
        return str(Path(entry).resolve())
    except (OSError, RuntimeError, ValueError):  # ValueError: an embedded NUL
        return entry


def project_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """`base` (default `os.environ`) without the dkify engine's import paths.

    `dkify distributor run` launches dkd with `PYTHONPATH` = the dkify engine package plus
    the engine's `sys.path`, and lists those entries as JSON in `DKIFY_ENGINE_PATHS`. dkd
    needs them: it imports the engine in-process. Nothing dkd spawns does: every child is
    the project's (a gate, an agent's `run_bash`, `git commit`/`worktree` and their hooks, a
    bench success check). Inheriting them put the engine's stdlib and site-packages ahead of
    the project venv's own, so a 3.13 `.dk/.venv` mypy died with `SRE module mismatch`
    (dkify #294).

    Exactly the listed entries leave `PYTHONPATH`/`MYPYPATH` (compared resolved); anything
    else the user had stays, and a variable left empty is deleted. `PYTHONHOME` goes too.
    With no (or an unparseable) `DKIFY_ENGINE_PATHS` the env is returned unchanged.

    Mirrors dkify's `dkify.pipeline.gates.project_environment`; dkd cannot import dkify at
    runtime, so the rule is duplicated here. Keep the two in step.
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
    for var in _ENGINE_PATH_VARS:
        if var not in env:
            continue
        kept = [p for p in env[var].split(os.pathsep) if p and _key(p) not in engine]
        if kept:
            env[var] = os.pathsep.join(kept)
        else:
            del env[var]
    return env
