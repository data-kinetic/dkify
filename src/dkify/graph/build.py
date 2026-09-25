"""Building `.dk/graph/graph.json` from what the project already writes.

DETERMINISTIC, AND COMMITTED. Sorted keys, no timestamps in the body, so the file does
not churn — and a PR that changes a feature's dependency structure SHOWS that, which is
the same argument that put `.dk/manifest.json` under version control.

STALENESS IS DETECTED, NOT IGNORED. `built_from` records a digest of every input — for
tasks.md, `graph_fingerprint`, which ignores checkbox and `/dk-stage` state because
`load_graph` reads that state live. A tick is not a structural change; a `[needs:]` edit
is. `--strict` refuses to answer from a stale graph; otherwise it warns.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from dkify.graph.fingerprint import (
    HELD,
    PHASE_RE,
    TASK_LINE_RE,
    _CODE_SPAN_RE,
    _ROUTING_MARKER_RE,
    graph_fingerprint,
    logical_lines,
    match_row,
    parse_rows,
)
from dkify.graph.model import Diagnostic, Edge, Graph, Node

GRAPH_REL = ".dk/graph/graph.json"

_TASK_RE = TASK_LINE_RE  # kept for importers; the grammar lives in fingerprint.py
_ID_RE = re.compile(r"^(?P<id>T\d+)\b")
#: A task id with a letter suffix (T033a). Not a valid id — ids are `T` plus digits —
#: but worth a distinct diagnostic rather than a silent skip that later surfaces as a
#: misleading GRAPH-MISSING-DEP (issue #33).
_SUFFIXED_ID_RE = re.compile(r"^(?P<id>T\d+[a-zA-Z])\b")
_PARALLEL_RE = re.compile(r"\[P\]")
_STORY_RE = re.compile(r"\[(?P<story>US\d+)\]")
_MODEL_RE = re.compile(r"\[model:(?P<alias>[a-zA-Z0-9_.\-]+)\]")
_INTENT_RE = re.compile(r"\[intent:(?P<intent>change|verify)\]")
#: NEW GRAMMAR. `[needs:T004,T007]` — the declared dependency the format never had.
_NEEDS_RE = re.compile(r"\[needs:(?P<ids>[^\]]+)\]")
_PATH_RE = re.compile(r"`([^`\n]+)`")
_BACKTICK_RE = re.compile(r"`[^`\n]*`")
# `_CODE_SPAN_RE` (imported) is the same span, captured, so `re.split` keeps code spans
# untouched while markers are stripped from the prose around them: a description that
# quotes its own marker syntax in backticks, e.g. `` `[kind:docs]` ``, keeps it verbatim.
_PHASE_RE = PHASE_RE  # one heading grammar: `parse_rows` records the same phases

#: A backtick span that is a shell command or a marker rather than a file. The template
#: asks for paths in backticks, but bodies also quote commands, and treating
#: `make test` as a file the task writes invents conflicts that are not there.
_NOT_A_PATH = re.compile(r"^(?:[A-Z_]+=|\$|/|-|\.\/)|[\s|;&<>]")


#: A leading-dot file name: `.gitignore`, `.env`, `.pre-commit-config.yaml`. Not `.`/`..`.
_DOTFILE_RE = re.compile(r"^\.[A-Za-z0-9_][\w.\-]*$")
#: Extensionless names that are files whenever a declaration names them.
_BARE_FILENAMES = frozenset({
    "Makefile", "Dockerfile", "Containerfile", "Justfile", "Procfile", "Gemfile",
    "Rakefile", "LICENSE", "CODEOWNERS", "Pipfile", "Vagrantfile", "README", "CHANGELOG",
    "NOTICE", "AUTHORS",
})


def _looks_like_path(text: str) -> bool:
    if not text or _NOT_A_PATH.search(text):
        return False
    # A dotfile has no separator, and `strip(".")` ate its only dot — so `.gitignore` was
    # dropped, two tasks writing it never conflicted, and the waves were wrong (DK-OS-v3).
    if _DOTFILE_RE.match(text) or text in _BARE_FILENAMES:
        return True
    # A path has an extension or a separator. `T001` and `[P]` have neither.
    return "/" in text or "." in text.strip(".")


#: The separator that introduces a row's declaration clause, per the task-row grammar:
#: `- [ ] [ID] [P?] [Story?] [needs:?] [intent:?] Description — `file/path.ext``
#: Anchored on a following backtick so that an em-dash *inside* a description — like this
#: one — is not mistaken for the declaration. Both dash characters the templates emit are
#: accepted; the ASCII forms appear in older, hand-written task files.
_DECLARATION_RE = re.compile(r"\s+(?:—|–|--)\s+(?=`)")


def declaration_clause(text: str) -> str | None:
    """Everything after the LAST ` — ` that introduces a backtick span, or None.

    Duplicated in vendored dkd as `dkd.tasks._declared_spans` (it cannot import dkify);
    `tests/test_row_declarations.py` pins the two together.
    """
    match = None
    for match in _DECLARATION_RE.finditer(text):
        pass  # the LAST separator wins; earlier ones belong to the prose
    return text[match.end():] if match else None


def declared_paths(text: str) -> list[str]:
    """The file paths a task row DECLARES as its outputs, in row order.

    Shared with `pipeline.implement` (G3/FR-006): a task's declared output paths — the
    `` `path` `` clauses at the end of its row — are the same grammar the graph reads to
    build file nodes. One function so the graph's ordering signal and the engine's
    "did the task touch what it said it would" check cannot drift apart.

    Only the **declaration clause** is read — everything after the last ` — ` that
    introduces a backtick span. A description legitimately quotes paths, symbols and
    identifiers that the task does not write: `robots.txt` in a task about respecting it,
    `data-model.md` in a task that implements it, `Citation.id` naming a field. Scanning
    the whole row turned each of those into a file the task must create, which rejected
    valid work with "declared output(s) not touched" and invented file conflicts between
    tasks that merely mentioned the same noun. A row with no declaration clause declares
    nothing, which is the correct reading of `[intent:verify]` rows that inspect without
    writing.
    """
    clause = declaration_clause(text) or ""
    return [raw.strip() for raw in _PATH_RE.findall(clause) if _looks_like_path(raw.strip())]


def task_intent(text: str) -> str:
    match = _INTENT_RE.search(_BACKTICK_RE.sub("", text))
    return match.group("intent") if match else "change"


def task_rows(text: str) -> list[tuple[str, bool, str]]:
    """Canonical `(id, done, full row)` parser shared by execution and analysis.

    Held rows (⏸/⛔) ARE returned; a caller that dispatches filters with
    `parse_rows(text)[i].held`. They used to be dropped by accident — the id regex could
    not see past the glyph.
    """
    return [(r.task_id, r.done, r.line) for r in parse_rows(text)]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def input_digest(rel: str, text: str) -> str:
    """What `built_from` records for one input."""
    return graph_fingerprint(text) if rel.endswith("tasks.md") else sha256_text(text)


def refresh_task_state(project_root: Path, graph: Graph) -> Graph:
    """Overlay live checkbox and held state from each tasks.md onto its task nodes.

    The fingerprint deliberately ignores that state (DK-OS item 19: every tick used to
    stale the graph, so swarm, advise and dkd refused after any run). Ignoring it without
    reading it live would schedule ticked tasks again.

    An unreadable file — missing, or no longer UTF-8 — is skipped here; `staleness`
    reports it, so no planner answers from it. A duplicated id takes its FIRST row, the
    one `parse_tasks` built the node from (it reports the rest as GRAPH-DUP-ID).
    """
    root = Path(project_root)
    index = {n.id: n for n in graph.nodes if n.type == "task"}
    for rel in graph.built_from:
        if not rel.endswith("tasks.md"):
            continue
        try:
            text = (root / rel).read_text()
        except (OSError, UnicodeDecodeError):
            continue
        feature = Path(rel).parent.name
        seen: set[str] = set()
        for row in parse_rows(text):
            if row.task_id in seen:
                continue
            seen.add(row.task_id)
            node = index.get(f"task:{feature}/{row.task_id}")
            if node is None:
                continue
            node.attrs["done"] = row.done
            if row.held:
                node.attrs["status"] = row.status
            else:
                node.attrs.pop("status", None)
    return graph


def _strip_markers_outside_backticks(text: str, *patterns: re.Pattern) -> str:
    """Apply each marker-stripping `pattern` to `text`, leaving backtick spans untouched.

    A description legitimately quotes its own marker syntax — `` `[kind:docs]` `` in a
    task about the marker grammar itself — and that quoted text is not structure.
    """
    parts = _CODE_SPAN_RE.split(text)  # odd indexes are backtick spans: content, untouched
    for i in range(0, len(parts), 2):
        for pattern in patterns:
            parts[i] = pattern.sub("", parts[i])
    return "".join(parts)


def parse_tasks(text: str, *, feature: str) -> tuple[list[Node], list[Edge], list[Diagnostic]]:
    """One feature's tasks.md into nodes and edges.

    Deliberately tolerant: a row without a `Tnnn` is prose, not a malformed task, and the
    template's own Task Format example is exactly that. Erroring on it would make the
    shipped template unparseable.
    """
    nodes: list[Node] = []
    edges: list[Edge] = []
    diags: list[Diagnostic] = []
    phase = ""
    phase_order: list[str] = []
    phase_tasks: dict[str, list[str]] = {}
    #: file -> [task ids that WRITE it]. Two writers of one file conflict.
    writers: dict[str, list[str]] = {}
    seen: set[str] = set()

    # `str.strip()` on a line does not remove a leading byte-order mark, so a `.md` saved
    # with one would fail to match the FIRST row's `- [ ]` and T001 would silently vanish
    # (`fingerprint.parse_rows` already strips this; this loop calls `match_row` per line
    # directly, so it needs its own strip).
    text = text.lstrip("﻿")

    for line, continuation in logical_lines(text):
        phase_match = _PHASE_RE.match(line)
        if phase_match:
            phase = (phase_match.group("label") or "").strip()
            if phase not in phase_order:
                phase_order.append(phase)
                phase_tasks[phase] = []
            continue

        hit = match_row(line)
        if hit is None:
            continue
        done, status, rest = hit
        if continuation:
            rest = f"{rest} {continuation}"  # a wrapped row is one row (#267)
        id_match = _ID_RE.match(rest)
        if not id_match:
            # A suffixed id (T033a) is not valid, but the failure should name the row
            # rather than later reading as a missing dependency on a task that is visibly
            # in the file. Kept distinct from the generic "not a task" skip so the row is
            # called out, not silently dropped and then misattributed (issue #33).
            suffix_match = _SUFFIXED_ID_RE.match(rest)
            if suffix_match:
                diags.append(Diagnostic(
                    "error", "GRAPH-TASK-ID-SUFFIX",
                    f"{suffix_match.group('id')} is not a valid task id — ids are `T` plus "
                    f"digits (renumber, or append), and the row is being skipped",
                    [f"task:{feature}/{suffix_match.group('id')}"],
                ))
            continue
        task_id = id_match.group("id")
        node_id = f"task:{feature}/{task_id}"

        if node_id in seen:
            diags.append(Diagnostic("error", "GRAPH-DUP-ID",
                                    f"{task_id} appears more than once in {feature}", [node_id]))
            continue
        seen.add(node_id)
        phase_tasks.setdefault(phase, []).append(node_id)
        if phase not in phase_order:
            phase_order.append(phase)

        # WHY PADDING IS WORTH A DIAGNOSTIC. `tasks-template.md` has always said the ids
        # are zero-padded and that the padding is load-bearing, and nothing checked — so
        # live spec 002 uses T1..T39. The ledger no longer cares (task state moved off the
        # `T0XX:` commit-subject prefix), but two conventions in one repo is how `T1` and
        # `T10` sort next to each other and how a `grep T1` finds nineteen tasks. Reported
        # as `info`, once per file: it is a consistency defect, not a broken graph.
        if len(task_id) < 4 and not any(d.code == "GRAPH-TASK-ID" for d in diags):
            diags.append(Diagnostic(
                "info", "GRAPH-TASK-ID",
                f"{feature}: task ids are not zero-padded ({task_id}); "
                "the template specifies T001, T002, …",
                [node_id],
            ))

        # Markers are searched OUTSIDE backtick spans, so a body quoting `[needs:...]` in
        # its own documentation is not read as a dependency.
        markerless = _BACKTICK_RE.sub("", rest)
        needs = []
        needs_match = _NEEDS_RE.search(markerless)
        if needs_match:
            needs = [n.strip() for n in needs_match.group("ids").split(",") if n.strip()]

        story = _STORY_RE.search(markerless)
        model = _MODEL_RE.search(markerless)

        # The LABEL is built from `rest`, not from `markerless`. Markers are stripped
        # because they are structure, but backtick spans are not: a description like
        # "Add `work_item` table" loses its subject if the inline code goes, and the
        # label is the only thing a human reads in a wave plan. Only the trailing
        # `— path` clause is dropped, because the path is already a node.
        # Backtick-guarded: `_ROUTING_MARKER_RE` covers `[needs:]`/`[model:]`/
        # `[model-auto:]`/`[reviewer:]`/`[kind:]`; `[P]`/`[US…]`/`[intent:]` are dkd's own
        # markers and stay separate. All are stripped only OUTSIDE backtick spans, so a
        # description that quotes its own marker syntax keeps it verbatim.
        description = _strip_markers_outside_backticks(
            rest, _PARALLEL_RE, _STORY_RE, _INTENT_RE, _ROUTING_MARKER_RE,
        )
        description = _ID_RE.sub("", description)
        description = re.split(r"\s+[—–]\s+`", description)[0]
        # Dashes and spaces only: stripping backticks too ate the OPENING backtick of a
        # label that starts with code (`` `foo` does x `` became "foo` does x").
        description = description.strip(" —-–").strip()

        nodes.append(Node(
            id=node_id,
            type="task",
            label=description[:200],
            attrs={
                "feature": feature,
                "task_id": task_id,
                "done": done,
                "parallel": bool(_PARALLEL_RE.search(markerless)),
                "phase": phase,
                "intent": task_intent(rest),
                **({"story": story.group("story")} if story else {}),
                **({"model": model.group("alias")} if model else {}),
                **({"status": status} if status in HELD and not done else {}),
            },
        ))

        for dep in needs:
            edges.append(Edge(node_id, f"task:{feature}/{dep}", "depends-on", "declared"))

        for path in declared_paths(rest):
            file_id = f"file:{path}"
            edges.append(Edge(node_id, file_id, "touches-file", "declared"))
            nodes.append(Node(id=file_id, type="file", label=path))
            writers.setdefault(path, []).append(node_id)

    # THE INFERRED HALF. Two tasks that write the same file cannot share a wave, whatever
    # `[P]` claims. This is what turns `[P]` from a promise into a checked claim, and it
    # is the only ordering signal available in a task list with no `[needs:]` at all.
    for path, task_ids in writers.items():
        if len(task_ids) < 2:
            continue
        for i, a in enumerate(task_ids):
            for b in task_ids[i + 1:]:
                edges.append(Edge(a, b, "conflicts-with", "inferred", why=f"both write {path}"))

    # Phase order is executable structure, not prose advice: every task in a phase waits
    # for the immediately preceding non-empty phase. This makes gates chained by
    # construction and keeps the wave planner from starting a later phase early.
    previous: list[str] = []
    for phase_name in phase_order:
        current = phase_tasks.get(phase_name, [])
        if previous and current:
            for task_id in current:
                for prerequisite in previous:
                    edges.append(Edge(task_id, prerequisite, "depends-on", "inferred",
                                      why=f"phase order: {phase_name}"))
        if current:
            previous = current

    # Dependencies pointing at tasks that do not exist. The old prose section could say
    # anything; a declared edge can be checked.
    known = {n.id for n in nodes if n.type == "task"}
    for e in edges:
        if e.type == "depends-on" and e.to not in known:
            diags.append(Diagnostic(
                "error", "GRAPH-MISSING-DEP",
                f"{e.frm.split('/')[-1]} needs {e.to.split('/')[-1]}, which is not in {feature}",
                [e.frm, e.to],
            ))

    return nodes, edges, diags


def build_graph(project_root: Path, *, feature: str | None = None) -> Graph:
    """Walk `.dk/specs/*/tasks.md` and produce the graph.

    A pure function of its inputs, which is what makes `built_from` meaningful and what
    lets `--check` in CI compare a rebuild against the committed file.
    """
    root = Path(project_root)
    graph = Graph()
    specs = sorted((root / ".dk" / "specs").glob("*/tasks.md"))

    if feature:
        specs = [p for p in specs if p.parent.name == feature]

    node_ids: set[str] = set()

    def add_node(node: Node) -> None:
        if node.id not in node_ids:
            node_ids.add(node.id)
            graph.nodes.append(node)

    edge_keys: set[tuple] = set()

    def add_edge(edge: Edge) -> None:
        if edge.key() not in edge_keys:
            edge_keys.add(edge.key())
            graph.edges.append(edge)

    for tasks_path in specs:
        feature_name = tasks_path.parent.name
        text = tasks_path.read_text()
        rel = tasks_path.relative_to(root).as_posix()
        graph.built_from[rel] = input_digest(rel, text)

        add_node(Node(id=f"feature:{feature_name}", type="feature", label=feature_name))

        nodes, edges, diags = parse_tasks(text, feature=feature_name)
        for n in nodes:
            add_node(n)
            if n.type == "task":
                add_edge(Edge(n.id, f"feature:{feature_name}", "belongs-to", "inferred"))
        for e in edges:
            add_edge(e)
        graph.diagnostics.extend(diags)

    from dkify.graph.triage import add_triage, parse_triage, TriageError
    for path in sorted((root / ".dk/triage").glob("*.yaml")):
        rel = path.relative_to(root).as_posix()
        text = path.read_text()
        graph.built_from[rel] = sha256_text(text)
        try:
            add_triage(graph, parse_triage(text), rel)
        except TriageError as exc:
            graph.diagnostics.append(Diagnostic("error", "TRIAGE-INVALID", f"{rel}: {exc}"))

    for cycle in graph.cycles():
        graph.diagnostics.append(Diagnostic(
            "error", "GRAPH-CYCLE",
            "dependency cycle: " + " -> ".join(c.split("/")[-1] for c in cycle),
            cycle,
        ))

    tasks = graph.of_type("task")
    orphans = graph.orphans()
    if tasks and len(orphans) > len(tasks) * 0.5:
        # Said out loud, because a wave plan built from a graph that knows almost nothing
        # is a guess wearing a topological sort's clothes.
        graph.diagnostics.append(Diagnostic(
            "warn", "GRAPH-SPARSE",
            f"{len(orphans)} of {len(tasks)} tasks declare neither a file nor a dependency; "
            f"ordering is mostly unconstrained",
        ))

    return graph


def graph_path(project_root: Path) -> Path:
    return Path(project_root) / GRAPH_REL


def save_graph(project_root: Path, graph: Graph) -> Path:
    path = graph_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph.to_dict(), indent=2) + "\n")
    return path


def load_graph(project_root: Path) -> Graph | None:
    try:
        graph = Graph.from_dict(json.loads(graph_path(project_root).read_text()))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError):
        return None
    return refresh_task_state(project_root, graph)


def staleness(project_root: Path, graph: Graph) -> list[str]:
    """Inputs that have changed since the graph was built."""
    root = Path(project_root)
    stale = []
    for rel, digest in graph.built_from.items():
        path = root / rel
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            # Missing or no longer UTF-8: either way the graph cannot vouch for it.
            stale.append(rel)
            continue
        # Deliberately NOT accepting the raw sha older graphs recorded: the parser changed
        # (held rows, dotfile writes — GRAPH_PARSER), so an old graph of identical text is
        # genuinely out of date. It reads as stale once; `dkify graph build` fixes it.
        if digest != input_digest(rel, text):
            stale.append(rel)
    # A tasks.md that did not exist when the graph was built is also staleness.
    for path in sorted((root / ".dk" / "specs").glob("*/tasks.md")):
        rel = path.relative_to(root).as_posix()
        if rel not in graph.built_from:
            stale.append(rel)
    for path in sorted((root / ".dk/triage").glob("*.yaml")):
        rel = path.relative_to(root).as_posix()
        if rel not in graph.built_from:
            stale.append(rel)
    return sorted(set(stale))
