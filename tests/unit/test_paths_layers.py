"""A central share of another dkify version never renders (dk-alchemy-v3's 3.9.1 pin, 2026-10-20)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from dkify import __version__, paths


def _central(home: Path, version: str | None) -> Path:
    share = home / "share"
    (share / "commands").mkdir(parents=True)
    (share / "commands" / "dk-plan.md").write_text("central copy\n")
    if version is not None:
        (share / "VERSION").write_text(f"{version}\n")
    return share


def test_a_stale_or_unversioned_central_share_is_skipped(tmp_path, monkeypatch):
    """A `uv tool install` of 3.9.1 without `dkify setup` rendered .omp/extensions/dkify.ts from the 3.9.0-era
    ~/.dk/share, while a fresh home rendered 3.9.1's bytes."""
    for version in ("0.0.1", None):
        home = tmp_path / str(version)
        monkeypatch.setenv("DKIFY_HOME", str(home))
        _central(home, version)
        assert "central" not in [label for label, _ in paths.layers(None)]
        assert paths.resolve("commands/dk-plan.md", None)[0] == "packaged"


def test_a_central_share_of_this_version_still_wins_over_packaged(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    share = _central(tmp_path, __version__)
    assert paths.resolve("commands/dk-plan.md", None) == ("central", share / "commands" / "dk-plan.md")


def test_stamped_runtime_requires_same_build_receipt(tmp_path, monkeypatch):
    import json
    import dkify
    from dkify import scaffold

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    build = {"sha": "a" * 40, "ref": "main", "repository": "https://github.com/data-kinetic/dkify"}
    monkeypatch.setattr(dkify, "build_receipt", lambda: build)
    source = tmp_path / "source"
    source.mkdir()
    (source / "template").write_text("source")
    share = tmp_path / "share"
    share.mkdir()
    receipt = scaffold.prepare_share(source, share, version=__version__, build=build)
    assert paths.central_current()
    # Direct central edits stay compatible on the cheap startup path; upgrade checks ownership separately.
    (share / "template").write_text("central customization")
    for value, expected in ((receipt, True), ({**receipt, "commit": "b" * 40}, False),
                            ({**receipt, "repository": "file:///foreign"}, False), ({}, False),
                            ([], False), (None, False)):
        stamp = share / paths.SHARE_RECEIPT
        stamp.write_text(json.dumps(value))
        paths._CENTRAL_OK.clear()
        assert paths.central_current() == expected
    stamp.unlink()
    paths._CENTRAL_OK.clear()
    assert not paths.central_current()
    monkeypatch.setattr(dkify, "build_receipt", lambda: {})
    paths._CENTRAL_OK.clear()
    assert not paths.central_current()
    monkeypatch.setattr(dkify, "build_receipt", lambda: None)
    paths._CENTRAL_OK.clear()
    assert paths.central_current()  # unstamped legacy only claims VERSION compatibility


def test_find_project_never_takes_dkify_home_for_a_project(tmp_path, monkeypatch):
    """#855: under ~, the machine config ~/.dk/config.toml made ~ itself a project."""
    user = tmp_path / "user"
    (user / ".dk").mkdir(parents=True)
    (user / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    monkeypatch.setenv("DKIFY_HOME", str(user / ".dk"))
    (user / "notes").mkdir()
    assert paths.find_project(user / "notes") is None
    app = user / "code" / "app"
    (app / ".dk").mkdir(parents=True)
    (app / ".dk" / "config.toml").write_text("")
    (app / "src").mkdir()
    assert paths.find_project(app / "src") == app.resolve()


def test_git_decodes_non_utf8_output_tolerantly(tmp_path: Path) -> None:
    """#891: git output with an invalid UTF-8 byte is substituted, not raised."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "blob.bin").write_bytes(b"bad-\xff\n")
    sha = subprocess.run(["git", "hash-object", "-w", "blob.bin"], cwd=tmp_path, check=True,
                         capture_output=True, text=True).stdout.strip()
    out = paths.git(tmp_path, "cat-file", "-p", sha)
    assert out is not None and "bad-" in out and "\ufffd" in out
