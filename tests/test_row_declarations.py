"""dkd duplicates the declaration-clause rule (it cannot import dkify at runtime).
This pins the two copies together: dkd must read the same clause the graph reads."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from dkify.graph.build import declaration_clause

SRC = Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src"
if importlib.util.find_spec("dkd") is None:
    sys.path.insert(0, str(SRC))
dkd_tasks = pytest.importorskip("dkd.tasks")

_SPAN = re.compile(r"`([^`\n]+)`")

ROWS = [
    "T010 Write CONTRIBUTING.md: run `setup-runtime.sh`, then `mypy --strict` — `CONTRIBUTING.md`",
    "T011 Add `work_item` table — `src/db/schema.ts`, `src/db/client.ts`",
    "T012 Explain the — dash inside prose — `docs/a.md`",
    "T013 Old style -- `legacy/a.py`",
    "T014 En dash – `src/en.py`",
    "T015 Verify `robots.txt` handling with no declaration",
    "T016 No spans at all",
]


@pytest.mark.parametrize("row", ROWS)
def test_dkd_reads_the_same_declaration_clause_as_the_graph(row):
    clause = declaration_clause(row)
    expected = tuple(_SPAN.findall(clause if clause is not None else row))
    assert dkd_tasks._declared_spans(row) == expected
