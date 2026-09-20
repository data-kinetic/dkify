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

The ledger carries it, in TWO events that the original three-event set collapsed into one.

`done` is the agent's own report that its exit criteria are met. 6.8 already tells a finished
session to "report, request close, and stop" — this records that report rather than leaving it
in narration, which is exactly the complaint 6.7 makes about narration. It is the one thing a
session legitimately says about itself, because it is the one thing only the session knows.

`close` is written by the SessionEnd hook and means the session actually ended. A session
cannot observe its own ending, so `dkify namespace record` refuses it.

DK053 is then exact: **a ref with `done`, no `close`, still on the live roster.** It has
reported itself finished and is still holding a slot.

Why this is not over-engineering. Collapsing the two, as the original plan did, breaks the
check in whichever direction you resolve it. If the agent writes `close`, the ledger carries
testimony where 6.9 asked for a hook. If the hook writes it, DK053 becomes dead code — the
lingering case is a human who walked away, SessionEnd never fires, and no `close` is ever
written. Both were tried here before the split.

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

#: Plan 6.7 fixes the event set at three. This is four, and the addition is a deliberate
#: amendment (approved 2026-09-20) rather than a liberty: `done` and `close` were the same
#: event in the original set, and collapsing them is what made DK053 wrong in both possible
#: directions.
#:
#:   spawn   SessionStart hook   a session started
#:   rename  agent or hook       the name changed
#:   done    THE AGENT           exit criteria met — 6.8's "report, request close, and stop"
#:   close   SessionEnd hook     the session actually ended
#:
#: `done` is the one event a session legitimately reports about itself, because it is the one
#: thing only the session knows. 6.8 already instructs it to report — this records that report
#: instead of leaving it in narration, which is the whole complaint 6.7 makes about narration.
#:
#: `close` is a fact about the world and a session cannot observe its own ending, so it is
#: hook-written and `dkify namespace record` refuses it.
#:
#: Why not three. With one `close` meaning both, either the agent writes it — and the ledger
#: carries testimony where 6.9 asked for a hook — or the hook writes it, and DK053 becomes
#: dead code, since the lingering case is a human walking away and SessionEnd never runs.
#:
#: A `rename` is recorded but never trusted as identity — the ref is identity (rule 8), the
#: name is convenience.
EVENTS = ("spawn", "rename", "done", "close")

#: Events an agent may write. `close` is absent by design; see `EVENTS`.
AGENT_EVENTS = ("spawn", "rename", "done")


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

    return _collapse(row for row in rows if isinstance(row, dict))


def _collapse(rows: Iterable[dict]) -> list[LiveSession]:
    """One `LiveSession` per real session, merging the rows the roster splits it into.

    ONE SESSION CAN APPEAR TWICE, and taking the rows at face value made DK052 capable of
    reporting a session as colliding with itself. Observed on a session that had moved into
    a git worktree:

        {"id": "1fd3c74d", "kind": "background",  "cwd": ".../dkify",
         "sessionId": "1fd3c74d-...", "startedAt": 1789873917735}
        {               "kind": "interactive", "cwd": ".../dkify-namespace", "pid": 33905,
         "sessionId": "1fd3c74d-...", "startedAt": 1789877214104}

    Same `sessionId`; two rows. The background record keeps the directory the session
    STARTED in and does not follow it into a worktree, while the attached process carries
    the live one. Since plan rule 1 puts every agent in its own worktree, most sessions end
    up in exactly this state — so a naive reader mis-attributes the working tree of nearly
    the whole fleet, which is precisely what DK052 exists to get right.

    So: group on `sessionId`, take cwd and kind from the most recently started row (the live
    one), and take the ref from whichever row has a short id, because that is what
    `SendMessage` and `claude attach` accept. Rows with no `sessionId` are left alone rather
    than guessed at — two genuinely different sessions may share a name, which is what the
    `#n` tie-breaker in the grammar is for.
    """
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for row in rows:
        name = str(row.get("name") or "").strip()
        ref = str(row.get("id") or row.get("ref") or "").strip()
        if not ref and not name:
            continue
        key = str(row.get("sessionId") or "").strip() or f"\0{ref or name}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    sessions: list[LiveSession] = []
    for key in order:
        group = groups[key]
        # The freshest row describes where the session actually is now.
        live = max(group, key=lambda r: r.get("startedAt") or 0)
        # An id-shaped name means the harness auto-named it and nobody has chosen one. Keep
        # it — an unnamed session is exactly what the unregistered-name check is for.
        ref = next(
            (str(r.get("id") or r.get("ref")).strip() for r in group if r.get("id") or r.get("ref")),
            "",
        )
        name = next((str(r["name"]).strip() for r in group if r.get("name")), "")
        cwd = live.get("cwd")
        sessions.append(
            LiveSession(
                ref=ref or name,
                name=name or ref,
                cwd=Path(cwd) if cwd else None,
                kind=str(live.get("kind") or "unknown"),
                # The two rows disagree on the key as well as the value: a background record
                # carries `state`, an attached process carries `status`.
                state=str(live.get("state") or live.get("status") or "unknown"),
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


def finished_refs(records: Iterable[dict] | None = None) -> set[str]:
    """Refs that reported `done` and have not since recorded `close`.

    The set DK053 reports on once intersected with the live roster: sessions that said their
    mandate was complete and have not actually ended. A ref whose `close` landed is dropped —
    it finished AND stopped, which is the whole point and not a finding.

    Ordering matters, not mere presence: a session may report `done`, have its focus widened
    by the human, and report `done` again later. Only a `close` after the last `done` retires
    it.
    """
    rows = list(read_ledger() if records is None else records)
    last: dict[str, str] = {}
    for row in rows:
        event = row.get("event")
        if event in ("done", "close"):
            last[str(row["ref"])] = event
    return {ref for ref, event in last.items() if event == "done"}


def history(ref: str, records: Iterable[dict] | None = None) -> list[dict]:
    """Every recorded event for one ref, oldest first.

    This is the answer to 'what was this session called before', obtained without asking the
    session — which is the entire point of plan 6.7.
    """
    rows = list(read_ledger() if records is None else records)
    return [r for r in rows if str(r.get("ref")) == ref]
