"""Writing and reading the ledger.

Summary publication shares dkd's atomic file-and-directory fsync policy. Transcript
appends flush as they arrive, and both paths apply the shared [NOLOG] redaction.

"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dkify.dkd_loader import packaged_dkd_module

from dkify.ledger.schema import Run, utc_now

RUNS_REL = ".dk/runs"
INDEX_NAME = "index.jsonl"


_redaction = packaged_dkd_module("redaction")
redact = _redaction.redact
redact_text = _redaction.redact_text
redact_leaves = _redaction.redact_leaves


def _default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"unserializable: {type(obj).__name__}")


_atomic_write = packaged_dkd_module("fsutil").atomic_write


class LedgerError(RuntimeError):
    """Authoritative storage failed; execution must not claim durable success."""


class RecoveryRequired(LedgerError):
    """An archive exists without its authoritative row; recovery must be explicit."""


class Ledger:
    """`.dk/runs/` — the runs, their transcripts, and the index that links them."""

    def __init__(self, project_root: Path):
        self.project_root = Path(project_root)
        self.root = self.project_root / RUNS_REL

    # ---------- paths ----------

    def run_dir(self, run_id: str) -> Path:
        return self.root / run_id

    def run_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "run.json"

    def result_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "result.json"

    def transcript_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "transcript.jsonl"

    @property
    def index_path(self) -> Path:
        return self.root / INDEX_NAME

    # ---------- writing ----------

    def save(self, run: Run, *, export: bool = True) -> Path:
        self._save_sqlite(run)
        path = self.run_path(run.run_id)
        self._project_saved_run(run.run_id)
        if export and run.ended_at is not None:
            try:
                from dkify.operational_sync import enqueue
                enqueue(self.project_root, run)
            except Exception as exc:
                # The class only: a sqlite message can carry a path or a value. [NOLOG]
                sys.stderr.write(
                    f"fleet: operational export is pending ({type(exc).__name__}); local run retained "
                    "— run `dkify runs sync` to send it\n"
                )
            self._export_telemetry(run)
        return path

    def import_payload(self, payload: dict, *, source: str) -> None:
        """Import a worktree receipt without replaying delivery or telemetry. [NOLOG]"""
        from dkify.store.runs import upsert_payload

        upsert_payload(self.project_root, payload, source=source)
        if payload.get("run_id"):
            self._project_saved_run(str(payload["run_id"]))

    def _project_saved_run(self, run_id: str) -> None:
        """Publish optional JSON projections from the committed, normalized SQLite row."""
        try:
            from dkify.store.runs import load_run
            normalized = load_run(self.project_root, run_id)
            if normalized is None:
                raise OSError("authoritative row disappeared before projection")
            _atomic_write(self.run_path(run_id), redact(json.dumps(normalized, indent=2, default=_default)))
            self._index(normalized)
        except OSError:
            # SQLite committed. A failed compatible export cannot undo that receipt.
            sys.stderr.write("ledger: SQLite saved; JSON projection failed; run store repair to regenerate projections\n")

    def _save_sqlite(self, run: Run) -> None:
        """Commit authoritative state before exports or delivery are attempted. [NOLOG]"""
        from dkify.store.runs import upsert_run

        try:
            upsert_run(self.project_root, run)
        except Exception as exc:
            raise LedgerError("SQLite run write failed; result was not acknowledged as durable") from exc

    def _index(self, run: Run | dict) -> None:
        """One line per run, append-only.

        The index exists so that "what happened here recently" and "which workers belonged
        to this wave" are a single file read rather than a directory walk that opens every
        run.json. Rewritten in place for a run that already has a line, because a run is
        indexed at start and again at close and two lines for one run would make every
        count double.
        """
        record = run if isinstance(run, dict) else run.to_dict()
        row = {
            "run_id": record.get("run_id"),
            "parent_run_id": record.get("parent_run_id"),
            "kind": record.get("kind"),
            "command": record.get("command"),
            "agent": record.get("agent"),
            "outcome": record.get("outcome"),
            "ts": record.get("ended_at") or record.get("started_at") or utc_now().isoformat(),
            # #44: the record must say a dry run was a dry run — an all-skipped run that
            # reads `done` is indistinguishable from a real completion otherwise.
            "dry_run": bool(record.get("dry_run")),
            # Landed-query keys (G4/G5): the ledger is the record of whether a task is
            # done/deferred/blocked, so the line-scan needs these without opening run.json.
            # Old rows without them simply never match — a non-match, never an error.
            "task_id": record.get("task_id"),
            "feature": record.get("feature"),
        }
        self.root.mkdir(parents=True, exist_ok=True)
        existing = []
        if self.index_path.exists():
            for line in self.index_path.read_text().splitlines():
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("run_id") != record.get("run_id"):
                    existing.append(rec)
        existing.append(row)
        _atomic_write(self.index_path, "\n".join(json.dumps(r) for r in existing) + "\n")

    def _export_telemetry(self, run: Run) -> None:
        """Finalized run → the detached telemetry exporter (T020, FR-010).

        Lazy import: `dkify.telemetry` imports this package (Run), so a
        top-level import here would be a cycle — and the ledger must stay
        importable with no telemetry installed, because telemetry is a
        consumer of the ledger, never a dependency of it. Whatever the
        exporter does (or fails to do), the run record is already on disk and
        the command's outcome is unchanged: the hook reports on stderr and
        never raises into the run path (egress is off the critical path in
        failure as in success).
        """
        try:
            from dkify.telemetry.exporter import export_run
        except ImportError:
            return
        try:
            export_run(run, self.project_root)
        except Exception as exc:  # noqa: BLE001 — telemetry must never break the run
            sys.stderr.write(f"telemetry: export failed: {exc}\n")

    @contextmanager
    def transcript(self, run_id: str) -> Iterator["Transcript"]:
        path = self.transcript_path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = path.open("a", encoding="utf-8")
        try:
            yield Transcript(fh)
        finally:
            fh.close()

    # ---------- reading ----------

    def load(self, run_id: str) -> dict | None:
        from dkify.store.runs import load_run

        try:
            row = load_run(self.project_root, run_id)
        except Exception as exc:
            raise LedgerError("SQLite run read failed; refusing an archive fallback") from exc
        if row is None and self.run_path(run_id).exists():
            raise RecoveryRequired("Run archive has no authoritative row; run `dkify store recover` to inspect recovery")
        return row

    def index(self) -> list[dict]:
        from dkify.store.runs import index_rows

        try:
            rows = index_rows(self.project_root)
        except Exception as exc:
            raise LedgerError("SQLite index read failed; refusing an archive fallback") from exc
        if not rows and self.index_path.exists() and self.index_path.stat().st_size:
            raise RecoveryRequired("Run index archive has no authoritative rows; run `dkify store recover` to inspect recovery")
        return rows

    def repair_projections(self, *, apply: bool = False) -> dict[str, list[str]]:
        """Check or regenerate run.json and index.jsonl from canonical SQLite rows."""
        report: dict[str, list[str]] = {"missing": [], "divergent": [], "repaired": []}
        rows = self.index()
        for row in rows:
            run_id = row["run_id"]
            record = self.load(run_id)
            if record is None:
                continue
            path = self.run_path(run_id)
            current = None
            if path.exists():
                try:
                    current = json.loads(path.read_text())
                except (OSError, json.JSONDecodeError):
                    pass
            key = "missing" if current is None else "divergent"
            if current != record:
                report[key].append(run_id)
                if apply:
                    _atomic_write(path, redact(json.dumps(record, indent=2, default=_default)))
                    report["repaired"].append(run_id)
        if apply:
            # Rebuild rather than append so deleted/stale archive rows disappear too.
            existing = self.index_path
            if existing.exists():
                existing.unlink()
            for row in rows:
                self._index(self.load(row["run_id"]) or row)
        return report

    def recover_archive(self, *, apply: bool = False) -> dict[str, list[str]]:
        """Report archive conflicts; explicitly import missing rows without overwriting SQLite.

        Invalid or conflicting archives are retained as evidence. Repeated recovery is safe.
        """
        from dkify.store.runs import load_run, upsert_payload

        report: dict[str, list[str]] = {"imported": [], "missing": [], "conflicting": [], "invalid": []}
        for path in sorted(self.root.glob("*/run.json")):
            try:
                payload = json.loads(path.read_text())
                if not isinstance(payload, dict) or payload.get("run_id") != path.parent.name:
                    raise ValueError("archive identity mismatch")
                # Full local records use the canonical schema, not the telemetry whitelist.
                if payload.get("schema") != "dk.run.v1" or not isinstance(payload.get("command"), str):
                    raise ValueError("invalid run archive")
            except (OSError, ValueError):
                report["invalid"].append(path.parent.name)
                continue
            current = load_run(self.project_root, payload["run_id"])
            if current is not None:
                if current != payload:
                    report["conflicting"].append(payload["run_id"])
                continue
            report["missing"].append(payload["run_id"])
            if apply:
                upsert_payload(self.project_root, payload, source="archive-recovery")
                report["imported"].append(payload["run_id"])
        return report

    def children(self, run_id: str) -> list[dict]:
        return [r for r in self.index() if r.get("parent_run_id") == run_id]

    def matching(self, rows: list[dict], command: str) -> list[dict]:
        """`rows` whose stored command is `command`, through the command registry.

        A query matches the resolved ID and every legacy alias the registry maps to it, so
        `cap.setup` and `cap-setup` both find a pre-migration `cap.setup` run; the stored
        IDs are returned as stored, never rewritten (spec 015 FR-028, D029).
        """
        from dkify.command_names import same_command
        from dkify.command_registry import reader_registry

        registry = reader_registry(self.project_root)
        return [r for r in rows if same_command(str(r.get("command") or ""), command, registry)]

    def latest(self, *, command: str | None = None, kind: str | None = None) -> dict | None:
        rows = self.index()
        if command:
            rows = self.matching(rows, command)
        if kind:
            rows = [r for r in rows if r.get("kind") == kind]
        return rows[-1] if rows else None


class Transcript:
    """Append-only `{ts, type, data}` events, flushed per line.

    Flushed rather than buffered because the reason to read a transcript is usually that
    the process it belonged to did not finish.
    """

    def __init__(self, fh):
        self._fh = fh

    def event(self, type_: str, **data: Any) -> None:
        # Secret env VALUES come out of string leaves first; `redact` then scrubs shapes
        # from the line. Never the env scrub on the serialized line (see `redact_text`).
        leaves = redact_leaves(json.loads(json.dumps(data, default=_default)))
        line = json.dumps(
            {"ts": utc_now().isoformat(), "type": type_, "data": leaves}, default=_default
        )
        self._fh.write(redact(line) + "\n")
        self._fh.flush()
