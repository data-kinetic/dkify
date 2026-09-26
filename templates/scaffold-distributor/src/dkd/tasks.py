"""Parser for dk tasks.md files. Extracts Task rows with markers and metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

TaskKind = Literal["setup", "code", "refactor", "docs", "test", "review"]

#: Where a task's kind came from, most explicit first. `dkd route --explain` prints it.
#: `jev` is written only by `dkd allocate`, which may take a confident Jev kind over the regex.
KindSource = Literal["marker", "intent", "phase", "paths", "description", "fallback", "jev"]

#: The kinds a task can be IMPLEMENTED as. `review` is not one: it names the reviewer
#: route, and a task inferred as `review` was implemented by the judge, which then
#: refused because the judge cannot review itself.
IMPLEMENTER_KINDS: frozenset[str] = frozenset({"setup", "code", "refactor", "docs", "test"})

_PHASE_RE = re.compile(r"^##\s+Phase\s+\d+", re.IGNORECASE)
_TASK_RE = re.compile(
    r"^-\s+\[(?P<done>[ xX])\]\s+(?:(?P<glyph>[⏸⛔⏳✅])️?\s*)?(?P<rest>.+)$",
)
#: `/dk-stage defer` writes `- [ ] ⏸ T043 (deferred — reason) …`; `⛔` marks a blocked row.
#: Both are HELD: parsed, never scheduled. Mirrors `dkify.graph.fingerprint` — duplicated
#: because the vendored tree must run without dkify installed.
_HELD_GLYPHS = frozenset({"⏸", "⛔"})
#: What a held row's glyph means, for the refusal `dkd run <held task>` prints.
_HELD_STATUS = {"⏸": "deferred", "⛔": "blocked"}
_DEFERRAL_NOTE_RE = re.compile(r"^(?P<id>T\d+)\b\s*\(deferred\b[^)\n]*\)")
_ID_RE = re.compile(r"^(?P<id>T\d+)\b")
_PARALLEL_RE = re.compile(r"\[P\]")
_STORY_RE = re.compile(r"\[(?P<story>US\d+)\]")
# Markers must reference real aliases (lowercase + digits + . _ -) AND not contain "...".
# Only the *first* such occurrence outside backticks is a marker.
_MODEL_RE = re.compile(r"\[model:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_AUTO_RE = re.compile(r"\[model-auto:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
#: `[fallback:<lane>]` (#414): the lane this row retries on when its first lane fails —
#: escalation's first rung, before the kind's chain. Written by `/dk-allocate`.
_FALLBACK_RE = re.compile(r"\[fallback:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_REVIEWER_RE = re.compile(r"\[reviewer:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_KIND_RE = re.compile(r"\[kind:(?P<kind>[a-zA-Z_-]+)\]")
#: Loose enough to catch near-misses the strict form doesn't: a stray space
#: (`[kind: code]`) or wrong case (`[Kind:code]`). Any bracket span this matches that
#: `_KIND_RE` does NOT match is a marker the author meant but mistyped, silently ignored
#: (and routed via the fallback chain instead) without this check.
_KIND_NEAR_MISS_RE = re.compile(r"\[\s*kind\s*:[^\]]*\]", re.IGNORECASE)
_DOCS_FLAG_RE = re.compile(r"\[docs\]")
#: Mirrors `dkify.graph.build._INTENT_RE` exactly: FIRST match outside backticks wins,
#: same as `.search()` there — a row carrying both `[intent:change]` and a later
#: `[intent:verify]` (or vice versa) must resolve the same way here as it does for the
#: engine's own G3 rejection check, or the two disagree about what the task even is.
_INTENT_RE = re.compile(r"\[intent:(?P<intent>change|verify)\]")
_PATH_RE = re.compile(r"`([^`\n]+)`")
_BACKTICK_RE = re.compile(r"`[^`\n]*`")

#: The declaration clause: everything after the LAST ` — ` (or ` – `, ` -- `) that introduces
#: a backtick span. Mirrors `dkify.graph.build.declaration_clause` — duplicated because dkd
#: must run without dkify; dkify's tests/test_row_declarations.py pins parity.
_DECLARATION_RE = re.compile(r"\s+(?:—|–|--)\s+(?=`)")


def _declared_spans(rest: str) -> tuple[str, ...]:
    """The spans a row DECLARES; every span when the row has no declaration clause."""
    match = None
    for match in _DECLARATION_RE.finditer(rest):
        pass
    return tuple(_PATH_RE.findall(rest[match.end():] if match else rest))


@dataclass(frozen=True)
class Task:
    task_id: str
    feature: str
    kind: TaskKind
    phase_label: str
    parallelizable: bool
    description: str
    file_paths: tuple[str, ...] = ()
    story_label: str | None = None
    model_marker: str | None = None
    reviewer_marker: str | None = None
    done: bool = False
    model_recommendation: str | None = None
    kind_source: KindSource = "fallback"
    held: bool = False
    #: `deferred` (⏸) or `blocked` (⛔) when `held`, else None.
    hold: str | None = None
    #: `"change"` (default) or `"verify"` — mirrors `dkify.graph.build.task_intent` (which
    #: the engine's own G3 rejection reads); duplicated here because dkd must run without
    #: dkify. The implementer prompt (`dkd.agent.prompts.system_prompt`) reads this to
    #: decide whether the task may touch code at all.
    intent: Literal["change", "verify"] = "change"
    #: The row's `[fallback:<lane>]`, else `/dk-allocate`'s sidecar fallback (#414): the
    #: first rung escalation tries, before the kind's chain. Never below the first lane.
    fallback_marker: str | None = None


class TasksParseError(ValueError):
    pass


#: Matches only when the phase TITLE itself is Setup ("## Phase 1 — Setup"), not when
#: "setup" merely appears somewhere in a longer title ("## Phase 3 — Account setup (P1)").
#: `re.search(r"\bset\s?up\b")` matched the whole label, so any phase whose title
#: mentioned "setup" anywhere sent every row in that phase to the setup (flash) route.
_SETUP_PHASE_RE = re.compile(r"^Phase\s+\d+\s*[—–:-]\s*Set\s?up\b", re.IGNORECASE)
_SETUP_VERB_RE = re.compile(r"^(?:initiali[sz]e|scaffold|bootstrap|set\s?up)\b", re.IGNORECASE)
_REFACTOR_RE = re.compile(
    r"^(?:refactor|restructure|rename|reorgani[sz]e|consolidate)\b",
    re.IGNORECASE,
)
#: An explicit "make this work" verb. Where markdown IS code (templates, prompt libraries,
#: dkify's own `templates/commands`), it outranks an all-markdown path list (#276).
_IMPLEMENT_RE = re.compile(r"^(?:implement|build|wire|develop|code)\b", re.IGNORECASE)
_TEST_RE = re.compile(
    r"^(?:test\b|(?:write|add|create|extend|expand|update)\b(?:\s+\w+){0,3}?\s+tests?\b)",
    re.IGNORECASE,
)
_DOCS_RE = re.compile(
    r"^(?:document\b|(?:write|update|add|create|expand|revise)\b(?:\s+\w+){0,3}?\s+"
    r"(?:docs?|documentation|readme|changelog|guide|tutorial|adr)\b)",
    re.IGNORECASE,
)
#: `[needs:T004]`, `[docs]`, `[intent:…]` — row markers the leading-verb test must skip.
_LEADING_MARKERS_RE = re.compile(r"^(?:\s*\[[^\]]*\])+\s*")
_DOC_PATH_RE = re.compile(r"(?:^|/)docs?/|\.(?:md|rst|adoc)$|(?:^|/)readme(?:\.\w+)?$", re.I)
_TEST_PATH_RE = re.compile(
    r"(?:^|/)tests?/|(?:^|/)test_[^/]+$|_test\.\w+$|\.(?:test|spec)\.\w+$", re.I
)


def infer_kind(
    phase_label: str,
    description: str,
    file_paths: tuple[str, ...] = (),
    *,
    marker: str | None = None,
    docs_flag: bool = False,
    intent_verify: bool = False,
) -> tuple[TaskKind, KindSource]:
    """The kind a task is implemented as, and where that answer came from.

    Explicit signals first — `[kind:x]`, the `[docs]` flag, `[intent:verify]` — then the
    `Setup` phase heading, then the declared paths, then the description's LEADING verb
    phrase with word boundaries. Substring matching anywhere in the row is what sent
    "Add code review checklist" to the judge and "Update docker-compose" to the docs
    model. Never returns `review`: that is the reviewer's route, not a way to implement.
    """
    if marker is not None:
        return marker, "marker"  # type: ignore[return-value]
    if docs_flag:
        return "docs", "marker"
    if intent_verify:
        return "test", "intent"
    if _SETUP_PHASE_RE.match(phase_label):
        return "setup", "phase"
    if file_paths and all(_DOC_PATH_RE.search(p) for p in file_paths):
        # An explicit implement or test verb beats markdown paths (#276): "Implement
        # `src/templates/email.md` renderer" is code, not a job for the docs model.
        lead = _LEADING_MARKERS_RE.sub("", _BACKTICK_RE.sub("", description)).strip()
        if _TEST_RE.search(lead):
            return "test", "description"
        if _IMPLEMENT_RE.search(lead):
            return "code", "description"
        return "docs", "paths"
    if file_paths and all(_TEST_PATH_RE.search(p) for p in file_paths):
        return "test", "paths"
    prose = _LEADING_MARKERS_RE.sub("", _BACKTICK_RE.sub("", description)).strip()
    for pattern, kind in (
        (_SETUP_VERB_RE, "setup"),
        (_REFACTOR_RE, "refactor"),
        (_TEST_RE, "test"),
        (_DOCS_RE, "docs"),
    ):
        if pattern.search(prose):
            return kind, "description"  # type: ignore[return-value]
    return "code", "fallback"


def parse_tasks_md(text: str, *, feature: str) -> list[Task]:
    """Parse tasks.md text into a list of Task rows, in source order."""
    # `str.strip()` does not remove a leading byte-order mark — a `.md` saved with one
    # would fail to match the FIRST row's `- [ ]`, silently dropping T001. Mirrors
    # `dkify.graph.fingerprint`'s BOM handling.
    text = text.lstrip("﻿")
    tasks: list[Task] = []
    current_phase = ""
    seen_ids: set[str] = set()

    for raw_line in text.splitlines():
        if _PHASE_RE.match(raw_line):
            current_phase = raw_line.lstrip("# ").strip()
            continue
        # Matched stripped, like `dkify.graph.fingerprint.match_row`: an indented row
        # (nested under a list item, or copy-pasted with leading spaces) has `-` past
        # column 0, and matching `raw_line` directly dropped it rather than parsing it.
        m = _TASK_RE.match(raw_line.strip())
        if not m:
            continue
        glyph = m.group("glyph")
        rest = m.group("rest")
        if glyph == "⏸":
            rest = _DEFERRAL_NOTE_RE.sub(r"\g<id>", rest, count=1)
        done = m.group("done").lower() == "x"
        id_match = _ID_RE.match(rest)
        if not id_match:
            continue  # row that looks like a task but lacks Tnnn — ignore
        task_id = id_match.group("id")
        if task_id in seen_ids:
            raise TasksParseError(f"duplicate task id {task_id}")
        seen_ids.add(task_id)

        # Strip backtick spans first so doc-strings containing literal "[model:...]"
        # don't get mis-parsed as routing markers.
        outside_backticks = _BACKTICK_RE.sub("", rest)
        story_m = _STORY_RE.search(outside_backticks)
        model_markers = _MODEL_RE.findall(outside_backticks)
        auto_markers = _AUTO_RE.findall(outside_backticks)
        if len(auto_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple automatic recommendations")
        reviewer_markers = _REVIEWER_RE.findall(outside_backticks)
        fallback_markers = _FALLBACK_RE.findall(outside_backticks)
        if len(fallback_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple [fallback:...] markers")
        if len(model_markers) > 1:
            raise TasksParseError(f"{task_id}: ambiguous routing — multiple [model:...] markers")
        if len(reviewer_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple [reviewer:...] markers")
        kind_markers = [k.lower() for k in _KIND_RE.findall(outside_backticks)]
        if len(kind_markers) > 1:
            raise TasksParseError(f"{task_id}: multiple [kind:...] markers")
        near_misses = [
            span
            for span in _KIND_NEAR_MISS_RE.findall(outside_backticks)
            if not _KIND_RE.fullmatch(span)
        ]
        if near_misses:
            raise TasksParseError(
                f"{task_id}: {near_misses[0]!r} looks like a kind marker but isn't; "
                "use the exact form [kind:<kind>], e.g. [kind:code]"
            )
        if kind_markers and kind_markers[0] not in IMPLEMENTER_KINDS:
            raise TasksParseError(
                f"{task_id}: [kind:{kind_markers[0]}] is not an implementer kind; use one of "
                f"{', '.join(sorted(IMPLEMENTER_KINDS))} (the reviewer is chosen by "
                "routes.by_task_kind.review or a [reviewer:alias] marker)"
            )

        # Strip markers to get description.
        rest = _AUTO_RE.sub("", rest)
        cleaned = _MODEL_RE.sub("", rest)
        cleaned = _FALLBACK_RE.sub("", cleaned)
        cleaned = _REVIEWER_RE.sub("", cleaned)
        cleaned = _KIND_RE.sub("", cleaned)
        cleaned = _STORY_RE.sub("", cleaned)
        cleaned = _PARALLEL_RE.sub("", cleaned)
        cleaned = _ID_RE.sub("", cleaned, count=1)
        description = cleaned.strip(" -—")

        file_paths = tuple(_PATH_RE.findall(rest))
        intent_match = _INTENT_RE.search(outside_backticks)
        task_intent_value = intent_match.group("intent") if intent_match else "change"
        is_intent_verify = task_intent_value == "verify"
        kind, kind_source = infer_kind(
            current_phase,
            description,
            _declared_spans(rest),
            marker=kind_markers[0] if kind_markers else None,
            docs_flag=bool(_DOCS_FLAG_RE.search(outside_backticks)),
            intent_verify=is_intent_verify,
        )

        tasks.append(
            Task(
                task_id=task_id,
                feature=feature,
                kind=kind,
                phase_label=current_phase,
                parallelizable=bool(_PARALLEL_RE.search(rest)),
                description=description,
                file_paths=file_paths,
                story_label=story_m.group("story") if story_m else None,
                model_marker=model_markers[0] if model_markers else None,
                reviewer_marker=reviewer_markers[0] if reviewer_markers else None,
                model_recommendation=auto_markers[0] if auto_markers else None,
                done=done,
                kind_source=kind_source,
                held=glyph in _HELD_GLYPHS and not done,
                hold=_HELD_STATUS.get(glyph or "") if not done else None,
                intent=task_intent_value,
                fallback_marker=fallback_markers[0] if fallback_markers else None,
            )
        )
    return tasks


#: v2: fallbacks propose the kind route. A v1 sidecar was written by an allocator that
#: proposed `routes.default` for every unmatched row, so it is ignored, not honoured.
#: v3 (#414): entries are bound to their own ROW (`rows`: task id -> `row_digest`), not to
#: the whole file. v2 bound them to the whole file's sha256, so the first task to land —
#: which ticks its checkbox — silently dropped every other row's lane and fallback.
RECOMMENDATIONS_SCHEMA = "dk.routing.recommendations.v3"
#: Still read, the way it was written: whole-file bound.
RECOMMENDATIONS_SCHEMA_V2 = "dk.routing.recommendations.v2"


def recommendation_path(path: Path) -> Path:
    return path.with_name(path.stem + ".routing.json")


#: Routing markers, the ones the certificate fingerprint strips (`dkify.graph.fingerprint.
#: _ROUTING_MARKER_RE`; duplicated because dkd runs without dkify). Outside backticks only.
_ROUTING_MARKER_RE = re.compile(
    r"\s*\[(?:needs|model|model-auto|fallback|reviewer|kind):[^\]\n]*\]")
_CODE_SPAN_RE = re.compile(r"(`[^`\n]*`)")


def row_digests(text: str) -> dict[str, str]:
    """Task id -> sha256 of its row with the checkbox, the status glyph, a `⏸` deferral
    note and the routing markers (outside backticks) normalised away: ticking a row,
    deferring it, or hand-writing a `[model:]`/`[fallback:]` on it keeps its digest — a
    row's own marker then overrides the allocation; editing its text changes it."""
    import hashlib

    out: dict[str, str] = {}
    for raw in text.lstrip("\ufeff").splitlines():
        m = _TASK_RE.match(raw.strip())
        if not m:
            continue
        rest = m.group("rest")
        if m.group("glyph") == "⏸":
            rest = _DEFERRAL_NOTE_RE.sub(r"\g<id>", rest, count=1)
        parts = _CODE_SPAN_RE.split(rest)
        rest = "".join(p if i % 2 else _ROUTING_MARKER_RE.sub("", p)
                       for i, p in enumerate(parts))
        id_match = _ID_RE.match(rest)
        if id_match:
            out.setdefault(id_match.group("id"),
                           hashlib.sha256(" ".join(rest.split()).encode()).hexdigest())
    return out


def live_sidecar(path: Path | str, text: str | None = None) -> dict[str, dict[str, str]]:
    """The sidecar entries that still apply to `path`'s rows: `{"recommendations": …,
    "fallbacks": …}`. v3: each entry whose row digest still matches. v2: all of them while
    the whole file is unchanged. Anything else (v1, unreadable, missing): none."""
    import hashlib
    import json

    path = Path(path)
    empty: dict[str, dict[str, str]] = {"recommendations": {}, "fallbacks": {}}
    try:
        saved = json.loads(recommendation_path(path).read_text())
        text = path.read_text(encoding="utf-8") if text is None else text
    except (OSError, ValueError):
        return empty
    if not isinstance(saved, dict):
        return empty
    schema = saved.get("schema")
    if schema == RECOMMENDATIONS_SCHEMA:
        digests = row_digests(text)
        rows = saved.get("rows") or {}
        live = {tid for tid, digest in rows.items() if digests.get(tid) == digest}
    elif schema == RECOMMENDATIONS_SCHEMA_V2 and saved.get("tasks_sha256") == \
            hashlib.sha256(path.read_bytes()).hexdigest():
        live = None
    else:
        return empty

    def keep(name: str) -> dict[str, str]:
        block = saved.get(name) or {}
        if not isinstance(block, dict):
            return {}
        return {k: v for k, v in block.items() if live is None or k in live}

    return {"recommendations": keep("recommendations"), "fallbacks": keep("fallbacks")}


def load_tasks_md(path: Path | str, *, feature: str) -> list[Task]:
    from dataclasses import replace
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    tasks = parse_tasks_md(text, feature=feature)
    saved = live_sidecar(path, text)
    rows, fallbacks = saved["recommendations"], saved["fallbacks"]
    if not rows and not fallbacks:
        return tasks
    # A row's own `[fallback:]` marker always wins over the allocator's (#414).
    return [replace(t, model_recommendation=rows.get(t.task_id, t.model_recommendation),
                    fallback_marker=t.fallback_marker or fallbacks.get(t.task_id))
            for t in tasks]


def held_refusal(task: Task) -> str | None:
    """Why an explicit `dkd run <task>` must not dispatch a held row, or None.

    Mirrors `dkify.graph.fingerprint.refusal_for`'s wording for the row itself.
    """
    if not task.held:
        return None
    glyph = {"deferred": "⏸", "blocked": "⛔"}.get(task.hold or "", "")
    undo = "un-defer it first" if task.hold == "deferred" else "unblock it first"
    return f"{task.task_id} is {task.hold} ({glyph}) — {undo}"


@dataclass
class TasksFile:
    feature: str
    path: Path
    tasks: list[Task] = field(default_factory=list)

    def by_id(self, task_id: str) -> Task:
        for t in self.tasks:
            if t.task_id == task_id:
                return t
        raise KeyError(f"task {task_id!r} not found in {self.path}")


def kind_for_task_id(task_id: str, specs_dir: Path) -> str:
    """Walk .dk/specs/<feature>/tasks.md files looking for `task_id`; return its
    inferred kind, or `"unknown"` if no match.

    Used by the leaderboard score aggregator to back-derive `kind` from a
    historical Run record without storing kind in the run itself (FR-021, R6).
    """
    if not specs_dir.is_dir():
        return "unknown"
    for tasks_path in sorted(specs_dir.glob("*/tasks.md")):
        feature = tasks_path.parent.name
        try:
            tasks = load_tasks_md(tasks_path, feature=feature)
        except (TasksParseError, OSError):
            continue
        for t in tasks:
            if t.task_id == task_id:
                return t.kind
    return "unknown"
