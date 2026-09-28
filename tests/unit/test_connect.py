"""`dkify connect|disconnect|ops`: delegate to dkify-ops through the `dkify.extensions` entry
point, or say how to install it and exit 2. Never imported by core otherwise."""

from __future__ import annotations

import json
from pathlib import Path

from dkify import cli


def test_without_dkify_ops_prints_how_to_install(capsys) -> None:
    for argv in (["connect"], ["disconnect"], ["ops", "sync", "--now"]):
        assert cli.main(argv) == 2
        out = capsys.readouterr().out
        assert "uv tool install dkify-ops" in out and "not published" in out


def test_with_dkify_ops_delegates_the_argv(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "fake_ops.py").write_text(
        "import json\n\ndef main(argv):\n    print(json.dumps(argv))\n    return 7 if argv[0] == 'ops' else 0\n")
    dist = tmp_path / "dkify_ops-0.1.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: dkify-ops\nVersion: 0.1\n")
    (dist / "entry_points.txt").write_text("[dkify.extensions]\nops = fake_ops:main\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert cli.main(["connect", "--org", "acme"]) == 0
    assert json.loads(capsys.readouterr().out) == ["connect", "--org", "acme"]
    assert cli.main(["ops", "sync", "--json"]) == 7
    assert json.loads(capsys.readouterr().out.splitlines()[0]) == ["ops", "--json", "sync"]
