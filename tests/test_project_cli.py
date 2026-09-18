from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.control_plane import ControlPlaneError, absolute_empty_destination


def test_provision_destination_must_be_absolute_and_empty(tmp_path):
    with pytest.raises(ControlPlaneError, match="absolute"):
        absolute_empty_destination("relative/repo")
    occupied = tmp_path / "repo"
    occupied.mkdir()
    (occupied / "mine.txt").write_text("preserve")
    with pytest.raises(ControlPlaneError, match="not empty"):
        absolute_empty_destination(str(occupied))
    assert (occupied / "mine.txt").read_text() == "preserve"


@pytest.mark.parametrize("surface", ["project", "repository", "execution-profile"])
def test_control_plane_surfaces_are_registered(surface):
    result = CliRunner().invoke(app, [surface, "--help"])
    assert result.exit_code == 0, result.output


def test_manifest_schema_is_packaged():
    schema = Path(__file__).parents[1] / "schemas/dk.project.provision.v1.json"
    assert '"const": "dk.project.provision.v1"' in schema.read_text()


def test_manifest_rejects_unknown_or_incomplete_provisioning(tmp_path):
    from dkify.project_cli import _load_manifest

    manifest = tmp_path / "project.yaml"
    manifest.write_text("schema: dk.project.provision.v1\nproject: {name: demo}\n")
    with pytest.raises(ControlPlaneError, match="Invalid project provision manifest"):
        _load_manifest(manifest)
