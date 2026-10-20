"""A dkify 3.x install is told by the keys in `.dk/manifest.json`, never by the filename (#733, FR-001..FR-002),
and `dkify adopt` is retired (3.9)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from obs_fixtures import project  # noqa: F401

from dkify import cli, paths

APP_MANIFESTS = ['{"name": "my-app", "version": "1.0.0", "files": ["a.js"]}', "[1, 2]", "not json at all",
                 '{"dkify_version": "3.0.0"}', '{"dkify_version": "3.0.0", "entries": []}']
LIVE_3X = json.dumps({"schema": 1, "dkify_version": "3.0.0rc4", "entries": {}})


def put(root: Path, text: str) -> None:
    (root / ".dk" / "manifest.json").write_text(text)


def run(capsys, *argv: str) -> tuple[int, str]:
    code = cli.main(["--json", *argv])
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.mark.parametrize("text", APP_MANIFESTS)
def test_an_app_owned_manifest_is_an_ordinary_file(project, capsys, text) -> None:  # noqa: F811
    put(project, text)
    assert not paths.live_3x(project) and paths.legacy_3x(project) is None
    code, said = run(capsys, "sync")
    assert code == 0 and "sync.refused" not in said and "3.x install" not in said, said
    code, said = run(capsys, "check")
    assert "3.x install" not in said, said
    code, said = run(capsys, "doctor")
    assert "3.x install" not in said, said
    code, said = run(capsys, "init", "--force")
    assert "init.refused" not in said and "3.x install" not in said, said


def test_a_real_3x_manifest_is_still_refused_without_naming_adopt(project, capsys) -> None:  # noqa: F811
    put(project, LIVE_3X)
    assert paths.live_3x(project)
    code, said = run(capsys, "sync")
    assert code == 1 and "sync.refused" in said and "UPGRADING.md" in said and "dkify adopt" not in said, said
    code, said = run(capsys, "init", "--force")
    assert code == 2 and "init.refused" in said and "dkify adopt" not in said, said
    code, said = run(capsys, "doctor")
    assert "3.x install is still here" in said and "UPGRADING.md" in said and "dkify adopt" not in said, said
    code, said = run(capsys, "check")
    assert "dkify adopt" not in said, said


def test_adopt_is_no_longer_a_command(capsys) -> None:
    assert "adopt" not in cli.COMMAND_MODULES
    with pytest.raises(SystemExit) as stop:
        cli.main(["adopt"])
    assert stop.value.code == 2
    capsys.readouterr()
    assert not (Path(cli.__file__).parent / "adopt.py").exists()
