"""T326 — apply_patch invocation includes the 003-tightened flag set."""

from __future__ import annotations

import inspect

from dkd.agent.tools import ToolContext


def test_apply_patch_invocation_uses_full_flag_set() -> None:
    """003 keeps --3way --whitespace=fix and ADDS --recount --ignore-whitespace.

    We verify by inspecting the source — runtime invocation builds the same
    argv every call, but inspection avoids needing to spy on subprocess.
    """
    source = inspect.getsource(ToolContext.apply_patch)
    for flag in ("--3way", "--whitespace=fix", "--recount", "--ignore-whitespace"):
        assert flag in source, f"apply_patch must invoke git apply with {flag}"


def test_apply_patch_does_not_reverse_existing_flags() -> None:
    """002 set --3way and --whitespace=fix; 003 must not remove them."""
    source = inspect.getsource(ToolContext.apply_patch)
    # Defense against a refactor that drops --3way and breaks merge-marker surface.
    assert "--3way" in source
    assert "--whitespace=fix" in source


def test_str_replace_editor_method_exists() -> None:
    """T322 wires the tool into dispatch; this test catches a missing method."""
    assert hasattr(ToolContext, "str_replace_editor")
    assert callable(ToolContext.str_replace_editor)
