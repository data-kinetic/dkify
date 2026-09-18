"""`dk-graph` — the harness's dependency model.

WHY THIS EXISTS

Every planning decision in this harness was made by pattern-matching prose.

  * `dk-swarm` computed its parallel waves by grepping tasks.md for the word "schema"
    and then reading a PROSE section called "Dependencies & Execution Order".
  * `dk-stage` grouped tasks by heuristic, with "aim for 4-7 stages" as the rule.
  * `tasks.md` had no dependency field at all.
  * `stage-status.md` was parsed by LLM eyeball, even though `read-stage-status.sh` exists
    to emit JSON and nothing ever called it.
  * mesh handoffs were matched by full-text substring scan of every file.

So there was no machine-readable dependency model anywhere, and every consumer
re-derived one — badly, differently, and privately. `dk-graph` is that model, built once
and read by all of them.

WHAT MAKES THE PARALLELISM SOUND

Two edge kinds, from two sources already in the file:

  `[needs:T004,T007]`  — a DECLARED dependency. New grammar, optional.
  `` `src/auth/mw.ts` `` — the backtick paths the template has always asked for, which
                           `dkd/tasks.py` already parses. Two tasks that write the same
                           file cannot share a wave regardless of `[P]`.

The second is what turns `[P]` from a promise into a checked claim. A task list with no
`[needs:]` at all still gets a graph — file-conflict edges only — and the build says so
rather than pretending the ordering is known.

EVERY EDGE CARRIES ITS SOURCE. `declared` is what a human wrote; `inferred` is what
dkify worked out. A user looking at a wave plan can see which constraints are theirs.
"""

from dkify.graph.model import (
    SCHEMA,
    Diagnostic,
    Edge,
    EdgeType,
    Graph,
    Node,
    NodeType,
)
from dkify.graph.build import GRAPH_REL, build_graph, load_graph, save_graph, staleness

__all__ = [
    "GRAPH_REL",
    "SCHEMA",
    "Diagnostic",
    "Edge",
    "EdgeType",
    "Graph",
    "Node",
    "NodeType",
    "build_graph",
    "load_graph",
    "save_graph",
    "staleness",
]
