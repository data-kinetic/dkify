"""Characterize released-consumer upgrades and guard each dry step. [NOLOG]"""
import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()
GOLDEN = Path(__file__).parent / "golden" / "upgrade"


@pytest.mark.parametrize("fixture,version", [
    ("scaffold_251", "2.5.1"), ("scaffold_260", "2.6.0"),
])
def test_released_goose_nonvolatile_files_match_archive(fixture, version, request):
    root = request.getfixturevalue(fixture)
    archive = Path(__file__).parent / f"fixtures/scaffold-{version}.tar.gz"
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            rel = Path(member.name)
            if not member.isfile() or ".goose" not in rel.parts:
                continue
            if rel.name == "slash-commands.yaml":
                continue
            assert (root / rel).read_bytes() == tar.extractfile(member).read(), rel


def _tree_hash(root: Path) -> str:
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


def _index_hash(root: Path) -> str:
    listed = subprocess.run(["git", "ls-files", "-s"], cwd=root, check=True,
                            capture_output=True).stdout
    return hashlib.sha256(listed).hexdigest()


def _snapshot(root: Path) -> dict:
    manifest = mf.load(root)
    entries = manifest.entries_digest()
    for rel, entry in manifest.entries.items():
        if entry.volatile:
            entries[rel] = "<volatile>"
    return {
        "entries": entries,
        "config_sha256": mf.sha256_file(root / ".dk/config.yaml"),
        "distributor_tree": mf.tree_hash(root / ".dk/distributor"),
        "index_sha256": _index_hash(root),
    }


@pytest.mark.parametrize("with_harness", [False, True], ids=["no-harness", "harness"])
def test_every_step_writes_nothing_when_dry(rc1_project, monkeypatch, with_harness):
    from dkify.scaffold.upgrade_steps import UPGRADE_STEPS, UpgradeCtx

    monkeypatch.chdir(rc1_project)
    if with_harness:
        # The `app_harnesses` step plans renders under --check; it must still write nothing.
        from tests.app_harness_fixtures import make_harness

        make_harness(rc1_project, "dataset", skills={"onboard": "Onboard.\n"})
    ctx = UpgradeCtx.from_flags(rc1_project, check_only=True)
    for step in UPGRADE_STEPS:
        before_tree, before_index = _tree_hash(rc1_project), _index_hash(rc1_project)
        try:
            step.run(ctx)
        except typer.Exit:
            assert step.name == "summary"
        assert _tree_hash(rc1_project) == before_tree, f"step {step.name} wrote under --check"
        assert _index_hash(rc1_project) == before_index, f"step {step.name} changed index"


@pytest.mark.parametrize("fixture", ["rc1_project", "scaffold_251", "scaffold_260"])
def test_check_then_apply_matches_golden(fixture, request, monkeypatch):
    root = request.getfixturevalue(fixture)
    monkeypatch.chdir(root)
    before_tree, before_index = _tree_hash(root), _index_hash(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert _tree_hash(root) == before_tree
    assert _index_hash(root) == before_index
    applied = runner.invoke(app, ["upgrade"])
    after_tree, after_index = _tree_hash(root), _index_hash(root)
    after = runner.invoke(app, ["upgrade", "--check"])
    assert after.exit_code == 0, after.output
    got = {
        "check_exit": check.exit_code,
        "apply_exit": applied.exit_code,
        "post_check_exit": after.exit_code,
        "post_check_writes_nothing": (_tree_hash(root), _index_hash(root)) ==
        (after_tree, after_index),
        "snapshot": _snapshot(root),
    }
    if os.environ.get("DKIFY_CAPTURE_GOLDEN") == "1":
        target = Path(os.environ.get("DKIFY_GOLDEN_DIR", str(GOLDEN))) / f"{fixture}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(got, sort_keys=True, indent=2) + "\n")
    else:
        target = GOLDEN / f"{fixture}.json"
    assert got == json.loads(target.read_text())


@pytest.mark.parametrize("fixture", ["rc1_project", "scaffold_251", "scaffold_260"])
def test_sc006_no_harness_upgrade_is_identical_without_the_app_step(fixture, request,
                                                                     monkeypatch):
    """SC-006 (spec 015 T012): with no `harness/`, the `app_harnesses` step changes nothing.

    `upgrade --check` output, exit code and tree are identical with the step and without
    it, and after the apply `upgrade --check` exits 0 before anything is compared with a
    golden (lesson 2026-09-26).
    """
    from dkify.scaffold import upgrade_steps as steps

    root = request.getfixturevalue(fixture)
    monkeypatch.chdir(root)
    assert not (root / "harness").exists()
    full = steps.UPGRADE_STEPS
    without = tuple(s for s in full if s.name != "app_harnesses")
    assert len(without) == len(full) - 1

    def check(step_list):
        monkeypatch.setattr(steps, "UPGRADE_STEPS", step_list)
        before = (_tree_hash(root), _index_hash(root))
        result = runner.invoke(app, ["upgrade", "--check"])
        assert (_tree_hash(root), _index_hash(root)) == before
        return result.exit_code, result.output

    assert check(full) == check(without)
    monkeypatch.setattr(steps, "UPGRADE_STEPS", full)
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    after = check(full)
    assert after[0] == 0, after[1]
    assert after == check(without)
    assert not (root / "harness").exists()
    assert not [r for r, e in mf.load(root).entries.items() if e.owner.startswith("app:")]
