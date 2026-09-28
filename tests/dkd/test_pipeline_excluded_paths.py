"""The implementer's read_file/list_dir/grep must stay out of pipeline-internal state.

A live verify run spent ~25 of 30 turns reading `.dk/telemetry/runs/*.json`,
transcripts, `.dk/runs/*/result.json`, graph.json and gates.yaml, then hit max_turns. A
separate live run grep'd a pattern that matched inside
`.dk/telemetry/runs/*.transcript.jsonl` (earlier runs' full prompts and tool outputs)
and re-sent the ~76k-token match every turn until the provider cut it off with a 402.

`.dk/specs/` and `.dk/memory/` are legitimate context and must NOT be excluded, and a
project's own directory that happens to be named `telemetry` or `runs` OUTSIDE `.dk/`
(e.g. a source package `dkd/telemetry/`) must not be swept up by a basename-only rule.
"""

from __future__ import annotations

from pathlib import Path

from dkd.agent.tools import EXCLUDED_PATH_MESSAGE, ToolContext
from dkd.config import Sandbox


def _ctx(repo_root: Path) -> ToolContext:
    return ToolContext(repo_root=repo_root, sandbox=Sandbox(denylist_patterns=()))


def _write(root: Path, rel: str, text: str = "x\n") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


# --- read_file -------------------------------------------------------------------


def test_read_file_on_excluded_dk_paths_returns_the_excluded_message(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    for rel in (
        ".dk/telemetry/runs/abc.json",
        ".dk/telemetry/runs/abc.transcript.jsonl",
        ".dk/telemetry/worktrees/abc/file.py",
        ".dk/runs/abc/result.json",
        ".dk/distributor/.venv/pyvenv.cfg",
        ".dk/.venv/pyvenv.cfg",
    ):
        _write(tmp_path, rel, "SECRET_SIZED_CONTENT " * 100)
        assert ctx.read_file(rel) == EXCLUDED_PATH_MESSAGE, rel


def test_read_file_on_specs_and_memory_is_not_excluded(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, ".dk/specs/001-x/tasks.md", "- [ ] T001 Do it\n")
    _write(tmp_path, ".dk/memory/principles.md", "simple, complete, senior\n")
    assert ctx.read_file(".dk/specs/001-x/tasks.md") == "- [ ] T001 Do it\n"
    assert ctx.read_file(".dk/memory/principles.md") == "simple, complete, senior\n"


def test_read_file_git_and_caches_excluded(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    for rel in (
        ".git/HEAD",
        "node_modules/pkg/index.js",
        "src/__pycache__/mod.cpython-312.pyc",
        ".mypy_cache/3.12/mod.data.json",
        ".ruff_cache/0.5/cache",
        ".pytest_cache/v/cache/lastfailed",
    ):
        _write(tmp_path, rel, "content\n")
        assert ctx.read_file(rel) == EXCLUDED_PATH_MESSAGE, rel


def test_read_file_a_legit_telemetry_source_package_is_not_excluded(tmp_path: Path) -> None:
    """Only `.dk/telemetry`, not any directory literally named `telemetry`."""
    ctx = _ctx(tmp_path)
    _write(tmp_path, "dkd/telemetry/recorder.py", "def f(): pass\n")
    assert ctx.read_file("dkd/telemetry/recorder.py") == "def f(): pass\n"


# --- list_dir ----------------------------------------------------------------------


def test_list_dir_skips_excluded_entries(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, ".dk/specs/001-x/tasks.md")
    _write(tmp_path, ".dk/memory/principles.md")
    _write(tmp_path, ".dk/telemetry/runs/abc.json")
    _write(tmp_path, ".dk/runs/abc/result.json")
    out = ctx.list_dir(".dk")
    names = out.splitlines()
    assert "specs" in names
    assert "memory" in names
    assert "telemetry" not in names
    assert "runs" not in names


def test_list_dir_repo_root_skips_git_and_node_modules(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, ".git/HEAD")
    _write(tmp_path, "node_modules/pkg/index.js")
    _write(tmp_path, "src/main.py")
    out = ctx.list_dir(".")
    names = out.splitlines()
    assert "src" in names
    assert ".git" not in names
    assert "node_modules" not in names


def test_list_dir_on_an_excluded_directory_itself_returns_the_message(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, ".dk/telemetry/runs/abc.json")
    assert ctx.list_dir(".dk/telemetry") == EXCLUDED_PATH_MESSAGE


# --- grep ----------------------------------------------------------------------------


def test_grep_from_repo_root_skips_dk_telemetry_dk_runs_and_git(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, "src/real.py", "def diff_stats(): pass\n")
    _write(
        tmp_path,
        ".dk/telemetry/runs/abc.transcript.jsonl",
        '{"data": "diff_stats appears here too"}\n',
    )
    _write(tmp_path, ".dk/runs/abc/result.json", '{"summary": "diff_stats mentioned"}\n')
    _write(tmp_path, ".git/some-object", "diff_stats\n")
    out = ctx.grep("diff_stats", ".")
    assert "src/real.py" in out
    assert "telemetry" not in out
    assert ".dk/runs" not in out
    assert ".git" not in out


def test_grep_still_finds_matches_in_a_legit_telemetry_source_package(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, "dkd/telemetry/recorder.py", "def redact_text(): pass\n")
    out = ctx.grep("redact_text", ".")
    assert "dkd/telemetry/recorder.py" in out


def test_grep_on_an_excluded_path_returns_the_message(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _write(tmp_path, ".dk/telemetry/runs/abc.json", "match\n")
    assert ctx.grep("match", ".dk/telemetry") == EXCLUDED_PATH_MESSAGE
