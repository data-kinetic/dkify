"""A manifest no writer may act on is never rewritten (spec 016 T006 review, findings 1-2).

Two states are refused: `future` (a schema newer than this build reads) and `invalid` (a
`sources` row this build cannot trust). Before this guard, every load-then-save path that
did not check `state` rewrote such a file down to schema 1 and dropped what it did not
understand, which is exactly how a pre-guard dkify clobbers a schema-2 manifest through
`pack add`. Each test here drives one of those paths and proves the file is byte-unchanged.
[NOLOG] [VERSN]
"""
from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()

#: The reviewer's reproduction: a well-formed plugin row whose visibility is not one of the
#: two this build knows.
_BAD_ROW = {"ref": "echo--v1.0.0", "sha": "0" * 40, "content_hash": "sha256:" + "1" * 64,
            "source": "data-kinetic/dkify-plugins", "visibility": "org"}


def _poison(project, kind: str) -> bytes:
    """Rewrite the project's manifest into a refused state; return its exact bytes."""
    path = mf.manifest_path(project)
    raw = json.loads(path.read_text())
    if kind == "future":
        raw["schema"] = mf.SCHEMA_VERSION + 1
    else:
        raw["schema"] = 2
        raw["sources"] = {"plugin:echo": dict(_BAD_ROW)}
    data = (json.dumps(raw, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    assert mf.load(project).state == kind
    return data


KINDS = ["future", "invalid"]


@pytest.fixture
def project(scaffold_factory):
    return scaffold_factory()


@pytest.mark.parametrize("kind", KINDS)
def test_save_refuses_whatever_the_caller_loaded(project, kind):
    before = _poison(project, kind)
    with pytest.raises(mf.ManifestRefused):
        mf.save(project, mf.Manifest(state="ok"))  # a caller that never looked at disk
    with pytest.raises(mf.ManifestRefused):
        mf.save(project, mf.load(project))
    assert mf.manifest_path(project).read_bytes() == before


@pytest.mark.parametrize("kind", KINDS)
def test_aggregate_env_refuses_before_touching_env_example(project, kind):
    from dkify.packs import _aggregate_env

    env = project / ".env.example"
    env_before = env.read_bytes() if env.exists() else None
    before = _poison(project, kind)
    with pytest.raises(mf.ManifestRefused):
        _aggregate_env(project, {"slug": "x", "requires": {"env": ["X_TOKEN"]}})
    assert mf.manifest_path(project).read_bytes() == before
    assert (env.read_bytes() if env.exists() else None) == env_before


@pytest.mark.parametrize("kind", KINDS)
def test_pack_add_exits_1_and_leaves_the_manifest(project, kind):
    before = _poison(project, kind)
    result = runner.invoke(app, ["pack", "add", "cf", "--yes"])
    assert result.exit_code == 1, result.output
    assert mf.manifest_path(project).read_bytes() == before
    assert ".dk/manifest.json" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("kind", KINDS)
def test_the_pack_mcp_merge_refuses(project, kind, monkeypatch):
    """The MCP merge loads and saves on its own; drive it with the env step stubbed out."""
    import dkify.packs as packs

    class _NoReport:
        def of(self, _status):
            return []

    monkeypatch.setattr(packs, "_aggregate_env", lambda *_a, **_k: _NoReport())
    before = _poison(project, kind)
    with pytest.raises(mf.ManifestRefused):
        packs.scaffold_pack(project, "cf", ["claude"])
    assert mf.manifest_path(project).read_bytes() == before


@pytest.mark.parametrize("kind", KINDS)
def test_pack_refresh_exits_1_and_leaves_the_manifest(project, kind):
    assert runner.invoke(app, ["pack", "add", "cf", "--yes"]).exit_code == 0
    before = _poison(project, kind)
    result = runner.invoke(app, ["pack", "refresh", "cf"])
    assert result.exit_code == 1, result.output
    assert mf.manifest_path(project).read_bytes() == before


@pytest.mark.parametrize("kind", KINDS)
def test_the_configure_ci_seed_refuses(project, kind):
    from dkify import configure_steps
    from dkify.scaffold.init import _find_templates_dir

    ci = project / configure_steps.CI_REL
    ci.unlink(missing_ok=True)
    before = _poison(project, kind)
    with pytest.raises(mf.ManifestRefused):
        configure_steps.install_github_ci(project, _find_templates_dir())
    assert mf.manifest_path(project).read_bytes() == before
    assert not ci.exists()


@pytest.mark.parametrize("kind", KINDS)
def test_the_pack_makefile_registration_refuses(project, kind):
    from dkify.packs import pack_dir
    from dkify.scaffold import makefiles

    assert (project / ".dk/make/common.mk").exists()
    (pack_dir(project, "zz") / "runtime").mkdir(parents=True)
    before = _poison(project, kind)
    with pytest.raises(mf.ManifestRefused):
        makefiles.install_pack(project, "zz", {"slug": "zz"})
    assert mf.manifest_path(project).read_bytes() == before
    assert not (project / ".dk/make/zz.mk").exists()


def test_upgrade_refuses_an_invalid_sources_row_and_names_it(project):
    """The reviewer's reproduction: `upgrade` used to call this "unreadable", treat it as
    absent, and save schema 1 with no sources."""
    before = _poison(project, "invalid")
    for args in (["upgrade"], ["upgrade", "--check"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, result.output
        text = " ".join(result.output.split())
        assert "sources.plugin:echo.visibility: must be private or public" in text
        assert "unreadable" not in text
        assert "Fix or remove that row" in text
        assert mf.manifest_path(project).read_bytes() == before


def test_doctor_reports_an_invalid_sources_row(project):
    _poison(project, "invalid")
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code != 0
    assert "DK004" in result.output and "sources" in result.output
