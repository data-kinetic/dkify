from __future__ import annotations

from pathlib import Path

import pytest

from dkify import taskrun
from dkify.taskrun import Changes, RollbackPlan


def test_pipeline_and_protected_paths() -> None:
    for rel in (".dk/runs/x/y.log", ".dk/specs/001-a/tasks.md", ".dk/memory/lessons.md", ".dk/plans/p.md", ".dk/intents/001-work.md"):
        assert taskrun.is_pipeline(rel) and taskrun.is_protected(rel, [])
    assert not taskrun.is_pipeline("src/a.py") and not taskrun.is_pipeline(".dk/config.toml")
    assert taskrun.is_protected("data/big.parquet", ["data/"])
    assert taskrun.is_protected("x/y.parquet", ["*.parquet"])
    assert taskrun.is_protected(".claude/settings.json", [".claude"])
    assert not taskrun.is_protected("database.py", ["data/"])


def test_plugin_runtime_files_are_not_task_work_but_plugin_config_is() -> None:
    """#729: jev.jsonl written by attempt 1 must not become task work on the retry."""
    for rel in (".dk/plugins/jev/jev.jsonl", ".dk/plugins/jev/cache/x.json", ".dk/plugins/jev/other.yaml"):
        assert taskrun.is_plugin_runtime(rel) and taskrun.is_pipeline(rel) and taskrun.is_protected(rel, [])
    assert not taskrun.is_plugin_runtime(".dk/plugins/jev/jev.yaml") and not taskrun.is_pipeline(".dk/plugins/jev/jev.yaml")


def test_declared_touched_handles_directories_and_dotfiles() -> None:
    hit, missed = taskrun.declared_touched(["src/", ".gitignore", "tests/test_a.py"], ["src/a/b.py", ".gitignore"])
    assert hit == ["src/", ".gitignore"] and missed == ["tests/test_a.py"]


def test_declared_touched_strips_a_leading_dot_slash() -> None:
    touched = ["src/a/b.py", ".gitignore", "docs/x.md"]
    hit, missed = taskrun.declared_touched(["./src/", "./.gitignore", "./docs/x.md", "./lib/", "./nope.py", "src/a/b"], touched)
    assert hit == ["./src/", "./.gitignore", "./docs/x.md"] and missed == ["./lib/", "./nope.py", "src/a/b"]
    assert taskrun.declared_touched([], touched) == ([], [])


def test_guard_limits() -> None:
    limits = {"max_files": 100, "max_bytes": 100 * 1024 * 1024}
    assert taskrun.guard(RollbackPlan([], [], [f"f{i}" for i in range(100)], []), limits) is None
    assert "101 files" in taskrun.guard(RollbackPlan([], [], [f"f{i}" for i in range(101)], []), limits)
    big = RollbackPlan([], [], ["a"], [], remove_bytes=101 * 1024 * 1024)
    assert "MB" in taskrun.guard(big, limits)


def test_blockers_task_scoped_and_idempotent(tmp_path: Path) -> None:
    bid, new = taskrun.add_blocker(tmp_path, "T004", "Doppler token not provisioned", workaround="503 fallback",
                                   affects=["T004", "T009"])
    assert (bid, new) == ("T004-B001", True)
    assert taskrun.add_blocker(tmp_path, "T004", "Doppler token not provisioned") == ("T004-B001", False)
    assert taskrun.add_blocker(tmp_path, "T004", "Another")[0] == "T004-B002"
    assert taskrun.add_blocker(tmp_path, "T009", "Another")[0] == "T009-B001"
    text = (tmp_path / "memory" / "blockers.md").read_text()
    assert "## T004-B001 — Doppler token not provisioned (" in text
    assert "**Workaround**: 503 fallback" in text and "**Status**: Active" in text and "**Affects**: T004, T009" in text


def test_attribution_parse_and_message() -> None:
    text = "Author: Jane Doe <jane@example.com>\n\nTrailer:\n\n```\nSigned-off-by: Jane <jane@example.com>\n```\n"
    attrib = taskrun.parse_attribution(text)
    assert attrib.author == "Jane Doe <jane@example.com>"
    msg = taskrun.commit_message("T012", "Add the refresh endpoint " + "x" * 80, "RUN1", attrib)
    subject, _, rest = msg.partition("\n\n")
    assert len(subject) <= 72 and subject.startswith("T012: Add the refresh endpoint")
    assert rest == "Run-Id: RUN1\nSigned-off-by: Jane <jane@example.com>\n"
    plain = taskrun.commit_message("T001", "Do it", "R", taskrun.Attribution())
    assert plain == "T001: Do it\n\nRun-Id: R\n"


def test_attribution_is_off_by_default(tmp_path: Path) -> None:
    (tmp_path / ".dk" / "memory").mkdir(parents=True)
    (tmp_path / ".dk" / "memory" / "attribution.md").write_text("Author: X <x@y.z>\n")
    assert taskrun.attribution(tmp_path, {}).author is None
    assert taskrun.attribution(tmp_path, {"attribution": "dkify"}).author == "X <x@y.z>"


def test_lane_and_agent(monkeypatch) -> None:
    class Row:
        model = None
        kind = "test"
    assert taskrun.lane_for(Row()) == "fast"
    Row.model = "premium"
    assert taskrun.lane_for(Row()) == "premium"
    for key in ("DKIFY_AGENT", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CLAUDECODE", "1")
    assert taskrun.detect_agent() == "claude"
    monkeypatch.setenv("DKIFY_AGENT", "omp")
    assert taskrun.detect_agent() == "omp"


def _recorded(monkeypatch, tmp_path: Path, env: dict[str, str]) -> dict:
    for key in ("DKIFY_AGENT", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "OMP", "OMP_SESSION_ID",
                *[k for k in __import__("os").environ if k.startswith("CODEX_")]):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    snap = {"feature": "f", "task": "T001", "run_id": "r1"}
    taskrun._record(tmp_path, snap, None, "done")
    return taskrun.runlog.attempts(tmp_path, "f")[-1]


def test_attempt_carries_claude_session_id_inside_claude(monkeypatch, tmp_path: Path) -> None:
    line = _recorded(monkeypatch, tmp_path, {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "sess-123"})
    assert line["agent_session_id"] == "sess-123"


def test_attempt_has_no_session_key_inside_claude_without_the_variable(monkeypatch, tmp_path: Path) -> None:
    assert "agent_session_id" not in _recorded(monkeypatch, tmp_path, {"CLAUDECODE": "1"})
    assert "agent_session_id" not in _recorded(monkeypatch, tmp_path, {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": ""})


def test_attempt_has_no_session_key_outside_claude(monkeypatch, tmp_path: Path) -> None:
    assert "agent_session_id" not in _recorded(
        monkeypatch, tmp_path, {"DKIFY_AGENT": "codex", "CLAUDE_CODE_SESSION_ID": "sess-123"})
    assert "agent_session_id" not in _recorded(monkeypatch, tmp_path, {"CLAUDE_CODE_SESSION_ID": "sess-123"})


def test_settings_defaults() -> None:
    s = taskrun.settings({})
    assert s == {"protected": [], "max_files": 100, "max_bytes": 100 * 1024 * 1024, "attribution": "none"}
    assert Changes(files=[], touched=[]).tracked == []


def test_wait_without_ps_says_what_it_cannot_tell(tmp_path: Path, monkeypatch) -> None:  # #666
    import os
    import subprocess

    import pytest

    monkeypatch.setattr(taskrun, "_out", lambda *argv: None)  # BusyBox / slim images: no procps `ps`
    assert taskrun._verifying(tmp_path, "T001") is None
    with pytest.raises(taskrun.TaskError, match="no `ps` here, so a verify that has not marked itself yet is invisible"):
        taskrun.wait(tmp_path, "T001", 1)
    dead = subprocess.Popen(["true"])
    dead.wait()
    assert taskrun._gone({"pid": dead.pid, "lstart": None})  # the pid is free: gone, start time or not
    assert not taskrun._gone({"pid": os.getpid(), "lstart": None})  # alive, and no start time to compare
    assert taskrun._gone({"pid": os.getpid(), "lstart": "then"}) is (taskrun.lstart(os.getpid()) is not None)


def test_wait_names_a_corrupt_verifying_marker(tmp_path: Path) -> None:  # #666
    import pytest

    mark = taskrun.marker(tmp_path, "T001", "verifying")
    mark.parent.mkdir(parents=True)
    for text in ("{}", "{not json", '{"pid": "12"}'):
        mark.write_text(text)
        with pytest.raises(taskrun.TaskError, match="T001.verifying is unreadable; if no `task verify T001` runs, delete it"):
            taskrun.wait(tmp_path, "T001", 30)


def test_verifying_counts_only_a_dkify_process_never_the_shell_around_the_wait(tmp_path: Path, monkeypatch) -> None:
    import os

    me, shell = str(os.getpid()), "4242"
    listing = (f"{shell} 1 sh -c dkify task verify T001; dkify task wait T001\n"
               f"{me} {shell} /usr/bin/python3 -m dkify task wait T001\n"
               "5150 1 vim notes-about-task verify T001\n"
               "999999999 1 /home/u/.venv/bin/python /home/u/.local/bin/dkify --json task verify T001\n")
    monkeypatch.setattr(taskrun, "_out", lambda *argv: listing if argv[0] == "ps" else f"p999999999\nn{tmp_path}\n")
    assert taskrun._verifying(tmp_path, "T001") is True  # a dkify entry point (no /proc entry: lsof says its cwd), in this checkout
    monkeypatch.setattr(taskrun, "_out", lambda *argv: "\n".join(listing.splitlines()[:3]) if argv[0] == "ps" else "")
    assert taskrun._verifying(tmp_path, "T001") is False  # the shell, the wait itself and an editor are not verifies


@pytest.mark.parametrize(
    ("rel", "protected", "expected"),
    [
        ("data", ["data/"], True),
        ("data/a/b.csv", ["data/"], True),
        ("data/a", ["data"], True),
        ("database.py", ["data"], False),
        ("database.py", ["data/"], False),
        ("a/b/c.txt", ["a/*/"], False),
        ("a/b", ["a/*/"], False),
        ("a/*", ["a/*/"], True),
        ("a/*/z", ["a/*/"], True),
        ("src/x.py", ["", "  ", "src/x.py"], True),
        ("src/x.py", ["", "  "], False),
        ("src/x.py", ["  src/  "], True),
        ("x/y.parquet", ["*.parquet"], True),
        ("x/y.parquet", ["z/"], False),
        ("data/a", ["data//"], True),
        ("data", ["data//"], True),
        (".git/config", [], True),
        (".git", [], True),
    ],
)
def test_is_protected_patterns(rel: str, protected: list[str], expected: bool) -> None:
    assert taskrun.is_protected(rel, protected) is expected
