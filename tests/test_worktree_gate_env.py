"""C1: a worktree's gates must test the WORKTREE's code, not the main checkout's.

`setup-runtime.sh` installs the project editable into `.dk/.venv`. Worktree gates (`--parallel`,
the swarm, dkd `_per_task`) borrow the main checkout's venv through `gate_root`, and an
editable install resolves `import pkg` to the MAIN checkout — so a task that broke its own
module passed its gates green and merged. The gate env now puts the worktree's `src/` and
root first on `PYTHONPATH` (and `MYPYPATH`) — since the greenfield fix, in every gate, not only
when the gate venv belongs to another root.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from dkify.pipeline.implement import gate_environment, implement_feature

from tests.test_implement_engine import FakeAgent, _gates_committed, project  # noqa: F401


def _entries(value: str) -> list[str]:
    return value.split(os.pathsep)


def test_worktree_gate_env_prepends_worktree_src_then_root(tmp_path):
    main = tmp_path / "main"
    wt = tmp_path / "wt"
    (main / ".dk" / ".venv" / "bin").mkdir(parents=True)
    (wt / "src").mkdir(parents=True)
    env = gate_environment(wt, main, base={"PYTHONPATH": "/keep/me", "MYPYPATH": "/keep/types"})
    assert _entries(env["PYTHONPATH"]) == [str((wt / "src").resolve()), str(wt.resolve()), "/keep/me"]
    # MYPYPATH gets `src/` only: mypy already searches the gate's cwd, and the root would
    # only add shadowing risk.
    assert _entries(env["MYPYPATH"]) == [str((wt / "src").resolve()), "/keep/types"]
    assert env["DK_VENV"] == str(main / ".dk" / ".venv")


def test_worktree_gate_env_skips_a_missing_src_and_adds_no_empty_entry(tmp_path):
    main = tmp_path / "main"
    wt = tmp_path / "wt"
    main.mkdir()
    wt.mkdir()
    env = gate_environment(wt, main, base={})
    assert env["PYTHONPATH"] == str(wt.resolve())
    assert "MYPYPATH" not in env
    # ...but a user's own MYPYPATH is kept untouched.
    assert gate_environment(wt, main, base={"MYPYPATH": "/types"})["MYPYPATH"] == "/types"


def test_gate_env_prepends_its_own_root_when_gate_root_is_the_root(tmp_path):
    """Greenfield: the prepend applies in every gate, not only a worktree's — and nothing else changes."""
    (tmp_path / "src").mkdir()
    first = [str((tmp_path / "src").resolve()), str(tmp_path.resolve())]
    base = {"PYTHONPATH": "/keep/me", "OTHER": "x"}
    for gate_root in (tmp_path, None):
        env = gate_environment(tmp_path, gate_root, base=base)
        assert _entries(env["PYTHONPATH"]) == [*first, "/keep/me"]
        assert _entries(env["MYPYPATH"]) == first[:1]
        assert {k: v for k, v in env.items() if k not in ("PYTHONPATH", "MYPYPATH")} == {"OTHER": "x"}


# M3b: the engine must honour a user-set DK_VENV the same way `dkify check` does
# (`gates.gate_venv_dir`) — not silently overwrite it with `<gate_root>/.dk/.venv`
# whenever that directory happens to exist.


def test_gate_environment_keeps_an_absolute_user_dk_venv(tmp_path):
    main = tmp_path / "main"
    (main / ".dk" / ".venv" / "bin").mkdir(parents=True)  # the default venv also exists
    user_venv = tmp_path / "elsewhere" / "venv"
    (user_venv / "bin").mkdir(parents=True)

    env = gate_environment(main, main, base={"DK_VENV": str(user_venv)})

    assert env["DK_VENV"] == str(user_venv)


def test_gate_environment_resolves_a_relative_user_dk_venv_against_the_gate_root_not_the_cwd(tmp_path):
    main = tmp_path / "main"
    wt = tmp_path / "wt"
    (main / "custom-venv" / "bin").mkdir(parents=True)
    wrong = wt / "custom-venv"
    wrong.mkdir(parents=True)
    wt.mkdir(exist_ok=True)

    env = gate_environment(wt, main, base={"DK_VENV": "custom-venv"})

    assert env["DK_VENV"] == str(main / "custom-venv")


def test_a_missing_relative_user_dk_venv_is_exported_resolved_not_left_for_the_worktree(tmp_path):
    """Left relative, the gate's `${DK_VENV:-...}` resolves it against its cwd — the worktree —
    so a same-named directory there would silently stand in for the venv the user named."""
    main = tmp_path / "main"
    main.mkdir()
    wt = tmp_path / "wt"
    (wt / "custom-venv" / "bin").mkdir(parents=True)

    env = gate_environment(wt, main, base={"DK_VENV": "custom-venv", "PATH": "/usr/bin"})

    assert env["DK_VENV"] == str(main / "custom-venv")
    assert env["PATH"] == "/usr/bin"  # nothing to put on PATH: the venv does not exist


def test_gate_environment_unset_dk_venv_still_defaults_to_gate_root_dk_venv(tmp_path):
    main = tmp_path / "main"
    (main / ".dk" / ".venv" / "bin").mkdir(parents=True)

    env = gate_environment(tmp_path / "wt", main, base={})

    assert env["DK_VENV"] == str(main / ".dk" / ".venv")


def _venv_with_editable_main(project_dir: Path) -> None:
    """A real venv whose site-packages points `mypkg` at the MAIN checkout's src/ — what
    `pip install -e .` leaves for a src layout, without needing the network."""
    venv = project_dir / ".dk" / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    purelib = subprocess.run(
        [str(venv / "bin" / "python"), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    Path(purelib, "__editable__.mypkg-0.1.pth").write_text(str(project_dir / "src") + "\n")


def test_a_worktree_that_breaks_its_module_fails_its_gate(project):  # noqa: F811
    """The real regression: the venv's editable install points at the main checkout, the
    task breaks `mypkg.f()` in its worktree, the gate runs through the engine path — it
    must FAIL, not pass against the untouched main copy."""
    project_dir = Path(project)
    (project_dir / "src" / "mypkg").mkdir(parents=True)
    (project_dir / "src" / "mypkg" / "__init__.py").write_text("def f():\n    return 1\n")
    (project_dir / "tests").mkdir(exist_ok=True)
    (project_dir / "tests" / "test_f.py").write_text(
        "import unittest\nimport mypkg\n\n\n"
        "class T(unittest.TestCase):\n"
        "    def test_f(self):\n        self.assertEqual(mypkg.f(), 1)\n"
    )
    _gates_committed(project_dir, '"$DK_VENV/bin/python" -m unittest discover -s tests')
    _venv_with_editable_main(project_dir)

    # Sanity: the venv really does import the main copy on its own.
    probe = subprocess.run(
        [str(project_dir / ".dk/.venv/bin/python"), "-c", "import mypkg; print(mypkg.__file__)"],
        capture_output=True, text=True, cwd="/",
        env={"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert str(project_dir / "src" / "mypkg") in probe.stdout

    agent = FakeAgent(writes={
        "src/a.txt": "x\n",
        "src/mypkg/__init__.py": "def f():\n    return 2\n",
    })
    _rid, outcomes = implement_feature(
        project_dir, agent="claude", feature="001-x", only=["T001"], invoke=agent,
    )
    assert [o.status for o in outcomes] == ["gate_failed"], outcomes
    # ...and it failed for the right reason: the worktree's f() was the one under test.
    assert "2 != 1" in outcomes[0].gates[0].stderr_tail
    assert (project_dir / "src" / "mypkg" / "__init__.py").read_text().endswith("return 1\n")
