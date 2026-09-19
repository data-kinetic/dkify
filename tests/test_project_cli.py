import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify import project_cli
from dkify.cli import app
from dkify.control_plane import Client, ControlPlaneError, absolute_empty_destination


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


def test_control_plane_client_uses_environment_profile_binding(monkeypatch):
    monkeypatch.setenv("DK_API_TOKEN", "synthetic-token")
    monkeypatch.setenv("DK_ORG_ID", "org_one")
    monkeypatch.setenv("DK_API_BASE", "https://carbon.example.test")

    client = Client()

    assert client.org_id == "org_one"
    assert client.api_base == "https://carbon.example.test"
    assert client.token == "synthetic-token"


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


def test_bootstrap_clones_initializes_commits_pushes_and_resumes(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    destination = tmp_path / "checkout"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=main", str(remote)],
        check=True,
        capture_output=True,
    )
    monkeypatch.setenv("DK_PROVISIONS_HOME", str(tmp_path / "provisions"))
    calls = []

    class FakeClient:
        def post(self, path, body):
            calls.append((path, body))
            return {"operation": {"id": "op-1", "status": "COMPLETED"}}

    operation = {
        "id": "op-1",
        "status": "PENDING",
        "result": {
            "repository": {
                "clone_url": str(remote),
                "default_branch": "main",
            }
        },
    }
    state = {
        "name": "demo",
        "into": str(destination),
        "install_profile": "minimal",
        "agents": ["goose"],
    }

    response = project_cli._bootstrap(FakeClient(), operation, state)

    assert response["operation"]["status"] == "COMPLETED"
    assert (destination / ".dk/config.yaml").is_file()
    assert calls == [
        (
            "project-provisions/op-1/resume",
            {"localBootstrapComplete": True},
        )
    ]
    assert not project_cli._state_path("op-1").exists()
    pushed = subprocess.run(
        ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/main"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    author = subprocess.run(
        ["git", "--git-dir", str(remote), "show", "-s", "--format=%an <%ae>", pushed],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert author == "Dkify by Data Kinetic <dkify@datakinetic.com>"
