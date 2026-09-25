"""`dk.graph.v1` — nodes, edges, and the queries that make them worth building."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Literal

from dkify.graph.fingerprint import HELD

SCHEMA = "dk.graph.v1"

NodeType = Literal[
    "project", "feature", "stage", "task", "file", "decision", "tag", "run", "handoff",
    "issue", "intent", "batch"
]

EdgeType = Literal[
    "depends-on",      # A cannot start until B is done. Declared or inferred.
    "blocked-by",      # A is waiting on something outside the graph's control
    "touches-file",    # A reads or writes this file
    "conflicts-with",  # A and B write the same file, so they cannot share a wave
    "activates-tag",
    "supersedes",
    "belongs-to",      # task -> stage, stage -> feature, feature -> project
    "handoff-to",      # project -> project, via the mesh
]

Source = Literal["declared", "inferred"]


@dataclass
class Node:
    id: str
    type: NodeType
    label: str = ""
    attrs: dict = field(default_factory=dict)


@dataclass
class Edge:
    frm: str
    to: str
    type: EdgeType
    #: `declared` is what a human wrote; `inferred` is what dkify worked out. Recorded
    #: per edge so a wave plan can be explained rather than merely asserted.
    source: Source = "declared"
    why: str = ""

    def key(self) -> tuple:
        return (self.frm, self.to, self.type)


@dataclass
class Diagnostic:
    level: Literal["error", "warn", "info"]
    code: str
    message: str
    nodes: list[str] = field(default_factory=list)


@dataclass
class Graph:
    schema: str = SCHEMA
    scope: str = "project"
    #: `path -> sha256`. Staleness is computed against these rather than mtimes, because
    #: git does not preserve mtimes across a clone and a graph that silently answers from
    #: stale input is exactly how the heuristics it replaces fail.
    built_from: dict[str, str] = field(default_factory=dict)
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    # ---------- indexing ----------

    def node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def of_type(self, type_: NodeType) -> list[Node]:
        return [n for n in self.nodes if n.type == type_]

    def out(self, node_id: str, type_: EdgeType | None = None) -> list[Edge]:
        return [e for e in self.edges if e.frm == node_id and (type_ is None or e.type == type_)]

    def into(self, node_id: str, type_: EdgeType | None = None) -> list[Edge]:
        return [e for e in self.edges if e.to == node_id and (type_ is None or e.type == type_)]

    # ---------- queries ----------

    def dependencies(self, node_id: str) -> set[str]:
        return {e.to for e in self.out(node_id, "depends-on")}

    def conflicts(self, node_id: str) -> set[str]:
        """Symmetric — `conflicts-with` is stored once but means both ways."""
        return {e.to for e in self.out(node_id, "conflicts-with")} | {
            e.frm for e in self.into(node_id, "conflicts-with")
        }

    def cycles(self) -> list[list[str]]:
        """Every dependency cycle, as a list of node ids in cycle order.

        `dk-analyze` currently audits consistency by reading three markdown files and
        forming an opinion. A cycle is the one class of inconsistency that can be decided
        rather than judged, so it should be decided.
        """
        adj = defaultdict(set)
        for e in self.edges:
            if e.type == "depends-on":
                adj[e.frm].add(e.to)

        found: list[list[str]] = []
        seen_cycles: set[frozenset] = set()
        WHITE, GREY, BLACK = 0, 1, 2
        colour: dict[str, int] = defaultdict(int)

        # Iterative depth-first search, visiting in exactly the order the recursive one
        # did: a long `depends-on` chain must not hit Python's recursion limit (#402).
        for start in sorted(adj):
            if colour[start] != WHITE:
                continue
            stack: list[str] = [start]
            frames = [iter(sorted(adj[start]))]
            colour[start] = GREY
            while frames:
                nxt = next(frames[-1], None)
                if nxt is None:
                    frames.pop()
                    colour[stack.pop()] = BLACK
                elif colour[nxt] == GREY:
                    cycle = stack[stack.index(nxt):]
                    fingerprint = frozenset(cycle)
                    if fingerprint not in seen_cycles:
                        seen_cycles.add(fingerprint)
                        found.append(cycle + [nxt])
                elif colour[nxt] == WHITE:
                    colour[nxt] = GREY
                    stack.append(nxt)
                    frames.append(iter(sorted(adj[nxt])))
        return found

    def waves(self, *, feature: str | None = None, max_size: int | None = None) -> list[list[str]]:
        """Topological levels, split so that no wave contains a file conflict.

        THIS REPLACES the grep planner: `dk-swarm` finds schema tasks by searching for the
        word "schema", pulls them forward, and reads the rest of its ordering out of a
        prose paragraph. Here a wave is a set of tasks whose dependencies are all already
        satisfied AND which do not write the same files as each other.

        A cycle makes ordering undefined, so this returns nothing and the caller reports
        the cycle — guessing a wave plan out of a contradictory graph would be worse than
        saying it cannot be done.
        """
        if max_size is not None and max_size < 1:
            raise ValueError("max_size must be positive")
        if self.cycles():
            return []

        tasks = [
            n.id for n in self.of_type("task")
            if not n.attrs.get("done")
            # Held (⏸ deferred / ⛔ blocked) rows are neither pending nor satisfied: they
            # never run, and anything that needs them waits.
            and n.attrs.get("status") not in HELD
            and (feature is None or n.attrs.get("feature") == feature)
        ]
        pending = set(tasks)
        satisfied: set[str] = {
            n.id for n in self.of_type("task") if n.attrs.get("done")
        }

        out: list[list[str]] = []
        while pending:
            ready = sorted(t for t in pending if self.dependencies(t) <= satisfied | (set(tasks) - pending))
            if not ready:
                # Missing or non-task prerequisites are blockers, never a final executable wave.
                break

            wave: list[str] = []
            for task in ready:
                if any(other in self.conflicts(task) for other in wave):
                    continue          # same file as something already in this wave
                if max_size is not None and len(wave) >= max_size:
                    break
                wave.append(task)

            out.append(wave)
            pending -= set(wave)
            satisfied |= set(wave)
        return out

    def blast_radius(self, path: str) -> list[str]:
        """Every task that touches this file, plus everything that depends on them.

        The question `dk-implement` should ask before starting a task and never does.
        """
        direct = {
            e.frm for e in self.into(f"file:{path}", "touches-file")
        }
        reached = set(direct)
        frontier = set(direct)
        while frontier:
            nxt = {e.frm for f in frontier for e in self.into(f, "depends-on")} - reached
            reached |= nxt
            frontier = nxt
        return sorted(reached)

    def critical_path(self) -> list[str]:
        """The longest dependency chain — what actually sets the schedule."""
        if self.cycles():
            return []
        memo: dict[str, list[str]] = {}

        def longest(root: str) -> list[str]:
            # Post-order without recursion (#402): a node is resolved once all of its
            # dependencies are, and the graph is acyclic here, so this terminates.
            pending = [root]
            while pending:
                node = pending[-1]
                if node in memo:
                    pending.pop()
                    continue
                deps = sorted(self.dependencies(node))
                missing = [d for d in deps if d not in memo]
                if missing:
                    pending.extend(reversed(missing))
                    continue
                best: list[str] = []
                for dep in deps:
                    if len(memo[dep]) > len(best):
                        best = memo[dep]
                memo[node] = [node] + best
                pending.pop()
            return memo[root]

        chains = [longest(n.id) for n in self.of_type("task")]
        return max(chains, key=len, default=[])

    def orphans(self) -> list[str]:
        """Tasks that declare no file and no dependency.

        Not an error — a task can legitimately be "read the docs". But a task list where
        MOST rows are orphans is one where the graph knows nothing, and the wave plan it
        produces is a guess wearing a topological sort's clothes.
        """
        out = []
        for n in self.of_type("task"):
            if not self.out(n.id, "touches-file") and not self.out(n.id, "depends-on"):
                out.append(n.id)
        return sorted(out)

    # ---------- derived views ----------

    def summary(self, *, waves: list[list[str]] | None = None,
                critical_path: list[str] | None = None) -> dict:
        """Counts a reader can show without walking the lists (`dk.graph.v1` `summary`)."""
        tasks = self.of_type("task")
        status = [
            "done" if n.attrs.get("done") else n.attrs.get("status") or "pending" for n in tasks
        ]
        levels = [d.level for d in self.diagnostics]
        waves = self.waves() if waves is None else waves
        critical_path = self.critical_path() if critical_path is None else critical_path
        return {
            "tasks": len(tasks),
            "done": status.count("done"),
            "pending": status.count("pending"),
            "deferred": status.count("deferred"),
            "blocked": status.count("blocked"),
            "edges": len(self.edges),
            "files": len(self.of_type("file")),
            "waves": len(waves),
            "critical_path_length": len(critical_path),
            "errors": levels.count("error"),
            "warnings": levels.count("warn"),
        }

    def summary_dict(self, *, max_nodes: int, max_edges: int) -> dict:
        """`dk.graph.v1` in `form: summary` — for a graph too large to send whole. Counts
        and the critical path; no node, edge or wave lists."""
        critical_path = self.critical_path()
        return {
            "schema": self.schema,
            "form": "summary",
            "scope": self.scope,
            "built_from": dict(sorted(self.built_from.items())),
            "critical_path": critical_path,
            "summary": self.summary(critical_path=critical_path),
            "max_nodes": max_nodes,
            "max_edges": max_edges,
        }

    # ---------- serialisation ----------

    def to_dict(self, *, derived: bool = False) -> dict:
        """The document `.dk/graph/graph.json` holds. `derived=True` adds the OPTIONAL
        computed fields of `dk.graph.v1` — `form`, `waves`, `critical_path`, `summary` —
        which the file itself leaves out: they depend on live checkbox state, and the
        file is compared byte-for-byte by `dkify graph build --check`. `from_dict`
        ignores them, so every existing reader keeps working."""
        out = self._to_dict()
        if derived:
            waves, critical_path = self.waves(), self.critical_path()
            out.update(form="full", waves=waves, critical_path=critical_path,
                       summary=self.summary(waves=waves, critical_path=critical_path))
        return out

    def _to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "scope": self.scope,
            "built_from": dict(sorted(self.built_from.items())),
            "nodes": [
                {"id": n.id, "type": n.type, "label": n.label, **({"attrs": n.attrs} if n.attrs else {})}
                for n in sorted(self.nodes, key=lambda n: n.id)
            ],
            "edges": [
                {"from": e.frm, "to": e.to, "type": e.type, "source": e.source,
                 **({"why": e.why} if e.why else {})}
                for e in sorted(self.edges, key=lambda e: (e.frm, e.type, e.to))
            ],
            "diagnostics": [
                {"level": d.level, "code": d.code, "message": d.message,
                 **({"nodes": d.nodes} if d.nodes else {})}
                for d in self.diagnostics
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Graph":
        return cls(
            schema=data.get("schema", SCHEMA),
            scope=data.get("scope", "project"),
            built_from=data.get("built_from") or {},
            nodes=[
                Node(id=n["id"], type=n["type"], label=n.get("label", ""), attrs=n.get("attrs") or {})
                for n in data.get("nodes") or []
            ],
            edges=[
                Edge(frm=e["from"], to=e["to"], type=e["type"],
                     source=e.get("source", "declared"), why=e.get("why", ""))
                for e in data.get("edges") or []
            ],
            diagnostics=[
                Diagnostic(level=d["level"], code=d["code"], message=d["message"],
                           nodes=d.get("nodes") or [])
                for d in data.get("diagnostics") or []
            ],
        )
