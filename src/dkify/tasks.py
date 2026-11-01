"""The one tasks.md parser. Every consumer (graph, stage, task verify, swarm, report)
reads rows through here.

    - [ ] [⏸|⛔]? T012 [P] [US2] [needs:T004,T007] [kind:code] [model:mid] [fallback:premium] Desc — `a.py`, `tests/`

Rules, each learned from a production bug:
- markers are read OUTSIDE backtick spans (a row may quote `[needs:…]` literally);
- only the declaration clause (after the LAST ` — ` that is followed by a backtick)
  declares files; paths quoted earlier in the description are not outputs;
- ⏸ (deferred) and ⛔ (blocked) rows are held: never dispatched, never satisfy a
  dependency; ⏳/✅ are decoration — the checkbox decides;
- ids are `T` + digits; a duplicate id is an error and the first row wins;
- a leading BOM is stripped; an indented continuation line carrying the declaration
  clause folds into its row.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

TASK_LINE = re.compile(r"^-\s+\[(?P<done>[ xX])\]\s+(?:(?P<glyph>[⏸⛔⏳✅])️?\s*)?(?P<rest>.+)$")
TASK_ID = re.compile(r"^(?P<id>T\d+)(?P<suffix>[A-Za-z]\w*)?\b")
NEEDS = re.compile(r"\[needs:(?P<ids>[^\]]+)\]")
PARALLEL = re.compile(r"\[P\]")
STORY = re.compile(r"\[(?P<story>US\d+)\]")
MODEL = re.compile(r"\[model:(?P<v>[A-Za-z0-9_.\-]+)\]")
FALLBACK = re.compile(r"\[fallback:(?P<v>[A-Za-z0-9_.\-]+)\]")
KIND = re.compile(r"\[kind:(?P<v>[a-z]+)\]")
INTENT = re.compile(r"\[intent:(?P<v>change|verify)\]")
DOCS = re.compile(r"\[docs\]")
MARKER = re.compile(r"\s*\[(?:P|US\d+|docs|(?:needs|model|fallback|kind|intent|reviewer|model-auto):[^\]\n]*)\]")
PHASE = re.compile(r"^##\s+Phase\s+(?P<num>\d+)\s*(?:[—\-–:]\s*)?(?P<label>.*)$", re.I)
DECLARATION = re.compile(r"\s+(?:—|–|--)\s+(?=`)")
BACKTICK = re.compile(r"`([^`\n]+)`")
DEFERRAL = re.compile(r"^\((?:deferred|blocked)\b[^)\n]*\)\s*")
BARE_FILES = {"Makefile", "Dockerfile", "Justfile", "LICENSE", "CODEOWNERS", "Procfile", "Gemfile", "Rakefile"}
_NOT_PATH = re.compile(r"^(?:[A-Z_]+=|\$|/|-|\./)|[\s|;&<>]")
_NOT_PATH_SPACED = re.compile(r"^(?:[A-Z_]+=|\$|/|-|\./)|[\t\r\n|;&<>]")  # plain spaces are allowed
_PATHISH = re.compile(r"/|\w\.\w{1,6}\b")
HELD = {"⏸": "deferred", "⛔": "blocked"}
DOC_SUFFIXES = (".md", ".rst", ".txt", ".adoc")
LEADING_VERB = (
    (re.compile(r"^(write|add|create)\s+(unit\s+|integration\s+|e2e\s+)?tests?\b", re.I), "test"),
    (re.compile(r"^(test|verify)\b", re.I), "test"),
    (re.compile(r"^(refactor|extract|rename|restructure)\b", re.I), "refactor"),
    (re.compile(r"^(document|docs?)\b", re.I), "docs"),
    (re.compile(r"^(set\s*up|setup|scaffold|initiali[sz]e|configure|install)\b", re.I), "setup"),
)


@dataclass
class Row:
    id: str
    line: int
    done: bool
    glyph: str | None
    description: str
    files: list[str]
    needs: list[str]
    parallel: bool
    story: str | None
    model: str | None
    fallback: str | None
    kind: str
    intent: str
    phase: int | None
    phase_label: str
    raw: str

    @property
    def held(self) -> str | None:
        return HELD.get(self.glyph or "")

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__} | {"held": self.held}


@dataclass
class Diagnostic:
    code: str
    severity: str  # error | warn | info
    message: str
    line: int | None = None


@dataclass
class TaskFile:
    path: Path
    rows: list[Row] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    def by_id(self) -> dict[str, Row]:
        return {r.id: r for r in self.rows}


def _outside_backticks(text: str) -> str:
    return BACKTICK.sub(lambda m: " " * len(m.group(0)), text)


def looks_like_path(span: str) -> bool:
    span = span.strip()
    if not span:
        return False
    if " " in span and "/" in span and (span.endswith("/") or re.search(r"\.\w+$", span.rsplit("/", 1)[-1])):
        return not _NOT_PATH_SPACED.search(span)  # `docs/my notes.md`, `src/My Dir/`
    if _NOT_PATH.search(span):
        return False
    return "/" in span or "." in span or span in BARE_FILES


def _spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in BACKTICK.finditer(text)]


def _strip_markers(text: str) -> str:
    """Remove routing markers outside backtick spans; quoted markers are content."""
    out, last = [], 0
    for start, end in _spans(text):
        out.append(MARKER.sub("", text[last:start]))
        out.append(text[start:end])
        last = end
    out.append(MARKER.sub("", text[last:]))
    return re.sub(r"\s{2,}", " ", "".join(out))


def _declaration_cut(rest: str) -> re.Match | None:
    """The LAST declaration separator outside a backticked span, in any form DECLARATION accepts."""
    spans = _spans(rest)
    matches = [m for m in DECLARATION.finditer(rest) if not any(a <= m.start() < b for a, b in spans)]
    return matches[-1] if matches else None


def declared_files(rest: str, rejected: list[str] | None = None) -> tuple[str, list[str]]:
    """Split a row into (description, declared files) at the LAST declaration separator.
    Backticked spans that look like paths but are not go to `rejected`, when given."""
    cut = _declaration_cut(rest)
    if cut is None:
        return rest, []
    clause = rest[cut.end():]
    files = [s.strip() for s in BACKTICK.findall(clause) if looks_like_path(s)]
    if rejected is not None:
        rejected += [s.strip() for s in BACKTICK.findall(clause)
                     if not looks_like_path(s) and not s.strip().startswith(("$", "-")) and _PATHISH.search(s)]
    return rest[: cut.start()], files


def infer_kind(row_markers: str, description: str, files: list[str], phase_label: str, intent: str) -> str:
    explicit = KIND.search(row_markers)
    if explicit:
        return explicit.group("v")
    if DOCS.search(row_markers):
        return "docs"
    if intent == "verify":
        return "test"
    if re.search(r"\bsetup\b", phase_label, re.I):
        return "setup"
    text = description.strip()
    for pattern, kind in LEADING_VERB:
        if pattern.search(text):
            return kind
    if files and all(f.endswith(DOC_SUFFIXES) for f in files):
        return "docs"
    if files and all(re.search(r"(^|/)(tests?|__tests__|spec)/|(_test|\.test|\.spec|test_)", f) for f in files):
        return "test"
    return "code"


def parse_text(text: str, path: Path | None = None) -> TaskFile:
    result = TaskFile(path or Path("tasks.md"))
    lines = text.lstrip("﻿").splitlines()
    # fold indented continuation lines that carry the declaration clause
    folded: list[tuple[int, str]] = []
    for number, line in enumerate(lines, 1):
        if folded and TASK_LINE.match(folded[-1][1]) and line.startswith((" ", "\t")) and line.strip().startswith(("—", "–", "--")):
            folded[-1] = (folded[-1][0], folded[-1][1].rstrip() + " " + line.strip())
        else:
            folded.append((number, line))
    phase, phase_label = None, ""
    seen: set[str] = set()
    for number, line in folded:
        heading = PHASE.match(line.strip())
        if heading:
            phase, phase_label = int(heading.group("num")), heading.group("label").strip()
            continue
        m = TASK_LINE.match(line.strip())
        if not m:
            continue
        rest = m.group("rest").strip()
        idm = TASK_ID.match(rest)
        if not idm:
            continue
        if idm.group("suffix"):
            result.diagnostics.append(Diagnostic("GRAPH-TASK-ID-SUFFIX", "error",
                                                 f"{idm.group(0)}: ids are T + digits; row skipped", number))
            continue
        task_id = idm.group("id")
        if task_id in seen:
            result.diagnostics.append(Diagnostic("GRAPH-DUP-ID", "error", f"{task_id} appears twice; first row wins", number))
            continue
        seen.add(task_id)
        body = rest[idm.end():].strip()
        glyph = m.group("glyph")
        if glyph in HELD:
            body = DEFERRAL.sub("", body)
        bad: list[str] = []
        description, files = declared_files(body, bad)
        for token in bad:
            result.diagnostics.append(Diagnostic(
                "TASK-PATH", "warn", f"{task_id}: `{token}` is not a path dkify can use "
                "(tabs and | ; & < > are not allowed in one); it is not declared", number))
        markers = _outside_backticks(description)
        needs = [n.strip() for found in NEEDS.finditer(markers) for n in found.group("ids").split(",") if n.strip()]
        intent_m = INTENT.search(markers)
        intent = intent_m.group("v") if intent_m else "change"
        clean = _strip_markers(description).strip()
        kind = infer_kind(markers, clean, files, phase_label, intent)
        result.rows.append(Row(
            id=task_id, line=number, done=m.group("done") in "xX", glyph=glyph, description=clean,
            files=files, needs=needs, parallel=bool(PARALLEL.search(markers)),
            story=(STORY.search(markers) or [None, None])[1] if STORY.search(markers) else None,
            model=MODEL.search(markers).group("v") if MODEL.search(markers) else None,
            fallback=FALLBACK.search(markers).group("v") if FALLBACK.search(markers) else None,
            kind=kind, intent=intent, phase=phase, phase_label=phase_label, raw=line,
        ))
        if not re.fullmatch(r"T\d{3,}", task_id):
            result.diagnostics.append(Diagnostic("GRAPH-TASK-ID", "info", f"{task_id}: zero-pad ids (T001)", number))
    ids = {r.id for r in result.rows}
    for row in result.rows:
        for dep in row.needs:
            if dep not in ids:
                result.diagnostics.append(Diagnostic("GRAPH-MISSING-DEP", "error",
                                                     f"{row.id} needs {dep}, which is not a task", row.line))
    return result


def parse(path: Path) -> TaskFile:
    return parse_text(path.read_text(encoding="utf-8"), path)


def tick(path: Path, task_id: str) -> bool:
    """Mark one row done in place. Returns False if the row was not found or already ticked."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, line in enumerate(lines):
        m = TASK_LINE.match(line.strip())
        if m and TASK_ID.match(m.group("rest").strip()) and TASK_ID.match(m.group("rest").strip()).group("id") == task_id:
            if m.group("done") in "xX":
                return False
            lines[i] = line.replace("[ ]", "[x]", 1)
            path.write_text("".join(lines), encoding="utf-8")
            return True
    return False


def _rewrite_row(path: Path, task_id: str, change) -> list:
    """Apply change(rest) -> (new_rest, result) to one row's text after its checkbox and held prefix; write atomically."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, line in enumerate(lines):
        m = TASK_LINE.match(line.strip())
        tid = TASK_ID.match(m.group("rest").strip()) if m else None
        if tid and tid.group("id") == task_id:
            rest, result = change(m.group("rest"))
            if rest == m.group("rest"):
                return result
            body = line.rstrip("\r\n")
            lines[i] = body[: body.index(m.group("rest"))] + rest + line[len(body) :]
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            tmp.write_text("".join(lines), encoding="utf-8")
            os.replace(tmp, path)
            return result
    return []


def set_row(path: Path, task_id: str, text: str) -> bool:
    """Replace one row's text (starting at its id), keeping the checkbox and held glyph. False if the row is unknown."""
    return bool(_rewrite_row(path, task_id, lambda rest: (text, [True])))


def add_files(path: Path, task_id: str, files: list[str]) -> list[str]:
    """Declare paths on a row (clause after the last declaration separator the parser reads: ' — ', ' – ' or ' -- ');
    returns those added, in input order. A row with no clause gets a new ' — ' one."""
    def change(rest: str):
        cut = _declaration_cut(rest)
        have = set(re.findall(r"`([^`]+)`", rest[cut.end():] if cut else ""))
        new = list(dict.fromkeys(f for f in files if f not in have))
        spans = ", ".join(f"`{f}`" for f in new)
        return (rest if not new else f"{rest.rstrip()}, {spans}" if cut else f"{rest.rstrip()} — {spans}"), new

    return _rewrite_row(path, task_id, change)
