"""Row writers in tasks.py: set_row and add_files (828-swarm-wave-integrity, FR-006, FR-007).

Each test first asserts the writer exists.
`text` given to set_row starts at the task id: the checkbox and a held glyph before it are kept.
"""

from __future__ import annotations

import os
from pathlib import Path

from dkify import tasks

PLAIN = "- [ ] T001 [P] Write the thing — `src/a.py`, `tests/test_a.py`\n"
DONE = "- [x] T002 Old text — `src/b.py`\n"
HELD = "- [ ] ⏸ T003 (deferred: waits for T001) Hold me — `src/c.py`\n"
NOCLAUSE = "- [ ] T004 Docs only row with no declaration\n"
SLASH = "- [ ] T005 Mentions `[model:fast]` in prose — `docs/guide/`\n"


def _tasks(tmp_path: Path, *rows: str) -> Path:
    path = tmp_path / "tasks.md"
    path.write_text("# Tasks\n\n## Phase 1 — Work\n\n" + "".join(rows), encoding="utf-8")
    return path


def _line(path: Path, task_id: str) -> str:
    return next(x for x in path.read_text(encoding="utf-8").splitlines() if f" {task_id} " in x)


def test_set_row_replaces_the_text_and_keeps_the_checkbox(tmp_path):
    assert hasattr(tasks, "set_row")
    path = _tasks(tmp_path, PLAIN, DONE, HELD)
    assert tasks.set_row(path, "T002", "T002 New text — `src/b.py`, `src/b2.py`") is True
    assert _line(path, "T002") == "- [x] T002 New text — `src/b.py`, `src/b2.py`"
    assert tasks.set_row(path, "T003", "T003 Held, reworded — `src/c.py`") is True
    assert _line(path, "T003") == "- [ ] ⏸ T003 Held, reworded — `src/c.py`"
    assert _line(path, "T001") == PLAIN.rstrip("\n")
    assert tasks.parse(path).by_id()["T002"].files == ["src/b.py", "src/b2.py"]


def test_set_row_refuses_an_unknown_id(tmp_path):
    assert hasattr(tasks, "set_row")
    path = _tasks(tmp_path, PLAIN, DONE)
    before = path.read_bytes()
    assert tasks.set_row(path, "T099", "T099 Nothing — `x.py`") is False
    assert path.read_bytes() == before


def test_add_files_appends_to_the_last_clause_and_skips_declared_paths(tmp_path):
    assert hasattr(tasks, "add_files")
    path = _tasks(tmp_path, PLAIN, DONE)
    added = tasks.add_files(path, "T001", ["tests/test_a.py", "src/new.py", "src/new.py", "docs/x.md"])
    assert added == ["src/new.py", "docs/x.md"]
    assert _line(path, "T001") == "- [ ] T001 [P] Write the thing — `src/a.py`, `tests/test_a.py`, `src/new.py`, `docs/x.md`"
    assert tasks.parse(path).by_id()["T001"].files == ["src/a.py", "tests/test_a.py", "src/new.py", "docs/x.md"]
    before = path.read_bytes()
    assert tasks.add_files(path, "T001", ["src/a.py"]) == []
    assert tasks.add_files(path, "T099", ["src/a.py"]) == []
    assert path.read_bytes() == before
    assert _line(path, "T002") == DONE.rstrip("\n")


def test_add_files_adds_a_clause_to_a_row_without_one(tmp_path):
    assert hasattr(tasks, "add_files")
    path = _tasks(tmp_path, NOCLAUSE, PLAIN)
    assert tasks.add_files(path, "T004", ["docs/a.md", "docs/b.md"]) == ["docs/a.md", "docs/b.md"]
    assert _line(path, "T004") == "- [ ] T004 Docs only row with no declaration — `docs/a.md`, `docs/b.md`"
    assert tasks.parse(path).by_id()["T004"].files == ["docs/a.md", "docs/b.md"]


def test_add_files_keeps_a_trailing_slash_path_and_a_description_that_quotes_a_marker(tmp_path):
    assert hasattr(tasks, "add_files")
    path = _tasks(tmp_path, SLASH)
    assert tasks.add_files(path, "T005", ["src/extra/", "docs/guide/"]) == ["src/extra/"]
    assert _line(path, "T005") == "- [ ] T005 Mentions `[model:fast]` in prose — `docs/guide/`, `src/extra/`"
    row = tasks.parse(path).by_id()["T005"]
    assert row.files == ["docs/guide/", "src/extra/"]
    assert row.model is None


def test_writers_are_atomic(tmp_path, monkeypatch):
    assert hasattr(tasks, "set_row") and hasattr(tasks, "add_files")
    path = _tasks(tmp_path, PLAIN, DONE)
    seen: list[tuple[str, str]] = []
    real = os.replace

    def checking_replace(src, dst, *a, **kw):
        src_p, dst_p = Path(src), Path(dst)
        assert dst_p == path and src_p != path and src_p.parent == path.parent
        old = path.read_text(encoding="utf-8")  # the target is untouched until the swap
        content = src_p.read_text(encoding="utf-8")
        assert content.endswith("\n") and content != old and content.startswith("# Tasks")  # complete already
        assert (path.parent / "tasks.md").read_text(encoding="utf-8") == old
        seen.append((src_p.name, content))
        return real(src, dst, *a, **kw)

    monkeypatch.setattr(os, "replace", checking_replace)
    assert tasks.set_row(path, "T001", "T001 Reworded — `src/a.py`") is True
    assert len(seen) == 1
    after_set = path.read_text(encoding="utf-8")
    assert seen[0][1] == after_set
    assert tasks.add_files(path, "T001", ["src/z.py"]) == ["src/z.py"]
    assert len(seen) == 2 and seen[1][1] == path.read_text(encoding="utf-8")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tasks.md"]  # no temp file left behind
    # a refused write replaces nothing
    assert tasks.set_row(path, "T099", "T099 x") is False
    assert tasks.add_files(path, "T099", ["q.py"]) == []
    assert len(seen) == 2 and sorted(p.name for p in tmp_path.iterdir()) == ["tasks.md"]


def test_add_files_extends_a_row_declared_with_a_double_hyphen_or_en_dash(tmp_path):
    assert hasattr(tasks, "add_files")
    for sep in ("--", "–"):
        path = _tasks(tmp_path, f"- [ ] T001 Add x {sep} `a.py`\n")
        assert tasks.add_files(path, "T001", ["b.py"]) == ["b.py"]
        assert _line(path, "T001") == f"- [ ] T001 Add x {sep} `a.py`, `b.py`"
        assert tasks.parse(path).by_id()["T001"].files == ["a.py", "b.py"]
        before = path.read_bytes()
        assert tasks.add_files(path, "T001", ["a.py"]) == []
        assert tasks.add_files(path, "T001", ["b.py"]) == []
        assert path.read_bytes() == before
