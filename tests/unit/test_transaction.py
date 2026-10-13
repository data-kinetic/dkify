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
