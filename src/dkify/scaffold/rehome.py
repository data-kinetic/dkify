"""Repairing absolute paths after a project moves.

WHY. Some generated files must carry absolute paths — goose resolves `slash_commands` entries
by `recipe_path`, and will not take a relative one. That is fine until the repository is cloned
onto a second machine, or moved, or checked out by a colleague at a different path. Then every
one of those paths points at a directory that does not exist here, and goose reports "recipe
not found", which reads like a missing recipe rather than a wrong root.

Found by grepping a real deployment: four files carried `/Users/<someone>/Code/dk-ops` —
`.goose/slash-commands.yaml`, `.goose/env.sh`, `.goose/extensions.yaml`, and one pack recipe.

THE SAFETY PROPERTY. Not every absolute path in a dk project is stale. The same grep also found
`path: /Users/<someone>/Code/dk-cap-table` in a pack's config — a deliberate pointer at a
DIFFERENT repository, which must not be touched. So rehoming is not "rewrite absolute paths";
it is:

    take the longest suffix of this path that exists inside THIS project, and repoint at it.

A path that names a file in this repo resolves and is rewritten. A path that names something
outside it resolves to nothing and is left exactly alone. The rule needs no allow-list and
cannot be fooled by a project that happens to sit at a similar path.

SCOPE. Only files this tool generates are examined, listed in `_LOCATORS`. Nothing here ever
opens `.dk/specs/**`, a pack's ledgers, or anything a human wrote prose into.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class StalePath:
    rel: str          # the file it was found in, relative to the project root
    locator: str      # where inside that file
    old: str
    new: str


def relocate(value: str, project_root: Path) -> str | None:
    """Repoint an absolute path at this project, or None when it does not belong to it.

    Walks the path's segments from the right, looking for the longest tail that exists under
    `project_root`. Returns the repointed absolute path, or None when nothing matches (a
    genuine cross-repository pointer) or when it already points here.
    """
    if not value or not value.startswith("/"):
        return None
    parts = Path(value).parts[1:]  # drop the leading "/"
    if not parts:
        return None
    project_root = project_root.resolve()

    # Longest tail first: `.goose/recipes/dk-plan.yaml` should win over `dk-plan.yaml`, which
    # might coincidentally exist somewhere shallower.
    for start in range(len(parts)):
        candidate = project_root.joinpath(*parts[start:])
        if candidate.exists():
            resolved = str(candidate)
            return None if resolved == value else resolved
    return None


#: file glob → how to find the absolute paths inside it. Deliberately narrow; see the module
#: docstring on scope.
_LOCATORS = {
    ".goose/slash-commands.yaml": "yaml:slash_commands[].recipe_path",
    ".goose/extensions.yaml": "yaml:extensions.*.cmd",
    ".goose/recipes/*.yaml": "yaml:extensions[].cmd",
    ".goose/env.sh": "regen",
}


def _scan_yaml_paths(data, locator: str) -> list[tuple[str, str]]:
    """Return (json-ish path, value) pairs for the absolute strings a locator points at."""
    found: list[tuple[str, str]] = []
    if locator == "yaml:slash_commands[].recipe_path":
        for i, entry in enumerate(data.get("slash_commands") or []):
            v = (entry or {}).get("recipe_path")
            if isinstance(v, str):
                found.append((f"slash_commands[{i}].recipe_path", v))
    elif locator == "yaml:extensions.*.cmd":
        for name, ext in (data.get("extensions") or {}).items():
            v = (ext or {}).get("cmd")
            if isinstance(v, str):
                found.append((f"extensions.{name}.cmd", v))
    elif locator == "yaml:extensions[].cmd":
        for i, ext in enumerate(data.get("extensions") or []):
            v = (ext or {}).get("cmd")
            if isinstance(v, str):
                found.append((f"extensions[{i}].cmd", v))
    return found


def scan(project_root: Path) -> list[StalePath]:
    """Every absolute path in a generated file that points somewhere other than here."""
    out: list[StalePath] = []
    for pattern, locator in _LOCATORS.items():
        for path in sorted(project_root.glob(pattern)):
            rel = str(path.relative_to(project_root))
            if locator == "regen":
                # env.sh derives its root from its own location now, but a copy written by an
                # older dkify has the path baked in. Anything naming a directory that is not
                # this project's .goose/ is stale.
                for m in re.finditer(r'"(/[^"]+)"', path.read_text()):
                    new = relocate(m.group(1), project_root)
                    if new:
                        out.append(StalePath(rel, "GOOSE_RECIPE_PATH", m.group(1), new))
                continue
            try:
                data = yaml.safe_load(path.read_text()) or {}
            except yaml.YAMLError:
                continue
            if not isinstance(data, dict):
                continue
            for where, value in _scan_yaml_paths(data, locator):
                new = relocate(value, project_root)
                if new:
                    out.append(StalePath(rel, where, value, new))
    return out


def apply(project_root: Path, stale: list[StalePath]) -> list[str]:
    """Rewrite the stale paths in place. Returns the files changed.

    Textual substitution rather than a YAML round-trip: re-dumping would reflow comments and
    key order in files people read and paste from, and the values being replaced are full
    absolute paths, which are not a substring of anything else meaningful in these files.
    """
    by_file: dict[str, list[StalePath]] = {}
    for s in stale:
        by_file.setdefault(s.rel, []).append(s)

    changed: list[str] = []
    for rel, items in by_file.items():
        path = project_root / rel
        text = path.read_text()
        original = text
        # Longest first, so a path that is a prefix of another cannot corrupt it.
        for s in sorted(items, key=lambda s: len(s.old), reverse=True):
            text = text.replace(s.old, s.new)
        if text != original:
            path.write_text(text)
            changed.append(rel)
    return changed


def rehome(project_root: Path) -> list[str]:
    """Scan and repair in one call. Returns the files changed."""
    return apply(project_root, scan(project_root))
