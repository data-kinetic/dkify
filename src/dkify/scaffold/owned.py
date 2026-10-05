"""Contributions for co-owned scaffold files. No live writes while planning. [NOLOG]"""
from __future__ import annotations

import json
import tempfile
import tomllib
from pathlib import Path

import yaml

from dkify.scaffold.refresh import Artifact, MergeRefused


def preview_writer(rel, writer, current):
    """Adapt an existing path writer without letting CHECK touch the project."""
    with tempfile.TemporaryDirectory(prefix='dkify-contribution-') as directory:
        root = Path(directory)
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if current is not None:
            path.write_bytes(current)
        writer(root)
        return path.read_bytes() if path.exists() else current or b''


def rule_artifact(rel, writer, **options):
    """`options` reach the writer as keywords; the recorded source stays the writer's name."""
    merge = lambda current: preview_writer(rel, lambda root: writer(root, **options), current)
    return Artifact(rel, 'merge', lambda: merge(None), f'dkify.scaffold.init:{writer.__name__}', merge=merge)


def env_artifact(root, config, extra_packs=()):
    from dkify.jev import ENV_EXAMPLE_SECTION, JEV_ENV_VAR, jev_settings
    from dkify.packs import ENV_EXAMPLE_HEADER, pack_dir

    manifests = {}
    for slug in config.get('packs') or []:
        path = pack_dir(root, slug) / 'pack.yaml'
        if path.is_file():
            data = yaml.safe_load(path.read_text())
            if isinstance(data, dict):
                manifests[slug] = data
    manifests.update({p['slug']: p for p in extra_packs})
    groups = [(f"{slug} pack", (p.get('requires') or {}).get('env') or []) for slug, p in sorted(manifests.items())]

    def merge(current):
        if current is not None and not groups and jev_settings(config)["mode"] == "off":
            # With no contributions to add, preserve project bytes even when
            # this file is not UTF-8 text.
            return current
        try:
            text = current.decode() if current is not None else ENV_EXAMPLE_HEADER
        except UnicodeDecodeError as exc:
            raise MergeRefused(".env.example is not UTF-8 text") from exc
        variables = {line.split('=', 1)[0].strip() for line in text.splitlines() if '=' in line and not line.lstrip().startswith('#')}
        for title, names in groups:
            missing = [name for name in names if name not in variables]
            if missing:
                text += ('\n' if text.endswith('\n') else '\n\n') + f'# {title}\n' + ''.join(f'{name}=\n' for name in missing)
                variables.update(missing)
        if jev_settings(config)["mode"] != "off" and JEV_ENV_VAR not in variables:
            text += ("" if text.endswith("\n") else "\n") + ENV_EXAMPLE_SECTION
        return text.encode()
    return Artifact('.env.example', 'merge', lambda: merge(None), 'dkify.scaffold.owned:environment', merge=merge)


def mcp_artifact(root, agent, *, config=None, extra_packs=()):
    from dkify.agents import INTEGRATIONS
    from dkify.mcp import CORE_MCP_SERVERS
    adapter = INTEGRATIONS[agent]()
    rel = adapter.mcp_config_path(root).relative_to(root).as_posix()
    from dkify.config import read_config
    from dkify.packs import _pack_mcp_servers, pack_dir

    config = read_config(root) if config is None else config
    manifests = {}
    for slug in config.get("packs") or []:
        path = pack_dir(root, slug) / "pack.yaml"
        if path.is_file():
            data = yaml.safe_load(path.read_text())
            if isinstance(data, dict):
                manifests[slug] = data
    manifests.update({p["slug"]: p for p in extra_packs})
    servers = dict(CORE_MCP_SERVERS)
    for slug, manifest in manifests.items():
        servers.update(_pack_mcp_servers(manifest, pack_dir(root, slug)))

    def render_servers(scratch):
        # Existing adapters retain transport shaping. Rebase only project paths while
        # rendering in scratch, then restore Goose's intentionally absolute commands.
        rebased = json.loads(json.dumps(servers).replace(str(root), str(scratch)))
        adapter.scaffold_mcp(scratch, rebased)
        path = scratch / rel
        path.write_text(path.read_text().replace(str(scratch), str(root)))

    contribution = preview_writer(rel, render_servers, None)
    key = {'claude': 'mcpServers', 'codex': 'mcp_servers', 'goose': 'extensions'}[agent]
    parse = {'claude': json.loads, 'codex': tomllib.loads, 'goose': yaml.safe_load}[agent]
    target = parse(contribution.decode())[key]

    def merge(current):
        if current is None:
            return contribution
        try:
            text = current.decode()
            data = parse(text)
        except (ValueError, yaml.YAMLError) as exc:
            raise MergeRefused("invalid MCP document") from exc
        if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
            raise MergeRefused("invalid MCP mapping")
        existing = data.get(key, {})
        if any(existing[name] != value for name, value in target.items() if name in existing):
            raise MergeRefused('existing MCP server has custom settings')
        missing = {name: value for name, value in target.items() if name not in existing}
        if not missing:
            return current
        if agent == 'codex':
            # TOML allows a new qualified table without reserializing user comments.
            import tomli_w
            addition = tomli_w.dumps({key: missing}).encode()
            candidate = current + (b'\n' if current.endswith(b'\n') else b'\n\n') + addition
            try:
                tomllib.loads(candidate.decode())
            except ValueError as exc:
                raise MergeRefused('MCP inline table cannot be extended additively') from exc
            return candidate
        data.setdefault(key, {}).update(missing)
        if agent == 'goose':
            from dkify.config.yaml_write import render_yaml
            return render_yaml(data, original=text).encode()
        return (json.dumps(data, indent=2) + '\n').encode()
    return Artifact(rel, 'merge', lambda: contribution, f'dkify.mcp:{agent}', agent=agent, merge=merge)
