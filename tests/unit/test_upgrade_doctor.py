"""Typed doctor collection preserves diagnostics and distinguishes omitted proof."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from obs_fixtures import project  # noqa: F401
from dkify import doctor, emit, scaffold


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_collection_is_silent_and_does_not_log_sync_events(project, capsys):
    emit.configure(json_mode=False, project=project)
    before = snapshot(project)
    findings = doctor.collect(project)
    assert capsys.readouterr() == ("", "")
    assert snapshot(project) == before
    assert emit.JSON is False and emit._project == project
    assert any(f.code == "doctor.sync-drift" for f in findings)
    assert all(isinstance(f, doctor.Finding) for f in findings)
    assert all(f.root == str(project) if f.scope == "project" else f.root is None for f in findings)


def test_preview_never_calls_hydrating_sync_and_keeps_missing_proof(project, monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("pure preview called hydration-capable sync")

    monkeypatch.setattr(scaffold, "sync", forbidden)
    before = snapshot(project.parent)
    findings = doctor.collect(project, include_sync=False)
    assert capsys.readouterr() == ("", "")
    assert snapshot(project.parent) == before
    [unchecked] = [f for f in findings if f.code == "doctor.sync-unchecked"]
    assert unchecked.severity == "warning" and unchecked.validation_required == ("sync",)
    assert unchecked.repair_class == "manual"
    assert not any(f.code == "doctor.sync-drift" for f in findings)


def test_collection_restores_emission_state_on_failure(project, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("broken collector")

    emit.configure(json_mode=True, project=project)
    monkeypatch.setattr(scaffold, "sync", fail)
    with pytest.raises(RuntimeError, match="broken collector"):
        doctor.collect(project)
    assert emit.JSON is True and emit._project == project
    assert capsys.readouterr() == ("", "")


def test_run_keeps_legacy_event_fields_counts_and_informational_notes(project, capsys):
    (project / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    expected = doctor.collect(project)
    emit.configure(json_mode=True, project=project)
    status = doctor.run(project)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    actual = [event for event in events if event["event"] == "doctor.finding"]
    warnings = [finding for finding in expected if finding.severity != "info"]
    assert [(f["level"], f["what"], f["fix"]) for f in actual] == warnings
    assert [f["code"] for f in actual] == [f.code for f in warnings]
    assert events[-1] == {"event": "result", "findings": len(warnings),
                          "errors": sum(f.severity == "error" for f in warnings)}
    assert status == bool(warnings)
    notes = [f for f in events if f["event"] == "doctor.note"]
    assert {f["code"] for f in notes} == {"doctor.nudge-budget", "doctor.worktree-setup-missing"}
    assert "no worktree used here yet" in notes[-1]["message"]
    assert "info   nudge:" in notes[0]["message"]


def test_only_information_stays_all_clear(monkeypatch, capsys):
    def info(*args, **kwargs):
        emit.event("doctor.note", "info   nudge budget", log=False)
        return []

    monkeypatch.setattr(doctor, "_collect", info)
    emit.configure(json_mode=False, project=None)
    assert doctor.run(None) == 0
    assert capsys.readouterr().out == "info   nudge budget\ndoctor: all clear\n"


def test_explicit_codes_keep_config_failure_and_unknown_agent_evidence(project, monkeypatch):
    config_path = project / ".dk/config.toml"
    config_path.write_text('agents = ["codex"]\nunrecognized = true\n')
    codex = project / ".codex"
    codex.mkdir()
    (codex / "hooks.json").write_text('{}')
    monkeypatch.setenv("CODEX_HOME", str(project.parent / "codex-home"))
    which = doctor.shutil.which
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None if name == "codex" else which(name))
    findings = doctor.collect(project, include_sync=False)
    by_code = {f.code: f for f in findings}
    assert by_code["doctor.agent-missing"].severity == "warning"
    assert "unrecognized" in by_code["doctor.config-unknown"][1]
    assert by_code["doctor.config-unknown"].key is None  # legacy config helper supplies prose, not a typed key
    trust = by_code["doctor.hook-trust-required"]
    assert trust.repair_class == "manual" and "trust" in trust[1]
    assert trust.as_dict()["evidence"] == []  # no approval proof was observed
    config_path.write_text('agents = [')
    broken = next(f for f in doctor.collect(project, include_sync=False) if f.code == "doctor.config-invalid")
    assert broken.severity == "error" and "config cannot be read" in broken[1]


def test_helpers_remain_triples_and_codes_do_not_depend_on_prose(project, monkeypatch):
    [ci] = doctor.ci_findings(project)
    level, what, fix = ci
    assert ci == (level, what, fix) and ci.code == "doctor.ci-missing"
    (project / ".github/workflows").mkdir(parents=True)
    (project / ".github/workflows/dk.yml").write_text("run: dkify check\n")
    monkeypatch.setattr(doctor, "build_sha", lambda: "a" * 40)
    for pin in ("b" * 40, "c" * 40):
        (project / ".github/dkify.pin").write_text("data-kinetic/dkify " + pin)
        [finding] = doctor.ci_findings(project)
        assert finding.code == "doctor.ci-pin-mismatch"
        assert pin[:12] in finding[1]
        assert finding.as_dict()["repair_class"] == "requires-choice"


def test_unmapped_helper_output_is_not_silently_dropped(monkeypatch):
    def surprise(*args, **kwargs):
        emit.event("doctor.new-check", "unexpected output", log=False)
        return []

    monkeypatch.setattr(doctor, "_collect", surprise)
    with pytest.raises(ValueError, match="unmapped doctor collection event"):
        doctor.collect(None)


def test_agy_is_a_known_agent_binary_and_a_missing_one_is_named(project, monkeypatch):  # #946, #947
    (project / ".dk/config.toml").write_text('agents = ["agy"]\n')
    which = doctor.shutil.which
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None if name == "agy" else which(name))
    missing = [f for f in doctor.collect(project, include_sync=False) if f.code == "doctor.agent-missing"]
    assert [f[1] for f in missing] == ["agent `agy` is configured but `agy` is not on PATH"]
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/agy" if name == "agy" else which(name))
    assert not any(f.code == "doctor.agent-missing" for f in doctor.collect(project, include_sync=False))
