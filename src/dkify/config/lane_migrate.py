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
#: Every file the migration may rewrite, besides `.dk/config.yaml`.
LANE_FILES = (MODELS_REL, DISTRIBUTOR_REL, PRICES_REL, ROUTING_REL)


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
    #: Exact projected writes, including under apply=False for composed migrations.
    texts: dict[str, str] = field(default_factory=dict)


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


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _section(lines: list[str], parent: str) -> tuple[int, int, int] | None:
    """`(first child line, end, child indent)` of top-level mapping `parent`, or None."""
    head = next((i for i, line in enumerate(lines)
                 if re.match(rf"^{re.escape(parent)}\s*:", line)), None)
    if head is None:
        return None
    end = len(lines)
    for i in range(head + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line.startswith((" ", "\t", "#")):
            end = i
            break
    child = next((line for line in lines[head + 1:end]
                  if line.strip() and not line.lstrip().startswith("#")), None)
    if child is None:
        return None
    return head + 1, end, _indent(child)


def _entry(lines: list[str], start: int, end: int, indent: int, key: str,
           ) -> tuple[int, int, int] | None:
    """`(first line incl. its leading comments, key line, end)` of child `key`."""
    at = next((i for i in range(start, end) if _indent(lines[i]) == indent
               and re.match(rf"^\s*{re.escape(key)}\s*:", lines[i])), None)
    if at is None:
        return None
    stop = at + 1
    last = at
    while stop < end:
        line = lines[stop]
        if line.strip() and _indent(line) <= indent:
            break
        if line.strip():
            last = stop
        stop += 1
    first = at
    while first - 1 >= start and lines[first - 1].strip().startswith("#") \
            and _indent(lines[first - 1]) == indent:
        first -= 1
    return first, at, last + 1


def _transplant(models_text: str, dist_text: str, moves: list[tuple[str, str, str]]) -> str:
    """`models_text` with each `(distributor key, lane, mode)` block moved in AS TEXT —
    its leading, inline and inner comments kept — under the lane's row as `dkd:`.
    `mode` is `add` (the row has no dkd column), `replace` (it has the shipped one) or
    `row` (the lane has no row: a full shipped row is appended with this dkd column)."""
    L = _lanes()
    mlines = models_text.splitlines(keepends=True)
    dlines = dist_text.splitlines(keepends=True)
    dsec = _section(dlines, "models")
    msec = _section(mlines, "models")
    if dsec is None or msec is None:
        raise ValueError("no models section")
    ci = msec[2]
    for key, lane, mode in moves:
        found = _entry(dlines, dsec[0], dsec[1], dsec[2], key)
        if found is None:
            raise ValueError(f"no {key} entry")
        first, at, stop = found
        keyline = dlines[at].rstrip("\n")
        inline = keyline[keyline.index(":") + 1:]
        body = dlines[at + 1:stop]
        base = min((_indent(x) for x in body if x.strip() and not x.lstrip().startswith("#")),
                   default=dsec[2] + 2)
        shift = 2 * ci + ci - base

        def moved(line: str, shift: int = shift) -> str:
            if not line.strip():
                return line
            return " " * max(0, _indent(line) + shift) + line.lstrip(" ")

        lead = [" " * (2 * ci) + x.lstrip(" ") for x in dlines[first:at]]
        block = [*lead, " " * (2 * ci) + f"{L.DKD_COLUMN}:{inline}\n",
                 *[moved(x) for x in body]]
        msec = _section(mlines, "models")
        row = _entry(mlines, msec[0], msec[1], ci, lane) if mode != "row" else None
        if mode == "row":
            shipped = copy.deepcopy(L.DEFAULT_LANES.get(lane) or {"tier": L.LANE_TIERS[lane]})
            shipped.pop(L.DKD_COLUMN, None)
            dumped = yaml.dump({lane: shipped}, default_flow_style=False, sort_keys=False)
            head = [" " * ci + x + "\n" for x in dumped.rstrip("\n").split("\n")]
            last = max((i for i in range(msec[0], msec[1]) if mlines[i].strip()
                        and not mlines[i].lstrip().startswith("#")), default=msec[0] - 1)
            insert = last + 1
            mlines[insert:insert] = [*head, *block]
            continue
        if row is None:
            raise ValueError(f"no {lane} row")
        _, rat, rend = row
        if mode == "replace":
            sub = _entry(mlines, rat + 1, rend, 2 * ci, L.DKD_COLUMN)
            if sub is None:
                raise ValueError("no dkd column to replace")
            sfirst, _, sstop = sub
            del mlines[sfirst:sstop]
            rend -= sstop - sfirst
        mlines[rend:rend] = block
    return "".join(mlines)


def _drop_entries(dist_text: str, keys: set[str]) -> str:
    """`dist_text` without the `models:` entries `keys` (their comments go with them); a
    `models:` left with no entry loses its key line, keeping any commented example."""
    lines = dist_text.splitlines(keepends=True)
    sec = _section(lines, "models")
    if sec is None:
        return dist_text
    for key in keys:
        sec = _section(lines, "models")
        if sec is None:
            break
        found = _entry(lines, sec[0], sec[1], sec[2], key)
        if found is not None:
            del lines[found[0]:found[2]]
    if _section(lines, "models") is None:
        head = next((i for i, line in enumerate(lines) if re.match(r"^models\s*:", line)), None)
        if head is not None:
            del lines[head]
    return "".join(lines)


def migrate_lanes(project_root: Path, config: dict | None = None, *,
                  apply: bool = True, pending: dict[str, bytes] | None = None,
                  hold_distributor: bool = False,
                  prices_rel: str | None = PRICES_REL,
                  skip: set[str] | None = None) -> LaneMigration:
    """Rename every pre-3.0 model alias in project config to its lane (see module doc).

    `config` is the caller's in-memory `.dk/config.yaml` (upgrade writes it once, with
    everything else it merged); its `execution.escalation_chain` is renamed in place and
    `config_changed` says so. `apply=False` writes nothing — `dkify upgrade --check` —
    and reports exactly what `apply=True` would do.

    `pending` is what `dkify upgrade`'s template refresh is about to write (`rel ->
    bytes`), for the seeds it will replace. The migration runs BEFORE that refresh, so a
    distributor.yaml about to be replaced still gives up its provider blocks; and a file
    about to be replaced is migrated from its NEW bytes, written only when the migration
    changes them (a project's own id moved in), otherwise left for the refresh.

    `hold_distributor`: a vendored dkd that predates lanes stays on disk, and it reads
    distributor.yaml's `models:` and prices.yaml by their old names. Both files are then
    left exactly as they are; models.yaml still gains the `dkd` columns (a copy — the old
    dkd never reads that file), so the next upgrade, with dkd refreshed, only strips."""
    # prices_rel selects only the configured, contained price source; None means
    # leave prices alone. skip guards unsafe sources while other files proceed.
    L = _lanes()
    root = Path(project_root)
    out = LaneMigration()
    pending = pending or {}
    skip = skip or set()

    def current(rel: str | None) -> tuple[str | None, Any]:
        if rel is None or rel in skip:
            return None, None
        if rel in pending:
            text = pending[rel].decode("utf-8")
            try:
                return text, yaml.safe_load(text)
            except yaml.YAMLError:
                return text, None
        return _load(root / rel)

    def write(rel: str, text: str) -> None:
        out.texts[rel] = text
        if rel in pending and text.encode("utf-8") == pending[rel]:
            return  # exactly what the refresh writes: leave it to the refresh
        if rel in pending:
            # A seed the refresh was about to replace now carries the project's own values,
            # so it is kept — and from here on it is the project's, never auto-refreshed.
            out.notes.append(f"{rel} now carries your own values moved in from 3.0's "
                             "migration, so it is yours: dkify will not refresh it "
                             "automatically any more (`dkify upgrade` reports newer "
                             "defaults instead).")
        if apply:
            (root / rel).write_text(text, encoding="utf-8")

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
    models_text, models_doc = current(MODELS_REL)
    # The provider blocks to move come from the distributor.yaml ON DISK, even when the
    # refresh is about to replace it: that is the only place they still exist.
    src_text, src_doc = ((None, None) if DISTRIBUTOR_REL in skip else _load(root / DISTRIBUTOR_REL))
    dist_text, dist_doc = current(DISTRIBUTOR_REL)
    models_rows = (models_doc.get("models") if isinstance(models_doc, dict) else None)
    models_rows = models_rows if isinstance(models_rows, dict) else None
    dist_models = src_doc.get("models") if isinstance(src_doc, dict) else None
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
    moves: list[tuple[str, str, str]] = []
    if new_rows is not None:
        for name, body in dist_models.items():
            lane = L.canonical(name)
            if lane not in L.LANES or not isinstance(body, dict):
                continue  # a project's own alias (an opt-in provider): stays where it is
            row = new_rows.get(lane)
            shipped = L.DEFAULT_LANES.get(lane, {}).get(L.DKD_COLUMN)
            if row is None:
                full = copy.deepcopy(L.DEFAULT_LANES.get(lane) or {"tier": L.LANE_TIERS[lane]})
                full[L.DKD_COLUMN] = copy.deepcopy(body)
                new_rows[lane] = full
                moves.append((name, lane, "row"))
                out.changes.append(f"{DISTRIBUTOR_REL}: models.{name} -> {MODELS_REL} "
                                   f"{lane} (new lane row, `dkd` column)")
            elif not isinstance(row, dict):
                continue
            elif L.DKD_COLUMN not in row or row[L.DKD_COLUMN] == shipped:
                if row.get(L.DKD_COLUMN) != body:
                    moves.append((name, lane, "replace" if L.DKD_COLUMN in row else "add"))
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

    if new_rows is not None and (new_rows != models_rows or key_renames):
        out.files.append(f"{MODELS_REL} (lanes)")
        if models_text is not None:
            text = _rename_keys(models_text, "models", key_renames)
            wanted = {**models_doc, "models": new_rows}
            try:
                moved_text = _transplant(text, src_text or "", moves) if moves else text
                ok = yaml.safe_load(moved_text) == wanted
            except (ValueError, yaml.YAMLError):
                ok = False
            if ok:
                write(MODELS_REL, moved_text)
            else:
                from dkify.config.yaml_write import render_yaml

                write(MODELS_REL, render_yaml(wanted, text))

    # distributor.yaml: drop what moved, rename every reference.
    if isinstance(dist_doc, dict) and not hold_distributor:
        new_dist = copy.deepcopy(dist_doc)
        own = dist_doc.get("models") if isinstance(dist_doc.get("models"), dict) else {}
        gone = {k for k in own if k in moved}
        if gone:
            remaining = {k: v for k, v in own.items() if k not in gone}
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
            if dist_text is not None:
                from dkify.config.yaml_write import render_yaml

                dropped = _drop_entries(dist_text, gone) if gone else dist_text
                try:
                    base = dropped if yaml.safe_load(dropped) is not None else dist_text
                except yaml.YAMLError:
                    base = dist_text
                write(DISTRIBUTOR_REL, render_yaml(new_dist, base))

    # prices.yaml: top-level row keys.
    prices_text, prices_doc = current(prices_rel)
    if isinstance(prices_doc, dict) and not hold_distributor:
        renames = {k: _rename(k) for k in prices_doc
                   if _rename(k) != k and _rename(k) not in prices_doc}
        if renames:
            for old, new in renames.items():
                out.changes.append(f"{prices_rel}: {old} -> {new}")
            out.files.append(f"{prices_rel} (lanes)")
            if prices_text is not None:
                write(prices_rel, _rename_keys(prices_text, None, renames))

    # routing.yaml: candidate / default / reviewer aliases.
    routing_text, routing_doc = current(ROUTING_REL)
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
            if routing_text is not None:
                from dkify.config.yaml_write import render_yaml

                write(ROUTING_REL, render_yaml(new_routing, routing_text))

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
