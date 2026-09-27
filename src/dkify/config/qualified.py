"""File-qualified keys: `dkify config get/set/explain` for `gates.yaml` and `distributor.yaml`.

THE RULE. A key is config.yaml's unless its prefix names another file:

    gates.<key>                         -> .dk/gates.yaml, key `<key>`
    distributor.routing.<...>           -> distributor.yaml (`distributor.config_path`)
    distributor.policy.<...>            -> distributor.yaml
    distributor.routes.<...>            -> distributor.yaml
    distributor.escalation_chain.<...>  -> distributor.yaml
    anything else                       -> .dk/config.yaml, exactly as before

`distributor.` is the one shared prefix: config.yaml has its own `distributor:` block
(`mode`, `config_path`, `prices_path`, ...), so for that prefix the SECOND segment decides.
The two sets of names are disjoint and a test pins that, so `distributor.mode` can only
ever mean config.yaml's switch. config.yaml has no `gates` key at all.

WHERE THE FILES ARE. `gates.yaml` is `pipeline.gates.GATES_REL`, the path every gate runner
reads. `distributor.yaml` is wherever config.yaml's `distributor.config_path` says, which is
also what `dkd` is started against — so `set` writes the file that will actually be read.

WHAT VALIDATES WHAT. Nothing here restates a schema that already exists:

  * `gates.reviewer.*` goes through `GATES_SCHEMA` in the registry, the same declaration
    `load_gates` and the reviewer read through (the CLI's ordinary typed `set`).
  * `distributor.*` is checked key by key for a good message (the task kind is one dkd
    knows, the alias is in the roster), and then the WHOLE edited file goes through dkd's
    own loader, `DistributorConfig.from_dict`, which is the schema dkd runs with. A value
    it would refuse at run time is refused here instead.
  * `gates.preset` is a reading of the `gates:` list, not a stored key; see
    `pipeline/gate_presets.py` for why, and for the ruling on what setting one does.

Writes go through `write_raw`, the comment-preserving writer config.yaml already uses, so a
written file is a user edit like any other and `upgrade` keeps it.
"""

from __future__ import annotations

import dataclasses
import difflib
import sys
import typing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from dkify.config.registry import ConfigFile, entry_for
from dkify.config.resolve import line_of, read_raw, write_raw
from dkify.config.types import (
    AgentId,
    Bool,
    ConfigError,
    Context,
    Enum,
    FieldError,
    Int,
    Number,
    Where,
)

Target = Literal["gates", "distributor"]

#: distributor.yaml sections reachable through `distributor.<section>.…`. Anything else
#: under `distributor.` is config.yaml's block.
DISTRIBUTOR_SECTIONS: tuple[str, ...] = ("routing", "policy", "routes", "escalation_chain")

DISTRIBUTOR_REL = ".dk/distributor.yaml"

#: The distributor.yaml keys `config set` writes, in the order `explain` lists them.
DISTRIBUTOR_KEYS: tuple[str, ...] = (
    "routing.mode",
    "policy.budget_usd_per_run",
    "policy.max_parallel",
    "routes.by_task_kind.<kind>",
    "escalation_chain.<kind>",
)


class UnsupportedKey(ConfigError):
    """A file-qualified key that names no setting `config` can reach."""


@dataclass(frozen=True)
class Route:
    qualified: str
    target: Target
    #: The key inside the target file.
    key: str


def route(key: str) -> Route | None:
    """Where a dotted key lives, or `None` for config.yaml (the unqualified default)."""
    head, _, rest = key.partition(".")
    if head == "gates" and rest:
        return Route(key, "gates", rest)
    if head == "distributor" and rest.partition(".")[0] in DISTRIBUTOR_SECTIONS:
        return Route(key, "distributor", rest)
    return None


# ---------- the files, at their configured paths ----------


def gates_entry() -> ConfigFile:
    from dkify.pipeline.gates import GATES_REL

    return entry_for(GATES_REL)


def distributor_entry(root: Path) -> ConfigFile:
    """The registry's distributor.yaml entry, moved to `distributor.config_path`."""
    from dkify.distributor import distributor_config

    rel = str(distributor_config(root).get("config_path") or DISTRIBUTOR_REL)
    return dataclasses.replace(entry_for(DISTRIBUTOR_REL), rel=rel)


def _dig(data: Any, key: str) -> Any:
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def _closest(value: str, known: typing.Sequence[str]) -> str | None:
    found = difflib.get_close_matches(value, list(known), n=1, cutoff=0.6)
    return found[0] if found else None


# ---------- gates.yaml ----------


def _reviewer_fields() -> dict:
    from dkify.config.registry import _REVIEWER

    return _REVIEWER.fields


def gates_supported() -> list[str]:
    return [f"gates.reviewer.{name}" for name in _reviewer_fields()] + ["gates.preset"]


def check_gates_key(r: Route, verb: str = "set") -> None:
    """Refuse a gates.yaml key `config` does not reach; the typed `set` does the rest."""
    head, _, leaf = r.key.partition(".")
    if r.key == "preset" or (head == "reviewer" and leaf in _reviewer_fields()):
        return
    raise UnsupportedKey(
        f"{r.qualified}: config {verb} supports {', '.join(gates_supported())}; "
        f"edit {gates_entry().rel} for anything else"
    )


def allowed_for_type(spec_type: Any, ctx: Context) -> str:
    if isinstance(spec_type, Bool):
        return "true, false"
    if isinstance(spec_type, Enum):
        return ", ".join(spec_type.members)
    if isinstance(spec_type, AgentId):
        return ", ".join(ctx.known_agents())
    if isinstance(spec_type, Int):
        lo, hi = spec_type.minimum, spec_type.maximum
        if lo is not None and hi is not None:
            return f"an integer {lo}..{hi}"
        if lo is not None:
            return f"an integer >= {lo}"
        return "an integer"
    if isinstance(spec_type, Number):
        return "a number > 0" if spec_type.positive else "a number"
    return "a string"


def gates_allowed(r: Route, ctx: Context) -> str:
    from dkify.pipeline.gate_presets import PRESET_NAMES

    if r.key == "preset":
        return ", ".join(PRESET_NAMES)
    return allowed_for_type(_reviewer_fields()[r.key.partition(".")[2]].type, ctx)


def _gates_rows(root: Path) -> list:
    from dkify.config import load
    raw = load(gates_entry(), root).data
    rows = raw.get("gates") if isinstance(raw, dict) else None
    return list(rows) if isinstance(rows, list) else []


def current_preset(root: Path) -> str:
    from dkify.pipeline.gate_presets import current_preset as _current

    return _current(_gates_rows(root))


def stage_preset(root: Path, raw: dict, preset: str, *, force: bool) -> tuple[str, list, list] | None:
    """Check a swap to `preset` against gates.yaml's `raw`. Writes nothing.

    Returns `(previous, rows with the new preset inserted, final rows)`, or `None` when the
    file already holds `preset`. Refuses without `force` when the swap would remove or
    rewrite a gate, and checks the result through the schema `load_gates` uses.
    """
    from dkify.pipeline.gate_presets import PRESET_NAMES, plan, removals
    from dkify.pipeline.gate_presets import current_preset as _current

    entry = gates_entry()
    if preset not in PRESET_NAMES:
        raise FieldError(
            Where(entry.rel, "preset"),
            f"{preset!r} is not one of {', '.join(PRESET_NAMES)}",
            suggestion=_closest(preset, PRESET_NAMES),
        )
    if "_dk" in raw:
        import os
        from dkify.config.layered import inputs
        view, _ = inputs("gates", entry.path(root), raw, dict(os.environ))
    else:
        view = raw
    rows = view.get("gates") if isinstance(view.get("gates"), list) else []
    previous = _current(rows)
    if previous == preset:
        return None
    dropped = removals(rows, preset)
    if dropped and not force:
        raise UnsupportedKey(
            f"gates.preset {preset}: would replace {', '.join(dropped)} in {entry.rel}, "
            "and the comments that belong to them. "
            "Re-run with --force to do it (the `jev` gate and your own gates keep their "
            "places and comments)."
        )
    with_new, final = plan(rows, preset)
    # Through the same schema load_gates uses, before anything is written.
    entry.schema.coerce({**view, "gates": final}, Where(entry.rel, ""), Context(project_root=root))
    return previous, with_new, final


def write_preset(entry: ConfigFile, root: Path, raw: dict, with_new: list, final: list) -> None:
    """Write a staged preset swap (and whatever else `raw` holds).

    Two renders, one write: insert the new rows, then delete the old ones, so the writer
    sees pure inserts and deletes (`gate_presets.plan` says why), and the file on disk
    only ever holds the finished result.
    """
    from dkify.config.yaml_write import render_yaml

    path = entry.path(root)
    original = path.read_text() if path.is_file() else None
    if "_dk" in raw:
        from dkify.config.layered import gate_edit
        path.write_text(render_yaml(gate_edit(root, raw, final), original), encoding="utf-8")
        return
    halfway = render_yaml({**raw, "gates": with_new}, original)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_yaml({**raw, "gates": final}, halfway), encoding="utf-8")


def set_preset(root: Path, preset: str, *, force: bool) -> tuple[str, str, str] | None:
    """Swap the preset gates in gates.yaml. Returns `(rel, previous, new)`, or `None` when
    the file already holds `preset` and nothing was written.

    Refuses without `force` when the swap would remove or rewrite a gate.
    """
    entry = gates_entry()
    raw = read_raw(entry, root)
    staged = stage_preset(root, raw, preset, force=force)
    if staged is None:
        return None
    previous, with_new, final = staged
    write_preset(entry, root, raw, with_new, final)
    return entry.rel, previous, preset


# ---------- distributor.yaml ----------


#: Fallback notes already printed, so one command says it once, not once per lookup.
_NOTED: set[str] = set()


def _dkd(root: Path):
    """dkd's config/registry/tasks modules; a `ConfigError` when no copy loads at all."""
    from dkify.distributor import dkd_config_modules

    try:
        modules = dkd_config_modules(root)
    except Exception as exc:  # any failure is reported, never a traceback
        raise ConfigError(
            f"could not load dkd to check the distributor config ({type(exc).__name__}: {exc})"
        ) from exc
    note = getattr(modules, "note", None)
    if note and note not in _NOTED:
        _NOTED.add(note)
        sys.stderr.write(f"dkify: {note}\n")
    return modules


def _packaged_tasks():
    """The `dkd.tasks` dkify ships, loaded under a private name so it can sit beside an
    older vendored `dkd.tasks` in `sys.modules`. It imports only the standard library."""
    from dkify.pipeline.retry_policy import packaged_dkd_module

    return packaged_dkd_module("tasks")


def task_kinds(root: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(every task kind, the implementer kinds), from dkd itself.

    A vendored dkd from before #278 has no `IMPLEMENTER_KINDS`; the packaged copy's
    vocabulary stands in for whatever the vendored one does not declare.
    """
    tasks = _dkd(root).tasks
    every = tuple(typing.get_args(getattr(tasks, "TaskKind", None)))
    implementer = getattr(tasks, "IMPLEMENTER_KINDS", None)
    if not every or implementer is None:
        try:
            packaged = _packaged_tasks()
        except Exception as exc:  # reported, never a traceback
            raise ConfigError(f"could not read dkd's task kinds ({type(exc).__name__}: {exc})") from exc
        every = every or tuple(typing.get_args(packaged.TaskKind))
        implementer = implementer if implementer is not None else packaged.IMPLEMENTER_KINDS
    return every, tuple(k for k in every if k in implementer)


def _pattern(r: Route, verb: str = "set") -> tuple[str, str | None]:
    """(the DISTRIBUTOR_KEYS pattern `r` matches, the `<kind>` it names)."""
    parts = r.key.split(".")
    if r.key in DISTRIBUTOR_KEYS:
        return r.key, None
    if len(parts) == 3 and parts[:2] == ["routes", "by_task_kind"]:
        return "routes.by_task_kind.<kind>", parts[2]
    if len(parts) == 2 and parts[0] == "escalation_chain":
        return "escalation_chain.<kind>", parts[1]
    raise UnsupportedKey(
        f"{r.qualified}: config {verb} supports "
        f"{', '.join('distributor.' + k for k in DISTRIBUTOR_KEYS)}; "
        f"edit the distributor.yaml for anything else"
    )


def pattern_of(r: Route, verb: str = "set") -> tuple[str, str | None]:
    """(the DISTRIBUTOR_KEYS pattern `r` matches, the `<kind>` it names); refuses others."""
    return _pattern(r, verb)


def require_file(entry: ConfigFile, root: Path) -> Path:
    """distributor.yaml's path, or a `ConfigError` saying how to get one."""
    return _require_file(entry, root)


def _require_file(entry: ConfigFile, root: Path) -> Path:
    path = entry.path(root)
    if not path.is_file():
        raise ConfigError(
            f"{entry.rel} does not exist, so there is no distributor config to change. "
            "Turn the distributor on first: `dkify upgrade --distributor on`."
        )
    return path


def _type_for(pattern: str):
    from dkify.distributor import VALID_ROUTING_MODES

    return {
        "routing.mode": Enum(VALID_ROUTING_MODES),
        "policy.budget_usd_per_run": Number(positive=True),
        "policy.max_parallel": Int(minimum=1),
    }.get(pattern)


def distributor_allowed(r: Route, root: Path) -> str:
    pattern, _ = _pattern(r)
    spec = _type_for(pattern)
    if spec is not None:
        return allowed_for_type(spec, Context(project_root=root))
    every, implementer = task_kinds(root)
    try:
        roster = ", ".join(_roster(read_raw(distributor_entry(root), root), root))
    except ConfigError:
        roster = "the aliases under `models:`"
    if pattern == "routes.by_task_kind.<kind>":
        return f"<kind>: {', '.join(every)}; alias: {roster}"
    return (f"<kind>: {', '.join(implementer)}; a list of aliases from: {roster} "
            "(no review/judge alias)")


def _roster(raw: dict, root: Path | None = None) -> list[str]:
    """dkd's roster (#414): the `.dk/models.yaml` lanes with a `dkd` column, then `raw`'s
    own `models:` — the merge dkd applies."""
    from dkify.agents.models import _lanes, lane_key

    models = raw.get("models")
    names = set(models) if isinstance(models, dict) else set()
    if root is not None:
        from dkify.agents.models import dkd_roster

        lanes = {k for k in dkd_roster(root)[0] if lane_key({n: 0 for n in names}, k) is None}
        names |= lanes
    elif not names:
        names = set(_lanes().LANES)
    return sorted(names)


def _check_alias(alias: Any, roster: list[str], where: Where) -> str:
    from dkify.agents.models import lane_key

    if isinstance(alias, str) and alias not in roster and lane_key(
            {name: 0 for name in roster}, alias) is not None:
        return alias  # a lane or its pre-3.0 spelling: dkd resolves either (#414)
    if not isinstance(alias, str) or alias not in roster:
        raise FieldError(
            where,
            f"{alias!r} is not a model alias in this distributor.yaml; roster: {', '.join(roster)}",
            suggestion=_closest(str(alias), roster),
        )
    return alias


def _check_kind(pattern: str, kind: str | None, root: Path, where: Where) -> None:
    """Refuse a `<kind>` dkd does not know: any task kind for a route, an implementer
    kind for a chain."""
    if kind is None:
        return
    every, implementer = task_kinds(root)
    if pattern == "routes.by_task_kind.<kind>":
        if kind not in every:
            raise FieldError(where, f"{kind!r} is not a task kind; kinds: {', '.join(every)}",
                             suggestion=_closest(str(kind), every))
        return
    if kind not in implementer:
        hint = " (`review` is the reviewer's route, not a chain)" if kind in every else ""
        raise FieldError(
            where,
            f"{kind!r} is not an implementer kind{hint}; kinds: {', '.join(implementer)}",
            suggestion=_closest(str(kind), implementer),
        )


def _check_distributor_value(r: Route, parsed: Any, raw: dict, root: Path, rel: str) -> Any:
    pattern, kind = _pattern(r)
    where = Where(rel, r.key)
    ctx = Context(project_root=root)
    spec = _type_for(pattern)
    if spec is not None:
        return spec.coerce(parsed, where, ctx)

    _check_kind(pattern, kind, root, where)
    roster = _roster(raw, root)
    if pattern == "routes.by_task_kind.<kind>":
        return _check_alias(parsed, roster, where)
    chain = [a.strip() for a in parsed.split(",")] if isinstance(parsed, str) else parsed
    if not isinstance(chain, list) or not chain:
        raise FieldError(where, "expected a non-empty list of lanes, e.g. [mid, premium]")
    return [_check_alias(a, roster, Where(rel, f"{r.key}[{i}]")) for i, a in enumerate(chain)]


def dkd_verdict(raw: dict, root: Path) -> tuple[str | None, tuple[str, ...]]:
    """(the error dkd's own loader raises for `raw`, or None; its load warnings)."""
    try:
        dkd = _dkd(root)
    except ConfigError as exc:
        return str(exc), ()
    # The lanes the loader merges in (#414); an older vendored dkd reads distributor.yaml alone.
    load_lanes = getattr(dkd.config, "load_lanes", None)
    kwargs = {"lanes": load_lanes(root / ".dk" / "models.yaml")} if load_lanes else {}
    try:
        config = dkd.config.DistributorConfig.from_dict(raw, **kwargs)
    except dkd.registry.RegistryError as exc:
        return str(exc), ()
    except Exception as exc:  # noqa: BLE001 — a loader crash is a FAIL row, not a traceback
        return f"{type(exc).__name__}: {exc}", ()
    # `load_warnings` arrived with #278; an older vendored dkd has none to give.
    return None, tuple(getattr(config, "load_warnings", ()) or ())


def stage_distributor(r: Route, parsed: Any, raw: dict, root: Path) -> tuple[Any, Any]:
    """Check one distributor.yaml key and apply it to `raw`. Returns `(previous, new)`.

    Key by key only: dkd's loader over the whole edited file (`dkd_verdict`) is the
    caller's, once every key of a batch is in.
    """
    entry = distributor_entry(root)
    value = _check_distributor_value(r, parsed, raw, root, entry.rel)
    parts = r.key.split(".")
    cursor = raw
    for part in parts[:-1]:
        nxt = cursor.get(part)
        cursor[part] = nxt if isinstance(nxt, dict) else {}
        cursor = cursor[part]
    previous = cursor.get(parts[-1])
    cursor[parts[-1]] = value
    return previous, value


def set_distributor(r: Route, parsed: Any, root: Path) -> tuple[str, Any, Any]:
    """Validate and write one distributor.yaml key. Returns `(rel, previous, new)`."""
    entry = distributor_entry(root)
    _pattern(r)  # refuse an unsupported key before anything else
    _require_file(entry, root)
    raw = read_raw(entry, root)
    previous, value = stage_distributor(r, parsed, raw, root)
    error, _warnings = dkd_verdict(raw, root)
    if error is not None:
        raise ConfigError(f"{entry.rel}: {r.key}: dkd would refuse this file: {error}")
    write_raw(entry, root, raw)
    return entry.rel, previous, value


# ---------- reading ----------


@dataclass(frozen=True)
class Lookup:
    route: Route
    rel: str
    value: Any
    #: `path:line`, or a sentence saying why there is no line.
    source: str
    layer: str
    allowed: str


def _source(path: Path, text: str, key: str) -> str | None:
    line = line_of(text, key)
    return f"{path}:{line}" if line else None


def lookup(r: Route, root: Path, verb: str = "get") -> Lookup:
    """The value a file-qualified key resolves to, where it came from, what it may be."""
    ctx = Context(project_root=root)
    if r.target == "gates":
        check_gates_key(r, verb)
        entry = gates_entry()
        path = entry.path(root)
        text = path.read_text() if path.is_file() else ""
        if r.key == "preset":
            where = _source(path, text, "gates")
            return Lookup(r, entry.rel, current_preset(root),
                          f"{where or entry.rel} (read from the gates: list)", "derived",
                          gates_allowed(r, ctx))
        from dkify.config import load as config_load

        found = config_load(entry, root).explain(r.key)
        if found is not None and found.layer != "default":
            # Name whatever actually supplied the value — the file, or an env override
            # that won over it — never "packaged default" for a value someone set.
            return Lookup(r, entry.rel, found.value, found.describe(), found.layer,
                          gates_allowed(r, ctx))
        spec = _reviewer_fields()[r.key.partition(".")[2]]
        value = found.value if found is not None else (spec.default if spec.has_default else None)
        return Lookup(r, entry.rel, value, "packaged default", "default", gates_allowed(r, ctx))

    entry = distributor_entry(root)
    pattern, kind = _pattern(r, verb)
    path = _require_file(entry, root)
    _check_kind(pattern, kind, root, Where(entry.rel, r.key))
    text = path.read_text()
    raw = read_raw(entry, root)
    allowed = distributor_allowed(r, root)
    value = _dig(raw, r.key)
    if value is not None:
        # The value in the file wins; its line is best effort and only makes it findable.
        where = _source(path, text, r.key) or entry.rel
        return Lookup(r, entry.rel, value, where, "file", allowed)
    if pattern == "routing.mode":
        return Lookup(r, entry.rel, _dkd(root).config.Routing().mode,
                      "dkd's default (not set in the file)", "default", allowed)
    if pattern == "routes.by_task_kind.<kind>":
        default = _dig(raw, "routes.default")
        return Lookup(r, entry.rel, default,
                      f"routes.default (no row for this kind in {entry.rel})", "default", allowed)
    return Lookup(r, entry.rel, None, f"not set in {entry.rel}", "default", allowed)


def validate_distributor(root: Path) -> tuple[str, str | None, tuple[str, ...]] | None:
    """`(rel, error or None, warnings)` for the configured distributor.yaml; `None` if absent."""
    entry = distributor_entry(root)
    if not entry.path(root).is_file():
        return None
    try:
        raw = read_raw(entry, root)
    except (ConfigError, ImportError) as exc:
        return entry.rel, str(exc), ()
    error, warnings = dkd_verdict(raw, root)
    return entry.rel, error, warnings
