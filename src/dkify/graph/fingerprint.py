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
#: as stale, not fresh. .2 = held rows + dotfile declarations (DK-OS PR5).
GRAPH_PARSER = "dk.graph.parser.2"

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


@dataclass(frozen=True)
class TaskRow:
    task_id: str
    done: bool
    status: str | None
    #: From the id onward, with a `⏸` deferral note removed.
    rest: str
    #: The stripped source line, verbatim.
    line: str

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


def parse_rows(text: str) -> list[TaskRow]:
    # `str.strip()` on a line does not remove a leading byte-order mark, so a `.md` saved
    # with one would fail to match the FIRST row's `- [ ]` and T001 would silently vanish.
    text = text.lstrip("﻿")
    rows = []
    for line in text.splitlines():
        hit = match_row(line)
        if hit is None:
            continue
        done, status, rest = hit
        ident = _ID_RE.match(rest)
        if ident:
            rows.append(TaskRow(ident.group("id"), done, status, rest, line.strip()))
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
    waiting = waiting_on_held(rows).get(task_id)
    if waiting:
        names = ", ".join(held_label(by_id[h]) for h in waiting)
        return f"{task_id} waits on held row(s): {names} — resolve those first"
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
