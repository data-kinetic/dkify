"""Focused preservation checks for distributor retirement. [NOLOG]"""

from pathlib import Path

import pytest

from dkify.packs import VendoredTreeDivergence, _backup_retired
from dkify.scaffold.makefiles import pack_mk, retire_vendored_suite


def test_retire_make_preserves_user_text_and_other_registration(tmp_path):
    mk = tmp_path / ".dk/make/distributor.mk"
    mk.parent.mkdir(parents=True)
    header = pack_mk("distributor", ".dk/distributor", noun="vendored tree")
    mine = "# my dk-pack notes\n$(eval $(call dk-pack,custom,custom-runtime))\ncustom:\n\t@echo dk-pack diagnostic\n"
    mk.write_text(header + mine)

    assert retire_vendored_suite(tmp_path, "distributor", dry=True) == "kept your targets"
    assert mk.read_text() == header + mine
    assert retire_vendored_suite(tmp_path, "distributor") == "kept your targets"
    assert mk.read_text().endswith(mine)
    assert "$(call dk-pack,distributor,.dk/distributor)" not in mk.read_text()


def test_crlf_make_is_not_byte_identical_to_shipped_file(tmp_path):
    mk = tmp_path / ".dk/make/distributor.mk"
    mk.parent.mkdir(parents=True)
    mk.write_bytes(pack_mk("distributor", ".dk/distributor", noun="vendored tree").replace("\n", "\r\n").encode())
    assert retire_vendored_suite(tmp_path, "distributor") == "kept your targets"
    assert mk.exists()


def test_linked_dk_blocks_retired_backup_and_make_retirement(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    (outside / "distributor").mkdir(parents=True)
    target = outside / "distributor/legacy.py"
    target.write_bytes(b"edited\n")
    (outside / "make").mkdir()
    mk = outside / "make/distributor.mk"
    mk.write_text(pack_mk("distributor", ".dk/distributor", noun="vendored tree"))
    (root / ".dk").symlink_to(outside, target_is_directory=True)

    with pytest.raises(VendoredTreeDivergence, match="unsafe backup"):
        _backup_retired(root, target, ".dk/distributor/legacy.py", None)
    assert target.read_bytes() == b"edited\n"
    assert not (outside / ".upgrade-backup").exists()
    assert retire_vendored_suite(root, "distributor") == "kept unsafe path"
    assert mk.exists()


@pytest.mark.parametrize("linked_part", [".upgrade-backup", "slot", "distributor"])
def test_linked_backup_component_is_rejected(tmp_path, linked_part):
    root = tmp_path / "project"
    target = root / ".dk/distributor/legacy.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"edited\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    base = root / ".dk/.upgrade-backup"
    if linked_part == ".upgrade-backup":
        base.symlink_to(outside, target_is_directory=True)
    elif linked_part == "slot":
        base.mkdir()
        (base / "slot").symlink_to(outside, target_is_directory=True)
    else:
        (base / "slot/.dk").mkdir(parents=True)
        (base / "slot/.dk/distributor").symlink_to(outside, target_is_directory=True)

    with pytest.raises(VendoredTreeDivergence, match="unsafe backup"):
        _backup_retired(root, target, ".dk/distributor/legacy.py", base / "slot")
    assert target.read_bytes() == b"edited\n"
    assert list(outside.iterdir()) == []


def test_existing_backup_destination_is_never_overwritten(tmp_path):
    root = tmp_path / "project"
    target = root / ".dk/distributor/legacy.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"edited\n")
    base = root / ".dk/.upgrade-backup/slot/.dk/distributor"
    base.mkdir(parents=True)
    saved = base / "legacy.py"
    saved.write_bytes(b"prior backup\n")

    with pytest.raises(FileExistsError):
        _backup_retired(root, target, ".dk/distributor/legacy.py", root / ".dk/.upgrade-backup/slot")
    assert saved.read_bytes() == b"prior backup\n"
    assert target.read_bytes() == b"edited\n"
