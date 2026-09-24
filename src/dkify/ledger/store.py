"""Writing and reading the ledger.

The durability posture here is the distributor's, unchanged and for the same reasons:
atomic tmp+`os.replace` for the summary so a crash mid-write cannot leave half a record,
append-with-flush for the transcript so a killed process keeps what it had already said,
and `[NOLOG]` redaction applied to both.

Contrast the mesh, which writes with a bare `path.write_text` and no locking at all. Two
postures already coexisted in this codebase; this is the one that survives being read by
something other than a human.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dkify.ledger.schema import Run, utc_now

RUNS_REL = ".dk/runs"
INDEX_NAME = "index.jsonl"

#: [NOLOG]. Best-effort, not a guarantee — the real protection is that prompts and diffs
#: never leave the machine at all (see the telemetry projection). These shapes are the
#: ones that turn up in a captured tool output or an error string.
_SECRET_PATTERNS = [
    re.compile(r"\b(nvapi-[A-Za-z0-9_\-]{16,})\b"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{20,})\b"),
    re.compile(r"\b(sk-ant-[A-Za-z0-9_\-]{20,})\b"),
    re.compile(r"\b(sk_(?:live|test)_[A-Za-z0-9]{16,})\b"),   # Clerk, for the hosted API
    re.compile(r"\b(dk_[A-Za-z0-9]{24,})\b"),                  # dkify's own tokens
    re.compile(r"(?i)(authorization:\s*(?:bearer|basic)\s+)([A-Za-z0-9_\-\.=+/]{8,})"),
    # GitHub (classic personal/OAuth/server tokens, fine-grained PATs), AWS access key
    # ids, Slack tokens.
    re.compile(r"\b((?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,})\b"),
    re.compile(r"\b(github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\b((?:AKIA|ASIA)[A-Z0-9]{16})\b"),
    re.compile(r"\b(xox[abprs]-[A-Za-z0-9-]{10,})"),
]

#: `scheme://user:password@host` (the user may be empty: `redis://:pw@host`) — the
#: password becomes `***`, the rest stays readable.
_URL_CREDENTIALS = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.\-]*://[^\s:/@]*:)([^\s@/]+)(@)")

#: Environment variables whose VALUES are secrets by name: a whole `_`-separated word of
#: the name is one of these (`OPENAI_API_KEY`, `DB_PASSWORD`; not `KEYBOARD_LAYOUT`,
#: `UV_KEYRING_PROVIDER` or `X_MAX_TOKENS`) ...
_SECRET_ENV_WORDS = frozenset({"KEY", "APIKEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD"})
#: ... and the name does not end in a word that says the value merely DESCRIBES a secret
#: (`GH_TOKEN_FILE`, `SSH_KEY_TYPE`, `AWS_ACCESS_KEY_ID` — whose value has a shape rule).
_NOT_A_SECRET_SUFFIX = frozenset({
    "FILE", "PATH", "DIR", "TYPE", "PROVIDER", "LAYOUT", "NAME", "ID", "URL", "HOST",
    "PORT", "COUNT", "LIMIT", "SIZE", "MAX", "MIN", "MODE", "FORMAT", "ALGORITHM",
})
_SECRET_ENV_MIN_LEN = 8


def _looks_like_env_secret(name: str, value: str) -> bool:
    words = [w for w in re.split(r"[^A-Z0-9]+", name.upper()) if w]
    if not words or words[-1] in _NOT_A_SECRET_SUFFIX:
        return False
    if not any(w in _SECRET_ENV_WORDS for w in words):
        return False
    v = value.strip()
    if len(v) < _SECRET_ENV_MIN_LEN or re.fullmatch(r"[-+]?[0-9][0-9_.,]*", v):
        return False  # short, or a number: replacing it would corrupt unrelated numbers
    # A path: replacing it would rewrite stored paths. Only an explicit path prefix or a
    # path that exists counts — a base64 secret (AWS's secret keys) contains `/` too.
    if v.startswith(("/", "~", "./")):
        return False
    try:
        return not os.path.exists(v)
    except (OSError, ValueError):
        return True


def _secret_env_values() -> list[str]:
    values = {v.strip() for k, v in os.environ.items() if v and _looks_like_env_secret(k, v)}
    return sorted(values, key=len, reverse=True)  # longest first: no partial leftovers


def redact(text: str) -> str:
    out = text
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda m: m.group(0).replace(m.group(len(m.groups())), "REDACTED"), out)
    return _URL_CREDENTIALS.sub(lambda m: m.group(1) + "***" + m.group(3), out)


def redact_text(text: str) -> str:
    """`redact`, plus the VALUES of secret-named environment variables.

    FREE TEXT ONLY — gate output, error strings, transcript string leaves, raw reviewer
    replies, diffs. Never serialized JSON as a whole: a value that happens to equal a
    number or a path elsewhere in the document would corrupt it (a numeric
    `X_API_TOKEN` made `Ledger.save` fail). `redact` alone is safe anywhere.
    """
    out = redact(text)
    for value in _secret_env_values():
        if value in out:
            out = out.replace(value, "REDACTED")
    return out



def redact_leaves(obj: Any) -> Any:
    """`redact_text` on every string leaf of a JSON-shaped value — the safe way to apply
    the env-value scrub to structured data (never to the serialized document)."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_leaves(v) for v in obj]
    if isinstance(obj, dict):
        return {k: redact_leaves(v) for k, v in obj.items()}
    return obj

def _default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"unserializable: {type(obj).__name__}")


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8", suffix=".tmp"
    ) as fh:
        tmp = Path(fh.name)
        fh.write(payload)
    os.replace(tmp, path)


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
        try:
            from dkify.store.runs import load_run
            normalized = load_run(self.project_root, run.run_id)
            if normalized is None:
                raise OSError("authoritative row disappeared before projection")
            _atomic_write(path, redact(json.dumps(normalized, indent=2, default=_default)))
            self._index(normalized)
        except OSError:
            # SQLite committed. A failed compatible export cannot undo that receipt.
            sys.stderr.write("ledger: SQLite saved; JSON archive export failed; regenerate the archive\n")
        if export and run.ended_at is not None:
            try:
                from dkify.operational_sync import enqueue
                enqueue(self.project_root, run)
            except Exception:
                sys.stderr.write("fleet: Operational export is pending; local run retained\n")
            self._export_telemetry(run)
        return path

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

    def latest(self, *, command: str | None = None, kind: str | None = None) -> dict | None:
        rows = self.index()
        if command:
            from dkify.commands import canonical_name
            rows = [r for r in rows if canonical_name(str(r.get("command") or "")) == canonical_name(command)]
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
