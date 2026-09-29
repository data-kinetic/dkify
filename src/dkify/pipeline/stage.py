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

import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dkify.stage_evidence import Closure

STAGE_STATUS = "stage-status.md"
SCHEMA = "dk.stage-status.v1"
#: v1 plus each stage's closure and evidence (030 FR-023); v1 itself never changes (FR-024).
SCHEMA_V2 = "dk.stage-status.v2"
#: The wire vocabulary of `dk.stage-status.v1`; `dkify.feature_sync` builds the schema
#: from these, so the document and the schema cannot disagree.
STAGE_STATES = {"✅": "closed", "⏳": "open", "⏸": "deferred", "⛔": "blocked"}
PIPELINE_STATES = ("init", "in-progress", "closing", "done")
EXIT_GATE_TYPES = ("runtime-green", "code-only-safe")
GATE_TYPES = ("prerequisite", *EXIT_GATE_TYPES, "unspecified")
GATE_STATES = ("met", "pending", "unknown")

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
#: A stage's recorded closure evidence (030 FR-021), one line per stage:
#: `**Closed by**: <sha> · CI <url> · <conclusion> · recorded <RFC 3339>[ · source: manual|actions]`.
#: `_CLOSED_BY_LINE` finds the first such line; `_CLOSED_BY` is its whole grammar. A line
#: that does not match the grammar is no evidence — it is never repaired into some.
_CLOSED_BY_LINE = re.compile(r"^\*\*Closed by\*\*:.*$", re.M)
_CLOSED_BY = re.compile(
    r"^\*\*Closed by\*\*:\s*(?P<sha>[0-9a-f]{40})"
    r"\s*·\s*CI\s+(?P<ci_url>https://\S+)"
    r"\s*·\s*(?P<ci_conclusion>[a-z_]+)"
    r"\s*·\s*recorded\s+(?P<recorded_at>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)"
    r"(?:\s*·\s*source:\s*(?P<source>manual|actions))?\s*$")
_SECTION_END = re.compile(r"^##\s", re.M)
#: `StageEvidence.source`, the vocabulary the `dk.stage-status.v2` schema is built from.
EVIDENCE_SOURCES = ("gh", "actions", "manual")


@dataclass(frozen=True)
class StageEvidence:
    """What closed a stage: the commit, and the CI run that judged it. `source` is `gh`
    unless the line says otherwise — `gh` and `actions` are implicit, `manual` is not."""

    sha: str
    ci_url: str
    ci_conclusion: str
    recorded_at: str
    source: str = "gh"

    @classmethod
    def parse(cls, line: str) -> StageEvidence | None:
        m = _CLOSED_BY.match(line.strip())
        if not m:
            return None
        return cls(sha=m.group("sha"), ci_url=m.group("ci_url"),
                   ci_conclusion=m.group("ci_conclusion"),
                   recorded_at=m.group("recorded_at"), source=m.group("source") or "gh")

    def line(self) -> str:
        """The `**Closed by**:` line `parse` reads back. `source` is written unless it is
        `gh`, so an `actions` record does not read back as `gh`."""
        source = "" if self.source == "gh" else f" · source: {self.source}"
        return (f"**Closed by**: {self.sha} · CI {self.ci_url} · {self.ci_conclusion}"
                f" · recorded {self.recorded_at}{source}")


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
    #: The stage's `**Closed by**:` line, parsed; None when absent or malformed.
    evidence: StageEvidence | None = None
    #: The judge's verdict on the claim, set by `StageStatus.judge`. Closure needs git as
    #: well as the file, so reading the file alone leaves it None; it is never written back.
    judgement: Closure | None = field(default=None, compare=False, repr=False)

    @property
    def closed(self) -> bool:
        # The ✅ mark — the claim — and nothing else, whatever the evidence says (FR-024).
        return self.mark == "✅"

    @property
    def closure(self) -> str | None:
        """`verified | claimed | unverifiable | contradicted | open`; None until judged."""
        return self.judgement.closure if self.judgement else None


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
    #: The directory the file was read from — where git is asked about the evidence.
    root: Path | None = field(default=None, compare=False, repr=False)
    #: The ref `judge` checked ancestry against; None before judging, or without git.
    default_branch: str | None = field(default=None, compare=False, repr=False)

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


    def to_dict(self, feature: str) -> dict:
        """`dk.stage-status.v1`. Gate states are derived: a closed stage met both gates;
        a stage at or before the pointer met its entry gate; without a pointer an open
        stage's entry gate is `unknown`."""
        pointer = self.current_stage
        stages = []
        for s in self.stages:
            entered = s.closed or (pointer is not None and s.number <= pointer)
            entry = "met" if entered else ("pending" if pointer is not None else "unknown")
            exit_type = s.exit_gate_type.strip().strip("`")
            stages.append({
                "id": s.number, "title": s.title, "state": STAGE_STATES.get(s.mark, "unknown"),
                "task_ids": self.tasks_for(s.number), "deferred_task_ids": s.deferred(),
                "entry_gates": ([{"type": "prerequisite", "condition": s.entry_gate,
                                  "state": entry}] if s.entry_gate else []),
                "exit_gates": ([{"type": exit_type if exit_type in EXIT_GATE_TYPES else "unspecified",
                                 "condition": s.exit_gate, "state": "met" if s.closed else "pending"}]
                               if s.exit_gate or exit_type else []),
            })
        return {
            "schema": SCHEMA, "feature": feature,
            "pipeline_state": self.pipeline_state if self.pipeline_state in PIPELINE_STATES else "unknown",
            "pointer": pointer, "next_action": self.next_action,
            "updated_at": _updated_at(self.updated), "stages": stages,
        }


    def judge(self, root: Path | None = None, branch: str | None = None) -> StageStatus:
        """Derive every stage's closure (030 FR-022) against the evidence branch of the
        repository holding `root` (default: the directory the file was read from):
        `branch` (`--branch`), else `stage_evidence.branch`, else `origin/HEAD`, else `main`.
        Resolves the branch once for all stages; returns self."""
        from dkify.stage_evidence import default_branch, judge

        root = Path(root) if root is not None else self.root
        self.default_branch = default_branch(root, branch) if root is not None else None
        for s in self.stages:
            s.judgement = judge(s, root or Path("."), self.default_branch)
        return self

    def to_dict_v2(self, feature: str, root: Path | None = None, branch: str | None = None) -> dict:
        """`dk.stage-status.v2`: `to_dict(feature)` unchanged, plus `default_branch` and, on
        every stage, `closure`, `closure_reason` and `evidence` (null without a line)."""
        self.judge(root, branch)
        doc = self.to_dict(feature)
        for view, s in zip(doc["stages"], self.stages):
            view.update(closure=s.closure, closure_reason=s.judgement.reason,
                        evidence=asdict(s.evidence) if s.evidence else None)
        return {**doc, "schema": SCHEMA_V2, "default_branch": self.default_branch}


def _updated_at(text: str) -> str | None:
    """RFC 3339 UTC, from a `Last updated` timestamp (zoneless read as UTC) or an `as of`
    date (00:00Z). None when there is neither, rather than a time nobody wrote."""
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return f"{text}T00:00:00Z"
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def read_stage_status(feature_dir: Path) -> StageStatus:
    path = Path(feature_dir) / STAGE_STATUS
    if not path.exists():
        # `next_action` is the one field a caller can ACT on, and leaving it "" here made
        # it blank precisely when every other field already said "nothing". Absent is not
        # the same as "no action needed" — it means the stage breakdown was never
        # generated. Reported by a peer session, 2026-09-25.
        return StageStatus(exists=False, next_action="Run `/dk-stage` — no stage-status.md yet")

    text = path.read_text()
    status = StageStatus(exists=True, root=Path(feature_dir))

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
        # Evidence is read from this stage's own section only: the last stage's body
        # otherwise runs on into `## Next action`, which is not the stage's.
        heading_end = body.find("\n") + 1 if "\n" in body else len(body)
        section_end = _SECTION_END.search(body, heading_end)
        closed_by = _CLOSED_BY_LINE.search(body[:section_end.start() if section_end else len(body)])
        if closed_by:
            stage.evidence = StageEvidence.parse(closed_by.group(0))
        for line in body.splitlines():
            row = _ROW.match(line.strip())
            if row:
                stage.rows[row.group("id")] = row.group("mark")
        status.stages.append(stage)

    return status


def write_evidence(feature_dir: Path, stage: int,
                   evidence: StageEvidence) -> tuple[str, list[str]]:
    """Record `evidence` as stage `stage`'s one `**Closed by**:` line (030 FR-021).

    Returns `(result, replaced_lines)`. `result` is `unchanged` when the stage already
    holds exactly one line naming the same evidence — SHA, CI URL, conclusion and source;
    only the recording time may differ, since every recording stamps a new one — and
    nothing is written; `replaced` when it held other evidence; `recorded` otherwise.
    `replaced_lines` are the lines taken out, for the caller to report (the CLI prints
    them as `replaced: <line>`); this function prints nothing.
    An existing line is replaced where it stands; a new one goes after the stage's
    `**Exit gate**:` line, or after its heading when it has none. Only that stage's
    section changes: every other byte of the file is written back as it was read.

    Raises `LookupError` when the stage is not in the file, and `ValueError` for evidence
    whose line the reader would not parse back — that would record no evidence at all.
    """
    line = evidence.line()
    if StageEvidence.parse(line) != evidence:
        raise ValueError(f"not a valid **Closed by**: line: {line}")
    path = Path(feature_dir) / STAGE_STATUS
    # Bytes, not read_text(): universal newlines would rewrite every CRLF in the file.
    text = path.read_bytes().decode("utf-8")
    heading = next((m for m in _HEADING.finditer(text) if int(m.group("n")) == stage), None)
    if heading is None:
        raise LookupError(f"Stage {stage} is not in {path}")

    # The section is the heading line through the next `## ` heading — the reader's bounds.
    start = heading.start()
    heading_end = text.find("\n", start) + 1 or len(text)
    after = _SECTION_END.search(text, heading_end)
    end = after.start() if after else len(text)
    lines = text[start:end].splitlines(keepends=True)

    existing = [i for i, ln in enumerate(lines) if _CLOSED_BY_LINE.match(ln)]
    if len(existing) == 1:
        old = StageEvidence.parse(lines[existing[0]])
        same = (evidence.sha, evidence.ci_url, evidence.ci_conclusion, evidence.source)
        if old and (old.sha, old.ci_url, old.ci_conclusion, old.source) == same:
            return "unchanged", []

    newline = "\r\n" if "\r\n" in text else "\n"
    replaced = [lines[i].rstrip("\r\n") for i in existing]
    if existing:
        first = lines[existing[0]]
        lines[existing[0]] = line + first[len(first.rstrip("\r\n")):]
        # Exactly one line per stage: any further ones go, and the first is the one kept.
        lines = [ln for i, ln in enumerate(lines) if i not in existing[1:]]
    else:
        gate = next((i for i, ln in enumerate(lines) if _EXIT_GATE.match(ln)), 0)
        if not lines[gate].endswith("\n"):  # the file ended on that line
            lines[gate] += newline
        lines.insert(gate + 1, line + newline)

    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes((text[:start] + "".join(lines) + text[end:]).encode("utf-8"))
    os.replace(tmp, path)
    return ("replaced" if existing else "recorded"), replaced
