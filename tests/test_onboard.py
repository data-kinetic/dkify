"""`dkify onboard`: the declaration is checked here first, then the registration is posted with its idempotency key, and
the profile the API read is printed.

No test reaches the network: `api.client` is replaced by a recorder. The valid declaration is dkav3's own conformance
case, so "valid" means what `dkify app check` means by it, not what this test believes.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from dkify import api, cli, onboard

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dkav3-conformance" / "valid"
DECLARATION = (FIXTURES / "dk-os-v1.1.toml").read_bytes()
REFUSED = b'schema = "dkav3.app.v1"\nname = "half-an-app"\n'
ANSWER = {
    "repository": {
        "id": "0b6f0000-0000-4000-8000-000000000001",
        "fullName": "data-kinetic/dk",
        "profile": {
            "commitSha": "a" * 40,
            "sha256": "b" * 64,
            "environments": ["stage", "prd"],
            "images": {"os-api": "ghcr.io/data-kinetic/os-api", "os-app": "ghcr.io/data-kinetic/os-app"},
            "overlays": {"stage": "k8s/overlays/staging", "prd": "k8s/overlays/prod"},
            "commands": {"boot": "uvicorn app:api", "migrate": "alembic upgrade head"},
            "checks": ["smoke"],
        },
    },
    "created": True,
}


class Recorder:
    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.calls: list[tuple] = []

    def get(self, path):
        self.calls.append(("GET", path))
        return self._next()

    def post(self, path, body=None, idempotency_key=None):
        self.calls.append(("POST", path, body, idempotency_key))
        return self._next()

    def _next(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def install(monkeypatch, *answers) -> Recorder:
    recorder = Recorder(*answers)
    monkeypatch.setattr(api, "client", lambda url=None: recorder)
    return recorder


def refused_network(monkeypatch) -> None:
    def refuse(url=None):
        raise AssertionError("nothing may be sent: the declaration or the invocation is not usable")

    monkeypatch.setattr(api, "client", refuse)


def project(tmp_path: Path, declaration: bytes | None = DECLARATION) -> Path:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.toml").write_text('agents = ["claude"]\n', encoding="utf-8")
    if declaration is not None:
        (tmp_path / ".dk" / "app.toml").write_bytes(declaration)
    return tmp_path


def onboard_(*argv: str) -> int:
    return cli.main(["onboard", *argv])


GIVEN = ("--repo", "data-kinetic/dk", "--installation-id", "123456")


# ----------------------------------------------------------------------------- the local gate


def test_an_invalid_declaration_is_refused_with_its_findings_and_nothing_is_sent(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path, REFUSED))
    refused_network(monkeypatch)
    assert onboard_(*GIVEN) == 1
    captured = capsys.readouterr()
    assert "schema" in captured.out and "nothing was sent" in captured.out


def test_a_repository_with_no_declaration_says_which_file_is_missing(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path, declaration=None))
    refused_network(monkeypatch)
    assert onboard_(*GIVEN) == 2
    assert ".dk/app.toml" in capsys.readouterr().out


def test_no_installation_id_is_a_usage_error(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    refused_network(monkeypatch)
    assert onboard_("--repo", "data-kinetic/dk") == 2
    assert "--installation-id" in capsys.readouterr().out


def test_no_repository_to_name_is_a_usage_error(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))  # no git, so no origin
    refused_network(monkeypatch)
    assert onboard_("--installation-id", "123456") == 2
    assert "--repo owner/name" in capsys.readouterr().out


# ----------------------------------------------------------------------------- the registration


def posted(recorder: Recorder) -> tuple:
    calls = [call for call in recorder.calls if call[0] == "POST"]
    assert len(calls) == 1
    return calls[0]


def test_a_valid_declaration_is_posted_with_the_repository_and_its_bytes_key(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    recorder = install(monkeypatch, ANSWER)
    assert onboard_(*GIVEN) == 0
    _, path, body, key = posted(recorder)
    assert path == "/v1/repositories"
    assert body == {"fullName": "data-kinetic/dk", "installationId": 123456}
    assert key == hashlib.sha256(b"data-kinetic/dk" + DECLARATION).hexdigest()


def test_the_profile_comes_back_as_environments_images_and_the_re_read_command(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    install(monkeypatch, ANSWER)
    assert onboard_(*GIVEN) == 0
    out = capsys.readouterr().out
    assert "stage, prd" in out
    assert "os-api=ghcr.io/data-kinetic/os-api" in out and "os-app=ghcr.io/data-kinetic/os-app" in out
    assert f"/v1/repositories/{ANSWER['repository']['id']}/profile" in out
    assert "Bearer $DK_API_KEY" in out  # a reference, never a value


def test_an_already_registered_repository_says_so_and_still_prints_how_to_read_the_profile(
        tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    install(monkeypatch, {"repository": {"id": "0b6f0000-0000-4000-8000-000000000001"}, "created": False})
    assert onboard_(*GIVEN) == 0
    out = capsys.readouterr().out
    assert "already registered" in out and "/profile" in out


def test_the_repository_defaults_to_the_checkout_origin(tmp_path, monkeypatch) -> None:
    root = project(tmp_path)
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=Test"]
    subprocess.run([*git, "init"], cwd=root, check=True, capture_output=True)
    subprocess.run([*git, "remote", "add", "origin", "git@github.com:data-kinetic/dk.git"], cwd=root, check=True,
                   capture_output=True)
    monkeypatch.chdir(root)
    recorder = install(monkeypatch, ANSWER)
    assert onboard_("--installation-id", "123456") == 0
    assert posted(recorder)[2] == {"fullName": "data-kinetic/dk", "installationId": 123456}


def test_a_refusal_is_surfaced_with_its_code(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    install(monkeypatch, api.ApiError(422, "invalid_app_declaration", "The declaration is not valid.",
                                      {"path": ".dk/app.toml"}))
    assert onboard_(*GIVEN) == 1
    out = capsys.readouterr().out
    assert "invalid_app_declaration" in out and ".dk/app.toml" in out


def test_an_unconfigured_client_is_a_usage_error_before_any_request(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(project(tmp_path))
    monkeypatch.delenv(api.URL_ENV, raising=False)
    monkeypatch.delenv(api.KEY_ENV, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.config/dkify/api.json either
    assert onboard_(*GIVEN) == 2
    assert "dkify api connect" in capsys.readouterr().out


def test_the_remote_reduction_reads_the_shapes_git_writes() -> None:
    assert onboard.full_name("git@github.com:data-kinetic/dk.git") == "data-kinetic/dk"
    assert onboard.full_name("https://github.com/data-kinetic/dk.git") == "data-kinetic/dk"
    assert onboard.full_name("ssh://git@github.com/data-kinetic/dk") == "data-kinetic/dk"
    assert onboard.full_name("git@github.com:data-kinetic/dk\n") == "data-kinetic/dk"
    assert onboard.full_name("/srv/git/dk.git") is None


def test_the_re_read_command_uses_a_stable_idempotency_key() -> None:
    command = onboard.re_read("repo_123")
    assert "$(date +%s)" not in command
    assert "git rev-parse HEAD" in command
