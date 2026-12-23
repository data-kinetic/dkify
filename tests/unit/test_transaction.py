"""scaffold.Transaction records one change per path, its net effect: a report built from it lists each path once."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkify import scaffold


@pytest.mark.parametrize("dry_run", [False, True], ids=["real", "dry-run"])
def test_each_path_is_one_change_with_its_net_effect(tmp_path: Path, dry_run: bool) -> None:
    for rel in ("kept.md", "replaced.md", "gone.md"):
        (tmp_path / rel).write_text("old\n")
    tx = scaffold.Transaction(tmp_path, dry_run=dry_run)
    tx.write("kept.md", "one\n")
    tx.write("kept.md", "two\n")  # written twice: one write
    tx.delete("replaced.md")
    tx.write("replaced.md", "new\n")  # deleted, then written again: a write
    tx.write("gone.md", "one\n")
    tx.delete("gone.md")  # written, then deleted: a delete
    tx.write("new.md", "one\n")
    tx.write("new.md", "two\n")  # created, then written: a create
    assert tx.changes == [("write", "kept.md"), ("write", "replaced.md"), ("delete", "gone.md"), ("create", "new.md")]


def test_a_file_made_and_removed_in_one_transaction_is_no_change(tmp_path: Path) -> None:
    tx = scaffold.Transaction(tmp_path)
    tx.write("tmp.md", "x\n")
    tx.delete("tmp.md")
    assert tx.changes == [] and not (tmp_path / "tmp.md").exists()
    tx.rollback()
    assert list(tmp_path.iterdir()) == []


def test_rollback_and_writes_keep_each_file_mode(tmp_path: Path) -> None:
    """A rolled-back delete came back without its exec bit, and a write over a script dropped it (os.replace)."""
    for rel, mode in (("gone.sh", 0o755), ("kept.sh", 0o750), ("plain.md", 0o640)):
        (tmp_path / rel).write_text("old\n")
        (tmp_path / rel).chmod(mode)
    tx = scaffold.Transaction(tmp_path)
    tx.delete("gone.sh")
    tx.write("kept.sh", "new\n")
    assert (tmp_path / "kept.sh").stat().st_mode & 0o7777 == 0o750  # a write keeps the file's mode
    (tmp_path / "plain.md").chmod(0o644)
    tx.write("plain.md", "new\n")
    tx.rollback()
    assert {p.name: (p.read_text(), p.stat().st_mode & 0o7777) for p in tmp_path.iterdir()} == {
        "gone.sh": ("old\n", 0o755), "kept.sh": ("old\n", 0o750), "plain.md": ("old\n", 0o644)}


@pytest.mark.parametrize("path, scratch", [("{tmp}/repo", True), ("/home/x/pytest-of-x/pytest-1/repo", True),
                                           ("/srv/code/app", False)])
def test_a_temp_or_pytest_tree_is_never_registered(tmp_path: Path, monkeypatch, path: str, scratch: bool) -> None:
    monkeypatch.delenv("DKIFY_REGISTER_TEMP", raising=False)
    project = Path(path.format(tmp=__import__("tempfile").gettempdir()))
    assert scaffold._scratch(project) is scratch
    monkeypatch.setenv("DKIFY_REGISTER_TEMP", "1")
    assert scaffold._scratch(project) is False


def test_a_worktree_under_dk_runs_is_never_registered(monkeypatch) -> None:
    """~100 swarm worktrees (<app>/.dk/runs/<run>/worktrees/T0xx) sat in projects.txt: sync-all would render into them."""
    for env in ("0", "1"):
        monkeypatch.setenv("DKIFY_REGISTER_TEMP", env)
        assert scaffold._scratch(Path("/srv/code/app/.dk/runs/20261016T050035-6aeb52/worktrees/T035"))
        assert scaffold._scratch(Path("/srv/code/app/.dk/runs/r/heal-wt"))
        assert not scaffold._scratch(Path("/srv/code/app"))


def test_register_waits_for_the_registry_lock(tmp_path: Path, monkeypatch) -> None:
    """A prune rewriting projects.txt while an init appends lost the init's entry: both hold projects.txt.lock."""
    import threading
    import time

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_REGISTER_TEMP", "1")
    with scaffold._registry() as registry:
        registry.write_text("/srv/a\n")
        late = threading.Thread(target=scaffold.register, args=(Path("/srv/b"),))
        late.start()
        time.sleep(0.3)
        assert late.is_alive() and registry.read_text() == "/srv/a\n"  # blocked until the rewrite is done
        registry.write_text("/srv/a\n/srv/c\n")
    late.join(5)
    assert registry.read_text() == "/srv/a\n/srv/c\n/srv/b\n"
