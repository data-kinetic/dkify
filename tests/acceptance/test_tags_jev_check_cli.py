"""Black box: run `python -m dkify` in a temp repo with DKIFY_HOME in a temp dir."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".dk").mkdir(parents=True)
    (root / "src").mkdir()
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (root / "src" / "app.py").write_text("def main():\n    return 1\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env={**os.environ, **GIT_ENV})


def dk(root: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    full = {**os.environ, **GIT_ENV, "DKIFY_HOME": str(root.parent / "home"), **env}
    for var in ("OPENROUTER_API_KEY", "DK_JEV_MODE"):
        if var not in env:
            full.pop(var, None)
    return subprocess.run([sys.executable, "-m", "dkify", *args], cwd=root, capture_output=True, text=True, env=full)


def add_nolog(root: Path) -> None:
    r = dk(root, "tag", "add", "NOLOG", "--title", "No tokens in logs", "--grep", r"print\(.*token",
           "--include", "src/**/*.py", "--message", "a token is printed", "--fix", "redact it")
    assert r.returncode == 0, r.stderr


def test_exit_codes_3_then_0_then_1(repo):
    assert dk(repo, "tag", "check").returncode == 3            # no tags: nothing to check
    add_nolog(repo)
    assert dk(repo, "tag", "check").returncode == 0
    (repo / "src" / "app.py").write_text("print('token', token)\n")
    r = dk(repo, "tag", "check")
    assert r.returncode == 1 and "src/app.py:1" in r.stdout


def test_github_annotations(repo):
    add_nolog(repo)
    (repo / "src" / "app.py").write_text("x = 1\nprint(token)\n")
    r = dk(repo, "tag", "check", "--format", "github")
    assert r.returncode == 1
    assert "::error file=src/app.py,line=2,title=[NOLOG]::a token is printed — fix: redact it" in r.stdout


def test_json_output(repo):
    add_nolog(repo)
    r = dk(repo, "tag", "check", "--json")
    result = [json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")][-1]
    assert result["event"] == "result" and result["exit"] == 0


def test_changed_only_sees_changed_files(repo):
    add_nolog(repo)
    (repo / "src" / "legacy.py").write_text("print(token)\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "legacy violation on main")
    git(repo, "switch", "-qc", "feature")
    (repo / "src" / "new.py").write_text("x = 1\n")
    assert dk(repo, "tag", "check").returncode == 1                  # whole tree sees legacy.py
    assert dk(repo, "tag", "check", "--changed").returncode == 0     # the branch's change is clean
    (repo / "src" / "new.py").write_text("print(token)\n")
    assert dk(repo, "tag", "check", "--changed").returncode == 1


@pytest.mark.timing
def test_changed_budget(repo):
    add_nolog(repo)
    (repo / "src" / "new.py").write_text("x = 1\n")
    best = min(_timed(repo) for _ in range(5))
    assert best < 0.2, f"tag check --changed took {best:.3f}s (budget 0.2s)"


def _timed(repo: Path) -> float:
    start = time.perf_counter()
    assert dk(repo, "tag", "check", "--changed").returncode == 0
    return time.perf_counter() - start


def test_tag_list_refuses_tag_without_enforce(repo):
    add_nolog(repo)
    assert dk(repo, "tag", "list").returncode == 0
    with (repo / ".dk" / "config.toml").open("a") as fh:
        fh.write('\n[tags.VAGUE]\ntitle = "be nice"\n')
    r = dk(repo, "tag", "list")
    assert r.returncode == 1 and "no enforce" in r.stderr
    assert dk(repo, "tag", "check").returncode == 1


def test_manual_only_reports_skip_and_exit_3(repo):
    with (repo / ".dk" / "config.toml").open("a") as fh:
        fh.write('\n[tags.DEBT]\ntitle = "later"\nenforce = [{ manual = "write a check" }]\n')
    r = dk(repo, "tag", "check")
    assert r.returncode == 3 and "SKIP [DEBT]" in r.stdout and "PASS" not in r.stdout.split("tags:")[0]
    r = dk(repo, "check")
    assert r.returncode == 1                                         # CI: 3 is a FAIL once a tag is active


def test_check_fails_with_no_tags_unless_opted_out_and_fails_on_violation(repo):
    r = dk(repo, "check", "--format", "github")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "FAIL  tags" in r.stdout and "::error title=dkify check: tags::" in r.stdout
    with (repo / ".dk" / "config.toml").open("a") as fh:
        fh.write("\n[check]\nrequire_tags = false\n")
    r = dk(repo, "check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SKIP  tags" in r.stdout
    add_nolog(repo)
    (repo / "src" / "app.py").write_text("print(token)\n")
    r = dk(repo, "check", "--format", "github")
    assert r.returncode == 1 and "::error file=src/app.py" in r.stdout and "FAIL  tags" in r.stdout


def test_check_fails_closed_on_broken_config(repo):
    (repo / ".dk" / "config.toml").write_text("agents = [\n")
    assert dk(repo, "check").returncode == 1


def test_tag_gate_hook_uses_the_check_api(repo):
    add_nolog(repo)
    (repo / "src" / "app.py").write_text("print(token)\n")
    payload = json.dumps({"cwd": str(repo), "tool_name": "Write", "tool_input": {"file_path": str(repo / "src" / "app.py")}})
    full = {**os.environ, "DKIFY_HOME": str(repo.parent / "home")}
    r = subprocess.run([sys.executable, "-m", "dkify", "hook", "tag-gate"], input=payload, cwd=repo,
                       capture_output=True, text=True, env=full)
    assert r.returncode == 2 and "[NOLOG] src/app.py:1" in r.stderr
    (repo / "src" / "app.py").write_text("x = 1\n")
    r = subprocess.run([sys.executable, "-m", "dkify", "hook", "tag-gate"], input=payload, cwd=repo,
                       capture_output=True, text=True, env=full)
    assert r.returncode == 0, r.stderr


def test_a_pnpm_silent_binary_command_warns_in_add_list_and_check(repo):
    """#386: the tag is valid and written; add, list and check each say pnpm 12 hands -s to the binary."""
    r = dk(repo, "tag", "add", "LINT", "--title", "Lint", "--command", "true || pnpm -s eslint .")
    assert r.returncode == 0 and "warning: [LINT] enforce[0] `pnpm -s eslint`" in r.stderr and "pnpm -s exec eslint" in r.stderr
    assert dk(repo, "tag", "list").returncode == 0 and "pnpm -s exec eslint" in dk(repo, "tag", "list").stderr
    r = dk(repo, "tag", "check")
    assert r.returncode == 0 and "pnpm -s exec eslint" in r.stderr


# ----------------------------------------------------------------------------- tag check --root (674-memory-hygiene)

def _fixtures(base: Path) -> tuple[Path, Path]:
    bad, good = base / "fx" / "violation", base / "fx" / "control"
    (bad / "src").mkdir(parents=True)
    (good / "src").mkdir(parents=True)
    (bad / "src" / "app.py").write_text("x = 1\nprint(token)\n")
    (good / "src" / "app.py").write_text("x = 1\n")
    return bad, good


def test_root_checks_the_directory_with_this_projects_tags(repo):
    add_nolog(repo)
    bad, good = _fixtures(repo)
    r = dk(repo, "tag", "check", "--root", "fx/violation")
    assert r.returncode == 1 and "src/app.py:2" in r.stdout and "fx/" not in r.stdout   # relative to DIR
    assert dk(repo, "tag", "check", "--root", str(good)).returncode == 0                    # absolute works too
    payload = json.loads(dk(repo, "--json", "tag", "check", "--root", "fx/violation").stdout.splitlines()[-1])
    assert payload["exit"] == 1 and [v["path"] for v in payload["violations"]] == ["src/app.py"]
    github = dk(repo, "tag", "check", "--root", "fx/violation", "--format", "github")
    assert github.stdout.startswith("::error file=src/app.py,line=2,title=[NOLOG]::")
    assert bad.is_dir()


def test_root_with_nothing_in_scope_exits_3(repo):
    (repo / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\n[tags.BUDGET]\ntitle = "t"\nenforce = [{ max_lines = 3 }]\n')
    (repo / "empty").mkdir()
    r = dk(repo, "tag", "check", "--root", "empty")
    assert r.returncode == 3 and "SKIP" in r.stdout


def test_root_and_changed_are_exclusive(repo):
    add_nolog(repo)
    r = dk(repo, "tag", "check", "--changed", "--root", ".")
    assert r.returncode == 2 and "not allowed with" in r.stderr


def test_root_missing_directory_exits_2_naming_it(repo):
    add_nolog(repo)
    r = dk(repo, "tag", "check", "--root", "nowhere")
    assert r.returncode == 2 and "nowhere" in r.stdout + r.stderr


def test_root_help_is_written(repo):
    assert "--root DIR" in dk(repo, "tag", "check", "--help").stdout
