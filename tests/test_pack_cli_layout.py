"""`dkify pack add` and `pack remove` follow whichever layout the project already uses.

The resolver accepts both layouts (see test_pack_layout.py). The CLI has to agree with it, or a
project that migrated to `.dk/packs/` gets its next pack scaffolded back into a sibling dir and
ends up with both — the one state `find_pack_root` refuses outright.

The rule is deliberately not a flag with a default. A project's layout is a fact about the
project, already written on disk, and asking the operator to restate it correctly on every
`pack add` is a way to get it wrong once. `.dk/packs/` existing IS the answer.
"""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify import packs as packmod
from tests.test_packs import _make_templates_with_pack, _use_templates

runner = CliRunner()


def _project(tmp_path, *, nested: bool):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: proj\npacks: []\n")
    if nested:
        (tmp_path / ".dk" / "packs").mkdir()
    return tmp_path


def test_a_project_with_dk_packs_gets_nested_packs(tmp_path):
    root = _project(tmp_path, nested=True)

    assert packmod.pack_dir(root, "cf") == root / ".dk" / "packs" / "cf"


def test_a_project_without_it_keeps_the_sibling_layout(tmp_path):
    """Four projects are on this layout. `pack add` must not migrate them as a side effect."""
    root = _project(tmp_path, nested=False)

    assert packmod.pack_dir(root, "cf") == root / ".dk-cf"


def test_an_installed_pack_is_found_where_it_actually_is(tmp_path):
    """Whatever the project-level default, an existing pack wins — otherwise `pack remove` on a
    sibling pack in a project that has since created `.dk/packs/` would report it absent and
    leave it installed."""
    root = _project(tmp_path, nested=True)
    legacy = root / ".dk-gtm"
    legacy.mkdir()
    (legacy / "config.yaml").write_text("name: gtm\n")

    assert packmod.pack_dir(root, "gtm") == legacy


# ─── what a project's layout is DECIDED BY, end to end through the CLI ───────
#
# The two tests below are the pair that states the WS-9 change. `pack_dir()`'s rule did not
# move; what moved is the fact on disk that the rule reads.


def test_a_fresh_init_puts_packs_under_dk_packs(tmp_path, monkeypatch):
    """New projects are born nested.

    `pack_dir()` falls back to `.dk-<slug>/` when `.dk/packs/` is absent — and on a fresh
    project it was always absent, so the fallback was the de-facto default and every project
    the CLI ever created landed on the legacy layout. Meanwhile the `.gitignore` rules lead
    with the nested paths, `find_pack_root` is tested against nested, and the ported pack
    suites had to be written layout-agnostic to straddle the contradiction.

    `init` creates `.dk/packs/` (with a `.gitkeep`, since git does not track empty directories
    and the marker has to survive a clone). The resolution rule is untouched.
    """
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(
        app, ["init", "proj", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive",
              "--distributor", "off", "--packs", "demo"]
    )
    assert result.exit_code == 0, result.output

    assert (tmp_path / ".dk" / "packs" / "demo" / "config.yaml").is_file()
    assert not (tmp_path / ".dk-demo").exists()
    # The marker is committable, or a clone would resolve back to the legacy layout.
    assert (tmp_path / ".dk" / "packs" / ".gitkeep").is_file()
    assert packmod.pack_dir(tmp_path, "demo") == tmp_path / ".dk" / "packs" / "demo"


def test_a_project_already_on_the_sibling_layout_stays_there(tmp_path, monkeypatch):
    """Changing the default for NEW projects must not migrate an existing one.

    A project with `.dk-<slug>/` has already stated its layout. `pack add` keeps scaffolding
    siblings there, and — because this code path also runs under `init --force` over an
    existing project — `init` does not plant `.dk/packs/` in a project that has a sibling pack
    on disk. Doing so would send the next `pack add` nested while the installed packs stayed
    siblings: the half-migrated state `pack_dir()` rule 2 refuses to guess about.
    """
    templates = _make_templates_with_pack(tmp_path)
    _use_templates(monkeypatch, templates)
    monkeypatch.chdir(tmp_path)

    runner.invoke(app, ["init", "proj", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive",
                        "--distributor", "off"])
    # Put the project on the legacy layout, exactly as a pre-WS-9 project is.
    (tmp_path / ".dk" / "packs" / ".gitkeep").unlink()
    (tmp_path / ".dk" / "packs").rmdir()
    legacy = tmp_path / ".dk-other"
    legacy.mkdir()
    (legacy / "config.yaml").write_text("name: other\n")

    add = runner.invoke(app, ["pack", "add", "demo"])
    assert add.exit_code == 0, add.output
    assert (tmp_path / ".dk-demo" / "config.yaml").is_file()
    assert not (tmp_path / ".dk" / "packs" / "demo").exists()

    # And a re-init over it does not flip the project mid-flight either.
    re_init = runner.invoke(app, ["init", "proj", "--ai", "claude", "--profile", "full", "--no-git",
                                  "--no-interactive", "--force", "--distributor", "off"])
    assert re_init.exit_code == 0, re_init.output
    assert not (tmp_path / ".dk" / "packs").exists()
    assert packmod.pack_dir(tmp_path, "demo") == tmp_path / ".dk-demo"


def test_a_pack_in_both_layouts_raises_rather_than_choosing(tmp_path):
    """Same rule as the resolver: refusing costs a clear error, choosing costs a wrong number."""
    root = _project(tmp_path, nested=True)
    for d in (root / ".dk-cf", root / ".dk" / "packs" / "cf"):
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.yaml").write_text("name: cf\n")

    with pytest.raises(RuntimeError) as e:
        packmod.pack_dir(root, "cf")

    assert ".dk/packs/cf" in str(e.value) and ".dk-cf" in str(e.value)
