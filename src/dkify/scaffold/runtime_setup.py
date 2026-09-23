"""Build `.dk/.venv` during `dkify init`, so the shipped gates can run on the first task.

WHY. Every gate `templates/scaffold/gates.yaml` ships resolves its tool through `.dk/.venv`
(`gate-changed.sh` and `"${DK_VENV:-.dk/.venv}/bin/pytest"`). Init never built that venv, so
on a fresh project every `dkify implement`, swarm and dkd task stopped at the #63 preflight with
`gate_unavailable` until someone found and ran `setup-runtime.sh` by hand.

WHAT IT MUST NOT DO is fail init. Building the venv needs `bash`, a Python >= 3.11 and, for
the pip installs, the network. Any of those can be missing, and a project whose scaffold was
written is a project that was initialised: the result is reported, with the one command that
finishes the job, and init still exits 0.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

SETUP_RUNTIME_REL = ".dk/scripts/bash/setup-runtime.sh"
SETUP_RUNTIME_COMMAND = f"bash {SETUP_RUNTIME_REL}"

#: Set to any non-empty value to make `--runtime` default OFF. The test suite sets it in
#: conftest, because hundreds of tests run `init` and none of them should build a venv.
SKIP_ENV = "DKIFY_SKIP_RUNTIME_SETUP"

#: Long enough for a cold pip install of the gate tools plus a few packs; short enough that
#: a hung resolver does not hang init forever.
DEFAULT_TIMEOUT_S = 900

#: setup-runtime.sh's exit code for "gate tools installed, project install failed".
PROJECT_INSTALL_FAILED = 3

#: The init summary's Runtime row, per status.
RUNTIME_ROW = {
    "built": ".dk/.venv",
    "partial": "gate tools installed; project install failed",
    "skipped": "not built (skipped)",
    "failed": "not built (see below)",
}


def _kill_process_group(proc: subprocess.Popen) -> None:
    """`os.killpg` on the child's own group — see `_run_with_process_group` for why."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # already gone


def _run_with_process_group(
    cmd: list[str], *, cwd: Path, env: dict[str, str], timeout: float
) -> subprocess.CompletedProcess:
    """`subprocess.run`, except the child leads its OWN process group, so a timeout kills
    the whole tree it spawned rather than just the process we started directly.

    `setup-runtime.sh` forks `python -m venv`, then `pip`, then whatever pip itself spawns
    (a build backend, a compiler...). Plain `subprocess.run(cmd, timeout=...)` signals only
    the immediate child on timeout — a hung `pip` kept running as an orphan after `init`
    had already reported the timeout and moved on. `start_new_session=True` makes the child
    the leader of a brand-new process group (pgid == its own pid), so `os.killpg(proc.pid,
    ...)` reaches everything it forked, in one signal.
    """
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, start_new_session=True)
    try:
        proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        proc.wait()
        raise
    except BaseException:
        # KeyboardInterrupt (Ctrl-C mid-build) and anything else unexpected: never leave
        # the tree running behind a `dkify init` that has already stopped.
        _kill_process_group(proc)
        proc.wait()
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode)


#: Seams, so tests replace these rather than the process-wide `subprocess`/`shutil` calls.
#: `_run` is bound to the process-group-aware runner (not bare `subprocess.run`) so a
#: timeout kills the whole tree, not just the immediate child.
_run = _run_with_process_group
_which = shutil.which


@dataclass(frozen=True)
class RuntimeSetup:
    status: Literal["built", "partial", "skipped", "failed"]
    detail: str


def runtime_wanted(flag: bool | None) -> bool:
    """`--runtime/--no-runtime` wins; otherwise on, unless DKIFY_SKIP_RUNTIME_SETUP is set."""
    if flag is not None:
        return flag
    return not os.environ.get(SKIP_ENV)


def build_runtime(project_root: Path, *, timeout_s: int = DEFAULT_TIMEOUT_S) -> RuntimeSetup:
    """Run the project's own `setup-runtime.sh`. Never raises; the status says what happened.

    Output is NOT captured: pip installs take a minute, and a silent minute is
    indistinguishable from a hang. The script prints its own reasons on failure.
    """
    script = project_root / SETUP_RUNTIME_REL
    if not script.is_file():
        return RuntimeSetup("failed", f"{SETUP_RUNTIME_REL} is missing")
    bash = _which("bash")
    if bash is None:
        return RuntimeSetup("failed", "bash is not on PATH")
    try:
        proc = _run(
            [bash, str(script)],
            cwd=project_root,
            env={**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1"},
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return RuntimeSetup("failed", f"setup-runtime.sh did not finish within {timeout_s}s")
    except OSError as exc:
        return RuntimeSetup("failed", f"could not start setup-runtime.sh ({exc})")
    if proc.returncode == PROJECT_INSTALL_FAILED:
        # The gate tools ARE in the venv; only the project's own editable install failed.
        # Re-running the script as-is exits 3 again, so this is not "venv not built".
        return RuntimeSetup("partial", "this project's own `pip install -e .` failed")
    if proc.returncode != 0:
        return RuntimeSetup("failed", f"setup-runtime.sh exited {proc.returncode}")
    return RuntimeSetup("built", ".dk/.venv")


def report(result: RuntimeSetup, console) -> None:
    """One short block, naming the command that finishes the job whenever it is unfinished."""
    if result.status == "built":
        console.print("[green]✓[/green] runtime venv ready (.dk/.venv)")
        return
    if result.status == "skipped":
        console.print(
            f"\n[dim]Runtime venv not built ({result.detail}). Gates that resolve through "
            f".dk/.venv need it:[/dim]\n  [cyan]{SETUP_RUNTIME_COMMAND}[/cyan]"
        )
        return
    if result.status == "partial":
        console.print(
            "\n[yellow]Runtime venv partly built:[/yellow] the gate tools are installed, but "
            "this project's own `pip install -e .` failed — fix the install (see the error "
            "above) or set DK_SKIP_PROJECT_INSTALL=1, then re-run "
            f"`{SETUP_RUNTIME_COMMAND}`.",
            highlight=False,
        )
        return
    console.print(
        f"\n[yellow]Runtime venv not built:[/yellow] {result.detail}. The project is "
        "initialised; only the gate interpreter is missing.\n"
        "Every gate that resolves through .dk/.venv reports gate_unavailable until you run:"
        f"\n  [cyan]{SETUP_RUNTIME_COMMAND}[/cyan]",
        highlight=False,
    )
