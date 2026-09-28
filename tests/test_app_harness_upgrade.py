"""`dkify upgrade` with app harnesses: the pre-write step, stale detection (spec 015).

FR-010, FR-012, FR-017-FR-020, SC-003, US-2; amendment A003. Every input is built with
`make_harness`, and every "writes nothing" claim is a tree hash taken before and after.
[NOHRN] [NOLOG]
"""
from __future__ import annotations

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from tests.app_harness_fixtures import make_harness

runner = CliRunner()
AGENTS = ("claude", "codex", "goose")
PILOT = {v: f"Do the {v} step.\n" for v in ("onboard", "status", "doctor", "retire")}


def _tree(root) -> str:
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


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
    assert names[:3] == ["preflight", "app_harnesses", "commands"]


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
    assert "pack:other" in " ".join(result.output.split())
    assert _tree(root) == before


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
    rel = ".claude/skills/cap.setup/SKILL.md"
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
