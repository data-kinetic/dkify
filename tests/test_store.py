"""Local sqlite store: schema, ledger, remaining work, mesh, HTTP, model review."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from http.client import HTTPConnection
from threading import Thread

from dkify.ledger import Ledger, Run, utc_now
from dkify.mesh.backends import resolve_backend
from dkify.mesh.backends.sqlite import SqliteBackend
from dkify.mesh.records import MeshHandoff, MeshProject, MeshStatus
from dkify.store.db import SCHEMA_VERSION, current_version, init_store, open_store
from dkify.store.http import serve_forever
from dkify.store.models_review import review_models
from dkify.store.runs import error_rows, ingest_file_runs, load_run, remaining_rows, scorecard_rows
from dkify.store.work import ingest_work


def test_migrate_on_empty_dir(tmp_path):
    path = init_store(tmp_path)
    assert path.exists()
    with open_store(tmp_path) as con:
        assert current_version(con) == SCHEMA_VERSION
        con.execute("SELECT 1 FROM runs")
        con.execute("SELECT 1 FROM mesh_projects")
        con.execute("SELECT 1 FROM model_scores")
    schema_copy = tmp_path / ".dk" / "store" / "schema.sql"
    assert schema_copy.is_file()
    assert "CREATE TABLE" in schema_copy.read_text()


def test_ledger_save_is_sqlite_source_of_truth(tmp_path):
    run = Run(
        run_id="r1",
        command="dk.implement",
        kind="task",
        feature="feat",
        task_id="T001",
        outcome="done",
        started_at=utc_now(),
        ended_at=utc_now(),
    )
    Ledger(tmp_path).save(run)
    loaded = load_run(tmp_path, "r1")
    assert loaded is not None
    assert loaded["task_id"] == "T001"
    assert (tmp_path / ".dk" / "runs" / "r1" / "run.json").is_file()


def test_errors_and_remaining_from_tasks_and_runs(tmp_path):
    specs = tmp_path / ".dk" / "specs" / "feat"
    specs.mkdir(parents=True)
    (specs / "tasks.md").write_text(
        "- [ ] T001 implement foo\n- [x] T002 docs\n", encoding="utf-8"
    )
    failed = Run(
        run_id="r-fail",
        command="dk.implement",
        kind="task",
        feature="feat",
        task_id="T001",
        outcome="gate_failed",
        error="boom",
        started_at=datetime.now(tz=UTC),
        ended_at=datetime.now(tz=UTC),
    )
    Ledger(tmp_path).save(failed)
    ingest_work(tmp_path)
    remaining = remaining_rows(tmp_path)
    assert [r["task_id"] for r in remaining] == ["T001"]
    errors = error_rows(tmp_path)
    assert any(e["kind"] == "gate_failed" for e in errors)


def test_sqlite_mesh_backend_parity(tmp_path):
    backend = SqliteBackend(tmp_path)
    backend.ensure()
    backend.enroll(MeshProject(name="p"))
    first = backend.put_status(MeshStatus(project="p", notes="hello", updated_by="u"))
    assert first.revision == 1
    again = backend.put_status(
        MeshStatus(project="p", notes="there", updated_by="u"), if_match=first.revision
    )
    assert again.revision == 2
    opened = backend.open_handoff(MeshHandoff(id="", frm="p", to="q", topic="schema"))
    backend.respond(opened.id, "p", "looking")
    closed = backend.close_handoff(opened.id, "p", "shipped")
    assert closed.state == "closed"
    digest = backend.digest(project="p")
    assert digest.projects == 1
    resolved = resolve_backend(
        {"mesh": {"mode": "on-sqlite"}},
        mesh_root=tmp_path,
        project="p",
        project_root=tmp_path,
    )
    assert resolved.kind == "sqlite"


def test_http_remaining_and_errors(tmp_path):
    specs = tmp_path / ".dk" / "specs" / "feat"
    specs.mkdir(parents=True)
    (specs / "tasks.md").write_text("- [ ] T009 leftover\n", encoding="utf-8")
    ingest_work(tmp_path)
    server = serve_forever(tmp_path, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        conn = HTTPConnection(host, port, timeout=5)
        conn.request("GET", "/v1/remaining")
        body = json.loads(conn.getresponse().read())
        conn.close()
        assert body["remaining"][0]["task_id"] == "T009"
    finally:
        server.shutdown()


def test_http_redacts_secrets_in_errors(tmp_path):
    secret = "sk-" + ("a" * 24)
    failed = Run(
        run_id="r-secret",
        command="dk.implement",
        kind="task",
        feature="feat",
        task_id="T001",
        outcome="gate_failed",
        error=f"token {secret} leaked",
        started_at=datetime.now(tz=UTC),
        ended_at=datetime.now(tz=UTC),
    )
    Ledger(tmp_path).save(failed)
    server = serve_forever(tmp_path, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        conn = HTTPConnection(host, port, timeout=5)
        conn.request("GET", "/v1/errors")
        body = json.loads(conn.getresponse().read())
        conn.close()
    finally:
        server.shutdown()
    blob = json.dumps(body)
    assert secret not in blob
    assert "REDACTED" in blob


def test_ingest_distributor_json_and_scorecard(tmp_path):
    runs = tmp_path / ".dk" / "telemetry" / "runs"
    runs.mkdir(parents=True)
    (runs / "d1.json").write_text(
        json.dumps({
            "run_id": "dkd-1",
            "task_id": "T001",
            "feature": "feat",
            "outcome": "gate_failed",
            "error": "boom",
            "ended_at": datetime.now(tz=UTC).isoformat(),
            "started_at": datetime.now(tz=UTC).isoformat(),
        }),
        encoding="utf-8",
    )
    assert ingest_file_runs(tmp_path) == 1
    loaded = load_run(tmp_path, "dkd-1")
    assert loaded is not None
    assert loaded["task_id"] == "T001"
    with open_store(tmp_path) as con:
        con.execute(
            """
            INSERT INTO model_scores (
                case_id, alias, provider_id, outcome, latency_s, cost_usd, reviewed_at
            ) VALUES ('c1', 'deepseek-flash', 'nvidia', 'pass', 1.5, 0.01, ?)
            """,
            (datetime.now(tz=UTC).isoformat(),),
        )
    rows = scorecard_rows(tmp_path)
    assert rows[0]["alias"] == "deepseek-flash"
    assert rows[0]["n"] == 1


def test_upgrade_creates_missing_store(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from dkify.cli import app

    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", "--no-interactive"],
    )
    assert result.exit_code == 0, result.output
    db = tmp_path / ".dk" / "dkify.sqlite"
    assert db.is_file()
    db.unlink()
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert db.is_file()


def test_scaffold_schema_matches_package():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    pkg = (root / "src" / "dkify" / "store" / "schema.sql").read_text()
    tmpl = (root / "templates" / "scaffold" / "store" / "schema.sql").read_text()
    assert pkg == tmpl


def test_models_review_dry_run_without_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    init_store(tmp_path)
    result = review_models(tmp_path, dry_run=True)
    assert result["dry_run"] is True
    assert result["catalog_size"] == 0


def test_tailscale_missing_cli_is_an_error(monkeypatch):
    from dkify.store.tailscale import TailscaleError, serve_background

    monkeypatch.setattr("dkify.store.tailscale.shutil.which", lambda _: None)
    try:
        serve_background(7420)
        raise AssertionError("expected TailscaleError")
    except TailscaleError as exc:
        assert "not found" in str(exc)
