"""Shared pytest fixtures for the cap runtime.

The engine is pure — it reads scenario JSON and computes; it opens no database, writes no
files, and reaches no network. That is the main reason it was ported rather than depended on,
and it is why this conftest only has to set up imports.
"""
from __future__ import annotations

import sys
from pathlib import Path

_TESTS = Path(__file__).resolve().parent
_RUNTIME = _TESTS.parent
# The repo root, found by walking up for `.dk/config.yaml` rather than counting levels. It was
# `_REPO = _RUNTIME.parent.parent`, which was the repo root while this pack sat at `.dk-<slug>/runtime/tests/` and became
# `.dk/packs/` the moment the pack moved one level deeper — so every path built on it resolved
# inside the tree it was meant to be above (`.dk/packs/.dk/packs/ops/ledgers/vendors.csv`).
def _find_repo_root(start):
    for parent in [start, *start.parents]:
        if (parent / ".dk" / "config.yaml").exists():
            return parent
    raise RuntimeError(f"no .dk/config.yaml above {start}")


_REPO = _find_repo_root(Path(__file__).resolve())
for p in (_TESTS, _RUNTIME, _REPO / ".dk" / "runtime-base"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
