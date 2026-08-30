"""[TYPED] Repo-root resolution that does not count directory levels.

**The defect this exists to prevent, caught during the move.** Six modules resolved the repo
root as `Path(__file__).resolve().parents[3]` — correct while a pack lived at
`.dk-<slug>/runtime/tests/`, and wrong the moment it moved to `.dk/packs/<slug>/runtime/tests/`,
which is one level deeper. Four tests failed immediately; that was the lucky half. The same
expression in `.dk/packs/cf/runtime/cf/fullaudit.py` computes where `.dk/shared` is, and a wrong
answer there is an `ImportError` at CLI start, not a red test.

Counting levels encodes the layout into every file that needs the root. Looking for a marker
encodes it in one, and a layout change stops being a sweep.
"""
from __future__ import annotations

from pathlib import Path

__all__ = ["repo_root", "RepoRootNotFound"]

#: What makes a directory the repo root. `.dk/config.yaml` rather than `.dk/` alone, because a
#: pack now lives *under* `.dk/` and a bare-directory check would match one level too deep.
_MARKERS = (Path(".dk") / "config.yaml", Path(".git"))


class RepoRootNotFound(RuntimeError):
    """No repo root above the starting point.

    Raised rather than falling back to the CWD or to a guessed parent. A root that is quietly
    wrong sends every path derived from it somewhere plausible — which is how a test suite
    writes into the wrong tree, or a reader reports a file absent that is sitting right there.
    """


def repo_root(start: object | None = None) -> Path:
    """The repo root above `start` (a path or `__file__`), or above this module.

    Walks up looking for `.dk/config.yaml` or `.git`. Never counts levels, so it is unaffected
    by how deeply the caller happens to sit — which is the whole point.
    """
    here = Path(str(start)).resolve() if start is not None else Path(__file__).resolve()
    for parent in [here, *here.parents]:
        if any((parent / m).exists() for m in _MARKERS):
            return parent
    raise RepoRootNotFound(
        f"no `.dk/config.yaml` or `.git` above {here} — this is not inside a dkify project, or "
        f"the project root is missing its config"
    )
