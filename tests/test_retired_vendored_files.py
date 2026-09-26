"""A file dkify itself retired from a vendored tree must not freeze that tree forever.

DK-OS PR 4 task 3 deleted `src/dkd/verify/gates.py` and `tests/test_gates.py` from
`templates/scaffold-distributor/`. Every project vendored before that still has both, byte for
byte as dkify shipped them — and the orphan guard (`vendored_orphans`) cannot tell dkify's own
retired file from one a user added. So every existing project, DK-OS-v3 included, reported

    Blocked: .dk/distributor holds 2 file(s) this template does not carry ...

and its vendored `dkd` was never refreshed again: none of the series' dkd changes arrived.

The fix is `packs.RETIRED_VENDORED_FILES`: per tree, per path, the sha256 of every version dkify
ever shipped. A retired file whose bytes are one of those is dkify's, untouched — not an orphan,
and removed by the refresh. A retired file with any other bytes is the user's edit: still an
orphan, still Blocked, never deleted.

The fixtures under tests/fixtures/retired-vendored/ are `git show 187e144:<path>` — the only
committed version of each file — with a `.shipped` suffix so pytest does not collect them.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify import packs
from dkify.packs import (
    RETIRED_VENDORED_FILES,
    VENDORED_TREES,
    VendoredTreeDivergence,
    _tree_differs,
    vendor_tree,
    vendored_orphans,
)

runner = CliRunner()

TEMPLATES = Path(__file__).parent.parent / "templates"
SHIPPED = Path(__file__).parent / "fixtures" / "retired-vendored" / "distributor"
RETIRED = ("src/dkd/verify/gates.py", "tests/test_gates.py")
#: A file this series changed, so "stale vs current" is a real difference to deliver.
STALE = "src/dkd/cli.py"


def _dist(root: Path) -> Path:
    return root / ".dk" / "distributor"


def _as_pre_task_3(root: Path) -> None:
    """Put the project's vendored distributor back to what a pre-task-3 dkify left there."""
    for rel in RETIRED:
        (_dist(root) / rel).parent.mkdir(parents=True, exist_ok=True)
        (_dist(root) / rel).write_bytes((SHIPPED / f"{rel}.shipped").read_bytes())
    cli = _dist(root) / STALE
    cli.write_text(cli.read_text() + "\n# pre-task-3 dkd\n")


@pytest.fixture
def old_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(app, ["init", "x", "--ai", "claude", "--no-git", "--no-interactive"])
    assert result.exit_code == 0, result.output
    assert _dist(tmp_path).is_dir()
    _as_pre_task_3(tmp_path)
    return tmp_path


def _flat(output: str) -> str:
    """Rich wraps long lines at the terminal width; compare on whitespace-collapsed text."""
    return " ".join(output.split())


# ---- the registry ------------------------------------------------------------------------


def test_the_fixtures_are_the_bytes_the_registry_names():
    for rel in RETIRED:
        digest = hashlib.sha256((SHIPPED / f"{rel}.shipped").read_bytes()).hexdigest()
        assert digest in RETIRED_VENDORED_FILES["distributor"][rel], rel


def test_every_retired_file_is_absent_from_the_current_template():
    """Re-adding a retired file to a template makes its registry entry a lie: an edited copy
    would stop being an orphan (the template carries it) while the entry still claims dkify
    may delete it. Whoever re-adds the file removes the entry."""
    for tree, files in RETIRED_VENDORED_FILES.items():
        assert tree in VENDORED_TREES, tree
        template_rel, _ = VENDORED_TREES[tree]
        for rel, hashes in files.items():
            assert not (TEMPLATES / template_rel / rel).exists(), f"{tree}: {rel} is back"
            assert hashes, f"{tree}: {rel} has no shipped hash"
            assert all(len(h) == 64 for h in hashes), rel


# ---- upgrade --------------------------------------------------------------------------------


def test_upgrade_refreshes_a_pre_task_3_distributor_and_removes_the_retired_files(old_project):
    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert "Blocked" not in result.output, result.output
    for rel in RETIRED:
        assert not (_dist(old_project) / rel).exists(), rel
    # The point of the fix: the vendored dkd is current again.
    src = TEMPLATES / "scaffold-distributor"
    assert (_dist(old_project) / STALE).read_bytes() == (src / STALE).read_bytes()
    assert not _tree_differs(src, _dist(old_project))
    assert vendored_orphans("distributor", old_project) == []
    # verify/ still holds template modules, so it stays.
    assert (_dist(old_project) / "src/dkd/verify/__init__.py").is_file()


def test_check_reports_the_refresh_not_blocked_and_writes_nothing(old_project):
    stale = (_dist(old_project) / STALE).read_bytes()

    result = runner.invoke(app, ["upgrade", "--check", "-v"])

    assert result.exit_code != 0, result.output
    assert "Blocked" not in result.output, result.output
    assert ".dk/distributor/ (refreshed)" in result.output, result.output
    for rel in RETIRED:
        assert (_dist(old_project) / rel).is_file(), rel
    assert (_dist(old_project) / STALE).read_bytes() == stale


def test_check_reports_a_refresh_when_only_retired_files_remain(tmp_path, monkeypatch):
    """Everything else current: removing the retired files is still a change to report."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    assert runner.invoke(
        app, ["init", "x", "--ai", "claude", "--no-git", "--no-interactive"]
    ).exit_code == 0
    for rel in RETIRED:
        target = _dist(tmp_path) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((SHIPPED / f"{rel}.shipped").read_bytes())

    result = runner.invoke(app, ["upgrade", "--check", "-v"])

    assert result.exit_code != 0, result.output
    assert ".dk/distributor/ (refreshed)" in result.output, result.output
    assert (_dist(tmp_path) / RETIRED[0]).is_file()


def test_an_edited_retired_file_is_backed_up_before_refresh(old_project):
    gates = _dist(old_project) / "src/dkd/verify/gates.py"
    gates.write_text(gates.read_text() + "# my own gate tweak\n")
    edited = gates.read_bytes()

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert "Blocked:" not in result.output
    backups = list((old_project / ".dk/.upgrade-backup").rglob("gates.py"))
    assert len(backups) == 1 and backups[0].read_bytes() == edited
    for rel in RETIRED:
        assert not (_dist(old_project) / rel).exists(), rel
    assert (_dist(old_project) / STALE).read_bytes() == (TEMPLATES / "scaffold-distributor" / STALE).read_bytes()


def test_a_user_added_file_is_still_blocked(old_project):
    mine = _dist(old_project) / "src/dkd/verify/my_gate.py"
    mine.write_text("# mine\n")

    result = runner.invoke(app, ["upgrade"])

    flat = _flat(result.output)
    assert "Blocked:" in flat
    assert "src/dkd/verify/my_gate.py" in flat
    assert "src/dkd/verify/gates.py" not in flat
    assert mine.is_file()
    for rel in RETIRED:
        assert (_dist(old_project) / rel).is_file(), rel


# ---- vendor_tree, generically -------------------------------------------------------------


def test_vendor_tree_prunes_a_directory_the_retirement_leaves_empty(tmp_path, monkeypatch):
    """Generic over `VENDORED_TREES`: any tree, any retired path. A directory that held only
    retired files and is not in the template goes too; one the template carries stays."""
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    vendor_tree("plane", root)
    plane = root / ".dk" / "plane"
    old = plane / "legacy" / "deep" / "old.py"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"shipped once\n")
    monkeypatch.setitem(
        packs.RETIRED_VENDORED_FILES,
        "plane",
        {"legacy/deep/old.py": frozenset({hashlib.sha256(b"shipped once\n").hexdigest()})},
    )

    assert vendored_orphans("plane", root) == []
    assert vendor_tree("plane", root) is True
    assert not (plane / "legacy").exists()
    assert plane.is_dir()


def test_vendor_tree_backs_up_an_edited_retired_file(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    vendor_tree("plane", root)
    old = root / ".dk" / "plane" / "legacy.py"
    old.write_bytes(b"shipped once, then edited\n")
    monkeypatch.setitem(
        packs.RETIRED_VENDORED_FILES,
        "plane",
        {"legacy.py": frozenset({hashlib.sha256(b"shipped once\n").hexdigest()})},
    )

    assert vendor_tree("plane", root)
    assert not old.exists()
    backups = list((root / ".dk/.upgrade-backup").rglob("legacy.py"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == b"shipped once, then edited\n"


# ---- final review D1/D2: deletion stays inside the tree, and after the copy ----------------


def _plane_with_retired(tmp_path: Path, monkeypatch, rel: str, body: bytes = b"shipped once\n"):
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    vendor_tree("plane", root)
    monkeypatch.setitem(
        packs.RETIRED_VENDORED_FILES,
        "plane",
        {rel: frozenset({hashlib.sha256(body).hexdigest()})},
    )
    return root, root / ".dk" / "plane"


def test_a_retired_path_behind_a_symlinked_parent_is_never_deleted(tmp_path, monkeypatch):
    """D1. `dst / rel` follows a symlinked parent directory, so the retired file it names can
    live OUTSIDE the vendored tree. It must not be unlinked (nor its directory removed), and
    it is not quietly passed over either: the refresh reports it and stays Blocked."""
    root, plane = _plane_with_retired(tmp_path, monkeypatch, "legacy/old.py")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "old.py").write_bytes(b"shipped once\n")
    (plane / "legacy").symlink_to(outside, target_is_directory=True)

    assert "legacy/old.py" in vendored_orphans("plane", root)
    with pytest.raises(VendoredTreeDivergence, match="legacy/old.py"):
        vendor_tree("plane", root)
    assert (outside / "old.py").read_bytes() == b"shipped once\n"
    assert outside.is_dir()


def test_remove_retired_refuses_a_path_that_escapes_the_tree(tmp_path):
    """D1, at the deletion itself: even if a caller hands it an escaping path."""
    src = tmp_path / "src"
    src.mkdir()
    dst = tmp_path / "dst"
    dst.mkdir()
    outside = tmp_path / "outside" / "deep"
    outside.mkdir(parents=True)
    (outside / "old.py").write_text("x")
    (dst / "legacy").symlink_to(outside.parent, target_is_directory=True)

    kept = packs._remove_retired(src, dst, ["legacy/deep/old.py"])

    assert kept == ["legacy/deep/old.py"]
    assert (outside / "old.py").is_file()
    assert outside.is_dir()


def test_a_failed_copy_leaves_the_retired_files_in_place(tmp_path, monkeypatch):
    """D2. The retired files are deleted AFTER the copy succeeds, so a copy that fails part
    way leaves the old tree as it was rather than half-pruned."""
    root, plane = _plane_with_retired(tmp_path, monkeypatch, "legacy.py")
    old = plane / "legacy.py"
    old.write_bytes(b"shipped once\n")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(packs.shutil, "copytree", boom)
    with pytest.raises(OSError, match="disk full"):
        vendor_tree("plane", root)
    assert old.read_bytes() == b"shipped once\n"
