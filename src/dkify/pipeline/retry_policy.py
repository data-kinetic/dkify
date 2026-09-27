"""The engine's handle on the retry/escalation policy it shares with dkd.

The policy itself is ONE file: `templates/scaffold-distributor/src/dkd/retry_policy.py`,
standard library only. dkd imports it as `dkd.retry_policy`; this module loads the same
file from the templates tree dkify ships (package data in the wheel, the checkout in an
editable install) under a private module name. So:

  * the vendored distributor stays standalone — the policy is inside its own package, and
    nothing in it imports dkify;
  * the engine never needs dkd's venv, or a vendored `.dk/distributor/` at all (a project
    with `--distributor off` has none) — it reads the copy inside the dkify it is running;
  * there is nothing to keep in step by hand: both paths execute the same bytes.

The engine reads the PACKAGED copy, never a project's vendored one: the vendored copy is as
old as the project's last `dkify upgrade`, and the engine's escalation must agree with the
engine's own code. This is the pattern `dkify.config.qualified` already uses for the
packaged `dkd/tasks.py`.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import ModuleType

#: dkd modules this loader may serve. Each must import only the standard library, so it
#: can be executed outside dkd's package and venv.
_STDLIB_ONLY = frozenset({"retry_policy", "tasks", "lanes", "declared_outputs",
                          "worktree_setup"})

#: Swarm lanes load these from worker threads. The module is registered in `sys.modules`
#: BEFORE it executes (its dataclasses need that), so without this lock a second lane can
#: find a half-executed module there and fail on a name it has not defined yet.
_LOAD_LOCK = threading.Lock()


def packaged_dkd_path(stem: str) -> Path:
    """The packaged (not vendored) `dkd/<stem>.py` this dkify ships."""
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, _find_templates_dir

    return _find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src" / "dkd" / f"{stem}.py"


def packaged_dkd_module(stem: str) -> ModuleType:
    """Load lightweight dkd modules in one private namespace per packaged tree.

    Relative imports keep the complete dependency graph private. Public `dkd`
    modules and sys.path are never changed, including on import failure.
    """
    import importlib

    allowed = _STDLIB_ONLY | {"layered", "layered_io", "openrouter_cache", "config", "registry", "router", "score", "telemetry.report"}
    if stem not in allowed:
        raise ValueError(f"dkd.{stem} is not a lightweight packaged module")
    with _LOAD_LOCK:
        import hashlib
        source = packaged_dkd_path("__init__").parent.resolve()
        if not (source / "__init__.py").is_file():
            raise ImportError(f"Packaged dkd is missing under {source}")
        name = "_dkify_packaged_dkd_" + hashlib.sha256(str(source).encode()).hexdigest()[:16]
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(source)]
            package.__package__ = name
            sys.modules[name] = package
        return importlib.import_module(f"{name}.{stem}")


def policy() -> ModuleType:
    """The shared retry/escalation policy (`dkd/retry_policy.py`)."""
    return packaged_dkd_module("retry_policy")


def lanes() -> ModuleType:
    """The shared model-lane vocabulary (`dkd/lanes.py`, #414)."""
    return packaged_dkd_module("lanes")


def declared_outputs() -> ModuleType:
    """The shared declared-output rule (`dkd/declared_outputs.py`, #435)."""
    return packaged_dkd_module("declared_outputs")


def worktree_setup() -> ModuleType:
    """The per-project worktree setup hook (`dkd/worktree_setup.py`, #424)."""
    return packaged_dkd_module("worktree_setup")
