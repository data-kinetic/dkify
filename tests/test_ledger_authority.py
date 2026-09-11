"""[NOLOG] SQLite acknowledgements cannot be replaced by compatible JSON exports."""
import json

import pytest

from dkify.ledger import Ledger, Run
from dkify.ledger.store import LedgerError, RecoveryRequired
from dkify.store import runs


def test_failed_sqlite_write_has_no_export_or_delivery(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path)
    monkeypatch.setattr(runs, "upsert_run", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(ledger, "_export_telemetry", lambda *a: pytest.fail("exported unsaved run"))
    with pytest.raises(LedgerError, match="not acknowledged"):
        ledger.save(Run("x", "dk.implement"))
    assert not ledger.run_path("x").exists()


def test_read_failure_never_uses_existing_archive(tmp_path, monkeypatch):
    ledger = Ledger(tmp_path)
    ledger.save(Run("x", "dk.implement", outcome="done"))
    monkeypatch.setattr(runs, "load_run", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(LedgerError, match="refusing an archive fallback"):
        ledger.load("x")


def test_recovery_reports_conflicts_and_only_imports_missing(tmp_path):
    ledger = Ledger(tmp_path)
    ledger.save(Run("x", "dk.implement", outcome="blocked"))
    ledger.run_path("x").write_text(json.dumps(Run("x", "dk.implement", outcome="done").to_dict()))
    path = ledger.run_path("y")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(Run("y", "dk.implement").to_dict()))
    with pytest.raises(RecoveryRequired):
        ledger.load("y")
    assert ledger.recover_archive()["missing"] == ["y"]
    report = ledger.recover_archive(apply=True)
    assert report["conflicting"] == ["x"]
    assert report["imported"] == ["y"]
    assert ledger.load("x")["outcome"] == "blocked"
    assert ledger.recover_archive(apply=True)["imported"] == []


def test_save_can_defer_delivery_after_durable_acknowledgement(tmp_path, monkeypatch):
    from dkify.ledger import utc_now
    ledger = Ledger(tmp_path)
    monkeypatch.setattr(ledger, "_export_telemetry", lambda *a: pytest.fail("unexpected detached export"))
    ledger.save(Run("deferred-delivery", "dk.verify", outcome="done", ended_at=utc_now()), export=False)
    assert ledger.load("deferred-delivery")["outcome"] == "done"
    assert ledger.run_path("deferred-delivery").exists()


def test_store_reads_never_reimport_conflicting_archive_and_recovery_is_explicit(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from dkify.cli import app
    monkeypatch.chdir(tmp_path)
    ledger = Ledger(tmp_path)
    ledger.save(Run("x", "dk.implement", outcome="blocked"))
    ledger.run_path("x").write_text(json.dumps(Run("x", "dk.implement", outcome="done").to_dict()))
    archive = ledger.run_path("y")
    archive.parent.mkdir(parents=True)
    archive.write_text(json.dumps(Run("y", "dk.implement").to_dict()))
    runner = CliRunner()
    assert runner.invoke(app, ["store", "status"]).exit_code == 0
    assert ledger.load("x")["outcome"] == "blocked"
    report = runner.invoke(app, ["store", "recover", "--json"])
    assert report.exit_code == 1
    assert json.loads(report.output)["missing"] == ["y"]
    applied = runner.invoke(app, ["store", "recover", "--apply", "--json"])
    assert applied.exit_code == 1  # conflict remains an explicit operator decision
    assert json.loads(applied.output)["imported"] == ["y"]
    assert ledger.load("x")["outcome"] == "blocked"
