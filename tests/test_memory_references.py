"""Generated memory files reference only paths that exist in the project they land in. [NOLOG]

DKOSPLAT-66: dk-alchemy's memory audit counted 24 dangling path references in the four
memory files dkify generates (`issue-label-system.md` 20, `plane.md` 3, `mesh.md` 1). A
generated file is rewritten by every `dkify upgrade`, so the project cannot fix them; the
templates have to.

The predicate is dk-alchemy's (spec 080, `evidence/baseline-memory-refs.md`): every
backticked token that starts with a repository path prefix, minus tokens holding `*`, `<`
or `NNN`, with a trailing `/` or `.` stripped, is dangling when no file or directory by that
name exists. It runs against a freshly scaffolded project with every option that renders
one of these files switched on. A path that lives in ANOTHER repository is written
`<repo>:<path>` — it names where it lives, so it is not a claim about this tree.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify.scaffold.artifacts import GENERATED_MEMORY

#: dk-alchemy's prefixes, plus the other agent directories dkify renders into.
_PATH = re.compile(
    r"`((?:\.dk|\.github|docs|k8s|infra|scripts|src|grafana|\.gitops|_roadmap|templates"
    r"|\.claude|packages|\.goose|\.codex|\.agents|tests)/[A-Za-z0-9_./-]+)`")

#: Everything that renders a generated memory file: mesh.md needs mesh, plane.md Plane.
_EVERYTHING_ON = ("--plane", "--plane-agent", "claude", "--mesh-mode", "on-git",
                  "--mesh-tag", "demo")


def dangling(text: str, root: Path) -> list[tuple[int, str]]:
    """`(line, path)` for each backticked repository path that does not exist under `root`."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for token in _PATH.findall(line):
            if any(c in token for c in ("*", "<", "NNN")):
                continue
            token = token.rstrip("/.")
            if not (root / token).exists():
                found.append((n, token))
    return found


@pytest.fixture
def _project(scaffold_factory):
    """A fresh full-profile scaffold with every memory-rendering option on."""
    return scaffold_factory(profile="full", agents=("claude", "codex", "goose"),
                            extra=_EVERYTHING_ON)


@pytest.mark.parametrize("name", GENERATED_MEMORY)
def test_a_generated_memory_file_references_only_paths_that_exist(_project, name):
    path = _project / ".dk" / "memory" / name
    assert path.is_file(), f"{name} was not rendered with {_EVERYTHING_ON}"
    bad = dangling(path.read_text(encoding="utf-8"), _project)
    assert not bad, (f".dk/memory/{name} references paths a fresh project does not have "
                     "(write another repository's file as `<repo>:<path>`): "
                     + ", ".join(f":{n} {p}" for n, p in bad))


def test_the_predicate_catches_a_planted_dangling_path(tmp_path):
    """Planted violation: the check is not vacuous."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("name: x\n")
    text = ("see `.dk/config.yaml`, `.dk/nowhere.md`, `.dk/` and `docs/gone/`\n"
            "not paths: `plane.client_path`, `behavior-labs-ai:.github/issue-labels.json`,"
            " `k8s/apps/**`, `.dk/specs/<feature>/`\n")
    assert dangling(text, tmp_path) == [(1, ".dk/nowhere.md"), (1, "docs/gone")]
