"""Re-installing a pack must not cost the operator their configuration.

Companion to `test_vendor_is_not_destructive.py`, which covers the same class of defect one
level up (the vendored runtime base). `dkify pack add <slug>` on a pack that is already
installed is a perfectly reasonable thing to do — it is how you pick up a new process doc or a
new command — and it must not be a way to lose work.
"""

import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.packs import available_packs, pack_dir

runner = CliRunner()


def _init(tmp_path: Path, *packs: str) -> None:
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    args = ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git"]
    if packs:
        args += ["--packs", ",".join(packs)]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output


def test_pack_add_does_not_clobber_an_edited_config(tmp_path, monkeypatch):
    """THE BUG: `*.example.yaml -> *.yaml` was an unconditional copy2.

    So `dkify pack add gtm` in a project that already had gtm silently overwrote the pack's
    live `config.yaml` — the file holding that project's raise figures, database bindings and
    source paths, hand-written over months.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")

    config = pack_dir(tmp_path, "cf") / "config.yaml"
    assert config.is_file()
    mine = "# my bindings\nname: dk-ops-cf\nfinancing:\n  safes: 11\n"
    config.write_text(mine)

    result = runner.invoke(app, ["pack", "add", "cf"])
    assert result.exit_code == 0, result.output
    assert config.read_text() == mine


def test_pack_scripts_reach_the_project(tmp_path, monkeypatch):
    """THE OTHER BUG: `scripts` was missing from the copied-tree list.

    `templates/packs/cf/scripts/bash/*.sh` had therefore never reached a single project, while
    cf's own `cf-setup` command tells the operator to run one of them.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")

    src_scripts = sorted(
        p.name for p in (Path(__file__).parent.parent / "templates/packs/cf/scripts/bash").glob("*.sh")
    )
    assert src_scripts, "fixture assumption: the cf pack template ships scripts"

    dest = pack_dir(tmp_path, "cf") / "scripts" / "bash"
    assert dest.is_dir(), "the pack's scripts/ tree was not installed"
    assert sorted(p.name for p in dest.glob("*.sh")) == src_scripts


def test_the_installed_pack_carries_its_own_manifest(tmp_path, monkeypatch):
    """`check` and `doctor` must be able to read a pack's requirements without the templates.

    A project may carry a pack this CLI no longer ships; reading `requires` only from the
    template registry reports "nothing to configure" for it, which is not the same answer.
    """
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")

    installed = pack_dir(tmp_path, "cf") / "pack.yaml"
    assert installed.is_file(), "the pack manifest was consumed but never written out"

    data = yaml.safe_load(installed.read_text())
    template = available_packs()["cf"]
    assert data["slug"] == "cf"
    assert [c["name"] for c in data["commands"]] == [c["name"] for c in template["commands"]]
    assert data["requires"]["env"] == template["requires"]["env"]


def test_pack_data_is_never_touched_by_a_reinstall(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")

    data_dir = pack_dir(tmp_path, "cf") / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    store = data_dir / "store.db"
    store.write_bytes(b"not really a database, but it is the operator's")

    runner.invoke(app, ["pack", "add", "cf"])
    assert store.read_bytes() == b"not really a database, but it is the operator's"


def test_pack_refresh_updates_a_changed_process_doc(tmp_path, monkeypatch):
    """The pack equivalent of the headline upgrade defect.

    Re-running `pack add` was the only way to pick up an improved process doc, and that
    overwrote the pack's live config and any memory the project had written.
    """
    import shutil

    templates = tmp_path / "templates-copy"
    shutil.copytree(
        Path(__file__).parent.parent / "templates",
        templates,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")
    runner.invoke(app, ["upgrade", "--adopt"])

    proc = templates / "packs" / "cf" / "processes" / "close.md"
    proc.write_text(proc.read_text() + "\n\nMARKER-improved-process\n")

    result = runner.invoke(app, ["pack", "refresh", "cf"])
    assert result.exit_code == 0, result.output
    assert "MARKER-improved-process" in (pack_dir(tmp_path, "cf") / "processes" / "close.md").read_text()


def test_pack_refresh_keeps_an_edited_process_doc(tmp_path, monkeypatch):
    import shutil

    templates = tmp_path / "templates-copy"
    shutil.copytree(
        Path(__file__).parent.parent / "templates",
        templates,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")
    runner.invoke(app, ["upgrade", "--adopt"])

    mine = pack_dir(tmp_path, "cf") / "processes" / "close.md"
    mine.write_text("my own close procedure\n")

    proc = templates / "packs" / "cf" / "processes" / "close.md"
    proc.write_text(proc.read_text() + "\n\nMARKER-improved\n")

    result = runner.invoke(app, ["pack", "refresh", "cf"])
    assert mine.read_text() == "my own close procedure\n"
    assert "conflict" in result.output.lower()


def test_pack_refresh_never_touches_data_or_secrets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, "cf")
    runner.invoke(app, ["upgrade", "--adopt"])

    d = pack_dir(tmp_path, "cf")
    (d / "data").mkdir(parents=True, exist_ok=True)
    (d / "secrets").mkdir(parents=True, exist_ok=True)
    (d / "data" / "store.db").write_bytes(b"the operator's store")
    (d / "secrets" / "tokens.json").write_text('{"access_token": "secret"}')

    runner.invoke(app, ["pack", "refresh", "cf"])
    assert (d / "data" / "store.db").read_bytes() == b"the operator's store"
    assert (d / "secrets" / "tokens.json").read_text() == '{"access_token": "secret"}'


def test_pack_refresh_rejects_a_pack_that_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path)
    result = runner.invoke(app, ["pack", "refresh", "cf"])
    assert result.exit_code == 1
    assert "Not installed" in result.output
