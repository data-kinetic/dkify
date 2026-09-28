"""Rewrite retired spellings in project config — the migration 2.5.1 omitted (T070).

THE GAP THIS CLOSES. The 2.5.1 rename turned `dk.specify` into `dk-specify`
everywhere except in the files projects had already written. `CommandId` accepts the
old spelling, normalizes it and reports a deprecation, so nothing BREAKS — which is
exactly why it went unfixed: every run kept working while every project kept a file
saying something the tool no longer says. A deprecation nobody acts on is a warning
people learn to scroll past.

DRIVEN BY THE REGISTRY, not by a list of files. The fields to rewrite are whichever
ones declare `CommandId`, found by walking each schema, so a file typed in a later
phase is migrated the day its schema lands and nobody has to remember a case here.
That is the same argument DK006 makes for being generated rather than enumerated.

ONLY PROJECT SCOPE, and only files that exist. A machine-global file is shared by
every checkout on the box and is not a project upgrade's to rewrite.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dkify.config.registry import ConfigFile, entries
from dkify.config.resolve import _declared_keys, line_of, read_raw
from dkify.config.types import CommandId


@dataclass(frozen=True)
class Rewrite:
    """One value this migration changed, or would change under `apply=False`."""

    rel: str
    key: str
    old: str
    new: str

    def describe(self) -> str:
        return f"{self.rel}: {self.key}: {self.old!r} -> {self.new!r}"


def _walk(value: Any, parts: list[str], trail: str = "") -> list[tuple[Any, str, str]]:
    """Every `(container, key, path)` a dotted path with `[]` segments reaches.

    `phases[].command` names a field of EVERY element, so this yields one target per
    element rather than one per path. Returning the container and key rather than the
    value is what lets the caller assign back into the raw document it will write.
    """
    if not parts:
        return []
    head, rest = parts[0], parts[1:]
    name, repeated = (head[:-2], True) if head.endswith("[]") else (head, False)

    if not isinstance(value, dict) or name not in value:
        return []
    found = value[name]
    here = f"{trail}.{name}" if trail else name

    if repeated:
        if not isinstance(found, list):
            return []
        out: list[tuple[Any, str, str]] = []
        for i, element in enumerate(found):
            out += _walk(element, rest, f"{here}[{i}]") if rest else []
        return out
    if rest:
        return _walk(found, rest, here)
    return [(value, name, here)]


def command_id_fields(entry: ConfigFile) -> list[str]:
    """The dotted paths in this file's schema that hold a dk command id."""
    if entry.schema is None:
        return []
    return [
        key for key, spec in _declared_keys(entry.schema).items()
        if isinstance(spec.type, CommandId)
    ]


def normalize_command_ids(project_root: Path, *, apply: bool = True) -> list[Rewrite]:
    """Rewrite every retired command spelling in project-owned config.

    `apply=False` reports what would change and writes nothing, so `dkify upgrade
    --check` stays CI-usable — the same contract `reconcile_dropped` honours.
    """
    from dkify.command_registry import CORE, reader_registry

    registry = reader_registry(project_root)
    rewrites: list[Rewrite] = []
    for entry in entries(scope="project", typed=True):
        paths = command_id_fields(entry)
        if not paths or not entry.path(project_root).is_file():
            continue

        path = entry.path(project_root)
        text = path.read_text(encoding="utf-8")
        raw = read_raw(entry, project_root)
        lines = text.splitlines(keepends=True)
        changed = False

        for dotted in paths:
            for container, key, where in _walk(raw, dotted.split(".")):
                value = container.get(key)
                if not isinstance(value, str) or not value.strip():
                    continue
                # ONLY REAL COMMANDS ARE MIGRATED, and only a core spelling or a
                # registered pack's legacy alias is rewritten (spec 015 FR-009, FR-034).
                # The registry, not `normalize_command`, decides: `normalize_command` is
                # purely syntactic — it turns `dk.speciffy` into `dk-speciffy` just as
                # happily as it fixes a retired spelling, and turns an app ID
                # `dataset-onboard` into `dk-dataset-onboard`. An ID the registry does not
                # resolve as core or as an alias (an app or pack ID, a typo) is left as
                # written: rewriting a typo gains nothing (it is invalid in either
                # spelling), while `dkify config validate` and DK006 already report it
                # WITH a did-you-mean, which is where a judgement call belongs.
                resolution = registry.resolve(value.strip())
                if resolution.owner != CORE and resolution.via != "alias":
                    continue
                canonical = resolution.id
                if canonical == value:
                    continue

                # EDIT THE LINE, DO NOT REWRITE THE FILE. A yaml round-trip would
                # normalize this project's config while fixing one word in it —
                # comments gone, quoting changed, keys reordered — which is a far
                # bigger diff than the migration, on a file somebody wrote by hand.
                # The same rule `render_mark` follows for a tasks.md checkbox.
                at = line_of(text, where)
                if at is None or at > len(lines):
                    continue
                target = lines[at - 1]
                if value not in target:
                    continue
                lines[at - 1] = target.replace(value, canonical, 1)
                rewrites.append(Rewrite(entry.rel, where, value, canonical))
                changed = True

        if changed and apply:
            path.write_text("".join(lines), encoding="utf-8")

    return rewrites
