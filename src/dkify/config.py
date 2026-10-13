"""One config, four layers, read with tomllib.

packaged defaults < ~/.dk/config.toml < .dk/config.toml < .dk/config.local.toml

Tables merge key by key; everything else replaces. `load()` also returns where each
value came from, so `dkify config` can show it.
"""

from __future__ import annotations

import json
import re
import shlex
import tomllib
from pathlib import Path

from dkify import paths

DEFAULTS = paths.PACKAGE_SHARE / "config.defaults.toml"
# Tables whose keys are user-defined (not validated against the defaults).
FREE_TABLES = ("tags", "gates.extra", "lanes", "harness", "plugins")
# Keys that take one of a fixed set of values (`agents`: a list of them). A value outside the set is never
# read as one of them: `config set` and `config get` refuse it, `check` and `doctor` name it, and whatever
# reads the key stops (`choice`). Each word is in the key's comment in the defaults (a test holds that).
CHOICES: dict[str, tuple] = {
    "agents": ("claude", "codex", "omp"),
    "stack": ("auto", "python", "uv-workspace", "node", "go", "rust", "none"),
    "attribution": ("none", "dkify"),
    "guards.plan_gate": ("branch", "feature", "off"),
    "gates.preset": ("auto", "python", "uv-workspace", "node", "go", "rust", "none"),
    "nudge.mode": ("off", "suggest", "auto"),
    "nudge.via": ("auto", "claude", "codex", "openrouter"),
    "capture.mode": ("failures", "all", "off"),
    "marketplace.dk_names": ("auto", True, False),
    "build.autoclose": ("ask", "local"),
    "build.pr": ("none", "stage"),
    "build.mode": ("auto", "self", "lane", "swarm"),
    "feedback.share": ("ask", "never"),
}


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
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from None


def _merge(base: dict, over: dict, origin: dict, label: str, prefix: str = "") -> None:
    for key, value in over.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value, origin, label, dotted + ".")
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
        _merge(merged, read_toml(path), origin, label)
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


def wrong(dotted: str, value: object) -> str | None:
    """Why `value` is no value of the enumerated key `dotted`, naming both; None when it is one, or the key
    takes any value. Types count: 1 is not `true`, and `agents` is a list."""
    allowed = CHOICES.get(dotted, ())
    members = value if dotted == "agents" else [value]
    if not allowed or isinstance(members, list) and all(any(m == a and type(m) is type(a) for a in allowed)
                                                         for m in members):
        return None
    return (f"{dotted} = {value!r} is {'not a list' if dotted == 'agents' else 'none'} of: "
            + ", ".join(format_value(a).strip('"') for a in allowed))


def choice(cfg: dict, dotted: str, default: object) -> object:
    """An enumerated key's value (`default` when `cfg` leaves it out). One outside its set is a ConfigError
    that names it: never a fallback to one of them."""
    value = get(cfg, dotted, default)
    if why := wrong(dotted, value):
        raise ConfigError(refusal(cfg, dotted, why))
    return value


def refusal(cfg: dict, dotted: str, why: str) -> str:
    """`why`, then the layer file that sets `dotted` and the command that mends it (when `cfg` is `load`'s)."""
    if (label := getattr(cfg, "origin", {}).get(dotted, "packaged")) == "packaged":
        return why
    flag = {"machine": " --machine", "local": " --local"}.get(label, "")
    good = shlex.quote(format_value(get(read_toml(DEFAULTS), dotted)).strip('"'))
    return (f"{why} (set in the {label} layer, {dict(layer_files(cfg.project)).get(label.split()[0])}"
            f"{': every project on this machine reads it' if label == 'machine' else ''}); fix: "
            f"`dkify config set {dotted} {good}{flag}` or `dkify config unset {dotted}{flag}`")


def wrong_values(project: Path | None, under: str = "") -> list[str]:
    """`refusal` for each enumerated key in effect (only `under` and the keys below it, when given)."""
    cfg = load(project)[0]
    return [refusal(cfg, key, why) for key in CHOICES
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
    text = edit_text(path.read_text() if path.exists() else "", dotted, value)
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
    tomllib.loads(text)  # never write a file we cannot read back
    if value is not None and (why := wrong(dotted, value)):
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
