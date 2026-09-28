"""Several `config set`s, checked together and written together.

ONE PATH FOR EVERY WRITE. `dkify config set k v` is a batch of one; `dkify configure
--non-interactive k=v …` and the interactive `dkify configure` walk are batches of many.
All three stage through the functions below, so a value `config set` refuses is refused
by `configure` with the same message, and a value it accepts is written the same way.

STAGE, THEN COMMIT. `stage` reads each file once, applies every key to the in-memory
copy and validates as it goes — the typed keys against their file's schema (the whole
file, as `config set` always did), the distributor.yaml keys through `qualified`'s own
checks and then dkd's loader over the edited file, `gates.preset` through
`gate_presets`. Nothing touches the disk until every key has passed. A bad key raises
`BatchError` naming it, and the files are exactly as they were: all or nothing.

A KEY THAT CHANGES NOTHING WRITES NOTHING. A file is written only when at least one of
its keys changed value, which is what lets an interactive walk where every default is
accepted leave every file byte-identical.

Writes go through `write_raw` (the comment-preserving writer, #242) or, for a preset
swap, the two-render insert-then-delete `qualified.write_preset` does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from dkify.config import qualified
from dkify.config.registry import ConfigFile, entry_for
from dkify.config.resolve import _declared_keys, load, read_raw, write_raw
from dkify.config.types import ConfigError, Context, FieldError, Where

CONFIG_REL = ".dk/config.yaml"


class BatchError(ConfigError):
    """One key of a batch was refused. Nothing in the batch was written."""

    def __init__(self, key: str, cause: ConfigError):
        self.key = key
        self.cause = cause
        super().__init__(f"{key}: {cause}")


@dataclass(frozen=True)
class Change:
    #: The key as it was given (`gates.reviewer.enabled`, `jev.mode`).
    key: str
    rel: str
    previous: Any
    new: Any


@dataclass
class _File:
    entry: ConfigFile
    raw: dict
    kind: str  # "typed" | "distributor"
    dirty: bool = False
    #: Set when a `gates.preset` swap is staged: (rows with the new preset inserted, final rows).
    preset_plan: tuple[list, list] | None = None
    #: The first distributor key staged into this file, named if dkd refuses the result.
    first_key: str | None = None


@dataclass
class Batch:
    root: Path
    files: dict[str, _File] = field(default_factory=dict)
    changes: list[Change] = field(default_factory=list)
    #: Keys that were given but already held the value; nothing is written for them.
    unchanged: list[Change] = field(default_factory=list)

    def commit(self) -> list[Change]:
        """Write every file a change touched. Returns the changes, in the order given."""
        for f in self.files.values():
            if not f.dirty:
                continue
            if f.preset_plan is not None:
                with_new, final = f.preset_plan
                qualified.write_preset(f.entry, self.root, f.raw, with_new, final)
            else:
                write_raw(f.entry, self.root, f.raw)
        return list(self.changes)


# ---------- the typed `set` (config.yaml, gates.yaml's reviewer, any `--file`) ----------


def parse_value(text: Any) -> Any:
    """A value as `config set` reads it: YAML, so `3` is an int and `true` a bool."""
    if not isinstance(text, str):
        return text
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{text!r} is not a YAML value ({exc.__class__.__name__})") from None


def check_declared(entry: ConfigFile, key: str, root: Path) -> None:
    """Refuse a file that does not resolve today, and a key its schema does not declare.

    Load first: rather than layering one edit on top of an existing problem and reporting
    the second one next time.
    """
    document = load(entry, root)
    if document.explain(key) is None and key not in _declared_keys(entry.schema):
        raise ConfigError(f"{entry.rel} declares no key {key!r}.")


def stage_typed(entry: ConfigFile, raw: dict, key: str, text: str, root: Path) -> tuple[Any, Any]:
    """Apply `key = text` to `raw` and check the whole file against `entry.schema`.

    Returns `(previous, written)`. Mutates `raw`; raises `FieldError` for a bad value.
    """
    parsed = parse_value(text)
    if entry.rel == CONFIG_REL and key == "ai" and not parsed:
        raise ConfigError("ai requires at least one supported agent")
    cursor = raw
    parts = key.split(".")
    for part in parts[:-1]:
        nxt = cursor.get(part)
        cursor[part] = nxt if isinstance(nxt, dict) else {}
        cursor = cursor[part]
    previous = cursor.get(parts[-1])
    cursor[parts[-1]] = parsed

    where = Where(entry.rel, "")
    ctx = Context(project_root=root)
    # Check the whole file as it would be on disk, not just the one field: a value can be
    # individually valid and still contradict the rest.
    # The rc1 scaffold can still carry distributor.venv_path until upgrade removes
    # it. An ai repair must be possible before that migration; validate the edited
    # document against current fields while retaining that historical byte in raw.
    validation = raw
    if entry.rel == CONFIG_REL and key == "ai" and isinstance(raw.get("distributor"), dict):
        validation = deepcopy(raw)
        validation["distributor"].pop("venv_path", None)
    if entry.layered:
        import os
        from dkify.config.layered import inputs
        validation, _ = inputs(entry.layered, entry.path(root), raw, dict(os.environ))
    try:
        coerced = entry.schema.coerce(validation, where, ctx)
    except FieldError as exc:
        # YAML 1.1 reads `off`/`on`/`yes`/`no` as booleans, so `config set jev.mode off`
        # parsed to False and was refused by the very enum that lists `off`. When the
        # parsed value is rejected but the literal text is what the user typed, try it as
        # the string it looks like; `write_raw` quotes it on disk.
        # (A refused batch is discarded whole, so `raw` needs no restoring here.)
        if exc.where.key != key or isinstance(parsed, str) or not isinstance(text, str):
            raise
        cursor[parts[-1]] = text
        if entry.layered:
            validation, _ = inputs(entry.layered, entry.path(root), raw, dict(os.environ))
        elif validation is not raw:
            validation["ai"] = text
        coerced = entry.schema.coerce(validation, where, ctx)
        parsed = text

    # A field that reads a YAML boolean as one of its strings (`jev.mode: off` is False to
    # PyYAML, and `Enum(false_means="off")` accepts it) gets the string written, not the bool.
    leaf = coerced
    for part in parts:
        leaf = leaf.get(part) if isinstance(leaf, dict) else None
    if isinstance(leaf, str) and not isinstance(parsed, str):
        cursor[parts[-1]] = parsed = leaf
    return previous, parsed


# ---------- staging a batch ----------


def _file(batch: Batch, entry: ConfigFile, kind: str) -> _File:
    f = batch.files.get(entry.rel)
    if f is None:
        if kind == "distributor":
            qualified.require_file(entry, batch.root)
        f = _File(entry, read_raw(entry, batch.root), kind)
        batch.files[entry.rel] = f
    return f


def _record(batch: Batch, f: _File, key: str, previous: Any, new: Any) -> None:
    change = Change(key, f.entry.rel, previous, new)
    if previous == new and type(previous) is type(new):
        batch.unchanged.append(change)
        return
    f.dirty = True
    batch.changes.append(change)


def _stage_one(batch: Batch, key: str, text: str, *, force: bool, entry: ConfigFile | None) -> None:
    root = batch.root
    route = qualified.route(key) if entry is None else None
    if route is None:
        target = entry or entry_for(CONFIG_REL)
        f = _file(batch, target, "typed")
        # A legacy project may contain retired execution targets.  Replacing `ai`
        # must validate the resulting file, not reject the old list first.
        if not (target.rel == CONFIG_REL and key == "ai"):
            check_declared(target, key, root)
        previous, new = stage_typed(target, f.raw, key, text, root)
        _record(batch, f, key, previous, new)
        return

    if route.target == "gates":
        qualified.check_gates_key(route)
        target = qualified.gates_entry()
        f = _file(batch, target, "typed")
        if route.key == "preset":
            # The literal text, not YAML: `none` is a preset name, not a null.
            preset = str(text).strip()
            staged = qualified.stage_preset(root, f.raw, preset, force=force)
            if staged is None:
                _record(batch, f, key, preset, preset)
                return
            previous, with_new, final = staged
            f.preset_plan = (with_new, final)
            _record(batch, f, key, previous, preset)
            return
        # A disabled legacy reviewer can likewise be repaired through the public
        # qualified setting without accepting invalid values elsewhere.
        if route.key != "reviewer.agent":
            check_declared(target, route.key, root)
        previous, new = stage_typed(target, f.raw, route.key, text, root)
        _record(batch, f, key, previous, new)
        return

    target = qualified.distributor_entry(root)
    qualified.pattern_of(route)  # refuse an unsupported key before reading anything
    f = _file(batch, target, "distributor")
    previous, new = qualified.stage_distributor(route, parse_value(text), f.raw, root)
    if f.first_key is None:
        f.first_key = key
    _record(batch, f, key, previous, new)


def stage(root: Path, pairs: list[tuple[str, Any]], *, force: bool = False,
          entry: ConfigFile | None = None) -> Batch:
    """Validate every `(key, text)` in order against one in-memory copy of each file.

    `entry` pins unqualified keys to one file (`config set --file`); by default they are
    config.yaml's and a `gates.`/`distributor.<section>.` prefix routes to that file.
    Raises `BatchError` for the first key refused. Writes nothing; see `Batch.commit`.
    """
    batch = Batch(root)
    for key, text in pairs:
        try:
            _stage_one(batch, key, text, force=force, entry=entry)
        except BatchError:
            raise
        except ConfigError as exc:
            raise BatchError(key, exc) from None
    # dkd's loader over each edited distributor.yaml, once, after every key is in.
    for f in batch.files.values():
        if f.kind != "distributor" or not f.dirty:
            continue
        error, _warnings = qualified.dkd_verdict(f.raw, root)
        if error is not None:
            key = f.first_key or "distributor"
            inner = qualified.route(key)
            raise BatchError(key, ConfigError(
                f"{f.entry.rel}: {inner.key if inner else key}: dkd would refuse this file: {error}"
            ))
    return batch


def apply(root: Path, pairs: list[tuple[str, Any]], *, force: bool = False,
          entry: ConfigFile | None = None) -> Batch:
    """`stage` and then `commit`. Returns the batch, committed."""
    batch = stage(root, pairs, force=force, entry=entry)
    batch.commit()
    return batch
