"""Gates run the PROJECT's toolchain, never the engine's import paths.

`dkify distributor run` launches dkd with `PYTHONPATH` = the engine package plus the engine's
whole `sys.path`, and lists the same entries in `DKIFY_ENGINE_PATHS`. dkd needs them (it
imports the engine in-process), but every gate it runs inherited them too: a `.dk/.venv`
built on Python 3.13 ran its mypy against the engine's 3.12 stdlib and died with
`AssertionError: SRE module mismatch` before checking a line — and even on one Python, the
engine's site-packages sat AHEAD of the venv's own, so a gate could import the engine's copy
of a library instead of the project's. `gate_environment` now removes exactly those entries.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from dkify.pipeline import gates as gates_mod
from dkify.pipeline.implement import gate_environment


def _engine(*paths: Path) -> str:
    return json.dumps([str(p) for p in paths])


def _user_part(env: dict[str, str], root: Path) -> list[str]:
    """PYTHONPATH minus the project-root prepend every gate now gets (greenfield fix)."""
    entries = env.get("PYTHONPATH", "").split(os.pathsep)
    assert entries[0] == str(root.resolve())  # no src/ in these roots
    return entries[1:]


def test_engine_entries_are_removed_and_the_users_are_kept(tmp_path):
    a, b, user = tmp_path / "a", tmp_path / "b", tmp_path / "user"
    base = {"DKIFY_ENGINE_PATHS": _engine(a, b), "PYTHONPATH": os.pathsep.join(map(str, (a, user, b)))}
    assert _user_part(gate_environment(tmp_path, base=base), tmp_path) == [str(user)]
    assert gates_mod.project_environment(base)["PYTHONPATH"] == str(user)


def test_engine_entries_match_by_resolved_path(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    base = {"DKIFY_ENGINE_PATHS": _engine(real), "PYTHONPATH": f"{link}{os.pathsep}/keep"}
    assert _user_part(gate_environment(tmp_path, base=base), tmp_path) == ["/keep"]


def test_only_engine_entries_leaves_no_pythonpath_at_all(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    base = {"DKIFY_ENGINE_PATHS": _engine(a, b), "PYTHONPATH": f"{a}{os.pathsep}{b}"}
    assert "PYTHONPATH" not in gates_mod.project_environment(base)
    # ...and the gate gets only the project's own root, no stray separator.
    assert gate_environment(tmp_path, base=base)["PYTHONPATH"] == str(tmp_path.resolve())


def test_pythonhome_is_dropped(tmp_path):
    base = {"DKIFY_ENGINE_PATHS": _engine(tmp_path / "a"), "PYTHONHOME": "/opt/engine"}
    assert "PYTHONHOME" not in gate_environment(tmp_path, base=base)


def test_worktree_prepend_applies_on_top_of_the_scrubbed_value(tmp_path):
    main, wt, a = tmp_path / "main", tmp_path / "wt", tmp_path / "a"
    (main / ".dk" / ".venv" / "bin").mkdir(parents=True)
    (wt / "src").mkdir(parents=True)
    base = {"DKIFY_ENGINE_PATHS": _engine(a), "PYTHONPATH": f"{a}{os.pathsep}/user"}
    env = gate_environment(wt, main, base=base)
    assert env["PYTHONPATH"].split(os.pathsep) == [str((wt / "src").resolve()), str(wt.resolve()), "/user"]
    assert env["MYPYPATH"].split(os.pathsep) == [str((wt / "src").resolve())]


def test_without_engine_paths_the_environment_is_unchanged(tmp_path):
    base = {"PYTHONPATH": "/a:/b", "PYTHONHOME": "/home"}
    assert gates_mod.project_environment(base) == base
    env = gate_environment(tmp_path, base=base)
    assert _user_part(env, tmp_path) == ["/a", "/b"]
    assert env["PYTHONHOME"] == "/home"


def test_an_unparseable_engine_list_scrubs_nothing(tmp_path):
    base = {"DKIFY_ENGINE_PATHS": "not json", "PYTHONPATH": "/a"}
    assert gates_mod.project_environment(base) == base


def test_a_real_gate_does_not_import_the_engines_shadowing_module(tmp_path):
    """The regression, end to end: an engine path that shadows stdlib `json` must not reach a gate."""
    poison = tmp_path / "poison"
    poison.mkdir()
    (poison / "json.py").write_text("raise RuntimeError('engine path leaked into a gate')\n")
    project = tmp_path / "project"
    project.mkdir()
    base = {**os.environ, "DKIFY_ENGINE_PATHS": _engine(poison), "PYTHONPATH": str(poison)}
    base.pop("DK_VENV", None)
    # The poison really is live on that PYTHONPATH — the test would prove nothing otherwise.
    leaked = subprocess.run([sys.executable, "-c", "import json"], env=base, capture_output=True, text=True)
    assert leaked.returncode != 0 and "leaked" in leaked.stderr
    spec = gates_mod.GateSpec(name="imports", command=f"'{sys.executable}' -c 'import json'")
    results = gates_mod.run_all([spec], project, env=gate_environment(project, base=base))
    assert gates_mod.passed([spec], results), results[0].stderr_tail


def test_a_headless_agent_child_gets_the_scrubbed_environment(tmp_path, monkeypatch):
    """dkd calls `run_headless` in-process for CLI agents; their tools run project code too."""
    from dkify.runtime.invoke import child_environment

    a = tmp_path / "a"
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(a))
    monkeypatch.setenv("PYTHONPATH", f"{a}{os.pathsep}/user")
    assert child_environment({})["PYTHONPATH"] == "/user"
    # An integration that SETS its own paths (the direct runtime re-exports the engine's)
    # keeps them: the argv's env is applied after the scrub.
    assert child_environment({"PYTHONPATH": str(a)})["PYTHONPATH"] == str(a)


def test_engine_env_does_not_export_the_interpreters_stdlib():
    import sysconfig

    from dkify.distributor import _engine_env

    paths = json.loads(_engine_env()["DKIFY_ENGINE_PATHS"])
    stdlib = str(Path(sysconfig.get_paths()["stdlib"]).resolve())
    assert stdlib not in paths
    assert not any(p.endswith("lib-dynload") for p in paths)
    import dkify
    assert str(Path(dkify.__file__).resolve().parent.parent) in paths
    # The caller's own PYTHONPATH entries are exported too, interleaved in sys.path order —
    # so compare the engine paths as a subsequence, not a prefix.
    pp = _engine_env()["PYTHONPATH"].split(os.pathsep)
    listed = set(paths)
    assert [p for p in pp if p in listed] == paths


def test_a_greenfield_gate_imports_the_uninstalled_project(tmp_path):
    """No editable install yet (no pyproject when setup-runtime ran): the gate still imports `src/` code."""
    project = tmp_path / "project"
    (project / "src" / "probe").mkdir(parents=True)
    (project / "src" / "probe" / "__init__.py").write_text("")
    base = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "DK_VENV")}
    spec = gates_mod.GateSpec(name="imports", command=f"'{sys.executable}' -c 'import probe'")
    results = gates_mod.run_all([spec], project, env=gate_environment(project, base=base))
    assert gates_mod.passed([spec], results), results[0].stderr_tail


def test_engine_env_does_not_claim_the_callers_own_pythonpath(tmp_path, monkeypatch):
    """A user's PYTHONPATH entry is on the engine's sys.path too — but it is THEIRS, and a
    gate must keep it. So it stays on dkd's PYTHONPATH and stays OUT of DKIFY_ENGINE_PATHS."""
    from dkify.distributor import _engine_env

    user = tmp_path / "user-lib"
    user.mkdir()
    monkeypatch.setenv("PYTHONPATH", str(user))
    monkeypatch.setattr(sys, "path", [*sys.path, str(user)])
    env = _engine_env()
    assert str(user.resolve()) not in json.loads(env["DKIFY_ENGINE_PATHS"])
    assert str(user.resolve()) in env["PYTHONPATH"].split(os.pathsep)
    assert str(user.resolve()) in gate_environment(tmp_path, base=env)["PYTHONPATH"].split(os.pathsep)


def test_an_unresolvable_entry_does_not_crash_the_scrub():
    """An embedded NUL makes Path.resolve() raise ValueError; compare such entries verbatim."""
    base = {"DKIFY_ENGINE_PATHS": json.dumps(["/a\0b", "/engine"]),
            "PYTHONPATH": os.pathsep.join(["/a\0b", "/engine", "/keep"])}
    assert gates_mod.project_environment(base)["PYTHONPATH"] == "/keep"


def test_the_engines_own_git_calls_run_with_the_scrubbed_env(tmp_path, monkeypatch):
    """gitops._git is the live commit/worktree/merge path under dkd: its hooks run project tools."""
    from dkify.pipeline import gitops

    engine = tmp_path / "engine"
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(engine))
    monkeypatch.setenv("PYTHONPATH", f"{engine}{os.pathsep}/user")
    monkeypatch.setenv("PYTHONHOME", "/engine-home")
    seen: dict = {}

    def fake_run(*args, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(gitops.subprocess, "run", fake_run)
    gitops._git(tmp_path, "status")
    assert seen.get("env") is not None
    assert seen["env"]["PYTHONPATH"] == "/user"
    assert "PYTHONHOME" not in seen["env"]
