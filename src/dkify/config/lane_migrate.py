"""`dkify upgrade`: rename pre-3.0 model aliases to the one lane vocabulary (#414).

Before 3.0 the same four capabilities had two sets of names — `.dk/models.yaml`'s
`bulk-mechanical`/`docs-cheap`/`impl-mid`/`impl-premium` for the agent CLIs, and
`.dk/distributor.yaml`'s `flash`/`docs`/`sonnet`/`opus` for dkd — and dkd's provider
blocks lived in the second file. 3.0 has one: lanes (`fast`, `docs`, `mid`, `premium`,
and `judge` for dkd's reviewer), mapped for every backend in `.dk/models.yaml`. The map
from old to new is `dkd/lanes.py`'s `LEGACY_ALIASES`, chosen by capability tier.

WHAT THIS REWRITES, all of it project config and none of it a tasks.md:

  * `.dk/models.yaml` — each pre-3.0 row key renamed to its lane (the line is edited, so
    the row's comments and layout survive); a lane with no `dkd` column gets the provider
    block dkd used for it in distributor.yaml; a lane the file lacks but distributor.yaml
    defined (`judge`) is added.
  * `.dk/distributor.yaml` — every `models:` entry that names a lane moves to that lane's
    `dkd` column; routes, allocator rules and `escalation_chain` are renamed. A provider
    block that differs from one the models file already set by hand is NOT moved: it is
    reported, and dkd reads the models file's.
  * `.dk/config.yaml` — `execution.escalation_chain` (the caller writes the config).
  * `.dk/prices.yaml` — row keys.
  * `.dk/routing.yaml` — candidate, default and reviewer aliases.

TASKS.md IS NEVER REWRITTEN. A row's `[model:sonnet]` keeps working: every reader maps
it to its lane (`dkd/lanes.py`'s `lookup`). Renaming it would edit a file a person wrote,
invalidate its refinement certificate and graph, and gain nothing a reader does not
already do.

COMMENT-PRESERVING. Keys are renamed by editing their own line; values go through the
same writer `dkify config set` uses (`yaml_write.render_yaml`). Idempotent: a migrated
project has no pre-3.0 name left to rename, so a second run reports nothing.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

MODELS_REL = ".dk/models.yaml"
DISTRIBUTOR_REL = ".dk/distributor.yaml"
PRICES_REL = ".dk/prices.yaml"
ROUTING_REL = ".dk/routing.yaml"


def _lanes():
    from dkify.pipeline.retry_policy import lanes

    return lanes()


@dataclass
class LaneMigration:
    """What the migration changed (or, under `apply=False`, would change)."""

    #: One human-readable line per change: `<file>: <what> -> <what>`.
    changes: list[str] = field(default_factory=list)
    #: The files written (or that would be).
    files: list[str] = field(default_factory=list)
    #: Things it could not decide for the project, printed as warnings.
    notes: list[str] = field(default_factory=list)
    #: The caller's config dict was changed (`execution.escalation_chain`).
    config_changed: bool = False


def _rename(name: Any) -> Any:
    """`name`'s lane when it is a pre-3.0 alias; anything else unchanged."""
    L = _lanes()
    return L.canonical(name) if isinstance(name, str) and L.is_legacy(name) else name


def _load(path: Path) -> tuple[str | None, Any]:
    if not path.is_file():
        return None, None
    text = path.read_text(encoding="utf-8")
    try:
        return text, yaml.safe_load(text)
    except yaml.YAMLError:
        return text, None  # unreadable: `dkify doctor` reports it; never rewritten here


def _rename_keys(text: str, parent: str | None, renames: dict[str, str]) -> str:
    """`text` with each `old:` key renamed `new:` by editing its own line.

    `parent` is the top-level key whose children are renamed (`models`), or None for the
    top level itself (`prices.yaml`). Only lines at exactly the children's indentation
    are touched, so a nested key or a value spelled the same is never renamed."""
    if not renames:
        return text
    lines = text.splitlines(keepends=True)
    start, indent = 0, ""
    if parent is not None:
        head = next((i for i, line in enumerate(lines)
                     if re.match(rf"^{re.escape(parent)}\s*:", line)), None)
        if head is None:
            return text
        start = head + 1
        child = next((line for line in lines[start:]
                      if line.strip() and not line.lstrip().startswith("#")), "")
        indent = child[: len(child) - len(child.lstrip())]
        if not indent:
            return text
    for i in range(start, len(lines)):
        line = lines[i]
        if parent is not None and line.strip() and not line.startswith((" ", "\t", "#")):
            break  # the next top-level key: the parent's children have ended
        match = re.match(rf"^{re.escape(indent)}(?P<key>[A-Za-z0-9_.\-]+)(?P<rest>\s*:.*)$",
                         line, re.DOTALL)
        if match and match.group("key") in renames:
            lines[i] = f"{indent}{renames[match.group('key')]}{match.group('rest')}"
    return "".join(lines)


def _write(path: Path, data: dict, original: str) -> None:
    from dkify.config.yaml_write import render_yaml

    path.write_text(render_yaml(data, original), encoding="utf-8")


def migrate_lanes(project_root: Path, config: dict | None = None, *,
                  apply: bool = True) -> LaneMigration:
    """Rename every pre-3.0 model alias in project config to its lane (see module doc).

    `config` is the caller's in-memory `.dk/config.yaml` (upgrade writes it once, with
    everything else it merged); its `execution.escalation_chain` is renamed in place and
    `config_changed` says so. `apply=False` writes nothing — `dkify upgrade --check`."""
    L = _lanes()
    root = Path(project_root)
    out = LaneMigration()

    # --- .dk/config.yaml: execution.escalation_chain ---------------------------------
    execution = (config or {}).get("execution")
    chains = execution.get("escalation_chain") if isinstance(execution, dict) else None
    if isinstance(chains, dict):
        for kind, chain in chains.items():
            if not isinstance(chain, list):
                continue
            renamed = [_rename(a) for a in chain]
            if renamed != chain:
                out.changes.append(f".dk/config.yaml: execution.escalation_chain.{kind}: "
                                   f"{chain} -> {renamed}")
                chains[kind] = renamed
                out.config_changed = True

    # --- read models.yaml and distributor.yaml together: entries move between them ---
    models_path, dist_path = root / MODELS_REL, root / DISTRIBUTOR_REL
    models_text, models_doc = _load(models_path)
    dist_text, dist_doc = _load(dist_path)
    models_rows = (models_doc.get("models") if isinstance(models_doc, dict) else None)
    models_rows = models_rows if isinstance(models_rows, dict) else None
    dist_models = dist_doc.get("models") if isinstance(dist_doc, dict) else None
    dist_models = dist_models if isinstance(dist_models, dict) else {}

    # models.yaml: row keys -> lanes (never onto a lane the file already has).
    key_renames: dict[str, str] = {}
    if models_rows is not None:
        for key in models_rows:
            lane = _rename(key)
            if lane != key:
                if lane in models_rows or lane in key_renames.values():
                    out.notes.append(f"{MODELS_REL}: {key!r} and {lane!r} both map the "
                                     f"{lane!r} lane; kept both, {lane!r} is read. Delete "
                                     f"{key!r}.")
                else:
                    key_renames[key] = lane
    new_rows = None
    if models_rows is not None:
        new_rows = {key_renames.get(k, k): copy.deepcopy(v) for k, v in models_rows.items()}
        for old, new in key_renames.items():
            out.changes.append(f"{MODELS_REL}: {old} -> {new}")

    # distributor.yaml models: every entry naming a lane moves to that lane's `dkd` column.
    moved: set[str] = set()
    if new_rows is not None:
        for name, body in dist_models.items():
            lane = L.canonical(name)
            if lane not in L.LANES or not isinstance(body, dict):
                continue  # a project's own alias (an opt-in provider): stays where it is
            row = new_rows.get(lane)
            shipped = L.DEFAULT_LANES.get(lane, {}).get(L.DKD_COLUMN)
            if row is None:
                new_rows[lane] = {"tier": L.LANE_TIERS[lane], L.DKD_COLUMN: copy.deepcopy(body)}
                out.changes.append(f"{DISTRIBUTOR_REL}: models.{name} -> {MODELS_REL} "
                                   f"{lane} (new lane row, `dkd` column)")
            elif not isinstance(row, dict):
                continue
            elif L.DKD_COLUMN not in row or row[L.DKD_COLUMN] == shipped:
                if row.get(L.DKD_COLUMN) != body:
                    row[L.DKD_COLUMN] = copy.deepcopy(body)
                out.changes.append(f"{DISTRIBUTOR_REL}: models.{name} -> {MODELS_REL} "
                                   f"{lane}.{L.DKD_COLUMN}")
            elif row[L.DKD_COLUMN] != body:
                out.notes.append(
                    f"{DISTRIBUTOR_REL} models.{name} differs from the `{lane}` lane's "
                    f"`{L.DKD_COLUMN}` column you set in {MODELS_REL}; left in place, and dkd "
                    f"reads {MODELS_REL}'s. Keep one of the two.")
                continue
            moved.add(name)

    if new_rows is not None and new_rows != models_rows or key_renames:
        out.files.append(f"{MODELS_REL} (lanes)")
        if apply and models_text is not None:
            text = _rename_keys(models_text, "models", key_renames)
            _write(models_path, {**models_doc, "models": new_rows}, text)

    # distributor.yaml: drop what moved, rename every reference.
    if isinstance(dist_doc, dict):
        new_dist = copy.deepcopy(dist_doc)
        if moved:
            remaining = {k: v for k, v in dist_models.items() if k not in moved}
            if remaining:
                new_dist["models"] = remaining
            else:
                new_dist.pop("models", None)
        keep = set(new_dist.get("models") or {})

        def ref(name: Any) -> Any:
            return name if name in keep else _rename(name)

        routes = new_dist.get("routes")
        if isinstance(routes, dict):
            for key in ("default", "planner"):
                if key in routes:
                    routes[key] = ref(routes[key])
            if isinstance(routes.get("by_task_kind"), dict):
                routes["by_task_kind"] = {k: ref(v) for k, v in routes["by_task_kind"].items()}
        rules = (new_dist.get("allocator") or {}).get("rules") if isinstance(
            new_dist.get("allocator"), dict) else None
        if isinstance(rules, list):
            for rule in rules:
                if isinstance(rule, dict):
                    for key in ("alias", "fallback"):
                        if key in rule:
                            rule[key] = ref(rule[key])
        chain_block = new_dist.get("escalation_chain")
        if isinstance(chain_block, dict):
            for kind, chain in chain_block.items():
                if isinstance(chain, list):
                    chain_block[kind] = [ref(a) for a in chain]
        if new_dist != dist_doc:
            for line in _diff_refs(dist_doc, new_dist):
                out.changes.append(f"{DISTRIBUTOR_REL}: {line}")
            out.files.append(f"{DISTRIBUTOR_REL} (lanes)")
            if apply and dist_text is not None:
                _write(dist_path, new_dist, dist_text)

    # prices.yaml: top-level row keys.
    prices_path = root / PRICES_REL
    prices_text, prices_doc = _load(prices_path)
    if isinstance(prices_doc, dict):
        renames = {k: _rename(k) for k in prices_doc
                   if _rename(k) != k and _rename(k) not in prices_doc}
        if renames:
            for old, new in renames.items():
                out.changes.append(f"{PRICES_REL}: {old} -> {new}")
            out.files.append(f"{PRICES_REL} (lanes)")
            if apply and prices_text is not None:
                prices_path.write_text(_rename_keys(prices_text, None, renames),
                                       encoding="utf-8")

    # routing.yaml: candidate / default / reviewer aliases.
    routing_path = root / ROUTING_REL
    routing_text, routing_doc = _load(routing_path)
    if isinstance(routing_doc, dict):
        new_routing = copy.deepcopy(routing_doc)
        for row in new_routing.get("candidates") or []:
            if isinstance(row, dict) and "alias" in row:
                row["alias"] = _rename(row["alias"])
        if "default_alias" in new_routing:
            new_routing["default_alias"] = _rename(new_routing["default_alias"])
        if isinstance(new_routing.get("defaults"), dict):
            new_routing["defaults"] = {k: _rename(v) for k, v in new_routing["defaults"].items()}
        for block in ("reviewer",):
            if isinstance(new_routing.get(block), dict) and "alias" in new_routing[block]:
                new_routing[block]["alias"] = _rename(new_routing[block]["alias"])
        if isinstance(new_routing.get("promotion"), dict):
            for key in ("baseline", "candidate"):
                if key in new_routing["promotion"]:
                    new_routing["promotion"][key] = _rename(new_routing["promotion"][key])
        if new_routing != routing_doc:
            out.changes.append(f"{ROUTING_REL}: pre-3.0 aliases -> lanes")
            out.files.append(f"{ROUTING_REL} (lanes)")
            if apply and routing_text is not None:
                _write(routing_path, new_routing, routing_text)

    return out


def _diff_refs(old: Any, new: Any, trail: str = "") -> list[str]:
    """`path: old -> new` for every scalar or list that differs (models moves excluded)."""
    if isinstance(old, dict) and isinstance(new, dict):
        lines: list[str] = []
        for key in old:
            if key == "models" and not trail:
                continue
            if key in new:
                lines += _diff_refs(old[key], new[key], f"{trail}.{key}" if trail else str(key))
        return lines
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new) and all(
            isinstance(x, dict) for x in old):
        lines = []
        for i, (a, b) in enumerate(zip(old, new, strict=True)):
            lines += _diff_refs(a, b, f"{trail}[{i}]")
        return lines
    return [f"{trail}: {old} -> {new}"] if old != new else []
