"""`dkify init` builds `.dk/.venv`, and never fails because it could not. [NOLOG]

The suite's conftest sets DKIFY_SKIP_RUNTIME_SETUP so the hundreds of other `init` calls build
nothing; every test here clears it first, and replaces the script runner with a recorder
(except the last, which runs the real script against an interpreter that cannot build a venv).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import runtime_setup

runner = CliRunner()


class _Recorder:
    def __init__(self, returncode: int = 0, raises: BaseException | None = None):
        self.calls: list[tuple[list[str], dict]] = []
        self.returncode = returncode
        self.raises = raises

    def __call__(self, cmd, **kwargs):
        self.calls.append(([str(c) for c in cmd], kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.returncode)


def _init(tmp_path: Path, monkeypatch, *extra: str):
    monkeypatch.chdir(tmp_path)
    return runner.invoke(app, ["init", "p", "--ai", "claude", "--no-git", "--no-interactive", *extra])


@pytest.fixture
def recorder(monkeypatch):
    monkeypatch.delenv(runtime_setup.SKIP_ENV, raising=False)
    rec = _Recorder()
    monkeypatch.setattr(runtime_setup, "_run", rec)
    return rec


def test_init_runs_the_projects_own_setup_runtime_script_once(tmp_path, monkeypatch, recorder):
    result = _init(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert len(recorder.calls) == 1
    argv, kwargs = recorder.calls[0]
    assert argv[-1] == str(tmp_path / ".dk" / "scripts" / "bash" / "setup-runtime.sh")
    assert Path(kwargs["cwd"]) == tmp_path
    assert "runtime venv ready" in result.output


def test_the_venv_is_built_after_the_scaffold_it_installs_from(tmp_path, monkeypatch, recorder):
    """Runtime setup runs last, after config, bootstrap and ignore artifacts exist."""
    seen: dict[str, bool] = {}

    def run(cmd, **kwargs):
        seen["gitignore"] = ".dk/.venv/" in (tmp_path / ".gitignore").read_text()
        seen["distributor"] = (tmp_path / ".dk" / "distributor.yaml").is_file()
        seen["bootstrap"] = (tmp_path / ".dk/scripts/bash/distributor-bootstrap.sh").is_file()
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(runtime_setup, "_run", run)
    result = _init(tmp_path, monkeypatch, "--distributor", "on")

    assert result.exit_code == 0, result.output
    from dkify.dkd_runtime import source_dir
    assert (source_dir() / "pyproject.toml").is_file()
    assert seen == {"gitignore": True, "distributor": True, "bootstrap": True}


@pytest.mark.parametrize(
    "rec,detail",
    [
        (_Recorder(returncode=1), "exited 1"),
        (_Recorder(raises=subprocess.TimeoutExpired("bash", 900)), "did not finish"),
        (_Recorder(raises=OSError("exec format error")), "could not start"),
    ],
    ids=["script-fails", "timeout", "cannot-exec"],
)
def test_a_runtime_that_cannot_be_built_is_reported_and_init_still_succeeds(
    tmp_path, monkeypatch, recorder, rec, detail
):
    monkeypatch.setattr(runtime_setup, "_run", rec)

    result = _init(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "Runtime venv not built" in result.output
    assert detail in result.output
    assert "gate_unavailable" in result.output
    assert "bash .dk/scripts/bash/setup-runtime.sh" in result.output
    assert (tmp_path / ".dk" / "manifest.json").is_file(), "the scaffold is complete regardless"


def test_no_bash_is_reported_without_trying(tmp_path, monkeypatch, recorder):
    monkeypatch.setattr(runtime_setup, "_which", lambda name: None)

    result = _init(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert recorder.calls == []
    assert "bash is not on PATH" in result.output


def test_no_runtime_builds_nothing_and_names_the_command(tmp_path, monkeypatch, recorder):
    result = _init(tmp_path, monkeypatch, "--no-runtime")

    assert result.exit_code == 0, result.output
    assert recorder.calls == []
    assert "bash .dk/scripts/bash/setup-runtime.sh" in result.output


def test_the_skip_variable_turns_the_default_off_and_the_flag_overrides_it(
    tmp_path, monkeypatch, recorder
):
    monkeypatch.setenv(runtime_setup.SKIP_ENV, "1")
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()

    assert _init(tmp_path / "a", monkeypatch).exit_code == 0
    assert recorder.calls == []
    assert _init(tmp_path / "b", monkeypatch, "--runtime").exit_code == 0
    assert len(recorder.calls) == 1


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_the_real_script_failing_offline_leaves_init_green(tmp_path, monkeypatch):
    """End to end, no recorder: the real setup-runtime.sh, with an interpreter whose
    `-m venv` fails the way it does without ensurepip or the network."""
    monkeypatch.delenv(runtime_setup.SKIP_ENV, raising=False)
    fake = tmp_path / "fake-python"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-m" && "${2:-}" == "venv" ]]; then echo "no network" >&2; exit 1; fi\n'
        'if [[ "${1:-}" == "--version" ]]; then echo "Python 3.12.0"; exit 0; fi\n'
        f'exec "{sys.executable}" "$@"\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PYTHON", str(fake))
    # The pip path: with uv on PATH the script builds through uv instead (#273), and this
    # test is about `-m venv` failing.
    monkeypatch.setenv("DK_UV", "")
    proj = tmp_path / "proj"
    proj.mkdir()

    result = _init(proj, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "Runtime venv not built" in result.output
    assert not (proj / ".dk" / ".venv" / "bin" / "ruff").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="process groups (killpg) are POSIX-only")
@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_a_timeout_kills_the_whole_process_tree(tmp_path):
    """Fix round 1: `subprocess.run(timeout=...)`'s own timeout kill only ever signals the
    immediate child. `setup-runtime.sh` forks `python -m venv`, then `pip`, then whatever
    pip itself spawns — a hung resolver kept running as an orphan after `init` had already
    reported the timeout and moved on. `build_runtime` must kill the whole process GROUP
    (`start_new_session=True` + `os.killpg`), not just the script it started directly.

    Real process, real kill — no recorder here. The fake script backgrounds a grandchild
    that writes its own pid to a file and sleeps; a 1s timeout fires well before its 5s
    sleep, and the grandchild (which shares the script's process group, since bash never
    calls `setsid` on a plain `&` job) must be dead once `build_runtime` returns.
    """
    from dkify.scaffold import runtime_setup

    scripts = tmp_path / ".dk" / "scripts" / "bash"
    scripts.mkdir(parents=True)
    pidfile = tmp_path / "grandchild.pid"
    script = scripts / "setup-runtime.sh"
    script.write_text(
        "#!/usr/bin/env bash\n"
        "sleep 5 &\n"
        f'echo $! > "{pidfile}"\n'
        "wait\n"
    )
    script.chmod(0o755)

    result = runtime_setup.build_runtime(tmp_path, timeout_s=1)

    assert result.status == "failed"
    assert "did not finish" in result.detail

    deadline = time.monotonic() + 2
    grandchild_pid = int(pidfile.read_text().strip())
    while time.monotonic() < deadline:
        try:
            os.kill(grandchild_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail(f"grandchild pid {grandchild_pid} is still alive")


def _runtime_row(output: str) -> str:
    return next(line for line in output.splitlines() if "Runtime" in line and "│" in line)


def test_exit_3_reports_the_project_install_not_a_missing_venv(tmp_path, monkeypatch, recorder):
    """Final-review I1/M7. Exit 3 means the gate tools ARE installed and only the project's
    own `pip install -e .` failed; re-running setup-runtime.sh alone just exits 3 again, so
    "venv not built … run setup-runtime.sh" was wrong on both counts."""
    monkeypatch.setattr(runtime_setup, "_run", _Recorder(returncode=3))

    result = _init(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "gate tools installed; project install failed" in _runtime_row(result.output)
    flat = " ".join(result.output.split())
    assert "Runtime venv not built" not in flat
    assert (
        "the gate tools are installed, but this project's own `pip install -e .` failed — "
        "fix the install (see the error above) or set DK_SKIP_PROJECT_INSTALL=1, then re-run "
        "`bash .dk/scripts/bash/setup-runtime.sh`."
    ) in flat


def test_exit_1_keeps_the_not_built_wording(tmp_path, monkeypatch, recorder):
    monkeypatch.setattr(runtime_setup, "_run", _Recorder(returncode=1))

    result = _init(tmp_path, monkeypatch)

    assert result.exit_code == 0, result.output
    assert "not built (see below)" in _runtime_row(result.output)
    assert "Runtime venv not built" in result.output
    assert "DK_SKIP_PROJECT_INSTALL" not in result.output


def test_build_runtime_maps_exit_3_to_partial(tmp_path, monkeypatch):
    script = tmp_path / runtime_setup.SETUP_RUNTIME_REL
    script.parent.mkdir(parents=True)
    script.write_text("exit 3\n")
    monkeypatch.setattr(runtime_setup, "_run", _Recorder(returncode=3))
    assert runtime_setup.build_runtime(tmp_path).status == "partial"
    monkeypatch.setattr(runtime_setup, "_run", _Recorder(returncode=1))
    assert runtime_setup.build_runtime(tmp_path).status == "failed"
