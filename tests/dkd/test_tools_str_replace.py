"""T325 — str_replace_editor: happy path, error variants, sandbox boundary, dispatch."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.agent.tools import (
    TOOL_SCHEMAS,
    SandboxViolation,
    ToolContext,
    dispatch,
)
from dkd.config import Sandbox


def _ctx(repo_root: Path) -> ToolContext:
    return ToolContext(repo_root=repo_root, sandbox=Sandbox(denylist_patterns=()))


def test_str_replace_editor_happy_path(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    target = tmp_path / "x.txt"
    target.write_text("alpha beta gamma\n", encoding="utf-8")
    out = ctx.str_replace_editor(path="x.txt", old_str="beta", new_str="DELTA")
    assert out == "STR_REPLACED"
    assert target.read_text(encoding="utf-8") == "alpha DELTA gamma\n"


def test_str_replace_editor_zero_match(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    target = tmp_path / "x.txt"
    target.write_text("alpha beta gamma\n", encoding="utf-8")
    out = ctx.str_replace_editor(path="x.txt", old_str="omega", new_str="X")
    assert out.startswith("OLD_STR_NOT_FOUND")
    # File unchanged
    assert target.read_text(encoding="utf-8") == "alpha beta gamma\n"


def test_str_replace_editor_ambiguous_match(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    target = tmp_path / "x.txt"
    target.write_text("foo\nfoo\nfoo\n", encoding="utf-8")
    out = ctx.str_replace_editor(path="x.txt", old_str="foo", new_str="bar")
    assert out.startswith("OLD_STR_AMBIGUOUS")
    assert "3 times" in out
    # File unchanged
    assert target.read_text(encoding="utf-8") == "foo\nfoo\nfoo\n"


def test_str_replace_editor_error_no_surrounding_content(tmp_path: Path) -> None:
    """[NOLOG] defense — error message must NOT include file content (FR-002)."""
    ctx = _ctx(tmp_path)
    target = tmp_path / "secrets.txt"
    target.write_text("API_KEY=nvapi-deadbeef0123456789\nfoo\nfoo\n", encoding="utf-8")
    out = ctx.str_replace_editor(path="secrets.txt", old_str="foo", new_str="bar")
    # The ambiguity error must say so, but MUST NOT echo any file content.
    assert "AMBIGUOUS" in out
    assert "nvapi" not in out
    assert "API_KEY" not in out


def test_str_replace_editor_missing_file(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    out = ctx.str_replace_editor(path="nope.txt", old_str="x", new_str="y")
    assert out.startswith("FILE_NOT_FOUND")


def test_str_replace_editor_sandbox_boundary(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    with pytest.raises(SandboxViolation):
        ctx.str_replace_editor(path="../escape.txt", old_str="x", new_str="y")


def test_dispatch_routes_str_replace_editor(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    (tmp_path / "x.txt").write_text("hello world", encoding="utf-8")
    out = dispatch(
        ctx, "str_replace_editor",
        {"path": "x.txt", "old_str": "world", "new_str": "dkd"},
    )
    assert out == "STR_REPLACED"
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "hello dkd"


def test_str_replace_editor_in_tool_schemas() -> None:
    """The tool MUST appear in the OpenAI tools-array surface."""
    names = [s["function"]["name"] for s in TOOL_SCHEMAS]
    assert "str_replace_editor" in names
    # Required params per FR-001
    schema = next(s for s in TOOL_SCHEMAS if s["function"]["name"] == "str_replace_editor")
    required = schema["function"]["parameters"]["required"]
    assert set(required) == {"path", "old_str", "new_str"}


def test_str_replace_editor_unique_match_with_special_chars(tmp_path: Path) -> None:
    """Replacing strings containing regex metacharacters must work — we use
    str.replace, not re.sub. Confirm escaping isn't needed."""
    ctx = _ctx(tmp_path)
    target = tmp_path / "x.txt"
    target.write_text("foo (bar) baz\n", encoding="utf-8")
    out = ctx.str_replace_editor(path="x.txt", old_str="(bar)", new_str="[BAR]")
    assert out == "STR_REPLACED"
    assert target.read_text(encoding="utf-8") == "foo [BAR] baz\n"


def test_str_replace_editor_preserves_other_content(tmp_path: Path) -> None:
    """Only the matched substring is replaced; surrounding lines are byte-identical."""
    ctx = _ctx(tmp_path)
    target = tmp_path / "x.txt"
    body = "line1\nline2 ANCHOR more\nline3\n"
    target.write_text(body, encoding="utf-8")
    ctx.str_replace_editor(path="x.txt", old_str="ANCHOR", new_str="DROPPED")
    assert target.read_text(encoding="utf-8") == "line1\nline2 DROPPED more\nline3\n"
