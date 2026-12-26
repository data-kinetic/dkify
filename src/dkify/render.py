"""Render the resolved shared sources into each agent's native surface.

One canonical body per command (`share/commands/<name>.md`) becomes:
    claude  .claude/skills/<name>/SKILL.md   + .claude/agents/dk-*.md
    codex   .agents/skills/<name>/SKILL.md   + .codex/agents/dk-*.toml
    agy     .agents/skills/<name>/SKILL.md (shared with Codex) + .agents/rules/dkify.md,
            .agents/hooks.json
    omp     .omp/skills/<name>/SKILL.md (alone: .agents/skills)  + .omp/agents/dk-*.md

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

AGENTS = ("claude", "codex", "agy", "omp")
# Agents whose skills are invoked by name rather than through a slash command. Antigravity has no slash
# command for a skill and shares `.agents/skills` with Codex, so it reads the same `$dk-<name>` text (#521).
BY_NAME = ("codex", "agy")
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

    try:
        meta = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as exc:  # a bad `---` block is a named error, not a raw PyYAML traceback (#979)
        raise ValueError(f"frontmatter is not valid YAML: {exc}") from None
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


# A dkify command named in prose (`/dk-plan`, `/lessons-learned`), never a path such as
# `.claude/skills/dk-plan/`. Codex runs skills as `$name` and has no slash command for them (#521).
COMMAND_REF = re.compile(r"(?<![\w./$-])/(dk-[a-z][a-z0-9-]*|lessons-learned)(?![\w/.-])")


def invocation(command: str, agent: str) -> str:
    return f"${command}" if agent in BY_NAME else f"/{command}"


def for_agent(body: str, agent: str) -> str:
    body = _ONLY.sub(lambda m: m.group(2) if agent in m.group(1).split(",") else "", body)
    return COMMAND_REF.sub(lambda m: invocation(m.group(1), agent), body) if agent in BY_NAME else body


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
    """The model (or with agent "codex_effort", the reasoning effort) a lane pins, or None: the session's. A codex or
    omp id comes from DK-OS or the machine: a guessed one collapses every lane onto one model (omp review, 2026-09-28)."""
    value = (cfg.get("lanes", {}).get(lane) or {}).get(agent)
    return value if isinstance(value, str) and value.strip() else None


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
            toml += [f"{k} = {_toml_str(v)}" for k, v in (("model", model), ("model_reasoning_effort",
                     lane_model(cfg, lane, "codex_effort"))) if v]
            toml.append(f"developer_instructions = {_toml_str(body)}")
            out[f".codex/agents/{name}.toml"] = "\n".join(toml) + "\n"
        elif agent == "omp":
            out[f".omp/agents/{name}.md"] = _frontmatter({"name": name, "description": desc, "model": model}) + body
    return out


def skill_dirs_for(agents: list[str]) -> list[tuple[str, str]]:
    """(skills dir, agent flavour) pairs, one flavour per directory. Antigravity shares .agents/skills with Codex. OMP
    reads .claude/skills and .agents/skills too, and takes .omp/skills first: beside another agent it gets its own
    text there, else it would follow that agent's instructions."""
    dirs = []
    if "claude" in agents:
        dirs.append((".claude/skills", "claude"))
    if "codex" in agents or "agy" in agents:
        dirs.append((".agents/skills", "codex" if "codex" in agents else "agy"))
    if "omp" in agents:
        dirs.append((".omp/skills" if dirs else ".agents/skills", "omp"))
    return dirs


def render_all(project: Path, cfg: dict, *, lock_entries: dict | None = None,
               owners: dict | None = None, hydrate: bool = True) -> dict[str, tuple[str, str]]:
    """Every dkify-owned agent file: rel path -> (content, source label).

    Harnesses and plugins render too (see the entries section below): `lock_entries`
    overrides `.dk/dkify.lock` (an install renders its pending lock before writing it),
    and `owners`, when given, is filled with the per-owner rendered-from record."""
    agents = [a for a in cfg.get("agents", []) if a in AGENTS]
    files: dict[str, tuple[str, str]] = {}
    commands = load_sources("commands", project)
    workers = load_sources("agents", project)
    skill_dirs = skill_dirs_for(agents)
    for base, agent in skill_dirs:
        for src in commands:
            files[f"{base}/{src.name}/SKILL.md"] = (skill(src, agent), src.label)
    for agent in agents:
        for src in workers:
            for rel, content in worker_files(src, agent, cfg).items():
                files[rel] = (content, src.label)
    entry_files, entry_owners = render_entries(project, skill_dirs, lock_entries, agents=agents, cfg=cfg, hydrate=hydrate)
    files.update(entry_files)
    if owners is not None:
        owners.update(entry_owners)
    if "codex" in agents:  # Codex allows dkify's read-only reports without a prompt (#548)
        rules = paths.resolve("hooks/codex-dkify.rules", project)
        if rules:
            files[".codex/rules/dkify.rules"] = (rules[1].read_text(), f"{rules[0]}:hooks/codex-dkify.rules")
    if "omp" in agents:
        ext = paths.resolve("hooks/omp-dkify.ts", project)
        if ext:
            files[".omp/extensions/dkify.ts"] = (ext[1].read_text(), f"{ext[0]}:hooks/omp-dkify.ts")
    if "agy" in agents:  # Antigravity has no AGENTS.md include: a rules file points at it, and hooks.json calls `dkify hook`
        for rel, source in ((".agents/rules/dkify.md", "hooks/agy-dkify.rules.md"),
                            (".agents/hooks.json", "hooks/agy-dkify.hooks.json")):
            found = paths.resolve(source, project)
            if found:
                files[rel] = (found[1].read_text(), f"{found[0]}:{source}")
    if cfg.get("docs"):
        for name, (label, path) in paths.list_shared("docs", project, ".md").items():
            files[f".dk/docs/{name}"] = (path.read_text(), f"{label}:docs/{name}")
    return files


def owned_globs(cfg: dict) -> list[str]:
    """Gitignore patterns for the renders (used when commit_renders is false)."""
    agents = cfg.get("agents", [])
    globs = [".dk/runs/", ".dk/config.local.toml", ".dk/.sync.json"]
    if "claude" in agents:
        globs += [".claude/skills/dk-*/", ".claude/skills/lessons-learned/", ".claude/agents/dk-*.md"]
    if any(a in agents for a in ("codex", "agy", "omp")):
        globs += [".agents/skills/dk-*/", ".agents/skills/lessons-learned/"]
    if "codex" in agents:
        globs += [".codex/agents/dk-*.toml", ".codex/rules/dkify.rules"]
    if "agy" in agents:
        globs += [".agents/rules/dkify.md", ".agents/hooks.json"]
    if "omp" in agents:
        # never .omp/extensions or .omp/agents: OMP skips a gitignored extension (L0 spike 4)
        globs += [".omp/skills/dk-*/", ".omp/skills/lessons-learned/"]
    return globs


# Owners are app:<name> (source), harness:<name> or plugin:<name> (lock-pinned cache).

ENTRY_OWNER_KINDS = ("app", "harness", "plugin")


class BlockedError(ValueError):
    """Invalid harness/plugin input: blocks sync before any write, for every owner."""

    def __init__(self, problems: list[str], *, missing: list[str] = ()):
        self.missing = list(missing)
        self.problems = problems
        super().__init__("; ".join(problems))


def owner_of(label: str) -> str:
    kind, _, rest = label.partition(":")
    return f"{kind}:{rest.partition(':')[0]}" if kind in ENTRY_OWNER_KINDS else "core"


def load_entries(project: Path, lock_entries: dict | None = None, *, hydrate: bool = True) -> list[tuple[str, object, dict]]:
    """[(owner, validate.Entry, rendered-from record)] for every harness and installed entry.
    Raises BlockedError listing every problem. A locked entry missing from the cache is
    fetched at its pin (`gitsrc.hydrate`); one that cannot be is a problem naming it."""
    from dkify import gitsrc, lock, validate

    core = validate.core_names(project)
    problems: list[str] = []
    found: list[tuple[str, object, dict]] = []
    missing: list[str] = []
    base = paths.harness_base(project)
    if base.is_dir():
        for child in sorted(base.iterdir()):
            if not (child.is_dir() and (child / validate.HARNESS_FILE).is_file()):
                continue
            entry, errs = validate.load_harness(child, core=core)
            problems += [str(e) for e in errs]
            if entry is not None:
                try:
                    digest = gitsrc.content_hash(gitsrc.dir_files(child, what=f"{base.name}/{child.name}"))
                except gitsrc.SourceError as exc:
                    problems.append(str(exc))
                    continue
                found.append((f"app:{entry.name}", entry, {"kind": "app", "version": entry.version,
                                                            "content_hash": digest}))
    try:
        locked = lock.load(project) if lock_entries is None else lock_entries
    except lock.LockError as exc:
        raise BlockedError([str(exc)]) from None
    for name, row in sorted(locked.items()):
        owner = f"{row['kind']}:{name}"
        try:
            cache = gitsrc.hydrate(project, name, row) if hydrate else gitsrc.cached(name, row["sha"], row["content_hash"])
            if cache is None:
                missing.append(owner)
                raise gitsrc.SourceError("pinned cache is missing; preview cannot fetch it")
        except gitsrc.SourceError as exc:
            problems.append(f"{owner}: {exc}")
            continue
        entry, errs = validate.load_entry(row["kind"], cache, core=core, name=name, file_prefix=owner)
        problems += [str(e) for e in errs]
        if entry is None:
            continue
        meta = gitsrc.cache_meta(name, row["sha"])
        found.append((owner, entry, {
            "kind": row["kind"], "version": row["version"], "ref": row["ref"], "sha": row["sha"],
            "content_hash": row["content_hash"], "source": row["source"],
            "visibility": meta.get("visibility", "unknown"), "scope": meta.get("scope"),
            "requires_env": list(entry.requires_env), "requires_mcp_servers": list(entry.requires_mcp_servers),
        }))
    plugins = {n: r["version"] for n, r in locked.items() if r["kind"] == "plugin"}
    for owner, entry, _ in found:
        if entry is None:
            continue
        if why := validate.requires_problem(entry.requires_dkify):
            problems.append(f"{owner}: {why}")
        problems += [f"{owner}: {why}" for why in validate.plugin_requirement_problems(entry, plugins)]
    spaces = {owner: (owner.split(":", 1)[1], (e.command_ids if e is not None else set(rec.get("commands", {}))))
              for owner, e, rec in found}
    problems += validate.namespace_problems(spaces, core)
    if problems:
        raise BlockedError(problems, missing=missing)
    return found


def render_entries(project: Path, skill_dirs: list[tuple[str, str]], lock_entries: dict | None = None, *,
                   agents: list[str] = (), cfg: dict | None = None, hydrate: bool = True) -> tuple[dict[str, tuple[str, str]], dict[str, dict]]:
    files: dict[str, tuple[str, str]] = {}
    owners: dict[str, dict] = {}
    base = paths.harness_base(project)
    for owner, entry, record in load_entries(project, lock_entries, hydrate=hydrate):
        files.update(entry_files(owner, entry, skill_dirs, agents=agents, cfg=cfg))
        commands = {s.command_id: s.description for s in entry.skills}
        rules = rules_path(owner, entry, base.name)
        owners[owner] = {**record, "commands": commands, **({"rules": rules} if rules else {})}
    return files, owners


def rules_path(owner: str, entry, base_name: str = "harness") -> str | None:
    if not entry.rules:
        return None
    return f"{base_name}/{entry.name}/{entry.rules}" if owner.startswith("app:") else f".dk/harnesses/{entry.name}/RULES.md"


def entry_files(owner: str, entry, skill_dirs: list[tuple[str, str]], *, agents: list[str] = (),
                cfg: dict | None = None) -> dict[str, tuple[str, str]]:
    """One owner's renders: each skill for each agent, its agents/<role>.md as `<name>-<role>` agent
    definitions (#558; lanes and models as for dkify's own workers), and a marketplace RULES.md."""
    files: dict[str, tuple[str, str]] = {}
    for path in sorted((entry.root / "agents").glob("*.md")) if (entry.root / "agents").is_dir() else []:
        meta, body = split_frontmatter(path.read_text())
        src = Source(f"{entry.name}-{path.stem}", owner, path, meta, body)
        for agent in agents:
            for rel, content in worker_files(src, agent, cfg or {}).items():
                files[rel] = (content, f"{owner}:agents/{path.name}")
    for s in entry.skills:
        src = Source(s.command_id, owner, entry.root / s.source, {"description": s.description}, s.body)
        for base, agent in skill_dirs:
            files[f"{base}/{s.command_id}/SKILL.md"] = (skill(src, agent), f"{owner}:{s.source}")
    rules = rules_path(owner, entry)
    if rules and not owner.startswith("app:"):
        files[rules] = ((entry.root / entry.rules).read_text(), f"{owner}:{entry.rules}")
    return files


def entry_globs(files: dict[str, tuple[str, str]]) -> list[str]:
    """Gitignore patterns for harness/plugin renders (when renders are not committed)."""
    globs = set()
    for rel, (_, label) in files.items():
        if owner_of(label) != "core":
            globs.add(rel[: -len("SKILL.md")] if rel.endswith("/SKILL.md") else rel)
    return sorted(globs)


def entries_context(owners: dict[str, dict]) -> str:
    """The AGENTS.md section listing every harness and plugin command."""
    from dkify.validate import escape_markers

    if not owners:
        return ""
    lines = ["### Harnesses and plugins", ""]
    for owner in sorted(owners):
        rec = owners[owner]
        kind, name = owner.split(":", 1)
        title = {"app": "harness (this repo)", "harness": "harness", "plugin": "plugin"}[kind]
        head = f"**{name}** — {title} {rec.get('version', '')}".rstrip()
        if rec.get("rules"):
            head += f". Read `{escape_markers(rec['rules'])}` before using its commands."
        lines.append(head)
        lines += [f"- `/{cid}` — {escape_markers(desc)}" for cid, desc in sorted(rec.get("commands", {}).items())]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
