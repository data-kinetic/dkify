"""The local record of work, defined once. Writers and readers both import these names.

    .dk/runs/
      tasks.jsonl            one `dk.task-attempt.v1` line per task attempt, success or failure
                             (pinned by tests/fixtures/task-attempt.v1.json — add fields, never
                             rename or remove them)
      events.jsonl           every state change `emit.event` reports
      (the in-core jev.jsonl of before #546 is no longer read; the jev connector logs in its own plugin data dir)
      nudges.jsonl           every generated nudge and what became of it
      <run_id>/              one task attempt's bundle (`task verify` rotates the id per attempt)
        snapshot.json        `task begin`: pre_sha, untracked set, dirty blobs, lane, agent
        gates/<name>.log     each gate's full output, secrets redacted, capped head + tail
        invocation.json      {argv, cwd, feature, task, lane, dkify: {version, sha},
                             config_diff: {dotted.key: {value, layer}}}   (capture)
        diff-at-failure.patch  the task's diff when verify was not green   (capture)
        spans.jsonl          {phase, ts, ms} per phase: work, changes, gates, jev,
                             commit | rollback                            (capture)
        board.jsonl          swarm runs: one line per worker state change, {ts, task, worker,
                             lane, status, outcome, run_id}; the dashboard shows the latest per task
      watch/<key>.jsonl      `dkify watch` events
      dashboard/             `dkify dashboard` output

Capture (`[capture] mode`): `failures` (default) writes invocation, diff and spans for a
non-green attempt only; `all` for every attempt; `off` writes no capture and no gate logs.
Every captured file is capped at `[capture] max_mb`, keeping head and tail.

Readers: `dkify report`, the dashboard, `nudge`, `watch`; dkify-ops syncs the jsonl lines.
"""

from __future__ import annotations

from collections.abc import Iterable

import json
import os
import secrets
import sys
import time
from pathlib import Path

SCHEMA = "dk.task-attempt.v1"
OUTCOMES = ("done", "gate_failed", "blocked", "env_failed", "timeout", "abandoned", "awaiting_merge", "merged")
SNAPSHOT, INVOCATION, DIFF, SPANS, BOARD = (
    "snapshot.json", "invocation.json", "diff-at-failure.patch", "spans.jsonl", "board.jsonl")
CAPTURE_MODES = ("failures", "all", "off")
JUDGED = ("pass", "fail", "uncertain")  # the plugin-gate verdicts that judge a task


def unjudged(gates: object) -> dict[str, tuple[str, str | None]]:
    """{gate: (verdict, why)} for each plugin gate result (an attempt's `plugin_gates`) that did not judge the
    task: skipped, error, timeout or no verdict at all. Its exit may be 0, so whoever reads the result is told."""
    return {name: (str(got.get("verdict") or f"no verdict (exit {got.get('exit')})"),
                   got.get("skipped") or got.get("error"))
            for name, got in (gates.items() if isinstance(gates, dict) else ())
            if isinstance(got, dict) and got.get("verdict") not in JUDGED}


def runs_dir(project: Path) -> Path:
    return project / ".dk" / "runs"


def new_run_id() -> str:
    return time.strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)


def run_dir(project: Path, run_id: str) -> Path:
    path = runs_dir(project) / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, data: dict) -> None:
    """The one atomic JSON writer (swarm, taskrun, jev): temp file, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _dicts(lines: Iterable[str]) -> list[dict]:
    rows = []
    for raw in lines:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def read_jsonl(path: Path) -> list[dict]:
    """Every dict line of a jsonl file; a torn line after a crash is skipped, never fatal."""
    if not path.is_file():
        return []
    return _dicts(path.read_text(encoding="utf-8", errors="replace").splitlines())


def read_jsonl_tail(path: Path, max_bytes: int = 65536) -> list[dict]:
    """The dict lines in the last `max_bytes` of a jsonl file, so a hook never reads a multi-megabyte log whole.
    A file longer than that starts mid-line: its first, partial line is dropped. Missing file: no rows."""
    try:
        with path.open("rb") as fh:
            size = fh.seek(0, 2)
            fh.seek(max(0, size - max_bytes))
            raw = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return _dicts(raw[1:] if size > max_bytes else raw)


def record_attempt(project: Path, **fields: object) -> dict:
    """Append one attempt. Required: feature, task, outcome. Everything else is optional."""
    missing = [k for k in ("feature", "task", "outcome") if k not in fields]
    if missing:
        raise ValueError(f"task attempt missing {missing}")
    if fields["outcome"] not in OUTCOMES:
        raise ValueError(f"unknown outcome {fields['outcome']!r}")
    line = {"schema": SCHEMA, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **fields}
    path = runs_dir(project) / "tasks.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    from dkify.emit import append_line

    append_line(path, json.dumps(line, default=str, ensure_ascii=False), sync=True)  # parallel lanes never tear
    return line


def attempts(project: Path, feature: str | None = None) -> list[dict]:
    path = runs_dir(project) / "tasks.jsonl"
    if feature is None or not path.is_file():
        return read_jsonl(path)
    # A literal miss is conclusive only without JSON escapes. Always confirm parsed identity.
    with path.open(encoding="utf-8", errors="replace") as source:
        selected = (raw for raw in source if feature in raw or "\\" in raw)
        return [line for line in _dicts(selected) if line.get("feature") == feature]


def latest_by_task(project: Path, feature: str) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for line in attempts(project, feature):
        latest[line["task"]] = line
    return latest


# ----------------------------------------------------------------------------- capture


def capture_settings(cfg: dict) -> tuple[str, int]:
    """(mode, max bytes per captured file)."""
    from dkify import config

    capture = cfg.get("capture", {}) if isinstance(cfg.get("capture"), dict) else {}
    return config.choice(cfg, "capture.mode", "failures"), int(float(capture.get("max_mb", 20)) * 1024 * 1024)


class Spans:
    """Per-phase timings of one attempt: `with spans("gates"): …`, or `add(phase, started)`."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, phase: str, started: float) -> None:
        self.rows.append({"phase": phase, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started)),
                          "ms": int((time.time() - started) * 1000)})

    def __call__(self, phase: str) -> "_Span":
        return _Span(self, phase)


class _Span:
    def __init__(self, spans: Spans, phase: str) -> None:
        self.spans, self.phase, self.started = spans, phase, 0.0

    def __enter__(self) -> None:
        self.started = time.time()

    def __exit__(self, *exc: object) -> None:
        self.spans.add(self.phase, self.started)


def capture(project: Path, run_id: str, *, invocation: dict, spans: Spans, diff: str | None,
            max_bytes: int) -> dict[str, str]:
    """Write the capture bundle (invocation.json, spans.jsonl, diff-at-failure.patch) into
    `.dk/runs/<run_id>/`. Returns {file name: project-relative path} of what was written."""
    from dkify import __version__, build_sha, gates

    base = run_dir(project, run_id)
    invocation = {"argv": sys.argv, "cwd": os.getcwd(), **invocation,
                  "dkify": {"version": __version__, "sha": build_sha()}}
    files = {INVOCATION: json.dumps(invocation, indent=2, default=str) + "\n",
             SPANS: "".join(json.dumps(row) + "\n" for row in spans.rows)}
    if diff and diff.strip():
        files[DIFF] = gates.cap(gates.redact(diff), max_bytes)
    written = {}
    for name, text in files.items():
        tmp = base / f".{name}.tmp"
        tmp.write_text(gates.cap(text, max_bytes), encoding="utf-8")
        os.replace(tmp, base / name)
        written[name] = str((base / name).relative_to(project))
    return written
