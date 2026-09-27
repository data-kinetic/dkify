"""Retiring distributor test baggage from consumer projects. [NOLOG]"""

import subprocess

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import read_config, write_config
from dkify.scaffold import makefiles
from dkify.scaffold.manifest import tree_hash
from dkify.dkd_runtime import source_dir


def test_fresh_distributor_has_runtime_without_test_baggage(scaffold_factory):
    root = scaffold_factory(distributor="on")
    d = root / ".dk/distributor"
    assert not d.exists()
    assert (source_dir() / "src/dkd/cli.py").is_file()
    for rel in ("tests", "README.md", "uv.lock"):
        assert not (d / rel).exists(), rel
    assert "distributor" not in makefiles.registered_suites(root)
    assert not (root / ".dk/make/distributor.mk").exists()


def test_rc1_upgrade_backs_up_edited_retired_test_and_preserves_custom_make(
    rc1_project, monkeypatch
):
    monkeypatch.chdir(rc1_project)
    edited = rc1_project / ".dk/distributor/tests/test_commit.py"
    original = edited.read_bytes()
    edited.write_bytes(original + b"\n# local\n")
    mk = rc1_project / ".dk/make/distributor.mk"
    mk.write_text(mk.read_text() + "\ndistributor-smoke:\n\t@echo ok\n")

    check = CliRunner().invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert edited.read_bytes() == original + b"\n# local\n"
    result = CliRunner().invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    assert not (rc1_project / ".dk/distributor/tests").exists()
    backups = list((rc1_project / ".dk/.upgrade-backup").rglob("test_commit.py"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original + b"\n# local\n"
    assert "distributor-smoke:" in mk.read_text()
    assert "$(call dk-pack,distributor,.dk/distributor)" not in mk.read_text()
    assert "distributor" not in makefiles.registered_suites(rc1_project)
    settled = CliRunner().invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output
    parsed = subprocess.run(["make", "-n", "lint-suites"], cwd=rc1_project, capture_output=True, text=True)
    assert parsed.returncode == 0, parsed.stdout + parsed.stderr
    smoke = subprocess.run(["make", "distributor-smoke"], cwd=rc1_project, capture_output=True, text=True)
    assert smoke.returncode == 0 and "ok" in smoke.stdout, smoke.stdout + smoke.stderr


def test_disabled_distributor_retires_only_known_baggage(rc1_project, monkeypatch):
    monkeypatch.chdir(rc1_project)
    runtime = rc1_project / ".dk/distributor"
    source = runtime / "src/dkd/cli.py"
    source.write_text(source.read_text() + "\n# local runtime edit\n")
    unknown = runtime / "my-note.txt"
    unknown.write_text("my note\n")
    config = read_config(rc1_project)
    config["distributor"]["mode"] = "off"
    write_config(rc1_project, config)
    before = tree_hash(rc1_project)
    check = CliRunner().invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert tree_hash(rc1_project) == before
    result = CliRunner().invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert not runtime.exists()
    backups = list((rc1_project / ".dk/.upgrade-backup").rglob("my-note.txt"))
    assert len(backups) == 1 and backups[0].read_text() == "my note\n"
    edited = list((rc1_project / ".dk/.upgrade-backup").rglob("cli.py"))
    assert any(path.read_text().endswith("# local runtime edit\n") for path in edited)
    assert not (rc1_project / ".dk/make/distributor.mk").exists()
    settled = CliRunner().invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output


@pytest.mark.parametrize("fixture", ["rc1_project", "scaffold_251", "scaffold_260"])
def test_released_fixture_check_is_pure_and_upgrade_settles(fixture, request, monkeypatch):
    root = request.getfixturevalue(fixture)
    monkeypatch.chdir(root)
    before_tree = tree_hash(root)
    before_index = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=root)
    check = CliRunner().invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1, check.output
    assert tree_hash(root) == before_tree
    assert subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=root) == before_index
    applied = CliRunner().invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    settled = CliRunner().invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output
