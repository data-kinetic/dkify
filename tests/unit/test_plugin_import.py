"""Importer contract. All packages and trusted catalogues here are inert fixtures."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from dkify.plugin_import import import_package, main


def _binding(system="plane") -> dict:
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "additionalProperties": False,
        "required": ["name"],
    }
    tool = {
        "name": "find",
        "verb": f"{system}-find",
        "inputSchema": schema,
        "outputSchema": schema,
        "effect": "read",
    }
    return {"destination": f"https://{system}.example/mcp", "identity": system, "tools": [tool]}


def _vendor(root: Path, kind="codex", **extra) -> Path:
    path = root / f".{kind}-plugin" / "plugin.json"
    path.parent.mkdir(parents=True)
    manifest = {"name": "catalogue", "version": "2.0.0"}
    if kind == "codex":
        manifest["mcpServers"] = "./.mcp.json"
    path.write_text(json.dumps(manifest | extra))
    (root / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"plane": {"url": _binding()["destination"]}}})
    )
    return path


def _native(root: Path) -> dict:
    binding = _binding()
    skill = root / "skills/find/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\ndescription: Find a project\n---\nBrowse the directory.\n")
    tool = binding["tools"][0]
    tool.update(
        inputs="plugins/plane.v1.schema.json#/$defs/In",
        outputs="plugins/plane.v1.schema.json#/$defs/Out",
    )
    verb = {
        "id": tool["verb"],
        "inputs": tool["inputs"],
        "outputs": tool["outputs"],
        "effect": "read",
        "classification": "internal",
    }
    ext = {
        "system": "Plane",
        "network": {"allow_hosts": ["plane.example"]},
        "transport": {"kind": "http"},
        "verbs": [verb],
    }
    doc = {
        "schema": "dk.plugin.v1",
        "name": "plane",
        "version": "1.0.0",
        "description": "Reviewed native connector",
        "requires": {"dkify": ">=3.22,<4"},
        "extensions": {"dk": ext},
    }
    (root / "plugin.yaml").write_text(json.dumps(doc))
    return {"plane": binding}


def test_native_uses_real_validator_and_pins_schema_references(tmp_path):
    bindings = _native(tmp_path)
    report = import_package(tmp_path, bindings)
    assert report["ok"], report
    assert report["candidates"]["plane"]["lock"]["transport"] == "http"
    changed = deepcopy(bindings)
    changed["plane"]["tools"][0]["inputs"] = "elsewhere.json"
    assert not import_package(tmp_path, changed)["ok"]
    (tmp_path / "skills/find/SKILL.md").write_text("invalid skill")
    assert not import_package(tmp_path, bindings)["ok"]


@pytest.mark.parametrize("kind", ["codex", "claude"])
def test_deterministic_review_and_lock_changes(tmp_path, kind):
    _vendor(tmp_path, kind)
    bindings = {"plane": _binding()}
    report = import_package(tmp_path, bindings)
    assert report["ok"], report
    old = report["candidates"]["plane"]
    assert old["manifest"]["schema"] == "dk.plugin.v1"
    assert old["lock"]["source"]["format"] == kind
    again = import_package(tmp_path, bindings, report)["candidates"]["plane"]
    assert again["changes"] == {}
    assert again["lock_digest"] == old["lock_digest"]
    (tmp_path / "guide.md").write_text("Inert instructions")
    changed = import_package(tmp_path, bindings, report)["candidates"]["plane"]
    assert set(changed["changes"]) == {"source"}
    assert changed["lock_digest"] != old["lock_digest"]
    bindings["plane"]["tools"][0]["effect"] = "write"
    changed = import_package(tmp_path, bindings, report)["candidates"]["plane"]
    assert changed["changes"]["permissions"] == {
        "before": {"plane-find": "read"},
        "after": {"plane-find": "write"},
    }
    assert "schema_digest" in changed["changes"]


def test_multiple_systems_split_or_reject_together(tmp_path):
    servers = {s: {"url": _binding(s)["destination"]} for s in ("plane", "issues")}
    _vendor(tmp_path, mcpServers=servers)
    rejected = import_package(tmp_path, {"plane": _binding()})
    assert rejected["candidates"] == {} and not rejected["ok"]
    approved = {k: _binding(k) for k in servers}
    report = import_package(tmp_path, approved)
    assert set(report["candidates"]) == {"plane", "issues"}
    assert report["candidates"]["issues"]["lock"]["system"] == "issues"
    servers.pop("issues")
    (tmp_path / ".codex-plugin/plugin.json").write_text(
        json.dumps({"name": "catalogue", "mcpServers": servers})
    )
    assert import_package(tmp_path, approved, report)["removed"] == ["issues"]


@pytest.mark.parametrize(
    "extra,reason",
    [
        ({"hooks": {}}, "unsupported executable feature"),
        ({"agents": "agents/"}, "unsupported executable feature"),
        ({"commands": []}, "unsupported executable feature"),
        ({"skills": "/root"}, "unsafe skills path"),
        ({"mcpServers": "../mcp.json"}, "unsafe MCP path"),
        ({"mcpServers": "/mcp.json"}, "unsafe MCP path"),
        ({"mcpServers": {"plane": {"url": "${SERVER}"}}}, "unresolved binding"),
        ({"mcpServers": {"plane": {"url": "https://other.example"}}}, "unapproved destination"),
        ({"mcpServers": {"plane": {"command": "never-run"}}}, "unsupported launcher or transport"),
        ({"mcpServers": {"plane": {"headers": {}}}}, "unsupported MCP authority"),
        ({"apps": ".app.json"}, "app requires explicit binding"),
        ({"future": {}}, "unsupported vendor feature"),
    ],
)
def test_unsupported_features_reported_without_partial_activation(tmp_path, extra, reason):
    _vendor(tmp_path, "claude", **extra)
    report = import_package(tmp_path, {"plane": _binding()})
    assert report["rejections"] == [reason] and not report["candidates"]


def test_ambiguous_key_credential_or_manifest_never_echoed(tmp_path):
    path = _vendor(tmp_path)
    bindings = {"plane": _binding()}
    path.write_text('{"name":"one","name":"two"}')
    assert import_package(tmp_path, bindings)["rejections"] == ["duplicate key"]
    sentinel = "ghp_" + "Z" * 30
    path.write_text(json.dumps({"name": "plane", "description": sentinel}))
    report = import_package(tmp_path, bindings)
    assert report["rejections"] == ["embedded credential"]
    assert sentinel not in json.dumps(report)
    path.write_text("{}")
    (tmp_path / "plugin.yaml").write_text("{}")
    assert import_package(tmp_path, bindings)["rejections"] == ["missing or ambiguous manifest"]


@pytest.mark.parametrize("kind", ["symlink", "oversized", "hooks", "app", "alias", "duplicate"])
def test_unsafe_package(tmp_path, kind):
    if kind in {"alias", "duplicate"}:
        _native(tmp_path)
        config = "x: &x [*x]" if kind == "alias" else "name: one\nname: two"
        (tmp_path / "plugin.yaml").write_text(config)
    else:
        _vendor(tmp_path)
        if kind == "symlink":
            (tmp_path / "skills").symlink_to(tmp_path.parent)
        elif kind == "oversized":
            (tmp_path / "notes").write_text("x" * 524289)
        elif kind == "hooks":
            (tmp_path / "hooks").mkdir()
        else:
            (tmp_path / ".app.json").write_text("{}")
    assert not import_package(tmp_path, {"plane": _binding()})["ok"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("effect", "unknown"),
        ("verb", "unrelated-read"),
        ("inputSchema", {"type": "object"}),
        ("name", ""),
        ("command", "forbidden"),
    ],
)
def test_unknown_authority_or_incomplete_tool_fails_closed(tmp_path, field, value):
    _vendor(tmp_path)
    binding = _binding()
    binding["tools"][0][field] = value
    assert not import_package(tmp_path, {"plane": binding})["ok"]


def test_cli_emits_json_without_installing(tmp_path, monkeypatch, capsys):
    root = tmp_path / "package"
    _vendor(root)
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"plane": _binding()}))
    before = sorted(tmp_path.rglob("*"))
    monkeypatch.setattr(sys, "argv", ["plugin_import", str(root), str(catalogue)])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert sorted(tmp_path.rglob("*")) == before


def test_inert_binary_asset_changes_source_digest(tmp_path):
    _vendor(tmp_path)
    icon = tmp_path / "app.png"
    icon.write_bytes(b"\x89PNG")
    bindings = {"plane": _binding()}
    first = import_package(tmp_path, bindings)
    assert first["ok"]
    icon.write_bytes(b"\x89PNG\x00")
    second = import_package(tmp_path, bindings, first)
    assert set(second["candidates"]["plane"]["changes"]) == {"source"}


@pytest.mark.parametrize(
    "child",
    [
        {"type": "object", "properties": {}, "additionalProperties": True},
        {"type": "string", "$ref": "https://untrusted.example/"},
        {"type": "array", "items": {"type": "unknown"}},
        {"type": "integer", "enum": []},
    ],
)
def test_nested_unknown_authority_rejected_during_review(tmp_path, child):
    _vendor(tmp_path)
    binding = _binding()
    binding["tools"][0]["inputSchema"]["properties"]["name"] = child
    assert not import_package(tmp_path, {"plane": binding})["ok"]
