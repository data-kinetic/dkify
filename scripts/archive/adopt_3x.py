"""ARCHIVED, not packaged, not tested, imported by nothing: `dkify adopt` as it stood in 3.8.x (retired in 3.9).

Kept for reference. It was a dkify module (`from dkify import config, emit, paths, render, tags`) and may no longer
run cleanly against 3.9's modules. The supported route for a 3.x project is to install dkify 3.8.x, run
`dkify adopt`, then upgrade (UPGRADING.md). The table it read from share/data/legacy-renders.json is embedded
below as LEGACY_RENDERS.
"""
# ruff: noqa

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tomllib
from pathlib import Path

from dkify import config, emit, paths, render, tags

LEGACY_RENDERS = {'.claude/skills/dk.allocate/SKILL.md': {'6ea28cfd4490313b4ec24a4c0b9bf5527f81930ec090128ce5bd6ff2b3df6239': "dkify 2.0.0's own render "
                                                                                                             '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.analyze/SKILL.md': {'831c416a0999f8b59bd8a684134de9e3379c28f216699370a7ba6fa28ecc6773': "dkify 2.0.0's own render "
                                                                                                            '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.auto/SKILL.md': {'acac72fb36cf49c07bde271fbbf2bd65530c07db10a59fc05f0dbaf8a8604b78': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.checklist/SKILL.md': {'67b04d85e1b8194a88e4b55556462ceb675a48c0bd582c30840c3c2ca5d9e2f1': "dkify 2.0.0's own render "
                                                                                                              '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.clarify/SKILL.md': {'2b412550e9e3e061953a8dc0994d7edcee0124634c8aeac43442bd698351a4e3': "dkify 2.0.0's own render "
                                                                                                            '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.conductor/SKILL.md': {'35814a836f68ac1009ab691dfcb9f3afbb95e742d2bfa0c6eace87340beb6ea6': "dkify 2.0.1's own render "
                                                                                                              '(data-kinetic/dkify@ba01a846)',
                                          '74a192b1270343700045540f7e558e255713bbfb7bc7cceaa0482795f68eb93b': "dkify 2.0.0's own render "
                                                                                                              '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.constitution/SKILL.md': {'42f9a7c758bbec3c41e0645dcc8d40cd1fcd5935409deeb41c5d5c6726a39ee5': "dkify 2.0.0's own render "
                                                                                                                 '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.debug/SKILL.md': {'c64ab743cbeda0f877bb67f0cb6f113724dff683a7e083468e713b1cdd5a2022': "dkify 2.0.0's own render "
                                                                                                          '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.distribute/SKILL.md': {'fca08cc145c67b2b15cb8776557456f2e4ca4394e9dc88a80491694948be5d00': "dkify 2.0.0's own render "
                                                                                                               '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.graph/SKILL.md': {'a1afb465f9666d061fab64b899269f755e4d35161470d5037c4e31577ac357b3': "dkify 2.0.0's own render "
                                                                                                          '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.implement/SKILL.md': {'2b5276d99789352fac98c00fc4afc57391d5b46112c046f6e748910fcba9a186': "dkify 2.0.0's own render "
                                                                                                              '(data-kinetic/dkify@c6db4383)',
                                          '9ebb1ac711adfecb78b7a98123a25321fa66837ebfe4c0103b5de2c73abc1524': "dkify 2.0.1's own render "
                                                                                                              '(data-kinetic/dkify@ba01a846)'},
 '.claude/skills/dk.plan/SKILL.md': {'5443d17b5201233b763debd98a17c1d9b481d45c5dae77a358577c205f19e7a7': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.specify/SKILL.md': {'244ddff484dee8104ae917ce060d65cfaca9827219eac0f748a8363b9ef63ea8': "dkify 2.0.0's own render "
                                                                                                            '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.stage/SKILL.md': {'d8345edfcc0eb8b93d5a5ede20b91fabb1149c83318142c442fd07dcadf3120e': "dkify 2.0.0's own render "
                                                                                                          '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.swarm/SKILL.md': {'e48a602a0892531fe93ab9ca4d5bad9b95bb82a31e523f915b47cd5d67fa2e24': "dkify 2.0.0's own render "
                                                                                                          '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.tag/SKILL.md': {'263ea9d3d42c83f46457f93bf093e4c3faa6af89e67b1716b116c2c61666885f': "dkify 2.0.0's own render "
                                                                                                        '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.tasks/SKILL.md': {'17aa3163742be6e33c4974e02763c64779d4a5af3e70639df3a639539ca4e359': "dkify 2.0.0's own render "
                                                                                                          '(data-kinetic/dkify@c6db4383)'},
 '.claude/skills/dk.taskstoissues/SKILL.md': {'5665e16edf73ba8543d3bf365218ae5e2651014caf97247bbb406926454a6e8b': "dkify 2.0.0's own "
                                                                                                                  'render '
                                                                                                                  '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.allocate/SKILL.md': {'6ea28cfd4490313b4ec24a4c0b9bf5527f81930ec090128ce5bd6ff2b3df6239': "dkify 2.0.0's own render "
                                                                                                            '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.analyze/SKILL.md': {'831c416a0999f8b59bd8a684134de9e3379c28f216699370a7ba6fa28ecc6773': "dkify 2.0.0's own render "
                                                                                                           '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.auto/SKILL.md': {'acac72fb36cf49c07bde271fbbf2bd65530c07db10a59fc05f0dbaf8a8604b78': "dkify 2.0.0's own render "
                                                                                                        '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.checklist/SKILL.md': {'67b04d85e1b8194a88e4b55556462ceb675a48c0bd582c30840c3c2ca5d9e2f1': "dkify 2.0.0's own render "
                                                                                                             '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.clarify/SKILL.md': {'2b412550e9e3e061953a8dc0994d7edcee0124634c8aeac43442bd698351a4e3': "dkify 2.0.0's own render "
                                                                                                           '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.conductor/SKILL.md': {'35814a836f68ac1009ab691dfcb9f3afbb95e742d2bfa0c6eace87340beb6ea6': "dkify 2.0.1's own render "
                                                                                                             '(data-kinetic/dkify@ba01a846)',
                                         '74a192b1270343700045540f7e558e255713bbfb7bc7cceaa0482795f68eb93b': "dkify 2.0.0's own render "
                                                                                                             '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.constitution/SKILL.md': {'42f9a7c758bbec3c41e0645dcc8d40cd1fcd5935409deeb41c5d5c6726a39ee5': "dkify 2.0.0's own render "
                                                                                                                '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.debug/SKILL.md': {'c64ab743cbeda0f877bb67f0cb6f113724dff683a7e083468e713b1cdd5a2022': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.distribute/SKILL.md': {'fca08cc145c67b2b15cb8776557456f2e4ca4394e9dc88a80491694948be5d00': "dkify 2.0.0's own render "
                                                                                                              '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.graph/SKILL.md': {'a1afb465f9666d061fab64b899269f755e4d35161470d5037c4e31577ac357b3': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.implement/SKILL.md': {'2b5276d99789352fac98c00fc4afc57391d5b46112c046f6e748910fcba9a186': "dkify 2.0.0's own render "
                                                                                                             '(data-kinetic/dkify@c6db4383)',
                                         '9ebb1ac711adfecb78b7a98123a25321fa66837ebfe4c0103b5de2c73abc1524': "dkify 2.0.1's own render "
                                                                                                             '(data-kinetic/dkify@ba01a846)'},
 '.codex/skills/dk.plan/SKILL.md': {'5443d17b5201233b763debd98a17c1d9b481d45c5dae77a358577c205f19e7a7': "dkify 2.0.0's own render "
                                                                                                        '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.specify/SKILL.md': {'244ddff484dee8104ae917ce060d65cfaca9827219eac0f748a8363b9ef63ea8': "dkify 2.0.0's own render "
                                                                                                           '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.stage/SKILL.md': {'d8345edfcc0eb8b93d5a5ede20b91fabb1149c83318142c442fd07dcadf3120e': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.swarm/SKILL.md': {'e48a602a0892531fe93ab9ca4d5bad9b95bb82a31e523f915b47cd5d67fa2e24': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.tag/SKILL.md': {'263ea9d3d42c83f46457f93bf093e4c3faa6af89e67b1716b116c2c61666885f': "dkify 2.0.0's own render "
                                                                                                       '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.tasks/SKILL.md': {'17aa3163742be6e33c4974e02763c64779d4a5af3e70639df3a639539ca4e359': "dkify 2.0.0's own render "
                                                                                                         '(data-kinetic/dkify@c6db4383)'},
 '.codex/skills/dk.taskstoissues/SKILL.md': {'5665e16edf73ba8543d3bf365218ae5e2651014caf97247bbb406926454a6e8b': "dkify 2.0.0's own render "
                                                                                                                 '(data-kinetic/dkify@c6db4383)'},
 '_about': "dkify 2.x's own renders of its legacy dk.* skills: every (path, sha256) a .dk/manifest.json in data-kinetic/dkify's history "
           'recorded as generated, verified against the blob committed beside it (git show <commit>:<path> | shasum -a 256). adopt sets a '
           'file with one of these bytes aside, never deletes it. MAINTENANCE: append, never remove.'}

OLD_BLOCK = re.compile(r"\n?<!-- dk:generated:begin[^\n]*-->.*?<!-- dk:generated:end -->\n?", re.S)
SKILL = re.compile(r"^\.(?:claude|codex|agents)/skills/(?P<name>[^/]+)/SKILL\.md$")
SKILL_ORDER = {".claude": 0, ".agents": 1, ".codex": 2}
# 3.x core commands 3.5 dropped: an edited copy is 3.x machinery, never a project command.
DROPPED_CORE = {"dk-conductor", "dk-graph", "dk-nudge", "dk-distribute", "dk-allocate", "dk-tag", "dk-mesh",
                "dk-plane", "dk-bind", "dk-business", "dk-sweep"}
REMOVED = (".dk/dkify.sqlite", ".dk/dkify.sqlite-wal", ".dk/dkify.sqlite-shm", ".dk/manifest.json",
           ".dk/config.yaml", ".dk/tags.yaml")
UNTOUCHED = (".dk/specs/", ".dk/plans/", ".dk/bugs/", ".dk/runs/")  # the project's own work, not 3.x machinery
OLD_HOOK = re.compile(r"\.claude/hooks/|\.dk/scripts/|\bdkify\b|\bdkd\b")
MODES = ("off", "shadow", "enforce")
LEGACY_DIRS = (".claude/skills", ".codex/skills", ".agents/skills", ".claude/commands")
LEGACY_KEPT = "legacy dk.* render, not dkify's to remove: review and delete by hand"


class AdoptError(Exception):
    pass


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _yaml(path: Path) -> dict:
    import yaml  # lazy: only adopt reads 3.x YAML

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except yaml.YAMLError as exc:
        raise AdoptError(f"{path}: not readable YAML ({exc})") from None
    return data if isinstance(data, dict) else {}


# ----------------------------------------------------------------------------- config


def _rule(rule: dict) -> dict:
    """A 3.x `enforce` rule ({kind: grep, pattern, …}) as a 3.5 one ({grep = …})."""
    kind = rule.get("kind")
    if kind == "grep" and rule.get("pattern"):
        out = {"grep": rule["pattern"], "must": rule.get("must", "absent")}
    elif kind == "command" and (rule.get("run") or rule.get("command")):
        out = {"command": rule.get("run") or rule.get("command"), "must_exit": int(rule.get("must_exit", 0))}
    elif kind == "file_exists" and (rule.get("path") or rule.get("file")):
        out = {"file_exists": rule.get("path") or rule.get("file"), "must": rule.get("must", True) is not False}
    elif kind == "manual":
        return {"manual": str(rule.get("note") or rule.get("message") or rule.get("description") or "checked by a person")}
    else:
        return {"manual": f"3.x {kind or 'unknown'} check was not converted"}
    if rule.get("message"):
        out["message"] = str(rule["message"])
    return out


def _unscoped_command(tag: object) -> bool:
    """An active error tag with a `command` check and no scope.include: 3.x ran it on every edit, and 3.5's
    tag-gate leaves an unscoped command to `dkify tag check` and CI (tags.py)."""
    if not isinstance(tag, dict) or not tag.get("active", True) or tag.get("severity", "error") != "error":
        return False
    scope = tag.get("scope")
    return not (isinstance(scope, dict) and scope.get("include")) and any(
        isinstance(r, dict) and "command" in r for r in tag.get("enforce") or [])


def _older_render(root: Path, rel: str, path: Path) -> str | None:
    """The short id of the newest commit whose .dk/manifest.json recorded this file's hash as the generated
    entry for this same path, or None. The file is then what an older dkify rendered (or, up to 3.0.0rc1,
    what its init and `pack add` found on disk and recorded as theirs: an edit, possibly) and a later
    manifest stopped listing. A hash recorded for any other path, or in any other key, is no match."""
    import subprocess

    digest = _sha(path)

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=60)

    try:
        found = git("log", "--format=%H %h", f"-S{digest}", "--", ".dk/manifest.json")
        for full, short in (line.split() for line in (found.stdout if found.returncode == 0 else "").splitlines()):
            shown = git("show", f"{full}:.dk/manifest.json")  # -S names the commit that added it, and removed it
            try:
                entry = (json.loads(shown.stdout).get("entries") or {}).get(rel) if shown.returncode == 0 else None
            except (ValueError, AttributeError):
                continue
            if isinstance(entry, dict) and entry.get("class") == "generated" and entry.get("sha256") == digest:
                return short
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None


def _unproven(manifest: dict) -> str | None:
    """The manifest's writer when its hashes prove nothing: dkify up to 3.0.0rc1 recorded what init and `pack add`
    found on disk, an edit included (fixed in rc2, 3.x 4037f0ee). A missing or unreadable version is no proof either."""
    version = str(manifest.get("dkify_version") or "")
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?", version)
    if m is None:
        return f"an unknown dkify ({version or 'no dkify_version'})"
    key = (*map(int, m.group(1, 2, 3)), {"a": 0, "b": 1, "rc": 2, None: 3}[m.group(4)], int(m.group(5) or 0))
    return f"dkify {version}" if key <= (3, 0, 0, 2, 1) else None


def _jev_off(gates: dict | None) -> str:
    """Why 3.x never ran Jev (None: no .dk/gates.yaml), or "". Jev was a row of .dk/gates.yaml, and config.yaml's jev.mode (default: shadow)
    only set how that row judged. A layered file (`_dk`) starts from the packaged rows, jev among them, and
    switches one off with `enabled: false`; any other file is the whole list."""
    if gates is None:
        return "there is no .dk/gates.yaml"
    rows = [g for g in gates.get("gates") or [] if isinstance(g, dict) and g.get("name") == "jev"]
    if rows:
        return ".dk/gates.yaml has it switched off" if rows[-1].get("enabled") is False else ""
    return "" if "_dk" in gates else ".dk/gates.yaml has no jev gate"


def convert_config(old: dict, tags_doc: dict, notes: list[str], gates: dict | None = None,
                   scripts: frozenset[str] | None = None) -> str:
    """The .dk/config.toml text for a 3.x config.yaml (+ tags.yaml, and gates.yaml for whether Jev ran)."""
    chosen = [a for a in old.get("ai") or [] if a in render.AGENTS]
    dropped = [a for a in old.get("ai") or [] if a not in render.AGENTS]
    if dropped:
        notes.append(f"agents not supported in 3.5, dropped: {', '.join(dropped)}")
    lines = ["# dkify project config, converted from .dk/config.yaml by `dkify adopt`.",
             "# `dkify config` shows every value and its layer; `dkify config explain <key>` documents it.",
             f"agents = {config.format_value(chosen or ['claude', 'codex'])}"]
    if old.get("attribution") == "dkify":
        lines.append('attribution = "dkify"')
    jev_mode = (old.get("jev") or {}).get("mode")
    if jev_mode in MODES and jev_mode != "off" and (why := _jev_off(gates)):
        notes.append(f"jev mode {jev_mode} not carried: 3.x ran Jev only as a gate, and {why}. To use "
                     "Jev in 3.5, run `dkify plugin add jev` and set [gates] plugins = [\"jev\"]")
    elif jev_mode in MODES and jev_mode != "off":  # Jev is the jev connector now (#546): a gate plugin
        lines += ["", "[gates]", 'plugins = ["jev"]']
        notes.append(f"jev mode {jev_mode} -> [gates] plugins = [\"jev\"]: run `dkify plugin add jev`, and put "
                     f"`mode: {jev_mode}` in .dk/plugins/jev/jev.yaml")
    for raw in tags_doc.get("tags") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        rules = [_rule(r) for r in raw.get("enforce") or [] if isinstance(r, dict)]
        tag = {"title": str(raw.get("title", raw["id"])), "severity": raw.get("severity", "error"),
               "active": bool(raw.get("active", True))}
        scope = {k: list(v) for k, v in (raw.get("scope") or {}).items() if k in ("include", "exclude") and v}
        if scope:
            tag["scope"] = scope
        tag["enforce"] = rules
        if raw.get("guidance"):
            tag["fix"] = " ".join(str(raw["guidance"]).split())
        lines += ["", f"[tags.{raw['id']}]"] + [f"{k} = {config.format_value(v)}" for k, v in tag.items()]
        notes += [f"tag {raw['id']}: {r['manual']}" for r in rules if "manual" in r]
        notes += [f"tag {raw['id']}: {h}" for r in rules if (h := tags.pnpm_hint(r.get("command"), scripts))]
    if tags_doc.get("budgets"):
        notes.append("tags.yaml budgets are not carried over (3.5 has no spend or routing budgets)")
    gone = sorted(set(old) - {"ai", "attribution", "jev", "name", "version"})
    if gone:
        notes.append(f"config.yaml keys with no 3.5 equivalent, dropped: {', '.join(gone)}")
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)  # never write a config we cannot read back
    return text


def _toml(value: object) -> str:
    try:
        return config.format_value(value)
    except config.ConfigError:  # a date or time in the hand-written config: shown, never written
        return str(value)


def _carry_over(theirs: dict, mine: dict, notes: list[str], at: str = "") -> None:
    """One note per tag or setting 3.x's files carry (`theirs`, already in 3.5 form) that the kept
    config.toml (`mine`) lacks, with the TOML to add, or states differently."""
    for key, value in theirs.items():
        name = at + key
        if isinstance(value, dict) and isinstance(mine.get(key), dict):
            _carry_over(value, mine[key], notes, name + ".")
        elif key not in mine:
            toml = "\n".join([f"[{name}]"] + [f"{k} = {_toml(v)}" for k, v in value.items()]) \
                if isinstance(value, dict) else f"{name} = {_toml(value)}"
            notes.append(f".dk/config.toml (kept as you wrote it) has no {name}, which 3.x's config carried. "
                         f"To carry it over, add:\n{toml}")
        elif value != mine[key]:
            notes.append(f"{name}: 3.x has {_toml(value)}, .dk/config.toml has {_toml(mine[key])} (kept as you wrote it)")


# ----------------------------------------------------------------------------- the plan


def _strip_hooks(text: str) -> str | None:
    """settings.json without dkify 3.x hook entries; None when nothing else is left."""
    data = json.loads(text)
    hooks = data.get("hooks") or {}
    for event in list(hooks):
        groups = [{**g, "hooks": [h for h in g.get("hooks", []) if not OLD_HOOK.search(str(h.get("command", "")))]}
                  for g in hooks[event]]
        hooks[event] = [g for g in groups if g["hooks"]]
        if not hooks[event]:
            del hooks[event]
    if "hooks" in data and not hooks:
        del data["hooks"]
    servers = data.get("mcpServers") or {}
    for name in [n for n, spec in servers.items() if OLD_HOOK.search(json.dumps(spec))]:
        del servers[name]
    if "mcpServers" in data and not servers:
        del data["mcpServers"]
    return json.dumps(data, indent=2) + "\n" if data else None


def plan(root: Path) -> dict:
    """{config (None: the existing one is kept), writes: {rel: bytes}, deletes: [rel], trees: [rel],
    kept: [(rel, why)], older: [(rel, set aside as, commit whose manifest recorded it)], notes}."""
    manifest_path, written = root / ".dk" / "manifest.json", root / ".dk" / "config.toml"
    hybrid = written.is_file()  # a person's config.toml beside a live 3.x install: swept like any 3.x project
    if hybrid and not manifest_path.is_file():
        raise AdoptError(f"{root} already has .dk/config.toml: it is a 3.5 project (`dkify sync`)")
    if manifest_path.is_file() and not (hybrid or (root / ".dk" / "config.yaml").is_file()):
        raise AdoptError(paths.legacy_3x(root))  # a stray manifest: named, with its fix
    if not manifest_path.is_file():
        raise AdoptError(f"{root} is not a dkify 3.x project (no .dk/manifest.json and .dk/config.yaml)")
    notes: list[str] = []
    out = {"writes": {}, "deletes": [], "trees": [], "kept": [], "older": [], "legacy": [], "notes": notes}
    old = _yaml(root / ".dk" / "config.yaml")
    gates = root / ".dk" / "gates.yaml"
    out["config"] = convert_config(old, _yaml(root / ".dk" / "tags.yaml"), notes, _yaml(gates) if gates.is_file() else None,
                                   tags.package_scripts(root))
    was = tomllib.loads(out["config"]).get("tags") or {}  # 3.x's tags, as 3.5 reads them
    if hybrid:
        try:
            live = tomllib.loads(written.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise AdoptError(f"{root}: .dk/config.toml does not parse ({exc}); fix it, then run adopt again") from None
        theirs = tomllib.loads(out["config"])
        if not any(a in render.AGENTS for a in old.get("ai") or []):
            del theirs["agents"]  # convert_config's default, not something 3.x carried
        _carry_over(theirs, live, notes)
        out["kept"].append((".dk/config.toml", "you wrote it: adopt never overwrites it (the notes list what "
                                               "3.x's config.yaml and tags.yaml carried beyond it)"))
        out["config"] = None
    else:
        if ".dk/.venv" in out["config"] and (root / "pyproject.toml").is_file():
            # 3.5 has no per-project venv: checks run the project's own environment (uv's .venv)
            out["config"] = out["config"].replace("${DK_VENV:-.dk/.venv}", "${DK_VENV:-.venv}").replace(".dk/.venv/", ".venv/")
            notes.append("tag checks that ran tools from .dk/.venv now use the project's .venv (run `uv sync` first)")
        live = tomllib.loads(out["config"])
    manifest = json.loads(manifest_path.read_text())
    entries, unproven = manifest.get("entries") or {}, _unproven(manifest)
    order = sorted(entries, key=lambda rel: (SKILL_ORDER.get(rel.split("/", 1)[0], 9), rel))
    for rel in order:
        entry, path = entries[rel], root / rel
        if not path.is_file() or rel in REMOVED or rel.startswith(UNTOUCHED):
            continue
        kind = entry.get("class")
        if kind == "merge":
            text = path.read_text(encoding="utf-8", errors="replace")
            if rel.endswith(".md") or rel == ".goosehints":
                new = OLD_BLOCK.sub("\n", text).strip()
                if rel == ".goosehints" and not new:
                    out["deletes"].append(rel)
                elif new != text.strip():
                    out["writes"][rel] = (new + "\n").encode()
            elif rel.endswith(".json"):
                try:
                    new = _strip_hooks(text)
                except ValueError:
                    out["kept"].append((rel, "not valid JSON; remove dkify 3.x entries by hand"))
                    continue
                if new is None:
                    out["deletes"].append(rel)
                elif new != text:
                    out["writes"][rel] = new.encode()
            elif rel not in (".gitignore", ".gitattributes", ".env.example"):
                out["kept"].append((rel, "merged file: remove dkify 3.x entries by hand"))
            continue
        pristine = _sha(path) == entry.get("sha256")
        if rel.startswith(".github/"):
            out["kept"].append((rel, "3.x CI workflow kept; 3.5 seeds .github/workflows/dk.yml beside it"))
        elif rel.startswith(".dk/memory/"):
            # project memory is never deleted, whatever class 3.x gave it: attribution.md was
            # "generated" in 3.x, yet it is the rule 3.5's commit trailer and ATTRB check read
            continue
        elif pristine and not unproven:
            out["deletes"].append(rel)
        elif pristine or (kind == "generated" and (commit := _older_render(root, rel, path))):
            commit = None if pristine else commit  # pristine here: by a manifest that could record an edit, any class
            # An older manifest's hash for this path is no proof nobody edited it: up to 3.0.0rc1, init and
            # `pack add` recorded what they found on disk. So it is set aside, never deleted, and said.
            _set_aside(root, out, rel, path, commit, unproven)
        elif (m := SKILL.match(rel)):
            # An edited 3.x skill is NOT made a live override: 3.x bodies call commands 3.5
            # removed (`dkify implement run`, `conductor`, `distributor`), and an override
            # would silently replace the 3.5 body. It is set aside for a person to review.
            name = m.group("name").replace(".", "-")
            shipped = (paths.PACKAGE_SHARE / "commands" / f"{name}.md").is_file() or name in DROPPED_CORE
            target = f".dk/adopt-review/commands/{name}.md" if shipped else f".dk/overrides/commands/{name}.md"
            body = path.read_text(encoding="utf-8")
            end = body.find("\n---\n", 4) if body.startswith("---\n") else -1
            if end > 0:  # the frontmatter's name follows the (dashed) file name
                body = re.sub(r"(?m)^name:.*$", f'name: "{name}"', body[:end], count=1) + body[end:]
            if target in out["writes"] and out["writes"][target] != body.encode():
                out["kept"].append((rel, f"edited differently from the copy moved to {target}"))
                continue
            if not (root / target).exists():
                out["writes"][target] = body.encode()
                notes.append(f"edited {rel} set aside as {target}: review it, and move what you still want "
                             f"into .dk/overrides/commands/{name}.md (it would replace the 3.5 body)" if shipped
                             else f"edited {rel} (not a 3.5 command) is now the project override {target}")
            out["deletes"].append(rel)
        else:
            out["kept"].append((rel, f"edited since 3.x wrote it ({kind}); 3.5 does not use it"))
    for rel, path, commit in legacy_files(root, entries):
        if path.is_symlink():  # never walked or moved: its target is not this tree's
            out["kept"].append((rel, "a symlink, not dkify's to move: review it by hand"))
        elif not commit:
            out["kept"].append((rel, LEGACY_KEPT))
        out["legacy"].append((rel, f".dk/adopt-review/{rel}" if commit and _set_aside(root, out, rel, path, commit)
                              else None, commit))
    out["deletes"] += [rel for rel in REMOVED if (root / rel).is_file()]
    if (root / ".dk" / ".venv").is_dir():
        out["trees"].append(".dk/.venv")
    if older := [o for o in out["older"] if o[2]]:
        notes.append(f"{len(older)} file(s) matched dkify's render from an earlier .dk/manifest.json, not the "
                     "last one, and were set aside in .dk/adopt-review/: dkify up to 3.0.0rc1 could record a "
                     "project's edit as its own render. Review them; delete what holds nothing of yours")
    if unsure := len(out["older"]) - len(older):
        notes.append(f"{unsure} file(s) match .dk/manifest.json, but {unproven} wrote it, and up to 3.0.0rc1 dkify "
                     "recorded what it found on disk (an edit included) as its own render: they were set aside in "
                     ".dk/adopt-review/, not deleted. Review them; delete what holds nothing of yours")
    out["manifest_by"] = unproven
    _goose_and_leftovers(root, out)
    for tag_id, tag in (live.get("tags") or {}).items():  # the config the project runs on from here
        if _unscoped_command(was.get(tag_id)) and _unscoped_command(tag):
            notes.append(f"tag {tag_id}: 3.x ran its command on every edit. 3.5's edit hook runs a command only for a "
                         "tag with scope.include, so this one now runs in `dkify tag check` and `dkify check` (CI) "
                         f"only. To keep it on every edit, add scope = {{ include = [\"**\"] }} to [tags.{tag_id}]")
        for rule in [r for r in (tag.get("enforce") or [] if isinstance(tag, dict) else []) if isinstance(r, dict)]:
            gone = [rel for rel in out["deletes"] + out["trees"] if rel in str(rule.get("command", ""))]
            if gone:
                notes.append(f"tag {tag_id}: its command uses {gone[0]}, which adopt removes")
    return out


# 3.x machinery under .dk/ that 3.5 never reads. Kept, not deleted: some hold run history. A pristine file
# the manifest lists in one is deleted like any other, so "kept" is only what the planned deletes leave.
LEFTOVERS_3X = ("distributor", "distributor.yaml", "store", "models.yaml", "prices.yaml",
                "gates.yaml", "pipelines", "supervisor-runs", "telemetry", "commands", "scripts",
                "templates", "graph", ".upgrade-backup", "namespace.yaml")


def _stays(path: Path, root: Path, gone: set[str]) -> bool:
    """Whether `path` is still there after the planned deletes. Transaction.delete removes a directory
    with its last file, so one stays only for something in it that stays, or when it was empty all along.
    A link is a leaf, never followed; a directory that cannot be read stays."""
    if path.is_symlink() or not path.is_dir():
        return path.relative_to(root).as_posix() not in gone
    try:
        inside = list(path.iterdir())
    except OSError:
        return True
    return not inside or any(_stays(p, root, gone) for p in inside)


def _goose_and_leftovers(root: Path, out: dict) -> None:
    """Goose left 3.5 (#551): say so; an emptied .goose/ goes, and with it the .goose/ lines in
    .gitignore. Lines stay while files stay, so nothing a user still keeps becomes untracked."""
    goose, gone = root / ".goose", set(out["deletes"])
    if goose.is_dir() or (root / ".goosehints").is_file():
        out["notes"].append("goose is not supported in 3.5: dkify no longer renders .goose/ recipes or .goosehints")
        left = [p for p in goose.rglob("*") if p.is_file() and p.relative_to(root).as_posix() not in gone] \
            if goose.is_dir() else []
        if goose.is_dir() and not left:
            out["trees"].append(".goose")
        gi = root / ".gitignore"
        if not left and gi.is_file():
            text = gi.read_text()
            kept = [l for l in text.splitlines() if not l.strip().lstrip("/").startswith(".goose")]
            if len(kept) < len(text.splitlines()):
                out["writes"][".gitignore"] = ("\n".join(kept) + "\n").encode()
    for name in LEFTOVERS_3X:
        if (root / ".dk" / name).exists() and _stays(root / ".dk" / name, root, gone):
            out["kept"].append((f".dk/{name}", "3.x machinery 3.5 does not read; delete it once you no longer "
                                               "need its history"))


# ----------------------------------------------------------------------------- apply


def _set_aside(root: Path, out: dict, rel: str, path: Path, commit: str | None, unproven: str | None = None) -> bool:
    """Move `rel` to .dk/adopt-review/<rel> and list it with what it matched; kept, and said, if that is taken."""
    target = f".dk/adopt-review/{rel}"
    if (root / target).exists():
        out["kept"].append((rel, f"{_why(commit, unproven)}, and {target} is already there"))
        return False
    out["writes"][target] = path.read_bytes()
    out["deletes"].append(rel)
    out["older"].append((rel, target, commit))
    return True


def _leaves(path: Path) -> list[Path]:
    """Every file under `path`; a symlink is a leaf, never followed."""
    return [path] if path.is_symlink() or not path.is_dir() else [f for p in sorted(path.iterdir()) for f in _leaves(p)]


def legacy_files(root: Path, listed: dict | None = None) -> list[tuple[str, Path, str | None]]:
    """(rel, path, what proves it dkify's or None) for each file under the `dk.*` skill dirs and command files dkify
    before 2.5.1 rendered (3.x and 3.5 render `dk-*`) that `listed` does not name. Proof: an earlier manifest in git
    recorded these bytes for this path, or dkify's own history did (share/data/legacy-renders.json)."""
    known, out = LEGACY_RENDERS, []
    for top in [root / t for t in LEGACY_DIRS if not (root / t).is_symlink() and (root / t).is_dir()]:
        for path in [f for p in sorted(top.glob("dk.*")) for f in _leaves(p)]:
            if (rel := path.relative_to(root).as_posix()) not in (listed or {}):
                proof = None if path.is_symlink() else _older_render(root, rel, path) or known.get(rel, {}).get(_sha(path))
                out.append((rel, path, proof))
    return out


def _failed(exc: Exception) -> str:
    """The error, with the path it failed on when the OS names one."""
    if isinstance(exc, OSError) and exc.filename:
        return f"{exc.strerror or type(exc).__name__}: {exc.filename}"
    return str(exc) if isinstance(exc, (AdoptError, ValueError)) else repr(exc)


def _why(commit: str | None, unproven: str | None) -> str:
    return f"matched dkify's render from {commit}" if commit else f"matched a manifest {unproven} wrote, which can hold an edit"


def adopt(root: Path, dry_run: bool = False) -> int:
    from dkify import scaffold

    root = root.resolve()
    try:
        found = plan(root)
    except (AdoptError, ValueError, OSError) as exc:  # ValueError: unreadable YAML, JSON or TOML
        emit.event("error", _failed(exc), log=False)
        return 2
    tx = scaffold.Transaction(root, dry_run=dry_run)
    try:
        if found["config"] is not None:
            tx.write(".dk/config.toml", found["config"])
        for rel, data in sorted(found["writes"].items()):
            tx.write(rel, data)
        for rel in found["deletes"]:
            tx.delete(rel)
        scaffold.seed_ci(root, tx)
        if not dry_run and scaffold.sync(root, tx=tx, quiet=True, listed=False):  # adopt lists tx below
            raise RuntimeError("sync refused")
    except Exception as exc:
        tx.rollback()
        mine = isinstance(exc, config.ConfigError)  # the person's own file or value: said plainly, a usage error
        emit.event("adopt.failed", f"adopt failed, tree restored: {exc if mine else _failed(exc)}", error=repr(exc))
        return 2 if mine else 1
    for rel in found["trees"]:
        tx.changes.append(("delete", rel + "/"))
        if not dry_run:
            shutil.rmtree(root / rel, ignore_errors=True)
    if not dry_run:
        scaffold.register(root)
    for action, rel in tx.changes:
        emit.event(f"adopt.{action}", f"  {action:<7} {rel}", path=rel, log=not dry_run)
    for rel, target, commit in found["older"]:
        emit.event("adopt.older-render", f"  set aside {rel} -> {target}: {_why(commit, found['manifest_by'])}",
                   path=rel, to=target, commit=commit, log=not dry_run)
    for rel, why in found["kept"]:
        emit.event("adopt.kept", f"  kept    {rel} — {why}", path=rel, why=why, log=not dry_run)
    for note in found["notes"]:
        emit.warn(note)
    verb = "would change" if dry_run else "changed"
    emit.result({"project": str(root), "dry_run": dry_run, "changes": [list(c) for c in tx.changes],
                 "kept": [list(k) for k in found["kept"]],
                 "older_renders": [{"path": rel, "to": target, "commit": commit} for rel, target, commit in found["older"]],
                 "legacy_renders": [{"path": rel, "to": target, "matched": commit} for rel, target, commit in found["legacy"]],
                 "notes": found["notes"]},
                f"adopt: {len(tx.changes)} path(s) {verb}, {len(found['kept'])} kept"
                + ("; nothing written (--dry-run; `dkify sync` then renders the 3.5 surfaces)" if dry_run
                   else "; review `git status`, then commit"))
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("adopt", help="migrate a dkify 3.x project (config.yaml, manifest) to 3.5 in place")
    p.add_argument("path", nargs="?", default=".", help="project root (default: the current directory)")
    p.add_argument("--dry-run", action="store_true", help="list every change; write nothing")
    p.set_defaults(fn=lambda args: adopt(Path(args.path), dry_run=args.dry_run))
