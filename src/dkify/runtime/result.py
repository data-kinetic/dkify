"""How a headless run reports back — `dk.result.v1`.

FOUR CHANNELS, IN THIS ORDER, AND WHY

1. THE RESULT FILE — primary, universal.
   The harness allocates `.dk/runs/<run_id>/result.json` and tells every invocation
   about it: natively for codex (`-o/--output-last-message`), as a recipe parameter for
   goose, and as an appended instruction for the rest. It is the only channel that works
   for all seven agents, because goose has no machine-readable stdout at all — and goose
   is the agent Carbon runs in production, so any stdout-parsing scheme excludes the one
   that matters most. It also survives stdout truncation and ANSI noise, and a crashed
   run still leaves whatever was written before the crash.

2. THE NATIVE ENVELOPE — telemetry, not result.
   Where `--output-format json` exists, it carries tokens, cost, session id and turn
   count. Those go to the ledger. Nothing load-bearing is read from here: five vendors,
   five shapes, and they change between releases.

3. THE SENTINEL LINE — degraded, and recorded as such.
   `DK_RESULT_V1:{...}` on stdout. This is what `dk.swarm` does today as its ONLY
   mechanism — grepping `SWARM_RESULT:` out of `/tmp/swarm-<name>.log`, then falling back
   to mining `git log`. Demoted here from sole mechanism to named fallback, and the run
   records `result_channel: "sentinel"` so a degradation is visible rather than assumed.

4. ARTIFACT INSPECTION — last resort.
   Every command declares what it `writes:` in its frontmatter. If no result arrived at
   all, look for those files and report what is there. This generalises what Carbon's
   `captureDkOutputs` already does by hand for six known commands.

Missing all four is `outcome: "no_result"` — a real outcome, not an exception.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

SCHEMA = "dk.result.v1"

SENTINEL_RE = re.compile(r"^DK_RESULT_V1:(\{.*\})\s*$", re.M)

Channel = Literal["file", "sentinel", "artifacts", "none"]

Outcome = Literal[
    "done",
    "blocked",        # the agent stopped deliberately and said why
    "gate_failed",
    "timeout",
    "agent_error",    # non-zero exit with no usable result
    "no_result",      # ran, exited 0, reported nothing recognisable
    "cancelled",
    "deferred",       # legitimate stop: external gate open, work correctly not attempted
]


@dataclass
class Artifact:
    path: str
    action: str = "created"       # created | modified | deleted
    sha256: str | None = None


@dataclass
class Result:
    """What a command reports having done. dkify's own schema, not any vendor's."""

    schema: str = SCHEMA
    run_id: str = ""
    command: str = ""
    ok: bool = False
    outcome: Outcome = "no_result"
    summary: str = ""
    artifacts: list[Artifact] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    tags_activated: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    next_command: str | None = None
    #: Typed by the command's `result_schema` frontmatter key. This is exactly what gets
    #: handed to codex as `--output-schema`, and what the harness validates elsewhere.
    payload: dict = field(default_factory=dict)
    #: Which of the four channels this came from. Recorded so a silent degradation to
    #: the sentinel or to artifact inspection shows up in the ledger and the leaderboard.
    channel: Channel = "none"

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=False)


def _coerce(data: dict, *, run_id: str, command: str, channel: Channel) -> Result:
    """Build a Result from whatever the agent actually produced.

    Deliberately forgiving about extra and missing keys. A model that returns a good
    result with one unexpected field should not be treated as having failed — the fields
    that matter are read, the rest is ignored, and `ok`/`outcome` are defaulted
    consistently rather than trusted blindly.
    """
    artifacts = []
    for a in data.get("artifacts") or []:
        if isinstance(a, str):
            artifacts.append(Artifact(path=a))
        elif isinstance(a, dict) and a.get("path"):
            artifacts.append(
                Artifact(
                    path=str(a["path"]),
                    action=str(a.get("action", "created")),
                    sha256=a.get("sha256"),
                )
            )

    ok = bool(data.get("ok", False))
    outcome = str(data.get("outcome") or ("done" if ok else "no_result"))
    # An agent that says ok:true and then lists blockers has contradicted itself; the
    # blockers are the more specific claim, so they win.
    blockers = [str(b) for b in (data.get("blockers") or [])]
    if blockers and outcome == "done":
        outcome = "blocked"
        ok = False

    return Result(
        run_id=str(data.get("run_id") or run_id),
        command=str(data.get("command") or command),
        ok=ok,
        outcome=outcome,  # type: ignore[arg-type]
        summary=str(data.get("summary") or ""),
        artifacts=artifacts,
        decisions=[d for d in (data.get("decisions") or []) if isinstance(d, dict)],
        tags_activated=[str(x) for x in (data.get("tags_activated") or [])],
        blockers=blockers,
        next_command=data.get("next_command"),
        payload=data.get("payload") if isinstance(data.get("payload"), dict) else {},
        channel=channel,
    )


def read_result(
    result_path: Path,
    stdout: str = "",
    *,
    run_id: str,
    command: str,
    writes: tuple[str, ...] = (),
    workdir: Path | None = None,
) -> Result:
    """Try each channel in order and say which one answered."""
    # 1. the file
    try:
        data = json.loads(result_path.read_text())
        if isinstance(data, dict):
            return _coerce(data, run_id=run_id, command=command, channel="file")
    except (OSError, json.JSONDecodeError):
        pass

    # 3. the sentinel (2, the envelope, is not a result — see the module docstring)
    #    Last match wins: a body that quotes the format in its own instructions would
    #    otherwise be mistaken for the answer.
    matches = SENTINEL_RE.findall(stdout or "")
    for raw in reversed(matches):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return _coerce(data, run_id=run_id, command=command, channel="sentinel")

    # 4. artifact inspection, against what the command declared it writes
    if writes and workdir is not None:
        found = [w for w in writes if (Path(workdir) / w).exists()]
        if found:
            return Result(
                run_id=run_id,
                command=command,
                ok=True,
                outcome="done",
                summary=f"no result reported; {len(found)} of {len(writes)} declared artifact(s) present",
                artifacts=[Artifact(path=w) for w in found],
                channel="artifacts",
            )

    return Result(run_id=run_id, command=command, ok=False, outcome="no_result", channel="none")


def result_instruction(spec) -> str:
    """The block appended to a body for agents with no native result-file flag.

    Written as an imperative with the path already substituted, because "write your
    result somewhere sensible" is not an instruction a model can follow reproducibly.
    """
    schema_note = ""
    if spec.result_schema is not None:
        schema_note = (
            "\nThe `payload` object MUST match this JSON Schema:\n\n```json\n"
            + json.dumps(spec.result_schema, indent=2)
            + "\n```\n"
        )

    return f"""

---

## Reporting back (required)

When you have finished — whether you succeeded, were blocked, or stopped early — write a
JSON file to exactly this path:

    {spec.result_path}

Shape:

```json
{{
  "schema": "{SCHEMA}",
  "run_id": "{spec.run_id}",
  "command": "{spec.command}",
  "ok": true,
  "outcome": "done",
  "summary": "one sentence on what changed",
  "artifacts": [{{"path": "relative/path.md", "action": "created"}}],
  "blockers": [],
  "next_command": null,
  "payload": {{}}
}}
```

`outcome` is one of: done, blocked, gate_failed, timeout, agent_error, no_result.
Use `blocked` with a populated `blockers` array if you could not finish — that is a
report, not a failure, and it is more useful than a partial `done`. `deferred` means
a legitimate external gate is open and the task did NOT attempt the work — it is not
a failure, and re-running it will not change the answer.
{schema_note}
Write this file last, and write it even if the work did not go well. A run that reports
nothing is indistinguishable from a run that crashed.
"""
