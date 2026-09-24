"""Gates, hooks and agent shells run the PROJECT's toolchain, never the engine's import paths.

`dkify distributor run` launches dkd with `PYTHONPATH` = the engine package plus the engine's
whole `sys.path`, and lists the same entries in `DKIFY_ENGINE_PATHS`. dkd needs them (it
imports the engine in-process), but every gate it ran inherited them too: a `.dk/.venv` built
on Python 3.13 ran its mypy against the engine's 3.12 stdlib and died with
`AssertionError: SRE module mismatch`, and even on one Python the engine's site-packages sat
ahead of the venv's own. 2.x-only port of the scrub in #294.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from dkify.pipeline import gates as gates_mod
from dkify.pipeline.implement import implement_feature
from tests.test_implement_engine import FakeAgent, _gates, project  # noqa: F401 — fixture


def _engine(*paths: Path | str) -> str:
    return json.dumps([str(p) for p in paths])


def _poison(tmp_path: Path) -> Path:
    """An 'engine path' that shadows stdlib `json`: any Python that sees it dies loudly."""
    poison = tmp_path / "engine-site"
    poison.mkdir()
    (poison / "json.py").write_text("raise RuntimeError('engine path leaked into a gate')\n")
    return poison


def test_a_task_gate_under_dkd_does_not_see_the_engines_paths(project, monkeypatch):
    """The regression end to end, through the real gated task cycle. Fails on v2.5.1."""
    poison = _poison(project.parent)
    user = project.parent / "user-lib"
    user.mkdir()
    # What `dkify distributor run` hands dkd, and dkd's in-process implement_task inherits.
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(poison))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(poison), str(user)]))
    monkeypatch.setenv("MYPYPATH", str(poison))
    # The poison is live on that PYTHONPATH: the test would prove nothing otherwise.
    leaked = subprocess.run([sys.executable, "-c", "import json"], capture_output=True, text=True)
    assert leaked.returncode != 0 and "leaked" in leaked.stderr

    probe = (
        "import json, os; "
        f"assert os.environ['PYTHONPATH'] == {str(user)!r}, os.environ.get('PYTHONPATH'); "
        "assert 'MYPYPATH' not in os.environ"
    )
    _gates(project, f"'{sys.executable}' -c \"{probe}\"")
    agent = FakeAgent(writes={"src/a.txt": "hello\n"})
    _rid, outcomes = implement_feature(
        project, agent="claude", feature="001-x", only=["T001"], invoke=agent
    )
    assert [o.status for o in outcomes] == ["done"], outcomes[0].detail


def test_engine_entries_are_removed_and_the_users_are_kept(tmp_path):
    a, b, user = tmp_path / "a", tmp_path / "b", tmp_path / "user"
    base = {
        "DKIFY_ENGINE_PATHS": _engine(a, b),
        "PYTHONPATH": os.pathsep.join(map(str, (a, user, b))),
        "MYPYPATH": os.pathsep.join(map(str, (user, a))),
        "PYTHONHOME": "/opt/engine",
    }
    env = gates_mod.project_environment(base)
    assert env["PYTHONPATH"] == str(user)
    assert env["MYPYPATH"] == str(user)
    assert "PYTHONHOME" not in env
    assert env["DKIFY_ENGINE_PATHS"] == base["DKIFY_ENGINE_PATHS"]


def test_engine_entries_match_by_resolved_path(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    base = {"DKIFY_ENGINE_PATHS": _engine(real), "PYTHONPATH": f"{link}{os.pathsep}/keep"}
    assert gates_mod.project_environment(base)["PYTHONPATH"] == "/keep"


def test_only_engine_entries_leaves_no_pythonpath_at_all(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    base = {"DKIFY_ENGINE_PATHS": _engine(a, b), "PYTHONPATH": f"{a}{os.pathsep}{b}"}
    assert "PYTHONPATH" not in gates_mod.project_environment(base)


def test_without_engine_paths_the_environment_is_unchanged():
    base = {"PYTHONPATH": "/a:/b", "PYTHONHOME": "/home"}
    assert gates_mod.project_environment(base) == base
    assert gates_mod.project_environment({**base, "DKIFY_ENGINE_PATHS": "not json"})["PYTHONPATH"] == "/a:/b"


def test_an_unresolvable_entry_does_not_crash_the_scrub():
    base = {"DKIFY_ENGINE_PATHS": json.dumps(["/a\0b", "/engine"]),
            "PYTHONPATH": os.pathsep.join(["/a\0b", "/engine", "/keep"])}
    assert gates_mod.project_environment(base)["PYTHONPATH"] == "/keep"


def test_the_gate_environment_keeps_the_venv_on_path(tmp_path):
    from dkify.pipeline.implement import gate_environment

    (tmp_path / ".dk" / ".venv" / "bin").mkdir(parents=True)
    base = {"DKIFY_ENGINE_PATHS": _engine(tmp_path / "a"), "PYTHONPATH": f"{tmp_path / 'a'}", "PATH": "/usr/bin"}
    env = gate_environment(tmp_path, base=base)
    assert "PYTHONPATH" not in env
    assert env["DK_VENV"] == str(tmp_path / ".dk" / ".venv")
    assert env["PATH"].startswith(str(tmp_path / ".dk" / ".venv" / "bin") + ":")


def test_the_engines_own_git_calls_run_with_the_scrubbed_env(tmp_path, monkeypatch):
    """gitops._git is the live commit/worktree/merge path under dkd: its hooks run project tools."""
    from dkify.pipeline import gitops

    engine = tmp_path / "engine"
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(engine))
    monkeypatch.setenv("PYTHONPATH", f"{engine}{os.pathsep}/user")
    monkeypatch.setenv("PYTHONHOME", "/engine-home")
    seen: list[dict] = []

    def fake_run(*args, **kwargs):
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(gitops.subprocess, "run", fake_run)
    gitops._git(tmp_path, "status")
    gitops._git(tmp_path, "status", env={"GIT_INDEX_FILE": "/tmp/i"})
    assert seen[0]["PYTHONPATH"] == "/user" and "PYTHONHOME" not in seen[0]
    assert seen[1]["PYTHONPATH"] == "/user" and seen[1]["GIT_INDEX_FILE"] == "/tmp/i"


def test_a_real_commit_hook_does_not_import_the_engines_paths(tmp_path, monkeypatch):
    from dkify.pipeline import gitops

    poison = _poison(tmp_path)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=repo, check=True)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\nexec '{sys.executable}' -c 'import json'\n")
    hook.chmod(0o755)
    (repo / "f.txt").write_text("x\n")
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(poison))
    monkeypatch.setenv("PYTHONPATH", str(poison))
    gitops._git(repo, "add", "f.txt")
    gitops._git(repo, "commit", "-qm", "c")  # raises GitError if the hook died


def test_a_headless_agent_child_gets_the_scrubbed_environment(tmp_path, monkeypatch):
    """dkd calls `run_headless` in-process for CLI agents; their shells run project code too."""
    from dkify.runtime.invoke import child_environment

    a = tmp_path / "a"
    monkeypatch.setenv("DKIFY_ENGINE_PATHS", _engine(a))
    monkeypatch.setenv("PYTHONPATH", f"{a}{os.pathsep}/user")
    assert child_environment({})["PYTHONPATH"] == "/user"
    assert child_environment(None)["PYTHONPATH"] == "/user"
    # An integration that SETS its own paths (the direct runtime re-exports the engine's)
    # keeps them: the argv's env is applied after the scrub.
    assert child_environment({"PYTHONPATH": str(a)})["PYTHONPATH"] == str(a)


def test_engine_env_does_not_export_the_interpreters_stdlib():
    import sysconfig

    import dkify
    from dkify.distributor import _engine_env

    env = _engine_env()
    paths = json.loads(env["DKIFY_ENGINE_PATHS"])
    stdlib = str(Path(sysconfig.get_paths()["stdlib"]).resolve())
    assert stdlib not in paths and stdlib not in env["PYTHONPATH"].split(os.pathsep)
    assert not any(p.endswith("lib-dynload") for p in paths)
    assert str(Path(dkify.__file__).resolve().parent.parent) in paths


def test_engine_env_does_not_claim_the_callers_own_pythonpath(tmp_path, monkeypatch):
    """A user's PYTHONPATH entry is on the engine's sys.path too, but it is THEIRS: it stays
    on dkd's PYTHONPATH, stays OUT of DKIFY_ENGINE_PATHS, and so still reaches the gates."""
    from dkify.distributor import _engine_env
    from dkify.pipeline.implement import gate_environment

    user = tmp_path / "user-lib"
    user.mkdir()
    monkeypatch.setenv("PYTHONPATH", str(user))
    monkeypatch.setattr(sys, "path", [*sys.path, str(user)])
    env = _engine_env()
    assert str(user.resolve()) not in json.loads(env["DKIFY_ENGINE_PATHS"])
    assert str(user.resolve()) in env["PYTHONPATH"].split(os.pathsep)
    assert gate_environment(tmp_path, base=env)["PYTHONPATH"] == str(user.resolve())
