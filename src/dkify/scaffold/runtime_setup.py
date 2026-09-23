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

#: Seams, so tests replace these rather than the process-wide `subprocess.run`.
_run = subprocess.run
_which = shutil.which


@dataclass(frozen=True)
class RuntimeSetup:
    status: Literal["built", "skipped", "failed"]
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
            check=False,
        )
    except subprocess.TimeoutExpired:
        return RuntimeSetup("failed", f"setup-runtime.sh did not finish within {timeout_s}s")
    except OSError as exc:
        return RuntimeSetup("failed", f"could not start setup-runtime.sh ({exc})")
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
    console.print(
        f"\n[yellow]Runtime venv not built:[/yellow] {result.detail}. The project is "
        "initialised; only the gate interpreter is missing.\n"
        "Every gate that resolves through .dk/.venv reports gate_unavailable until you run:"
        f"\n  [cyan]{SETUP_RUNTIME_COMMAND}[/cyan]",
        highlight=False,
    )
