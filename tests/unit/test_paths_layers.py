"""A central share of another dkify version never renders (dk-alchemy-v3's 3.9.1 pin, 2026-10-20)."""

from __future__ import annotations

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
