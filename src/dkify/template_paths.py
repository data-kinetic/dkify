"""Lightweight template location, shared by scaffolding and packaged loaders. [NOLOG]"""
import os
from importlib import resources
from pathlib import Path


def find_templates_dir() -> Path:
    """Find the templates directory, checking multiple locations.

    The explicit override is checked FIRST, and that ordering is load-bearing. It used to come
    second, behind the repo tree — which meant that inside this checkout (the only place the
    repo tree exists) `DK_TEMPLATES_DIR` was dead. Nothing could point the CLI at a mutated
    template tree, so no test could ask the one question that matters for `dkify upgrade`:
    "when a template changes, does the change reach an existing project?" A knob that is
    ignored exactly where it would be used is worse than no knob — it reads as supported.
    """
    # 1. Explicit override.
    override = os.environ.get("DK_TEMPLATES_DIR")
    if override and Path(override).is_dir():
        return Path(override)

    # 2. Relative to this file (development / editable install — repo tree wins over the wheel).
    #    Walk up rather than counting directories. The depth from this module to the repo root
    #    is not a stable fact: this file moved from `src/dk_cli/init.py` to
    #    `src/dkify/scaffold/init.py` in v1.0, and a hardcoded `.parent.parent.parent` silently
    #    resolved to `src/templates` — a directory that does not exist, so the override-less
    #    dev path fell through to the wheel copy and every template edit stopped reaching tests.
    #    The marker is `templates/commands`, which only the real tree has.
    for ancestor in Path(__file__).resolve().parents:
        candidate = ancestor / "templates"
        if (candidate / "commands").is_dir():
            return candidate

    # 3. Packaged data: templates ship inside the dkify package
    #    (see pyproject [tool.hatch.build.targets.wheel.force-include]).
    try:
        pkg_templates = Path(str(resources.files("dkify"))) / "templates"
        if pkg_templates.is_dir():
            return pkg_templates
    except (ModuleNotFoundError, TypeError):
        pass

    raise FileNotFoundError(
        "Cannot find dk templates directory. "
        "Set DK_TEMPLATES_DIR environment variable or reinstall dkify."
    )
