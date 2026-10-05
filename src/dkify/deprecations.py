"""Removal schedule for compatibility paths still present in dkify. [NOLOG]

``since`` dates the first formal register entry, not the older code's introduction.
All seven paths remain relevant to live 3.0 release candidates; 4.0 is a
conservative major-version removal boundary that leaves the 3.x migration
window open. The ``pack add`` 4.0 deadline is specifically required.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from packaging.version import Version


@dataclass(frozen=True)
class Deprecation:
    name: str
    since: str
    remove_in: str
    where: str
    note: str


REGISTER: tuple[Deprecation, ...] = (
    Deprecation("mesh bold-key reader", "3.0.0rc1", "4.0.0", "mesh/backends/local.py",
                "Read existing bold-key records; new writes use the structured format."),
    Deprecation("linear config", "3.0.0rc1", "4.0.0", "scaffold/upgrade_steps.py",
                "Upgrade removes the retired linear: config block."),
    Deprecation("plane.spawn_cmd", "3.0.0rc1", "4.0.0", "scaffold/upgrade_steps.py",
                "Upgrade converts legacy spawn_cmd settings to typed routing settings."),
    Deprecation("refinement legacy digest", "3.0.0rc1", "4.0.0", "pipeline/refinement.py",
                "Old certificates use the pre-fingerprint task digest."),
    Deprecation("pre-3.0 lane aliases", "3.0.0rc1", "4.0.0", "pipeline/model_choice.py; scaffold/upgrade_steps.py",
                "Retired dkd lane names remain recognizable for migration diagnostics."),
    Deprecation("sibling pack layout", "3.0.0rc1", "4.0.0", "packs/__init__.py",
                "Older .dk-<slug>/ installations remain readable during migration."),
    Deprecation("pack add", "3.0.0rc1", "4.0.0", "packs/__init__.py",
                "The standalone pack-add flow is scheduled for removal in 4.0."),
    Deprecation("retired scaffold keys", "3.0.0rc5", "4.0.0",
                "config/registry.py; config/migrate.py",
                "gates.yaml reviewer.prompt_template and config.yaml distributor.gates_path, "
                "last_bootstrapped and venv_path load with a warning; upgrade deletes them "
                "(DKOSPLAT-92)."),
)


def expired(version: str, *, entries: Iterable[Deprecation] = REGISTER) -> tuple[Deprecation, ...]:
    """Compatibility paths whose removal version has arrived (prereleases included)."""
    current = Version(version)
    return tuple(entry for entry in entries if current >= Version(entry.remove_in))
