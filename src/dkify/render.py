"""Render the resolved shared sources into each agent's native surface.

One canonical body per command (`share/commands/<name>.md`) becomes:
    claude  .claude/skills/<name>/SKILL.md   + .claude/agents/dk-*.md
    codex   .agents/skills/<name>/SKILL.md   + .codex/agents/dk-*.toml
    omp     reads .claude/skills and .agents/skills itself; gets .omp/agents/dk-*.md

The override is exact because it is resolved HERE (paths.resolve), not by agent
precedence: Claude lets a user skill beat a project one, Codex shows both copies of a
same-named skill, OMP silently takes the first. So exactly one copy is written per agent.

Agent-specific passages in a body are fenced:
    <!-- only:claude,omp -->  …  <!-- /only -->
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from dkify import paths

AGENTS = ("claude", "codex", "omp")
WORKER_LANES = ("fast", "mid", "premium")
_ONLY = re.compile(r"<!-- only:([a-z,]+) -->\n?(.*?)<!-- /only -->\n?", re.S)


@dataclass(frozen=True)
class Source:
    name: str
    layer: str
    path: Path
    meta: dict
    body: str

    @property
    def label(self) -> str:
        return f"{self.layer}:{self.path.parent.name}/{self.path.name}"


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    import yaml  # lazy: only rendering needs it

    meta = yaml.safe_load(text[4:end]) or {}
    if not isinstance(meta, dict):
        raise ValueError("frontmatter is not a mapping")
    return meta, text[end + 5 :]


def load_sources(subdir: str, project: Path | None) -> list[Source]:
    found = []
    for filename, (layer, path) in paths.list_shared(subdir, project, ".md").items():
        meta, body = split_frontmatter(path.read_text())
        name = meta.get("name") or filename[:-3]
        found.append(Source(name, layer, path, meta, body))
    return sorted(found, key=lambda s: s.name)


def for_agent(body: str, agent: str) -> str:
    return _ONLY.sub(lambda m: m.group(2) if agent in m.group(1).split(",") else "", body)


def _frontmatter(fields: dict) -> str:
    lines = ["---"]
    for key, value in fields.items():
        if value is None:
            continue
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def skill(src: Source, agent: str) -> str:
    fields = {"name": src.name, "description": src.meta.get("description", "")}
    if agent in ("claude", "omp") and src.meta.get("argument-hint"):
        fields["argument-hint"] = src.meta["argument-hint"]
    return _frontmatter(fields) + for_agent(src.body, agent).lstrip("\n")


def lane_model(cfg: dict, lane: str, agent: str) -> str | None:
    return (cfg.get("lanes", {}).get(lane) or {}).get(agent)


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def worker_files(src: Source, agent: str, cfg: dict) -> dict[str, str]:
    """A worker definition renders once per lane (dk-worker-fast/mid/premium), so escalation
    is just dispatching the next rung's worker — native on every agent."""
    lanes = src.meta.get("lanes") or [src.meta.get("lane", "mid")]
    out: dict[str, str] = {}
    for lane in lanes:
        name = f"{src.name}-{lane}" if len(lanes) > 1 else src.name
        model = lane_model(cfg, lane, agent)
        desc = f"{src.meta.get('description', '')} (lane: {lane})"
        body = for_agent(src.body, agent).strip() + "\n"
        if agent == "claude":
            fields = {"name": name, "description": desc, "model": model}
            if src.meta.get("tools"):
                fields["tools"] = src.meta["tools"]
            out[f".claude/agents/{name}.md"] = _frontmatter(fields) + body
        elif agent == "codex":
            toml = [f"name = {_toml_str(name)}", f"description = {_toml_str(desc)}"]
            if model:
                toml.append(f"model = {_toml_str(model)}")
            toml.append(f"developer_instructions = {_toml_str(body)}")
            out[f".codex/agents/{name}.toml"] = "\n".join(toml) + "\n"
        elif agent == "omp":
            out[f".omp/agents/{name}.md"] = _frontmatter({"name": name, "description": desc, "model": model}) + body
    return out


def render_all(project: Path, cfg: dict) -> dict[str, tuple[str, str]]:
    """Every dkify-owned agent file: rel path -> (content, source label)."""
    agents = [a for a in cfg.get("agents", []) if a in AGENTS]
    files: dict[str, tuple[str, str]] = {}
    commands = load_sources("commands", project)
    workers = load_sources("agents", project)
    skill_dirs = []
    if "claude" in agents:
        skill_dirs.append((".claude/skills", "claude"))
    if "codex" in agents or ("omp" in agents and "claude" not in agents):
        skill_dirs.append((".agents/skills", "codex" if "codex" in agents else "omp"))
    for base, agent in skill_dirs:
        for src in commands:
            files[f"{base}/{src.name}/SKILL.md"] = (skill(src, agent), src.label)
    for agent in agents:
        for src in workers:
            for rel, content in worker_files(src, agent, cfg).items():
                files[rel] = (content, src.label)
    if "omp" in agents:
        ext = paths.resolve("hooks/omp-dkify.ts", project)
        if ext:
            files[".omp/extensions/dkify.ts"] = (ext[1].read_text(), f"{ext[0]}:hooks/omp-dkify.ts")
    return files


def owned_globs(cfg: dict) -> list[str]:
    """Gitignore patterns for the renders (used when commit_renders is false)."""
    agents = cfg.get("agents", [])
    globs = [".dk/runs/", ".dk/config.local.toml", ".dk/.sync.json"]
    if "claude" in agents:
        globs += [".claude/skills/dk-*/", ".claude/skills/lessons-learned/", ".claude/agents/dk-*.md"]
    if "codex" in agents or "omp" in agents:
        globs += [".agents/skills/dk-*/", ".agents/skills/lessons-learned/"]
    if "codex" in agents:
        globs += [".codex/agents/dk-*.toml"]
    if "omp" in agents:
        globs += [".omp/agents/dk-*.md", ".omp/extensions/dkify.ts"]
    return globs
