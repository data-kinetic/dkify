"""Jev ships with dkify (DK-OS-v3 brief, item 2).

`templates/scripts/typesafe/` installs only the three runtime modules into
`.dk/scripts/typesafe/`; tests, README and calibration cases stay in the wheel.
The scaffold's `gates.yaml` runs Jev as the last gate.

The upgrade path that matters most is DK-OS-v3's own: it hand-copied the prototype to the
exact vendored path, so dkify finds files it has no manifest record of. Known prototype
bytes are replaced; anything else is a user edit and is kept.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.jev import JEV_GATE_COMMAND

runner = CliRunner()

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SHIPPED = TEMPLATES / "scripts" / "typesafe"
PROTOTYPE = Path(__file__).resolve().parent / "fixtures" / "jev-prototype-413393a"
TYPESAFE = ".dk/scripts/typesafe"


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--no-interactive", "--no-runtime",
              "--profile", "full"],
    )
    assert result.exit_code == 0, result.output
    return tmp_path


def _manifest(root: Path) -> dict:
    return json.loads((root / ".dk" / "manifest.json").read_text())["entries"]


def _forget(root: Path, rels: list[str]) -> None:
    """Make the project look like DK-OS-v3: the files exist, dkify never recorded them."""
    path = root / ".dk" / "manifest.json"
    data = json.loads(path.read_text())
    for rel in rels:
        data["entries"].pop(rel, None)
    path.write_text(json.dumps(data, indent=2))


def _shipped_files() -> list[str]:
    return ["dk_jev.py", "jev_gate.py", "jev_run.py"]


# ---------- init ----------

def test_the_bundle_is_what_ships():
    files = _shipped_files()
    assert set(files) == {"dk_jev.py", "jev_gate.py", "jev_run.py"}
    assert (SHIPPED / "README.md").is_file()  # source remains in the wheel


def test_init_installs_runtime_modules_and_records_them_as_generated(project):
    entries = _manifest(project)
    for rel in _shipped_files():
        dest = project / TYPESAFE / rel
        assert dest.read_bytes() == (SHIPPED / rel).read_bytes(), rel
        assert entries[f"{TYPESAFE}/{rel}"]["class"] == "generated", rel
    assert not (project / TYPESAFE / "README.md").exists()
    assert not (project / TYPESAFE / "cases").exists()


def test_init_gates_yaml_runs_jev_last(project):
    from dkify.config import layered
    gates = layered.effective("gates", project)["gates"]
    assert {key: gates[-1][key] for key in ("name", "command", "must_exit", "timeout_s")} == {
        "name": "jev", "command": JEV_GATE_COMMAND, "must_exit": 0, "timeout_s": 90,
    }
    assert JEV_GATE_COMMAND == "python3 .dk/scripts/typesafe/jev_gate.py"


def test_the_jev_gate_is_not_venv_bound(project):
    """The stdlib launcher and `uv run --script` bring their own dependency — no `.dk/.venv` needed, so neither the
    dispatch preflight nor `dkify check` may call it unavailable for want of one."""
    from dkify.pipeline.gates import _venv_bound, load_gates, preflight, venv_findings

    jev = [g for g in load_gates(project) if g.name == "jev"]
    assert len(jev) == 1
    assert not _venv_bound(jev[0].command)
    assert venv_findings(jev, project) == []
    assert preflight(jev, project) == []


def test_force_announces_the_bundle_it_replaces():
    from dkify.scaffold.init import _force_overwrite_surface

    dests, _ = _force_overwrite_surface(TEMPLATES, profile="full", distributor_on=False,
                                        plane_on=False)
    for rel in _shipped_files():
        assert f"{TYPESAFE}/{rel}" in dests, rel


# ---------- upgrade ----------

def test_upgrade_installs_the_bundle_into_a_project_that_predates_it(project):
    import shutil

    shutil.rmtree(project / TYPESAFE)
    _forget(project, [f"{TYPESAFE}/{rel}" for rel in _shipped_files()])

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    for rel in _shipped_files():
        assert (project / TYPESAFE / rel).read_bytes() == (SHIPPED / rel).read_bytes(), rel


def _plant_prototype(root: Path) -> list[str]:
    rels = []
    for orig in sorted(PROTOTYPE.glob("*.orig")):
        rel = f"{TYPESAFE}/{orig.name.removesuffix('.orig')}"
        (root / rel).write_bytes(orig.read_bytes())
        rels.append(rel)
    _forget(root, rels)
    return rels


def test_upgrade_replaces_a_pristine_prototype_and_records_it(project):
    rels = _plant_prototype(project)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    entries = _manifest(project)
    for rel in rels:
        if rel.removeprefix(f"{TYPESAFE}/") not in _shipped_files():
            assert not (project / rel).exists(), rel
            assert rel not in entries
            continue
        shipped = (SHIPPED / rel.removeprefix(f"{TYPESAFE}/")).read_bytes()
        assert (project / rel).read_bytes() == shipped, rel
        assert entries[rel]["sha256"] == hashlib.sha256(shipped).hexdigest(), rel
    assert "No record of these files" not in result.output


def test_upgrade_check_reports_the_prototype_and_writes_nothing(project):
    rels = _plant_prototype(project)
    before = {rel: (project / rel).read_bytes() for rel in rels}

    result = runner.invoke(app, ["upgrade", "--check", "-v"])
    assert result.exit_code == 1, result.output
    assert "Drift found" in result.output
    assert {rel: (project / rel).read_bytes() for rel in rels} == before


def test_upgrade_keeps_an_edited_prototype_and_reports_it(project):
    rels = _plant_prototype(project)
    edited = project / TYPESAFE / "dk_jev.py"
    edited.write_bytes(edited.read_bytes() + b"# a local tweak\n")
    mine = edited.read_bytes()

    result = runner.invoke(app, ["upgrade"])
    assert edited.read_bytes() == mine
    assert "No record of these files" in result.output
    assert f"{TYPESAFE}/dk_jev.py" in result.output
    # The untouched siblings still converge.
    readme = project / TYPESAFE / "README.md"
    assert not readme.exists()
    assert set(rels) >= {f"{TYPESAFE}/README.md"}


def test_every_prototype_fixture_is_in_the_known_pristine_table():
    """The fixture is DK-OS-v3 413393a's bytes; the table must vouch for them."""
    from dkify.scaffold.artifacts import KNOWN_PRISTINE_UNTRACKED

    for orig in PROTOTYPE.glob("*.orig"):
        rel = f"{TYPESAFE}/{orig.name.removesuffix('.orig')}"
        digest = hashlib.sha256(orig.read_bytes()).hexdigest()
        assert digest in KNOWN_PRISTINE_UNTRACKED[rel], rel


def test_the_shipped_bytes_are_not_mistaken_for_a_prototype():
    """dkify's own copy differs from every prototype blob (settings come from config.yaml);
    if it ever matched one, that row would be pointless rather than wrong — but it would
    mean the vendored adaptation had been lost."""
    from dkify.scaffold.artifacts import KNOWN_PRISTINE_UNTRACKED
    from dkify.store.db import schema_sql

    for rel, hashes in KNOWN_PRISTINE_UNTRACKED.items():
        if rel == ".dk/store/schema.sql":
            shipped = schema_sql().encode()
        else:
            shipped = (SHIPPED / rel.removeprefix(f"{TYPESAFE}/")).read_bytes()
        assert hashlib.sha256(shipped).hexdigest() not in hashes, rel
