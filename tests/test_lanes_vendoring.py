"""Lane migration retires released dkd trees and uses the packaged runtime. [NOLOG]

Real 2.6.0 tree bytes exercise trusted retirement, while edited files, unknown files
and links prove user work survives in verified backup before the old tree disappears.
"""

from __future__ import annotations

import tarfile
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf
from dkify.pipeline.retry_policy import packaged_dkd_module

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures"
SEEDS = {".dk/distributor.yaml": "distributor.yaml", ".dk/prices.yaml": "prices.yaml",
         ".dk/models.yaml": "models.yaml"}
LANES = ("fast", "docs", "mid", "premium", "judge")


def _as_260(root: Path, *, edit_gates: bool = False) -> None:
    """What `dkify init --distributor on` under 2.6.0 left: its seeds (recorded in the
    manifest) and a vendored dkd with no lanes.py and the two files 2.6.0 still shipped."""
    m = mf.load(root)
    for rel, name in SEEDS.items():
        data = (FIXTURES / "scaffold-2.6.0" / name).read_bytes()
        (root / rel).write_bytes(data)
        m.entries[rel].sha256 = mf.sha256_bytes(data)
    mf.save(root, m, dkify_version="2.6.0")
    with tarfile.open(FIXTURES / "scaffold-2.6.0.tar.gz") as archive:
        members = [m for m in archive.getmembers()
                   if m.name.removeprefix("./").startswith(".dk/distributor/")]
        archive.extractall(root, members=members, filter="data")
    dist = root / ".dk/distributor"
    if edit_gates:
        gates = dist / "src/dkd/verify/gates.py"
        gates.write_text(gates.read_text() + "\n# my local gate tweak\n")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True, check=False)
    result = runner.invoke(app, ["init", "x", "--ai", "claude", "--no-git",
                                 "--no-interactive", "--distributor", "on"])
    assert result.exit_code == 0, result.output
    return tmp_path


def _vendored_dkd_lanes(root: Path) -> list[str]:
    """Load migrated config through the packaged runtime that now executes it."""
    config = packaged_dkd_module("config").DistributorConfig.load(root / ".dk/distributor.yaml")
    return [config.registry.get(alias).alias for alias in LANES]


def _legacy_roster_is_preserved(root: Path) -> None:
    # The 2.6.0 distributor roster included opt-in aliases and provider
    # requirements. Sparse migration must retain those explicit choices.
    raw = yaml.safe_load((root / ".dk/distributor.yaml").read_text())
    original = yaml.safe_load((FIXTURES / "scaffold-2.6.0/distributor.yaml").read_text())
    assert raw["models"] == original["models"]
    assert raw["providers"] == original["providers"]


def test_a_stock_260_project_retires_dkd_and_packaged_runtime_loads_every_lane(project):
    _as_260(project)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert "Blocked" not in check.output, check.output
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "Blocked" not in result.output, result.output
    dist = project / ".dk/distributor"
    assert not dist.exists()
    _legacy_roster_is_preserved(project)
    assert _vendored_dkd_lanes(project) == list(LANES)


def test_an_edited_retired_file_is_backed_up_before_lane_migration(project):
    _as_260(project, edit_gates=True)
    edited = project / ".dk/distributor/src/dkd/verify/gates.py"
    before = edited.read_bytes()
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert "src/dkd/verify/gates.py" in check.output
    assert edited.read_bytes() == before
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "src/dkd/verify/gates.py" in result.output
    backups = list((project / ".dk/.upgrade-backup").rglob("gates.py"))
    assert backups and backups[0].read_bytes() == before
    assert not edited.exists()
    assert not (project / ".dk/distributor").exists()
    _legacy_roster_is_preserved(project)
    from dkify.config.layered import effective
    models = effective("models", project)["models"]
    legacy = yaml.safe_load((FIXTURES / "scaffold-2.6.0/models.yaml").read_text())["models"]
    renamed = {"premium": "impl-premium", "mid": "impl-mid", "docs": "docs-cheap"}
    assert set(models) == set(renamed)
    for lane, old in renamed.items():
        # The immutable native rows have no dkd selection. Keep that exact
        # absence and every explicit native field; distributor providers stay
        # in distributor.yaml, checked by _legacy_roster_is_preserved above.
        assert models[lane] == legacy[old]
        assert ("dkd" in models[lane]) == ("dkd" in legacy[old])
    assert "fast" not in models and "judge" not in models
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_force_backs_up_an_edited_file_and_retires_dkd(project):
    _as_260(project, edit_gates=True)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert "Blocked" not in result.output, result.output
    backups = list((project / ".dk/.upgrade-backup").rglob("gates.py"))
    assert backups and "# my local gate tweak" in backups[0].read_text()
    assert not (project / ".dk/distributor").exists()
    assert _vendored_dkd_lanes(project) == list(LANES)


def _outcome_is_consistent(project: Path, result) -> str:
    """Retirement and lane migration converge on the packaged runtime together."""
    assert result.exit_code == 0, result.output
    assert not (project / ".dk/distributor").exists()
    _legacy_roster_is_preserved(project)
    assert _vendored_dkd_lanes(project) == list(LANES)
    return "retired"


def test_force_with_an_orphan_directory_of_regular_files_retires(project):
    _as_260(project)
    extra = project / ".dk/distributor/src/dkd/verify/mine"
    extra.mkdir(parents=True)
    (extra / "notes.py").write_text("# my own module\n")
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result) == "retired"
    assert list((project / ".dk/.upgrade-backup").rglob("notes.py"))


def test_force_with_an_orphan_symlink_preserves_link_text(project, tmp_path_factory):
    _as_260(project)
    outside = tmp_path_factory.mktemp("elsewhere") / "shared.py"
    outside.write_text("# lives outside the project\n")
    link = project / ".dk/distributor/src/dkd/verify/shared.py"
    link.symlink_to(outside)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result) == "retired"
    saved = list((project / ".dk/.upgrade-backup").rglob("shared.py"))
    assert len(saved) == 1 and saved[0].is_symlink() and saved[0].readlink() == outside
    assert outside.read_text() == "# lives outside the project\n"  # never followed


def test_force_with_an_orphan_symlinked_directory_preserves_link_and_follows_nothing(
        project, tmp_path_factory):
    _as_260(project)
    elsewhere = tmp_path_factory.mktemp("shared-dir")
    (elsewhere / "helpers.py").write_text("# shared helpers\n")
    (project / ".dk/distributor/src/dkd/verify/shared").symlink_to(elsewhere,
                                                                   target_is_directory=True)
    result = runner.invoke(app, ["upgrade", "--force"])
    outcome = _outcome_is_consistent(project, result)
    assert (elsewhere / "helpers.py").read_text() == "# shared helpers\n"
    assert outcome == "retired"
    saved = list((project / ".dk/.upgrade-backup").rglob("shared"))
    assert len(saved) == 1 and saved[0].is_symlink() and saved[0].readlink() == elsewhere


def test_force_with_an_orphan_directory_holding_a_symlink_preserves_it(project, tmp_path_factory):
    """Nested user files and links survive retirement in the verified backup."""
    _as_260(project)
    target = tmp_path_factory.mktemp("elsewhere") / "tool.py"
    target.write_text("# a shared tool\n")
    mine = project / ".dk/distributor/src/dkd/verify/mine"
    mine.mkdir(parents=True)
    (mine / "notes.py").write_text("# my own module\n")
    (mine / "tool.py").symlink_to(target)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result) == "retired"
    saved = list((project / ".dk/.upgrade-backup").rglob("tool.py"))
    assert len(saved) == 1 and saved[0].is_symlink() and saved[0].readlink() == target
    assert target.read_text() == "# a shared tool\n"
