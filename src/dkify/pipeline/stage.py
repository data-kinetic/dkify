"""Reading `stage-status.md` — the checkpoint `/dk-stage` writes.

`templates/scripts/read-stage-status.sh` exists to do exactly this and emit JSON, and its
header says why: "without asking the model to parse markdown line by line". **No command
has ever called it.** Every consumer parsed the file by eyeball instead, which is how a
live `stage-status.md` came to carry task ranges reading `NEW — delegation follow-up
wiring` and ad-hoc ids (`D-01`, `G-01`) that appear nowhere in `tasks.md`.

Parsed here so `dkify implement --stage` and `dkify swarm --stage` scope to the current
stage as a fact rather than as an instruction the model may or may not follow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

STAGE_STATUS = "stage-status.md"

_POINTER = re.compile(r"^\*\*Current stage pointer\*\*:\s*Stage\s*(?P<n>\d+)", re.M)
_STATE = re.compile(r"^\*\*Pipeline state\*\*:\s*(?P<state>\S+)", re.M)
_NEXT = re.compile(r"^##\s+Next action\s*$", re.M)
_HEADING = re.compile(r"^##\s+Stage\s+(?P<n>\d+)\s*[—\-–]\s*(?P<title>.*?)\s*(?P<mark>[✅⏳⏸⛔])?\s*$", re.M)
_RANGE = re.compile(r"^\*\*Task range\*\*:\s*(?P<range>.+?)\s*$", re.M)
#: Bullet rows inside a stage: `- ⏳ T001 — summary`. The emoji is the state.
_ROW = re.compile(r"^-\s*(?P<mark>[✅⏳⏸⛔])\s*(?P<id>[A-Za-z]?\d+|T\d+)\b")
_SPAN = re.compile(r"^\s*(?P<lo>T\d+)\s*[-–—]\s*(?P<hi>T\d+)\s*$")
#: Per-stage gate lines, as `stage-status-template.md` writes them. `**Gate**:` is the
#: older single-gate form (see `example-stage-status.md`); it states what closes a stage.
_ENTRY_GATE = re.compile(r"^\*\*Entry gate\*\*:\s*(?P<text>.+?)\s*$", re.M)
_EXIT_GATE = re.compile(r"^\*\*(?:Exit gate|Gate)\*\*:\s*(?P<text>.+?)\s*$", re.M)
_EXIT_GATE_TYPE = re.compile(r"^\*\*Exit gate type\*\*:\s*(?P<text>.+?)\s*$", re.M)
_UPDATED = re.compile(r"^\*\*Last updated by\*\*:.*?\bat\s+(?P<ts>\S+)\s*$", re.M)
_AS_OF = re.compile(r"\(as of\s+(?P<date>\d{4}-\d{2}-\d{2})\)")


@dataclass
class Stage:
    number: int
    title: str = ""
    mark: str = ""
    task_range: str = ""
    #: `{task_id: mark}` for the rows listed under this stage.
    rows: dict[str, str] = field(default_factory=dict)
    entry_gate: str = ""
    exit_gate: str = ""
    #: `runtime-green` | `code-only-safe`, verbatim; "" when the stage does not say.
    exit_gate_type: str = ""

    @property
    def closed(self) -> bool:
        return self.mark == "✅"

    def deferred(self) -> list[str]:
        return sorted(tid for tid, mark in self.rows.items() if mark == "⏸")


@dataclass
class StageStatus:
    exists: bool = False
    pipeline_state: str = "unknown"
    current_stage: int | None = None
    next_action: str = ""
    stages: list[Stage] = field(default_factory=list)
    #: `**Last updated by**: … at <ts>`, else the `(as of <date>)` title, verbatim.
    updated: str = ""

    def stage(self, number: int | None) -> Stage | None:
        return next((s for s in self.stages if s.number == number), None)

    def tasks_for(self, number: int | None) -> list[str]:
        """The task ids in a stage, from its rows and from its declared range.

        Both, because the two disagree in practice: a live `stage-status.md` has stages
        whose range reads `NEW — delegation follow-up wiring` while their rows carry real
        ids. Taking the union means a prose range degrades to "whatever rows exist"
        instead of yielding nothing.
        """
        stage = self.stage(number)
        if stage is None:
            return []
        ids = {tid for tid, mark in stage.rows.items() if mark != "⏸"}

        span = _SPAN.match(stage.task_range)
        if span:
            lo, hi = span.group("lo"), span.group("hi")
            width = max(len(lo) - 1, len(hi) - 1)
            for n in range(int(lo[1:]), int(hi[1:]) + 1):
                ids.add(f"T{n:0{width}d}")

        # Deferred rows come OUT last, after the range has been expanded. A `⏸` task
        # inside `T004-T007` is still inside the range, and subtracting only from the
        # row set would let the range put it straight back — which is precisely the
        # "skip any task listed as deferred" instruction, honoured rather than asked for.
        return sorted(ids - set(stage.deferred()))


def read_stage_status(feature_dir: Path) -> StageStatus:
    path = Path(feature_dir) / STAGE_STATUS
    if not path.exists():
        return StageStatus(exists=False)

    text = path.read_text()
    status = StageStatus(exists=True)

    m = _STATE.search(text)
    if m:
        status.pipeline_state = m.group("state")
    m = _POINTER.search(text)
    if m:
        status.current_stage = int(m.group("n"))

    m = _UPDATED.search(text) or _AS_OF.search(text)
    if m:
        status.updated = m.group(m.lastgroup or 1)

    m = _NEXT.search(text)
    if m:
        tail = text[m.end():].strip().splitlines()
        status.next_action = next((line.strip() for line in tail if line.strip()), "")

    # Walk stage headings, attributing each range and row to the heading above it.
    positions = [(mo.start(), mo) for mo in _HEADING.finditer(text)]
    for i, (start, mo) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        body = text[start:end]
        stage = Stage(
            number=int(mo.group("n")),
            title=(mo.group("title") or "").strip(),
            mark=(mo.group("mark") or "").strip(),
        )
        rng = _RANGE.search(body)
        if rng:
            stage.task_range = rng.group("range").strip()
        for pattern, attr in ((_ENTRY_GATE, "entry_gate"), (_EXIT_GATE, "exit_gate"),
                              (_EXIT_GATE_TYPE, "exit_gate_type")):
            gate = pattern.search(body)
            if gate:
                setattr(stage, attr, gate.group("text"))
        for line in body.splitlines():
            row = _ROW.match(line.strip())
            if row:
                stage.rows[row.group("id")] = row.group("mark")
        status.stages.append(stage)

    return status
