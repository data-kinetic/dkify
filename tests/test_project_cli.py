from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import project_cli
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


def test_resume_reuses_the_persisted_connection_by_default(tmp_path, monkeypatch):
    state_path = tmp_path / "operation.json"
    state_path.write_text(
        '{"name":"demo","into":"/tmp/demo","install_profile":"full",'
        '"agents":["goose"],"profile":"staging","org":"org_saved",'
        '"api_base":"https://carbon.example.test"}'
    )
    observed = {}

    class FakeClient:
        def post(self, path, body):
            observed["post"] = (path, body)
            return {"operation": {"id": "op-1", "status": "READY"}}

    def fake_client(profile, org, api_base):
        observed["connection"] = (profile, org, api_base)
        return FakeClient()

    monkeypatch.setattr(project_cli, "_state_path", lambda _operation_id: state_path)
    monkeypatch.setattr(project_cli, "_client", fake_client)
    monkeypatch.setattr(
        project_cli,
        "_bootstrap",
        lambda _client, operation, _state: {"operation": operation},
    )

    result = CliRunner().invoke(app, ["project", "resume", "op-1"])

    assert result.exit_code == 0, result.output
    assert observed["connection"] == (
        "staging",
        "org_saved",
        "https://carbon.example.test",
    )
    assert observed["post"] == (
        "project-provisions/op-1/resume",
        {"localBootstrapComplete": False},
    )
