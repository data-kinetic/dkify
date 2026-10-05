"""One resolver, one declared precedence, and provenance for every value.

THE PRECEDENCE (FR-004, D103, extended for scope by the 009 sequencing plan):

    packaged default  <  ~/.dk/<file>  <  .dk/<file>  <  DK_<PATH>  <  --flag

Fixed, declared, and the same for every module. Before this, precedence was
whatever each of thirty-one `yaml.safe_load` call sites happened to do with a
missing key, which is why "where did that value come from?" was a grep across
sixteen files and a guess.

`DK_` NAMES ARE DERIVED, NOT INVENTED. The dotted key path, uppercased, `.` to
`_`, prefixed `DK_`: `distributor.gates_path` -> `DK_DISTRIBUTOR_GATES_PATH`.
Declared as a function so the mapping is one rule rather than a table somebody
has to remember to extend — and so `config explain` can state the variable a
user *would* set, not only the one they did.

PROVENANCE IS CAPTURED ON THE WAY IN, NOT RE-DERIVED. `explain` is the reason
this module exists in the shape it does (US-2): an operator debugging a run that
used the wrong model should get the file and the line, and re-deriving that after
the fact means re-reading every layer and hoping the answer comes out the same.
So a resolved value carries where it came from.

LINE NUMBERS WITHOUT A NEW DEPENDENCY (FR-008). `yaml.safe_load` throws position
information away, but PyYAML's composer does not: `yaml.compose()` returns a node
tree where every node carries a `start_mark`. Walking that tree to a key path is
twenty lines and no new package. JSON gets no line numbers — the stdlib decoder
does not expose them, and inventing a hand-rolled JSON position scanner to fill
in a field that only `explain` prints would be the wrong trade.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from dkify.config.registry import ConfigFile, Scope, entry_for
from dkify.config.types import (
    UNUSABLE,
    ConfigError,
    Context,
    Deprecation,
    Field,
    FieldError,
    Mapping,
    Sequence,
    Where,
)
from dkify.config.versioning import gate
from dkify.config.yaml_write import write_yaml

Layer = Literal["default", "cache", "machine", "file", "env", "flag"]


@dataclass(frozen=True)
class Resolved:
    """A value and the answer to "where did that come from?"."""

    key: str
    value: Any
    layer: Layer
    scope: Scope = "project"
    source: str | None = None
    line: int | None = None

    def describe(self) -> str:
        if self.layer in ("file", "machine", "cache"):
            where = self.source or "?"
            return f"{where}:{self.line}" if self.line else where
        if self.layer == "env":
            return f"${env_name(self.key)}"
        if self.layer == "flag":
            return "--flag"
        if self.source:
            location = f"{self.source}:{self.line}" if self.line else self.source
            return f"packaged default ({location})"
        return "packaged default"


def env_name(key: str) -> str:
    """`distributor.gates_path` -> `DK_DISTRIBUTOR_GATES_PATH`."""
    return "DK_" + key.replace(".", "_").replace("-", "_").upper()


# ---------- reading a file, with positions ----------


def _compose(text: str):
    try:
        return yaml.compose(text)
    except yaml.YAMLError:
        return None


def line_of(text: str, key: str) -> int | None:
    """1-based line of `key` (`phases[0].command`) in `text`, or None.

    Best effort by construction: it is used to make an error message findable,
    never to decide anything. A file that will not compose, or a key that is not
    in it, simply yields no line rather than raising over a diagnostic.
    """
    node = _compose(text)
    if node is None or not key:
        return None
    for part in key.split("."):
        name, _, indices = part.partition("[")
        if name:
            if not isinstance(node, yaml.MappingNode):
                return None
            for key_node, value_node in node.value:
                if getattr(key_node, "value", None) == name:
                    node = value_node
                    break
            else:
                return None
        for chunk in indices.split("[") if indices else ():
            chunk = chunk.rstrip("]")
            if not chunk.isdigit() or not isinstance(node, yaml.SequenceNode):
                return None
            index = int(chunk)
            if index >= len(node.value):
                return None
            node = node.value[index]
    return node.start_mark.line + 1


def _parse(path: Path, *, reject_empty: bool = False) -> dict:
    """Read and decode one config file, or raise `ConfigError` naming it.

    A file that will not parse is a `ConfigError` like any other problem with
    it, not a raw `yaml.YAMLError` or `json.JSONDecodeError`. Letting the
    decoder's own exception escape would put the burden on all thirty-one
    migrating callers to wrap it — and the one thing every one of them wants
    from that exception, the path, is exactly what it does not carry.
    """
    text = path.read_text()
    if reject_empty and not text.strip():
        raise ConfigError(f"{path} is empty")
    try:
        if path.suffix == ".json":
            data = json.loads(text) if text.strip() else {}
        else:
            data = yaml.safe_load(text) if text.strip() else {}
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} is not a mapping")
    return data


# ---------- flattening ----------


def flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Nested mapping -> dotted keys. Lists are leaves.

    A list is a leaf because `DK_PHASES_0_COMMAND` is not an override anybody
    would write, and pretending it is would put an env layer on a shape that
    cannot round-trip back to YAML.
    """
    out: dict[str, Any] = {}
    if isinstance(value, dict):
        for name, sub in value.items():
            key = f"{prefix}.{name}" if prefix else str(name)
            if isinstance(sub, dict):
                out.update(flatten(sub, key))
            else:
                out[key] = sub
    elif prefix:
        out[prefix] = value
    return out


def _declared_keys(schema: Mapping | None, prefix: str = "") -> dict[str, Field]:
    """Every dotted leaf key the schema declares, with its `Field`.

    RECURSES THROUGH SEQUENCES OF MAPPINGS, as `phases[].command`. It did not until
    Phase 6, and the omission was invisible because the function still returned a
    plausible-looking list: `auto.yaml` reported two keys (`version`, `phases`) when
    it declares six, and `tags.yaml` reported four while every field of every tag and
    budget sat underneath a `Sequence`.

    That mattered beyond this function. `tests/test_no_orphan_config_keys.py` builds
    its entire notion of "declared" from here, so the T042 gate was silently checking
    the top level of each file and nothing nested — a gate that looked green over the
    keys it could not see. Its docstring lists the limits it knows about, and this was
    not one of them, which is the worse kind: a stated scope that is wider than the
    real one.
    """
    out: dict[str, Field] = {}
    if schema is None:
        return out
    for name, spec in schema.fields.items():
        key = f"{prefix}.{name}" if prefix else name
        inner = spec.type
        # `[]` rather than an index: this is the SHAPE of the key, not one instance of
        # it, and `phases[0].command` would claim the schema declares a first element.
        if isinstance(inner, Sequence) and isinstance(inner.item, Mapping) and inner.item.fields:
            out.update(_declared_keys(inner.item, f"{key}[]"))
        elif isinstance(inner, Mapping) and inner.fields:
            out.update(_declared_keys(inner, key))
        else:
            out[key] = spec
    return out


def _coerce_env(raw: str, spec: Field, where: Where, ctx: Context) -> Any:
    """An env var is always a string; let the declared type say what it means.

    `bool` and `int` need the string decoded before their type sees it —
    `Bool.coerce("true")` correctly refuses, because inside a YAML file `"true"`
    really is a string and really is a mistake. The environment has no such
    distinction to lose.
    """
    from dkify.config.types import Bool, Int

    value: Any = raw
    if isinstance(spec.type, Bool):
        lowered = raw.strip().lower()
        if lowered not in ("true", "false", "1", "0", "yes", "no"):
            raise FieldError(where, f"expected a boolean, got {raw!r}")
        value = lowered in ("true", "1", "yes")
    elif isinstance(spec.type, Int):
        try:
            value = int(raw.strip())
        except ValueError:
            raise FieldError(where, f"expected an integer, got {raw!r}") from None
    return spec.type.coerce(value, where, ctx)


# ---------- the document ----------


@dataclass
class Document:
    """A validated config file, plus everything `explain` needs about it."""

    entry: ConfigFile
    path: Path
    exists: bool
    data: dict
    resolved: dict[str, Resolved]
    deprecations: list[Deprecation]
    #: Only ever non-empty for a `collect=True` read. A fail-fast read raises on the
    #: first problem, so there is nothing left to carry; a collecting one keeps going
    #: and hands back everything it could not use. `doctor`'s DK006 and `dkify config
    #: validate` are what surface these — a loader on a hot path must not print.
    problems: list[FieldError] = field(default_factory=list)

    def get(self, key: str, default: Any = None) -> Any:
        found = self.resolved.get(key)
        return default if found is None else found.value

    def explain(self, key: str) -> Resolved | None:
        return self.resolved.get(key)


def read_raw(rel: str | ConfigFile, project_root: Path | None = None,
             env: dict[str, str] | None = None, *, reject_empty: bool = False) -> dict:
    """The file exactly as written, with no schema applied.

    `load()` returns a *validated and defaulted* document, which is what every
    reader wants and exactly what a writer must not have: round-tripping it would
    materialise every default into the file and silently drop anything the schema
    does not declare. `dkify config set` needs the bytes as they are.

    Lives here rather than in the CLI so that the registry owns writes as well as
    reads — the Phase 2 gate is about where a registered path gets parsed, and
    "except when we are writing it" is not an exception worth carving.
    """
    entry = entry_for(rel) if isinstance(rel, str) else rel
    path = entry.path(project_root, dict(os.environ if env is None else env))
    if not path.is_file():
        return {}
    return _parse(path, reject_empty=reject_empty)


def write_raw(rel: str | ConfigFile, project_root: Path | None, data: dict,
              env: dict[str, str] | None = None) -> Path:
    """Write a project config file back. Refuses a machine-scoped entry.

    Machine files are shared by every repo on the box; a project-scoped command
    that could rewrite one is a footgun pointed at every other checkout.
    """
    entry = entry_for(rel) if isinstance(rel, str) else rel
    if entry.scope != "project":
        raise ConfigError(f"{entry.rel} is machine-scoped; not writable from a project")
    path = entry.path(project_root, dict(os.environ if env is None else env))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        # Comments and layout survive (#242): only the keys that changed are rewritten.
        original = path.read_text() if path.is_file() else None
        write_yaml(path, data, original=original)
    return path


def load(
    rel: str | ConfigFile,
    project_root: Path | None = None,
    *,
    flags: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
    ctx: Context | None = None,
    collect: bool = False,
    _cache: bool = True,
    _raw: dict | None = None,
) -> Document:
    """Read, version-gate, validate and resolve one declared config file.

    Raises `FieldError` for a value that does not satisfy its declared type and
    `VersionError` for a file this reader must not interpret. An *absent* file
    is not an error: it resolves to the schema's declared defaults, because
    "this project has not opted in" is a normal state and every existing reader
    already treats it as one.
    """
    entry = entry_for(rel) if isinstance(rel, str) else rel
    env = dict(os.environ if env is None else env)
    flags = flags or {}
    ctx = ctx or Context(project_root=project_root)
    if ctx.project_root is None:
        ctx.project_root = project_root

    path = entry.path(project_root, env)
    exists = path.is_file()
    raw: dict = {}
    text = ""
    if exists:
        text = path.read_text()
        raw = _parse(path)
        if entry.version is not None:
            raw = gate(
                raw,
                current=entry.version,
                version_key=entry.version_key or "version",
                migrations=entry.migrations,
                what=str(path),
            )

    # Internal dependency reads for cache binding use this same resolver with
    # cache disabled. Candidate migration documents may supply their own raw map.
    if _raw is not None:
        from copy import deepcopy
        raw = deepcopy(_raw)
    origins = {}
    if entry.layered:
        from dkify.config.layered import inputs
        raw, origins = inputs(entry.layered, path, raw, env, project_root=project_root or Path.cwd(),
                              flags=flags, cache=_cache)

    where = Where(entry.rel, "", path if exists else None)
    problems: list[FieldError] = []
    if entry.schema is None:
        data = dict(raw)
    elif collect:
        got, problems = entry.schema.validate(raw, where, ctx)
        data = dict(raw) if got is UNUSABLE else got
    else:
        data = entry.schema.coerce(raw, where, ctx)

    layer: Layer = "machine" if entry.scope == "machine" else "file"
    declared = _declared_keys(entry.schema)
    present = flatten(raw)
    resolved: dict[str, Resolved] = {}
    source_texts = {path: text}

    def source_line(origin_path, origin_key):
        if origin_path is None or origin_path.suffix != ".yaml":
            return None
        if origin_path not in source_texts:
            source_texts[origin_path] = origin_path.read_text()
        return line_of(source_texts[origin_path], origin_key)

    for key, value in flatten(data).items():
        spec = declared.get(key)
        if key in origins:
            origin_layer, origin_path, origin_key = origins[key]
            resolved[key] = Resolved(key, value, origin_layer, entry.scope,
                                     str(origin_path) if origin_path else None,
                                     source_line(origin_path, origin_key))
        elif key in present:
            resolved[key] = Resolved(
                key, value, layer, entry.scope, str(path), line_of(text, key)
            )
        else:
            resolved[key] = Resolved(key, value, "default", entry.scope)

        name = env_name(key)
        if name in env:
            at = Where(entry.rel, key, path if exists else None)
            coerced = _coerce_env(env[name], spec, at, ctx) if spec else env[name]
            resolved[key] = Resolved(key, coerced, "env", entry.scope, name)

        if key in flags and flags[key] is not None:
            resolved[key] = Resolved(key, flags[key], "flag", entry.scope)

    # A flag or env var for a declared key the file never mentioned still wins.
    for key, spec in declared.items():
        if key in resolved:
            continue
        name = env_name(key)
        if key in flags and flags[key] is not None:
            resolved[key] = Resolved(key, flags[key], "flag", entry.scope)
        elif name in env:
            at = Where(entry.rel, key, path if exists else None)
            resolved[key] = Resolved(
                key, _coerce_env(env[name], spec, at, ctx), "env", entry.scope, name
            )
        elif "[]" not in key and spec.has_default and spec.default is not None:
            # A leaf under an ABSENT optional block still has its declared default.
            # Without this, `config get mesh.mode` on a project that never wrote a
            # `mesh:` block said the file "declares no key 'mesh.mode'" — false, and
            # the opposite of the docstring above: absence resolves to the defaults.
            resolved[key] = Resolved(key, spec.default, "default", entry.scope)

    # Existing supported environment/flag overrides must reach runtime data too.
    if entry.layered:
        for key, winning in resolved.items():
            if winning.layer not in ("env", "flag") or "[]" in key:
                continue
            cursor = data
            parts = key.split(".")
            for part in parts[:-1]:
                if not isinstance(cursor.get(part), dict):
                    cursor[part] = {}
                cursor = cursor[part]
            cursor[parts[-1]] = winning.value

    # Gate provenance uses stable names and original source indices.
    if entry.layered == "gates" and origins:
        values = {f"gates.{row['name']}.{k}": v for row in data.get("gates", []) for k, v in row.items()}
        for key, (origin_layer, origin_path, origin_key) in origins.items():
            if not key.startswith("gates."):
                continue
            value = values.get(key, False if key.endswith(".enabled") else None)
            resolved[key] = Resolved(key, value, origin_layer, entry.scope, str(origin_path) if origin_path else None,
                                     source_line(origin_path, origin_key))

    return Document(entry, path, exists, data, resolved, list(ctx.deprecations), problems)


#: Messages `announce` has already printed in this process.
_ANNOUNCED: set[str] = set()


def announce(document: Document) -> None:
    """Print each deprecation `document` carries, once per process, on stderr.

    `load` records and never prints (see `Document.problems`). A consumer about to act
    on the file calls this, so whoever runs `dkify implement` sees that a value is old.
    Otherwise only someone who also runs `doctor` would see it. Once per process,
    because one run loads `.dk/gates.yaml` several times (preflight, every task, the
    reviewer).
    """
    import sys

    for note in document.deprecations:
        if note.message in _ANNOUNCED:
            continue
        _ANNOUNCED.add(note.message)
        sys.stderr.write(f"dkify: warning: {note.message}\n")


def resolve(
    rel: str | ConfigFile,
    key: str,
    project_root: Path | None = None,
    **kwargs,
) -> Resolved | None:
    """One key, with its provenance. The `dkify config explain` primitive."""
    return load(rel, project_root, **kwargs).explain(key)
