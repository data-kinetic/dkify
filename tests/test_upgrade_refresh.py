"""`dkify upgrade` as an actual upgrade — the decision table, end to end.

The headline test is `test_an_improved_template_reaches_an_existing_project`. Before the
manifest, that could not pass: every generated file was skip-if-exists, so a fix to
`templates/commands/dk-plan.md` reached no project that already existed. The rest of this file
is the other half of the bargain — proving that making files reachable did not make them
losable.
"""

import json
import shutil
import subprocess
import yaml
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()

REPO_TEMPLATES = Path(__file__).parent.parent / "templates"
PLAN_SKILL = ".claude/skills/dk-plan/SKILL.md"


@pytest.fixture
def templates(tmp_path, monkeypatch):
    """A writable copy of templates/, pointed at by DK_TEMPLATES_DIR.

    Every test here needs to move a template and watch what happens, which is only possible
    because the override now beats the repo tree — see `test_templates_dir.py`.
    """
    dst = tmp_path / "templates-copy"
    shutil.copytree(REPO_TEMPLATES, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(dst))
    return dst


@pytest.fixture
def project(tmp_path, templates, monkeypatch, scaffold_factory):
    root = tmp_path / "proj"
    scaffold_factory(profile="full", agents=("claude",), distributor="on",
                     destination=root)
    # init does not yet write the manifest (that is a later change); adopt so these tests
    # exercise the steady state rather than the migration. The migration has its own tests.
    runner.invoke(app, ["upgrade", "--adopt"])
    return root


def _move_template(templates: Path, marker: str = "MARKER-upstream-improvement") -> str:
    p = templates / "commands" / "dk-plan.md"
    p.write_text(p.read_text() + f"\n\n{marker}\n")
    return marker


# ---------- the headline ----------


def test_an_improved_template_reaches_an_existing_project(project, templates):
    """THE DEFECT THIS FEATURE EXISTS FOR.

    `_install_if_missing` skipped any file that existed, so an improved command template
    reached no project that already existed. The fleet stayed frozen at whatever version each
    project was born at.
    """
    marker = _move_template(templates)
    assert marker not in (project / PLAN_SKILL).read_text()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert marker in (project / PLAN_SKILL).read_text()


def test_setup_runtime_sh_reaches_an_existing_project_on_upgrade(project, templates):
    """#261 part 2: `templates/scripts/*.sh` are registered as `generated` artifacts
    (artifacts.py, `.dk/scripts/bash/<name>.sh`), refreshed by the same hash-if-unmodified
    rule as any other generated file — NOT governed by REFRESH_UNTOUCHED_SEEDS, which only
    covers `.dk/distributor.yaml`, `.dk/prices.yaml` and `.dk/models.yaml`. An untouched
    `setup-runtime.sh` must pick up a template fix the same way `dk-plan.md` does above, so
    the offline-survival and project-install fix actually reaches an existing project.
    """
    rel = ".dk/scripts/bash/setup-runtime.sh"
    marker = "# MARKER-setup-runtime-improvement"
    p = templates / "scripts" / "setup-runtime.sh"
    p.write_text(p.read_text() + f"\n{marker}\n")
    assert marker not in (project / rel).read_text()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert marker in (project / rel).read_text()


SESSION_HOOKS = (
    ".claude/hooks/session-name.sh",
    ".claude/hooks/session-end.sh",
    ".claude/hooks/cross-repo-edit.sh",
)


def test_the_session_hooks_reach_a_project_that_predates_them(project):
    """THE NAMING SCHEME'S ENFORCEMENT HALF, WHICH REACHED NO EXISTING PROJECT.

    These three shipped with the naming scheme but were written only by
    `scaffold_extras()`, and `upgrade` skips that for Claude so settings.json keeps its
    merge handling. So `init` wrote them, every project that already existed did not get
    them, and nothing said so. A project scaffolded before they existed is exactly a
    project with the files absent.
    """
    for rel in SESSION_HOOKS:
        (project / rel).unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    for rel in SESSION_HOOKS:
        hook = project / rel
        assert hook.is_file(), f"{rel} was not installed"
        assert hook.stat().st_mode & 0o111, f"{rel} is not executable"


CROSS_REPO_COMMAND = "bash .claude/hooks/cross-repo-edit.sh"


def _pretool_commands(project: Path) -> list[str]:
    settings = json.loads((project / ".claude" / "settings.json").read_text())
    return [
        hook.get("command")
        for entry in settings.get("hooks", {}).get("PreToolUse", [])
        for hook in entry.get("hooks", [])
    ]


def test_a_hook_sharing_an_existing_matcher_is_wired_on_upgrade(project):
    """THE SECOND HALF OF THE #193 DEFECT: script written, never wired.

    `cross-repo-edit.sh` rides the same `Edit|Write` entry as `plan-before-edit.sh`. The
    merge matched on `matcher` alone, so an entry whose matcher already existed was skipped
    whole and the new command inside it never landed. Every existing project had that
    matcher, so plan 6.2's first hard trigger was dead everywhere while the script sat on
    disk looking installed.
    """
    settings_path = project / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text())
    for entry in settings["hooks"]["PreToolUse"]:
        entry["hooks"] = [h for h in entry["hooks"] if h.get("command") != CROSS_REPO_COMMAND]
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")
    assert CROSS_REPO_COMMAND not in _pretool_commands(project)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert CROSS_REPO_COMMAND in _pretool_commands(project)


def test_a_hook_the_user_added_under_the_same_matcher_survives(project):
    """The reason the merge was conservative in the first place, kept.

    Merging into an existing entry is only safe if it adds. A command already there is left
    exactly where it is, and one a human added is not dkify's to remove.
    """
    settings_path = project / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text())
    mine = {"type": "command", "command": "bash .claude/hooks/my-own.sh"}
    settings["hooks"]["PreToolUse"][0]["hooks"].append(mine)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    commands = _pretool_commands(project)
    assert "bash .claude/hooks/my-own.sh" in commands
    assert CROSS_REPO_COMMAND in commands


def _wired(project: Path) -> set[str]:
    settings = json.loads((project / ".claude" / "settings.json").read_text())
    return {
        token
        for entries in settings.get("hooks", {}).values()
        for entry in entries
        for hook in entry.get("hooks", [])
        for token in hook.get("command", "").split()
        if token.startswith(".claude/hooks/")
    }


def _project_that_predates_the_naming_hooks(project: Path) -> None:
    """A project whose own SessionStart entry occupies the matcher dkify ships on.

    This is the real shape, not a contrivance: every meshed project has the status brief at
    `matcher: ".*"`, which is the matcher `session-name.sh` arrives on.
    """
    settings_path = project / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text())
    settings["hooks"]["SessionStart"] = [
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": "bash .dk/scripts/bash/mesh-status-brief.sh"}],
        }
    ]
    settings["hooks"].pop("SessionEnd", None)
    settings_path.write_text(json.dumps(settings, indent=2) + "\n")


def test_the_spawn_hook_lands_beside_a_projects_own_session_start_entry(project):
    """Found by `ref-reconciliation` measuring the merge against a real settings.json.

    The mesh brief holds `matcher: ".*"` under SessionStart, which is exactly where
    `session-name.sh` arrives — so matching on matcher alone dropped it, while `session-end.sh`
    landed because no SessionEnd category existed to collide with.
    """
    from dkify.config import read_config, write_config
    config = read_config(project)
    config["mesh"]["mode"] = "on-local"
    config["mesh"]["session_start_hook"] = True
    write_config(project, config)
    _project_that_predates_the_naming_hooks(project)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    settings = json.loads((project / ".claude" / "settings.json").read_text())
    start = [h["command"] for e in settings["hooks"]["SessionStart"] for h in e["hooks"]]
    assert "bash .claude/hooks/session-name.sh" in start
    assert "bash .dk/scripts/bash/mesh-status-brief.sh" in start, "the project's own hook was lost"


def test_no_project_gets_a_close_writer_without_a_spawn_writer(project):
    """The invariant behind the last test, stated as the consequence rather than the cause.

    `session-end.sh` writes `close` and `session-name.sh` writes `spawn`. Installing one
    without the other fills the ledger with closes for sessions it never saw begin — lineage
    that is worse than absent, because it looks like data.
    """
    _project_that_predates_the_naming_hooks(project)
    runner.invoke(app, ["upgrade"])

    wired = _wired(project)
    if ".claude/hooks/session-end.sh" in wired:
        assert ".claude/hooks/session-name.sh" in wired, "close is wired, spawn is not"


def test_check_reports_the_missing_session_hooks_rather_than_up_to_date(project):
    """`upgrade --check` answered 'Up to date' while the hooks it reports on were absent.

    Worse than the missing files: a check that cannot see a gap is a check that certifies
    it. `--check` promises a non-zero exit when anything is pending.
    """
    for rel in SESSION_HOOKS:
        (project / rel).unlink()

    result = runner.invoke(app, ["upgrade", "--check", "--verbose"])
    assert result.exit_code != 0, result.output
    for rel in SESSION_HOOKS:
        assert Path(rel).name in result.output, f"{rel} not reported as pending\n{result.output}"


def test_check_exits_nonzero_when_settings_json_needs_a_merge(project):
    """MERGED used to land in `added` but not in DRIFT, so --check printed
    `+ .claude/settings.json` then 'Up to date.' and exited 0."""
    settings = project / ".claude" / "settings.json"
    data = json.loads(settings.read_text())
    data["hooks"]["PreToolUse"] = []
    settings.write_text(json.dumps(data, indent=2) + "\n")

    result = runner.invoke(app, ["upgrade", "--check", "--verbose"])
    assert result.exit_code != 0, result.output
    assert ".claude/settings.json" in result.output


def test_a_hook_in_another_group_with_the_same_matcher_is_not_added_twice():
    """Two `.*` SessionStart groups (dkify's own and the distributor brief) made the merge
    look only at the last one, append `session-name.sh` to it, and run it twice. A fresh
    `init` then always read as a pending settings.json merge."""
    from dkify.scaffold.upgrade import _merge_settings_json

    hook = {"type": "command", "command": "bash .claude/hooks/session-name.sh"}
    brief = {"type": "command", "command": "bash .dk/scripts/bash/distributor-status-brief.sh"}
    existing = {"hooks": {"SessionStart": [
        {"matcher": ".*", "hooks": [hook]},
        {"matcher": ".*", "hooks": [brief]},
    ]}}
    merged, added = _merge_settings_json(existing, {"hooks": {"SessionStart": [
        {"matcher": ".*", "hooks": [hook]},
    ]}})
    assert added == 0
    assert merged == existing


def test_a_fresh_init_is_up_to_date(tmp_path, templates, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--no-runtime"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["upgrade", "--check", "--verbose"])
    assert result.exit_code == 0, result.output
    assert "Up to date" in result.output


def test_the_refresh_is_reported_as_updated_not_added(project, templates):
    _move_template(templates)
    result = runner.invoke(app, ["upgrade"])
    assert "updated" in result.output


# ---------- the other half: not losing work ----------


def test_a_user_edited_file_is_not_overwritten_when_the_template_also_moved(project, templates):
    mine = (project / PLAN_SKILL).read_text() + "\n\n## My own section\nDo not lose this.\n"
    (project / PLAN_SKILL).write_text(mine)
    _move_template(templates)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "pin retained" in result.output
    assert (project / PLAN_SKILL).read_text() == mine
    assert "conflict" in result.output.lower()


def test_a_user_edited_file_is_left_alone_when_the_template_did_not_move(project):
    mine = (project / PLAN_SKILL).read_text() + "\n\n## Mine\n"
    (project / PLAN_SKILL).write_text(mine)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert (project / PLAN_SKILL).read_text() == mine
    # Not a conflict: nothing upstream moved, so there is nothing to reconcile.
    assert "conflict" not in result.output.lower()


def test_a_user_who_made_the_same_edit_stops_being_asked(project, templates):
    """CONVERGED. Someone who hand-applied the fix that later shipped must not be told they
    have a conflict forever, on a file that already says the right thing.

    The user's edit is produced through the integration rather than by appending to the
    rendered file, because "the same edit" has to mean byte-identical — appending to the
    output misses the renderer's own trailing newline and is a genuine difference.
    """
    from dkify.agents.claude import ClaudeIntegration
    from dkify.commands import load_catalog

    _move_template(templates)
    # Through the catalog, not by hand: "the same edit" means byte-identical to what the
    # CLI would write, and the CLI renders the frontmatter-stripped body the catalog gives
    # it — not the raw file text.
    spec = next(s for s in load_catalog(templates) if s.name == "dk-plan")
    would_write = ClaudeIntegration().render_command("dk-plan", spec.summary, spec.body)
    (project / PLAN_SKILL).write_text(would_write)  # the same edit, arrived at by hand

    result = runner.invoke(app, ["upgrade"])
    assert "conflict" not in result.output.lower(), result.output

    result = runner.invoke(app, ["upgrade"])
    assert "Already up to date" in result.output


def test_lessons_md_is_never_refreshed_even_when_its_template_moves(project, templates):
    """SEEDED. `.dk/memory/lessons.md` is the project's own record; a refresh would overwrite
    exactly the content the scaffold exists to accumulate."""
    lessons = project / ".dk" / "memory" / "lessons.md"
    mine = "## 2026-04-15 — a lesson worth keeping\n"
    lessons.write_text(mine)

    t = templates / "scaffold" / "lessons.md"
    t.write_text(t.read_text() + "\n<!-- upstream change -->\n")

    runner.invoke(app, ["upgrade"])
    assert lessons.read_text() == mine


def test_a_deleted_generated_file_is_restored(project):
    skill = project / ".claude" / "skills" / "dk-mesh" / "SKILL.md"
    skill.unlink()
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert skill.is_file()


def test_a_deleted_seed_stays_deleted_when_its_manifest_entry_survives(project):
    """Issue #32 — a project can decline a seed. Easiest case to hit in the wild: a seed that
    was INSTALLED (so the manifest has a `seeded` entry for it) and is then deleted. The only
    actor who can remove a file dkify seeded is the project, so absence after installation IS
    the decline — the next upgrade must not resurrect it."""
    seed = project / ".dk" / "plane-bindings.yaml"
    assert seed.is_file(), "test precondition: the seed was installed"
    seed.unlink()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert not seed.exists(), "a deleted seed must not grow back"
    # the deletion was recorded so the next run agrees without re-deriving it
    m = mf.load(project)
    assert ".dk/plane-bindings.yaml" in m.tombstones


def test_a_deleted_seed_stays_deleted_across_two_upgrades(project):
    """…and stays away — the tombstone persists, so a second run is not the moment it comes
    back."""
    seed = project / ".dk" / "plane-bindings.yaml"
    seed.unlink()
    runner.invoke(app, ["upgrade"])
    assert not seed.exists()

    runner.invoke(app, ["upgrade"])
    assert not seed.exists()


def test_recreating_a_tombstoned_seed_clears_the_tombstone(project):
    """Presence wins. Whatever brings the seed back — a `git checkout`, a hand-write, a
    re-init — clears the tombstone so the file is treated as the project's again."""
    seed = project / ".dk" / "plane-bindings.yaml"
    seed.unlink()
    runner.invoke(app, ["upgrade"])
    m = mf.load(project)
    assert ".dk/plane-bindings.yaml" in m.tombstones

    seed.write_text("# the project brought it back\n")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    m = mf.load(project)
    assert ".dk/plane-bindings.yaml" not in m.tombstones


def test_a_seed_that_was_never_installed_still_installs(project):
    """A seed with NO manifest entry is a seed the project never received — installing it is
    still correct. Only DELETED seeds stay deleted."""
    # remove the manifest entry + tombstone for a seed, then delete the file: now it looks
    # like a seed that was never installed.
    m = mf.load(project)
    m.entries.pop(".dk/plane-bindings.yaml", None)
    m.tombstones[:] = [t for t in m.tombstones if t != ".dk/plane-bindings.yaml"]
    mf.save(project, m, dkify_version="0.0.0")
    (project / ".dk" / "plane-bindings.yaml").unlink()

    runner.invoke(app, ["upgrade"])
    assert (project / ".dk" / "plane-bindings.yaml").is_file(), \
        "a seed never installed is an ADD, not a tombstone"


def test_a_custom_settings_hook_survives_a_refresh(project):
    """MERGE. Whole-file hashing would put every project with one custom hook into permanent
    conflict — and a permanent conflict is a thing people resolve with --force."""
    settings = project / ".claude" / "settings.json"
    data = json.loads(settings.read_text())
    data.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
        {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
    )
    settings.write_text(json.dumps(data, indent=2))

    runner.invoke(app, ["upgrade"])
    after = json.loads(settings.read_text())
    matchers = [h["matcher"] for h in after["hooks"]["PreToolUse"]]
    assert "Bash" in matchers          # the user's
    assert "Edit|Write" in matchers    # and dkify's


# ---------- idempotence and --check ----------


def _snapshot(root: Path) -> dict[str, float]:
    return {
        str(p.relative_to(root)): p.stat().st_mtime
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def test_a_second_upgrade_writes_nothing(project):
    runner.invoke(app, ["upgrade"])
    before = _snapshot(project)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert _snapshot(project) == before


def test_check_writes_nothing_at_all(project, templates):
    """Not the files, not the config, not the manifest. Anything less and it is unusable in CI."""
    _move_template(templates)
    before = _snapshot(project)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert _snapshot(project) == before
    assert result.exit_code == 1  # drift exists


def test_check_exits_zero_when_there_is_nothing_to_do(project):
    runner.invoke(app, ["upgrade"])
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 0, result.output
    assert "Up to date" in result.output


def test_check_names_the_file_that_would_change(project, templates):
    _move_template(templates)
    result = runner.invoke(app, ["upgrade", "--check", "--verbose"])
    assert "dk-plan" in result.output


def test_diff_shows_the_conflicting_hunk(project, templates):
    (project / PLAN_SKILL).write_text("totally replaced by the user\n")
    _move_template(templates)
    result = runner.invoke(app, ["upgrade", "--check", "--diff"])
    assert "totally replaced by the user" in result.output
    assert "(yours)" in result.output


# ---------- --force and its backup ----------


def test_force_overwrites_a_conflict_and_leaves_a_backup(project, templates):
    from dkify import __version__
    from dkify.config import read_config, write_config

    config = read_config(project)
    config["version"] = "2.5.1"
    write_config(project, config)
    mine = "my version, which I am choosing to discard\n"
    (project / PLAN_SKILL).write_text(mine)
    marker = _move_template(templates)

    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert read_config(project)["version"] == __version__
    assert "nothing was written" not in result.output
    assert marker in (project / PLAN_SKILL).read_text()

    backups = list((project / ".dk" / ".upgrade-backup").rglob("SKILL.md"))
    assert backups, "--force is the one irreversible action; it must leave a copy"
    assert any(b.read_text() == mine for b in backups)


def test_force_and_check_are_mutually_exclusive(project):
    result = runner.invoke(app, ["upgrade", "--check", "--force"])
    assert result.exit_code == 1
    assert "contradict" in result.output


def test_adopt_and_force_are_mutually_exclusive(project):
    result = runner.invoke(app, ["upgrade", "--adopt", "--force"])
    assert result.exit_code == 1
    assert "contradict" in result.output


# ---------- the migration ----------


def test_a_project_with_no_manifest_reports_divergent_files_as_untracked(tmp_path, templates, monkeypatch):
    root = tmp_path / "legacy"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "claude", "--profile", "full", "--no-git"])
    mf.manifest_path(root).unlink(missing_ok=True)

    (root / PLAN_SKILL).write_text("hand-edited before manifests existed\n")

    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1
    assert "No record of these files" in result.output
    assert "--adopt" in result.output


def test_a_project_with_no_manifest_silently_seeds_the_identical_files(tmp_path, templates, monkeypatch):
    """Most files in a recently-upgraded project are byte-identical to current.

    Adjudicating those would drown the real divergences, so they are recorded and skipped.
    """
    root = tmp_path / "legacy"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "claude", "--profile", "full", "--no-git"])
    mf.manifest_path(root).unlink(missing_ok=True)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert "No record of these files" not in result.output
    assert mf.load(root).entries, "the manifest should have been rebuilt"


def test_adopt_records_the_template_hash_so_the_next_change_conflicts(tmp_path, templates, monkeypatch):
    """THE ADOPT TRAP, pinned.

    Recording the ON-DISK hash would relabel the user's edits as dkify's content — and the next
    template change would then overwrite them silently, with no conflict, which is the precise
    failure this whole module exists to prevent. Adopt must record what dkify WOULD write.
    """
    root = tmp_path / "legacy"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "claude", "--profile", "full", "--no-git"])
    mf.manifest_path(root).unlink(missing_ok=True)

    mine = "hand-edited before manifests existed\n"
    (root / PLAN_SKILL).write_text(mine)

    assert runner.invoke(app, ["upgrade", "--adopt"]).exit_code == 0
    assert (root / PLAN_SKILL).read_text() == mine, "adopt must not write files"

    # Quiet now: the template has not moved.
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / PLAN_SKILL).read_text() == mine

    # But the moment it moves, this is a conflict — NOT a silent overwrite.
    _move_template(templates)
    result = runner.invoke(app, ["upgrade"])
    assert (root / PLAN_SKILL).read_text() == mine
    assert "conflict" in result.output.lower()


def _contents(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def test_adopt_writes_only_the_manifest(tmp_path, templates, monkeypatch):
    """#287. The help and `--check`'s advice both said adopt "writes no files", and on a real
    pre-manifest project it wrote 74 — it ran the whole upgrade. It records now, and leaves
    every add and update for the `dkify upgrade` after it: the documented two-step flow."""
    root = tmp_path / "legacy"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--no-runtime"])
    mf.manifest_path(root).unlink()
    (root / PLAN_SKILL).write_text("hand-edited before manifests existed\n")   # untracked
    missing = root / ".claude" / "skills" / "dk-tasks" / "SKILL.md"
    missing.unlink()                                                          # a pending add
    _move_template(templates)                                                 # a pending update
    gitignore = root / ".gitignore"
    gitignore.write_text("# the project's own\n")                             # rules to add
    before = _contents(root)

    result = runner.invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output
    after = _contents(root)
    changed = {rel for rel in before.keys() | after.keys() if before.get(rel) != after.get(rel)}
    assert changed == {".dk/manifest.json"}, changed
    assert "pending" in result.output

    # The next upgrade applies what adopt left, and keeps the adopted edit.
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert missing.is_file()
    assert (root / PLAN_SKILL).read_text() == "hand-edited before manifests existed\n"


def test_the_adopt_help_and_the_check_advice_say_what_it_writes(tmp_path, templates, monkeypatch):
    import re

    help_text = " ".join(runner.invoke(app, ["upgrade", "--help"]).output.split())
    help_text = re.sub(r"[│╭╮╰╯─]", " ", help_text)
    assert "writing no files" not in help_text
    assert "manifest and nothing else" in " ".join(help_text.split())

    root = tmp_path / "legacy"
    root.mkdir()
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--no-runtime"])
    mf.manifest_path(root).unlink()
    (root / PLAN_SKILL).write_text("hand-edited before manifests existed\n")
    advice = " ".join(runner.invoke(app, ["upgrade", "--check"]).output.split())
    assert "It writes no files" not in advice
    assert "writes only .dk/manifest.json" in advice


def test_a_corrupt_manifest_degrades_without_writing(project):
    mf.manifest_path(project).write_text("{not json")
    before = (project / PLAN_SKILL).read_text()
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0
    assert "unreadable" in result.output
    assert (project / PLAN_SKILL).read_text() == before


def test_a_future_manifest_refuses_rather_than_downgrading(project):
    mf.manifest_path(project).write_text(
        json.dumps({"schema": mf.SCHEMA_VERSION + 1, "entries": {}})
    )
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "newer dkify" in result.output


# ---------- what must never be in the plan ----------


def test_specs_and_plans_are_never_touched(project):
    spec = project / ".dk" / "specs" / "001-thing"
    spec.mkdir(parents=True)
    (spec / "spec.md").write_text("my specification\n")
    adhoc = project / ".dk" / "plans" / "topic.md"
    adhoc.write_text("my plan\n")

    runner.invoke(app, ["upgrade"])
    assert (spec / "spec.md").read_text() == "my specification\n"
    assert adhoc.read_text() == "my plan\n"
    entries = mf.load(project).entries
    assert not any(r.startswith(".dk/specs/") for r in entries)
    assert not any(r.startswith(".dk/plans/") and r != ".dk/plans/README.md" for r in entries)


def test_check_writes_nothing_with_packs_and_several_agents(tmp_path, templates, monkeypatch):
    """The legacy vendoring paths are the ones that catch you out.

    `vendor_runtime_base` is rmtree-then-copy and `goose.scaffold_extras` rewrites its
    slash-commands file; neither goes through the manifest, so both had to be gated by hand.
    A `--check` that re-vendors a tree is not a check.
    """
    root = tmp_path / "multi"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--profile", "full", "--ai", "claude,goose,codex", "--no-git", "--packs", "cf"]
    )
    assert result.exit_code == 0, result.output
    runner.invoke(app, ["upgrade", "--adopt"])
    _move_template(templates)

    before = _snapshot(root)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1  # drift is real
    assert _snapshot(root) == before, "--check wrote to the project"


def test_check_does_not_vendor_a_diverged_runtime_base(tmp_path, templates, monkeypatch):
    root = tmp_path / "diverged"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    runner.invoke(app, ["init", "demo", "--profile", "full", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf"])
    runner.invoke(app, ["upgrade", "--adopt"])

    orphan = root / ".dk" / "runtime-base" / "dk_runtime" / "connectors" / "acme.py"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_text("# never upstreamed\n")

    before = _snapshot(root)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert _snapshot(root) == before
    assert "acme.py" in result.output


@pytest.mark.parametrize("arguments", [[], ["--check"], ["--packs"]])
def test_upgrade_preserves_installed_pack_commands(tmp_path, templates, monkeypatch, arguments):
    """[NOLOG] An omitted pack plan is not evidence that its commands were removed."""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude,codex,goose", "--no-git", "--packs", "cf"])
    assert result.exit_code == 0, result.output
    entries = mf.load(tmp_path).entries
    pack_commands = {
        rel: ((tmp_path / rel).read_bytes(), entry)
        for rel, entry in entries.items()
        if entry.owner == "pack:cf" and entry.agent
    }
    assert pack_commands
    result = runner.invoke(app, ["upgrade", *arguments])
    assert result.exit_code == 0, result.output
    after = mf.load(tmp_path).entries
    for rel, (content, entry) in pack_commands.items():
        assert (tmp_path / rel).is_file(), rel
        assert (tmp_path / rel).read_bytes() == content
        assert after[rel] == entry


def test_upgrade_preserves_commands_when_pack_template_unavailable(tmp_path, templates, monkeypatch):
    """[NOLOG] An older wheel cannot infer deletion of a separately installed pack."""
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--packs", "cf"])
    assert result.exit_code == 0, result.output
    before = {
        rel: (tmp_path / rel).read_bytes()
        for rel, entry in mf.load(tmp_path).entries.items()
        if entry.owner == "pack:cf" and entry.agent
    }
    assert before
    monkeypatch.setattr("dkify.packs.available_packs", lambda *_: {})
    result = runner.invoke(app, ["upgrade", "--packs"])
    assert "cannot be refreshed" in result.output
    for rel, content in before.items():
        assert (tmp_path / rel).read_bytes() == content
        assert mf.load(tmp_path).entries[rel].owner == "pack:cf"


# ---------- retiring a seed dkify stopped shipping (T040) ----------

#: What `templates/scaffold/extensions.yml` held before 009 deleted it. Inlined rather
#: than read from the tree for the obvious reason: the file is gone, and a test that
#: needs the old bytes to prove the old bytes get removed cannot source them from the
#: thing it is proving was removed.
LEGACY_EXTENSIONS = (
    'schema_version: "1.0"\n'
    "\n"
    "extensions: {}\n"
    "hooks: {}\n"
)


def _as_a_pre_009_project(root: Path, body: str = LEGACY_EXTENSIONS) -> Path:
    """Put `.dk/extensions.yml` back, with the manifest row a real one would carry."""
    path = root / ".dk" / "extensions.yml"
    path.write_text(body)
    m = mf.load(root)
    mf.record(m, ".dk/extensions.yml", mf.Entry(
        sha256=mf.sha256_bytes(LEGACY_EXTENSIONS.encode()),
        cls="seeded",
        source="templates/scaffold/extensions.yml",
        owner="core",
    ))
    mf.save(root, m, dkify_version="0.0.0-test")
    return path


def test_an_untouched_extensions_yml_is_retired_on_upgrade(project):
    """FR-009. Deleting it from the scaffold is half the job — every project that already
    installed one is still documenting a hook runner that does not exist."""
    path = _as_a_pre_009_project(project)

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    assert not path.exists(), "a retired seed nobody edited should be gone"
    assert ".dk/extensions.yml" not in mf.load(project).entries


def test_an_edited_extensions_yml_is_left_alone(project):
    """The hash check is what makes retiring a SEEDED file safe at all.

    Seeded means the project's own. Retiring one is justified only while nobody has
    touched it; the moment somebody has, this is somebody's file and the rule that
    applies is the same one every other edited seed gets — report it, keep it.
    """
    path = _as_a_pre_009_project(project, LEGACY_EXTENSIONS + "\n# ours\nextensions: {mine: 1}\n")

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    assert path.is_file(), "an edited file is the project's, whatever dkify decided"
    assert "mine" in path.read_text()


def test_retiring_is_reported_and_writes_nothing_under_check(project):
    """`upgrade --check` stays CI-usable: it may not delete the thing it is reporting."""
    path = _as_a_pre_009_project(project)

    result = runner.invoke(app, ["upgrade", "--check"])

    assert path.is_file(), "--check must not remove a file"
    assert "removed" in result.output.lower()


# ---------- keys the distributor block stopped declaring (T042) ----------

def test_upgrade_strips_a_key_the_schema_no_longer_declares(project):
    """Removing a key from a schema and removing it from disk are ONE change.

    `additionalProperties: false` (D104) turns an undeclared key into an error rather
    than something ignored, so leaving `gates_path` in place would make every project
    that ever ran `init` fail `dkify config validate` over a value dkify wrote itself.
    """
    config = project / ".dk" / "config.yaml"
    data = yaml.safe_load(config.read_text())
    data.setdefault("distributor", {})["gates_path"] = ".dk/gates.yaml"
    data["distributor"]["last_bootstrapped"] = None
    data["distributor"]["venv_path"] = ".dk/distributor/.venv"
    config.write_text("# preserve this migration comment\n" + yaml.dump(data, sort_keys=False))

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    block = yaml.safe_load(config.read_text())["distributor"]
    assert "gates_path" not in block
    assert "last_bootstrapped" not in block
    assert "# preserve this migration comment" in config.read_text()
    assert "venv_path" not in block


def test_a_stripped_config_then_validates(project):
    """The point of stripping, asserted end to end rather than inferred."""
    config = project / ".dk" / "config.yaml"
    data = yaml.safe_load(config.read_text())
    data.setdefault("distributor", {})["gates_path"] = ".dk/gates.yaml"
    config.write_text(yaml.dump(data, sort_keys=False))

    runner.invoke(app, ["upgrade"])

    result = runner.invoke(app, ["config", "validate", ".dk/config.yaml"])
    assert result.exit_code == 0, result.output


# ---------- T070/T073: the migration the 2.5.1 rename omitted ----------

#: What a 2.4-era project's pipeline looks like, comments and all. The formatting is
#: part of the fixture: this migration edits a file somebody wrote by hand.
LEGACY_AUTO = """\
# Our pipeline. Do not reorder without asking Priya.
version: 1
phases:
  - command: dk.specify      # the brief lands here
    on_fail: abort
  - command: dk-plan
  - command: "dk.tasks"
"""


def _legacy_pipeline(root: Path) -> Path:
    path = root / ".dk" / "pipelines" / "auto.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(LEGACY_AUTO)
    return path


def test_upgrading_a_2_4_era_project_rewrites_auto_yaml_and_says_so(project):
    """The Phase 6 gate.

    `CommandId` has always accepted `dk.specify`, normalized it and reported a
    deprecation — which is precisely why this went unfixed for so long: nothing broke,
    so every project kept a file saying something the tool no longer says, and the
    warning became one people scroll past.
    """
    path = _legacy_pipeline(project)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    body = path.read_text()
    assert "dk-specify" in body and "dk.specify" not in body
    assert "dk-tasks" in body and "dk.tasks" not in body

    assert "rewrote" in result.output
    assert "dk.specify" in result.output, "each rewrite is named, not just counted"
    assert "phases[0].command" in result.output


def test_the_migration_leaves_the_rest_of_the_file_alone(project):
    """A yaml round-trip would fix one word and reformat the whole file.

    Comments gone, quoting changed, keys reordered — a far bigger diff than the
    migration itself, on a file somebody wrote by hand. Same rule `render_mark`
    follows for a checkbox.
    """
    path = _legacy_pipeline(project)

    runner.invoke(app, ["upgrade"])

    body = path.read_text()
    assert "# Our pipeline. Do not reorder without asking Priya." in body
    assert "# the brief lands here" in body, "the inline comment survives"
    assert '"dk-tasks"' in body, "the quoting style is the project's, not ours"
    assert "  - command: dk-plan\n" in body, "an already-correct value is untouched"
    assert body.splitlines()[1] == "version: 1", "keys are not reordered"


def test_check_reports_the_rewrite_without_making_it(project):
    """`upgrade --check` stays CI-usable: it may not edit the thing it reports."""
    path = _legacy_pipeline(project)

    result = runner.invoke(app, ["upgrade", "--check"])

    assert "would rewrite" in result.output
    assert path.read_text() == LEGACY_AUTO, "--check writes nothing"


def test_a_project_already_on_the_new_spelling_reports_nothing(project):
    """A no-op upgrade must stay quiet, or the report stops meaning anything."""
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nphases:\n  - command: dk-specify\n")

    result = runner.invoke(app, ["upgrade"])

    assert "rewrote" not in result.output
    assert "retired command id" not in result.output


def test_an_unknown_command_is_reported_elsewhere_not_silently_rewritten(project):
    """`dk.speciffy` is a typo, not a retired spelling.

    Rewriting it to the nearest real command would be this migration guessing at
    intent. `dkify config validate` and DK006 both report it with a did-you-mean,
    which is the right place for a judgement call somebody has to make.
    """
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nphases:\n  - command: dk.speciffy\n")

    runner.invoke(app, ["upgrade"])

    assert "dk.speciffy" in path.read_text(), "left for the check that explains it"


# ---------- manifest-tracked scaffold_extras (010 T123 / 009 T081) ----------

def _goose_project(tmp_path, templates, monkeypatch):
    """A goose project, adopted, so the manifest describes the steady state."""
    root = tmp_path / "goose-proj"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    assert runner.invoke(
        app, ["init", "g", "--profile", "dev", "--ai", "goose", "--no-git"]
    ).exit_code == 0
    runner.invoke(app, ["upgrade", "--adopt"])
    runner.invoke(app, ["upgrade"])          # settle: first tracked run records them
    return root


EXTRAS = (
    ".goose/slash-commands.yaml",
    ".goose/env.sh",
    ".goose/recipes/dk-status.yaml",
)


def _listed(output: str) -> set[str]:
    return {
        line.split(maxsplit=1)[1].strip()
        for line in output.splitlines()
        if line.strip().startswith(("+ ", "~ ")) and ".goose/" in line
    }


def test_check_reports_the_goose_extras_the_real_upgrade_writes(tmp_path, templates, monkeypatch):
    """#297. `--check` skipped `scaffold_extras` outright, because the method writes. So on a
    fresh goose project it listed none of the three goose files the real upgrade then added,
    and a CI gate built on it could pass with writes pending. Previewed now, writing nothing."""
    root = tmp_path / "goose-check"
    root.mkdir()
    monkeypatch.chdir(root)
    assert runner.invoke(
        app, ["init", "g", "--ai", "goose", "--no-git", "--no-runtime", "--no-interactive"]
    ).exit_code == 0
    # A fresh init records its extras, so it starts clean...
    fresh = runner.invoke(app, ["upgrade", "--check"])
    assert fresh.exit_code == 0, fresh.output
    # ...but a project whose manifest predates that (every goose project before #297) has
    # no record of them, and the real upgrade adds all three.
    m = mf.load(root)
    for rel in EXTRAS:
        m.entries.pop(rel, None)
    mf.save(root, m, dkify_version="0.0.0-test")
    before = {p: p.read_bytes() for p in (root / ".goose").rglob("*") if p.is_file()}
    manifest_before = (root / ".dk" / "manifest.json").read_bytes()

    check = runner.invoke(app, ["upgrade", "--check", "-v"])
    assert check.exit_code == 1, check.output
    previewed = _listed(check.output)
    assert set(EXTRAS) <= previewed, check.output
    after = {p: p.read_bytes() for p in (root / ".goose").rglob("*") if p.is_file()}
    assert after == before, "--check wrote into .goose/"
    assert (root / ".dk" / "manifest.json").read_bytes() == manifest_before

    real = runner.invoke(app, ["upgrade", "-v"])
    assert real.exit_code == 0, real.output
    assert _listed(real.output) == previewed, (check.output, real.output)

    settled = runner.invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output


def test_scaffold_extras_are_manifest_tracked(tmp_path, templates, monkeypatch):
    """The root cause. Untracked, these were written every run and recorded nowhere."""
    root = _goose_project(tmp_path, templates, monkeypatch)
    entries = mf.load(root).entries
    for rel in EXTRAS:
        assert rel in entries, f"{rel} is written every upgrade and tracked nowhere"


def test_a_no_op_upgrade_reports_nothing_added(tmp_path, templates, monkeypatch):
    """Symptom 3, and the loudest one: `added: 3` on every no-op run forever.

    A count that is always wrong is a count people stop reading.
    """
    root = _goose_project(tmp_path, templates, monkeypatch)

    for _ in range(3):
        result = runner.invoke(app, ["upgrade"])
        assert result.exit_code == 0, result.output
        assert "added:     0" in result.output, result.output


def test_the_slash_command_block_is_volatile_and_the_env_script_is_not(tmp_path, templates, monkeypatch):
    """Goose bakes ABSOLUTE recipe paths into the slash-command block, so its bytes
    differ per machine and must never be hash-compared.

    `.goose/env.sh` faces the same problem and solves it in the file — it derives its
    directory from `BASH_SOURCE` at source time rather than baking one in — so it is
    comparable like anything else. The difference is worth keeping visible.
    """
    root = _goose_project(tmp_path, templates, monkeypatch)
    entries = mf.load(root).entries

    assert entries[".goose/slash-commands.yaml"].volatile is True
    assert entries[".goose/env.sh"].volatile is False


def test_the_status_recipe_is_not_pruned_as_an_orphan(tmp_path, templates, monkeypatch):
    """The interaction tracking creates, and the reason it needed a source marker.

    `dk-status.yaml` lives under `.goose/recipes/`, which the orphan sweep covers,
    and it is NEVER in the plan — it is written by `scaffold_extras`. Once tracked,
    the sweep deleted it and `scaffold_extras` recreated it on the same run: churn
    that also reported it as `added` forever.
    """
    root = _goose_project(tmp_path, templates, monkeypatch)
    status = root / ".goose" / "recipes" / "dk-status.yaml"
    assert status.is_file()

    runner.invoke(app, ["upgrade"])

    assert status.is_file(), "the status recipe survives the orphan sweep"
    assert ".goose/recipes/dk-status.yaml" in mf.load(root).entries


def test_a_real_orphan_recipe_is_still_pruned(tmp_path, templates, monkeypatch):
    """The exemption must stay narrow, so this prunes a real one.

    A recipe whose COMMAND left the profile is a plan artifact with a template
    source, and must still be swept — otherwise the fix for the churn quietly
    reintroduces symptom 2: orphan recipes `upgrade` cannot prune, which then
    register as live slash commands because `scaffold_extras` globs that directory.
    """
    root = _goose_project(tmp_path, templates, monkeypatch)

    # A recipe dkify wrote from the plan and no longer plans: exactly the shape of a
    # command that dropped out of the profile.
    orphan = root / ".goose" / "recipes" / "dk-gone.yaml"
    orphan.write_text("# left behind by a command that is no longer in this profile\n")
    m = mf.load(root)
    mf.record(m, ".goose/recipes/dk-gone.yaml", mf.Entry(
        sha256=mf.sha256_file(orphan),
        cls="generated",
        source="templates/commands/dk-gone.md",
        owner="core",
        agent="goose",
    ))
    mf.save(root, m, dkify_version="0.0.0-test")

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    assert not orphan.exists(), "a plan artifact that left the plan is still pruned"
    assert ".goose/recipes/dk-gone.yaml" not in mf.load(root).entries


def test_a_shipped_hook_wired_twice_is_deduped_keeping_the_first():
    """Upgrades before #298 appended `session-name.sh` to the distributor's `.*` group, so
    existing projects run it twice. The merge now drops repeat copies of a command dkify
    ships, keeping the first, and leaves every other hook alone."""
    from dkify.scaffold.upgrade import _merge_settings_json

    name = {"type": "command", "command": "bash .claude/hooks/session-name.sh"}
    brief = {"type": "command", "command": "bash .dk/scripts/bash/distributor-status-brief.sh"}
    mine = {"type": "command", "command": "bash my-own-hook.sh"}
    existing = {"hooks": {"SessionStart": [
        {"matcher": ".*", "hooks": [name]},
        {"matcher": ".*", "hooks": [brief, name, mine, mine]},
    ]}}
    merged, changed = _merge_settings_json(existing, {"hooks": {"SessionStart": [
        {"matcher": ".*", "hooks": [name]},
    ]}})
    assert changed >= 1
    groups = merged["hooks"]["SessionStart"]
    assert groups[0]["hooks"] == [name]
    assert groups[1]["hooks"] == [brief, mine, mine]  # the user's own duplicates are theirs


# ---------- #418: main's version bump orders ahead of the 2.6.0 maintenance release ----------


def test_config_yaml_version_stamp_upgrades_cleanly_from_2_6_0(project):
    """A project last touched by the 2.6.0 maintenance release (`release/2.x`) upgrades
    to this dkify's version without any special-casing — the stamp is just overwritten."""
    from dkify import __version__

    config_path = project / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["version"] = "2.6.0"
    config_path.write_text(yaml.dump(config, sort_keys=False))

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    upgraded = yaml.safe_load(config_path.read_text())
    assert upgraded["version"] == __version__ == "3.0.0rc3"


def test_config_yaml_already_stamped_at_current_version_is_not_treated_as_a_downgrade(project):
    """A project already stamped at this dkify's version (e.g. re-running `upgrade` on
    main after #418) must not be flagged as behind or rewritten as a no-op churn."""
    from dkify import __version__

    config_path = project / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["version"] = __version__
    config_path.write_text(yaml.dump(config, sort_keys=False))

    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code in (0, 1), result.output
    assert "downgrade" not in result.output.lower()

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(config_path.read_text())["version"] == __version__


# ---------- spec 015: app provenance and vanished-owner reconciliation (T004) ----------

from dkify.scaffold import refresh as rf  # noqa: E402

_APP_SKILL = ".claude/skills/dataset-onboard/SKILL.md"
_PACK_SKILL = ".claude/skills/cap.setup/SKILL.md"


def _tracked(root: Path, rel: str, owner: str, content: bytes = b"rendered\n") -> mf.Entry:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return mf.Entry(sha256=mf.sha256_file(path), cls="generated", source="x", owner=owner,
                    agent="claude")


def test_a_vanished_app_owner_is_reconciled_when_named(tmp_path):
    m = mf.Manifest(entries={_APP_SKILL: _tracked(tmp_path, _APP_SKILL, "app:dataset")})
    orphans = rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",),
                                   reconcile_owners=frozenset({"app:dataset"}))
    assert orphans == [rf.Orphan(_APP_SKILL, "removed")]
    assert not (tmp_path / _APP_SKILL).exists()
    assert not (tmp_path / _APP_SKILL).parent.exists()
    assert _APP_SKILL not in m.entries


def test_an_edited_render_of_a_vanished_app_owner_is_kept(tmp_path):
    m = mf.Manifest(entries={_APP_SKILL: _tracked(tmp_path, _APP_SKILL, "app:dataset")})
    (tmp_path / _APP_SKILL).write_text("edited by hand\n")
    orphans = rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",),
                                   reconcile_owners=frozenset({"app:dataset"}))
    assert orphans == [rf.Orphan(_APP_SKILL, "kept")]
    assert (tmp_path / _APP_SKILL).read_text() == "edited by hand\n"
    assert _APP_SKILL in m.entries


def test_reconcile_owners_is_dry_under_check(tmp_path):
    m = mf.Manifest(entries={_APP_SKILL: _tracked(tmp_path, _APP_SKILL, "app:dataset")})
    orphans = rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",),
                                   mode=rf.Mode.CHECK, reconcile_owners=frozenset({"app:dataset"}))
    assert orphans == [rf.Orphan(_APP_SKILL, "removed")]
    assert (tmp_path / _APP_SKILL).exists() and _APP_SKILL in m.entries


def test_without_reconcile_owners_a_vanished_app_owner_is_skipped(tmp_path):
    m = mf.Manifest(entries={_APP_SKILL: _tracked(tmp_path, _APP_SKILL, "app:dataset")})
    assert rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",)) == []
    assert (tmp_path / _APP_SKILL).exists()


def test_an_omitted_pack_owner_is_still_skipped(tmp_path):
    """The 2026-09-12 rule: an omitted pack plan is not a removal plan."""
    m = mf.Manifest(entries={
        _PACK_SKILL: _tracked(tmp_path, _PACK_SKILL, "pack:cap"),
        _APP_SKILL: _tracked(tmp_path, _APP_SKILL, "app:dataset"),
    })
    orphans = rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",),
                                   reconcile_owners=frozenset({"app:dataset"}))
    assert orphans == [rf.Orphan(_APP_SKILL, "removed")]
    assert (tmp_path / _PACK_SKILL).exists() and _PACK_SKILL in m.entries


@pytest.mark.parametrize("owner", ["pack:cap", "core", "plugin:x", "app", "app:"])
def test_reconcile_owners_refuses_anything_but_an_app_owner(tmp_path, owner):
    """An omitted pack plan is not a removal plan: enforced, not assumed."""
    m = mf.Manifest(entries={_PACK_SKILL: _tracked(tmp_path, _PACK_SKILL, "pack:cap")})
    with pytest.raises(ValueError, match="app: owners only"):
        rf.reconcile_dropped([], m, tmp_path, prefixes=(".claude/skills/",),
                             reconcile_owners=frozenset({"app:dataset", owner}))
    assert (tmp_path / _PACK_SKILL).exists() and _PACK_SKILL in m.entries


def test_source_sha256_is_recorded_for_app_renders_only(tmp_path):
    m = mf.Manifest()
    core = rf.Artifact(rel=PLAN_SKILL, kind="generated", render=lambda: b"core\n",
                       source="templates/commands/dk-plan.md", agent="claude")
    app_art = rf.Artifact(rel=_APP_SKILL, kind="generated", render=lambda: b"app\n",
                          source="harness/dataset/skills/onboard/SKILL.md", owner="app:dataset",
                          agent="claude", source_sha256="ab" * 32)
    rf._record(m, core, "c" * 64, "3.1.0")
    rf._record(m, app_art, "d" * 64, "3.1.0")
    mf.save(tmp_path, m, dkify_version="3.1.0")
    rows = json.loads((tmp_path / ".dk/manifest.json").read_text())["entries"]
    assert "source_sha256" not in rows[PLAN_SKILL]
    assert rows[_APP_SKILL]["source_sha256"] == "ab" * 32
    assert rows[_APP_SKILL]["owner"] == "app:dataset"
    assert mf.load(tmp_path).entries[_APP_SKILL].source_sha256 == "ab" * 32
