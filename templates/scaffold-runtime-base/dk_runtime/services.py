"""Reader for the machine-global dkify services state.

`dkify services` publishes connection details to `~/.dk/services/services.yaml`
(override dir with `DK_SERVICES_DIR`). Pack runtimes read it from here so they
never hard-code Postgres host/port — this is the single source of truth that
replaces the old per-harness port drift.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml


def services_dir() -> Path:
    override = os.environ.get("DK_SERVICES_DIR")
    return Path(override) if override else Path.home() / ".dk" / "services"


def read_services_state() -> dict[str, Any]:
    """Return the published services state, or {} if services aren't initialized."""
    path = services_dir() / "services.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def provisioned_db(project: str, pack: str) -> Optional[dict[str, str]]:
    """Return {db, role, password} for a project/pack, if provisioned."""
    state = read_services_state()
    return (state.get("provisioned") or {}).get(f"{project}/{pack}")
