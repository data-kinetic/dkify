"""`dkify upgrade` is an identity comparison and a reinstall: no plan, no review, no journal.

Everything here is a child process or a stamped directory, so nothing installs a tool and nothing contacts a remote
(the two `_run` seams are replaced).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

import dkify
from dkify import upgrade

SHA = "a" * 40
OTHER = "b" * 40


def stamp(monkeypatch, value):
    monkeypatch.setattr(dkify, "build_receipt", lambda package=None: value)


def args(**fields) -> argparse.Namespace:
    return argparse.Namespace(check=fields.get("check", False), ref=fields.get("ref"), path=fields.get("path"))


def tree(tmp_path: Path, version: str = "3.20.1") -> Path:
    root = tmp_path / "tree"
    root.mkdir()
    (root / "pyproject.toml").write_text(f'[project]\nname = "dkify"\nversion = "{version}"\n')
    return root


def test_an_unstamped_checkout_has_no_identity(monkeypatch):
    stamp(monkeypatch, None)
    assert upgrade.installed_identity() is None


def test_an_unreadable_stamp_is_refused_not_confused_with_a_missing_one(monkeypatch):
    stamp(monkeypatch, {})
    with pytest.raises(upgrade.UpgradeError, match="unreadable"):
        upgrade.installed_identity()


def test_the_stamp_is_the_identity_and_the_hub_is_the_default_repository(monkeypatch):
    stamp(monkeypatch, {"sha": SHA, "ref": "main"})
    identity = upgrade.installed_identity()
    assert identity == {"version": dkify.__version__, "commit": SHA, "ref": "main",
                        "repository": upgrade.UPSTREAM}
    stamp(monkeypatch, {"sha": SHA, "ref": "v3.20.1", "repository": "https://example.invalid/dkify"})
    assert upgrade.installed_identity()["repository"] == "https://example.invalid/dkify"


def test_a_full_commit_needs_no_lookup(monkeypatch):
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: pytest.fail("a full commit must not ask the remote"))
    assert upgrade.remote_commit(upgrade.UPSTREAM, SHA) == SHA


@pytest.mark.parametrize("listing, expected", [
    (f"{SHA}\trefs/tags/v1\n", SHA),                                   # a tag
    (f"{SHA}\trefs/heads/v1\n", SHA),                                  # a branch
    (f"{OTHER}\trefs/heads/v1\n{SHA}\trefs/tags/v1\n", SHA),           # a tag wins over a branch of the same name
    ("", None),                                                         # nothing there
    ("not-a-sha\trefs/tags/v1\n", None),                                # a malformed answer is not a target
])
def test_a_ref_resolves_to_its_commit(monkeypatch, listing, expected):
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: listing)
    assert upgrade.remote_commit(upgrade.UPSTREAM, "v1") == expected


def test_a_local_tree_reports_its_version_and_commit(tmp_path, monkeypatch):
    root = tree(tmp_path)
    monkeypatch.setattr(upgrade, "_run", lambda argv, *a, **k: str(source) + "\n" if "show-toplevel" in argv else SHA + "\n")
    identity = upgrade.local_identity(root)
    assert identity == {"kind": "path", "source": str(root), "version": "3.20.1", "commit": SHA, "ref": None}


def test_a_plain_directory_has_a_version_and_no_commit(tmp_path, monkeypatch):
    root = tree(tmp_path)
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: (_ for _ in ()).throw(upgrade.UpgradeError("not a repository")))
    identity = upgrade.local_identity(root)
    assert identity["version"] == "3.20.1" and identity["commit"] is None


def test_the_install_command_installs_a_stamped_checkout():
    assert upgrade.install_argv(Path("/tmp/checkout")) == ["uv", "tool", "install", "--force", "--quiet",
                                                           "--python", "3.14", "/tmp/checkout"]


@pytest.mark.parametrize("installed, wanted, equal", [
    (None, {"commit": SHA}, False),
    ({"commit": SHA}, {"commit": SHA}, True),
    ({"commit": SHA}, {"commit": OTHER}, False),
    ({"version": "3.20.1", "commit": None}, {"version": "3.20.1", "commit": None}, False),   # a version is not evidence
    ({"version": "3.20.1", "commit": SHA}, {"version": "3.20.1", "commit": None}, False),     # fail closed
])
def test_identity_equality_needs_the_commit(installed, wanted, equal):
    assert upgrade.same(installed, wanted) is equal


def test_a_checkout_is_stamped_with_what_it_is(tmp_path, monkeypatch):
    source = tree(tmp_path)
    (source / "src/dkify").mkdir(parents=True)
    monkeypatch.setattr(upgrade, "_run", lambda argv, *a, **k: str(source) + "\n" if "show-toplevel" in argv else SHA + "\n")
    wanted = {"kind": "path", "source": str(source), "commit": SHA, "ref": None, "version": "3.20.1"}
    work = tmp_path / "work"
    work.mkdir()
    built = upgrade.checkout(wanted, work)
    stamp = json.loads((built / "src/dkify/_build.json").read_text())
    assert stamp["sha"] == SHA and stamp["ref"] == "local"
    assert stamp["repository"].startswith("file://")


def test_a_plain_directory_installs_unstamped(tmp_path, monkeypatch):
    source = tree(tmp_path)
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: (_ for _ in ()).throw(upgrade.UpgradeError("not a repository")))
    work = tmp_path / "work"
    work.mkdir()
    built = upgrade.checkout({"kind": "path", "source": str(source), "commit": None, "ref": None}, work)
    assert not (built / "src/dkify/_build.json").exists()


def test_a_wrong_checkout_commit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: OTHER + "\n")
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(upgrade.UpgradeError, match="not"):
        upgrade.checkout({"kind": "repository", "source": "https://example.invalid/x.git",
                          "commit": SHA, "ref": None}, work)


def test_check_reports_a_difference_and_installs_nothing(tmp_path, monkeypatch):
    stamp(monkeypatch, None)
    calls = []

    def run(argv, cwd=None):
        calls.append(argv)
        return SHA + "\n"  # git rev-parse answers; nothing may install

    monkeypatch.setattr(upgrade, "_run", run)
    assert upgrade.run(args(check=True, path=str(tree(tmp_path)))) == 1
    assert not [argv for argv in calls if argv[:2] == ["uv", "tool"]]


def test_check_on_the_same_build_says_so(tmp_path, monkeypatch):
    root = tree(tmp_path)
    stamp(monkeypatch, {"sha": SHA, "ref": "main"})
    monkeypatch.setattr(upgrade, "_run", lambda argv, *a, **k: str(source) + "\n" if "show-toplevel" in argv else SHA + "\n")
    assert upgrade.run(args(check=True, path=str(root))) == 0


def test_an_unstamped_installation_refuses_to_guess(monkeypatch):
    stamp(monkeypatch, None)
    assert upgrade.run(args(check=True)) == 2


def test_an_unknown_ref_exits_two(monkeypatch):
    stamp(monkeypatch, {"sha": SHA, "ref": "main"})
    monkeypatch.setattr(upgrade, "_run", lambda *a, **k: "")
    assert upgrade.run(args()) == 2


def test_a_missing_path_exits_two(monkeypatch):
    stamp(monkeypatch, None)
    assert upgrade.run(args(path="/nonexistent/tree")) == 2


def test_the_removed_transaction_flags_are_gone():
    import argparse as ap

    sub = ap.ArgumentParser().add_subparsers(dest="command")
    upgrade.register(sub)
    help_text = sub.choices["upgrade"].format_help()
    assert "--check" in help_text and "--ref" in help_text and "--path" in help_text
    for gone in ("--plan", "--apply", "--resume", "--rollback", "--yes", "--project", "--all"):
        assert gone not in help_text


def test_the_old_modules_are_not_importable():
    for module in ("dkify.upgrade_bootstrap", "dkify.upgrade_ui"):
        with pytest.raises(ImportError):
            __import__(module)


def test_no_contract_documents_remain():
    data = Path(dkify.__file__).parent / "share" / "data"
    assert not list(data.glob("dk.upgrade.*.json"))


def test_the_version_stays_inside_the_3_26_line():
    assert dkify.__version__.startswith("3.26.")
