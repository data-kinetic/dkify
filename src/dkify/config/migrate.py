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

RETIRED KEYS GO THE SAME WAY (DKOSPLAT-92). A key a schema declares `Retired` loads
with a deprecation, and `remove_retired_keys` deletes it, driven by the same schemas.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from dkify.config.registry import ConfigFile, entries
from dkify.config.resolve import _declared_keys, line_of, read_raw
from dkify.config.types import CommandId, Mapping, Retired, Sequence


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


# ---------- retired keys (DKOSPLAT-92) ----------


@dataclass(frozen=True)
class Removal:
    """One retired key `remove_retired_keys` deleted, would delete, or had to leave."""

    rel: str
    key: str
    #: Why the key was left in place. Empty when it was (or would be) removed.
    skipped: str = ""

    def describe(self) -> str:
        return f"{self.rel}: {self.key}" + (f" (kept: {self.skipped})" if self.skipped else "")


def retired_fields(schema: Mapping | None, prefix: str = "") -> list[tuple[str, Retired]]:
    """The dotted paths a schema declares retired, `[]` for every element of a list.

    Mappings keyed by data (`values=`) are not walked: their keys are not names a
    schema can retire.
    """
    if schema is None:
        return []
    out = [(f"{prefix}.{name}" if prefix else name, retired)
           for name, retired in schema.retired.items()]
    for name, spec in schema.fields.items():
        key = f"{prefix}.{name}" if prefix else name
        inner = spec.type
        if isinstance(inner, Sequence) and isinstance(inner.item, Mapping):
            out += retired_fields(inner.item, f"{key}[]")
        elif isinstance(inner, Mapping):
            out += retired_fields(inner, key)
    return out


def _span(text: str, where: str) -> tuple[int, int] | None:
    """0-based `[first, stop)` lines holding `where`'s key and value, or None."""
    try:
        node = yaml.compose(text)
    except yaml.YAMLError:
        return None
    parts = where.split(".")
    for position, part in enumerate(parts):
        name, _, indices = part.partition("[")
        if not isinstance(node, yaml.MappingNode):
            return None
        pair = next(((k, v) for k, v in node.value if getattr(k, "value", None) == name), None)
        if pair is None:
            return None
        if position == len(parts) - 1 and not indices:
            key, value = pair
            end = value.end_mark
            return key.start_mark.line, end.line + (1 if end.column else 0)
        node = pair[1]
        for chunk in indices.split("[") if indices else ():
            index = chunk.rstrip("]")
            if not index.isdigit() or not isinstance(node, yaml.SequenceNode):
                return None
            if int(index) >= len(node.value):
                return None
            node = node.value[int(index)]
    return None


def remove_retired_keys(project_root: Path, *, apply: bool = True) -> list[Removal]:
    """Delete every retired key from project-owned config. The persisting half of `Retired`.

    A LINE EDIT, like `normalize_command_ids`: the key's lines go, plus dkify's own
    comment directly above it when it matches `Retired.comment` exactly, and nothing
    else. The result must read back as the old document minus those keys. When a line
    edit cannot give that (flow style, a key sharing a line), the comment-preserving
    writer does it instead, under the same check. A file that is reached through a
    symlink is reported and left alone.

    `apply=False` reports and writes nothing, so `dkify upgrade --check` stays CI-usable.
    """
    from dkify.config.sparse_migrate import publish, safe_path
    from dkify.config.yaml_write import render_yaml

    removals: list[Removal] = []
    for entry in entries(scope="project", typed=True):
        fields = retired_fields(entry.schema)
        path = entry.path(project_root)
        if not fields or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        raw = read_raw(entry, project_root)
        found = [(container, key, where, retired)
                 for dotted, retired in fields
                 for container, key, where in _walk(raw, dotted.split("."))]
        if not found:
            continue
        if not safe_path(project_root, path):
            removals += [Removal(entry.rel, where, "reached through a symlink; delete it there")
                         for _, _, where, _ in found]
            continue

        lines = text.splitlines(keepends=True)
        doomed: set[int] = set()
        for container, key, where, retired in found:
            span = _span(text, where)
            if span is not None:
                first, stop = span
                above = len(retired.comment)
                if above and first >= above and tuple(
                        line.strip() for line in lines[first - above:first]) == retired.comment:
                    first -= above
                doomed.update(range(first, stop))
            del container[key]
        expected = raw
        candidate = "".join(line for i, line in enumerate(lines) if i not in doomed)
        if (yaml.safe_load(candidate) or {}) != expected:
            candidate = render_yaml(expected, text)
        if (yaml.safe_load(candidate) or {}) != expected:
            removals += [Removal(entry.rel, where, "could not be removed without other changes")
                         for _, _, where, _ in found]
            continue
        removals += [Removal(entry.rel, where) for _, _, where, _ in found]
        if apply:
            publish(path, candidate)
    return removals
