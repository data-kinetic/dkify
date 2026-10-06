"""dkify#580 (dkify-ops seam S-A): a `server` config layer that dkify-ops writes under
.dk/runs/ops/, between machine and project, whose locked keys win over project and local."""

from __future__ import annotations

import json

from _entries import env, git, project  # noqa: F401
from dkify import config, doctor


def ops(project, toml: str, locks: list[str] | None = None) -> None:
    d = project / config.OPS_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.toml").write_text(toml)
    if locks is not None:
        (d / "locks.json").write_text(json.dumps({"keys": locks}))


def test_no_ops_files_change_nothing(project):
    before = config.load(project)
    assert config.locked_keys(project) == [] and config.rejected_overrides(project) == []
    (project / config.OPS_DIR).mkdir(parents=True)
    assert config.load(project) == before


def test_an_unlocked_server_key_sits_between_machine_and_project(project):
    ops(project, '[nudge]\nmode = "suggest"\n')
    cfg, origin = config.load(project)
    assert config.get(cfg, "nudge.mode") == "suggest" and origin["nudge.mode"] == "server"
    (project / ".dk" / "config.local.toml").write_text('[nudge]\nmode = "off"\n')
    cfg, origin = config.load(project)
    assert config.get(cfg, "nudge.mode") == "off" and origin["nudge.mode"] == "local"  # local still wins


def test_a_locked_key_wins_and_doctor_names_the_ignored_override(project, capsys):
    ops(project, '[jev]\nmode = "enforce"\n', locks=["jev.mode"])
    (project / ".dk" / "config.local.toml").write_text('[jev]\nmode = "off"\n')
    cfg, origin = config.load(project)
    assert config.get(cfg, "jev.mode") == "enforce" and origin["jev.mode"] == "server (locked)"
    assert config.rejected_overrides(project) == [("jev.mode", "local", "off", "enforce")]
    capsys.readouterr()
    doctor.run(project)
    out = capsys.readouterr().out
    assert "jev.mode is locked by DK-OS to 'enforce'; your local setting 'off' is ignored" in out


def test_a_lock_without_a_server_value_and_a_bad_locks_file_are_ignored(project):
    ops(project, "", locks=["jev.mode"])
    assert config.load(project)[1].get("jev.mode") != "server (locked)"
    (project / config.OPS_DIR / "locks.json").write_text("{not json")
    assert config.locked_keys(project) == []
