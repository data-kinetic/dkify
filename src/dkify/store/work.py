"""Refresh work_items from tasks.md, stage-status.md, and sqlite runs."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from dkify.pipeline.implement import _TASK_LINE
from dkify.pipeline.stage import read_stage_status
from dkify.store.db import open_store, utc_now_iso

_FEATURE_DIR = Path(".dk") / "specs"


def line_sha(line: str) -> str:
    """Hash of one tasks.md line as written, for locating a hand edit (T055).

    The WHOLE line, not the parts this module understands. A hand edit that
    retitles a task without touching its checkbox still changes the line, and a
    hash over only the fields we parse would call that "no change" — which is the
    silent disagreement Phase 5 exists to end.
    """
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def file_sha(text: str) -> str:
    """Hash of a whole tasks.md, for `task_files.tasks_sha`."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_mark(line: str, done: bool) -> str:
    """Set one task line's checkbox, preserving every other byte (FR-017).

    SPLICED BY SPAN, NOT REASSEMBLED FROM GROUPS. `_TASK_LINE` captures `lead`,
    `mark` and `mid`, and rebuilding the line from them would round-trip through
    this module's idea of what the spacing is — which is how a re-render quietly
    normalises `-   [ ]  T001` into `- [ ] T001` and turns a one-character state
    change into a diff across the file. Writing only the `mark` span cannot do
    that, because every other byte is copied rather than regenerated: indentation,
    irregular spacing, trailing whitespace, and whatever follows the id.

    `_TASK_LINE` is anchored, and `implement.py` matches it against a STRIPPED
    line, so the offset of the strip is added back before splicing. That is the
    detail that makes an indented task line safe; matching the raw line with a
    `search` would find a `- [` in prose further along it.

    A line already carrying the right state is returned UNCHANGED, including an
    uppercase `X` somebody typed on purpose. Rewriting a byte to the same meaning
    is still a write, and this function's whole claim is that it does not make
    those.
    """
    stripped = line.lstrip()
    match = _TASK_LINE.match(stripped)
    if match is None:
        return line

    current = match.group("mark")
    if (current.strip().lower() == "x") == done:
        return line

    offset = len(line) - len(stripped)
    start, end = offset + match.start("mark"), offset + match.end("mark")
    return line[:start] + ("x" if done else " ") + line[end:]


def ingest_work(project_root: Path) -> int:
    """Rebuild work_items from markdown + latest run outcomes. Returns row count."""
    root = Path(project_root)
    specs = root / _FEATURE_DIR
    rows: list[tuple] = []
    now = utc_now_iso()
    if specs.is_dir():
        for feature_dir in sorted(p for p in specs.iterdir() if p.is_dir()):
            feature = feature_dir.name
            tasks_path = feature_dir / "tasks.md"
            if not tasks_path.is_file():
                continue
            stage_map = _stage_for_tasks(feature_dir)
            latest = _latest_outcomes(project_root, feature)
            for line in tasks_path.read_text(encoding="utf-8").splitlines():
                m = _TASK_LINE.match(line.strip())
                if not m:
                    continue
                task_id = m.group("id")
                tick = 0 if m.group("mark") == " " else 1
                outcome, run_id, error = latest.get(task_id, (None, None, None))
                rows.append(
                    (
                        feature,
                        task_id,
                        stage_map.get(task_id),
                        tick,
                        outcome,
                        run_id,
                        error,
                        now,
                    )
                )
    with open_store(project_root) as con:
        con.execute("DELETE FROM work_items")
        con.executemany(
            """
            INSERT INTO work_items (
                feature, task_id, stage, tick, last_outcome, last_run_id, last_error, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return len(rows)


def _stage_for_tasks(feature_dir: Path) -> dict[str, str]:
    status = read_stage_status(feature_dir)
    out: dict[str, str] = {}
    if not status.exists:
        return out
    for stage in status.stages:
        label = f"Stage {stage.number}"
        if stage.title:
            label = f"{label} — {stage.title}"
        for task_id in stage.rows:
            out[task_id] = label
        span = re.match(
            r"^\s*(?P<lo>T\d+)\s*[-–—]\s*(?P<hi>T\d+)\s*$", stage.task_range or ""
        )
        if span:
            lo, hi = span.group("lo"), span.group("hi")
            width = max(len(lo) - 1, len(hi) - 1)
            for n in range(int(lo[1:]), int(hi[1:]) + 1):
                out.setdefault(f"T{n:0{width}d}", label)
    return out


def _latest_outcomes(
    project_root: Path, feature: str
) -> dict[str, tuple[str | None, str | None, str | None]]:
    with open_store(project_root) as con:
        rows = con.execute(
            """
            SELECT task_id, outcome, run_id, error
            FROM runs
            WHERE feature = ? AND task_id IS NOT NULL
            ORDER BY COALESCE(ended_at, started_at, ingested_at)
            """,
            (feature,),
        ).fetchall()
    latest: dict[str, tuple[str | None, str | None, str | None]] = {}
    for row in rows:
        latest[str(row["task_id"])] = (row["outcome"], row["run_id"], row["error"])
    return latest
