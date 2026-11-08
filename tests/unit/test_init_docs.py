"""`dkify init --docs` writes `.dk/docs/` and records `docs = true`; sync keeps it current."""

from __future__ import annotations

from _entries import env, project  # noqa: F401
from dkify import config, scaffold


def test_init_without_docs_writes_no_docs(project):
    assert scaffold.init(project, ["claude"], force=True) == 0
    assert not (project / ".dk" / "docs").exists()
    assert not config.get(config.load(project)[0], "docs")


def test_init_with_docs_writes_the_four_files(project):
    assert scaffold.init(project, ["claude"], force=True, docs=True) == 0
    docs = project / ".dk" / "docs"
    assert (docs / "README.md").is_file()
    assert (docs / "dkify.md").is_file()
    assert (docs / "mini-factory.md").is_file()
    assert (docs / "herdr.md").is_file()
    assert "dkify task begin" in (docs / "dkify.md").read_text()
    assert "mini-factory run" in (docs / "mini-factory.md").read_text()
    assert config.get(config.load(project)[0], "docs") is True


def test_docs_are_dkify_owned_and_a_hand_edit_is_refused(project):
    assert scaffold.init(project, ["claude"], force=True, docs=True) == 0
    path = project / ".dk" / "docs" / "dkify.md"
    path.write_text(path.read_text() + "\nhand edit\n")
    assert scaffold.sync(project, check=True) == 1
    assert "hand edit" in path.read_text()  # kept, nothing written
    assert scaffold.sync(project, force=True) == 0
    assert scaffold.sync(project, check=True) == 0


def test_config_docs_true_without_the_flag_still_renders(project):
    assert scaffold.init(project, ["claude"], force=True) == 0
    path = project / ".dk" / "config.toml"
    path.write_text(path.read_text() + "\ndocs = true\n")
    assert scaffold.sync(project) == 0
    assert (project / ".dk" / "docs" / "README.md").is_file()