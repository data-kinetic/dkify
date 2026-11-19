"""One config, four layers, read with tomllib.

packaged defaults < ~/.dk/config.toml < .dk/config.toml < .dk/config.local.toml

Tables merge key by key; everything else replaces. `load()` also returns where each
value came from, so `dkify config` can show it.
"""

from __future__ import annotations

import functools
import json
import re
import shlex
import tomllib
from pathlib import Path

from dkify import paths

DEFAULTS = paths.PACKAGE_SHARE / "config.defaults.toml"
# Tables whose keys are user-defined (not validated against the defaults).
FREE_TABLES = ("tags", "gates.extra", "lanes", "harness", "plugins", "routines.tiers")
# Keys that take one of a fixed set of values (`agents`: a list of them). A value outside the set is never
# read as one of them: `config set` and `config get` refuse it, `check` and `doctor` name it, and whatever
# reads the key stops (`choice`). Each word is in the key's comment in the defaults (a test holds that).
CHOICES: dict[str, tuple] = {
    "agents": ("claude", "codex", "agy", "omp"),
    "stack": ("auto", "python", "uv-workspace", "node", "go", "rust", "none"),
    "attribution": ("none", "dkify"),
    "guards.plan_gate": ("branch", "feature", "off"),
    "gates.preset": ("auto", "python", "uv-workspace", "node", "go", "rust", "none"),
    "nudge.mode": ("off", "suggest", "auto"),
    "nudge.via": ("auto", "claude", "codex", "openrouter"),
    "nudge.allowed_via": ("claude", "codex", "openrouter", "dkos"),
    "capture.mode": ("failures", "all", "off"),
    "verify.undeclared": ("new", "leave", "commit"),
    "marketplace.dk_names": ("auto", True, False),
    "build.autoclose": ("ask", "local"),
    "build.pr": ("none", "stage"),
    "build.mode": ("auto", "self", "lane", "swarm"),
    "build.codex_sandbox": ("workspace-write", "danger-full-access"),
    "feedback.share": ("ask", "never"),
}
# Every other key of the defaults takes a value of its default's type (`types`) and gets the same refusals; what
# reads one calls `refuse` first. true is no number, "false" is not false, and a whole number is no fraction:
# only seconds, megabytes and days (`_s`, `_mb`, `_days`) take one. A key that takes more than one type says so here.
LISTED = ("agents", "nudge.allowed_via")  # enumerated keys that take a list of their values
TYPES: dict[str, tuple] = {"execution.worktree_setup": (str, list)}
_KIND = {bool: "true or false", int: "a whole number", float: "a number", str: "a string", list: "a list of strings",
         dict: "a table"}


class ConfigError(Exception):
    pass


class Layered(dict):
    """`load`'s merged config, with its `origin` and `project`: a refusal names the file and the fix."""


_MISSING = object()
OPS_DIR = Path(".dk") / "runs" / "ops"  # written by dkify-ops (DK-OS); core only reads it (#580)


def ops_dir(project: Path) -> Path:
    """`.dk/runs/ops/` of the connection `project` belongs to: a git worktree's is its main checkout's."""
    return paths.connection_root(project) / OPS_DIR


def layer_files(project: Path | None) -> list[tuple[str, Path]]:
    files = [("packaged", DEFAULTS), ("machine", paths.dk_home() / "config.toml")]
    if project is not None:
        files += [("server", ops_dir(project) / "config.toml"), ("project", project / ".dk" / "config.toml"),
                  ("local", project / ".dk" / "config.local.toml")]
    return files


def locked_keys(project: Path | None) -> list[str]:
    """Dotted keys DK-OS locks (`.dk/runs/ops/locks.json`: a list, or {"keys": [...]}); [] when absent."""
    if project is None:
        return []
    try:
        doc = json.loads((ops_dir(project) / "locks.json").read_text())
    except (OSError, ValueError):
        return []
    keys = doc.get("keys", []) if isinstance(doc, dict) else doc
    return [k for k in keys if isinstance(k, str)] if isinstance(keys, list) else []


def _set(cfg: dict, dotted: str, value: object) -> None:
    *parents, leaf = dotted.split(".")
    for part in parents:
        if not isinstance(cfg.get(part), dict):
            cfg[part] = {}
        cfg = cfg[part]
    cfg[leaf] = value


def rejected_overrides(project: Path | None) -> list[tuple[str, str, object, object]]:
    """(key, layer, its value, the locked server value) for each project/local setting a lock overrode."""
    keys = locked_keys(project)
    if not keys:
        return []
    server = read_toml(ops_dir(project) / "config.toml")
    out = []
    for label, path in layer_files(project):
        if label in ("project", "local"):
            data = read_toml(path)
            for key in keys:
                mine, theirs = get(data, key, _MISSING), get(server, key, _MISSING)
                if mine is not _MISSING and theirs is not _MISSING and mine != theirs:
                    out.append((key, label, mine, theirs))
    return out


def read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:  # no TOML (file:line:col), not UTF-8, or not ours to read
        at = re.search(r"^(.*) \(at line (\d+), column (\d+)\)$", str(exc))  # tomllib before 3.14 has no lineno/colno
        where = f":{at[2]}:{at[3]}: {at[1]}" if at else f": {getattr(exc, 'strerror', None) or exc}"
        raise ConfigError(f"{path}{where}") from None


def _merge(base: dict, over: dict, origin: dict, label: str, prefix: str = "", path: Path | None = None) -> None:
    for key, value in over.items():
        dotted = f"{prefix}{key}"
        if key in base and isinstance(value, dict) != isinstance(base[key], dict):  # never echoed: it may be a secret
            raise ConfigError(f"{dotted} is {'a value, not a table' if isinstance(value, dict) else 'a table: it takes keys, not a value'}"
                              f" (set in the {label} layer, {path})")
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value, origin, label, dotted + ".", path)
        else:
            base[key] = json.loads(json.dumps(value, default=str)) if isinstance(value, (dict, list)) else value
            for stale in [k for k in origin if k == dotted or k.startswith(dotted + ".")]:
                del origin[stale]
            _record(value, origin, label, dotted)


def _record(value: object, origin: dict, label: str, dotted: str) -> None:
    if isinstance(value, dict):
        for key, sub in value.items():
            _record(sub, origin, label, f"{dotted}.{key}")
    else:
        origin[dotted] = label


def load(project: Path | None) -> tuple[dict, dict[str, str]]:
    """Merged config and {dotted.key: layer}."""
    merged: dict = {}
    origin: dict[str, str] = {}
    for label, path in layer_files(project):
        _merge(merged, read_toml(path), origin, label, path=path)
    if keys := locked_keys(project):  # a DK-OS lock wins over project and local, whatever they say
        server = read_toml(ops_dir(project) / "config.toml")
        for key in keys:
            if (value := get(server, key, _MISSING)) is not _MISSING:
                _set(merged, key, value)
                origin[key] = "server (locked)"
    merged = Layered(merged)
    merged.origin, merged.project = origin, project
    return merged, origin


def get(cfg: dict, dotted: str, default: object = None) -> object:
    node: object = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _leaves(node: dict, prefix: str = ""):
    for key, value in node.items():
        yield prefix + key, value
        if isinstance(value, dict):
            yield from _leaves(value, f"{prefix}{key}.")


@functools.cache
def types() -> dict[str, tuple]:
    """{key: the types its value may have}: TYPES, else read off the packaged defaults: every table, and every
    key that is neither enumerated (CHOICES) nor user-defined (FREE_TABLES)."""
    return {key: TYPES.get(key) or ((float,) if type(value) is int and key.endswith(("_s", "_mb", "_days")) else (type(value),))
            for key, value in _leaves(read_toml(DEFAULTS)) if key not in CHOICES
            and (type(value) is dict or not any(key == t or key.startswith(t + ".") for t in FREE_TABLES))}


def _fits(value: object, kind: type) -> bool:
    if kind is list:
        return type(value) is list and all(type(v) is str for v in value)
    if kind is float:  # a whole number is a number; `inf` and `nan` (TOML has both) are none
        return type(value) in (int, float) and abs(value) < float("inf")
    return type(value) is kind


def wrong(dotted: str, value: object) -> str | None:
    """Why `value` is no value of the key `dotted`, naming both; None when it is one, or the key takes any
    value (a user-defined one). Types count: 1 is not `true`, and `agents` is a list."""
    if dotted not in CHOICES:
        kinds = types().get(dotted, ())
        if not kinds or any(_fits(value, kind) for kind in kinds):
            return None
        shown = "…" if dotted == "marketplace.sources" else repr(value)  # may be a pasted credential (gitsrc)
        return f"{dotted} = {shown} is not {' or '.join(_KIND[kind] for kind in kinds)}"
    allowed = CHOICES.get(dotted, ())
    listed = dotted in LISTED
    members = value if listed else [value]
    if not allowed or isinstance(members, list) and all(any(m == a and type(m) is type(a) for a in allowed)
                                                         for m in members):
        return None
    return (f"{dotted} = {value!r} is {'not a list' if listed else 'none'} of: "
            + ", ".join(format_value(a).strip('"') for a in allowed))


def choice(cfg: dict, dotted: str, default: object) -> object:
    """An enumerated or typed key's value (`default` when `cfg` leaves it out). One outside its set, or of
    another type, is a ConfigError that names it: never a fallback to one of them."""
    value = get(cfg, dotted, default)
    if why := wrong(dotted, value):
        raise ConfigError(refusal(cfg, dotted, why))
    return value


def refuse(cfg: dict, *under: str) -> None:
    """ConfigError naming each typed key at or below `under` that `cfg` sets to a value of another type: what
    reads those keys calls this first, and stops instead of guessing."""
    if bad := [refusal(cfg, key, why) for key in types() if any(key == u or key.startswith(u + ".") for u in under)
               and (value := get(cfg, key, _MISSING)) is not _MISSING and (why := wrong(key, value))]:
        raise ConfigError("; ".join(bad))


def refusal(cfg: dict, dotted: str, why: str) -> str:
    """`why`, then the layer file that sets `dotted` and the command that mends it (when `cfg` is `load`'s)."""
    if (label := getattr(cfg, "origin", {}).get(dotted, "packaged")) == "packaged":
        return why
    flag, good = {"machine": " --machine", "local": " --local"}.get(label, ""), shlex.quote(format_value(get(read_toml(DEFAULTS), dotted)).strip('"'))
    return (f"{why} (set in the {label} layer, {dict(layer_files(cfg.project)).get(label.split()[0])}{': every project on this machine reads it' if label == 'machine' else ''}); "
            f"fix: `dkify config set {dotted} {good}{flag}` or `dkify config unset {dotted}{flag}`")


def wrong_values(project: Path | None, under: str = "") -> list[str]:
    """`refusal` for each enumerated or typed key in effect (only `under` and the keys below it, when given)."""
    cfg = load(project)[0]
    return [refusal(cfg, key, why) for key in (*CHOICES, *types())
            if (not under or key == under or key.startswith(under + ".")) and (why := wrong(key, get(cfg, key)))]


def unknown_keys(project: Path | None) -> list[str]:
    """Keys set in a user layer that the packaged defaults do not define."""
    _, known = load(None)
    known_keys = set(known) | {k.rsplit(".", 1)[0] for k in known}
    found = []
    for label, path in layer_files(project)[1:]:
        flat: dict[str, str] = {}
        _record(read_toml(path), flat, label, "")
        for key in flat:
            key = key.lstrip(".")
            if key in known_keys or any(key == t or key.startswith(t + ".") for t in FREE_TABLES):
                continue
            found.append(f"{key} ({path})")
    return found


# --- explain: the comment above a key in the packaged defaults is its documentation.

def explanations() -> dict[str, str]:
    docs: dict[str, str] = {}
    table = ""
    pending: list[str] = []
    for raw in DEFAULTS.read_text().splitlines():
        line = raw.strip()
        if line.startswith("#"):
            pending.append(line.lstrip("# ").rstrip())
            continue
        header = re.fullmatch(r"\[([A-Za-z0-9_.-]+)\]", line)
        if header:
            table = header.group(1)
            if pending:
                docs[table] = " ".join(pending)
            pending = []
            continue
        assignment = re.match(r"([A-Za-z0-9_-]+)\s*=", line)
        if assignment and pending:
            docs[f"{table}.{assignment.group(1)}" if table else assignment.group(1)] = " ".join(pending)
        pending = []
    return docs


def explain(key: str) -> tuple[str, list[tuple[str, str]]]:
    """The documentation for a key, or — when the key is a table with no comment above it — that table's keys and
    theirs, so `dkify config explain gates` answers instead of refusing. Seventeen of the packaged tables carry no
    table comment; the keys' comments are the documentation that does exist (feedback 96cec6feb1a18b8e)."""
    docs = explanations()
    if key in docs:
        return docs[key], []
    children = [(name, text) for name, text in sorted(docs.items()) if name.startswith(f"{key}.")]
    return "", children


# --- set/unset: targeted line edits, so comments and layout in the user's file survive.

def format_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(format_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {format_value(v)}" for k, v in value.items()) + " }"
    raise ConfigError(f"cannot write a {type(value).__name__} to TOML")


def parse_value(raw: str) -> object:
    """A CLI value: TOML syntax if it parses (true, 4, ["a"]), else a plain string."""
    try:
        return tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return raw


def set_value(path: Path, dotted: str, value: object | None) -> None:
    """Write (or with value=None remove) one key in a TOML file, editing only its line."""
    try:
        text = edit_text(path.read_text() if path.exists() else "", dotted, value)
    except (ConfigError, OSError, ValueError):
        read_toml(path)  # when the file as it is cannot be read, say that with its own line; an edit that mends it is written
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def edit_text(text: str, dotted: str, value: object | None) -> str:
    """`set_value` without the write, so a Transaction can own it."""
    table, _, key = dotted.rpartition(".")
    lines = text.splitlines()
    start, end = _section(lines, table)
    key_re = re.compile(rf"^\s*{re.escape(key)}\s*=")
    if start is None:
        if value is None:
            return text
        new = [f"{key} = {format_value(value)}"]
        if table:
            lines += (["", f"[{table}]"] if lines else [f"[{table}]"]) + new
        else:
            first_table = next((i for i, l in enumerate(lines) if l.lstrip().startswith("[")), len(lines))
            lines[first_table:first_table] = new
    else:
        hit = next((i for i in range(start, end) if key_re.match(lines[i])), None)
        if value is None:
            if hit is not None:
                del lines[hit]
        elif hit is not None:
            lines[hit] = f"{key} = {format_value(value)}"
        else:
            insert = end
            while insert > start and not lines[insert - 1].strip():
                insert -= 1
            lines.insert(insert, f"{key} = {format_value(value)}")
    text = "\n".join(lines).rstrip("\n") + "\n"
    try:
        tomllib.loads(text)  # never write a file we cannot read back
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{dotted}: {exc}; nothing was written") from None
    above = [] if value is None else [dotted.rsplit(".", n)[0] for n in range(1, dotted.count(".") + 1)]
    if above := [k for k in above if k in CHOICES or types().get(k, (dict,)) != (dict,)]:  # `[agents]` beside `agents = […]`
        raise ConfigError(f"{above[0]} takes a value, not keys; nothing was written")
    for key, part in () if value is None else _leaves({dotted: value}):  # an inline table: each key in it too
        if why := wrong(key, part):
            raise ConfigError(f"{why}; nothing was written")
    return text


def _section(lines: list[str], table: str) -> tuple[int | None, int]:
    """(first line of the table's body, end) — top level is lines before any header."""
    if not table:
        end = next((i for i, l in enumerate(lines) if l.lstrip().startswith("[")), len(lines))
        return 0, end
    for i, line in enumerate(lines):
        if line.strip() == f"[{table}]":
            end = next((j for j in range(i + 1, len(lines)) if lines[j].lstrip().startswith("[")), len(lines))
            return i + 1, end
    return None, len(lines)


def review(project: Path | None, previous: dict | None = None) -> dict:
    """Read-only layered review. Rows retain effective values; shadowed entries retain their layer."""
    import hashlib

    cfg, origins = load(project)
    defaults = {key for key, value in _leaves(read_toml(DEFAULTS))}
    rejected = sorted({key for key, *_ in rejected_overrides(project)})
    def origin_for(key):
        return next((label for parent, label in origins.items() if "locked" in label and
                     (key == parent or key.startswith(parent + "."))), origins.get(key, "packaged"))
    values, settings = {}, []
    invalid = {key for key, value in _leaves(cfg) if wrong(key, value)}
    for key, value in _leaves(cfg):
        if isinstance(value, dict) and (value or key in defaults):
            continue
        raw = json.dumps(value, sort_keys=True, default=str)
        # User-defined values and free-form strings may contain credentials even under innocent keys.
        secret = key not in defaults or any(word in key.lower() for word in ("secret", "token", "password", "credential"))
        secret = secret or isinstance(value, (str, list)) and (key not in CHOICES or bool(wrong(key, value)))
        shown = json.dumps("[redacted]") if secret else raw
        origin = origin_for(key)
        values[key] = {"json": shown, "digest": hashlib.sha256(raw.encode()).hexdigest(), "origin": origin,
                       "known": key in defaults or any(key.startswith(t + ".") for t in FREE_TABLES), "redacted": secret}
        old = (previous or {}).get(key, values[key])
        classification = "locked" if "locked" in origin else "unknown-review" if not values[key]["known"] else "unchanged"
        if not values[key]["known"] and old.get("known"):
            classification = "deprecated-review"
        if classification == "unchanged" and (old["digest"] != values[key]["digest"] or previous is not None and key not in previous):
            classification = "inherited-change" if origin == "packaged" else "deprecated-review"
        settings.append({"key": key, "layer": origin.split()[0], "classification": classification,
                         "old_effective_json": old["json"], "new_effective_json": shown,
                         "explicit_change": False, "redacted": secret or old["redacted"]})
    effective = {row["key"]: row for row in settings}
    layer_settings = []
    for layer, path in layer_files(project)[1:]:
        for key, value in _leaves(read_toml(path)):
            if why := wrong(key, value):
                invalid.add(key)
            if isinstance(value, dict) and (value or key in defaults):
                continue
            if key in effective:
                if key not in origins and "locked" not in origin_for(key):  # Empty unknown table.
                    effective[key]["layer"] = values[key]["origin"] = layer
                row = dict(effective[key], layer=layer)
            else:  # A whole-table lock can remove an explicit child from the effective configuration.
                known = key in defaults or any(key == t or key.startswith(t + ".") for t in FREE_TABLES)
                row = {"key": key, "layer": layer, "classification": "locked" if known else "unknown-review",
                       "old_effective_json": (previous or {}).get(key, {}).get("json", "null"),
                       "new_effective_json": "null", "explicit_change": False, "redacted": True}
            # Never display the hidden value: even an invalid enumerated value may contain a credential.
            row["redacted"] |= isinstance(value, (str, list)) and (key not in CHOICES or bool(why))
            layer_settings.append(row)
    for key in sorted((previous or {}).keys() - values.keys()):
        old = previous[key]
        settings.append({"key": key, "layer": old["origin"].split()[0], "classification": "deprecated-review",
                         "old_effective_json": old["json"], "new_effective_json": "null",
                         "explicit_change": False, "redacted": old["redacted"]})
    return {"values": values, "settings": sorted(settings, key=lambda row: row["key"]), "layer_settings": layer_settings,
            "choices": {key: list(value) for key, value in CHOICES.items()}, "rejected": rejected,
            "invalid": sorted(invalid)}
