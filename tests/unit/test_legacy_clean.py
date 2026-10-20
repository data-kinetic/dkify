"""`dkify clean --legacy` and `setup` delete dkify 3.0's leftovers from DKIFY_HOME, and only those (FR-004)."""

from __future__ import annotations

import json

import pytest

from dkify import cli, scaffold

LEFTOVERS = ("mesh-cache/q/1.json", "mesh-queue/a", "namespace.yaml", "namespace.yaml.bak", "services/x/y.yaml",
             "sessions.jsonl", "dkify-install.json", "upgrade.log", "credentials.json")
KEPT = ("bin/dkify", "share/VERSION", "feedback/dkfp0.json", "plugins/p/plugin.yaml", "constitution.md",
        "config.toml", "projects.txt", "gate-budget/slot-000.lock", "tasks/r.lock", "runs/tasks.jsonl")


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "dkhome"
    monkeypatch.setenv("DKIFY_HOME", str(home))
    for rel in LEFTOVERS + KEPT:
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text("x")
    return home


def tops(rels):
    return {r.split("/")[0] for r in rels}


def test_purge_deletes_the_leftovers_and_nothing_else(home):
    assert sorted(scaffold.purge_legacy(home)) == sorted(tops(LEFTOVERS))
    assert not any((home / t).exists() for t in tops(LEFTOVERS))
    assert all((home / rel).read_text() == "x" for rel in KEPT)
    assert scaffold.purge_legacy(home) == []  # idempotent


def test_dry_run_names_and_keeps_everything(home, capsys):
    assert cli.main(["--json", "clean", "--legacy", "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert result["dry_run"] is True and sorted(result["paths"]) == sorted(tops(LEFTOVERS))
    assert all((home / rel).exists() for rel in LEFTOVERS + KEPT)


def test_clean_deletes(home, capsys):
    assert cli.main(["clean", "--legacy"]) == 0
    assert "removed 9 dkify 3.0 leftover(s)" in capsys.readouterr().out
    assert not (home / "credentials.json").exists() and (home / "constitution.md").exists()


def test_clean_needs_legacy(home):
    with pytest.raises(SystemExit) as exc:
        cli.main(["clean"])
    assert exc.value.code == 2


def test_setup_purges(home):
    assert scaffold.setup() == 0
    assert not (home / "mesh-cache").exists() and not (home / "credentials.json").exists()
    assert (home / "feedback" / "dkfp0.json").exists() and (home / "share" / "VERSION").exists()
