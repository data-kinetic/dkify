"""Write and read run records in the local sqlite store."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dkify.command_names import recorded_command_id
from dkify.command_registry import reader_registry
from dkify.ledger.schema import GateResult, Run
from dkify.ledger.store import redact, redact_leaves, redact_text
from dkify.store.db import dumps, open_store, utc_now_iso


_ERROR_OUTCOMES = frozenset({
    "gate_failed",
    "timeout",
    "model_error",
    "sandbox_violation",
    "conflict",
    "stuck_loop",
    "no_result",
    "cancelled",
    "rejected",
    "interrupted",
    "reviewer_rejected",
    "budget_halt",
    "turn_halt",
    "config_error",  # Minor 8 (DK-OS PR 3): see dkify.ledger.schema.Outcome.
    "auth_error",
})

# Queryable state belongs in real SQLite columns. The JSON payload holds only detail,
# so stale 2.3 snapshots cannot overrule the values used by resume and status.
_COLUMN_FIELDS = (
    "run_id", "parent_run_id", "command", "kind", "agent", "model_alias",
    "model_id", "feature", "task_id", "outcome", "error", "commit_sha",
    "started_at", "ended_at",
)


def _detail_payload(payload: dict) -> dict:
    detail = dict(payload)
    for key in _COLUMN_FIELDS:
        detail.pop(key, None)
    detail.pop("model", None)  # legacy distributor alias/id container
    return detail


def _command(value: str, registry=None) -> str:
    """The ledger's spelling of a command ID, written and read alike (spec 015 FR-028).

    Core spellings normalize as they always have; any other ID (an app or pack ID, a legacy
    dotted pack ID, a deleted harness's ID) is kept exactly as given and never raises. The
    core catalog is all this needs: no pack or harness may claim the `dk` namespace, and
    everything outside it is kept verbatim whoever owns it. Resolving an alias is a
    query's job (`Ledger.latest`), never a rewrite of what was stored.
    """
    return recorded_command_id(value, registry or reader_registry())


def _normalized(row: Any, registry=None) -> dict | None:
    try:
        detail = json.loads(row["payload"])
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(detail, dict):
        return None
    result = detail.get("result")
    if isinstance(result, dict) and "outcome" in result:
        result = dict(result)
        result.setdefault("reported_outcome", result.pop("outcome"))
        detail["result"] = result
    for key in _COLUMN_FIELDS:
        detail[key] = row[key]
    detail["command"] = _command(str(detail["command"] or ""), registry)
    detail.setdefault("schema", "dk.run.v1")
    return detail


def upsert_run(project_root: Path, run: Run, *, source: str = "ledger") -> None:
    """Persist a Run as sqlite source of truth. Also records gates and error events."""
    # Shapes over the document, env values over its string leaves only.
    payload = _detail_payload(redact_leaves(json.loads(redact(json.dumps(run.to_dict(), default=str)))))
    error = redact_text(run.error) if run.error else None
    with open_store(project_root) as con:
        con.execute(
            """
            INSERT INTO runs (
                run_id, parent_run_id, command, kind, agent, model_alias, model_id,
                feature, task_id, outcome, error, commit_sha, started_at, ended_at,
                source, payload, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                parent_run_id = excluded.parent_run_id,
                command = excluded.command,
                kind = excluded.kind,
                agent = excluded.agent,
                model_alias = excluded.model_alias,
                model_id = excluded.model_id,
                feature = excluded.feature,
                task_id = excluded.task_id,
                outcome = excluded.outcome,
                error = excluded.error,
                commit_sha = excluded.commit_sha,
                started_at = excluded.started_at,
                ended_at = excluded.ended_at,
                source = excluded.source,
                payload = excluded.payload,
                ingested_at = excluded.ingested_at
            """,
            (
                run.run_id,
                run.parent_run_id,
                _command(run.command),
                run.kind,
                run.agent,
                run.model_alias,
                run.model_id,
                run.feature,
                run.task_id,
                run.outcome,
                error,
                run.commit_sha,
                run.started_at.isoformat() if run.started_at else None,
                run.ended_at.isoformat() if run.ended_at else None,
                source,
                dumps(payload),
                utc_now_iso(),
            ),
        )
        con.execute("DELETE FROM gates WHERE run_id = ?", (run.run_id,))
        for gate in run.gates:
            _insert_gate(con, run.run_id, gate)
        if run.ended_at is not None and (
            run.outcome in _ERROR_OUTCOMES or error or any(not g.passed for g in run.gates)
        ):
            con.execute(
                """
                INSERT INTO events (run_id, kind, feature, task_id, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    run.outcome if run.outcome in _ERROR_OUTCOMES else "exception",
                    run.feature,
                    run.task_id,
                    error or run.outcome,
                    utc_now_iso(),
                ),
            )


def _insert_gate(con: Any, run_id: str, gate: GateResult) -> None:
    con.execute(
        """
        INSERT INTO gates (run_id, name, command, exit_code, elapsed_ms, passed)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            gate.name,
            gate.command,
            gate.exit_code,
            gate.elapsed_ms,
            1 if gate.passed else 0,
        ),
    )


def load_run(project_root: Path, run_id: str) -> dict | None:
    with open_store(project_root) as con:
        row = con.execute(
            """SELECT run_id, parent_run_id, command, kind, agent, model_alias, model_id,
                      feature, task_id, outcome, error, commit_sha, started_at, ended_at,
                      payload FROM runs WHERE run_id = ?""",
            (run_id,),
        ).fetchone()
    if row is None:
        return None
    return _normalized(row)


def index_rows(project_root: Path) -> list[dict]:
    with open_store(project_root) as con:
        rows = con.execute(
            """
            SELECT run_id, parent_run_id, kind, command, agent, outcome,
                   task_id, feature,
                   -- #44: dry_run is not a runs column; read it out of the payload JSON
                   -- (which carries the full run dict). 1/0, missing on pre-#44 rows.
                   COALESCE(json_extract(payload, '$.dry_run') = 1, 0) AS dry_run,
                   COALESCE(ended_at, started_at) AS ts
            FROM runs
            ORDER BY COALESCE(ended_at, started_at, ingested_at)
            """
        ).fetchall()
    result = [dict(r) for r in rows]
    registry = reader_registry()
    for row in result:
        row["command"] = _command(str(row["command"] or ""), registry)
    return result


def upsert_payload(project_root: Path, payload: dict, *, source: str) -> None:
    """Ingest a distributor-shaped or ledger-shaped JSON dict."""
    run_id = str(payload.get("run_id") or "")
    if not run_id:
        return
    model = payload.get("model") or {}
    if isinstance(model, dict) and model:
        alias = model.get("alias")
        model_id = model.get("id")
    else:
        # A ledger-shaped dict (no distributor `model` block) carries its own columns;
        # reading them as absent dropped the alias of every mirrored worktree record.
        alias = payload.get("model_alias")
        model_id = payload.get("model_id")
    error = payload.get("error")
    if error:
        error = redact_text(str(error))
    gates = payload.get("gates") or []
    with open_store(project_root) as con:
        con.execute(
            """
            INSERT INTO runs (
                run_id, parent_run_id, command, kind, agent, model_alias, model_id,
                feature, task_id, outcome, error, commit_sha, started_at, ended_at,
                source, payload, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                outcome = excluded.outcome,
                error = excluded.error,
                commit_sha = excluded.commit_sha,
                ended_at = excluded.ended_at,
                payload = excluded.payload,
                ingested_at = excluded.ingested_at
            """,
            (
                run_id,
                payload.get("parent_run_id"),
                # A payload with no command is a distributor record; `dk-dkd` is the
                # spelling this column has always held for it.
                _command(str(payload.get("command") or "dk-dkd")),
                payload.get("kind") or "task",
                payload.get("agent"),
                alias,
                model_id,
                payload.get("feature"),
                payload.get("task_id"),
                str(payload.get("outcome") or "no_result"),
                error,
                payload.get("commit_sha"),
                payload.get("started_at"),
                payload.get("ended_at"),
                source,
                dumps(_detail_payload(payload)),
                utc_now_iso(),
            ),
        )
        con.execute("DELETE FROM gates WHERE run_id = ?", (run_id,))
        for g in gates:
            if not isinstance(g, dict):
                continue
            exit_code = int(g.get("exit_code") or 0)
            con.execute(
                """
                INSERT INTO gates (run_id, name, command, exit_code, elapsed_ms, passed)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    str(g.get("name") or ""),
                    g.get("command"),
                    exit_code,
                    int(g.get("elapsed_ms") or 0),
                    1 if exit_code == 0 else 0,
                ),
            )
        outcome = str(payload.get("outcome") or "")
        if payload.get("ended_at") and (outcome in _ERROR_OUTCOMES or error):
            con.execute(
                """
                INSERT INTO events (run_id, kind, feature, task_id, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    outcome or "exception",
                    payload.get("feature"),
                    payload.get("task_id"),
                    error or outcome,
                    utc_now_iso(),
                ),
            )


def ingest_file_runs(project_root: Path) -> int:
    """REPAIR TOOL. Rebuild SQLite rows from `.dk/runs/` and `.dk/telemetry/runs/`.

    NOT THE WRITE PATH (D026). SQLite is the record for `dk.run.v1`; `run.json` and
    `index.jsonl` are projections of it, and `Ledger.repair_projections` regenerates
    them in that direction. This function runs the other way, which is only ever
    correct when the SQLite side has been lost or truncated and the files are what
    survived.

    Before D026 both directions existed with nothing saying which was primary — the
    "two authorities and no declaration" state 009 was written to end. Calling this on
    a healthy project re-imports projections over their own source, so it belongs in
    recovery, behind `dkify store recover`, and not in any routine path.
    """
    count = 0
    ledger_root = Path(project_root) / ".dk" / "runs"
    if ledger_root.is_dir():
        for run_json in ledger_root.glob("*/run.json"):
            try:
                payload = json.loads(run_json.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.get("run_id"):
                upsert_payload(project_root, payload, source="ledger")
                count += 1
    dist_root = Path(project_root) / ".dk" / "telemetry" / "runs"
    if dist_root.is_dir():
        for path in dist_root.glob("*.json"):
            if path.name.endswith(".transcript.json"):
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.get("run_id"):
                upsert_payload(project_root, payload, source="distributor")
                count += 1
    return count


def remaining_rows(project_root: Path) -> list[dict]:
    with open_store(project_root) as con:
        rows = con.execute(
            """
            SELECT feature, task_id, stage, tick, last_outcome, last_run_id, last_error, updated_at
            FROM work_items
            WHERE tick = 0
            ORDER BY feature, task_id
            """
        ).fetchall()
    return [dict(r) for r in rows]


def error_rows(project_root: Path, *, limit: int = 50) -> list[dict]:
    with open_store(project_root) as con:
        rows = con.execute(
            """
            SELECT id, run_id, kind, feature, task_id, detail, created_at
            FROM events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def scorecard_rows(project_root: Path) -> list[dict]:
    with open_store(project_root) as con:
        rows = con.execute(
            """
            SELECT alias, provider_id,
                   COUNT(*) AS n,
                   SUM(CASE WHEN outcome IN ('pass', 'done') THEN 1 ELSE 0 END) AS passes,
                   AVG(latency_s) AS mean_latency_s,
                   AVG(cost_usd) AS mean_cost_usd,
                   MAX(reviewed_at) AS last_reviewed_at
            FROM model_scores
            GROUP BY alias, provider_id
            ORDER BY passes * 1.0 / COUNT(*) DESC, n DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]
