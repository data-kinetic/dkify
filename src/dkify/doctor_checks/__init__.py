"""Ordered doctor check registry and shared project context. [NOLOG]"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from dkify.doctor import Finding


@dataclass
class DoctorCtx:
    project_root: Path
    config: dict
    manifest: object
    templates_dir: Path | None
    plan: object | None

    @property
    def project_name(self) -> str:
        return self.config.get("name", self.project_root.name)

    @property
    def agents(self) -> list[str]:
        value = self.config.get("ai") or ["claude"]
        return [value] if isinstance(value, str) else value

    @property
    def installed_packs(self) -> list[str]:
        return list(self.config.get("packs") or [])


@dataclass(frozen=True)
class Check:
    codes: tuple[str, ...]
    run: Callable[[DoctorCtx], list[Finding]]


from .agents import (
    agent_credentials,
    mcp,
    agent_runtimes,
    agent_commands,
    context_markers,
    context_files,
    session_brief,
)
from .distributor import distributor
from .manifest import launcher, portability, manifest, typed_config, version_pin
from .mesh import mesh
from .packs import pack_environment, packs, test_suites, pack_manifests
from .runtime import (
    runtime_base,
    declared_dependencies,
    graph,
    telemetry,
    credentials,
    machine_local,
)
from .store import store, task_leftovers

CHECKS: tuple[Check, ...] = (
    Check(("DK047",), launcher),
    Check(("DK001",), portability),
    Check(("DK054",), version_pin),
    Check(("DK002", "DK003", "DK004", "DK008", "DK009"), manifest),
    Check(("DK005",), runtime_base),
    Check(("DK006",), typed_config),
    Check(("DK007",), agent_credentials),
    Check(("DK016",), pack_environment),
    Check(("DK048",), declared_dependencies),
    Check(("DK010", "DK011", "DK012", "DK013", "DK014", "DK015"), packs),
    Check(("DK017",), test_suites),
    Check(("DK026",), graph),
    Check(("DK027",), mcp),
    Check(("DK045",), telemetry),
    Check(("DK046",), store),
    Check(("DK057",), task_leftovers),
    Check(("DK024", "DK025"), agent_runtimes),
    Check(("DK018",), pack_manifests),
    Check(("DK020",), agent_commands),
    Check(("DK021",), context_markers),
    Check(("DK028",), context_files),
    Check(("DK023",), session_brief),
    Check(("DK030", "DK031", "DK032", "DK033", "DK034", "DK035", "DK036", "DK037"), distributor),
    Check(("DK040", "DK041", "DK042", "DK043", "DK044", "DK056"), mesh),
    Check(("DK022",), credentials),
    Check(("DK049",), machine_local),
)

from .sessions import registry_check, names, worktrees, finished

SESSION_CHECKS: tuple[Check, ...] = (
    Check(("DK050",), registry_check),
    Check(("DK051",), names),
    Check(("DK052",), worktrees),
    Check(("DK053",), finished),
)
