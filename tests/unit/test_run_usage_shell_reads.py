"""Parity of the native shell-read classifier with dkify#537, and `files_read`. [NOLOG]"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from run_usage import shell_reads as sr  # noqa: E402

DOC = json.loads((REPO / "tests/fixtures/shell-reads/pr537-vectors.json").read_text())
VECTORS = DOC["vectors"]

# #537's tests/test_shell_reads.py at 2a80cc75: ACCEPTED 35, QUIET 9, REFUSED 34,
# UNCLASSIFIED_WITH_READS 2, the unknown-command list 5, the no-cwd cases 2 and the
# only-names test 1.
SOURCE_CASE_COUNT = 35 + 9 + 34 + 2 + 5 + 2 + 1


def _expected(v):
    e = v["expected"]
    return sr.ShellReads(
        tuple((p, None if s is None else tuple(s)) for p, s in e["reads"]),
        tuple(e["partial"]),
        e["classified"],
    )


def test_the_vector_count_matches_the_source_test():
    assert SOURCE_CASE_COUNT == 88
    assert len(VECTORS) == SOURCE_CASE_COUNT
    assert DOC["cwd"] == "/repo/wt/T001"


@pytest.mark.parametrize("v", VECTORS, ids=[f"{v['table']}:{v['command'][:40]!r}" for v in VECTORS])
def test_parity_with_pr537(v):
    got = sr.shell_reads(v["command"], cwd=v["cwd"]) if v["cwd"] else sr.shell_reads(v["command"])
    assert got == _expected(v)


def test_files_read_unions_drops_spans_and_counts_once():
    calls = [
        sr.ToolCall("Read", read="/a.py", span=(1, 5)),
        sr.ToolCall("Read", read="/a.py", span=None),
        sr.ToolCall("Bash", shell=True, shell_reads=(("/b.py", (1, 9)), ("/a.py", None)), classified=True),
        sr.ToolCall("Bash", shell=True, shell_partial=("/c.py", "/b.py")),
        sr.ToolCall("Grep"),
    ]
    assert sr.files_read(calls) == frozenset({"/a.py", "/b.py", "/c.py"})
    assert sr.files_read(iter(calls)) == frozenset({"/a.py", "/b.py", "/c.py"})
    assert sr.files_read([]) == frozenset()


def test_only_names_paths_and_integers_leave():
    secret = "FILE-CONTENT-NEVER-LEAVES"
    w = "/repo/wt/T001"
    found = sr.shell_reads(
        f"cat src/a.ts | grep -n '{secret}' # {secret}\nsed -n '1,9p' src/b.ts | grep {secret}", cwd=w
    )
    assert secret not in repr(found)
    assert found == sr.ShellReads((), (f"{w}/src/a.ts", f"{w}/src/b.ts"), True)
