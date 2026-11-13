"""A tenant's database and the extensions it may have — provided or refused by name.

`registry/extensions.yaml` records the extensions the Postgres image a tenant's database runs on
provides, beside that image's digest. The render reads the file, takes the image marked
`active`, and refuses any extension outside its list, naming the pointer that asked for it
(FR-009): an
extension is applied because an image was read, never because a declaration hoped for it.

The Database object itself is T011's; this module's job now is the allowlist and its refusal.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the engine's types, never imported at run time (no import cycle)
    from dkify.tenants import Finding, Row


def allowlist(project: Path, cfg: dict) -> dict:
    """`{image, provides}` for the image the platform runs; no such image is exit 2."""
    import yaml

    from dkify import config, tenants

    path = project / config.get(cfg, "registry.extensions")
    if not path.is_file():
        raise tenants.Precondition(
            f"no {path.relative_to(project)}: the extension allowlist is required")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    images = {entry.get("image"): set(entry.get("provides") or ())
              for entry in doc.get("images") or ()}
    active = doc.get("active")
    if active not in images:
        raise tenants.Precondition(
            f"{path.name}: active {active!r} is not one of its images")
    return {"image": active, "provides": images[active]}


def refusals(tenant_rows: list[Row], decls: dict[str, dict], provided: set[str]) -> list[Finding]:
    """One finding per extension the active image does not provide, naming it and its pointer."""
    from dkify.tenants import Finding

    out: list[Finding] = []
    for row in tenant_rows:
        needs = decls[row.id].get("database", {}).get("needs", [])
        for need_index, need in enumerate(needs):
            for extension_index, name in enumerate(need.get("extensions", [])):
                if name not in provided:
                    out.append(Finding(
                        row.id, "database.extension",
                        f"/database/needs/{need_index}/extensions/{extension_index}",
                        f"the image this cluster runs does not provide {name!r}: add it to "
                        f"registry/extensions.yaml only from the image that ships it",
                    ))
    return out
