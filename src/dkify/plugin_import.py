"""Offline import for review. Never install, invoke or grant a package authority.

    python -m dkify.plugin_import ROOT BINDINGS.json [--previous REPORT.json]

Bindings are trusted catalogue data keyed by system slug. Each specifies an exact
HTTPS destination, server identity and tools (name, verb, effect, inputSchema,
outputSchema). For native schema references, supply the corresponding inputs and
outputs references alongside their reviewed resolved schemas. Skills are inert.
A caller must approve each resulting lock digest independently of this report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from dkify import validate

_MANIFESTS = {
    "plugin.yaml": "native",
    ".codex-plugin/plugin.json": "codex",
    ".claude-plugin/plugin.json": "claude",
}
_MAX_FILE = 512 * 1024
_MAX_TOTAL = 4 * 1024 * 1024


class _Reject(ValueError):
    pass


def _require(ok: object, reason: str) -> None:
    if not ok:
        raise _Reject(reason)


def _digest(obj: object) -> str:
    data = json.dumps(
        obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )
    return hashlib.sha256(data.encode()).hexdigest()


def _pairs(items: list) -> dict:
    doc = dict(items)
    _require(len(items) == len(doc), "duplicate key")
    return doc


def _json(text: str) -> dict:
    doc = json.loads(text, object_pairs_hook=_pairs)
    _require(isinstance(doc, dict), "expected object")
    _require(not validate.secret_findings(doc, ""), "embedded credential")
    _require("${" not in json.dumps(doc) and "{{" not in json.dumps(doc), "unresolved binding")
    return doc


def _snapshot(root: Path) -> tuple[dict[str, str], str]:
    hashes: dict[str, str] = {}
    files: dict[str, str] = {}
    seen: set[str] = set()
    remaining = _MAX_TOTAL

    def visit(directory: Path) -> None:
        nonlocal remaining
        with os.scandir(directory) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(root)
                key = rel.as_posix().casefold()
                _require(key not in seen, "ambiguous path")
                seen.add(key)
                _require(len(seen) <= 512 and len(rel.parts) <= 12, "package too large")
                _require(
                    not entry.is_symlink() and not validate.relative_path_problem(key),
                    "unsafe path",
                )
                _require(
                    rel.parts[0].casefold() not in {"commands", "agents", "hooks", "hooks.json"},
                    "unsupported executable feature",
                )
                _require(key != ".app.json", "app requires explicit binding")
                if entry.is_dir():
                    visit(path)
                    continue
                _require(entry.is_file() and entry.stat().st_nlink == 1, "unsafe file")
                with path.open("rb") as handle:
                    data = handle.read(min(remaining, _MAX_FILE) + 1)
                remaining -= len(data)
                _require(remaining >= 0 and len(data) <= _MAX_FILE, "package too large")
                hashes[rel.as_posix()] = hashlib.sha256(data).hexdigest()
                # Inert icon assets participate in the lock even for non-UTF8 images.
                image = path.suffix.lower() in {".jpg", ".jpeg", ".png", ".gif", ".webp"}
                text = data.decode(errors="replace" if image else "strict")
                _require(not validate.is_secret(text), "embedded credential")
                if not image:
                    files[rel.as_posix()] = text

    _require(not root.is_symlink(), "unsafe root")
    visit(root)
    return files, _digest(hashes)


def _native(root: Path, files: dict[str, str]) -> dict:
    import yaml  # type: ignore[import-untyped]

    class Loader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False) -> dict:
            return _pairs(self.construct_pairs(node, deep=deep))

    try:
        for path, data in files.items():
            if path.endswith((".yaml", ".yml", "SKILL.md")):
                header = data.split("\n---", 1)[0] if path.endswith("SKILL.md") else data
                for token in yaml.scan(header):
                    _require(
                        not isinstance(token, yaml.tokens.AliasToken), "unsupported YAML alias"
                    )
        doc = yaml.load(files["plugin.yaml"], Loader=Loader)
    except yaml.YAMLError:
        raise _Reject("invalid native manifest") from None
    _require(not validate.name_problem(doc["name"]), "invalid plugin name")
    _require(
        "steps" not in doc and set(doc["extensions"]) == {"dk"}, "unsupported native extension"
    )
    _require(not doc["requires"].get("mcp_servers"), "unsupported native MCP dependency")
    _require(
        "${" not in files["plugin.yaml"] and "{{" not in files["plugin.yaml"], "unresolved binding"
    )
    entry, problems = validate.load_plugin(root, name=doc["name"])
    _require(entry and not problems, "invalid native plugin")
    return _json(json.dumps(doc, allow_nan=False))


def _vendor(doc: dict, kind: str, files: dict[str, str]) -> dict:
    _require("apps" not in doc, "app requires explicit binding")
    _require(
        not {"commands", "agents", "hooks", "scripts"} & doc.keys(),
        "unsupported executable feature",
    )
    metadata = {
        "name",
        "version",
        "description",
        "author",
        "license",
        "homepage",
        "repository",
        "keywords",
        "skills",
        "interface",
        "mcpServers",
    }
    _require(doc.keys() <= metadata, "unsupported vendor feature")
    if "skills" in doc:
        _require(not validate.relative_path_problem(doc["skills"]), "unsafe skills path")
    servers = doc.get("mcpServers", ".mcp.json" if kind == "claude" else None)
    if isinstance(servers, str):
        _require(not validate.relative_path_problem(servers), "unsafe MCP path")
        servers = _json(files[PurePosixPath(servers).as_posix()])
    if isinstance(servers, dict) and "mcpServers" in servers:
        _require(set(servers) == {"mcpServers"}, "unsupported MCP configuration")
        servers = servers["mcpServers"]
    if not isinstance(servers, dict) or not servers:
        raise _Reject("missing MCP server")
    for server in servers.values():
        _require(
            "command" not in server and server.get("type", "http") == "http",
            "unsupported launcher or transport",
        )
        _require(server.keys() <= {"url", "type"}, "unsupported MCP authority")
    return servers


def _review_schema(schema: dict, depth: int = 0) -> None:
    """The subset enforced by the standalone adapter. No external resolution."""
    from dkify.stepkind import TYPES

    kind = schema["type"]
    _require(depth <= 12 and kind in TYPES, "unsupported schema type or depth")
    allowed = {"type", "enum", "title", "description"}
    if kind == "object":
        allowed |= {"properties", "additionalProperties", "required"}
        props = schema["properties"]
        required = schema.get("required", [])
        _require(
            isinstance(props, dict)
            and schema["additionalProperties"] is False
            and isinstance(required, list)
            and set(required) <= props.keys(),
            "expected closed object schema",
        )
        for name, child in props.items():
            _require(
                not re.search(
                    r"(?i)(?:password|secret|authorization|credential|token|api[-_]?key|private[-_]?key)",
                    name,
                ),
                "credential field",
            )
            _review_schema(child, depth + 1)
    if kind == "array":
        allowed.add("items")
        _review_schema(schema["items"], depth + 1)
    if "enum" in schema:
        _require(isinstance(schema["enum"], list) and schema["enum"], "invalid schema enum")
    _require(schema.keys() <= allowed, "unsupported schema keyword")


def _tools(system: str, binding: dict) -> list[dict]:
    _require(binding.keys() == {"destination", "identity", "tools"}, "invalid binding")
    _require(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", binding["identity"]), "invalid server identity")
    _require(
        re.fullmatch(r"https://[a-z0-9.-]+(?:/[A-Za-z0-9._~/-]*)?", binding["destination"])
        and ".." not in binding["destination"],
        "invalid destination",
    )
    tools = binding["tools"]
    _require(isinstance(tools, list) and 0 < len(tools) <= 128, "missing or excessive tools")
    names, verbs = set(), set()
    for tool in tools:
        name, verb = tool["name"], tool["verb"]
        _require(
            tool.keys()
            <= {"name", "verb", "effect", "inputSchema", "outputSchema", "inputs", "outputs"},
            "unknown tool metadata",
        )
        _require(
            re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name)
            and name.casefold() not in names
            and not validate.name_problem(verb)
            and verb.startswith(system + "-")
            and verb not in verbs,
            "ambiguous tool",
        )
        names.add(name.casefold())
        verbs.add(verb)
        _require(tool["effect"] in {"read", "write"}, "unclassified effect")
        for field in ("inputSchema", "outputSchema"):
            schema = tool[field]
            _require(schema["type"] == "object", "expected object schema")
            _review_schema(schema)
    return sorted(tools, key=lambda x: x["name"])


def _candidate(
    system: str, binding: dict, source: dict, native: dict | None, previous: dict
) -> dict:
    _require(not validate.name_problem(system), "invalid system name")
    tools = _tools(system, binding)
    host = urlsplit(binding["destination"]).hostname
    verbs = [
        {
            "id": t["verb"],
            "effect": t["effect"],
            "inputs": t.get("inputs", t["inputSchema"]),
            "outputs": t.get("outputs", t["outputSchema"]),
            "classification": "internal",
        }
        for t in tools
    ]
    if native is not None:
        ext = native["extensions"]["dk"]
        _require(
            set(ext) == {"system", "verbs", "transport", "network"}
            and ext["system"].casefold() == system
            and ext["transport"] == {"kind": "http"}
            and ext["network"] == {"allow_hosts": [host]},
            "native authority mismatch",
        )
        declared = {v["id"]: v for v in ext["verbs"]}
        _require(len(declared) == len(ext["verbs"]) == len(verbs), "ambiguous native verbs")
        for spec in verbs:
            existing = declared[spec["id"]]
            _require(
                existing.keys() <= spec.keys() | {"idempotency"}
                and all(existing[k] == spec[k] for k in spec),
                "native contract mismatch",
            )
        manifest = native
    else:
        manifest = {
            "schema": "dk.plugin.v1",
            "name": system,
            "version": source["version"],
            "description": f"Reviewed remote verbs for {system}",
            "requires": {"dkify": ">=3.22,<4"},
            "role": "connector",
            "extensions": {
                "dk": {
                    "system": system,
                    "transport": {"kind": "mcp"},
                    "network": {"allow_hosts": [host]},
                    "verbs": verbs,
                }
            },
        }
    lock = {
        "source": source,
        "system": system,
        "transport": "http" if native else "mcp",
        "identity": binding["identity"],
        "destination": binding["destination"],
        "schema_digest": _digest(tools),
        "tools": tools,
    }
    old = previous.get(system, {}).get("lock", {})
    changes = {
        field: {"before": old.get(field), "after": value}
        for field, value in lock.items()
        if field != "tools" and old.get(field) != value
    }
    old_effects = {t["verb"]: t["effect"] for t in old.get("tools", [])}
    new_effects = {t["verb"]: t["effect"] for t in tools}
    if new_effects != old_effects:
        changes["permissions"] = {"before": old_effects, "after": new_effects}
    return {"manifest": manifest, "lock": lock, "lock_digest": _digest(lock), "changes": changes}


def import_package(root: Path, bindings: dict, previous: dict | None = None) -> dict:
    """Return all candidates for a package, or none. Rejections never echo input."""
    try:
        files, package_digest = _snapshot(root)
        matches = _MANIFESTS.keys() & files.keys()
        _require(len(matches) == 1, "missing or ambiguous manifest")
        path = matches.pop()
        kind = _MANIFESTS[path]
        native = _native(root, files) if kind == "native" else None
        doc = native or _json(files[path])
        version = doc.get("version", "0.0.0")
        _require(
            not validate.name_problem(doc["name"]) and validate.SEMVER.fullmatch(version),
            "invalid name or version",
        )
        source = {"format": kind, "name": doc["name"], "version": version, "digest": package_digest}
        servers = {doc["name"]: None} if native else _vendor(doc, kind, files)
        # Detach the proposed lock from mutable catalogue and prior-report objects.
        bindings = _json(json.dumps(bindings, allow_nan=False))
        prior = _json(json.dumps((previous or {}).get("candidates", {}), allow_nan=False))
        candidates = {}
        for slug, server in sorted(servers.items()):
            _require(slug in bindings, "unknown system")
            binding = bindings[slug]
            _require(
                server is None or server["url"] == binding["destination"], "unapproved destination"
            )
            candidates[slug] = _candidate(slug, binding, source, native, prior)
        return {
            "ok": True,
            "candidates": candidates,
            "removed": sorted(prior.keys() - candidates.keys()),
            "rejections": [],
        }
    except _Reject as exc:
        reason = str(exc)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, IndexError):
        reason = "invalid package or binding"
    return {"ok": False, "candidates": {}, "rejections": [reason]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("bindings", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    try:
        bindings = _json(args.bindings.read_text(encoding="utf-8"))
        previous = _json(args.previous.read_text(encoding="utf-8")) if args.previous else None
    except (OSError, ValueError, RecursionError):
        parser.error("invalid bindings or previous report")
    report = import_package(args.root, bindings, previous)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
