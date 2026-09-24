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


def agent_tool_env(
    repo_root: Path, base: Mapping[str, str] | None = None, *, gate_root: Path | None = None
) -> dict[str, str]:
    """`project_env`, hardened for the AGENT's shell tool (`run_bash`) only.

    Live transcripts: with a gate failing for an environmental reason, the implementer
    "fixed" it globally — `pip install -e .` through a pyenv shim, `pyenv local`,
    `python3.12 -m pip install ruff mypy` into Homebrew's externally-managed interpreter
    (the one the engine runs on). So, for the tool's children:

    * `PIP_REQUIRE_VIRTUALENV=1`, and `PIP_BREAK_SYSTEM_PACKAGES` / `PIP_USER` removed: a
      pip outside a venv refuses instead of installing.
    * When the project's gate venv exists — `$DK_VENV` (relative to the repo root), else
      `<repo>/.dk/.venv`, the rule `dkify.pipeline.gates.gate_venv_dir` uses — it becomes
      `VIRTUAL_ENV` and its `bin/` goes FIRST on PATH, so a bare `pip`/`python` is the
      project's.
    * A task WORKTREE (`--parallel`: `_per_task` runs with `repo_root=<wt>`,
      `gate_root=<main>`) has no venv of its own; like the gates, it borrows the main
      checkout's — `$DK_VENV` resolved against `gate_root`, else `<gate_root>/.dk/.venv`.
      That venv has the project installed editable pointing at MAIN, so, exactly as
      `dkify.pipeline.implement.gate_environment` does (C1), the worktree's `src/` (if
      present) and root go first on PYTHONPATH: an ad-hoc `pytest` in the worktree tests
      the worktree's code.

    Git and the other project-side children keep plain `project_env`.
    """
    env = project_env(base)
    env["PIP_REQUIRE_VIRTUALENV"] = "1"
    env.pop("PIP_BREAK_SYSTEM_PACKAGES", None)
    env.pop("PIP_USER", None)
    configured = env.get("DK_VENV")
    venv = Path(configured) if configured else Path(".dk") / ".venv"
    if not venv.is_absolute():
        venv = Path(gate_root or repo_root) / venv
    if venv.is_dir():
        env["VIRTUAL_ENV"] = str(venv)
        path = env.get("PATH", "")
        env["PATH"] = os.pathsep.join([str(venv / "bin"), *([path] if path else [])])
    if gate_root is not None and Path(gate_root).resolve() != Path(repo_root).resolve():
        here = Path(repo_root).resolve()
        first = [str(here / "src")] if (here / "src").is_dir() else []
        first.append(str(here))
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = os.pathsep.join(first + ([existing] if existing else []))
    return env
