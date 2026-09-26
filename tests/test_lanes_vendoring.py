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
