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


def task_leftovers(ctx: "DoctorCtx") -> list[Finding]:
    """DK057: task worktrees and task branches no run accounts for (DKOSPLAT-103).

    Before attempts were registered (DKOSPLAT-102), an interrupt at the wrong moment left
    a `.dk/runs/<run>/worktrees/<task>` worktree and its `dkify/task/…` branch with no
    ledger record: `implement recover` could not see them, and neither could doctor.
    """
    from dkify.pipeline.task_cleanup import task_orphans

    orphans = task_orphans(ctx.project_root)
    if not orphans:
        return []
    root = str(ctx.project_root) + "/"
    removable = sum(1 for o in orphans if o.remove)
    lines = [f"{o.what.replace(root, '')}: {o.reason}"
             + (f" ({len(o.dirty)} uncommitted file(s))" if o.dirty else "") for o in orphans]
    return [Finding(
        "warn", "DK057",
        f"{len(orphans)} task worktree(s) or branch(es) that no run accounts for",
        "\n".join(lines) + f"\n{removable} can be removed; one with commits that are not in "
        "HEAD is always kept, and uncommitted files are saved to a ref first.",
        "dkify clean --dry-run, then dkify clean (or dkify doctor --fix)",
    )]

