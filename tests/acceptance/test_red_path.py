"""Intent 028: a red verify keeps the whole attempt (#872), a green verify archives the environment blockers
verify itself recorded (#796), and a deleted tracked file under an ignored directory commits (#888)."""

from __future__ import annotations

from pathlib import Path

from test_task_loop import FEATURE, GEN_TASKS, PYPROJECT, make_repo

RED = '[gates]\npreset = "none"\nextra = [{ name = "red", run = "sh -c \'exit 1\'" }]\n'
GREEN = '[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n'
BLOCKERS = f".dk/specs/{FEATURE}/memory/blockers.md"
ARCHIVE = f".dk/specs/{FEATURE}/memory/archive/blockers-resolved.md"


def test_the_failure_patch_brings_back_the_new_files(tmp_path: Path) -> None:
    """#872: the patch named new files but did not carry them, so applying it dropped a new test file."""
    repo = make_repo(tmp_path, GEN_TASKS, config=RED)
    repo.write("gen/old.txt", "one\n")
    repo.commit_all("old")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/old.txt", "two\n")
    repo.write("gen/test_new.py", "def test_new():\n    assert True\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert not (repo.root / "gen/test_new.py").exists()  # rolled back
    line = repo.attempts()[-1]
    repo.git("apply", str(repo.root / line["diff"]))
    assert (repo.root / "gen/test_new.py").read_text() == "def test_new():\n    assert True\n"
    assert (repo.root / "gen/old.txt").read_text() == "two\n"


def test_green_archives_the_environment_blocker_verify_recorded(tmp_path: Path) -> None:
    """#796: a later green verify left verify's own env_failed blocker Active."""
    lint = '[gates]\npreset = "none"\nextra = [{ name = "lint", run = "dkify-no-such-tool-xyz --check" }]\n'
    repo = make_repo(tmp_path, GEN_TASKS, config=lint)
    repo.write(BLOCKERS, "# Blockers\n\n## T001-B001 — the vendor API key is pending (2026-10-25)\n**Status**: Active\n"
                         "**Affects**: T001\n")
    repo.commit_all("a person's blocker")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert "## T001-B002 — environment failure (tool_missing)" in (repo.root / BLOCKERS).read_text()
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace("dkify-no-such-tool-xyz --check", "true"))
    repo.dk("task", "verify", "T001", expect=0)
    live, archive = (repo.root / BLOCKERS).read_text(), (repo.root / ARCHIVE).read_text()
    assert "## T001-B002" not in live and "> T001-B002 resolved: see memory/archive/blockers-resolved.md" in live
    assert "## T001-B002 — environment failure (tool_missing)" in archive and "green" in archive
    assert "## T001-B001 — the vendor API key is pending" in live  # a person's blocker stays
    committed = repo.git("show", "--name-only", "--format=", "HEAD").split()
    assert BLOCKERS in committed and ARCHIVE in committed


def test_a_deleted_file_under_an_ignored_directory_commits(tmp_path: Path) -> None:
    """#888: `git add -A` staged the deletion but exited 1 ("paths are ignored"), so green gates ended red."""
    repo = make_repo(tmp_path, "# Tasks\n\n- [ ] T001 Drop bytecode — `pkg/`\n", config=GREEN,
                     files={"pyproject.toml": PYPROJECT, "pkg/m.py": "x = 1\n", "pkg/__pycache__/m.pyc": "bytes\n"})
    repo.write(".gitignore", (repo.root / ".gitignore").read_text() + "__pycache__/\n")
    repo.commit_all("ignore bytecode")
    assert "pkg/__pycache__/m.pyc" in repo.git("ls-files")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    (repo.root / "pkg/__pycache__/m.pyc").unlink()
    repo.dk("task", "verify", "T001", expect=0)
    assert "pkg/__pycache__/m.pyc" not in repo.git("ls-files")
    assert "pkg/__pycache__/m.pyc" in repo.git("show", "--name-only", "--format=", "HEAD").split()
