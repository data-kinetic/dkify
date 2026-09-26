"""One reading of a tasks.md row, and the two fingerprints built on it.

A ROW is `- [ ] [glyph?] Tnnn …`. The optional gate glyph is what `/dk-stage` writes
(gate-vocabulary.md): `⏸` deferred and `⛔` blocked are HELD — visible to every parser,
never dispatched, never satisfying a dependency; `⏳`/`✅` are decoration and the checkbox
decides. `/dk-stage defer` also writes a `(deferred — reason)` note after the id; it is
stripped only when the `⏸` glyph is present, so a description that merely begins with
"(deferred …)" stays content.

TWO FINGERPRINTS, because the two consumers depend on different things:

* `graph_fingerprint` ignores STATE — checkbox, glyph, deferral note, trailing
  whitespace, CRLF; `load_graph` reads that state live — plus the markers the graph has
  no place for: `[kind:]`, `[model-auto:]` and `[reviewer:]` are stripped from labels and
  have no attribute, so editing one changes nothing the graph says. `[needs:]` (an edge)
  and `[model:]` (`attrs.model`) stay: a graph that hid a `[needs:]` edit would lie about
  the wave plan.
* `certificate_fingerprint` additionally drops ROUTING markers outside backticks —
  `[needs:]`, `[model:]`, `[model-auto:]`, `[reviewer:]`, `[kind:]`. The certificate proves
  task CONTENT came out of refinement; dependency correctness is re-checked from the live
  text by the graph, task_sync and the worker. `[P]`, `[US…]`, `[intent:]` and `[docs]`
  stay: dk-tasks writes them and they change execution semantics.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

STATUS_GLYPHS = {"⏸": "deferred", "⛔": "blocked", "⏳": "in-progress", "✅": "closed"}
HELD = frozenset({"deferred", "blocked"})
#: Stamped on certificates hashed with `certificate_fingerprint`. Absent = legacy digest.
FINGERPRINT = "dk.tasks-fingerprint.v1"
#: Salted into `graph_fingerprint`. BUMP IT whenever `parse_tasks`/`declared_paths` would
#: extract something different from the same text: a graph built by the old parser must read
#: as stale, not fresh. .2 = held rows + dotfile declarations (DK-OS PR5). .3 = a row's
#: wrapped continuation lines are part of the row (#267).
GRAPH_PARSER = "dk.graph.parser.3"

TASK_LINE_RE = re.compile(
    r"^-\s+\[(?P<done>[ xX])\]\s+(?:(?P<glyph>[⏸⛔⏳✅])️?\s*)?(?P<rest>.+)$"
)
_ID_RE = re.compile(r"^(?P<id>T\d+)\b")
_DEFERRAL_NOTE_RE = re.compile(r"^(?P<id>T\d+)\b\s*\(deferred\b[^)\n]*\)")
#: `[fallback:]` (#414) is routing like `[model-auto:]`: stripped from both fingerprints.
_ROUTING_MARKER_RE = re.compile(r"\s*\[(?:needs|model|model-auto|fallback|reviewer|kind):[^\]\n]*\]")
#: The routing markers the graph body does not carry (see the module docstring).
_UNGRAPHED_MARKER_RE = re.compile(r"\s*\[(?:model-auto|fallback|reviewer|kind):[^\]\n]*\]")
_CODE_SPAN_RE = re.compile(r"(`[^`\n]*`)")
_LEGACY_CHECKBOX_RE = re.compile(r"(^-\s+\[)[ xX](\]\s+T\d+\b)", re.MULTILINE)
#: A `## Phase N — Label` heading. `graph.build.parse_tasks` reads phases with this same
#: pattern; `parse_rows` records each row's phase so sequential dispatch can honour phase
#: order the way the graph does (#304).
PHASE_RE = re.compile(r"^##\s+Phase\s+(?P<num>\d+)\s*(?:[—\-–]\s*)?(?P<label>.*)$", re.I)


@dataclass(frozen=True)
class TaskRow:
    task_id: str
    done: bool
    status: str | None
    #: From the id onward, with a `⏸` deferral note removed.
    rest: str
    #: The stripped source line, verbatim.
    line: str
    #: The label of the `## Phase` heading the row sits under ("" before any), as
    #: `graph.build.parse_tasks` records it.
    phase: str = ""
    #: The row's wrapped continuation lines, stripped and joined with spaces (#267). Also
    #: appended to `rest`, so markers and the declaration clause on them count.
    continuation: str = ""

    @property
    def text(self) -> str:
        """The whole row: its source line and any continuation lines, on one line."""
        return f"{self.line} {self.continuation}" if self.continuation else self.line

    @property
    def held(self) -> bool:
        """Deferred or blocked and NOT ticked — a ticked row is done whatever its glyph."""
        return self.status in HELD and not self.done


def match_row(line: str) -> tuple[bool, str | None, str] | None:
    """`(done, status, rest)` for any task-shaped line, with or without a valid id."""
    m = TASK_LINE_RE.match(line.strip())
    if m is None:
        return None
    glyph = m.group("glyph")
    rest = m.group("rest")
    if glyph == "⏸":
        rest = _DEFERRAL_NOTE_RE.sub(r"\g<id>", rest, count=1)
    return m.group("done").lower() == "x", (STATUS_GLYPHS[glyph] if glyph else None), rest


#: An indented line under a row. Whether it CONTINUES the row is decided by
#: `continues_row`; a nested list item is the row's sub-list, never its text.
_INDENTED_RE = re.compile(r"^[ \t]+\S")
_LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]")
#: The row's declaration clause is unfinished: it ends on its separator, a comma, or an
#: `and`/`or` inside a clause (` — `a.py` and`).
_OPEN_CLAUSE_RE = re.compile(r"(?:\s(?:—|–|--)|,)\s*$")
_CLAUSE_JOIN_RE = re.compile(r"\s(?:—|–|--)\s+`.*\s(?:and|or)\s*$")
#: A line that carries on a declaration clause: a backticked path, a list separator, or
#: the separator itself.
_CLAUSE_START_RE = re.compile(r"^(?:`(?!``)|(?:—|–|--)(?:\s|$)|,|(?:and|or)\s+`)")
#: The row has reached its declaration clause: a ` — ` separator introducing a backtick.
_HAS_CLAUSE_RE = re.compile(r"\s(?:—|–|--)\s+`")
#: A separator inside a continuation line.
_SEPARATOR_RE = re.compile(r"\s(?:—|–|--)\s")
#: One declared path: a backtick span, optionally annotated — `src/blog.ts` (new).
_CLAUSE_PATH = r"`[^`\n]+`(?:\s*\([^)\n]*\))?"
#: A PURE path clause: paths joined by `,` / `and` / `or` / `, and` / `, or`, with
#: optional trailing punctuation, and nothing else.
_PURE_CLAUSE_RE = re.compile(
    rf"^\s*{_CLAUSE_PATH}(?:\s*(?:,\s*(?:and|or)\s+|,\s*|\s+(?:and|or)\s+){_CLAUSE_PATH})*"
    r"\s*[.,;:!]?\s*$")
#: An explicit note label — colon or dash forms only. Bare words ("also", "see",
#: "because", "why", "context") are prose, not labels.
_NOTE_LABEL_RE = re.compile(
    r"^(?:(?:note|nb|n\.b\.|context|why|see|warning)\s*:|careful\s*(?:—|–|--|:))",
    re.IGNORECASE)


def continues_row(row_so_far: str, line: str) -> bool:
    """Does the indented `line` continue the task row above it (#267, #427)?

    THE RULE — identical in `dkify.graph.fingerprint` and vendored `dkd.tasks`, pinned by
    one shared table (`tests/fixtures/row_folding_cases.json`):

    Never: a line that is not indented, a list item, or a code fence.

    FIRST, in every state: the line opens with an explicit note label → STOP. Labels are
    colon or dash forms only: `Note:`, `NB:`, `Context:`, `Why:`, `See:`, `Warning:`,
    `Careful —`/`Careful:`. Bare words (also, see, why, because, context) are not. A
    note's backticks are never outputs, whatever follows them and whatever state the
    row's clause is in.

    While the row has NOT yet reached its own ` — ` clause (a separator introducing a
    backtick):
      (a) the line contains ` — ` and the text after its LAST separator is a pure path
          clause → FOLD: the row's clause arrives on this line, whatever word the line
          opens with. A pure path clause is backticked paths separated by `,` / `and` /
          `or` / `, and` / `, or`, each optionally followed by a `(…)` annotation, with
          optional trailing punctuation;
      (b) else the line contains ` — ` → STOP: a note or clause of its own;
      (c) else → FOLD: plain prose, a mid-sentence wrap.

    Once the row has its clause, only a clause continuation folds: the row ends on its
    separator, a comma or a trailing `and`/`or`, or the line starts with a backticked
    path, a comma, `and `/`or ` + path, or the separator. Prose under a finished row is
    prose; reading its backticks as outputs was the false rejection #226 fixed.
    """
    if not _INDENTED_RE.match(line):
        return False
    text = line.strip()
    if _LIST_ITEM_RE.match(text) or text.startswith("```"):
        return False
    if _NOTE_LABEL_RE.match(text):
        return False      # a note, in every state
    head = row_so_far.rstrip()
    if not _HAS_CLAUSE_RE.search(head):
        separators = list(_SEPARATOR_RE.finditer(text))
        if separators and _PURE_CLAUSE_RE.match(text[separators[-1].end():]):
            return True   # (a)
        if separators:
            return False  # (b)
        return True       # (c)
    return bool(_OPEN_CLAUSE_RE.search(head) or _CLAUSE_JOIN_RE.search(head)
                or _CLAUSE_START_RE.match(text))


def logical_lines(text: str) -> list[tuple[str, str]]:
    """`(line, continuation)` for each line of `text`, a row's wrapped declaration clause
    folded into the row (#267).

    A row wrapped by an editor or a formatter can put its declaration clause — `— `path``
    — on the next, indented line. Read a line at a time, that row declared NOTHING, and a
    row that declares nothing is held to no output at all. Every reader of a row
    (`parse_rows`, `graph.build.parse_tasks`) goes through this, so they agree on where a
    row ends. Only clause continuations are folded (`continues_row`); prose stays prose.
    """
    lines = text.splitlines()
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        extra: list[str] = []
        if match_row(line) is not None:
            so_far = line
            while (i < len(lines) and match_row(lines[i]) is None
                   and continues_row(so_far, lines[i])):
                extra.append(lines[i].strip())
                so_far = f"{so_far} {lines[i].strip()}"
                i += 1
        out.append((line, " ".join(extra)))
    return out


def parse_rows(text: str) -> list[TaskRow]:
    # `str.strip()` on a line does not remove a leading byte-order mark, so a `.md` saved
    # with one would fail to match the FIRST row's `- [ ]` and T001 would silently vanish.
    text = text.lstrip("﻿")
    rows = []
    phase = ""
    for line, continuation in logical_lines(text):
        heading = PHASE_RE.match(line)
        if heading:
            phase = (heading.group("label") or "").strip()
            continue
        hit = match_row(line)
        if hit is None:
            continue
        done, status, rest = hit
        if continuation:
            rest = f"{rest} {continuation}"
        ident = _ID_RE.match(rest)
        if ident:
            rows.append(TaskRow(ident.group("id"), done, status, rest, line.strip(), phase,
                                continuation))
    return rows


#: `[needs:T004,T007]`, searched outside backtick spans — the same first-marker reading
#: `graph.build.parse_tasks` makes when it draws the declared edges.
_NEEDS_RE = re.compile(r"\[needs:(?P<ids>[^\]]+)\]")
_BACKTICK_SPAN_RE = re.compile(r"`[^`\n]*`")
HELD_GLYPHS = {"deferred": "⏸", "blocked": "⛔"}


def row_needs(rest: str) -> list[str]:
    """The ids a row's `[needs:]` marker declares, outside backtick spans."""
    match = _NEEDS_RE.search(_BACKTICK_SPAN_RE.sub("", rest))
    if match is None:
        return []
    return [n.strip() for n in match.group("ids").split(",") if n.strip()]


def waiting_on_held(rows: list[TaskRow]) -> dict[str, list[str]]:
    """Unticked, un-held rows whose `[needs:]` reach a held row, transitively.

    Maps each such row to the held ids it waits on, sorted. A ticked dependency is
    satisfied whatever its glyph; an unknown one is the graph's diagnostic, not a hold.
    A held row never runs, so anything that needs it — directly or through another
    unticked row — waits with it (gate-vocabulary.md). Cycle-safe.
    """
    by_id = {r.task_id: r for r in rows}
    memo: dict[str, frozenset[str]] = {}

    def reach(task_id: str, trail: frozenset[str]) -> frozenset[str]:
        if task_id in memo:
            return memo[task_id]
        found: set[str] = set()
        for dep in row_needs(by_id[task_id].rest):
            row = by_id.get(dep)
            if row is None or row.done or dep in trail:
                continue
            if row.held:
                found.add(dep)
            else:
                found |= reach(dep, trail | {dep})
        memo[task_id] = frozenset(found)
        return memo[task_id]

    out: dict[str, list[str]] = {}
    for row in rows:
        if row.done or row.held:
            continue
        held = reach(row.task_id, frozenset({row.task_id}))
        if held:
            out[row.task_id] = sorted(held)
    return out


def _id_number(task_id: str) -> tuple[int, str]:
    digits = task_id[1:]
    return (int(digits) if digits.isdigit() else 0, task_id)


def held_back(rows: list[TaskRow]) -> dict[str, list[str]]:
    """Unticked, un-held rows that must wait for a held row: by `[needs:]`, or by PHASE.

    `waiting_on_held` follows declared `[needs:]` only. The graph planners (`graph waves`,
    swarm, dkd's walk) also follow build.py's phase-order edges — every row in a phase
    depends on the phase before it — so a held row, or a row waiting on one, holds every
    LATER phase too (#304). Sequential dispatch reads this so it holds the same rows the
    planners do: once a phase has a held or waiting row, the rows of every later phase wait
    on the same held ids. Maps each such row to those ids, sorted by task number.
    """
    waiting = waiting_on_held(rows)
    order: list[str] = []
    members: dict[str, list[TaskRow]] = {}
    for row in rows:
        if row.phase not in members:
            order.append(row.phase)
            members[row.phase] = []
        members[row.phase].append(row)
    blocking: set[str] = set()
    out: dict[str, list[str]] = {}
    for phase in order:
        inherited = set(blocking)
        for row in members[phase]:
            if row.done or row.held:
                continue
            held = set(waiting.get(row.task_id, ())) | inherited
            if held:
                out[row.task_id] = sorted(held, key=_id_number)
        for row in members[phase]:
            if row.held:
                blocking.add(row.task_id)
            elif not row.done and row.task_id in out:
                blocking.update(out[row.task_id])
    return out


def held_label(row: TaskRow) -> str:
    """`T005 ⏸` — how a held row is named in a message."""
    return f"{row.task_id} {HELD_GLYPHS.get(row.status or '', '')}".rstrip()


def refusal_for(rows: list[TaskRow], task_id: str) -> str | None:
    """Why an explicitly requested task must not be dispatched, or None if it may be.

    `--task` is an instruction, but a held row is a decision somebody recorded with
    `/dk-stage`; dispatching it anyway (or silently dropping it) would overrule that
    without saying so.
    """
    by_id = {r.task_id: r for r in rows}
    row = by_id.get(task_id)
    if row is None or row.done:
        return None
    if row.held:
        undo = "un-defer it first" if row.status == "deferred" else "unblock it first"
        return f"{task_id} is {row.status} ({HELD_GLYPHS[row.status]}) — {undo}"
    waiting = held_back(rows).get(task_id)
    if waiting:
        names = ", ".join(held_label(by_id[h]) for h in waiting)
        via = "" if task_id in waiting_on_held(rows) else " in an earlier phase (phase order)"
        return f"{task_id} waits on held row(s){via}: {names} — resolve those first"
    return None


def _strip_routing_markers(rest: str, pattern: re.Pattern = _ROUTING_MARKER_RE) -> str:
    parts = _CODE_SPAN_RE.split(rest)  # odd indexes are backtick spans: content, untouched
    return "".join(p if i % 2 else pattern.sub("", p) for i, p in enumerate(parts))


def _canonical(text: str, *, strip_markers: re.Pattern | None) -> str:
    out = []
    text = text.lstrip("﻿")
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.rstrip()
        hit = match_row(line)
        if hit is not None:
            _done, _status, rest = hit
            if strip_markers is not None:
                rest = _strip_routing_markers(rest, strip_markers)
            indent = line[: len(line) - len(line.lstrip())]
            line = f"{indent}- [ ] {rest}".rstrip()
        out.append(line)
    return "\n".join(out)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def graph_fingerprint(text: str) -> str:
    return _sha(GRAPH_PARSER + "\0" + _canonical(text, strip_markers=_UNGRAPHED_MARKER_RE))


def certificate_fingerprint(text: str) -> str:
    return _sha(_canonical(text, strip_markers=_ROUTING_MARKER_RE))


def legacy_certificate_digest(text: str) -> str:
    """What `refinement.artifact_evidence` recorded before `FINGERPRINT` existed."""
    return _sha(_LEGACY_CHECKBOX_RE.sub(r"\1 \2", text))
