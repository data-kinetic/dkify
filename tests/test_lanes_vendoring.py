"""#414 round 2: the lane migration and the dkd vendoring are one unit.

A stock 2.6.0 project with the distributor on holds `src/dkd/verify/gates.py` and
`tests/test_gates.py` as v2.6.0 shipped them. Their v2.6.0 hashes were missing from
`packs.RETIRED_VENDORED_FILES`, so `.dk/distributor/` read as edited, the refresh was
Blocked, `--force` did not unblock it, and the migration stripped `models:` from
distributor.yaml anyway: the 2.6 dkd left on disk failed with "models must be a non-empty
mapping". Now the stock files vendor cleanly; and when the refresh really is blocked (an
edited file), distributor.yaml and prices.yaml keep their pre-3.0 shape until it is not.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures"
SHIPPED_260 = FIXTURES / "retired-vendored" / "distributor-2.6.0"
RETIRED = ("src/dkd/verify/gates.py", "tests/test_gates.py")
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
    dist = root / ".dk/distributor"
    (dist / "src/dkd/lanes.py").unlink()
    for rel in RETIRED:
        (dist / rel).parent.mkdir(parents=True, exist_ok=True)
        (dist / rel).write_bytes((SHIPPED_260 / f"{rel}.shipped").read_bytes())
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
    """Load `.dk/distributor.yaml` through the PROJECT's vendored dkd, as `dkd run` does."""
    code = ("from dkd.config import DistributorConfig; "
            "c = DistributorConfig.load('.dk/distributor.yaml'); "
            f"print(','.join(c.registry.get(x).alias for x in {LANES!r}))")
    env = {**os.environ, "PYTHONPATH": str(root / ".dk/distributor/src")}
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                         capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip().split(",")


def test_a_stock_260_project_vendors_the_new_dkd_and_it_loads_every_lane(project):
    _as_260(project)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert "Blocked" not in check.output, check.output
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert "Blocked" not in result.output, result.output
    dist = project / ".dk/distributor"
    assert (dist / "src/dkd/lanes.py").is_file()
    assert not any((dist / rel).exists() for rel in RETIRED)
    assert "models" not in yaml.safe_load((project / ".dk/distributor.yaml").read_text())
    assert _vendored_dkd_lanes(project) == list(LANES)


def test_a_blocked_refresh_keeps_distributor_yaml_for_the_old_dkd_and_names_the_fix(project):
    _as_260(project, edit_gates=True)
    before = {rel: (project / rel).read_bytes()
              for rel in (".dk/distributor.yaml", ".dk/prices.yaml")}
    check = runner.invoke(app, ["upgrade", "--check"])
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "src/dkd/verify/gates.py" in flat and "dkify upgrade --force" in flat
    assert "kept .dk/distributor.yaml and .dk/prices.yaml in their pre-3.0 shape" in flat
    assert "would keep .dk/distributor.yaml" in " ".join(check.output.split())
    # The old dkd reads exactly what it read before: nothing it depends on moved.
    for rel, data in before.items():
        assert (project / rel).read_bytes() == data, rel
    assert yaml.safe_load(before[".dk/distributor.yaml"])["models"]
    assert not (project / ".dk/distributor/src/dkd/lanes.py").exists()
    # models.yaml has the lanes (with dkd columns) ready for when dkd is refreshed.
    models = yaml.safe_load((project / ".dk/models.yaml").read_text())["models"]
    assert all("dkd" in models[lane] for lane in LANES)


def test_force_backs_up_an_edited_file_and_vendors_the_new_dkd(project):
    _as_260(project, edit_gates=True)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert result.exit_code == 0, result.output
    assert "Blocked" not in result.output, result.output
    backups = list((project / ".dk/.upgrade-backup").rglob("gates.py"))
    assert backups and "# my local gate tweak" in backups[0].read_text()
    assert (project / ".dk/distributor/src/dkd/lanes.py").is_file()
    assert _vendored_dkd_lanes(project) == list(LANES)


def _outcome_is_consistent(project: Path, result, before: dict[str, bytes]) -> str:
    """Either the new dkd vendored and loads every lane, or it was held: the old files are
    byte-identical and the output names what blocked. Never a stripped distributor.yaml
    left for a dkd that cannot read it."""
    assert result.exit_code == 0, result.output
    if (project / ".dk/distributor/src/dkd/lanes.py").exists():
        assert _vendored_dkd_lanes(project) == list(LANES)
        return "vendored"
    for rel, data in before.items():
        assert (project / rel).read_bytes() == data, rel
    assert yaml.safe_load(before[".dk/distributor.yaml"])["models"]
    flat = " ".join(result.output.split())
    assert "kept .dk/distributor.yaml and .dk/prices.yaml in their pre-3.0 shape" in flat
    return "held"


def _before(project: Path) -> dict[str, bytes]:
    return {rel: (project / rel).read_bytes()
            for rel in (".dk/distributor.yaml", ".dk/prices.yaml")}


def test_force_with_an_orphan_directory_of_regular_files_vendors(project):
    _as_260(project)
    extra = project / ".dk/distributor/src/dkd/verify/mine"
    extra.mkdir(parents=True)
    (extra / "notes.py").write_text("# my own module\n")
    before = _before(project)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result, before) == "vendored"
    assert list((project / ".dk/.upgrade-backup").rglob("notes.py"))


def test_force_with_an_orphan_symlink_holds_and_names_it(project, tmp_path_factory):
    _as_260(project)
    outside = tmp_path_factory.mktemp("elsewhere") / "shared.py"
    outside.write_text("# lives outside the project\n")
    link = project / ".dk/distributor/src/dkd/verify/shared.py"
    link.symlink_to(outside)
    before = _before(project)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result, before) == "held"
    assert "src/dkd/verify/shared.py" in " ".join(result.output.split())
    assert outside.read_text() == "# lives outside the project\n"  # never followed


def test_force_with_an_orphan_symlinked_directory_holds_and_follows_nothing(
        project, tmp_path_factory):
    _as_260(project)
    elsewhere = tmp_path_factory.mktemp("shared-dir")
    (elsewhere / "helpers.py").write_text("# shared helpers\n")
    (project / ".dk/distributor/src/dkd/verify/shared").symlink_to(elsewhere,
                                                                   target_is_directory=True)
    before = _before(project)
    result = runner.invoke(app, ["upgrade", "--force"])
    outcome = _outcome_is_consistent(project, result, before)
    assert (elsewhere / "helpers.py").read_text() == "# shared helpers\n"
    if outcome == "held":
        assert "src/dkd/verify/shared" in " ".join(result.output.split())


def test_force_with_an_orphan_directory_holding_a_symlink_holds(project, tmp_path_factory):
    """Bugbot on 9913159: --force was taken as proof the old dkd would go, so models: was
    stripped before vendoring — and an orphan the forced path cannot back up (a directory
    of the user's with a symlink in it) still blocked the refresh."""
    _as_260(project)
    target = tmp_path_factory.mktemp("elsewhere") / "tool.py"
    target.write_text("# a shared tool\n")
    mine = project / ".dk/distributor/src/dkd/verify/mine"
    mine.mkdir(parents=True)
    (mine / "notes.py").write_text("# my own module\n")
    (mine / "tool.py").symlink_to(target)
    before = _before(project)
    result = runner.invoke(app, ["upgrade", "--force"])
    assert _outcome_is_consistent(project, result, before) == "held"
    assert "src/dkd/verify/mine/tool.py" in " ".join(result.output.split())
    assert target.read_text() == "# a shared tool\n"
