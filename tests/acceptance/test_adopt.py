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
GATES_YAML = 'gates:\n  - name: jev\n    command: "python3 .dk/scripts/typesafe/jev_gate.py"\n'  # 3.x ran Jev as a gate row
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
          ".dk/gates.yaml": (GATES_YAML, GATES_YAML), ".dk/tags.yaml": (TAGS_YAML, TAGS_YAML)}
USER_HOOK = {"type": "command", "command": "./scripts/fmt.sh"}
SETTINGS = {"permissions": {"allow": ["Bash(make:*)"]}, "hooks": {
    "PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": ".claude/hooks/plan-before-edit.sh"}]}],
    "PostToolUse": [{"matcher": "Edit", "hooks": [USER_HOOK]}]}}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def build_3x(root: Path, more_entries: dict | None = None, more_files: dict | None = None) -> Path:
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
    entries.update(more_entries or {})
    files.update(more_files or {})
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


ACTIONS = ("create", "write", "delete")  # what scaffold.Transaction records


def _change_lines(stdout: str) -> list[str]:
    return [line for line in stdout.splitlines() if line.startswith("  ") and line[2:].split(" ", 1)[0] in ACTIONS]


def _change_events(res) -> list[tuple[str, str]]:
    return [(e["event"].rsplit(".", 1)[1], e["path"]) for e in res.events()
            if "path" in e and e["event"].rsplit(".", 1)[1] in ACTIONS]


def test_a_real_adopt_reports_each_change_once(dk, legacy, tmp_path):
    """A real adopt printed every change line twice (221 lines for 111 changes, 2026-10-08): `_sync` listed the
    caller's whole transaction although adopt passed quiet=True, then adopt listed it again. --dry-run never syncs.
    The transaction itself also held AGENTS.md twice (adopt's write, then sync's) and each replaced 3.x skill
    as a delete AND a create: one entry per path now, its net effect."""
    as_json = dk.ok("--json", "adopt", cwd=build_3x(tmp_path / "twin"))
    changes = [tuple(c) for c in as_json.result()["changes"]]
    assert len(changes) > 20 and len({rel for _, rel in changes}) == len(changes)
    assert {("write", "AGENTS.md"), ("write", ".claude/skills/dk-plan/SKILL.md")} <= set(changes)
    assert sorted(_change_events(as_json)) == sorted(changes)  # each event once, every one an adopt.* event
    assert {e["event"].split(".")[0] for e in as_json.events() if "path" in e} == {"adopt"}
    human = dk.ok("adopt", cwd=legacy).stdout
    assert sorted(_change_lines(human)) == sorted(f"  {action:<7} {rel}" for action, rel in changes)
    assert f"adopt: {len(changes)} path(s) changed" in human


def test_init_and_sync_list_each_change_once(dk, tmp_path):
    """Checked beside adopt's double print: init's and sync's listings were already single, and stay so."""
    (root := tmp_path / "fresh").mkdir()
    git(root, "init", "-q", "-b", "main")
    init = dk.ok("--json", "init", "--agents", "claude", cwd=root)
    listed = _change_events(init)
    assert len(listed) > 20 and len({rel for _, rel in listed}) == len(listed)
    (root / "AGENTS.md").unlink()
    (root / ".claude/skills/dk-plan/SKILL.md").unlink()
    synced = dk.ok("sync", cwd=root).stdout
    assert sorted(_change_lines(synced)) == ["  create  .claude/skills/dk-plan/SKILL.md", "  create  AGENTS.md"]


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


def _listed(root: Path, kind: str, files: dict[str, str]) -> None:
    """Files 3.x wrote and the project never changed: on disk, and in the manifest by hash."""
    manifest = json.loads((root / ".dk/manifest.json").read_text())
    manifest["entries"] |= {rel: {"class": kind, "owner": "core", "sha256": sha(text)} for rel, text in files.items()}
    _with(root, {**files, ".dk/manifest.json": json.dumps(manifest)})


def test_bugs_plans_specs_and_runs_are_never_touched(dk, legacy):
    """The module's own contract. 3.x seeded a README into .dk/bugs/ and .dk/plans/ and listed both in its
    manifest; pristine, adopt deleted them, and a .dk/bugs/ holding nothing else went with its README
    (dk-web-v3, 2026-10-08)."""
    seeds = {".dk/bugs/README.md": "# Bugs\n", ".dk/plans/README.md": "# Plans\n"}
    other = {".dk/specs/001-auth/checklist.md": "# checklist\n", ".dk/runs/README.md": "# runs\n"}
    _listed(legacy, "seeded", seeds)
    _listed(legacy, "generated", other)  # whatever class the manifest gives them
    dry = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    touched = [rel for _, rel in dry["changes"] if rel.startswith((".dk/bugs/", ".dk/plans/", ".dk/specs/", ".dk/runs/"))]
    assert not touched, touched
    dk.ok("adopt", cwd=legacy)
    for rel, text in {**seeds, **other}.items():
        assert (legacy / rel).read_text() == text, rel


def test_kept_names_only_what_the_run_leaves_behind(dk, legacy):
    """adopt listed .dk/scripts, .dk/commands, .dk/gates.yaml, … as "kept … delete it once you no longer need
    its history" in the same run that deleted every file in them (dk-web-v3: five directories, all gone)."""
    _listed(legacy, "generated", {".dk/commands/dk-plan.md": "plan\n", ".dk/pipelines/default.yaml": "steps: []\n",
                                  ".dk/store/schema.sql": "-- 3.x\n"})
    _with(legacy, {".dk/pipelines/ours.yaml": "steps: [ours]\n", ".dk/distributor/state.json": "{}\n"})
    (legacy / ".dk/store/cache").mkdir()  # an empty directory: nothing deletes it, so .dk/store stays
    (legacy / ".dk/telemetry").mkdir()
    (legacy / ".dk/telemetry/up").symlink_to("..")  # a link is a leaf that stays, never a directory to walk
    locked = legacy / ".dk/supervisor-runs/root-owned"  # e.g. a container's: it cannot be read, so it stays
    locked.mkdir(parents=True)
    locked.chmod(0)
    try:
        dry = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
        real = dk.ok("--json", "adopt", cwd=legacy).result()
    finally:
        locked.chmod(0o755)
    assert dry["kept"] == real["kept"]
    kept = {rel for rel, _ in real["kept"]}
    gone = sorted(rel for rel in kept if not (legacy / rel).exists())
    assert not gone, f"reported as kept, removed by the same run: {gone}"
    # every file in them was 3.x's and pristine: deleted, and the emptied directory with its last file
    for rel in (".dk/scripts", ".dk/commands", ".dk/gates.yaml"):
        assert rel not in kept and not (legacy / rel).exists(), rel
    # an edited template, a file 3.x never listed, the empty directory, the link, the unreadable directory,
    # a directory 3.x never listed
    for rel in (".dk/templates", ".dk/pipelines", ".dk/store", ".dk/telemetry", ".dk/supervisor-runs", ".dk/distributor"):
        assert rel in kept and (legacy / rel).exists(), rel


# ----------------------------------------------------------------------------- what 3.x really ran
# dk-web-v3's move to 3.7.2 (2026-10-08), defects 4, 6 and 7: adopt converted the 3.x files word for word and
# said nothing where 3.5 reads them differently, or where 3.x itself had not been running what they name.

SPARSE = "_dk: {schema: dk.layered.v1, mode: sparse, inherit: defaults}\n"  # 3.x: packaged gate rows, then these
JEV_OFF = [("gates:\n  - name: jev\n    enabled: false\n" + SPARSE, "switched off"),
           ("gates:\n  - name: lint\n    command: make lint\n", ".dk/gates.yaml has no jev gate"),
           (None, "there is no .dk/gates.yaml")]


@pytest.mark.parametrize("gates_yaml, why", JEV_OFF, ids=["enabled: false", "no jev row", "no gates.yaml"])
def test_jev_is_not_carried_when_3x_never_ran_its_gate(dk, legacy, gates_yaml, why):
    """Defect 6. `jev.mode: shadow` is 3.x's default; Jev ran only as a row of .dk/gates.yaml. With the row off,
    adopt still wrote [gates] plugins = ["jev"], a plugin the project never installed: every `task verify` fails."""
    if gates_yaml is None:
        git(legacy, "rm", "-q", ".dk/gates.yaml")
    _with(legacy, {".dk/gates.yaml": gates_yaml} if gates_yaml else {})
    out = dk.ok("--json", "adopt", cwd=legacy).result()
    assert "gates" not in tomllib.loads((legacy / ".dk/config.toml").read_text())
    note = next(n for n in out["notes"] if n.startswith("jev mode shadow"))
    assert "not carried" in note and why in note and "dkify plugin add jev" in note
    assert gates_yaml is not None or "gates.yaml has" not in note  # a missing file is not one without the row


def test_a_sparse_gates_yaml_inherits_the_packaged_jev_row(dk, legacy):
    _with(legacy, {".dk/gates.yaml": "gates:\n  - name: ruff\n    enabled: false\n" + SPARSE})
    dk.ok("adopt", cwd=legacy)
    assert tomllib.loads((legacy / ".dk/config.toml").read_text())["gates"]["plugins"] == ["jev"]


UNSCOPED = TAGS_YAML.replace("    active: false\n", "    active: true\n")  # TYPED: a command, no scope


def test_an_unscoped_command_tag_leaving_the_edit_hook_is_a_note(dk, legacy):
    """Defect 4. 3.x ran an unscoped `command` check on every edit; 3.5's tag-gate runs one only for a tag with
    scope.include. adopt converted the tag unchanged and said nothing, so the check left the edit hook unseen."""
    assert not [n for n in dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()["notes"] if "every edit" in n]  # TYPED is off
    _with(legacy, {".dk/tags.yaml": UNSCOPED})
    notes = [n for n in dk.ok("--json", "adopt", cwd=legacy).result()["notes"] if "every edit" in n]
    assert len(notes) == 1 and notes[0].startswith("tag TYPED:") and 'scope = { include = ["**"] }' in notes[0]
    assert "dkify tag check" in notes[0] and "NOLOG" not in notes[0]  # NOLOG is a grep with a scope: unchanged
    assert "scope" not in tomllib.loads((legacy / ".dk/config.toml").read_text())["tags"]["TYPED"]  # said, not decided


def test_the_hybrid_gets_the_note_unless_its_config_already_scopes_the_tag(dk, legacy):
    typed = '[tags.TYPED]\ntitle = "Strict typing"\nenforce = [{ command = "mypy --strict src/", must_exit = 0 }]\n'
    _with(legacy, {".dk/tags.yaml": UNSCOPED, ".dk/config.toml": HAND_TOML + "\n" + typed})
    assert [n for n in dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()["notes"] if "every edit" in n]
    _with(legacy, {".dk/config.toml": HAND_TOML + "\n" + typed + 'scope = { include = ["**"] }\n'})
    assert not [n for n in dk.ok("--json", "adopt", cwd=legacy).result()["notes"] if "every edit" in n]


OLDER = '---\nname: "lessons-learned"\ndescription: "Lessons."\n---\n\nthe 2.0.1 body\n'
NEWER = OLDER.replace("2.0.1", "3.0")


def _older(tmp_path: Path, rel: str, older_rel: str | None = None, key: str = "sha256") -> Path:
    """A 3.x project whose `rel` holds OLDER, which an earlier manifest recorded (for `older_rel`, under `key`)
    and the last one, after an upgrade that never rewrote the file, does not."""
    legacy = build_3x(tmp_path / "legacy", {(older_rel or rel): {"class": "generated", "owner": "core", key: sha(OLDER)}},
                      {rel: OLDER})
    manifest = json.loads((legacy / ".dk/manifest.json").read_text())
    manifest["entries"][older_rel or rel] = {"class": "generated", "owner": "core", "sha256": sha(NEWER)}
    manifest["entries"][rel] = {"class": "generated", "owner": "core", "sha256": sha(NEWER)}
    _with(legacy, {".dk/manifest.json": json.dumps(manifest)})
    return legacy


def test_an_older_dkify_render_is_set_aside_and_named_never_quietly_deleted(dk, tmp_path):
    """Defect 7. dk-web-v3's lessons-learned skill was dkify 2.0.1's render: 3.0 recorded its own hash in the
    manifest and never rewrote the file. adopt compared it with that hash alone and called it "edited". The
    manifest's history says dkify wrote it, but up to 3.0.0rc1 init and `pack add` recorded what they found on
    disk, an edit included: so it is set aside, never deleted, and adopt says which render it matched."""
    rel = ".claude/skills/lessons-learned/SKILL.md"
    legacy = _older(tmp_path, rel)
    commit = git(legacy, "log", "--format=%h", "-1", "HEAD~1").strip()  # the manifest that recorded OLDER
    target = f".dk/adopt-review/{rel}"
    plan = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    assert ["delete", rel] in plan["changes"] and ["create", target] in plan["changes"]
    assert plan["older_renders"] == [{"path": rel, "to": target, "commit": commit}]
    assert rel not in {kept for kept, _ in plan["kept"]} and not (legacy / target).exists()  # dry run
    assert any("set aside in .dk/adopt-review/" in n for n in plan["notes"])
    human = dk.ok("adopt", "--dry-run", cwd=legacy)
    assert f"set aside {rel} -> {target}: matched dkify's render from {commit}" in human.stdout + human.stderr
    dk.ok("adopt", cwd=legacy)
    assert (legacy / target).read_text() == OLDER  # the bytes, kept for a person
    assert "the 2.0.1 body" not in (legacy / rel).read_text()  # 3.5's render now
    assert (legacy / ".dk/adopt-review/commands/dk-specify.md").is_file()  # a file no manifest recorded is still an edit


@pytest.mark.parametrize("older_rel, key", [(".claude/skills/other/SKILL.md", "sha256"), (None, "source_sha256")],
                         ids=["another path", "another key"])
def test_an_older_hash_counts_only_as_this_paths_render(dk, tmp_path, older_rel, key):
    """The hash string anywhere in an old manifest is no proof: only the entry for this same path, its sha256."""
    rel = ".dk/templates/spec-template.md"
    legacy = _older(tmp_path, rel, older_rel, key)
    plan = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    assert plan["older_renders"] == [] and not [c for c in plan["changes"] if c[1] == rel]
    assert rel in {kept for kept, _ in plan["kept"]}
    dk.ok("adopt", cwd=legacy)
    assert (legacy / rel).read_text() == OLDER


def _manifest_by(legacy: Path, version: str | None) -> Path:
    manifest = json.loads((legacy / ".dk/manifest.json").read_text())
    if version is None:
        del manifest["dkify_version"]
    else:
        manifest["dkify_version"] = version
    _with(legacy, {".dk/manifest.json": json.dumps(manifest)})
    return legacy


@pytest.mark.parametrize("version", ["3.0.0rc1", "2.6.0", None, "3.0.0-dev"])
def test_a_manifest_up_to_rc1_proves_no_file_pristine_so_adopt_sets_it_aside(dk, legacy, version):
    """dkify <= 3.0.0rc1 recorded the hash of what init and `pack add` found on disk (fixed in rc2, 3.x 4037f0ee): a
    file a person edited first can match the CURRENT manifest. With such a manifest (or no version to tell), a
    "pristine" generated file is set aside in .dk/adopt-review/ and named, never deleted."""
    _manifest_by(legacy, version)
    script, skill = ".claude/hooks/plan-before-edit.sh", ".claude/skills/dk-plan/SKILL.md"
    plan = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    aside = {o["path"]: o for o in plan["older_renders"]}
    assert aside[script] == {"path": script, "to": f".dk/adopt-review/{script}", "commit": None}
    # skills, hooks, scripts, goose recipes, and seeds (gates.yaml): every class the rc1 bug could record; memory stays
    assert set(aside) == set(PRISTINE) | {".dk/gates.yaml"}
    assert aside[".dk/gates.yaml"]["to"] == ".dk/adopt-review/.dk/gates.yaml"
    assert ["create", f".dk/adopt-review/{script}"] in plan["changes"] and not (legacy / ".dk/adopt-review").exists()
    assert any("set aside in .dk/adopt-review/, not deleted" in n for n in plan["notes"])
    human = dk.ok("adopt", "--dry-run", cwd=legacy)
    assert f"set aside {script} -> .dk/adopt-review/{script}: matched a manifest" in human.stdout
    dk.ok("adopt", cwd=legacy)
    assert (legacy / f".dk/adopt-review/{script}").read_text() == PRISTINE[script] and not (legacy / script).exists()
    assert (legacy / f".dk/adopt-review/{skill}").read_text() == PRISTINE[skill]
    assert (legacy / ".dk/adopt-review/.dk/gates.yaml").read_text() == GATES_YAML and not (legacy / ".dk/gates.yaml").exists()
    assert (legacy / ".dk/memory/principles.md").is_file()
    assert "old plan body" not in (legacy / skill).read_text()  # 3.5's render took its place
    assert not (legacy / ".dk/manifest.json").exists() and (legacy / ".dk/specs/001-auth/spec.md").is_file()


def test_a_manifest_from_rc2_on_still_deletes_what_it_proves_pristine(dk, legacy):
    _manifest_by(legacy, "3.0.0rc2")
    plan = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    assert plan["older_renders"] == [] and ["delete", ".claude/hooks/plan-before-edit.sh"] in plan["changes"]
    assert ["delete", ".dk/gates.yaml"] in plan["changes"]  # a pristine seed, proven so


# ----------------------------------------------------------------------------- the hybrid
# dk-web-v3, 2026-10-08: its owner wrote .dk/config.toml by hand while the machine's dkify stayed 3.0,
# and 3.0 kept rendering. `adopt` said "it is a 3.5 project (`dkify sync`)"; `sync` died on the 3.x block.

HAND_TOML = """\
# Written by a person on 2026-09-29, beside a live 3.x install.
agents = ["claude"]

[tags.NOLOG]
title = "No secrets in logs"
severity = "warn"
active = true
enforce = [{ grep = 'log\\(.*token', must = "absent", message = "a token reaches a log call" }]
"""
ALREADY_3_5 = "already has .dk/config.toml: it is a 3.5 project (`dkify sync`)"


@pytest.fixture
def hybrid(legacy: Path) -> Path:
    _with(legacy, {".dk/config.toml": HAND_TOML})
    return legacy


def test_a_hand_written_config_toml_beside_a_3x_install_is_adopted_and_kept(dk, hybrid):
    """Planted violation: on 5f46d03d this exits 2 with ALREADY_3_5, and everything adopt removes stays."""
    out = dk.ok("--json", "adopt", cwd=hybrid).result()
    assert (hybrid / ".dk/config.toml").read_text() == HAND_TOML  # a config a person wrote is never overwritten
    assert ".dk/config.toml" not in {rel for _, rel in out["changes"]}
    for rel in (".dk/manifest.json", ".dk/config.yaml", ".dk/tags.yaml", ".dk/dkify.sqlite", ".dk/.venv", ".goosehints",
                ".claude/hooks/plan-before-edit.sh", ".dk/scripts/bash/common.sh", ".codex/skills"):
        assert not (hybrid / rel).exists(), rel
    agents = (hybrid / "AGENTS.md").read_text()
    assert agents.startswith("# Team rules\n\nOurs.\n") and "old 3.x block" not in agents
    assert "<!-- dk:generated:start -->" in agents and "old 3.x block" not in (hybrid / "CLAUDE.md").read_text()
    assert "OUR SPECIFY RULES" in (hybrid / ".dk/adopt-review/commands/dk-specify.md").read_text()
    # every tag or setting 3.x's files carry that the kept config lacks or states differently, as TOML to carry over
    notes = "\n".join(out["notes"])
    for carried in ('agents: 3.x has ["claude", "codex"], .dk/config.toml has ["claude"]', 'attribution = "dkify"',
                    '[gates]\nplugins = ["jev"]', 'tags.NOLOG.severity: 3.x has "error", .dk/config.toml has "warn"',
                    '[tags.NOLOG.scope]\ninclude = ["src/**/*.py"]', 'tags.NOLOG.fix = "Redact before logging."',
                    '[tags.TYPED]\ntitle = "Strict typing"', 'enforce = [{ command = "mypy --strict src/", must_exit = 0 }]'):
        assert carried in notes, carried
    assert "tags.NOLOG.title" not in notes and "tags.NOLOG.enforce" not in notes  # what already agrees is not a note
    dk.ok("sync", "--check", cwd=hybrid)
    dk.ok("tag", "list", cwd=hybrid)
    again = dk("adopt", cwd=hybrid)  # the 3.x install is gone: now it is the 3.5 project the message says
    assert again.returncode == 2 and ALREADY_3_5 in again.stdout


def test_the_hybrid_dry_run_lists_the_same_plan_and_writes_nothing(dk, hybrid):
    before = snapshot(hybrid, skip=(".git/",))
    dry = dk.ok("--json", "adopt", "--dry-run", cwd=hybrid).result()
    assert snapshot(hybrid, skip=(".git/",)) == before
    planned = {tuple(c) for c in dry["changes"]}
    assert ("delete", ".dk/manifest.json") in planned and ("delete", ".claude/skills/dk-plan/SKILL.md") in planned
    assert ".dk/config.toml" not in {rel for _, rel in planned}
    real = dk.ok("--json", "adopt", cwd=hybrid).result()
    done = {tuple(c) for c in real["changes"]}
    # the real run adds only what sync then renders; a 3.x skill the plan deletes and sync renders again is a write
    assert planned - {("delete", rel) for action, rel in done if action == "write"} <= done
    assert {rel for _, rel in planned} <= {rel for _, rel in done}
    assert dry["notes"] == real["notes"] and dry["kept"] == real["kept"]


def test_a_hybrid_adopt_that_fails_restores_the_tree(dk, hybrid):
    before = snapshot(hybrid)
    res = dk("adopt", cwd=hybrid, env={"DKIFY_FAULT": "sync"})
    assert res.returncode == 1 and "tree restored" in res.stdout
    assert snapshot(hybrid) == before and (hybrid / ".dk/config.toml").read_text() == HAND_TOML


def test_config_toml_without_a_3x_manifest_keeps_its_message(dk, tmp_path):
    """Not a hybrid: no manifest means no 3.x install to sweep, with or without a stray config.yaml."""
    root = tmp_path / "plain"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk/config.toml").write_text('agents = ["claude"]\n')
    for extra in (None, CONFIG_YAML):
        if extra:
            (root / ".dk/config.yaml").write_text(extra)
        res = dk("adopt", cwd=root)
        assert res.returncode == 2 and ALREADY_3_5 in res.stdout, res.stdout


def test_a_kept_config_that_does_not_parse_is_named(dk, hybrid):
    (hybrid / ".dk/config.toml").write_text("agents = [\n")
    before = snapshot(hybrid)
    res = dk("adopt", cwd=hybrid)
    assert res.returncode == 2 and ".dk/config.toml does not parse" in res.stdout and snapshot(hybrid) == before


def test_sync_refuses_beside_a_live_3x_install_and_names_adopt(dk, hybrid):
    """Planted violation: on 5f46d03d `sync` here is IndexError('list index out of range'). Rendering 3.5
    beside 3.x's hooks and skills is the half-migration only `adopt` finishes, so sync names it instead."""
    dk.setup()
    before = snapshot(hybrid)
    for args in (("sync",), ("sync", "--check")):
        res = dk(*args, cwd=hybrid)
        assert res.returncode == 1 and "IndexError" not in res.stdout, res.stdout
        assert ".dk/manifest.json" in res.stdout and "`dkify adopt`" in res.stdout
    assert snapshot(hybrid) == before


def test_init_on_a_3x_project_still_fails_restored_and_now_says_why(dk, legacy):
    """A pure 3.x project: `init` failed before too, by the same crash. It still writes nothing, and now refuses
    up front (a usage error, even with --force): the hybrid it would start is what crashed in #608."""
    dk.setup()
    before = snapshot(legacy)
    for args in (("init",), ("init", "--force")):
        res = dk(*args, cwd=legacy)
        assert res.returncode == 2 and snapshot(legacy) == before, res.stdout
        assert "`dkify adopt`" in res.stdout and "list index out of range" not in res.stdout


STRAY = "`rm .dk/manifest.json`), then run `dkify init`"


@pytest.mark.parametrize("files, says", [
    (("config.yaml", "manifest.json"), "run `dkify adopt` there"),
    (("config.toml", "manifest.json"), "run `dkify adopt` there"),  # the hybrid
    (("manifest.json",), STRAY),  # nothing for adopt to read: init and adopt both refused it, a strand
    (("config.yaml",), None),  # no manifest: adopt has nothing to sweep, init is the way
], ids=["3.x", "hybrid", "stray manifest", "config.yaml alone"])
def test_init_tasks_and_adopt_agree_on_every_3x_shape(dk, tmp_path, files, says):
    """init and the "not inside a dkify project" message point at adopt only when adopt would take the tree."""
    dk.setup()
    root = tmp_path / "old"
    (root / ".dk").mkdir(parents=True)
    (root / "src").mkdir()
    for name in files:
        (root / ".dk" / name).write_text({"manifest.json": '{"entries": {}}', "config.toml": 'agents = ["claude"]'}
                                         .get(name, "ai: [claude]") + "\n")
    init = dk("init", "--agents", "claude", cwd=root)
    adopt = dk("adopt", "--dry-run", cwd=root)
    tasks = dk("tasks", cwd=root / "src")
    if says is None:
        assert init.returncode == 0 and adopt.returncode == 2 and "dkify adopt" not in init.stdout
        return
    assert init.returncode == 2 and says in init.stdout and not (root / ".claude").exists(), init.stdout
    if "manifest.json" in files and len(files) == 1:
        assert adopt.returncode == 2 and STRAY in adopt.stdout and STRAY in tasks.stdout
        (root / ".dk/manifest.json").unlink()  # the named fix works
        dk.ok("init", "--agents", "claude", cwd=root)
    else:
        assert adopt.returncode == 0, adopt.stdout
        if "config.toml" not in files:  # the hybrid is a project already: tasks runs there
            assert tasks.returncode == 2 and says in tasks.stdout and "UPGRADING.md" in tasks.stdout
    plain = tmp_path / "plain"
    plain.mkdir()
    assert "`dkify init`" in dk("tasks", cwd=plain).stdout


def test_doctor_names_a_3x_install_beside_config_toml(dk, hybrid):
    dk.setup()
    out = dk("doctor", cwd=hybrid).stdout
    assert "dkify 3.x install" in out and "fix: run `dkify adopt" in out
    assert "agent surfaces are out of date" not in out  # its fix, `dkify sync`, is the command that refuses here
    dk.ok("adopt", cwd=hybrid)
    assert "dkify 3.x install" not in dk("doctor", cwd=hybrid).stdout


def _sync_leg(res) -> dict:
    return next(leg for leg in res.result()["legs"] if leg["leg"] == "sync")


def test_checks_sync_leg_names_adopt_beside_a_3x_install(dk, hybrid):
    """It said "renders drifted: run `dkify sync`", directly under sync's own refusal that names `dkify adopt`."""
    dk.setup()
    (hybrid / ".dk/config.toml").write_text("commit_renders = true\n" + HAND_TOML)
    leg = _sync_leg(dk("--json", "check", cwd=hybrid))
    assert leg["status"] == "FAIL" and "`dkify adopt`" in leg["detail"] and "dkify sync" not in leg["detail"], leg
    out = dk("check", "--format", "github", cwd=hybrid).stdout  # the annotation and the table
    assert "::error title=dkify check: sync::" in out and "`dkify adopt`" in out and "dkify sync" not in out, out
    dk.ok("adopt", cwd=hybrid)
    leg = _sync_leg(dk("--json", "check", cwd=hybrid))
    assert (leg["status"], leg["detail"]) == ("PASS", ""), leg


def test_a_skipped_sync_leg_names_adopt_beside_a_3x_install_too(dk, hybrid):
    """commit_renders unset (dk-web-v3): the leg compares nothing, and `check` never said a 3.x install was there.
    Still a SKIP: the note changes no exit code."""
    dk.setup()
    leg = _sync_leg(dk("--json", "check", cwd=hybrid))
    assert leg["status"] == "SKIP" and "commit_renders = false" in leg["detail"], leg
    assert "`dkify adopt`" in leg["detail"] and "dkify sync" not in leg["detail"], leg
    dk.ok("adopt", cwd=hybrid)
    leg = _sync_leg(dk("--json", "check", cwd=hybrid))
    assert leg["status"] == "SKIP" and "adopt" not in leg["detail"], leg


LEGACY_PLAN = '---\ndescription: Plan.\n---\n\nthe 2.0 dk.plan body\n'  # dkify 2.x named skills dk.<name>
LEGACY_SPEC = '---\ndescription: Spec.\n---\n\nthe 2.0 dk.specify body\n'
LEGACY_UNKNOWN = {".codex/skills/dk.custom/SKILL.md": "---\ndescription: ours\n---\n\nours\n",
                  ".claude/commands/dk.old.md": "an old command, recorded by no manifest\n"}


def _legacy_dirs(tmp_path: Path) -> Path:
    """#445. A 3.x project whose pre-2.5.1 history rendered dk.plan and dk.specify (an earlier manifest lists them,
    the last does not), whose dk.specify someone edited since, plus dk.* files no manifest ever listed, and
    dk.acme.deploy, which the last manifest lists."""
    plan_rel, spec_rel = ".claude/skills/dk.plan/SKILL.md", ".claude/skills/dk.specify/SKILL.md"
    legacy = build_3x(tmp_path / "legacy", {rel: {"class": "generated", "owner": "core", "sha256": sha(text)}
                                            for rel, text in ((plan_rel, LEGACY_PLAN), (spec_rel, LEGACY_SPEC))},
                      {plan_rel: LEGACY_PLAN, spec_rel: LEGACY_SPEC})
    manifest = json.loads((legacy / ".dk/manifest.json").read_text())
    del manifest["entries"][plan_rel], manifest["entries"][spec_rel]  # 2.5.1 renamed them dk-*, and left them
    _with(legacy, {".dk/manifest.json": json.dumps(manifest), spec_rel: LEGACY_SPEC + "OUR EDIT\n", **LEGACY_UNKNOWN})
    return legacy


def test_legacy_dk_renders_no_manifest_lists_are_set_aside_when_proven_and_named_otherwise(dk, tmp_path):
    """#445: pre-2.5.1 dkify rendered .claude/skills/dk.*/ (and .codex/, .agents/, .claude/commands/dk.*.md), and no
    later manifest lists them, so adopt never saw them. A file whose bytes an earlier manifest recorded for that path
    is set aside, like any older render (#650/#687), never deleted; anything else is kept and named; --dry-run and
    the JSON list both."""
    legacy = _legacy_dirs(tmp_path)
    commit = git(legacy, "log", "--format=%h", "-1", "HEAD~1").strip()
    plan_rel, spec_rel = ".claude/skills/dk.plan/SKILL.md", ".claude/skills/dk.specify/SKILL.md"
    before = snapshot(legacy)
    res = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    assert snapshot(legacy) == before
    found = {row["path"]: row for row in res["legacy_renders"]}
    assert found.pop(plan_rel) == {"path": plan_rel, "to": f".dk/adopt-review/{plan_rel}", "matched": commit}
    assert found == {rel: {"path": rel, "to": None, "matched": None} for rel in [spec_rel, *LEGACY_UNKNOWN]}
    assert ".claude/skills/dk.acme.deploy/SKILL.md" not in found  # listed: the manifest decides it, as before
    kept = dict(map(tuple, res["kept"]))
    assert all(kept[rel] == "legacy dk.* render, not dkify's to remove: review and delete by hand" for rel in found)
    assert {"path": plan_rel, "to": f".dk/adopt-review/{plan_rel}", "commit": commit} in res["older_renders"]
    human = dk.ok("adopt", "--dry-run", cwd=legacy)
    assert f"kept    .claude/commands/dk.old.md — legacy dk.* render, not dkify's to remove" in human.stdout
    dk.ok("adopt", cwd=legacy)
    assert (legacy / f".dk/adopt-review/{plan_rel}").read_text() == LEGACY_PLAN
    assert not (legacy / ".claude/skills/dk.plan").exists()  # emptied with its last file
    assert (legacy / spec_rel).read_text() == LEGACY_SPEC + "OUR EDIT\n"
    assert all((legacy / rel).read_text() == text for rel, text in LEGACY_UNKNOWN.items())


def test_doctor_names_only_legacy_dk_renders_proven_dkifys_left_in_an_adopted_project(dk, tmp_path):
    """Doctor reports a leftover dk.* only when its bytes are dkify's render (a past manifest in git, or the packaged
    list): a project's own `.claude/skills/dk.mine/` is no finding."""
    legacy = _legacy_dirs(tmp_path)
    dk.setup()
    dk.ok("adopt", cwd=legacy)
    (legacy / ".claude/skills/dk.mine").mkdir()
    (legacy / ".claude/skills/dk.mine/SKILL.md").write_text("---\ndescription: mine\n---\n\nmine\n")
    assert "legacy dk.*" not in dk("doctor", cwd=legacy).stdout  # dk.specify (edited), dk.custom, dk.old, dk.mine
    plan_rel = ".claude/skills/dk.plan/SKILL.md"
    (legacy / plan_rel).parent.mkdir()
    (legacy / plan_rel).write_text(LEGACY_PLAN)  # restored by hand: the bytes an earlier manifest recorded
    out = dk("doctor", cwd=legacy).stdout
    assert ("1 legacy dk.* render(s) dkify before 2.5.1 wrote (their bytes match its render), which 3.5 neither "
            "renders nor reads: .claude/skills/dk.plan") in out
    assert "fix: review each and delete it by hand" in out


def test_a_symlinked_legacy_dk_entry_is_kept_and_named_never_walked(dk, legacy, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "skill").mkdir(parents=True)
    (elsewhere / "skill/SKILL.md").write_text("not this tree's\n")
    links = {".codex/skills/dk.graph": elsewhere / "skill", ".claude/skills/dk.file": elsewhere / "skill/SKILL.md",
             ".claude/skills/dk.gone": tmp_path / "nowhere", ".claude/skills/dk.inner/SKILL.md": elsewhere / "skill"}
    for rel, target in links.items():
        (legacy / rel).parent.mkdir(parents=True, exist_ok=True)
        (legacy / rel).symlink_to(target)
    git(legacy, "add", "-A")
    git(legacy, "commit", "-qm", "links")
    res = dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()
    kept = dict(map(tuple, res["kept"]))
    assert all(kept[rel] == "a symlink, not dkify's to move: review it by hand" for rel in links), kept
    dk.ok("adopt", cwd=legacy)
    assert all((legacy / rel).is_symlink() for rel in links) and (elsewhere / "skill/SKILL.md").is_file()


def test_an_adopt_that_cannot_read_a_file_names_it(dk, legacy):
    rel = ".claude/skills/dk.locked/SKILL.md"
    (legacy / rel).parent.mkdir(parents=True)
    (legacy / rel).write_text("locked\n")
    (legacy / rel).chmod(0)
    try:
        res = dk("adopt", "--dry-run", cwd=legacy)
    finally:
        (legacy / rel).chmod(0o644)
    assert res.returncode == 2 and str(legacy / rel) in res.stdout + res.stderr, res.stdout + res.stderr


def test_packaged_legacy_render_hashes_are_dkifys_own_committed_renders():
    """share/data/legacy-renders.json holds only hashes proven from dkify's history: each one's blob at its commit."""
    import re
    import subprocess

    from conftest import REPO

    known = json.loads((REPO / "src/dkify/share/data/legacy-renders.json").read_text())
    known.pop("_about")
    assert known and all(re.fullmatch(r"\.(claude|codex|agents)/(skills/dk\.[^/]+/.+|commands/dk\.[^/]+\.md)", r) for r in known)
    for rel, hashes in known.items():
        for digest, why in hashes.items():
            commit = re.search(r"dkify@([0-9a-f]+)\)$", why).group(1)
            if subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=REPO).returncode:
                pytest.skip(f"{commit} is not in this clone (shallow?)")
            blob = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=REPO, capture_output=True)
            assert blob.returncode == 0, f"{rel} is not at {commit}"
            assert hashlib.sha256(blob.stdout).hexdigest() == digest, (rel, commit)


def test_a_legacy_render_only_dkifys_own_history_recorded_is_set_aside_with_that_provenance(dk, legacy):
    """A project whose history never committed a manifest listing it: the bytes match dkify 2.0.0's own render."""
    import subprocess

    from conftest import REPO

    rel = ".codex/skills/dk.graph/SKILL.md"
    if subprocess.run(["git", "cat-file", "-e", "c6db4383^{commit}"], cwd=REPO).returncode:
        pytest.skip("dkify's 2.0.0 history is not in this clone (shallow?)")
    blob = subprocess.run(["git", "show", f"c6db4383:{rel}"], cwd=REPO, capture_output=True, check=True)
    (legacy / rel).parent.mkdir(parents=True)
    (legacy / rel).write_bytes(blob.stdout)
    git(legacy, "add", "-A")
    git(legacy, "commit", "-qm", "a 2.0 render")
    row = {"path": rel, "to": f".dk/adopt-review/{rel}", "matched": "dkify 2.0.0's own render (data-kinetic/dkify@c6db4383)"}
    assert dk.ok("--json", "adopt", "--dry-run", cwd=legacy).result()["legacy_renders"] == [row]
    dk.ok("adopt", cwd=legacy)
    assert (legacy / row["to"]).read_bytes() == blob.stdout and not (legacy / rel).exists()
