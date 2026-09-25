"""`gate-changed.sh` — the diff-scoped ruff/mypy gate (issue #38, #57.3).

#57.3: the old collection ran inside a `<(…)` process substitution, which `set -euo
pipefail` cannot reach — ANY git failure degraded to "no Python files changed, exit 0",
silently disabling the gate. The rewrite collects into a temp file, checks the git exit
status, and REFUSES to report green when git fails.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "scripts" / "gate-changed.sh"


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], capture_output=True)
    for k, v in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", k, v], cwd=tmp_path, capture_output=True)
    (tmp_path / "src").mkdir()
    (tmp_path / "README.md").write_text("base\n")  # a real file, so the base commit exists
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=tmp_path, capture_output=True)
    return tmp_path


#: Variables the script reads that a caller's environment must not leak in. `dkify
#: implement` exports DK_VENV (and a venv-first PATH) to every gate, so under dkify's own
#: gate the suite inherited the parent's venv and `test_a_missing_tool_exits_127_not_green`
#: found a real ruff there (#261). Each test states the venv it means, or gets none.
_INHERITED = ("DK_VENV", "VIRTUAL_ENV")


def _run(project: Path, tool: str = "fake", *, env_extra: dict | None = None):
    env = {k: v for k, v in os.environ.items() if k not in _INHERITED}
    env.update(env_extra or {})
    return subprocess.run(
        ["bash", str(TEMPLATE), tool],
        cwd=str(project), capture_output=True, text=True, env=env,
    )


def test_no_python_changed_reports_green(project):
    """A task that edited only markdown has nothing for the tools to say — exit 0."""
    (project / "README.md").write_text("hi\n")
    proc = _run(project)
    assert proc.returncode == 0, proc.stderr
    assert "no Python files changed" in proc.stdout


def test_a_git_failure_refuses_to_report_green(project, tmp_path):
    """#57.3. The old script turned ANY git failure into "no Python files changed, exit
    0". A git that errors mid-enumeration must exit non-zero with a refusal, never a
    green — a gate that reports green without running is worse than a red one."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    (fakebin / "git").write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$1" = "diff" ]; then echo "fatal: corrupt index" >&2; exit 1; fi\n'
        'exec /usr/bin/git "$@"\n'
    )
    (fakebin / "git").chmod(0o755)

    (project / "src" / "a.py").write_text("x = 1\n")
    proc = _run(project, env_extra={"PATH": f"{fakebin}:{os.environ['PATH']}"})
    assert proc.returncode != 0
    assert "refusing to report green" in proc.stderr
    assert "no Python files changed" not in proc.stdout


def test_a_missing_tool_exits_127_not_green(project):
    """A tool that isn't installed is 'never ran' (127), the runtime half of #63 — the
    distinction the engine maps to gate_unavailable instead of a rollback."""
    venv = project / ".dk" / ".venv"
    (venv / "bin").mkdir(parents=True)
    (project / "src" / "a.py").write_text("x = 1\n")
    proc = _run(project, tool="ruff")
    assert proc.returncode == 127
    assert "setup-runtime.sh" in proc.stderr


def test_an_inherited_dk_venv_does_not_leak_into_the_script(project, tmp_path, monkeypatch):
    """#261. The gate runner exports DK_VENV; a venv there that HAS the tool must not turn
    this project's missing tool into a green run. The script resolves the project's own
    `.dk/.venv` only when the test says so."""
    parent = tmp_path / "parent-venv"
    (parent / "bin").mkdir(parents=True)
    (parent / "bin" / "ruff").write_text("#!/usr/bin/env bash\nexit 0\n")
    (parent / "bin" / "ruff").chmod(0o755)
    monkeypatch.setenv("DK_VENV", str(parent))

    (project / ".dk" / ".venv" / "bin").mkdir(parents=True)
    (project / "src" / "a.py").write_text("x = 1\n")
    proc = _run(project, tool="ruff")
    assert proc.returncode == 127, (proc.stdout, proc.stderr)


def test_the_tool_runs_over_the_changed_python_files(project):
    """The happy path: a tool whose name is passed through, run over ONLY the changed
    python files (the whole point of the diff scoping, issue #38)."""
    venv = project / ".dk" / ".venv"
    (venv / "bin").mkdir(parents=True)
    log = project / "call.log"
    (venv / "bin" / "fake").write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$@" >> {log}\n'
        "exit 0\n"
    )
    (venv / "bin" / "fake").chmod(0o755)

    (project / "src" / "a.py").write_text("x = 1\n")
    (project / "src" / "b.py").write_text("y = 2\n")
    (project / "README.md").write_text("noise\n")  # not python — must not be passed
    proc = _run(project, tool="fake")
    assert proc.returncode == 0, proc.stderr
    args = log.read_text().splitlines()
    assert sorted(args) == ["src/a.py", "src/b.py"], args

def _fake_tool(project: Path) -> Path:
    venv = project / ".dk" / ".venv"
    (venv / "bin").mkdir(parents=True, exist_ok=True)
    log = project / "call.log"
    (venv / "bin" / "fake").write_text(
        "#!/usr/bin/env bash\n" f'printf "%s\\n" "$@" >> {log}\n' "exit 0\n"
    )
    (venv / "bin" / "fake").chmod(0o755)
    return log


def test_vendored_code_is_not_handed_to_the_tool(project):
    """DK-OS-v3 Stage 0. Upstream Python filed byte-identical (with sha256 provenance) under
    vendor/, third_party/ or .dk/briefs/ must not be linted: the task may not edit it, so a
    gate over it can never go green. ruff's exclude does not apply to explicit paths and
    mypy's never does, so the script filters before it execs."""
    log = _fake_tool(project)
    for rel in ("vendor/up/routing.py", "third_party/x/y.py", ".dk/briefs/b/validate_contract.py",
                "src/mine.py"):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text("x = 1\n")
    proc = _run(project, tool="fake")
    assert proc.returncode == 0, proc.stderr
    assert log.read_text().splitlines() == ["src/mine.py"]
    assert "excluded" in proc.stdout


def test_a_project_excludes_its_own_paths_in_dk_gate_exclude(project):
    log = _fake_tool(project)
    (project / ".dk").mkdir(exist_ok=True)
    (project / ".dk" / "gate-exclude").write_text("# upstream, kept verbatim\npkg/generated/*\n\n")
    for rel in ("pkg/generated/api.py", "pkg/real.py"):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_text("x = 1\n")
    proc = _run(project, tool="fake")
    assert proc.returncode == 0, proc.stderr
    assert log.read_text().splitlines() == ["pkg/real.py"]


def test_only_excluded_files_changed_reports_green_without_running(project):
    log = _fake_tool(project)
    (project / "vendor").mkdir()
    (project / "vendor" / "up.py").write_text("x = 1\n")
    proc = _run(project, tool="fake")
    assert proc.returncode == 0, proc.stderr
    assert not log.exists()
    assert "excluded" in proc.stdout
