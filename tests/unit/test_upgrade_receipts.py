"""Source/share identity and publication use only temporary installations."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import dkify
from dkify import paths, scaffold, upgrade
from test_upgrade import SHA, installation, inspect_install  # shared synthetic uv fixture


BUILD = {"sha": SHA, "ref": "main", "repository": upgrade.UPSTREAM}


@pytest.fixture
def share_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path))
    source = tmp_path / "source"
    source.mkdir()
    (source / "template.md").write_text("original\n")
    staging = tmp_path / "staging"
    staging.mkdir()
    receipt = scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    target, backup = tmp_path / "share", tmp_path / "backup"
    scaffold.publish_share(staging, target, backup, expected_digest=None)
    return source, staging, target, backup, receipt


def test_build_receipt_distinguishes_legacy_and_corruption(tmp_path):
    assert dkify.build_receipt(tmp_path) is None
    stamp = tmp_path / "_build.json"
    for value in ('[]', 'null', '{', '{"sha": "short", "ref": "main"}'):
        stamp.write_text(value)
        assert dkify.build_receipt(tmp_path) == {}
    stamp.write_text(json.dumps(BUILD))
    assert dkify.build_receipt(tmp_path) == BUILD
    stamp.write_text(json.dumps({"sha": SHA, "ref": "main"}))
    assert dkify.build_receipt(tmp_path)["sha"] == SHA


def test_publication_retains_before_image_and_entry_cache(share_tree):
    source, staging, target, backup, original = share_tree
    cache = target / "entries/arbitrary/cache"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(b"\x00mutable bytes")
    cache.chmod(0o640)
    assert upgrade.share_digest(target) == original["content_digest"]
    (source / "template.md").write_text("new template\n")
    staging.mkdir()
    new = scaffold.prepare_share(source, staging, version=dkify.__version__, build={**BUILD, "sha": "b" * 40})
    scaffold.publish_share(staging, target, backup, expected_digest=original["content_digest"])
    assert (backup / "template.md").read_text() == "original\n"
    assert paths.share_receipt(target) == new
    for root in (target, backup):
        saved = root / "entries/arbitrary/cache"
        assert saved.read_bytes() == b"\x00mutable bytes"
        assert saved.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("change", ["bytes", "mode", "special-mode", "root-mode", "directory-mode", "missing", "corrupt", "unowned"])
def test_publication_refuses_modified_or_unproven_share(share_tree, change):
    source, staging, target, backup, original = share_tree
    if change == "bytes":
        (target / "template.md").write_text("user edit")
    elif change == "mode":
        (target / "template.md").chmod(0o700)
    elif change == "special-mode":
        (target / "template.md").chmod(0o4755)
    elif change == "root-mode":
        target.chmod(0o700)
    elif change == "directory-mode":
        (target / "extra-directory").mkdir()
    elif change in ("missing", "unowned"):
        (target / paths.SHARE_RECEIPT).unlink()
    else:
        (target / paths.SHARE_RECEIPT).write_text("[]")
    before = {p.name: p.read_bytes() for p in target.iterdir() if p.is_file()}
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    with pytest.raises(ValueError, match="ownership"):
        scaffold.publish_share(staging, target, backup, expected_digest=original["content_digest"])
    assert {p.name: p.read_bytes() for p in target.iterdir() if p.is_file()} == before
    assert not backup.exists()


def test_failed_publish_restores_old_share_and_cache(share_tree, monkeypatch):
    source, staging, target, backup, original = share_tree
    (target / "entries").mkdir()
    (target / "entries/cache").write_text("retained")
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    replace = os.replace
    def fail(source, destination):
        if source == staging:
            raise OSError("injected publication failure")
        replace(source, destination)
    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="injected"):
        scaffold.publish_share(staging, target, backup, expected_digest=original["content_digest"])
    assert paths.share_receipt(target) == original
    assert (target / "entries/cache").read_text() == "retained"
    assert not backup.exists()


def test_installed_receipt_contains_stable_package_and_share_evidence(installation, share_tree):
    package = installation[4]
    file = package / "module.py"
    file.write_text("value = 1\n")
    (package.parent / "cache-linked-module").hardlink_to(file)  # uv supports hardlinked package files
    first = inspect_install(installation)
    assert first["artifact_digest"].startswith("sha256:")
    assert first["share"] == {k: share_tree[4][k] for k in ("version", "commit", "content_digest")}
    (package / "__pycache__").mkdir()
    (package / "__pycache__/module.pyc").write_bytes(b"generated bytecode")
    assert inspect_install(installation)["artifact_digest"] == first["artifact_digest"]
    file.chmod(0o700)
    changed_mode = inspect_install(installation)["artifact_digest"]
    assert changed_mode != first["artifact_digest"]
    file.write_text("value = 2\n")
    assert inspect_install(installation)["artifact_digest"] != changed_mode
    (share_tree[2] / "template.md").write_text("user edit")
    result = inspect_install(installation)
    assert result["source"]["commit"] == SHA
    assert result["share"]["content_digest"] is None
    assert any("manual review" in text for text in result["reconstruction"]["evidence"])


@pytest.mark.parametrize("repository", [None, "file:///local/repo", "https://github.com/custom/dkify"])
def test_directory_install_requires_trusted_repository_stamp(installation, repository):
    env, _, _, direct, package = installation
    uv = env / "uv-receipt.toml"
    uv.write_text(uv.read_text().replace(f'git="{upgrade.UPSTREAM}?rev={SHA}"', 'directory="/synthetic/source"'))
    direct.clear()
    direct.update(url="file:///synthetic/source", dir_info={})
    stamp = {"sha": SHA, "ref": "main"}
    if repository:
        stamp["repository"] = repository
    (package / "_build.json").write_text(json.dumps(stamp))
    assert inspect_install(installation)["source"]["commit"] is None


@pytest.mark.parametrize("local", [False, True])
def test_installer_stamps_actual_clone_source_with_escaped_ref(tmp_path, local):
    """Stub every executable boundary; never contact upstream or install a tool."""
    commands = tmp_path / "bin"
    commands.mkdir()
    captured = tmp_path / "captured.json"
    ref = 'topic/"quoted"'
    git = commands / "git"
    git.write_text('''#!/bin/sh
if [ "$1" = clone ]; then
  for last; do :; done
  mkdir -p "$last/src/dkify"
else
  printf '%s\\n' ''' + SHA + '''
fi
''')
    uv = commands / "uv"
    uv.write_text('''#!/bin/sh
if [ "$1" = run ]; then
  shift 5
  exec "$TEST_PYTHON" "$@"
elif [ "$1 $2" = "tool install" ]; then
  for last; do :; done
  cp "$last/src/dkify/_build.json" "$CAPTURED"
else
  printf '%s\\n' "$TEST_BIN"
fi
''')
    cli = commands / "dkify"
    cli.write_text('#!/bin/sh\n[ "$1" != --version ] || echo "dkify 3.10.1"\n')
    for path in (git, uv, cli):
        path.chmod(0o755)
    env = {**os.environ, "PATH": str(commands) + os.pathsep + os.environ["PATH"],
           "DKIFY_REPO": "custom/dkify", "DKIFY_REF": ref, "TEST_PYTHON": sys.executable,
           "CAPTURED": str(captured), "TEST_BIN": str(commands)}
    # Skip host gh authentication without modifying any real credentials.
    gh = commands / "gh"
    gh.write_text('#!/bin/sh\nexit 1\n')
    gh.chmod(0o755)
    env.pop("DKIFY_SOURCE", None)
    if local:
        source = tmp_path / 'local "source"'
        source.mkdir()
        env["DKIFY_SOURCE"] = str(source)
    result = subprocess.run(["bash", str(Path(__file__).resolve().parents[2] / "install.sh")], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    stamp = json.loads(captured.read_text())
    assert stamp["ref"] == ref
    assert stamp["sha"] == SHA
    assert stamp["repository"] == ("file://" + str(source) if local else "https://github.com/custom/dkify.git")


def test_legacy_share_requires_matching_installed_package_and_preserves_backup(installation, share_tree):
    import shutil

    source, staging, target, backup, _ = share_tree
    packaged = installation[4] / "share"
    shutil.copytree(source, packaged)
    (target / paths.SHARE_RECEIPT).unlink()
    (target / "VERSION").write_text(installation[2].version + "\n")
    installed = inspect_install(installation)
    proof = upgrade.legacy_share_receipt(target, packaged, installed)
    assert proof["commit"] == SHA
    assert not (target / paths.SHARE_RECEIPT).exists()
    for changed in ({**installed, "method": "unknown"},
                    {**installed, "source": {**installed["source"], "commit": None}},
                    {**installed, "artifact_digest": "sha256:" + "0" * 64}):
        assert upgrade.legacy_share_receipt(target, packaged, changed) is None
    (target / "template.md").write_text("user edit")
    assert upgrade.legacy_share_receipt(target, packaged, installed) is None
    (target / "template.md").write_text("original\n")
    (target / "template.md").chmod(0o700)
    assert upgrade.legacy_share_receipt(target, packaged, installed) is None
    (target / "template.md").chmod((packaged / "template.md").stat().st_mode & 0o777)
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    scaffold.publish_share(staging, target, backup, expected_digest=proof["content_digest"], legacy=(packaged, installed))
    assert not (backup / paths.SHARE_RECEIPT).exists()
    assert (backup / "VERSION").read_text().strip() == installed["source"]["version"]
    assert paths.share_receipt(target)["commit"] == SHA


def test_share_bytecode_is_not_ownership(share_tree):
    source, staging, target, backup, original = share_tree
    cache = target / "__pycache__"
    cache.mkdir()
    (cache / "generated.pyc").write_bytes(b"new bytecode")
    assert upgrade.share_digest(target) == original["content_digest"]
    (cache / "generated.pyc").write_bytes(b"changed bytecode")
    assert upgrade.share_digest(target) == original["content_digest"]


@pytest.mark.parametrize("linked", ["symlink", "hardlink"])
def test_linked_receipts_do_not_prove_ownership(share_tree, linked):
    _, _, target, _, _ = share_tree
    stamp = target / paths.SHARE_RECEIPT
    saved = target.parent / "saved-receipt"
    stamp.rename(saved)
    if linked == "symlink":
        stamp.symlink_to(saved)
    else:
        stamp.hardlink_to(saved)
    assert paths.share_receipt(target) is None


def test_publication_rejects_symlinked_ancestors(share_tree):
    source, staging, target, backup, original = share_tree
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    alias = target.parent / "alias"
    alias.symlink_to(target.parent, target_is_directory=True)
    with pytest.raises(ValueError, match="linked"):
        scaffold.publish_share(alias / staging.name, target, backup, expected_digest=original["content_digest"])
    assert target.exists() and not backup.exists()


def test_nested_reserved_names_remain_packaged_content(share_tree):
    source, staging, _, _, _ = share_tree
    (source / "nested/entries").mkdir(parents=True)
    (source / "nested/entries/template").write_text("legitimate template")
    (source / "nested" / paths.SHARE_RECEIPT).write_text("legitimate nested data")
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    assert (staging / "nested/entries/template").read_text() == "legitimate template"
    assert (staging / "nested" / paths.SHARE_RECEIPT).read_text() == "legitimate nested data"


def test_first_publication_rejects_reserved_cache_symlink(share_tree):
    source, staging, target, backup, _ = share_tree
    import shutil
    shutil.rmtree(target)
    staging.mkdir()
    scaffold.prepare_share(source, staging, version=dkify.__version__, build=BUILD)
    (staging / "entries").symlink_to(target.parent / "missing")
    with pytest.raises(ValueError, match="reserved"):
        scaffold.publish_share(staging, target, backup, expected_digest=None)
    assert not target.exists()


def test_receipt_special_file_fails_closed_without_opening(share_tree, tmp_path):
    target = share_tree[2]
    (target / paths.SHARE_RECEIPT).unlink()
    os.mkfifo(target / paths.SHARE_RECEIPT)
    assert paths.share_receipt(target) is None
    os.mkfifo(tmp_path / "_build.json")
    assert dkify.build_receipt(tmp_path) == {}


def test_candidate_digest_keeps_bytecode_in_tamper_boundary(tmp_path):
    before = upgrade._content_digest(tmp_path)
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    bytecode = cache / "module.pyc"
    bytecode.write_bytes(b"candidate bytecode")
    added = upgrade._content_digest(tmp_path)
    assert added != before
    bytecode.write_bytes(b"tampered bytecode")
    assert upgrade._content_digest(tmp_path) != added


def test_uv_hardlinked_build_stamp_remains_supported(installation):
    package = installation[4]
    cached = package.parent / "cached-build.json"
    cached.write_text(json.dumps(BUILD))
    (package / "_build.json").hardlink_to(cached)
    assert dkify.build_receipt(package) == BUILD
    result = inspect_install(installation)
    assert result["method"] == "uv-tool"
    assert result["source"]["commit"] == SHA
    assert result["artifact_digest"].startswith("sha256:")
