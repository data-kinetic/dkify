"""`dkify upgrade` delivers the new roster to a 2.5.1 project, and only to untouched seeds.

The fixtures in tests/fixtures/scaffold-2.5.1/ are byte-identical to what dkify 2.5.1
seeded (the same sha256 DK-OS-v3's manifest records). A project is pre-change when its
seed files hold those bytes AND its manifest records that hash for them.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()

FIXTURES = Path(__file__).parent / "fixtures" / "scaffold-2.5.1"
TEMPLATES = Path(__file__).parent.parent / "templates"
SEEDS = {
    ".dk/distributor.yaml": "distributor.yaml",
    ".dk/prices.yaml": "prices.yaml",
    ".dk/models.yaml": "models.yaml",
}


def _as_2_5_1(project: Path) -> None:
    """Put the 2.5.1 seed bytes on disk and record their hash, as a 2.5.1 init did."""
    m = mf.load(project)
    for rel, name in SEEDS.items():
        data = (FIXTURES / name).read_bytes()
        (project / rel).write_bytes(data)
        m.entries[rel].sha256 = mf.sha256_bytes(data)
    mf.save(project, m, dkify_version="2.5.1")


@pytest.fixture
def old_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(
        app, ["init", "x", "--ai", "claude,goose", "--no-git", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    for rel in SEEDS:
        assert mf.load(tmp_path).entries[rel].cls == "seeded", rel
    _as_2_5_1(tmp_path)
    return tmp_path


def _current_models_yaml() -> bytes:
    from dkify.agents.models import render_models_yaml

    return render_models_yaml().encode()


def test_untouched_2_5_1_seeds_get_the_new_roster(old_project):
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    assert (old_project / ".dk/distributor.yaml").read_bytes() == (
        TEMPLATES / "scaffold" / "distributor.yaml").read_bytes()
    assert (old_project / ".dk/prices.yaml").read_bytes() == (
        TEMPLATES / "scaffold" / "prices.yaml").read_bytes()
    assert (old_project / ".dk/models.yaml").read_bytes() == _current_models_yaml()
    # Re-recorded, so the next upgrade still knows these are dkify's bytes.
    m = mf.load(old_project)
    for rel in SEEDS:
        assert m.entries[rel].sha256 == mf.sha256_file(old_project / rel)
        assert m.entries[rel].cls == "seeded"


def test_an_edited_seed_is_never_clobbered(old_project):
    dist = old_project / ".dk/distributor.yaml"
    mine = dist.read_text() + "\n# my routes\n"
    dist.write_text(mine)

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert dist.read_text() == mine
    # Its untouched neighbour still moves.
    assert (old_project / ".dk/prices.yaml").read_bytes() == (
        TEMPLATES / "scaffold" / "prices.yaml").read_bytes()


def test_upgrade_check_reports_the_pending_refresh_and_writes_nothing(old_project):
    before = {rel: (old_project / rel).read_bytes() for rel in SEEDS}

    result = runner.invoke(app, ["upgrade", "--check"])

    assert result.exit_code != 0, result.output
    assert {rel: (old_project / rel).read_bytes() for rel in SEEDS} == before


def test_a_second_upgrade_changes_nothing(old_project):
    runner.invoke(app, ["upgrade"])
    after_first = {rel: (old_project / rel).read_bytes() for rel in SEEDS}

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert {rel: (old_project / rel).read_bytes() for rel in SEEDS} == after_first


def test_the_refreshed_project_passes_the_acceptance_check(old_project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    runner.invoke(app, ["upgrade"])

    result = runner.invoke(app, ["check"])

    warned = [l for l in result.output.splitlines() if "_API_KEY" in l and "WARN" in l]
    assert not warned, result.output


def test_a_seed_without_a_recorded_hash_is_left_alone(old_project):
    """No record means no proof the bytes are dkify's; treat them as the project's."""
    m = mf.load(old_project)
    m.entries[".dk/prices.yaml"].sha256 = None
    mf.save(old_project, m, dkify_version="2.5.1")
    before = (old_project / ".dk/prices.yaml").read_bytes()

    runner.invoke(app, ["upgrade"])

    assert (old_project / ".dk/prices.yaml").read_bytes() == before


def test_a_seed_whose_bytes_moved_is_left_alone(old_project):
    """dkify's own append (ensure_model_aliases) also moves the bytes off the record. The
    file is then indistinguishable from a hand edit, and the safe answer is to keep it."""
    models = old_project / ".dk/models.yaml"
    moved = models.read_text() + "\n  # Added by dkify 2.4.0: capability bands\n"
    models.write_text(moved)

    runner.invoke(app, ["upgrade"])

    assert models.read_text() == moved
