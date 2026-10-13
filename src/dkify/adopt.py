"""`dkify adopt [--dry-run] [path]`: migrate a dkify 3.x project in place (plan §7).

    .dk/config.yaml + .dk/tags.yaml  ->  .dk/config.toml (agents, attribution, jev, tags)
    .dk/manifest.json decides the rest, by hash:
      generated, pristine   deleted (skills, hooks, scripts, templates, goose recipes, …)
      generated, edited     a command body moves to .dk/overrides/commands/<name>.md (dotted
                            ids become dashed); any other edited file stays, with a note
      seeded                .dk/memory/ is kept; a pristine seed of a removed feature is deleted
      merge                 the old `dk:generated` block leaves AGENTS.md, CLAUDE.md and
                            .goosehints; dkify's old hook and MCP entries leave their settings
    .dk/.venv, .dk/dkify.sqlite*, .dk/manifest.json, config.yaml, tags.yaml   removed
then `dkify sync` renders the 3.5 surfaces. One Transaction: any failure restores the tree
(.dk/.venv is removed last, after everything else has succeeded). `--dry-run` writes nothing.
.dk/specs/, .dk/plans/, .dk/bugs/ and .dk/runs/ are never touched: no file in them is deleted or rewritten,
whatever the manifest says of it (3.x seeded a README into bugs/ and plans/). Review and commit it yourself.

The hybrid: a person wrote .dk/config.toml while the 3.x install stayed live (the manifest is still
there). Everything above still runs, but that config.toml is kept byte for byte, never overwritten:
each tag or setting config.yaml/tags.yaml carry that it lacks or states differently becomes a note.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tomllib
from pathlib import Path

from dkify import config, emit, paths, render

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


def convert_config(old: dict, tags_doc: dict, notes: list[str]) -> str:
    """The .dk/config.toml text for a 3.x config.yaml (+ tags.yaml)."""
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
    if jev_mode in MODES and jev_mode != "off":  # Jev is the jev connector now (#546): a gate plugin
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
    kept: [(rel, why)], notes}."""
    manifest_path, written = root / ".dk" / "manifest.json", root / ".dk" / "config.toml"
    hybrid = written.is_file()  # a person's config.toml beside a live 3.x install: swept like any 3.x project
    if hybrid and not manifest_path.is_file():
        raise AdoptError(f"{root} already has .dk/config.toml: it is a 3.5 project (`dkify sync`)")
    if not manifest_path.is_file() or not (hybrid or (root / ".dk" / "config.yaml").is_file()):
        raise AdoptError(f"{root} is not a dkify 3.x project (no .dk/manifest.json and .dk/config.yaml)")
    notes: list[str] = []
    out = {"writes": {}, "deletes": [], "trees": [], "kept": [], "notes": notes}
    old = _yaml(root / ".dk" / "config.yaml")
    out["config"] = convert_config(old, _yaml(root / ".dk" / "tags.yaml"), notes)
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
    entries = json.loads(manifest_path.read_text()).get("entries") or {}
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
        elif pristine:
            out["deletes"].append(rel)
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
    out["deletes"] += [rel for rel in REMOVED if (root / rel).is_file()]
    if (root / ".dk" / ".venv").is_dir():
        out["trees"].append(".dk/.venv")
    _goose_and_leftovers(root, out)
    for tag_id, tag in (live.get("tags") or {}).items():  # the config the project runs on from here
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


def adopt(root: Path, dry_run: bool = False) -> int:
    from dkify import scaffold

    root = root.resolve()
    try:
        found = plan(root)
    except (AdoptError, ValueError) as exc:  # ValueError: unreadable YAML, JSON or TOML
        emit.event("error", str(exc), log=False)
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
        emit.event("adopt.failed", f"adopt failed, tree restored: {exc if mine else repr(exc)}", error=repr(exc))
        return 2 if mine else 1
    for rel in found["trees"]:
        tx.changes.append(("delete", rel + "/"))
        if not dry_run:
            shutil.rmtree(root / rel, ignore_errors=True)
    if not dry_run:
        scaffold.register(root)
    for action, rel in tx.changes:
        emit.event(f"adopt.{action}", f"  {action:<7} {rel}", path=rel, log=not dry_run)
    for rel, why in found["kept"]:
        emit.event("adopt.kept", f"  kept    {rel} — {why}", path=rel, why=why, log=not dry_run)
    for note in found["notes"]:
        emit.warn(note)
    verb = "would change" if dry_run else "changed"
    emit.result({"project": str(root), "dry_run": dry_run, "changes": [list(c) for c in tx.changes],
                 "kept": [list(k) for k in found["kept"]], "notes": found["notes"]},
                f"adopt: {len(tx.changes)} path(s) {verb}, {len(found['kept'])} kept"
                + ("; nothing written (--dry-run; `dkify sync` then renders the 3.5 surfaces)" if dry_run
                   else "; review `git status`, then commit"))
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("adopt", help="migrate a dkify 3.x project (config.yaml, manifest) to 3.5 in place")
    p.add_argument("path", nargs="?", default=".", help="project root (default: the current directory)")
    p.add_argument("--dry-run", action="store_true", help="list every change; write nothing")
    p.set_defaults(fn=lambda args: adopt(Path(args.path), dry_run=args.dry_run))
