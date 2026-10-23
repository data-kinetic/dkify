"""The maintainer measurement follows the real size gate without changing its inputs."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("upgrade_footprint", ROOT / "scripts/upgrade_footprint.py")
footprint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(footprint)


def test_real_measurement_matches_budget_gate_and_preserves_sources():
    paths = [ROOT / footprint.BUDGET_PATH, *sorted((ROOT / "src/dkify").rglob("*.py"))]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}
    report = footprint.measure(ROOT)
    expected = sum(1 for path in (ROOT / "src/dkify").rglob("*.py")
                   for line in path.read_text().splitlines() if line.strip())
    assert report["total_nonblank_lines"] == expected
    assert report["headroom_lines"] == report["budget"] - expected
    assert report == footprint.measure(ROOT)
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}


@pytest.fixture
def checkout(tmp_path):
    (tmp_path / "tests/acceptance").mkdir(parents=True)
    (tmp_path / footprint.BUDGET_PATH).write_text("raise RuntimeError('never import')\nCORE_LINES = 10\n")
    (tmp_path / "src/dkify/share").mkdir(parents=True)
    (tmp_path / "src/dkify/a.py").write_text('# comment\n\n"""doc\nmore\n"""\nraise RuntimeError()\n')
    (tmp_path / "src/dkify/share/helper.py").write_text("# packaged Python also counts\n")
    return tmp_path


def test_all_physical_nonblank_lines_count_and_projection_is_only_data(checkout):
    report = footprint.measure(checkout, reclaim=("src/dkify/a.py", "src/dkify/a.py"), planned_lines=8)
    assert report["total_nonblank_lines"] == 6
    assert report["projection"] == {
        "status": "hypothetical-not-approved", "planned_lines": 8,
        "reclaim_paths": ["src/dkify/a.py"], "gross_candidate_lines": 5,
        "projected_lines_if_fully_removed": 9, "headroom_if_fully_removed": 1,
    }
    assert (checkout / "src/dkify/a.py").exists()
    original = footprint.measure(checkout)
    (checkout / "src/dkify/a.py").write_text("# same size, different bytes\n\n\"\"\"doc\nmore\n\"\"\"\nraise RuntimeError()\n")
    assert footprint.measure(checkout)["snapshot_sha256"] != original["snapshot_sha256"]


@pytest.mark.parametrize("source", ["CORE_LINES = True", "CORE_LINES = -1", "CORE_LINES = int('10')",
                                    "OTHER = 10", "CORE_LINES = 10\nCORE_LINES = 11"])
def test_budget_must_be_one_literal_not_executable_logic(source):
    with pytest.raises(ValueError):
        footprint.read_budget(source)


def test_invalid_projection_refused(checkout):
    with pytest.raises(ValueError, match="nonnegative"):
        footprint.measure(checkout, planned_lines=-1)
    with pytest.raises(ValueError, match="unmeasured"):
        footprint.measure(checkout, reclaim=("../../outside.py",))


def test_symlink_cannot_include_outside_source(checkout, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 1\n")
    (checkout / "src/dkify/link.py").symlink_to(outside)
    with pytest.raises(ValueError, match="symlinked"):
        footprint.measure(checkout)


def test_cli_reports_json_and_existing_budget_failure(checkout, capsys):
    assert footprint.main(["--root", str(checkout), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["within_budget"] is True
    (checkout / footprint.BUDGET_PATH).write_text("CORE_LINES = 1\n")
    assert footprint.main(["--root", str(checkout), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["headroom_lines"] == -5
