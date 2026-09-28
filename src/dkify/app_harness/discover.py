"""Find the harnesses in a project, and the app owners whose harness is gone. [NOHRN]

A harness is exactly a direct child of `harness/` at the project root that contains
`harness.yaml` (FR-003). Discovery only reads.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from dkify.app_harness.model import AppHarness, HarnessError
from dkify.app_harness.validate import MANIFEST, core_verbs as catalog_verbs, validate_harness

if TYPE_CHECKING:
    from dkify.command_registry import Registry
    from dkify.scaffold.manifest import Manifest

APP_PREFIX = "app:"


def discover(project_root: Path, *, core_verbs: Iterable[str] | None = None
             ) -> tuple[list[AppHarness], list[HarnessError]]:
    """Every valid harness (sorted by name) and every error of every invalid one."""
    base = Path(project_root) / "harness"
    if not base.is_dir():
        return [], []
    verbs = frozenset(catalog_verbs() if core_verbs is None else core_verbs)
    harnesses: list[AppHarness] = []
    errors: list[HarnessError] = []
    for child in sorted(base.iterdir()):
        if not (child.is_dir() and (child / MANIFEST).is_file()):
            continue
        harness, found = validate_harness(child, core_verbs=verbs)
        errors.extend(found)
        if harness is not None:
            harnesses.append(harness)
    return harnesses, errors


def vanished_owners(manifest: Manifest, project_root: Path) -> frozenset[str]:
    """The `app:<name>` owners in the manifest whose `harness/<name>/harness.yaml` is gone."""
    root = Path(project_root)
    owners = {e.owner for e in manifest.entries.values() if e.owner.startswith(APP_PREFIX)}
    return frozenset(o for o in owners
                     if not (root / "harness" / o[len(APP_PREFIX):] / MANIFEST).is_file())


def register(registry: Registry, harnesses: Iterable[AppHarness]) -> list[HarnessError]:
    """Register each harness, in name order, as owner `app:<name>` with its command IDs.

    A harness the registry refuses (FR-032: a namespace or ID another owner holds, a
    reserved or core-verb namespace, or a namespace that overlaps another owner's) is left
    unregistered, and every refusal comes back as a `HarnessError` naming both owners.
    `plan.collisions` trial-registers through this same function, so the two cannot
    disagree about what is refused.
    """
    from dkify.command_registry import Owner, RegistryConflict

    refused: list[HarnessError] = []
    for harness in sorted(harnesses, key=lambda h: h.name):
        try:
            registry.register(Owner("app", harness.name), {s.command_id for s in harness.skills})
        except RegistryConflict as exc:
            refused.extend(HarnessError(harness.name, "collision", p) for p in exc.problems)
    return refused
