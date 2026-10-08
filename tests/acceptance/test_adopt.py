"""`dkify adopt`: a hand-built dkify 3.x project becomes a 3.5 one in place (plan §7)."""

from __future__ import annotations

import hashlib
import json
import shutil
import tomllib
from pathlib import Path

import pytest

from conftest import git, snapshot

OLD_BLOCK = ("<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->\n"
             "# dkify\n\nold 3.x block\n<!-- dk:generated:end -->\n")
CONFIG_YAML = """\
name: legacy
ai: [claude, codex, goose]
version: 3.0.0rc4
attribution: dkify
mesh: {mode: on-http}
jev: {mode: shadow, model: ~typesafe/jev-latest}
"""
TAGS_YAML = """\
version: 1
tags:
  - id: NOLOG
    title: No secrets in logs
    severity: error
    active: true
    scope: {include: ["src/**/*.py"]}
    enforce:
      - kind: grep
        pattern: 'log\\(.*token'
        must: absent
        message: a token reaches a log call
    guidance: |
      Redact before
      logging.
  - id: TYPED
    title: Strict typing
    active: false
    enforce:
      - kind: command
        run: "mypy --strict src/"
        must_exit: 0
budgets:
  - id: SPEND
    title: Spend ceilings
"""
PRISTINE = {
    ".claude/skills/dk-plan/SKILL.md": '---\nname: "dk-plan"\ndescription: "Plan."\n---\n\nold plan body\n',
    ".codex/skills/dk-plan/SKILL.md": '---\nname: "dk-plan"\ndescription: "Plan."\n---\n\nold plan body\n',
    ".claude/hooks/plan-before-edit.sh": "#!/bin/sh\nexit 0\n",
    ".dk/scripts/bash/common.sh": "#!/bin/sh\n",
    ".goose/recipes/dk-plan.yaml": "title: plan\n",
}
EDITED = {  # rel -> (as 3.x wrote it, as the project edited it)
    ".claude/skills/dk-specify/SKILL.md": ('---\nname: "dk-specify"\ndescription: "Spec."\n---\n\nbody\n',
                                           '---\nname: "dk-specify"\ndescription: "Spec."\n---\n\nOUR SPECIFY RULES\n'),
    ".claude/skills/dk.acme.deploy/SKILL.md": ('---\nname: "dk.acme.deploy"\ndescription: "Deploy."\n---\n\nx\n',
                                               '---\nname: "dk.acme.deploy"\ndescription: "Deploy."\n---\n\nOUR DEPLOY\n'),
    ".dk/templates/plan-template.md": ("# Plan\n", "# Plan, our way\n"),
}
SEEDED = {".dk/memory/principles.md": ("# Principles\n", "# Principles\n\nOurs.\n"),
          ".dk/gates.yaml": ("gates: []\n", "gates: []\n"), ".dk/tags.yaml": (TAGS_YAML, TAGS_YAML)}
USER_HOOK = {"type": "command", "command": "./scripts/fmt.sh"}
SETTINGS = {"permissions": {"allow": ["Bash(make:*)"]}, "hooks": {
    "PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": ".claude/hooks/plan-before-edit.sh"}]}],
    "PostToolUse": [{"matcher": "Edit", "hooks": [USER_HOOK]}]}}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def build_3x(root: Path) -> Path:
    files = {".dk/config.yaml": CONFIG_YAML, "AGENTS.md": "# Team rules\n\nOurs.\n\n" + OLD_BLOCK,
             "CLAUDE.md": "@AGENTS.md\n\n" + OLD_BLOCK, ".goosehints": OLD_BLOCK,
             ".claude/settings.json": json.dumps(SETTINGS, indent=2) + "\n",
             ".dk/specs/001-auth/spec.md": "# spec\n", ".dk/dkify.sqlite": "SQLite format 3\0",
             ".dk/.venv/bin/python": "#!/bin/sh\n", ".github/workflows/ci.yml": "name: ci\n", **PRISTINE}
    entries = {rel: {"class": "generated", "owner": "core", "sha256": sha(text)} for rel, text in PRISTINE.items()}
    for rel, (written, edited) in EDITED.items():
        files[rel] = edited
        entries[rel] = {"class": "generated", "owner": "core", "sha256": sha(written)}
    for rel, (written, edited) in SEEDED.items():
        files[rel] = edited
        entries[rel] = {"class": "seeded", "owner": "core", "sha256": sha(written)}
    for rel in ("AGENTS.md", "CLAUDE.md", ".goosehints", ".claude/settings.json"):
        entries[rel] = {"class": "merge", "owner": "core", "sha256": "contrib:x"}
    entries[".github/workflows/ci.yml"] = {"class": "generated", "owner": "core", "sha256": sha("name: ci\n")}
    files[".dk/manifest.json"] = json.dumps({"schema": 1, "dkify_version": "3.0.0rc4", "entries": entries})
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "3.x")
    return root


@pytest.fixture
def legacy(tmp_path: Path) -> Path:
    return build_3x(tmp_path / "legacy")


def test_dry_run_lists_and_writes_nothing(dk, legacy):
    before = snapshot(legacy)
    res = dk.ok("--json", "adopt", "--dry-run", cwd=legacy)
    assert snapshot(legacy) == before
    changes = {tuple(c) for c in res.result()["changes"]}
    assert ("create", ".dk/config.toml") in changes and ("delete", ".dk/.venv/") in changes
    # an edited copy of a command 3.5 ships is set aside, never made a live override
    assert ("create", ".dk/adopt-review/commands/dk-specify.md") in changes
    assert ("delete", ".claude/skills/dk-plan/SKILL.md") in changes


def test_adopt_migrates_in_place(dk, legacy):
    dk.ok("adopt", cwd=legacy)
    cfg = tomllib.loads((legacy / ".dk/config.toml").read_text())
    assert cfg["agents"] == ["claude", "codex"] and cfg["attribution"] == "dkify" and cfg["gates"]["plugins"] == ["jev"]
    assert cfg["tags"]["NOLOG"]["enforce"] == [{"grep": "log\\(.*token", "must": "absent",
                                                "message": "a token reaches a log call"}]
    assert cfg["tags"]["NOLOG"]["fix"] == "Redact before logging." and cfg["tags"]["TYPED"]["active"] is False
    # edited command bodies became overrides (dotted ids dashed); sync rendered them
    assert "OUR SPECIFY RULES" in (legacy / ".dk/adopt-review/commands/dk-specify.md").read_text()
    assert not (legacy / ".dk/overrides/commands/dk-specify.md").exists()
    deploy = (legacy / ".dk/overrides/commands/dk-acme-deploy.md").read_text()
    assert 'name: "dk-acme-deploy"' in deploy and "OUR DEPLOY" in deploy
    assert "OUR SPECIFY RULES" not in (legacy / ".claude/skills/dk-specify/SKILL.md").read_text()  # 3.5 body
    assert (legacy / ".agents/skills/dk-acme-deploy/SKILL.md").is_file()
    assert not (legacy / ".claude/skills/dk.acme.deploy").exists()
    # pristine generated copies, 3.x machinery and goose are gone; edits and project files stay
    for rel in (*[r for r in PRISTINE if not r.startswith(".claude/skills/")], ".dk/gates.yaml", ".dk/tags.yaml", ".dk/manifest.json", ".dk/config.yaml",
                ".dk/dkify.sqlite", ".dk/.venv", ".goosehints", ".codex/skills"):
        assert not (legacy / rel).exists(), rel
    assert "old plan body" not in (legacy / ".claude/skills/dk-plan/SKILL.md").read_text()  # 3.5's render
    assert (legacy / ".dk/templates/plan-template.md").read_text() == "# Plan, our way\n"
    assert (legacy / ".dk/memory/principles.md").read_text() == "# Principles\n\nOurs.\n"
    assert (legacy / ".dk/specs/001-auth/spec.md").is_file() and (legacy / ".github/workflows/ci.yml").is_file()
    assert (legacy / ".github/workflows/dk.yml").is_file()
    agents = (legacy / "AGENTS.md").read_text()
    assert "Ours." in agents and "old 3.x block" not in agents and "<!-- dk:generated:start -->" in agents
    assert "old 3.x block" not in (legacy / "CLAUDE.md").read_text()
    settings = json.loads((legacy / ".claude/settings.json").read_text())
    assert settings["permissions"] and settings["hooks"] == {"PostToolUse": [{"matcher": "Edit", "hooks": [USER_HOOK]}]}
    dk.ok("sync", "--check", cwd=legacy)
    dk.ok("tag", "list", cwd=legacy)
    assert dk("adopt", cwd=legacy).returncode == 2  # already 3.5


def test_adopt_failure_restores_the_tree(dk, legacy):
    before = snapshot(legacy)
    res = dk("adopt", cwd=legacy, env={"DKIFY_FAULT": "sync"})
    assert res.returncode == 1 and "tree restored" in res.stdout
    assert snapshot(legacy) == before


def test_not_a_3x_project_is_a_usage_error(dk, tmp_path):
    (tmp_path / "plain").mkdir()
    assert dk("adopt", cwd=tmp_path / "plain").returncode == 2


OLD_DKIFY = Path("/Users/nick/Code/dkify")


@pytest.mark.skipif(not (OLD_DKIFY / ".dk" / "manifest.json").is_file(), reason="the 3.x dkify checkout is not here")
def test_dry_run_on_a_copy_of_the_real_3x_dkify(dk, tmp_path):
    """Read-only on the real tree: copy its .dk/ (no .venv) and the files its manifest lists."""
    copy = tmp_path / "old-dkify"
    shutil.copytree(OLD_DKIFY / ".dk", copy / ".dk", symlinks=True, ignore=shutil.ignore_patterns(".venv", "runs"))
    (copy / ".dk" / ".venv").mkdir()
    for rel in json.loads((OLD_DKIFY / ".dk/manifest.json").read_text())["entries"]:
        src = OLD_DKIFY / rel
        if src.is_file() and not rel.startswith(".dk/"):
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, copy / rel)
    before = snapshot(copy)
    res = dk.ok("--json", "adopt", "--dry-run", cwd=copy)
    assert snapshot(copy) == before
    out = res.result()
    assert ("create", ".dk/config.toml") in {tuple(c) for c in out["changes"]}


def test_project_memory_survives_even_when_3x_called_it_generated(dk, legacy):
    """dk-harnesses: 3.x listed .dk/memory/attribution.md as a pristine *generated* file, so
    adopt deleted the very rule the commit trailer and the ATTRB check read."""
    rule = "# Attribution\n\nAuthor: Dkify by Data Kinetic <dkify@datakinetic.com>\n"
    (legacy / ".dk/memory/attribution.md").write_text(rule)
    manifest = json.loads((legacy / ".dk/manifest.json").read_text())
    manifest["entries"][".dk/memory/attribution.md"] = {"class": "generated", "owner": "core", "sha256": sha(rule)}
    (legacy / ".dk/manifest.json").write_text(json.dumps(manifest))
    dk.ok("adopt", cwd=legacy)
    assert (legacy / ".dk/memory/attribution.md").read_text() == rule


def _with(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "more 3.x")


def test_goose_leaves_cleanly_and_3x_leftovers_are_listed_not_deleted(dk, legacy):
    """#551: say goose is gone; drop an emptied .goose/ and its .gitignore lines; list (never delete)
    3.x machinery 3.5 does not read, since some of it is run history."""
    _with(legacy, {".gitignore": ".goose/slash-commands.yaml\nnode_modules/\n",
                   ".dk/distributor/state.json": "{}\n", ".dk/.upgrade-backup/000/AGENTS.md": "old\n"})
    out = dk.ok("adopt", cwd=legacy)
    text = out.stdout + out.stderr
    assert "goose is not supported in 3.5" in text
    assert not (legacy / ".goose").exists()
    ignore = (legacy / ".gitignore").read_text()
    assert ".goose" not in ignore and "node_modules/" in ignore
    for rel in (".dk/distributor", ".dk/.upgrade-backup"):
        assert (legacy / rel).exists() and f"kept    {rel}" in text, rel


def test_a_goose_file_the_user_keeps_keeps_its_ignore_line(dk, legacy):
    _with(legacy, {".gitignore": ".goose/\n", ".goose/mine.yaml": "title: mine\n"})
    dk.ok("adopt", cwd=legacy)
    assert (legacy / ".goose" / "mine.yaml").is_file() and ".goose/" in (legacy / ".gitignore").read_text()
