"""Drawing the graph — mermaid for PRs and docs, DOT for anything that wants graphviz.

Rendered from the same model the planners read, so a picture cannot disagree with the
plan. That was the failure mode of the prose "Dependencies & Execution Order" section:
it was written by hand, read by a grep, and drifted from both.
"""

from __future__ import annotations

from dkify.graph.model import Graph

_MERMAID_ESCAPE = str.maketrans({'"': "'", "\n": " "})


def _short(node_id: str) -> str:
    """`task:003-auth/T012` -> `T012`. Ids are unique; labels should be readable."""
    return node_id.split("/")[-1].split(":")[-1]


def _safe(node_id: str) -> str:
    return node_id.replace(":", "_").replace("/", "_").replace(".", "_").replace("-", "_")


def to_mermaid(graph: Graph, *, feature: str | None = None, show_files: bool = False) -> str:
    """A flowchart of the task DAG.

    Files are off by default: a real feature touches dozens, and a diagram with a node per
    file is unreadable in exactly the place a diagram is supposed to help. `conflicts-with`
    is drawn instead, which is the fact the file nodes existed to establish.
    """
    tasks = [
        n for n in graph.of_type("task")
        if feature is None or n.attrs.get("feature") == feature
    ]
    ids = {n.id for n in tasks}

    lines = ["flowchart TD"]
    for n in tasks:
        label = _short(n.id)
        if n.label:
            label += ": " + n.label[:48].translate(_MERMAID_ESCAPE)
        shape = f'["{label}"]' if not n.attrs.get("done") else f'(["{label}"])'
        lines.append(f"    {_safe(n.id)}{shape}")

    for e in graph.edges:
        if e.frm not in ids:
            continue
        if e.type == "depends-on" and e.to in ids:
            # Arrow points the way work FLOWS, which is the opposite of the way the
            # dependency points. A reader follows the arrows to read an order.
            lines.append(f"    {_safe(e.to)} --> {_safe(e.frm)}")
        elif e.type == "conflicts-with" and e.to in ids:
            lines.append(f"    {_safe(e.frm)} -.->|same file| {_safe(e.to)}")
        elif e.type == "touches-file" and show_files:
            # The FULL path, not `_short`. Several directories hold an `index.ts`, and a
            # file node labelled `index.ts` tells a reader nothing about which one.
            path = e.to.removeprefix("file:")
            lines.append(f'    {_safe(e.frm)} --> {_safe(e.to)}["{path}"]')

    done = [n for n in tasks if n.attrs.get("done")]
    if done:
        lines.append("    classDef complete fill:#e8f5e9,stroke:#66bb6a;")
        lines.append("    class " + ",".join(_safe(n.id) for n in done) + " complete;")
    return "\n".join(lines)


def to_dot(graph: Graph, *, feature: str | None = None) -> str:
    tasks = [
        n for n in graph.of_type("task")
        if feature is None or n.attrs.get("feature") == feature
    ]
    ids = {n.id for n in tasks}
    lines = ["digraph dk {", "  rankdir=TB;", '  node [shape=box, fontname="Helvetica"];']
    for n in tasks:
        style = ', style=filled, fillcolor="#e8f5e9"' if n.attrs.get("done") else ""
        lines.append(f'  "{_short(n.id)}" [label="{_short(n.id)}"{style}];')
    for e in graph.edges:
        if e.frm not in ids or e.to not in ids:
            continue
        if e.type == "depends-on":
            lines.append(f'  "{_short(e.to)}" -> "{_short(e.frm)}";')
        elif e.type == "conflicts-with":
            lines.append(f'  "{_short(e.frm)}" -> "{_short(e.to)}" [style=dashed, dir=none, label="same file"];')
    lines.append("}")
    return "\n".join(lines)


def waves_table(graph: Graph, waves: list[list[str]]) -> list[tuple[str, str, str]]:
    """`(wave, tasks, why this wave stops here)` — the explanation a plan owes its reader."""
    rows = []
    for i, wave in enumerate(waves, 1):
        names = ", ".join(_short(t) for t in wave)
        reasons = []
        blocked_by_conflict = {
            _short(other)
            for t in wave
            for other in graph.conflicts(t)
            if other not in wave
        }
        if blocked_by_conflict:
            reasons.append(f"file conflict with {', '.join(sorted(blocked_by_conflict))}")
        rows.append((str(i), names, "; ".join(reasons)))
    return rows
