"""The live agent roster, and the append-only lineage ledger behind it.

WHY A LEDGER AT ALL (plan 6.7). Asking a session what it used to be called returns *that
session's own account of itself* — which is precisely the unverifiable answer a roster
surfaces as `says it was X until Nm ago`. On 2026-09-19 a session renamed itself mid-flight
and its provenance became hearsay on the spot. A mechanically written record reconstructs
lineage without trusting any session's self-report, and survives the session's death.

So the ledger is written **by a hook, never by an agent's narration**. Nothing in this module
asks an agent what happened; `record()` is called from the SessionStart/SessionEnd pair so
that it also catches sessions that die abruptly.

HOW 'PAST ITS EXIT CRITERIA' IS MADE MECHANICAL. Plan 6.8 wants `dkify doctor` to surface
sessions whose declared exit criteria are met but which are still alive — the amended text
makes this specifically an *interactive* failure, because a background session stops itself
while an interactive one cannot: the human owns the terminal. That needs a fact a machine can
check, and "read the exit criteria out of a plan file and judge whether they are met" is not
one.

The ledger already carries the fact. A session records `close` when its mandate is complete.
A session that has recorded `close` and is *still in the live roster* is, by definition, past
its exit criteria and still holding a roster slot. That is the 4-day case from 2026-09-19,
and it needs no fourth event and no natural-language judgment.

WHAT READS THE ROSTER. `claude agents --json`. This is Claude Code specific, and deliberately
so — it is the harness that has a session roster. Every other agent dkify supports gets an
empty fleet and the checks simply do not fire, which is the correct outcome rather than a
reason to invent a cross-agent abstraction for one implementation.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dkify.namespace import SessionName, landing_repo

LEDGER_REL = ".dk/sessions.jsonl"

#: Plan 6.7. A `rename` is recorded but never trusted as identity — the ref is identity
#: (plan rule 8), the name is convenience.
EVENTS = ("spawn", "rename", "close")


def ledger_path() -> Path:
    """`~/.dk/sessions.jsonl`. `DK_SESSIONS_LEDGER` overrides it, for tests."""
    override = os.environ.get("DK_SESSIONS_LEDGER")
    return Path(override) if override else Path.home() / LEDGER_REL


@dataclass(frozen=True)
class LiveSession:
    """One row of the live roster.

    `ref` is identity and `name` is convenience — plan rule 8, and the reason a rename does
    not destroy provenance here the way it did on 2026-09-19.
    """

    ref: str
    name: str
    cwd: Path | None = None
    kind: str = "unknown"
    state: str = "unknown"

    @property
    def interactive(self) -> bool:
        return self.kind == "interactive"

    @property
    def parsed(self) -> SessionName | None:
        """The name as a `SessionName`, or None when it does not even have the shape.

        `None` is itself the finding: `carbon-dev-pikachu` and `Dkify upgrade` both land here.
        """
        try:
            return SessionName.parse(self.name)
        except ValueError:
            return None

    @property
    def working_tree(self) -> Path | None:
        """The git toplevel this session is sitting in, for the one-session-per-tree cap."""
        if self.cwd is None:
            return None
        return landing_repo(self.cwd)


def _claude_roster() -> str:
    """Raw `claude agents --json`, or an empty string when there is nothing to ask.

    Never raises. A doctor check that explodes because a peer tool is missing is a check
    people learn to ignore — the same rule DK048's probe follows.
    """
    binary = shutil.which("claude")
    if not binary:
        return ""
    try:
        result = subprocess.run(
            [binary, "agents", "--json"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout if result.returncode == 0 else ""


def live_sessions(reader: Callable[[], str] | None = None) -> list[LiveSession]:
    """The live fleet, best effort.

    Returns `[]` on anything unparsable rather than raising, for the reason above. Rows are
    normalised here because the roster is not a stable contract: an interactive session may
    arrive with no `id` at all, and a background one may carry its id as its name before it
    has been named.
    """
    raw = (reader or _claude_roster)()
    if not raw.strip():
        return []
    try:
        rows = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(rows, list):
        return []

    sessions: list[LiveSession] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        # An id-shaped name means the harness auto-named it and nobody has chosen one. Keep
        # the row — an unnamed session is exactly what the unregistered-name check is for.
        ref = str(row.get("id") or row.get("ref") or "").strip()
        if not ref and not name:
            continue
        cwd = row.get("cwd")
        sessions.append(
            LiveSession(
                ref=ref or name,
                name=name or ref,
                cwd=Path(cwd) if cwd else None,
                kind=str(row.get("kind") or "unknown"),
                state=str(row.get("state") or "unknown"),
            )
        )
    return sessions


def record(
    event: str,
    ref: str,
    name: str,
    parent: str | None = None,
    path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    """Append one event to the ledger and return the record written.

    Append-only, one JSON object per line, created with mode 0600 to match the other
    user-level dkify state. A failed append is not allowed to take a session down with it —
    the ledger is diagnostic, and a hook that aborts a session start because a log line could
    not be written has made things worse than the problem it was added to solve.
    """
    if event not in EVENTS:
        raise ValueError(f"{event!r} is not one of {', '.join(EVENTS)}")

    stamp = (now or datetime.now(UTC)).replace(microsecond=0)
    entry = {
        "ts": stamp.isoformat().replace("+00:00", "Z"),
        "ref": ref,
        "name": name,
        "event": event,
    }
    if parent:
        entry["parent"] = parent

    target = path or ledger_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        existed = target.exists()
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
        if not existed:
            target.chmod(0o600)
    except OSError:
        pass
    return entry


def read_ledger(path: Path | None = None) -> list[dict]:
    """Every well-formed record, oldest first. Malformed lines are skipped, not fatal.

    An append-only file written by hooks across concurrent sessions will eventually contain a
    torn line. Refusing to read the whole ledger over one of them would lose the provenance
    the ledger exists to keep.
    """
    target = path or ledger_path()
    if not target.is_file():
        return []
    records: list[dict] = []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("ref") and entry.get("event") in EVENTS:
            records.append(entry)
    return records


def closed_refs(records: Iterable[dict] | None = None) -> set[str]:
    """Refs that have recorded `close` — sessions that reported their mandate complete."""
    rows = read_ledger() if records is None else records
    return {str(r["ref"]) for r in rows if r.get("event") == "close"}


def history(ref: str, records: Iterable[dict] | None = None) -> list[dict]:
    """Every recorded event for one ref, oldest first.

    This is the answer to 'what was this session called before', obtained without asking the
    session — which is the entire point of plan 6.7.
    """
    rows = list(read_ledger() if records is None else records)
    return [r for r in rows if str(r.get("ref")) == ref]
