"""`dk.plugin.v1`: the manifest at a plugin entry's path (`plugin.yaml`). It evolves
`dk.pack.v1` (FR-005): `requires.dkify` replaces the pack's top-level `dkify:`, commands
name a `verb` and an explicit `body`, and a plugin seeds only `*.example.yaml` config.

As with the index, the constants below are the one statement of the shape, enforced here
with named messages and projected by `dkify.schemas.plugin_schema()`.

Secret values (FR-007). `requires.env` holds NAMES only. Every string in the manifest, and
in each config example, is scanned with the credential patterns the ledger's `redact()`
uses (`dkify.ledger.store.redact`): a string `redact` would change is a hit. A hit names
the file and the key, never the value. [NOLOG] [VERSN]
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import yaml

from dkify.app_harness.validate import NAME
from dkify.marketplace.index import (
    SEMVER,
    InvalidDocument,
    Problem,
    is_secret,
    name_problem,
    relative_path_problem,
    specifier_problem,
    unknown_keys,
)

SCHEMA = "dk.plugin.v1"
MANIFEST = "plugin.yaml"

#: An environment variable NAME. Anything with `=` or lowercase is value-shaped (FR-007).
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$(?!\n)")
CONFIG_SUFFIX = ".example.yaml"
#: A config example path: its file name is `<something>.example.yaml`. The schema carries
#: this pattern too, so the two agree on `x.example.yaml/` and `.example.yaml`.
CONFIG_PATH = re.compile(r"(^|/)[^/]+\.example\.yaml$(?!\n)")
#: An MCP server name as agents key it (`google_workspace`, `github.enterprise`): looser than
#: a slug, because the name must match the agent's own config key.
MCP_SERVER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$(?!\n)")
#: A mapping key safe to show in a finding's key path (config examples have no key grammar).
_SHOWN_KEY = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$(?!\n)")

TOP_KEYS = frozenset({"schema", "name", "version", "description", "requires", "commands",
                      "config", "runtime"})
REQUIRED = frozenset({"schema", "name", "version", "description", "requires", "commands"})
REQUIRES_KEYS = frozenset({"dkify", "env", "mcp_servers"})
REQUIRES_REQUIRED = frozenset({"dkify"})
COMMAND_KEYS = frozenset({"verb", "description", "body"})
RUNTIME_KEYS = frozenset({"path", "entry"})
#: A console-script name, as `[project.scripts]` would declare it.
ENTRY_POINT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$(?!\n)")


@dataclass(frozen=True)
class PluginRequires:
    dkify: str
    env: tuple[str, ...] = ()
    mcp_servers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Command:
    verb: str
    description: str
    body: str


@dataclass(frozen=True)
class Runtime:
    path: str
    entry: str


@dataclass(frozen=True)
class Plugin:
    name: str
    version: str
    description: str
    requires: PluginRequires
    commands: tuple[Command, ...]
    config: tuple[str, ...] = ()
    runtime: Runtime | None = None

    def command_id(self, verb: str) -> str:
        """`<name>-<verb>`: dashed, never dotted (FR-030)."""
        return f"{self.name}-{verb}"

    @property
    def command_ids(self) -> tuple[str, ...]:
        return tuple(self.command_id(c.verb) for c in self.commands)

    @staticmethod
    def seeded_name(example: str) -> str:
        """`config/hubspot.example.yaml` seeds `.dk/plugins/<name>/hubspot.yaml` (data-model §4)."""
        base = PurePosixPath(example).name
        return base[: -len(CONFIG_SUFFIX)] + ".yaml"

    def to_dict(self) -> dict[str, Any]:
        requires: dict[str, Any] = {"dkify": self.requires.dkify}
        if self.requires.env:
            requires["env"] = list(self.requires.env)
        if self.requires.mcp_servers:
            requires["mcp_servers"] = list(self.requires.mcp_servers)
        out: dict[str, Any] = {
            "schema": SCHEMA, "name": self.name, "version": self.version,
            "description": self.description, "requires": requires,
            "commands": [{"verb": c.verb, "description": c.description, "body": c.body}
                         for c in self.commands],
        }
        if self.config:
            out["config"] = list(self.config)
        if self.runtime is not None:
            out["runtime"] = {"path": self.runtime.path, "entry": self.runtime.entry}
        return out


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _check_requires(req: object, file: str) -> list[Problem]:
    if not isinstance(req, dict):
        return [Problem(file, "requires", "must be a mapping with dkify")]
    out = unknown_keys(req, REQUIRES_KEYS, "requires", file)
    if "dkify" not in req:
        out.append(Problem(file, "requires.dkify", "is required"))
    elif why := specifier_problem(req["dkify"]):
        out.append(Problem(file, "requires.dkify", why))
    if "env" in req:
        if not _string_list(req["env"]):
            out.append(Problem(file, "requires.env", "must be a list of environment variable names"))
        else:
            for i, name in enumerate(req["env"]):
                if not ENV_NAME.match(name):
                    # The item may be a value pasted where a name belongs; never echo it.
                    out.append(Problem(file, f"requires.env[{i}]",
                                       "must be a NAME like HUBSPOT_SERVICE_KEY, never a value (FR-007)"))
    if "mcp_servers" in req:
        if not _string_list(req["mcp_servers"]):
            out.append(Problem(file, "requires.mcp_servers", "must be a list of server names"))
        else:
            for i, name in enumerate(req["mcp_servers"]):
                if not MCP_SERVER.match(name):
                    out.append(Problem(file, f"requires.mcp_servers[{i}]",
                                       "must be a server name: letters, digits, '_', '.', '-'"))
    return out


def _check_commands(commands: object, file: str) -> list[Problem]:
    if not isinstance(commands, list) or not commands:
        return [Problem(file, "commands", "must be a non-empty list")]
    out: list[Problem] = []
    seen: set[str] = set()
    for i, cmd in enumerate(commands):
        at = f"commands[{i}]"
        if not isinstance(cmd, dict):
            out.append(Problem(file, at, "must be a mapping"))
            continue
        out += unknown_keys(cmd, COMMAND_KEYS, at, file)
        out += [Problem(file, f"{at}.{k}", "is required") for k in sorted(COMMAND_KEYS - set(cmd))]
        verb = cmd.get("verb")
        if "verb" in cmd:
            if not (isinstance(verb, str) and NAME.match(verb)):
                out.append(Problem(file, f"{at}.verb", "must be a lowercase slug"))
            elif verb in seen:
                out.append(Problem(file, f"{at}.verb", f"duplicate verb {verb}"))
            else:
                seen.add(verb)
        if "description" in cmd and not _text(cmd["description"]):
            out.append(Problem(file, f"{at}.description", "must be a non-empty string"))
        if "body" in cmd:
            if why := relative_path_problem(cmd["body"]):
                out.append(Problem(file, f"{at}.body", why))
            elif not cmd["body"].endswith(".md"):
                out.append(Problem(file, f"{at}.body", "must be a .md file inside the entry"))
    return out


def _check_config(config: object, file: str) -> list[Problem]:
    if not _string_list(config):
        return [Problem(file, "config", "must be a list of paths")]
    out: list[Problem] = []
    seeded: set[str] = set()
    for i, path in enumerate(config):
        if why := relative_path_problem(path):
            out.append(Problem(file, f"config[{i}]", why))
        elif not CONFIG_PATH.search(path):
            out.append(Problem(file, f"config[{i}]", f"must name a *{CONFIG_SUFFIX} file"))
        elif (target := Plugin.seeded_name(path)) in seeded:
            out.append(Problem(file, f"config[{i}]", f"seeds {target} twice"))
        else:
            seeded.add(target)
    return out


def _check_runtime(runtime: object, file: str) -> list[Problem]:
    if not isinstance(runtime, dict):
        return [Problem(file, "runtime", "must be a mapping with path and entry")]
    out = unknown_keys(runtime, RUNTIME_KEYS, "runtime", file)
    out += [Problem(file, f"runtime.{k}", "is required") for k in sorted(RUNTIME_KEYS - set(runtime))]
    if "path" in runtime and (why := relative_path_problem(runtime["path"])):
        out.append(Problem(file, "runtime.path", why))
    if "entry" in runtime and not (isinstance(runtime["entry"], str) and ENTRY_POINT.match(runtime["entry"])):
        out.append(Problem(file, "runtime.entry", "must be a console-script name"))
    return out


def check_document(doc: object, file: str = MANIFEST) -> list[Problem]:
    """Every shape problem with a parsed `plugin.yaml`; empty when it is valid.

    The secret-value scan is separate (`secret_findings`), so validate can report it under
    its own code (MK010).
    """
    if not isinstance(doc, dict):
        return [Problem(file, "", "must be a mapping")]
    # `dkify:` is dk.pack.v1's top-level range; name where it went rather than "unknown".
    # Positions count every key in the document, so `<key #i>` is stable whether or not a
    # `dkify:` key sits before it; `dkify` itself is named, since it is a known key.
    out = [p for p in unknown_keys(doc, TOP_KEYS | {"dkify"}, "", file)]
    if "dkify" in doc:
        out.append(Problem(file, "dkify", "moved to requires.dkify in dk.plugin.v1"))
    out += [Problem(file, k, "is required") for k in sorted(REQUIRED - set(doc))]
    if "schema" in doc and doc["schema"] != SCHEMA:
        out.append(Problem(file, "schema", f"must be {SCHEMA}"))
    if "name" in doc and (why := name_problem(doc["name"])):
        out.append(Problem(file, "name", why))
    if "version" in doc and not (isinstance(doc["version"], str) and SEMVER.match(doc["version"])):
        out.append(Problem(file, "version", "must be semver MAJOR.MINOR.PATCH[-pre]"))
    if "description" in doc and not _text(doc["description"]):
        out.append(Problem(file, "description", "must be a non-empty string"))
    if "requires" in doc:
        out += _check_requires(doc["requires"], file)
    if "commands" in doc:
        out += _check_commands(doc["commands"], file)
    if "config" in doc:
        out += _check_config(doc["config"], file)
    if "runtime" in doc:
        out += _check_runtime(doc["runtime"], file)
    return out


def parse(doc: object, file: str = MANIFEST) -> Plugin:
    """A validated plugin manifest, or `InvalidDocument` listing every problem."""
    problems = check_document(doc, file)
    if problems:
        raise InvalidDocument(problems)
    assert isinstance(doc, dict)
    req = doc["requires"]
    runtime = doc.get("runtime")
    return Plugin(
        name=doc["name"], version=doc["version"], description=doc["description"],
        requires=PluginRequires(dkify=req["dkify"], env=tuple(req.get("env") or ()),
                                mcp_servers=tuple(req.get("mcp_servers") or ())),
        commands=tuple(Command(c["verb"], c["description"], c["body"]) for c in doc["commands"]),
        config=tuple(doc.get("config") or ()),
        runtime=Runtime(runtime["path"], runtime["entry"]) if runtime is not None else None,
    )


def loads(text: str, file: str = MANIFEST) -> Plugin:
    """Parse `plugin.yaml` text. YAML errors are reported as problems, not tracebacks."""
    return parse(_load_yaml(text, file), file)


def _load_yaml(text: str, file: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        raise InvalidDocument([Problem(file, "", "is not valid YAML")]) from None


# ---------- secret values (FR-007) ----------

def _is_secret(value: str) -> bool:
    return is_secret(value)


def _label(key: object, i: int) -> str:
    """How a mapping key appears in a key path: itself when it is plain and not
    credential-shaped, else its position. A secret used as a key must not leak through the
    path of its own finding, or of every finding beneath it. [NOLOG]"""
    if isinstance(key, str) and _SHOWN_KEY.match(key) and not _is_secret(key):
        return key
    return f"<key #{i}>"


def _walk(value: object, key: str):
    if isinstance(value, dict):
        for i, (k, v) in enumerate(value.items()):
            label = _label(k, i)
            child = f"{key}.{label}" if key else label
            if isinstance(k, str):
                yield child, k
            yield from _walk(v, child)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, f"{key}[{i}]")
    elif isinstance(value, str):
        yield key, value


def secret_findings(doc: object, file: str) -> list[Problem]:
    """A problem for every string (key or value) in `doc` that looks like a credential.

    The problem names the file and the key path and never carries the matched text.
    """
    return [Problem(file, key or "(document)", "holds a value shaped like a secret; "
                                                "declare its NAME in requires.env instead (FR-007)")
            for key, value in _walk(doc, "") if _is_secret(value)]


def scan_config_example(text: str, file: str) -> list[Problem]:
    """Secret findings in a `*.example.yaml` config example. It must parse as YAML."""
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return [Problem(file, "", "is not valid YAML")]
    return secret_findings(doc, file)
