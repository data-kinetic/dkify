"""`dkify upgrade` with app harnesses: the pre-write step, stale detection (spec 015).

FR-010, FR-012, FR-017-FR-020, SC-003, US-2; amendment A003. Every input is built with
`make_harness`, and every "writes nothing" claim is a tree hash taken before and after.
[NOHRN] [NOLOG]
"""
from __future__ import annotations

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from tests.app_harness_fixtures import make_harness

runner = CliRunner()
AGENTS = ("claude", "codex", "goose")
PILOT = {v: f"Do the {v} step.\n" for v in ("onboard", "status", "doctor", "retire")}


def _tree(root) -> tuple:
    """File contents AND directories: `tree_hash` sees files only, so an empty directory
    created by a refused run would otherwise pass unnoticed."""
    ignore = mf.TREE_IGNORE + (".git",)
    dirs = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_dir() and not set(p.relative_to(root).parts) & set(ignore))
    return mf.tree_hash(root, ignore=ignore), dirs


def _app_rows(root, owner="app:dataset") -> dict:
    return {rel: e for rel, e in mf.load(root).entries.items() if e.owner == owner}


def _renders(root, cid) -> list[str]:
    return [f".claude/skills/{cid}/SKILL.md", f".codex/skills/{cid}/SKILL.md",
            f".goose/recipes/{cid}.yaml"]


def _pilot(scaffold_factory):
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset", skills=PILOT)
    return root


def _set_packs(root, packs) -> None:
    path = root / ".dk/config.yaml"
    config = yaml.safe_load(path.read_text())
    config["packs"] = list(packs)
    path.write_text(yaml.safe_dump(config, sort_keys=False))


# ---------- T009: the `app_harnesses` step ----------


def test_the_step_runs_directly_after_preflight():
    from dkify.scaffold.upgrade_steps import UPGRADE_STEPS

    names = [s.name for s in UPGRADE_STEPS]
    assert names[:4] == ["preflight", "app_harnesses", "pack_command_ids", "commands"]


def test_upgrade_renders_and_records_the_harness(scaffold_factory):
    root = _pilot(scaffold_factory)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    rows = _app_rows(root)
    assert len(rows) == 12
    for verb in PILOT:
        for rel in _renders(root, f"dataset-{verb}"):
            assert (root / rel).is_file() and rel in rows


def test_packs_flag_still_includes_the_app_plan(scaffold_factory):
    root = _pilot(scaffold_factory)
    result = runner.invoke(app, ["upgrade", "--packs"])
    assert result.exit_code == 0, result.output
    assert len(_app_rows(root)) == 12


def test_an_override_for_an_app_command_is_ignored_and_warned(scaffold_factory):
    root = _pilot(scaffold_factory)
    override = root / ".dk/overrides/commands/dataset-onboard.md"
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text("---\ndescription: hijack\n---\nOVERRIDDEN BODY\n")
    check = runner.invoke(app, ["upgrade", "--check"])
    assert ".dk/overrides/commands/dataset-onboard.md" in check.output
    assert "ignored" in check.output
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    assert ".dk/overrides/commands/dataset-onboard.md" in applied.output
    render = (root / ".claude/skills/dataset-onboard/SKILL.md").read_text()
    assert "Do the onboard step." in render and "OVERRIDDEN" not in render


def test_an_invalid_harness_blocks_upgrade_and_check_before_any_write(scaffold_factory):
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset", skills={"onboard": {"description": None}},
                 extra={"lanes": 1})
    before, manifest = _tree(root), (root / ".dk/manifest.json").read_bytes()
    for argv in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1, result.output
        assert "skills[0].source" in result.output and "lanes" in result.output
        assert _tree(root) == before
        assert (root / ".dk/manifest.json").read_bytes() == manifest


def test_an_unmet_requires_blocks_upgrade_before_any_write(scaffold_factory, monkeypatch):
    import dkify

    root = _pilot(scaffold_factory)
    (root / "harness/dataset/harness.yaml").write_text(
        (root / "harness/dataset/harness.yaml").read_text().replace(">=3.0.0rc1,<4", ">=3.1,<4"))
    monkeypatch.setattr(dkify, "__version__", "3.0.2")
    before = _tree(root)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1, result.output
    assert "dataset" in result.output and ">=3.1,<4" in result.output and "3.0.2" in result.output
    assert _tree(root) == before


def test_a_refused_harness_gets_no_render_and_no_row(scaffold_factory):
    """Structural refusal: `data` and `data-set` overlap (A003), so neither renders."""
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "data", skills={"set-onboard": "x\n"})
    make_harness(root, "data-set", skills={"onboard": "y\n"})
    before = _tree(root)
    for argv in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1, result.output
        assert "app:data" in result.output and "app:data-set" in result.output
        assert _tree(root) == before
    rows = mf.load(root).entries
    assert not [r for r, e in rows.items() if e.owner.startswith("app:")]
    assert not (root / ".claude/skills/data-set-onboard").exists()


def test_a_dash_prefix_overlap_with_an_installed_pack_is_refused_with_the_rule(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    _set_packs(root, ["ci"])
    make_harness(root, "ci-tools", skills={"lint": "Lint.\n"})
    before = _tree(root)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1, result.output
    assert "app:ci-tools" in result.output and "pack:ci" in result.output
    flat = " ".join(result.output.split())
    assert "in either order" in flat and "ci-tools" in flat and "pack `ci`" in flat
    assert _tree(root) == before
    assert not (root / ".claude/skills/ci-tools-lint").exists()


def test_a_render_path_owned_by_another_owner_is_refused(scaffold_factory):
    root = _pilot(scaffold_factory)
    manifest = mf.load(root)
    rel = ".claude/skills/dataset-onboard/SKILL.md"
    manifest.entries[rel] = mf.Entry(sha256="0" * 64, cls="generated", source="x", owner="pack:other")
    mf.save(root, manifest, dkify_version="3.0.0rc3")
    before = _tree(root)
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1, result.output
    flat = " ".join(result.output.split())
    assert "pack:other" in flat
    # A path collision is not a namespace overlap, so A003's rule is not printed.
    assert "in either order" not in flat
    assert _tree(root) == before


def test_a_planned_pack_path_is_checked_before_any_write(scaffold_factory):
    """`--packs` paths are checked in the pre-write step, not after `commands` writes."""
    import typer
    import pytest

    from dkify.scaffold.upgrade_steps import app_harness_gate

    root = _pilot(scaffold_factory)
    with pytest.raises(typer.Exit):
        app_harness_gate(root, _templates(), ["claude"], mf.load(root),
                         other_paths={".claude/skills/dataset-onboard/SKILL.md": "pack:cap"})


def _templates():
    from dkify.scaffold.init import _find_templates_dir

    return _find_templates_dir()


# ---------- review: a removed harness does not block its successor ----------


def _successor(scaffold_factory, *, edit: bool):
    import shutil

    root = scaffold_factory(agents=("claude",))
    make_harness(root, "data", skills={"set-onboard": "x\n"})
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    rel = ".claude/skills/data-set-onboard/SKILL.md"
    if edit:
        (root / rel).write_text((root / rel).read_text() + "my edit\n")
    shutil.rmtree(root / "harness/data")
    make_harness(root, "data-set", skills={"onboard": "y\n"})
    return root, rel


def test_a_successor_takes_over_a_pristine_render_of_a_removed_harness(scaffold_factory):
    root, rel = _successor(scaffold_factory, edit=False)
    before = _tree(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert _tree(root) == before
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    rows = mf.load(root).entries
    assert rows[rel].owner == "app:data-set"
    assert rows[rel].source == "harness/data-set/skills/onboard/SKILL.md"
    assert "y" in (root / rel).read_text()
    assert not [r for r, e in rows.items() if e.owner == "app:data"]
    again = runner.invoke(app, ["upgrade", "--check"])
    assert again.exit_code == 0, again.output


def test_adopt_hands_nothing_over_until_an_upgrade_writes_the_file(scaffold_factory):
    root, rel = _successor(scaffold_factory, edit=False)
    old = mf.load(root).entries[rel]
    adopt = runner.invoke(app, ["upgrade", "--adopt"])
    assert adopt.exit_code == 0, adopt.output
    row = mf.load(root).entries[rel]
    assert (row.owner, row.source, row.source_sha256) == (old.owner, old.source,
                                                          old.source_sha256)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    row = mf.load(root).entries[rel]
    assert row.owner == "app:data-set"
    assert row.source == "harness/data-set/skills/onboard/SKILL.md"
    assert row.sha256 == mf.sha256_file(root / rel)


def test_a_successor_identical_render_still_changes_owner(scaffold_factory):
    """Same bytes under the new owner: the file stays, but its row moves."""
    import shutil

    root = scaffold_factory(agents=("claude",))
    same = {"body": "Body.\n", "description": "Same."}
    make_harness(root, "data", skills={"set-onboard": same})
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    rel = ".claude/skills/data-set-onboard/SKILL.md"
    rendered = (root / rel).read_bytes()
    shutil.rmtree(root / "harness/data")
    make_harness(root, "data-set", skills={"onboard": same})
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output  # the manifest row is pending
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert (root / rel).read_bytes() == rendered
    assert mf.load(root).entries[rel].owner == "app:data-set"
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_an_edited_render_of_a_removed_harness_blocks_its_successor_with_the_fix(scaffold_factory):
    root, rel = _successor(scaffold_factory, edit=True)
    before = _tree(root)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1, result.output
    flat = " ".join(result.output.split())
    assert rel in flat and "app:data" in flat and "delete or rename" in flat
    assert "in either order" not in flat
    assert _tree(root) == before
    (root / rel).unlink()
    retry = runner.invoke(app, ["upgrade"])
    assert retry.exit_code == 0, retry.output
    assert mf.load(root).entries[rel].owner == "app:data-set"


def test_an_empty_harness_directory_counts_as_removed(scaffold_factory):
    """An un-checked-out submodule leaves `harness/<name>/` empty: its renders prune."""
    import shutil

    root = _pilot(scaffold_factory)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    shutil.rmtree(root / "harness/dataset")
    (root / "harness/dataset").mkdir()
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert not _app_rows(root)


def test_a_deleted_harness_prunes_its_pristine_renders(scaffold_factory):
    root = _pilot(scaffold_factory)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    (root / "harness/dataset/harness.yaml").unlink()
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert (root / ".claude/skills/dataset-onboard/SKILL.md").is_file()
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert not _app_rows(root)
    assert not (root / ".claude/skills/dataset-onboard/SKILL.md").exists()


def test_the_pack_rule_is_not_weakened(scaffold_factory):
    """A pack row absent from a bare upgrade's plan is still kept (lesson 2026-09-12)."""
    root = _pilot(scaffold_factory)
    manifest = mf.load(root)
    rel = ".claude/skills/cap-setup/SKILL.md"
    (root / rel).parent.mkdir(parents=True)
    (root / rel).write_text("pack body\n")
    manifest.entries[rel] = mf.Entry(sha256=mf.sha256_file(root / rel), cls="generated",
                                     source="packs/cap", owner="pack:cap")
    mf.save(root, manifest, dkify_version="3.0.0rc3")
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert (root / rel).is_file() and rel in mf.load(root).entries


# ---------- T013: US-2, a stale render fails the check ----------


def _named_app_paths(output: str) -> set[str]:
    return {tok for line in output.splitlines() for tok in line.split()
            if tok.startswith((".claude/", ".codex/", ".goose/")) and "dataset-" in tok}


def test_an_edited_skill_makes_check_name_exactly_its_three_renders(scaffold_factory):
    root = _pilot(scaffold_factory)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    source = root / "harness/dataset/skills/onboard/SKILL.md"
    source.write_text(source.read_text() + "One more step.\n")
    before, manifest = _tree(root), (root / ".dk/manifest.json").read_bytes()

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code != 0, check.output
    assert _named_app_paths(check.output) == set(_renders(root, "dataset-onboard"))
    assert _tree(root) == before
    assert (root / ".dk/manifest.json").read_bytes() == manifest

    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    for rel in _renders(root, "dataset-onboard"):
        assert "One more step." in (root / rel).read_text()
    again = runner.invoke(app, ["upgrade", "--check"])
    assert again.exit_code == 0, again.output


def test_a_hand_edited_render_is_reported_and_kept(scaffold_factory):
    root = _pilot(scaffold_factory)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    render = root / ".codex/skills/dataset-status/SKILL.md"
    render.write_text(render.read_text() + "my local note\n")

    check = runner.invoke(app, ["upgrade", "--check"])
    # Core semantics for `upgrade --check` (clarification Q1): a local edit is not drift.
    assert check.exit_code == 0, check.output
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    flat = " ".join(applied.output.split())
    assert "locally modified" in flat and ".codex/skills/dataset-status/SKILL.md" in flat
    assert render.read_text().endswith("my local note\n")
    assert _app_rows(root)[".codex/skills/dataset-status/SKILL.md"].sha256 != mf.sha256_file(render)


def test_a_version_only_change_reports_nothing_stale(scaffold_factory):
    root = _pilot(scaffold_factory)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    path = root / "harness/dataset/harness.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["version"] = "0.2.0"
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    before = _tree(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output
    assert _named_app_paths(check.output) == set()
    assert _tree(root) == before


# ---------- T016: US-4, removal and blocking through `upgrade` ----------


def _rendered_pilot(scaffold_factory):
    root = _pilot(scaffold_factory)
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    return root


def _state(root) -> tuple[str, bytes]:
    return _tree(root), (root / ".dk/manifest.json").read_bytes()


def test_a_removed_skill_prunes_its_pristine_renders_and_keeps_an_edited_one(scaffold_factory):
    root = _rendered_pilot(scaffold_factory)
    edited = ".codex/skills/dataset-retire/SKILL.md"
    (root / edited).write_text((root / edited).read_text() + "my note\n")
    make_harness(root, "dataset", skills={v: b for v, b in PILOT.items() if v != "retire"})

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    rows = _app_rows(root)
    for rel in (".claude/skills/dataset-retire/SKILL.md", ".goose/recipes/dataset-retire.yaml"):
        assert not (root / rel).exists() and rel not in rows
    assert (root / edited).read_text().endswith("my note\n") and edited in rows
    flat = " ".join(result.output.split())
    assert "orphans" in flat and edited in flat
    assert len(rows) == 10  # 9 live renders + the kept edited one


def test_a_deleted_harness_prunes_every_pristine_render_and_keeps_every_edited_one(
        scaffold_factory):
    """SC-004: 100% of pristine renders pruned, 100% of edited ones kept with their rows."""
    root = _rendered_pilot(scaffold_factory)
    rows = _app_rows(root)
    edited = sorted(rows)[::4]
    for rel in edited:
        (root / rel).write_text((root / rel).read_text() + "local\n")
    (root / "harness/dataset/harness.yaml").unlink()

    before = _state(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code != 0, check.output
    flat = " ".join(check.output.split())
    for rel in set(rows) - set(edited):
        assert rel in flat, rel  # every would-be prune is named
    assert _state(root) == before

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    after = _app_rows(root)
    assert sorted(after) == edited
    for rel in set(rows) - set(edited):
        assert not (root / rel).exists()
    for rel in edited:
        assert (root / rel).read_text().endswith("local\n")


def test_an_invalid_harness_changes_no_file_of_any_owner(scaffold_factory):
    """FR-020 after a render: a now-invalid harness blocks; nothing is written or pruned."""
    root = _rendered_pilot(scaffold_factory)
    source = root / "harness/dataset/skills/onboard/SKILL.md"
    source.write_text(source.read_text() + "A change upgrade would render.\n")
    make_harness(root, "dataset", skills={**PILOT, "status": {"description": None}},
                 extra={"lanes": 2})
    (root / ".claude/skills/dk-plan/SKILL.md").unlink()  # core work upgrade would do
    before = _state(root)
    for argv in (["upgrade", "--check"], ["upgrade"], ["upgrade", "--packs"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1, result.output
        assert "lanes" in result.output and "skills[1].source" in result.output
        assert _state(root) == before


def test_upgrade_packs_with_an_installed_pack_still_includes_the_app_plan(scaffold_factory):
    """`--packs` refreshes packs; an app owner is never mistaken for an omitted one."""
    root = _rendered_pilot(scaffold_factory)
    _set_packs(root, ["cap"])
    result = runner.invoke(app, ["upgrade", "--packs"])
    assert result.exit_code == 0, result.output
    rows = mf.load(root).entries
    assert len([e for e in rows.values() if e.owner == "app:dataset"]) == 12
    assert [e for e in rows.values() if e.owner == "pack:cap"]
    again = runner.invoke(app, ["upgrade", "--packs", "--check"])
    assert again.exit_code == 0, again.output


def test_a_zero_skill_harness_blocks_the_run_and_keeps_its_renders(scaffold_factory):
    """Owner ruling (amendment A004): zero skills is invalid and blocks; it never prunes."""
    root = _rendered_pilot(scaffold_factory)
    path = root / "harness/dataset/harness.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["skills"] = []
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    rows = _app_rows(root)
    before = _state(root)
    for argv in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1, result.output
        assert "skills: must be a non-empty list" in result.output
        assert _state(root) == before
    assert _app_rows(root).keys() == rows.keys()
    for rel in rows:
        assert (root / rel).is_file()


def test_the_gate_never_hands_on_a_valid_harness_as_vanished(scaffold_factory):
    """Only a harness whose harness.yaml is gone is reconciled with no files (FR-019)."""
    from dkify.scaffold.upgrade_steps import app_harness_gate

    root = _rendered_pilot(scaffold_factory)
    gate = app_harness_gate(root, _templates(), list(AGENTS), mf.load(root))
    assert gate.vanished == frozenset()
    (root / "harness/dataset/harness.yaml").unlink()
    gate = app_harness_gate(root, _templates(), list(AGENTS), mf.load(root))
    assert gate.vanished == frozenset({"app:dataset"})


# ---------- T017: US-5 / SC-005, every namespace case through init and upgrade ----------

INIT_FLAGS = ("--no-git", "--no-interactive", "--no-github-ci", "--no-runtime")
MODES = ("init", "upgrade")


def _project_for(mode, scaffold_factory, tmp_path, monkeypatch, *, packs=()):
    """`upgrade`: a scaffolded project. `init`: an empty directory. Either is the cwd."""
    if mode == "upgrade":
        root = scaffold_factory(agents=("claude",))
        if packs:
            _set_packs(root, packs)
        return root
    root = tmp_path / "fresh"
    root.mkdir()
    monkeypatch.chdir(root)
    return root


def _run(mode, *, packs=(), force=False):
    if mode == "init":
        argv = ["init", "demo", "--ai", "claude", *INIT_FLAGS]
        if packs:
            argv += ["--packs", ",".join(packs)]
        return [runner.invoke(app, argv + (["--force"] if force else []))]
    return [runner.invoke(app, ["upgrade", "--check"]), runner.invoke(app, ["upgrade"])]


def _assert_refused(root, mode, needles, *, packs=(), force=False):
    """Every run exits 1 before writing (tree hash unchanged) and names `needles`."""
    before = _tree(root)
    for result in _run(mode, packs=packs, force=force):
        assert result.exit_code == 1, result.output
        flat = " ".join(result.output.split())
        for needle in needles:
            assert needle in flat, (needle, flat)
        assert _tree(root) == before


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name, reason", [
    ("dk", "is reserved for core (dk, dk-*)"),
    ("dk-foo", "is reserved for core (dk, dk-*)"),
    # `plane` is reserved for a plugin, and is also a core verb (dk-plane), which the
    # validator reports first.
    ("plane", "is a core verb (the bare alias of dk-plane)"),
    ("hubspot", "is reserved for a plugin"),
    ("google", "is reserved for a plugin"),
    ("slack", "is reserved for a plugin"),
    ("plaid", "is reserved for a plugin"),
    ("plan", "is a core verb (the bare alias of dk-plan)"),
    ("specify", "is a core verb (the bare alias of dk-specify)"),
])
def test_a_reserved_harness_name_is_refused(scaffold_factory, tmp_path, monkeypatch, mode, name,
                                            reason):
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch)
    make_harness(root, name, skills={"go": "Go.\n"})
    _assert_refused(root, mode, [f"'{name}' {reason}"])


@pytest.fixture
def hyphenated_core_verb(monkeypatch):
    """Install a catalog with `dk-release-notes`: no core verb is hyphenated today (SC-005).

    Returns the installer rather than patching at setup, so a test can scaffold its project
    with the REAL catalog first: `init` under this catalog fails ("Unknown core command"),
    and a scaffold built after the patch would test that failure instead (#498).
    """
    import dataclasses

    from dkify import commands

    real = commands.load_catalog

    def with_release_notes(templates_dir):
        specs = real(templates_dir)
        return (*specs, dataclasses.replace(specs[0], name="dk-release-notes"))

    return lambda: monkeypatch.setattr(commands, "load_catalog", with_release_notes)


@pytest.mark.parametrize("mode", MODES)
def test_an_id_equal_to_a_core_bare_alias_is_refused(scaffold_factory, tmp_path, monkeypatch,
                                                     mode, hyphenated_core_verb):
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch)
    hyphenated_core_verb()  # after the scaffold: only the run under test sees the verb
    make_harness(root, "release", skills={"notes": "Notes.\n"})
    _assert_refused(root, mode, ["harness release", "'release-notes'",
                                 "the bare alias of dk-release-notes"])


@pytest.mark.parametrize("mode", MODES)
def test_a_render_path_owned_by_core_is_refused(scaffold_factory, tmp_path, monkeypatch, mode):
    """`lessons` + `learned` renders where core's shared `lessons-learned` skill lives."""
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch)
    make_harness(root, "lessons", skills={"learned": "Mine.\n"})
    _assert_refused(root, mode, [".claude/skills/lessons-learned/SKILL.md of app:lessons",
                                 "already owned by core"])


def _record(root, rel, owner) -> None:
    manifest = mf.load(root)
    manifest.entries[rel] = mf.Entry(sha256="0" * 64, cls="generated", source="x", owner=owner)
    mf.save(root, manifest, dkify_version=manifest.dkify_version)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("owner", ["pack:cap", "app:other"])
def test_a_render_path_recorded_for_another_owner_is_refused(scaffold_factory, mode, owner):
    """A pack's row, or another (still present) harness's row, at the render path.

    `init` meets a manifest only when it re-initialises (`--force`) over a project.
    """
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    if owner == "app:other":
        make_harness(root, "other", skills={"thing": "Thing.\n"})
    rel = ".claude/skills/dataset-onboard/SKILL.md"
    _record(root, rel, owner)
    _assert_refused(root, mode, [f"{rel} of app:dataset is already owned by {owner}"],
                    force=mode == "init")


@pytest.mark.parametrize("mode", MODES)
def test_an_id_coincidence_between_harnesses_is_refused(scaffold_factory, tmp_path, monkeypatch,
                                                       mode):
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch)
    make_harness(root, "data", skills={"set-onboard": "x\n"})
    make_harness(root, "data-set", skills={"onboard": "y\n"})
    _assert_refused(root, mode, ["'data-set-onboard' of app:data-set is already owned by app:data"])


@pytest.mark.parametrize("mode", MODES)
def test_a_harness_named_after_an_installed_pack_is_refused(scaffold_factory, tmp_path,
                                                           monkeypatch, mode):
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch, packs=("cap",))
    make_harness(root, "cap", skills={"forecast": "Forecast.\n"})
    _assert_refused(root, mode, ["app:cap", "pack:cap"],
                    packs=("cap",) if mode == "init" else ())


@pytest.mark.parametrize("mode", MODES)
def test_a_hand_made_file_at_a_render_path_is_untracked_kept_and_drift(scaffold_factory, tmp_path,
                                                                      monkeypatch, mode):
    """Clarification Q2: not a collision. Kept and reported, counted as drift by
    `upgrade --check`, and replaced only by `--force`, after a backup."""
    root = _project_for(mode, scaffold_factory, tmp_path, monkeypatch)
    make_harness(root, "dataset")
    rel = ".claude/skills/dataset-onboard/SKILL.md"
    mine = root / rel
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_bytes(b"MY OWN SKILL\n")

    first = _run(mode)[-1]
    # `init` keeps it and succeeds (Stage 2 review); `upgrade` keeps it and, as for any
    # untracked file, reports the run incomplete.
    assert first.exit_code == (0 if mode == "init" else 1), first.output
    assert mine.read_bytes() == b"MY OWN SKILL\n"
    assert rel in " ".join(first.output.split())
    assert rel not in mf.load(root).entries
    if mode == "upgrade":
        flat = " ".join(first.output.split())
        assert ("a file dkify did not write sits where app:dataset renders: move it aside "
                "and rerun `dkify upgrade`, or `dkify upgrade --force` to replace it "
                "(backed up first)") in flat
        assert "--adopt" not in flat and "predates" not in flat

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1 and rel in check.output

    forced = runner.invoke(app, ["upgrade", "--force"])
    assert forced.exit_code == 0, forced.output
    backups = list((root / ".dk/.upgrade-backup").glob(f"*/{rel}"))
    assert [b.read_bytes() for b in backups] == [b"MY OWN SKILL\n"]
    assert b"MY OWN SKILL" not in mine.read_bytes()
    assert mf.load(root).entries[rel].owner == "app:dataset"


# ---------- T018: US-6, `requires.dkify` is enforced (FR-021) ----------


def _require(root, dkify_range: str) -> None:
    path = root / "harness/dataset/harness.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["requires"]["dkify"] = dkify_range
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


def test_an_unmet_requires_writes_prunes_and_records_nothing(scaffold_factory, monkeypatch):
    """With a pending render, a would-be prune and pending core work, nothing moves."""
    import dkify

    root = _rendered_pilot(scaffold_factory)
    source = root / "harness/dataset/skills/onboard/SKILL.md"
    source.write_text(source.read_text() + "A pending change.\n")
    make_harness(root, "dataset", skills={v: b for v, b in PILOT.items() if v != "retire"})
    (root / ".claude/skills/dk-plan/SKILL.md").unlink()
    _require(root, ">=3.1,<4")
    monkeypatch.setattr(dkify, "__version__", "3.0.2")
    before = _state(root)
    for argv in (["upgrade", "--check"], ["upgrade"], ["upgrade", "--packs"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 1, result.output
        flat = " ".join(result.output.split())
        assert "harness dataset" in flat and ">=3.1,<4" in flat and "3.0.2" in flat
        assert _state(root) == before


@pytest.mark.parametrize("dkify_range, ok", [(">=3.1", False), (">=3.1.0rc1", True),
                                             (">=3.1.0rc1,<4", True)])
def test_a_prerelease_satisfies_only_a_range_that_admits_it(scaffold_factory, monkeypatch,
                                                            dkify_range, ok):
    import dkify

    root = _pilot(scaffold_factory)
    _require(root, dkify_range)
    monkeypatch.setattr(dkify, "__version__", "3.1.0rc1")
    before = _state(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    if ok:
        assert "requires dkify" not in check.output
        result = runner.invoke(app, ["upgrade"])
        assert result.exit_code == 0, result.output
        assert len(_app_rows(root)) == 12
    else:
        assert check.exit_code == 1, check.output
        assert "requires dkify >=3.1, but this is dkify 3.1.0rc1" in " ".join(check.output.split())
        assert runner.invoke(app, ["upgrade"]).exit_code == 1
        assert _state(root) == before


# ---------- review: `--adopt` never adopts a hand-made file as a harness render ----------


def test_adopt_leaves_a_hand_made_file_at_a_render_path_untracked(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    rel = ".claude/skills/dataset-onboard/SKILL.md"
    mine = root / rel
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b"MINE\n")
    runner.invoke(app, ["upgrade"])

    adopt = runner.invoke(app, ["upgrade", "--adopt"])
    assert "a file dkify did not write sits where app:dataset renders" in " ".join(
        adopt.output.split())
    assert rel not in mf.load(root).entries
    assert mine.read_bytes() == b"MINE\n"
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1 and rel in check.output
    verify = runner.invoke(app, ["harness", "verify", "dataset"])
    assert verify.exit_code == 1
    assert f"untracked: {rel} exists with no manifest row" in verify.output
