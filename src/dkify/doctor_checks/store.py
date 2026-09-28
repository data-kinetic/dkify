"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx


from dkify.doctor import (
    Finding,
)


def store(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    config = ctx.config
    findings: list[Finding] = []
    # ---- DK046 local sqlite store -------------------------------------------
    from dkify.store.db import SCHEMA_VERSION, current_version, db_path, open_store

    _store_path = db_path(project_root, config)
    if not _store_path.exists():
        findings.append(
            Finding(
                "info",
                "DK046",
                "the local sqlite store has not been created",
                "Telemetry remaining-work, errors, mesh on-sqlite, and the model scorecard "
                "read `.dk/dkify.sqlite`. It is created by init/upgrade, and is gitignored.",
                "dkify store init",
            )
        )
    else:
        try:
            with open_store(project_root, config) as _con:
                _ver = current_version(_con)
            if _ver is None or _ver < SCHEMA_VERSION:
                findings.append(
                    Finding(
                        "warn",
                        "DK046",
                        "the local sqlite schema is behind this dkify",
                        f"store is at version {_ver}; this dkify expects {SCHEMA_VERSION}.",
                        "dkify store migrate",
                    )
                )
        except Exception as _exc:  # noqa: BLE001
            findings.append(
                Finding(
                    "warn",
                    "DK046",
                    "the local sqlite store could not be opened",
                    str(_exc),
                    "dkify store init",
                )
            )

    return findings
