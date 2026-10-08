"""Merged files: dkify owns only the marked block (AGENTS.md, .gitignore) or its own
entries (agent hook settings). Everything else in those files belongs to the project."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

from dkify import paths, render

MD_START, MD_END = "<!-- dk:generated:start -->", "<!-- dk:generated:end -->"
SH_START, SH_END = "# dk:generated:start", "# dk:generated:end"
# A dkify 3.x block: its own start marker (`…:begin — edited by dkify; …`), the same end marker, and
# no other marker between them, so a start marker that lost its end never takes a 3.5 block with it.
MD_3X = re.compile(r"<!-- dk:generated:begin[^\n]*-->(?:(?!<!-- dk:generated:).)*" + re.escape(MD_END), re.S)
# Any dkify hook command, bare or through the shim: `dkify hook x`, `"$HOME/.dk/bin/dkify" hook x`.
OWN_HOOK = re.compile(r"dkify\\?\"?'?\s+hook\s+(plan-gate|tag-gate|brief|stop|session-end)\b")  # also JSON-escaped: dkify\" hook
ALLOW = "Bash(dkify:*)"  # skills call `dkify …`; without this Claude asks per call (L0 spike 1)
# Bash too (#548): shell writes (`> f`, `tee`, `sed -i`, `cp`) are gated like edits, best effort.
EDIT_MATCHER = {"claude": "Edit|Write|MultiEdit|NotebookEdit|Bash", "codex": "apply_patch|Edit|Write|Bash"}


def replace_block(existing: str, block: str, start: str, end: str) -> str:
    wrapped = f"{start}\n{block.rstrip()}\n{end}"
    if start in existing and end in existing:
        head, rest = existing.split(start, 1)
        tail = rest.split(end, 1)[1]
        return f"{head}{wrapped}{tail}"
    sep = "" if not existing else ("\n" if existing.endswith("\n") else "\n\n")
    return f"{existing}{sep}{wrapped}\n"


def without_3x(text: str, place: bool = False) -> str:
    """`text` without dkify 3.x blocks: they are dkify's own render, so sync replaces them like its own.
    With `place`, the first leaves an empty 3.5 block where it stood (unless the file already has one),
    for `replace_block` to fill. Every byte outside a block is kept."""
    if place and MD_START not in text:
        text = MD_3X.sub(MD_START + MD_END, text, count=1)
    return MD_3X.sub("", text)


def agents_block(project: Path, cfg: dict, stack: str, owners: dict | None = None) -> str:
    layer, template = paths.resolve("templates/agents-block.md", project)
    agents = [a for a in cfg.get("agents", []) if a in render.AGENTS]
    commands = render.load_sources("commands", project)
    command_lines = "\n".join(f"- `/{c.name}` — {c.meta.get('description', '').strip()}" for c in commands)
    if "codex" in agents:
        command_lines = ("In Codex, type `$dk-<name>` instead of `/dk-<name>` (Codex runs skills as `$name`): "
                         "`$dk-plan`, `$dk-auto <brief>`. Read every `/dk-…` below and in dkify's output that way.\n\n"
                         + command_lines)
    tags = cfg.get("tags") or {}
    if tags:
        tag_lines = "| Tag | Rule | Severity |\n|---|---|---|\n" + "\n".join(
            f"| `[{name}]` | {spec.get('title', '')} | {spec.get('severity', 'error')} |"
            for name, spec in sorted(tags.items())
            if isinstance(spec, dict) and spec.get("active", True)
        )
    else:
        tag_lines = "No principle tags are active. `dkify tag list` shows what can be added."
    attribution = project / ".dk" / "memory" / "attribution.md"
    attribution_line = (
        "Follow `.dk/memory/attribution.md` for commit and PR authorship"
        + ("; `dkify task verify` writes it into every commit it makes." if cfg.get("attribution") == "dkify" else ".")
        if attribution.is_file()
        else "No dkify attribution rule: follow this repo's own conventions."
    )
    rows = {
        "claude": "Claude Code: hooks block (exit 2) edits without a plan and feed tag violations back.",
        "codex": "Codex: the same hooks, after you approve them once in `/hooks` (untrusted projects skip them).",
        "omp": "OMP: the `.omp/extensions/dkify.ts` extension blocks and feeds back the same way.",
    }
    enforcement = "\n".join(f"- {rows[a]}" for a in agents)
    enforcement += "\n- CI (`dkify check`) runs the same gates on every PR, whoever wrote it; it fails closed."
    return (
        template.read_text()
        .replace("@@AGENTS@@", ", ".join(agents) or "none")
        .replace("@@STACK@@", stack)
        .replace("@@COMMANDS@@", command_lines)
        .replace("@@TAGS@@", tag_lines)
        .replace("@@ENFORCEMENT@@", enforcement)
        .replace("@@ATTRIBUTION@@", attribution_line)
    ) + ("\n" + render.entries_context(owners) if owners else "")


def claude_md(existing: str) -> str:
    if "@AGENTS.md" in existing:
        return existing
    return "@AGENTS.md\n" + (f"\n{existing}" if existing else "")


def gitignore(existing: str, patterns: list[str]) -> str:
    return replace_block(existing, "\n".join(patterns), SH_START, SH_END)


# Variables dkify itself reads. Names only: values live in .env.local (gitignored) or the shell.
CORE_ENV = (
    ("OPENROUTER_API_KEY", "OpenRouter nudges, and the jev connector when it is installed (gates.plugins). "
                           "Optional."),
)


def env_example(existing: str, owners: dict) -> str:
    """dkify's block in .env.example: the variables it and each installed plugin/harness need.
    Everything outside the markers is the project's own."""
    lines = ["# dkify: copy to .env.local (gitignored) and fill in. Names only, never values, here."]
    for name, why in CORE_ENV:
        lines += [f"# {why}", f"{name}="]
    for owner, record in sorted(owners.items()):
        names = [n for n in record.get("requires_env", []) if n not in {c for c, _ in CORE_ENV}]
        if names:
            lines.append(f"# {owner} needs:")
            lines += [f"{n}=" for n in names]
    return replace_block(existing, "\n".join(lines), SH_START, SH_END)


def hook_bin() -> str:
    """The stable shim `dkify setup` writes (~/.dk/bin/dkify), so an older dkify earlier on
    PATH never answers a hook (L0 spike 1). Spelled with $HOME when it lives in the default
    place, so a committed hooks file works on every machine."""
    home = paths.dk_home()
    if home == Path.home() / ".dk":
        return '"$HOME/.dk/bin/dkify"'
    return shlex.quote(str(home / "bin" / "dkify"))


def hook_entries(agent: str) -> dict[str, list]:
    def cmd(name: str) -> dict:  # Codex's hooks say so, so their messages name `$dk-x` (#521)
        flag = " --agent codex" if agent == "codex" else ""
        return {"type": "command", "command": f"{hook_bin()} hook {name}{flag}", "timeout": 30}

    edit = EDIT_MATCHER[agent]
    return {
        "PreToolUse": [{"matcher": edit, "hooks": [cmd("plan-gate")]}],
        "PostToolUse": [{"matcher": edit, "hooks": [cmd("tag-gate")]}],
        "SessionStart": [{"matcher": "startup|resume|clear|compact", "hooks": [cmd("brief")]}],
        "Stop": [{"hooks": [cmd("stop")]}],
        # Claude only: Codex's hooks stay as they are, so Codex needs no re-approval in /hooks (#582)
        **({"SessionEnd": [{"hooks": [cmd("session-end")]}]} if agent == "claude" else {}),
    }


def merge_hooks(existing_text: str, agent: str) -> str:
    """Replace dkify's own hook entries (command starts with `dkify hook `); keep everyone else's."""
    data = json.loads(existing_text) if existing_text.strip() else {}
    hooks = data.setdefault("hooks", {})
    for event in list(hooks):
        kept = []
        for group in hooks[event]:
            inner = [h for h in group.get("hooks", []) if not OWN_HOOK.search(str(h.get("command", "")))]
            if inner:
                kept.append({**group, "hooks": inner})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    allow = data.get("permissions", {}).get("allow")
    if isinstance(allow, list) and ALLOW in allow and agent != "claude":
        allow.remove(ALLOW)
    if agent in EDIT_MATCHER:  # any other value only strips dkify's entries
        for event, groups in hook_entries(agent).items():
            hooks.setdefault(event, []).extend(groups)
    if agent == "claude":
        rules = data.setdefault("permissions", {}).setdefault("allow", [])
        if ALLOW not in rules:
            rules.append(ALLOW)
    if not hooks:
        del data["hooks"]
    if data.get("permissions") == {"allow": []}:
        del data["permissions"]
    return json.dumps(data, indent=2) + "\n"
