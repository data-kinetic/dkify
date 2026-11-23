"""#838: a task's declared files are the repository's paths — `./x` is the same file as `x`, and a root file with no
slash or suffix (`NOTICE`) is still a declaration, not a stray word in backticks."""

from __future__ import annotations

from dkify import tasks

TEXT = """\
# Tasks

## Phase 1 — Setup

- [ ] T001 Add the licence and the notice — `LICENSE`, `NOTICE`, `./src/app/main.py`
"""


def test_a_bare_root_file_and_a_dot_slash_path_are_both_declared():
    [row] = tasks.parse_text(TEXT).rows
    assert row.files == ["LICENSE", "NOTICE", "src/app/main.py"]


def test_a_leading_dot_slash_is_the_same_file_as_the_bare_path():
    assert tasks.looks_like_path("./src/app/main.py") and tasks.declared_files(
        "x — `./src/app/main.py`, `./NOTICE`")[1] == ["src/app/main.py", "NOTICE"]


def test_a_call_in_backticks_is_not_a_file_but_the_path_beside_it_is():
    description, files = tasks.declared_files("x — `useCallback()` in `./src/hooks/x.ts`")
    assert files == ["src/hooks/x.ts"] and description == "x"


def test_a_declaration_on_the_next_line_belongs_to_the_row():
    """#884: a row wrapped before its declaration clause parsed `declared: []`, silently, at `task begin`."""
    text = ("# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Add the refresh endpoint\n"
            "  — `src/api/refresh.py`, `tests/test_refresh.py`\n")
    [row] = tasks.parse_text(text).rows
    assert row.files == ["src/api/refresh.py", "tests/test_refresh.py"]
