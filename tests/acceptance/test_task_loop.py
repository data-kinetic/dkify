"""Black-box: the implement loop (`dkify task begin|verify|abandon`) in throwaway git repos.

Each test runs the real `dkify` entry point with DKIFY_HOME in a temp dir.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

FEATURE = "001-demo"
TASKS_REL = f".dk/specs/{FEATURE}/tasks.md"


def sh(cwd: Path, *argv: str) -> str:
    out = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    assert out.returncode == 0, f"{argv}: {out.stderr}"
    return out.stdout


class Repo:
    def __init__(self, root: Path, home: Path):
        self.root = root
        self.env = {**os.environ, "DKIFY_HOME": str(home), "DKIFY_AGENT": "test-agent",
                    "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
                    "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1"}
        for key in ("VIRTUAL_ENV", "CLAUDECODE", "PYTHONPATH"):
            self.env.pop(key, None)

    def dk(self, *argv: str, expect: int | None = None) -> subprocess.CompletedProcess:
        out = subprocess.run([sys.executable, "-m", "dkify", *argv], cwd=self.root, env=self.env,
                             capture_output=True, text=True, timeout=120)
        if expect is not None:
            assert out.returncode == expect, f"dkify {' '.join(argv)} -> {out.returncode}\n{out.stdout}\n{out.stderr}"
        return out

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def git(self, *argv: str) -> str:
        return sh(self.root, "git", *argv)

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def attempts(self) -> list[dict]:
        path = self.root / ".dk/runs/tasks.jsonl"
        return [json.loads(l) for l in path.read_text().splitlines()] if path.is_file() else []

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()


def make_repo(tmp_path: Path, tasks_md: str, config: str = "", files: dict[str, str] | None = None) -> Repo:
    root = tmp_path / "proj"
    root.mkdir()
    repo = Repo(root, tmp_path / "home")
    repo.git("init", "-q", "-b", "main")
    repo.git("config", "user.name", "Test")
    repo.git("config", "user.email", "test@example.com")
    repo.git("config", "commit.gpgsign", "false")
    for rel, text in (files or {}).items():
        repo.write(rel, text)
    repo.dk("init", ".", "--agents", "claude", expect=0)
    if config:
        cfg = root / ".dk/config.toml"
        cfg.write_text(cfg.read_text() + "\n" + config)
    repo.write(TASKS_REL, tasks_md)
    repo.commit_all("setup")
    return repo


PY_TASKS = """# Tasks

## Phase 1 — Core

- [ ] T001 Add calc — `calc.py`, `test_calc.py`
- [ ] T002 [needs:T001] Add more — `more.py`
- [ ] ⏸ T003 (deferred: later) Park this — `park.py`
"""

PYPROJECT = '[project]\nname = "fixture"\nversion = "0"\n'


@pytest.fixture
def pyrepo(tmp_path: Path) -> Repo:
    repo = make_repo(tmp_path, PY_TASKS, config='[rollback]\nprotected_paths = ["evidence/"]\n',
                     files={"pyproject.toml": PYPROJECT, ".gitignore": "__pycache__/\n.pytest_cache/\n"})
    repo.write("notes.txt", "pre-existing untracked\n")
    return repo


def test_green_commits_only_task_paths_and_ticks(pyrepo: Repo) -> None:
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("calc.py", "def add(a, b):\n    return a + b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    out = pyrepo.dk("task", "verify", "T001", expect=0)
    assert "done: T001 committed" in out.stdout
    committed = pyrepo.git("show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == sorted(["calc.py", "test_calc.py", TASKS_REL])
    message = pyrepo.git("log", "-1", "--format=%B")
    assert message.startswith("T001: Add calc")
    run_id = pyrepo.git("log", "-1", "--format=%(trailers:key=Run-Id,valueonly)").strip()
    assert run_id
    assert "- [x] T001" in (pyrepo.root / TASKS_REL).read_text()
    assert (pyrepo.root / "notes.txt").exists()
    assert "notes.txt" in pyrepo.git("status", "--porcelain")
    [line] = pyrepo.attempts()
    assert line["outcome"] == "done" and line["commit"] == pyrepo.head() and line["run_id"] == run_id
    assert line["agent"] == "test-agent" and line["attempt"] == 1
    log = pyrepo.root / line["gates"][0]["log"]
    assert log.is_file() and "1 passed" in log.read_text()
    assert not (pyrepo.root / ".dk/runs/current/T001.json").exists()


def sweep(repo: Repo) -> None:
    """`[verify] undeclared = "commit"`: the pre-#754 sweep, where an undeclared change is the task's."""
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + '\n[verify]\nundeclared = "commit"\n')
    repo.git("commit", "-q", "-m", "sweep undeclared", "--", ".dk/config.toml")


def test_red_rolls_back_keeps_attempt_untracked_and_protected(pyrepo: Repo) -> None:
    sweep(pyrepo)
    pyrepo.write("existing.py", "ORIGINAL = 1\n")
    pyrepo.commit_all("existing")
    before = pyrepo.head()
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("calc.py", "def add(a, b):\n    return a - b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.write("existing.py", "ORIGINAL = 2\n")
    pyrepo.write("evidence/corpus.bin", "precious\n")
    pyrepo.write(f".dk/specs/{FEATURE}/memory/notes.md", "agent notes\n")
    out = pyrepo.dk("task", "verify", "T001", expect=1)
    assert "red:" in out.stdout and "pytest" in out.stdout and "dkify task verify T001" in out.stdout
    assert pyrepo.head() == before
    assert not (pyrepo.root / "calc.py").exists() and not (pyrepo.root / "test_calc.py").exists()
    assert (pyrepo.root / "existing.py").read_text() == "ORIGINAL = 1\n"
    assert (pyrepo.root / "notes.txt").read_text() == "pre-existing untracked\n"
    assert (pyrepo.root / "evidence/corpus.bin").read_text() == "precious\n"
    assert (pyrepo.root / f".dk/specs/{FEATURE}/memory/notes.md").exists()
    line = pyrepo.attempts()[-1]
    assert line["outcome"] == "gate_failed"
    assert line["gates"][-1]["name"] == "pytest" and line["gates"][-1]["passed"] is False
    assert (pyrepo.root / line["gates"][-1]["log"]).is_file()
    ref = line["attempt_ref"]
    assert ref == f"refs/dkify/attempts/{line['run_id']}/T001"
    saved = pyrepo.git("show", f"{ref}:calc.py")
    assert "a - b" in saved
    assert "evidence/corpus.bin" not in pyrepo.git("ls-tree", "-r", "--name-only", ref)
    # the capture bundle (runlog's layout), written by verify and read back by `report issue`
    bundle = pyrepo.root / ".dk/runs" / line["run_id"]
    invocation = json.loads((bundle / "invocation.json").read_text())
    assert invocation["argv"][-2:] == ["verify", "T001"] and invocation["task"] == "T001"
    assert invocation["dkify"]["version"].startswith("3.")
    assert invocation["config_diff"]["rollback.protected_paths"] == {"value": ["evidence/"], "layer": "project"}
    assert line["diff"] == f".dk/runs/{line['run_id']}/diff-at-failure.patch"
    patch = (bundle / "diff-at-failure.patch").read_text()
    assert "ORIGINAL = 2" in patch and "+++ b/calc.py" in patch and "a - b" in patch  # #872: new files with content
    phases = [json.loads(l)["phase"] for l in (bundle / "spans.jsonl").read_text().splitlines()]
    assert phases == ["work", "changes", "gates", "rollback"]
    issue = pyrepo.dk("report", "issue", line["run_id"], expect=0).stdout
    assert "task verify T001" in issue and "`existing.py`" in issue and "rollback.protected_paths" in issue
    assert "gates" in issue and "Timings:" in issue
    # the task stays open; a fixed second attempt goes green as attempt 2
    pyrepo.write("calc.py", "def add(a, b):\n    return a + b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.dk("task", "verify", "T001", expect=0)
    assert pyrepo.attempts()[-1]["attempt"] == 2
    green = pyrepo.root / ".dk/runs" / pyrepo.attempts()[-1]["run_id"]
    assert (green / "gates").is_dir() and not (green / "invocation.json").exists()  # [capture] mode = failures
    assert "evidence/corpus.bin" not in pyrepo.git("show", "--name-only", "--format=", "HEAD")
    assert (pyrepo.root / "evidence/corpus.bin").exists()


def test_begin_refuses_held_and_unmet_needs(pyrepo: Repo) -> None:
    out = pyrepo.dk("task", "begin", "T003", "--feature", FEATURE, expect=2)
    assert "deferred" in out.stdout + out.stderr
    out = pyrepo.dk("task", "begin", "T002", "--feature", FEATURE, expect=2)
    assert "needs T001" in out.stdout + out.stderr
    out = pyrepo.dk("task", "verify", "T001", expect=2)
    assert "task begin T001" in out.stdout + out.stderr


def test_begin_waits_while_a_dependency_awaits_merge(pyrepo: Repo) -> None:
    runs = pyrepo.root / ".dk/runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "tasks.jsonl").write_text(json.dumps({"schema": "dk.task-attempt.v1", "feature": FEATURE, "task": "T001",
                                                  "attempt": 1, "outcome": "done", "commit": "ab" * 20}) + "\n")
    out = pyrepo.dk("task", "begin", "T002", "--feature", FEATURE, expect=2)
    assert "needs T001 (awaiting merge)" in out.stdout and "task begin T001" not in out.stdout
    out = pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=2)
    assert "awaiting merge" in out.stdout


def test_empty_done_and_untouched_declared_outputs_rejected(pyrepo: Repo) -> None:
    sweep(pyrepo)
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    out = pyrepo.dk("task", "verify", "T001", expect=1)
    assert "changed nothing" in out.stdout
    assert pyrepo.attempts()[-1]["rejected"] == "empty_done"
    pyrepo.write("other.py", "x = 1\n")
    out = pyrepo.dk("task", "verify", "T001", expect=1)
    assert "none of the declared outputs" in out.stdout
    assert not (pyrepo.root / "other.py").exists()
    assert pyrepo.attempts()[-1]["rejected"] == "declared_untouched"


def test_a_docs_row_with_nothing_changed_is_still_an_empty_done(tmp_path: Path) -> None:
    """#1006: three docs rows were ticked with `files: []` and nothing written."""
    repo = make_repo(tmp_path, "# Tasks\n\n- [ ] T001 [kind:docs] Document — `docs/guide.md`\n")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    out = repo.dk("task", "verify", "T001", expect=1)
    assert "changed nothing" in out.stdout
    assert repo.attempts()[-1]["rejected"] == "empty_done"
    assert "- [ ] T001" in (repo.root / TASKS_REL).read_text()


def test_a_docs_row_that_changed_only_evidence_is_allowed(tmp_path: Path) -> None:
    """The exemption the empty-done rule keeps: a docs row writes its own verification evidence."""
    repo = make_repo(tmp_path, "# Tasks\n\n- [ ] T001 [kind:docs] Document — `docs/guide.md`\n")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write(f".dk/specs/{FEATURE}/verification/T001.md", "checked by hand\n")
    assert "done: T001" in repo.dk("task", "verify", "T001", expect=0).stdout


def test_an_undeclared_new_file_committed_on_green_is_named(pyrepo: Repo) -> None:
    """#1005: `verify.undeclared = new` committed another lane's untracked file without saying so."""
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("calc.py", "def add(a, b):\n    return a + b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.write("future/13-tailnet-cleanup.md", "another session's note\n")
    out = pyrepo.dk("task", "verify", "T001", expect=0)
    assert "undeclared new file(s) are committed" in out.stdout + out.stderr
    assert "future/13-tailnet-cleanup.md" in out.stdout + out.stderr


def test_abandon_rolls_back_and_records(pyrepo: Repo) -> None:
    before = pyrepo.head()
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("calc.py", "half written\n")
    pyrepo.dk("task", "abandon", "T001", expect=0)
    assert not (pyrepo.root / "calc.py").exists() and pyrepo.head() == before
    assert (pyrepo.root / "notes.txt").exists()
    line = pyrepo.attempts()[-1]
    assert line["outcome"] == "abandoned" and line["attempt_ref"]


GEN_TASKS = "# Tasks\n\n- [ ] T001 Generate — `gen/`\n"


def test_rollback_refuses_beyond_max_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\nextra = [{ name = "red", run = "sh -c \'exit 1\'" }]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    for i in range(101):
        repo.write(f"gen/f{i:03d}.txt", "x\n")
    out = repo.dk("task", "verify", "T001", expect=1)
    assert "REFUSED" in out.stdout and "101 files" in out.stdout
    assert len(list((repo.root / "gen").iterdir())) == 101
    line = repo.attempts()[-1]
    assert line["outcome"] == "gate_failed" and line["rollback"] == "refused" and line["attempt_ref"] is None


def test_missing_tool_is_env_failed_not_rolled_back(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS,
                     config='[gates]\npreset = "none"\nextra = [{ name = "lint", run = "dkify-no-such-tool-xyz --check" }]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    out = repo.dk("task", "verify", "T001", expect=1)
    assert "env_failed" in out.stdout and "Nothing was rolled back" in out.stdout
    assert "worktree_setup" not in out.stdout  # the main checkout: no dependency hint
    assert (repo.root / "gen/a.txt").exists()
    line = repo.attempts()[-1]
    assert line["outcome"] == "env_failed" and line["blockers"] == ["T001-B001"]
    assert line["gates"][0]["exit"] == 127
    blockers = (repo.root / f".dk/specs/{FEATURE}/memory/blockers.md").read_text()
    assert "## T001-B001 — environment failure (tool_missing)" in blockers
    # a second identical failure does not duplicate the blocker
    repo.dk("task", "verify", "T001", expect=1)
    assert (repo.root / f".dk/specs/{FEATURE}/memory/blockers.md").read_text().count("T001-B001") == 1


def test_missing_tool_in_a_worktree_names_worktree_setup(tmp_path: Path) -> None:
    """#605: a swarm worktree without [execution] worktree_setup has no node_modules, .venv…: say so."""
    repo = make_repo(tmp_path, GEN_TASKS,
                     config='[gates]\npreset = "none"\nextra = [{ name = "lint", run = "dkify-no-such-tool-xyz --check" }]\n')
    repo.git("worktree", "add", "-q", "-b", "lane", str(tmp_path / "wt"))
    lane = Repo(tmp_path / "wt", tmp_path / "home")
    lane.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    lane.write("gen/a.txt", "work\n")
    out = lane.dk("task", "verify", "T001", expect=1)
    assert "env_failed" in out.stdout
    assert "this worktree may be missing its dependencies: set [execution] worktree_setup" in out.stdout


def test_exit_127_at_runtime_is_env_failed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS,
                     config='[gates]\npreset = "none"\nextra = [{ name = "gone", run = "sh -c \'exit 127\'" }]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert repo.attempts()[-1]["outcome"] == "env_failed"
    assert (repo.root / "gen/a.txt").exists()


def test_forbid_output_fails_a_zero_test_run(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config=(
        '[gates]\npreset = "none"\n'
        'extra = [{ name = "tests", run = "echo collected 0 items", forbid_output = ["collected 0 items"] }]\n'))
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    out = repo.dk("task", "verify", "T001", expect=1)
    assert "forbidden 'collected 0 items'" in out.stdout
    assert not (repo.root / "gen/a.txt").exists()
    assert repo.attempts()[-1]["outcome"] == "gate_failed"


def test_attribution_dkify_sets_author_and_trailer(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='attribution = "dkify"\n[gates]\npreset = "none"\n')
    # attribution is a top-level key, so it must precede the tables: rewrite the config cleanly
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text('agents = ["claude"]\nattribution = "dkify"\n\n[gates]\npreset = "none"\n')
    repo.commit_all("config")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "work\n")
    repo.dk("task", "verify", "T001", expect=0)
    assert repo.git("log", "-1", "--format=%an <%ae>").strip() == "Dkify by Data Kinetic <dkify@datakinetic.com>"
    body = repo.git("log", "-1", "--format=%B").rstrip()
    assert body.endswith("Co-Authored-By: Dkify <dkify@datakinetic.com>")
    assert repo.git("log", "-1", "--format=%(trailers:key=Run-Id,valueonly)").strip()


def test_json_mode_and_attempt_schema(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n')
    out = repo.dk("--json", "task", "begin", "T001", "--feature", FEATURE, expect=0)
    events = [json.loads(l) for l in out.stdout.splitlines()]
    assert events[-1]["event"] == "result" and events[-1]["task"] == "T001"
    repo.write("gen/a.txt", "work\n")
    out = repo.dk("task", "verify", "T001", "--json", expect=0)
    events = [json.loads(l) for l in out.stdout.splitlines()]
    assert any(e["event"] == "gate.result" and e["name"] == "ok" for e in events)
    [line] = repo.attempts()
    required = {"schema": str, "ts": str, "feature": str, "task": str, "attempt": int, "run_id": str, "agent": str,
                "lane": str, "outcome": str, "gates": list, "files": list, "blockers": list, "duration_ms": int}
    for key, kind in required.items():
        assert isinstance(line[key], kind), key
    assert line["schema"] == "dk.task-attempt.v1" and line["lane"] == "mid"
    assert set(line["gates"][0]) >= {"name", "exit", "passed", "ms", "log"}
    assert line["files"] == ["gen/a.txt"]


def test_gates_list_and_run(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n')
    out = repo.dk("gates", "list", expect=0)
    assert "ok" in out.stdout and "preset: none" in out.stdout
    repo.dk("gates", "run", expect=0)


def test_pre_dirty_files_staged_adds_and_deletions(tmp_path: Path) -> None:
    tasks_md = "# Tasks\n\n- [ ] T001 Rework — `a.txt`, `b.txt`, `c.txt`\n- [ ] T002 Rework again — `b.txt`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "red", run = "false" }]\n',
                     files={"a.txt": "a0\n", "b.txt": "b0\n", "user.txt": "u0\n"})
    repo.write("user.txt", "user's own edit\n")          # dirty before begin, never the task's
    repo.write("a.txt", "a-dirty\n")                     # dirty before begin, then changed by the task
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("a.txt", "a-task\n")
    (repo.root / "b.txt").unlink()
    repo.write("c.txt", "c-new\n")
    repo.git("add", "c.txt")
    repo.dk("task", "verify", "T001", expect=1)
    assert (repo.root / "a.txt").read_text() == "a-dirty\n"
    assert (repo.root / "b.txt").read_text() == "b0\n"
    assert not (repo.root / "c.txt").exists() and "c.txt" not in repo.git("ls-files")
    assert (repo.root / "user.txt").read_text() == "user's own edit\n"
    assert "user.txt" not in repo.attempts()[-1]["files"]
    # green path: a deletion is committed, the user's unrelated dirty file is not
    repo.dk("task", "abandon", "T001", expect=0)
    cfg = repo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text().replace('run = "false"', 'run = "true"'))
    repo.git("commit", "-q", "-m", "green gate", "--", ".dk/config.toml")
    repo.dk("task", "begin", "T002", "--feature", FEATURE, expect=0)
    (repo.root / "b.txt").unlink()
    repo.dk("task", "verify", "T002", expect=0)
    committed = repo.git("show", "--name-status", "--format=", "HEAD")
    assert "D\tb.txt" in committed and "user.txt" not in committed and ".dk/config.toml" not in committed


def test_a_deletion_the_task_already_staged_is_committed(tmp_path: Path) -> None:
    """`git rm` / `git apply --index` stage the deletion, so the path is in neither the working tree
    nor the index and `git add -A -- path` refused it ("pathspec did not match"), after green gates."""
    tasks_md = "# Tasks\n\n- [ ] T001 Drop the old core readme — `core/README.md`, `keep.py`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n',
                     files={"core/README.md": "old\n", "keep.py": "x = 1\n"})
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.git("rm", "-q", "core/README.md")
    repo.write("keep.py", "x = 2\n")
    repo.dk("task", "verify", "T001", expect=0)
    committed = repo.git("show", "--name-status", "--format=", "HEAD")
    assert "D\tcore/README.md" in committed and "M\tkeep.py" in committed


def test_a_listed_plugin_gate_that_is_not_installed_fails_closed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\nplugins = ["ghost"]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "a\n")
    res = repo.dk("task", "verify", "T001", expect=1)
    assert "plugin gate ghost" in res.stdout + res.stderr
    last = repo.attempts()[-1]
    assert last["outcome"] == "gate_failed" and last["plugin_gates"]["ghost"]["exit"] == 2


@pytest.mark.parametrize("work_dir,name", [("plans", "work-order.md"), ("intents", "001-work-order.md")])
def test_a_declared_plans_file_is_committed_with_the_task(tmp_path: Path, work_dir: str, name: str) -> None:
    """Reported through `dkify feedback` (dk-os 014 T011): a row declaring a .dk/plans/ file got
    only its other files committed, and the plan edit was left behind with no warning."""
    work_path, scratch_path = f".dk/{work_dir}/{name}", f".dk/{work_dir}/002-not-declared.md"
    tasks_md = f"# Tasks\n\n- [ ] T001 Runbook and work order — `docs/runbook.md`, `{work_path}`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n',
                     files={work_path: "v1\n"})
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("docs/runbook.md", "# runbook\n")
    repo.write(work_path, "v2\n")
    repo.write(scratch_path, "scratch\n")
    repo.dk("task", "verify", "T001", expect=0)
    committed = repo.git("show", "--name-only", "--format=", "HEAD")
    assert "docs/runbook.md" in committed and work_path in committed
    assert scratch_path not in committed  # undeclared pipeline files stay out, as before


def test_a_declared_file_already_changed_at_begin_is_committed(tmp_path: Path) -> None:
    """Reported through `dkify feedback` (dec33171, dk-os 014 T023): the work was done before
    `task begin`, so begin recorded it as pre-existing and verify left the declared files out
    (empty_done, then a partial commit). A declared file is the task's; an undeclared one is not."""
    tasks_md = "# Tasks\n\n- [ ] T001 Wire the CLI — `src/cli.py`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n',
                     files={"src/cli.py": "v1\n", "notes.txt": "n1\n"})
    repo.write("src/cli.py", "v2, written before begin\n")
    repo.write("notes.txt", "the user's own edit\n")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    res = repo.dk("task", "verify", "T001", expect=0)
    committed = repo.git("show", "--name-only", "--format=", "HEAD")
    assert "src/cli.py" in committed and "notes.txt" not in committed
    assert "already changed before" in res.stdout + res.stderr


def test_declared_new_files_written_before_begin_are_committed(tmp_path: Path) -> None:
    """dk-harnesses 002 T023 (swarm lane): five new `plugins/plane/skills/stage-*/SKILL.md` existed at
    `task begin`, so verify warned "declared output(s) not touched", went green, and committed only the
    README. A declared new file is the task's; an undeclared one is not."""
    tasks_md = "# Tasks\n\n- [ ] T001 Plane skills — `plugins/plane/skills/`, `plugins/plane/README.md`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n')
    repo.write("plugins/plane/skills/stage-a/SKILL.md", "a\n")
    repo.write("scratch.txt", "someone else's\n")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("plugins/plane/README.md", "# plane\n")
    res = repo.dk("task", "verify", "T001", expect=0)
    committed = repo.git("show", "--name-only", "--format=", "HEAD")
    assert "plugins/plane/skills/stage-a/SKILL.md" in committed and "scratch.txt" not in committed
    assert "not touched" not in res.stdout + res.stderr and "already changed before" in res.stdout + res.stderr


def test_verify_refuses_when_agent_committed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config='[gates]\npreset = "none"\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("gen/a.txt", "x\n")
    repo.commit_all("agent committed")
    out = repo.dk("task", "verify", "T001", expect=2)
    assert "HEAD moved" in out.stdout + out.stderr and "dkify task rebegin T001" in out.stdout + out.stderr


def test_rebegin_adopts_the_new_head_and_verifies_only_uncommitted_work(tmp_path: Path) -> None:
    """#874: the HEAD-moved hint was `git reset --soft`, which agents' permissions block, and after it staged
    bookkeeping from the reset-away commits landed in the task's commit (#875)."""
    repo = make_repo(tmp_path, GEN_TASKS, config=GREEN)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write(f".dk/specs/{FEATURE}/memory/blockers.md", "# Blockers\n")
    repo.commit_all("docs: bookkeeping mid-task")
    adopted = repo.head()
    repo.write("gen/a.txt", "x\n")
    res = repo.dk("--json", "task", "rebegin", "T001", expect=0)
    assert "bookkeeping mid-task" in res.stdout
    snap = json.loads((repo.root / ".dk/runs/current/T001.json").read_text())
    assert snap["pre_sha"] == adopted
    repo.dk("task", "verify", "T001", expect=0)
    assert repo.git("rev-parse", "HEAD~1").strip() == adopted  # the adopted commit stays, the task's follows it
    committed = repo.git("show", "--name-only", "--format=", "HEAD").split()
    assert "gen/a.txt" in committed and not any("blockers.md" in c for c in committed)


def test_rebegin_refuses_rewritten_history(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, GEN_TASKS, config=GREEN)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.git("commit", "-q", "--amend", "-m", "rewritten", "--allow-empty")
    out = repo.dk("task", "rebegin", "T001", expect=2)
    assert "does not descend" in out.stdout + out.stderr


@pytest.mark.parametrize("staged", [True, False])
def test_a_foreign_edit_after_begin_is_neither_committed_nor_rolled_back(pyrepo: Repo, staged: bool) -> None:
    """#754 (staged by another session) and #752 (unstaged): verify swept every change since begin."""
    pyrepo.write("theirs.py", "THEIRS = 1\n")
    pyrepo.commit_all("theirs")
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("theirs.py", "THEIRS = 2\n")  # another session, mid-task
    pyrepo.write("their_new.py", "NEW = 1\n")
    if staged:
        pyrepo.git("add", "theirs.py", "their_new.py")
    pyrepo.write("calc.py", "def add(a, b):\n    return a - b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    red = pyrepo.dk("task", "verify", "T001", expect=1)
    assert "theirs.py" in red.stdout + red.stderr  # named as left alone
    assert (pyrepo.root / "theirs.py").read_text() == "THEIRS = 2\n"
    assert (pyrepo.root / "their_new.py").read_text() == "NEW = 1\n"  # never removed, staged or not
    assert not (pyrepo.root / "calc.py").exists()  # the task's own declared work is still rolled back
    pyrepo.write("calc.py", "def add(a, b):\n    return a + b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.dk("task", "verify", "T001", expect=0)
    committed = pyrepo.git("show", "--name-only", "--format=", "HEAD").split()
    assert "calc.py" in committed and "theirs.py" not in committed and ("their_new.py" in committed) is not staged
    assert (pyrepo.root / "theirs.py").read_text() == "THEIRS = 2\n" and (pyrepo.root / "their_new.py").is_file()


@pytest.mark.parametrize("mode", ["new", "leave"])
def test_an_undeclared_sync_managed_edit_survives_a_red_verify(pyrepo: Repo, mode: str) -> None:
    """#881 review: a background sync's .gitignore edit was not foreign, so a red verify restored it."""
    cfg = pyrepo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + f'\n[verify]\nundeclared = "{mode}"\n')
    pyrepo.commit_all("mode")
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    gi = pyrepo.root / ".gitignore"
    theirs = gi.read_text() + "theirs/\n"
    gi.write_text(theirs)  # a background `dkify sync`, mid-task
    pyrepo.write("calc.py", "def add(a, b):\n    return a - b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.dk("task", "verify", "T001", expect=1)
    assert gi.read_text() == theirs and not (pyrepo.root / "calc.py").exists()


def test_undeclared_leave_keeps_new_files_out_too(pyrepo: Repo) -> None:
    cfg = pyrepo.root / ".dk/config.toml"
    cfg.write_text(cfg.read_text() + '\n[verify]\nundeclared = "leave"\n')
    pyrepo.git("commit", "-q", "-m", "strict", "--", ".dk/config.toml")
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("helper.py", "H = 1\n")
    pyrepo.write("calc.py", "def add(a, b):\n    return a + b\n")
    pyrepo.write("test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 2) == 4\n")
    pyrepo.dk("task", "verify", "T001", expect=0)
    assert "helper.py" not in pyrepo.git("show", "--name-only", "--format=", "HEAD").split()
    assert (pyrepo.root / "helper.py").read_text() == "H = 1\n"


def test_only_foreign_changes_is_an_empty_done_that_keeps_them(pyrepo: Repo) -> None:
    pyrepo.write("other.py", "x = 0\n")
    pyrepo.commit_all("other")
    pyrepo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    pyrepo.write("other.py", "x = 1\n")
    out = pyrepo.dk("task", "verify", "T001", expect=1)
    assert "changed nothing it declares" in out.stdout and (pyrepo.root / "other.py").read_text() == "x = 1\n"


GREEN = '[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n'
RED = '[gates]\npreset = "none"\nextra = [{ name = "red", run = "sh -c \'exit 1\'" }]\n'


def test_declared_sync_managed_file_is_committed(tmp_path):
    """tilly-tally: a task declaring .gitignore had its own edits silently left uncommitted."""
    repo = make_repo(tmp_path, "- [ ] T001 Set up the package — `src/pkg.py`, `.gitignore`\n", config=GREEN)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("src/pkg.py", "x = 1\n")
    gi = repo.root / ".gitignore"
    gi.write_text(gi.read_text() + "var/\n.venv/\n")
    repo.dk("task", "verify", "T001", "--feature", FEATURE, expect=0)
    assert repo.git("status", "--porcelain").strip() == ""
    assert "var/" in repo.git("show", "HEAD:.gitignore")


def test_undeclared_sync_managed_change_alone_is_an_empty_done(tmp_path):
    repo = make_repo(tmp_path, "- [ ] T001 Add the thing — `src/thing.py`\n", config=GREEN)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    agents = repo.root / "AGENTS.md"
    agents.write_text(agents.read_text() + "\nnotes\n")
    out = repo.dk("--json", "task", "verify", "T001", "--feature", FEATURE)
    assert out.returncode == 1 and "empty_done" in out.stdout


def test_red_rolls_back_a_declared_gitignore_edit(tmp_path):
    repo = make_repo(tmp_path, "- [ ] T001 Set up — `src/pkg.py`, `.gitignore`\n", config=RED)
    before = (repo.root / ".gitignore").read_text()
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("src/pkg.py", "x = 1\n")
    (repo.root / ".gitignore").write_text(before + "var/\n")
    repo.dk("task", "verify", "T001", "--feature", FEATURE, expect=1)
    assert (repo.root / ".gitignore").read_text() == before


def test_undeclared_sync_managed_change_is_not_absorbed_by_an_open_task(tmp_path):
    """tilly-tally: a background `setup --sync-all` rewrote AGENTS.md while T011 was open, and
    verify committed it into T011. Undeclared sync-managed changes are not the task's."""
    repo = make_repo(tmp_path, "- [ ] T001 Add the thing — `src/thing.py`\n", config=GREEN)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("src/thing.py", "x = 1\n")
    agents = repo.root / "AGENTS.md"
    agents.write_text(agents.read_text() + "\nre-rendered by a background sync\n")
    repo.dk("task", "verify", "T001", "--feature", FEATURE, expect=0)
    assert "AGENTS.md" not in repo.git("show", "--stat", "--format=", "HEAD")
    assert repo.git("status", "--porcelain").strip() == "M AGENTS.md"  # left for its owner


def test_spec_edits_made_during_a_task_land_with_its_code(tmp_path):
    """tilly-tally: contracts amended mid-task stayed ` M` with no owner. Doc changes the task
    makes in its own feature dir are committed with it; pre-existing ones are not swept in."""
    repo = make_repo(tmp_path, "- [ ] T001 Add the importer — `src/importer.py`\n", config=GREEN,
                     files={f".dk/specs/{FEATURE}/contracts/csv.md": "reject: bad row\n",
                            f".dk/specs/{FEATURE}/analysis.json": "[]\n"})
    (repo.root / f".dk/specs/{FEATURE}/analysis.json").write_text('[{"id": "A1"}]\n')  # dirty before begin
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("src/importer.py", "x = 1\n")
    repo.write(f".dk/specs/{FEATURE}/contracts/csv.md", "reject: bad row, with the column name\n")
    repo.dk("task", "verify", "T001", "--feature", FEATURE, expect=0)
    shown = repo.git("show", "--stat", "--format=", "HEAD")
    assert "contracts/csv.md" in shown and "src/importer.py" in shown
    assert "analysis.json" not in shown  # dirty before the task began: not this task's


def test_red_verify_survives_its_task_pointer_vanishing(tmp_path):
    """dkify feedback 28d6fbed (×7, swarm lanes, 3.6.4): the pointer .dk/runs/current/<task>.json was gone by
    the time a red verify rotated the run, and verify crashed (exit 70) after recording the attempt."""
    gone = '[gates]\npreset = "none"\nextra = [{ name = "red", run = "rm -f .dk/runs/current/T001.json; exit 1" }]\n'
    repo = make_repo(tmp_path, GEN_TASKS, config=gone)
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    first = json.loads((repo.root / ".dk/runs/current/T001.json").read_text())["run_id"]
    repo.write("gen/a.txt", "x\n")
    repo.dk("task", "verify", "T001", expect=1)  # red, not a crash
    pointer = json.loads((repo.root / ".dk/runs/current/T001.json").read_text())
    assert pointer["task"] == "T001" and pointer["run_id"] != first  # still open, on a fresh run


def test_red_rolls_back_a_new_file_staged_then_changed_again(tmp_path: Path) -> None:
    """#726: staged content differing from both HEAD and the working copy made `git rm --cached` fail."""
    tasks_md = "# Tasks\n\n- [ ] T001 Add — `c.txt`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "red", run = "false" }]\n')
    pre = repo.head()
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("c.txt", "one\n")
    repo.git("add", "c.txt")
    repo.write("c.txt", "two\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert not (repo.root / "c.txt").exists() and "c.txt" not in repo.git("ls-files") and repo.head() == pre


def test_plugin_logs_are_not_task_work_and_survive_a_rollback(tmp_path: Path) -> None:
    """#729: a plugin's jev.jsonl is neither the task's file nor rolled back; its jev.yaml config still is."""
    tasks_md = "# Tasks\n\n- [ ] T001 Add — `c.txt`\n"
    repo = make_repo(tmp_path, tasks_md, config='[gates]\npreset = "none"\nextra = [{ name = "red", run = "false" }]\n')
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("c.txt", "work\n")
    repo.write(".dk/plugins/jev/jev.jsonl", "{}\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert (repo.root / ".dk/plugins/jev/jev.jsonl").exists() and not (repo.root / "c.txt").exists()
    assert repo.attempts()[-1]["files"] == ["c.txt"]


NONE = '[gates]\npreset = "none"\n'


def test_a_declared_gitignored_render_is_left_out_with_a_warning(tmp_path: Path) -> None:
    """#960: `git add` refuses a gitignored path; a dkify-owned render is the scaffold's, not the task's."""
    tasks = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Render and code — `renders/out.md`, `calc.py`\n"
    repo = make_repo(tmp_path, tasks, config=NONE, files={".gitignore": "renders/\n"})
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("renders/out.md", "generated\n")
    repo.write("calc.py", "x = 1\n")
    out = repo.dk("task", "verify", "T001", expect=0)
    assert "declared output(s) not touched: renders/out.md" in out.stderr  # gitignored: never the task's to commit
    committed = repo.git("show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == sorted(["calc.py", TASKS_REL]), committed
    assert (repo.root / "renders/out.md").is_file()


def test_a_file_a_gate_writes_lands_with_the_declared_task(tmp_path: Path) -> None:
    """#962: a gate may rewrite a declared file after the change set was taken; it is still the task's."""
    tasks = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Fill the lock — `lock.txt`, `calc.py`\n"
    repo = make_repo(tmp_path, tasks, config=NONE + '\n[[gates.extra]]\nname = "lock"\nrun = "echo more >> lock.txt"\n')
    repo.write("lock.txt", "one\n")
    repo.commit_all("lock")
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    repo.write("calc.py", "x = 1\n")
    out = repo.dk("task", "verify", "T001", expect=0)
    assert "changed while the gates ran and land with the task: lock.txt" in out.stderr
    assert "lock.txt" in repo.git("show", "--name-only", "--format=", "HEAD")
    assert "lock.txt" not in repo.git("status", "--porcelain")


def test_red_puts_the_sync_record_back_with_the_tree(tmp_path: Path) -> None:
    """#964: a rollback that restores the renders must restore the record that describes them."""
    tasks = "# Tasks\n\n## Phase 1 — Core\n\n- [ ] T001 Break it — `calc.py`\n"
    repo = make_repo(tmp_path, tasks, config=NONE + '\n[[gates.extra]]\nname = "red"\nrun = "false"\n')
    repo.dk("sync", expect=0)
    record = repo.root / ".dk/.sync.json"
    before = record.read_bytes()
    repo.dk("task", "begin", "T001", "--feature", FEATURE, expect=0)
    record.write_text('{"entries": {}, "schema": "dk.sync.v1"}\n')  # what a sync mid-task leaves behind
    repo.write("calc.py", "x = 1\n")
    repo.dk("task", "verify", "T001", expect=1)
    assert record.read_bytes() == before


def test_a_gitignored_declared_path_is_named_before_git_can_refuse_it(tmp_path: Path) -> None:
    """#960: the filter that keeps `git add` from failing on a declared path dkify does not own."""
    from dkify import taskrun

    repo = make_repo(tmp_path, PY_TASKS, files={".gitignore": "renders/\n"})
    repo.write("renders/out.md", "generated\n")
    assert taskrun._ignored(repo.root, ["renders/out.md", "calc.py"]) == {"renders/out.md"}
    assert taskrun._ignored(repo.root, []) == set()
