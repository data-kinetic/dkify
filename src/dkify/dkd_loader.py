"""One private loader for packaged, lightweight standalone dkd modules. [NOLOG]"""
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
_LOAD_LOCK = threading.RLock()


def packaged_dkd_path(stem: str) -> Path:
    """The packaged (not vendored) `dkd/<stem>.py` this dkify ships."""
    from dkify.template_paths import find_templates_dir

    return find_templates_dir() / "scaffold-distributor" / "src" / "dkd" / f"{stem}.py"


def packaged_dkd_module(stem: str) -> ModuleType:
    """Load lightweight dkd modules in one private namespace per packaged tree.

    Relative imports keep the complete dependency graph private. Public `dkd`
    modules and sys.path are never changed, including on import failure.
    """
    import importlib

    allowed = _STDLIB_ONLY | {
        "layered", "layered_io", "openrouter_cache", "config", "registry", "router",
        "score", "telemetry.report", "fsutil", "redaction", "run_ids", "verdict",
        "git_primitives", "agent.scheduler",
    }
    if stem not in allowed:
        raise ValueError(f"dkd.{stem} is not a lightweight packaged module")
    with _LOAD_LOCK:
        import hashlib
        source = packaged_dkd_path("__init__").parent.resolve()
        if not (source / "__init__.py").is_file():
            raise ImportError(f"Packaged dkd is missing under {source}")
        name = "_dkify_packaged_dkd_" + hashlib.sha256(str(source).encode()).hexdigest()[:16]
        before = {key for key in sys.modules if key == name or key.startswith(name + ".")}
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(source)]
            package.__package__ = name
            sys.modules[name] = package
        try:
            module = importlib.import_module(f"{name}.{stem}")
            expected = source.joinpath(*stem.split(".")).with_suffix(".py")
            if Path(module.__file__).resolve() != expected.resolve():
                raise ImportError(f"Unexpected packaged dkd provenance for {stem}")
            return module
        except BaseException:
            # Remove newly loaded dependencies as well as the failed module, and
            # their parent attributes. A retry must not see partial initialization.
            added = {key for key in sys.modules if key == name or key.startswith(name + ".")} - before
            for key in sorted(added, key=len, reverse=True):
                module = sys.modules.pop(key, None)
                parent_name, _, attr = key.rpartition(".")
                parent = sys.modules.get(parent_name)
                if parent is not None and getattr(parent, attr, None) is module:
                    delattr(parent, attr)
            raise

