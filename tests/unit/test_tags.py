"""tags.py: load refusal, grep absent/present, dk:allow, manual SKIP, exit codes, scope, github."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dkify import tags


def _cfg(**tagdefs) -> dict:
    return {"tags": tagdefs}


def _tag(**kw) -> dict:
    base = {"title": "t", "severity": "error", "enforce": [{"grep": "SECRET", "must": "absent"}]}
    base.update(kw)
    return base


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\nprint(SECRET)\n")
    (tmp_path / "src" / "b.py").write_text("y = 2\n")
    return tmp_path


def test_tag_without_enforce_is_refused():
    with pytest.raises(tags.TagError, match="no enforce"):
        tags.load(_cfg(NOLOG={"title": "t"}))
    loaded, problems = tags.load(_cfg(NOLOG={"title": "t"}, OK=_tag()), strict=False)
    assert [t["id"] for t in loaded] == ["OK"] and len(problems) == 1


@pytest.mark.parametrize("bad", [
    {"enforce": [{"grep": "("}]},                       # bad regex
    {"enforce": [{"grep": "x", "command": "y"}]},       # two kinds
    {"enforce": [{"nothing": 1}]},
    {"severity": "fatal"},
])
def test_invalid_tags_are_refused(bad):
    with pytest.raises(tags.TagError):
        tags.load(_cfg(NOLOG=_tag(**bad)))


def test_grep_absent_reports_line(root):
    violations = tags.check(root, _cfg(NOLOG=_tag()))
    assert violations == [{"tag": "NOLOG", "path": "src/a.py", "line": 2, "message": "matches /SECRET/",
                           "severity": "error", "fix": tags.DEFAULT_FIX}]


def test_grep_present(root):
    cfg = _cfg(HDR=_tag(enforce=[{"grep": "^y = ", "must": "present"}]))
    assert tags.check(root, cfg) == []
    cfg = _cfg(HDR=_tag(enforce=[{"grep": "^z = ", "must": "present", "message": "need z"}]))
    assert [v["message"] for v in tags.check(root, cfg)] == ["need z"]


def test_dk_allow_needs_the_id_and_a_reason(root):
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow NOLOG stdout is the contract\n")
    assert tags.check(root, _cfg(NOLOG=_tag())) == []
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow NOLOG\n")       # no reason
    assert len(tags.check(root, _cfg(NOLOG=_tag()))) == 1
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow OTHER reason\n")  # another tag
    assert len(tags.check(root, _cfg(NOLOG=_tag()))) == 1


def test_manual_is_skip_never_pass(root):
    results = tags.run(root, _cfg(DEBT=_tag(enforce=[{"manual": "no check yet"}])))
    assert [r["status"] for r in results] == ["SKIP"]
    assert tags.exit_code(results) == 3


def test_exit_codes(root):
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag()))) == 1
    (root / "src" / "a.py").write_text("ok\n")
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag()))) == 0
    assert tags.exit_code(tags.run(root, _cfg())) == 3
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag(active=False)))) == 3


def test_scope_globs(root):
    (root / "tests").mkdir()
    (root / "tests" / "t.py").write_text("SECRET\n")
    cfg = _cfg(NOLOG=_tag(scope={"include": ["src/**/*.py"], "exclude": ["src/a.py"]}))
    assert tags.check(root, cfg) == []
    assert tags.glob_re("src/**/*.py").match("src/a.py")
    assert tags.glob_re("src/**/*.py").match("src/x/y/a.py")
    assert not tags.glob_re("src/*.py").match("src/x/a.py")


def test_files_scope_and_absolute_paths(root):
    cfg = _cfg(NOLOG=_tag())
    assert tags.check(root, cfg, files=[str(root / "src" / "b.py")]) == []
    assert len(tags.check(root, cfg, files=[str(root / "src" / "a.py")])) == 1
    assert tags.check(root, cfg, files=["/elsewhere/x.py"]) == []
    results = tags.run(root, cfg, files=["src/b.py"])
    assert [r["status"] for r in results] == ["PASS"]
    results = tags.run(root, _cfg(NOLOG=_tag(scope={"include": ["lib/**"]})), files=["src/a.py"])
    assert [r["status"] for r in results] == ["SKIP"]


def test_severity_filter(root):
    cfg = _cfg(NOLOG=_tag(severity="warn"))
    assert tags.check(root, cfg, severity="error") == []
    assert len(tags.check(root, cfg, severity="warn")) == 1
    assert len(tags.check(root, cfg, severity=None)) == 1


def test_command_and_file_exists(root):
    cfg = _cfg(CMD=_tag(enforce=[{"command": "exit 3", "must_exit": 3}, {"command": "exit 1"},
                                 {"file_exists": "src/a.py", "must": True},
                                 {"file_exists": "nope.md", "must": True}]))
    statuses = [r["status"] for r in tags.run(root, cfg)]
    assert statuses == ["PASS", "FAIL", "PASS", "FAIL"]


def test_command_timeout(root):
    cfg = _cfg(SLOW=_tag(enforce=[{"command": "sleep 5", "timeout_s": 1}]))
    [result] = tags.run(root, cfg)
    assert result["status"] == "FAIL" and "timed out" in result["detail"]


def test_command_runs_at_root(root):
    cfg = _cfg(CWD=_tag(enforce=[{"command": "test -f src/a.py"}]))
    assert [r["status"] for r in tags.run(root, cfg)] == ["PASS"]


def test_github_format():
    lines = tags.github_lines([{"tag": "NOLOG", "path": "src/a.py", "line": 2, "message": "bad",
                                "severity": "error", "fix": "redact"},
                               {"tag": "DOC", "path": "", "line": None, "message": "m", "severity": "warn"}])
    assert lines[0] == "::error file=src/a.py,line=2,title=[NOLOG]::bad — fix: redact"
    assert lines[1].startswith("::warning title=[DOC]::m — fix: ")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})


def test_changed_files_vs_merge_base_and_worktree(root):
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "switch", "-qc", "feature")
    (root / "src" / "c.py").write_text("committed on branch\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "branch work")
    (root / "src" / "b.py").write_text("edited\n")
    (root / "new.py").write_text("untracked\n")
    assert tags.changed_files(root) == ["new.py", "src/b.py", "src/c.py"]


def test_changed_files_narrowed_by_pathspecs(root):
    """The plan gate asks only about plan files; a narrowed call must not see anything else."""
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "switch", "-qc", "fix/foo")
    (root / ".dk" / "plans").mkdir(parents=True)
    (root / ".dk" / "plans" / "2026-09-30-foo.md").write_text("# plan\n")
    (root / "src" / "b.py").write_text("edited\n")
    assert tags.changed_files(root, (".dk/plans", ".dk/bugs")) == [".dk/plans/2026-09-30-foo.md"]
    assert "src/b.py" in tags.changed_files(root)


def test_default_branch_lives_in_paths(root):
    from dkify import paths

    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    assert paths.default_branch(root) == "main"
    assert not hasattr(tags, "default_branch")  # one resolver
