"""Fixtures for the ops runtime.

Two things every test here needs.

**Imports.** `ops` itself, `dk_runtime` (the vendored base, for parity with the other packs)
and `dk_runtime` — the last one because `ops.facts` reads the ledger it writes back through
`dk_runtime.facts`, exactly as the deck and audit packs read theirs. The pack bootstraps
`.dk/shared` onto `sys.path` itself for the CLI; doing it here as well keeps a collection error
from being mistaken for a bug in that bootstrap.

**A ledger directory.** The CSV ledgers are the pack's only input, so almost every test needs
a directory of them. `ledger_dir` builds one under `tmp_path` with all three files present and
empty, then lets a test fill in the one it cares about. Present-and-empty is the deliberate
default: a test about vendors should not accidentally exercise the missing-insurance-ledger
path and pass for the wrong reason.
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import pytest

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
for _p in (_TESTS, _RUNTIME, _REPO / ".dk" / "runtime-base", _REPO / ".dk" / "shared"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

REPO = _REPO


@pytest.fixture(autouse=True)
def _clear_ledger_cache():
    """`dk_runtime.facts` caches parsed JSON by path, and these tests rewrite the same
    `tmp_path/facts.json` more than once. No test inherits another's parse."""
    from dk_runtime import facts as facts_ledger

    facts_ledger.cache_clear()
    yield
    facts_ledger.cache_clear()


@pytest.fixture
def ledger_dir(tmp_path):
    """A directory of ops CSV ledgers. Returns a writer; the directory is `writer.path`.

        write("vendors", [{"vendor": "A", "status": "active", ...}])
        write("insurance", raw="not,a,ledger\\n")     # malformed-header tests
        write("entities", absent=True)                 # the file is not there at all

    Rows are dicts keyed by column name; anything omitted is written as an empty cell, which
    is what a half-filled hand-edited ledger actually looks like. Every fixture file gets a
    `#` comment preamble because every real ledger has one — a reader that only worked on a
    bare header would pass here and fail against the committed files.
    """
    from ops import ledgers

    d = tmp_path / "ledgers"
    d.mkdir()

    def write(name: str, rows=None, *, raw: str | None = None, columns=None,
              absent: bool = False) -> Path:
        path = d / ledgers.SPECS[name].filename
        if absent:
            if path.exists():
                path.unlink()
            return path
        if raw is not None:
            path.write_text(raw)
            return path
        cols = list(columns) if columns is not None else list(ledgers.SPECS[name].columns)
        buf = io.StringIO()
        buf.write(f"# fixture {name} ledger\n#\n")
        writer = csv.DictWriter(buf, fieldnames=cols)
        writer.writeheader()
        for row in rows or []:
            writer.writerow({c: row.get(c, "") for c in cols})
        path.write_text(buf.getvalue())
        return path

    write.path = d                                   # type: ignore[attr-defined]
    for _name in ledgers.SPECS:
        write(_name, [])
    return write


@pytest.fixture
def wired(ledger_dir, tmp_path, monkeypatch):
    """Point the whole pack at the fixture ledgers and a temp facts path.

    `ops.facts` and `ops.__main__` reach their paths through the `config` MODULE rather than
    through names imported from it, precisely so this fixture can redirect them in one place.
    """
    from ops import config as config_mod

    facts = tmp_path / "facts.json"
    monkeypatch.setattr(config_mod, "ledgers_dir", lambda: ledger_dir.path)
    monkeypatch.setattr(config_mod, "facts_path", lambda: facts)
    ledger_dir.facts = facts                         # type: ignore[attr-defined]
    return ledger_dir
