"""tags.py: load refusal, grep absent/present, dk:allow, manual SKIP, exit codes, scope, github."""

from __future__ import annotations

import re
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


def test_per_edit_skips_repo_wide_commands_but_check_still_runs_them(root: Path) -> None:
    """dk-harnesses: 15 unscoped command rules ran on every edit (4 s, budget 80 ms)."""
    marker = root / "ran.txt"
    cfg = _cfg(WIDE=_tag(enforce=[{"command": f"echo x >> {marker}; exit 1"}]),
               NARROW=_tag(scope={"include": ["src/**/*.py"]}, enforce=[{"command": f"echo y >> {marker}"}]))
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "a.py").write_text("x = 1\n")
    edited = [str(root / "src" / "a.py")]
    assert tags.check(root, cfg, files=edited, per_edit=True) == []  # WIDE skipped, NARROW passed
    assert marker.read_text() == "y\n"
    marker.unlink()
    assert [v["tag"] for v in tags.check(root, cfg)] == ["WIDE"]  # whole tree: every command still runs
    assert marker.read_text().count("x") == 1


SHARE = Path(tags.__file__).parent / "share"


def test_the_constitution_example_tag_validates():
    """/dk-constitution showed 3.x's `{ kind = "grep", pattern = … }`, which validate refuses."""
    import tomllib

    body = (SHARE / "commands" / "dk-constitution.md").read_text()
    blocks = re.findall(r"```toml\n(.*?)```", body, re.S)
    assert blocks
    for block in blocks:
        doc = tomllib.loads("\n".join(line.removeprefix("   ") for line in block.splitlines()))
        for tag_id, raw in doc["tags"].items():
            assert tags.validate(tag_id, raw)[1] == []


def test_no_shipped_text_shows_the_3x_rule_shape():
    from dkify import config

    shipped = [p for p in SHARE.rglob("*") if p.is_file() and p.suffix in (".md", ".toml", ".j2", ".yml", ".txt")]
    root = SHARE.parents[2]
    shipped += [p for p in (root / "README.md", root / "UPGRADING.md") if p.is_file()]
    assert [str(p) for p in shipped if re.search(r"\{\s*kind\s*=", p.read_text())] == []
    doc = config.explanations()["tags"]
    assert all(f"{k} =" in doc for k in ("grep", "command", "file_exists", "manual")) and "kind" not in doc


@pytest.mark.parametrize("command, hinted", [
    ("pnpm -s eslint .", "eslint"), ("pnpm --silent tsc --noEmit", "tsc"), ("cd web && pnpm -s vitest run", "vitest"),
    ("pnpm -s exec eslint .", None), ("pnpm -s run lint", None), ("pnpm -s test", None), ("pnpm -s -r lint", None),
    ("pnpm exec eslint -s", None), ("npm -s eslint", None), ("pnpm -s r lint", None), ("pnpm -s x cowsay", None),
    ("pnpm -s ln ../lib", None), ("pnpm -s rb", None), ("pnpm -s dedupe --check", None), ("pnpm -s licenses ls", None),
    ("pnpm -s self-update", None), ("pnpm -s upgrade", None), ("pnpm -s doctor", None), ("pnpm -s cache list", None),
])
def test_pnpm_silent_before_a_binary_gets_a_hint(command, hinted):
    """#386: pnpm 12 forwards `-s` to the binary in `pnpm -s <bin>`; a pnpm command or alias is no binary."""
    hint = tags.pnpm_hint(command)
    assert (hint is None) if hinted is None else (f"`pnpm -s exec {hinted}` or `pnpm -s run {hinted}`" in hint)
    tag, problems = tags.validate("LINT", _tag(enforce=[{"grep": "x"}, {"command": command}]))
    assert problems == [] and tag["hints"] == ([] if hinted is None else [f"[LINT] enforce[1] {hint}"])


def test_a_package_json_script_after_pnpm_silent_is_told_to_use_run(tmp_path):
    assert tags.package_scripts(tmp_path) is None
    (tmp_path / "package.json").write_text('{"scripts": {"lint": "eslint ."}}')
    scripts = tags.package_scripts(tmp_path)
    assert scripts == {"lint"}
    assert tags.pnpm_hint("pnpm -s lint", scripts).endswith("lint is a package.json script: use `pnpm -s run lint`")
    assert "`pnpm -s exec eslint` or `pnpm -s run eslint`" in tags.pnpm_hint("pnpm -s eslint .", scripts)
    (tmp_path / "package.json").write_text("not json")
    assert tags.package_scripts(tmp_path) is None
