"""Telemetry writers — atomic <run_id>.json + append-only <run_id>.transcript.jsonl.

[NOLOG]: redact known secret-shaped strings from any captured text.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from dkd.telemetry.schema import Run

from ..redaction import redact, redact_text, redact_leaves as _scrub_leaves
from ..fsutil import atomic_write as _atomic_write


def _default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"unserializable: {type(obj).__name__}")


class TelemetryRecorder:
    """One recorder per run. Writes the summary JSON on close; appends events live."""

    def __init__(self, runs_dir: Path | str, run_id: str) -> None:
        self.runs_dir = Path(runs_dir)
        self.run_id = run_id
        self.summary_path = self.runs_dir / f"{run_id}.json"
        self.transcript_path = self.runs_dir / f"{run_id}.transcript.jsonl"
        self._fh: TextIOWrapper | None = None  # opened lazily

    def __enter__(self) -> TelemetryRecorder:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._fh = self.transcript_path.open("a", encoding="utf-8")
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def event(self, type_: str, **data: Any) -> None:
        """Append one transcript event."""
        if self._fh is None:
            raise RuntimeError("TelemetryRecorder used outside of context manager")
        # Secret env VALUES are scrubbed from string leaves (tool output, messages), never
        # from the serialized line, where they could match a number or a path.
        leaves = _scrub_leaves(json.loads(json.dumps(data, default=_default)))
        line = json.dumps(
            {
                "ts": datetime.now(tz=UTC).isoformat(),
                "type": type_,
                "data": leaves,
            },
            default=_default,
        )
        self._fh.write(redact(line) + "\n")
        self._fh.flush()

    def write_summary(self, run: Run) -> Path:
        payload = json.dumps(run.to_json_dict(), default=_default, indent=2)
        _atomic_write(self.summary_path, redact(payload))
        return self.summary_path


@contextmanager
def open_recorder(runs_dir: Path | str, run_id: str) -> Iterator[TelemetryRecorder]:
    rec = TelemetryRecorder(runs_dir, run_id)
    with rec:
        yield rec
