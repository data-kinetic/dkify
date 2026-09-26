"""Retire generated surfaces for unsupported project agent targets. [NOLOG]

Only exact old target paths and known released bytes are eligible. A manifest
hash is provenance for its own path; a release hash is the fallback when the
manifest is missing. Local edits and links remain the project's work.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from dkify.scaffold import manifest as mf
from dkify.scaffold.retired_hashes import RETIRED_CONTEXT_BLOCK_HASHES, RETIRED_HASHES

RETIRED = frozenset({"cursor", "gemini", "opencode", "qwen"})
COMMAND_PREFIXES = tuple(f".{name}/commands/" for name in sorted(RETIRED))
EXACT = frozenset({
    ".cursor/rules/dk.mdc", ".cursor/mcp.json", ".gemini/settings.json",
    ".qwen/settings.json", "opencode.json",
})
CONTEXTS = ("GEMINI.md", "QWEN.md")
CO_OWNED_JSON = frozenset({
    ".cursor/mcp.json", ".gemini/settings.json", ".qwen/settings.json", "opencode.json",
})
_BLOCK = re.compile(r"<!--\s*dk:generated:begin\b.*?-->.*?<!--\s*dk:generated:end\s*-->\n?", re.S)
_MCP = {"command": "dkify", "args": ["mcp", "serve"]}
_OPENCODE_MCP = {"type": "local", "command": ["dkify", "mcp", "serve"], "enabled": True}
_OPENCODE_INSTRUCTIONS = (
    "AGENTS.md", ".dk/memory/principles.md", ".dk/memory/tags.md",
    ".dk/memory/attribution.md",
)


def _without_contribution(rel: str, data: bytes) -> bytes | None:
    """Remove exact dkify JSON entries while retaining adjacent project keys."""
    if rel not in CO_OWNED_JSON:
        return None
    try:
        document = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict):
        return None
    if rel == "opencode.json":
        servers = document.get("mcp")
        expected = _OPENCODE_MCP
    else:
        servers = document.get("mcpServers")
        expected = _MCP
    changed = False
    if isinstance(servers, dict) and servers.get("dkify") == expected:
        del servers["dkify"]
        changed = True
        if not servers:
            del document["mcp" if rel == "opencode.json" else "mcpServers"]
    if rel == "opencode.json" and isinstance(document.get("instructions"), list):
        before = document["instructions"]
        after = [item for item in before if item not in _OPENCODE_INSTRUCTIONS]
        if after != before:
            changed = True
            if after:
                document["instructions"] = after
            else:
                del document["instructions"]
    if not changed:
        return None
    if not document or (rel == "opencode.json" and document == {
        "$schema": "https://opencode.ai/config.json"
    }):
        return b""
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode()


def _retired_path(rel: str) -> bool:
    path = Path(rel)
    if path.is_absolute() or any(part in {".", ".."} for part in path.parts):
        return False
    if rel in EXACT:
        return True
    # All four retired command surfaces were flat files. Their exact released
    # names form the allow-list; an extra manifest row is not an expansion of it.
    return rel in RETIRED_HASHES and any(
        rel.startswith(prefix) and "/" not in rel[len(prefix):]
        and bool(rel[len(prefix):]) for prefix in COMMAND_PREFIXES
    )


def _has_link_component(root: Path, rel: str) -> bool:
    path = root
    for part in Path(rel).parts:
        path /= part
        if path.is_symlink():
            return True
    return False


def retire(project_root: Path, manifest: mf.Manifest, *, dry: bool) -> tuple[list[str], list[str]]:
    """Return (would/remove paths, kept local paths); mutate only outside CHECK."""
    removed: list[str] = []
    kept: list[str] = []
    candidates = set(RETIRED_HASHES) | {rel for rel in manifest.entries if _retired_path(rel)}
    for rel in sorted(candidates):
        if not _retired_path(rel):
            continue
        path = project_root / rel
        entry = manifest.entries.get(rel)
        if _has_link_component(project_root, rel):
            kept.append(rel)
            continue
        digest = mf.sha256_file(path)
        if digest is None:
            if not dry:
                manifest.entries.pop(rel, None)
            continue
        trusted = digest in RETIRED_HASHES.get(rel, ()) or (
            rel not in CO_OWNED_JSON and entry is not None and entry.sha256 == digest
            and (entry.agent in RETIRED or entry.source.startswith(tuple(f"{a}:" for a in RETIRED)))
        )
        if not trusted:
            revised = _without_contribution(rel, path.read_bytes())
            if revised is not None:
                removed.append(rel)
                if revised:
                    kept.append(rel)  # the file remains with its project-owned keys
                if not dry:
                    if revised:
                        path.write_bytes(revised)
                    else:
                        path.unlink()
                    manifest.entries.pop(rel, None)
                continue
            kept.append(rel)
            if not dry:
                manifest.entries.pop(rel, None)
            continue
        removed.append(rel)
        if not dry:
            path.unlink()
            manifest.entries.pop(rel, None)
            parent = path.parent
            if parent != project_root and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()

    for rel in CONTEXTS:
        path = project_root / rel
        if _has_link_component(project_root, rel):
            kept.append(rel)
            continue
        if not path.is_file():
            if not dry:
                manifest.entries.pop(rel, None)
            continue
        try:
            original = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            kept.append(rel)
            continue
        blocks = list(_BLOCK.finditer(original))
        if len(blocks) != 1:
            kept.append(rel)
            continue
        block = blocks[0]
        digest = mf.sha256_bytes(block.group(0).encode("utf-8"))
        if digest not in RETIRED_CONTEXT_BLOCK_HASHES[rel]:
            kept.append(rel)
            if not dry:
                manifest.entries.pop(rel, None)
            continue
        revised = original[:block.start()] + original[block.end():]
        removed.append(rel)
        if not dry:
            if revised.strip():
                path.write_bytes(revised.encode("utf-8"))
            else:
                path.unlink()
            manifest.entries.pop(rel, None)
    return removed, kept
