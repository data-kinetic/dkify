"""The SessionStart naming hook and the PreToolUse cross-repo-edit hook.

These run the actual scripts through bash with a real payload on stdin. Asserting on the
text of a hook proves it was written, not that it works — and both of these have exit-code
contracts that a text assertion cannot see at all.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

from dkify.agents.claude import (
    CROSS_REPO_EDIT_HOOK,
    SESSION_END_HOOK,
    SESSION_NAME_HOOK,
)

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None,
    reason="the hooks are bash and shell out to python3",
)

REGISTRY = {
    "version": 1,
    "orgs": {
        "dk": {
            "programs": {
                "dkos": {
                    "projects": {
                        "dkify-cli": {"repos": ["REPO_A"]},
                        "carbon-stack": {"repos": ["REPO_B"]},
                    }
                }
            }
        }
    },
}


@pytest.fixture
def world(tmp_path):
    """Two registered repos, a registry, a ledger, and a fake `dkify` on PATH.

    The stub forwards to the real CLI with this test's env, which keeps the hook honest:
    it is exercised against the actual `dkify namespace` behaviour, not a mock of it.
    """
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    for repo in (repo_a, repo_b):
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)

    registry = json.loads(json.dumps(REGISTRY).replace("REPO_A", str(repo_a)).replace(
        "REPO_B", str(repo_b)
    ))
    registry_file = tmp_path / "namespace.yaml"
    registry_file.write_text(yaml.safe_dump(registry))

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "dkify"
    # `sys.executable`, NOT `which python3`: the hook needs the interpreter that has typer,
    # rich and yaml, which is the venv running these tests. Resolving the system python3
    # here made every `dkify` call inside the hook exit 1 on ImportError, and the hook then
    # read that as a real answer — which is exactly the failure mode the exit-code contract
    # is supposed to prevent, arriving through the test harness instead.
    stub.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            exec {sys.executable} -c 'from dkify.cli import app; app()' "$@"
            """
        )
    )
    stub.chmod(0o755)

    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "session-name.sh").write_text(SESSION_NAME_HOOK)
    (hooks / "cross-repo-edit.sh").write_text(CROSS_REPO_EDIT_HOOK)
    (hooks / "session-end.sh").write_text(SESSION_END_HOOK)

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}" + env["PATH"]
    env["DK_NAMESPACE"] = str(registry_file)
    env["DK_SESSIONS_LEDGER"] = str(tmp_path / "sessions.jsonl")
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"

    return {
        "repo_a": repo_a,
        "repo_b": repo_b,
        "hooks": hooks,
        "env": env,
        "ledger": tmp_path / "sessions.jsonl",
        "registry_file": registry_file,
    }


def run_hook(world, script: str, payload: dict, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(world["hooks"] / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=str(cwd),
        env=world["env"],
        timeout=120,
    )


class TestSessionNameHook:
    def test_it_writes_the_ledger_itself(self, world):
        """Plan 6.7: the ledger is written BY THE HOOK, never by an agent's narration. That
        is what makes it evidence rather than a session's account of itself."""
        result = run_hook(world, "session-name.sh", {"session_id": "4498c6"}, world["repo_a"])
        assert result.returncode == 0
        records = [json.loads(line) for line in world["ledger"].read_text().splitlines()]
        assert records[0]["ref"] == "4498c6"
        assert records[0]["event"] == "spawn"
        assert records[0]["name"] == "dk/dkos/dkify-cli"

    def test_it_prints_the_derived_prefix_and_leaves_focus_open(self, world):
        result = run_hook(world, "session-name.sh", {"session_id": "abc"}, world["repo_a"])
        assert "dk/dkos/dkify-cli" in result.stdout
        assert "<focus>" in result.stdout

    def test_an_unregistered_repo_says_so_without_guessing(self, world, tmp_path):
        stranger = tmp_path / "stranger"
        stranger.mkdir()
        subprocess.run(["git", "init", "-q", str(stranger)], check=True)
        result = run_hook(world, "session-name.sh", {"session_id": "abc"}, stranger)
        assert result.returncode == 0
        assert "not in" in result.stdout
        assert "Do not guess" in result.stdout

    def test_it_never_fails_a_session_start(self, world, tmp_path):
        """A SessionStart hook that can fail a session start over a naming convention is a
        worse problem than an unnamed session."""
        for payload, cwd in [
            ({}, world["repo_a"]),
            ({"session_id": ""}, world["repo_a"]),
            ({"unexpected": "shape"}, world["repo_a"]),
            ({"session_id": "x"}, tmp_path),
        ]:
            assert run_hook(world, "session-name.sh", payload, cwd).returncode == 0

    def test_it_survives_a_broken_registry(self, world):
        world["registry_file"].write_text("{{{ not yaml")
        result = run_hook(world, "session-name.sh", {"session_id": "abc"}, world["repo_a"])
        assert result.returncode == 0

    def test_it_does_nothing_without_dkify_on_path(self, world):
        # A real PATH that simply has no `dkify` on it — blanking PATH entirely also hides
        # `bash`, which tests the harness rather than the hook.
        world["env"]["PATH"] = "/usr/bin:/bin"
        result = run_hook(world, "session-name.sh", {"session_id": "abc"}, world["repo_a"])
        assert result.returncode == 0
        assert not world["ledger"].exists()

    def test_an_old_dkify_is_not_reported_as_an_unregistered_repo(self, world, tmp_path):
        """A dkify predating `namespace` exits 2 ("No such command"), which is NOT the same
        as a repo missing from the registry.

        This is every scaffolded project until it upgrades, so conflating the two would send
        the whole fleet hunting through a registry that is not the problem.
        """
        stub = tmp_path / "bin" / "dkify"
        stub.write_text("#!/usr/bin/env bash\necho 'No such command' >&2\nexit 2\n")
        stub.chmod(0o755)
        result = run_hook(world, "session-name.sh", {"session_id": "abc"}, world["repo_a"])
        assert result.returncode == 0
        assert "no 'namespace' command" in result.stdout
        assert "Reinstall dkify" in result.stdout
        assert "not in ~/.dk/namespace.yaml" not in result.stdout


class TestCrossRepoEditHook:
    def payload(self, path: Path) -> dict:
        return {"tool_name": "Edit", "tool_input": {"file_path": str(path)}}

    def test_a_write_inside_the_project_is_silent(self, world):
        result = run_hook(
            world,
            "cross-repo-edit.sh",
            self.payload(world["repo_a"] / "src" / "thing.py"),
            world["repo_a"],
        )
        assert result.returncode == 0
        assert result.stderr == ""

    def test_a_write_into_another_project_warns(self, world):
        """Plan 6.2 hard trigger 1 — the `Dkify upgrade` case, caught at the first
        cross-repo write rather than in the post-mortem."""
        result = run_hook(
            world,
            "cross-repo-edit.sh",
            self.payload(world["repo_b"] / "apps" / "api.ts"),
            world["repo_a"],
        )
        assert result.returncode == 0, "it warns; it does not block"
        assert "CROSS-REPO WRITE" in result.stderr
        assert "NEW session, not a rename" in result.stderr

    def test_it_offers_the_instrumental_versus_independent_test(self, world):
        """Plan 6.3. The hook cannot make the call — it can only put the question in front of
        whoever can."""
        result = run_hook(
            world, "cross-repo-edit.sh", self.payload(world["repo_b"] / "x"), world["repo_a"]
        )
        assert "instrumental" in result.stderr and "independent" in result.stderr

    def test_an_unanswerable_question_is_not_a_warning(self, world, tmp_path):
        """Exit 2 from `namespace owns` means 'cannot tell', which must read as carry-on. A
        hook that warned whenever it could not answer would make every unregistered machine
        unusable."""
        stranger = tmp_path / "stranger"
        stranger.mkdir()
        subprocess.run(["git", "init", "-q", str(stranger)], check=True)
        result = run_hook(world, "cross-repo-edit.sh", self.payload(stranger / "f"), stranger)
        assert result.returncode == 0
        assert result.stderr == ""

    def test_no_registry_is_silent(self, world):
        world["env"]["DK_NAMESPACE"] = str(world["repo_a"] / "does-not-exist.yaml")
        result = run_hook(
            world, "cross-repo-edit.sh", self.payload(world["repo_b"] / "x"), world["repo_a"]
        )
        assert result.returncode == 0
        assert result.stderr == ""

    def test_a_payload_with_no_file_path_is_ignored(self, world):
        for payload in [{}, {"tool_input": {}}, {"tool_input": {"command": "ls"}}]:
            result = run_hook(world, "cross-repo-edit.sh", payload, world["repo_a"])
            assert result.returncode == 0
            assert result.stderr == ""


class TestSessionEndHook:
    """`close` is written HERE and nowhere else — plan 6.9's SessionStart/SessionEnd pair."""

    def test_it_writes_close(self, world):
        run_hook(world, "session-name.sh", {"session_id": "4498c6"}, world["repo_a"])
        result = run_hook(world, "session-end.sh", {"session_id": "4498c6"}, world["repo_a"])
        assert result.returncode == 0
        events = [json.loads(ln)["event"] for ln in world["ledger"].read_text().splitlines()]
        assert events == ["spawn", "close"]

    def test_it_recovers_the_name_from_the_ledger(self, world):
        """A SessionEnd payload carries no display name. Without the lookup, every lineage
        would end in a record nobody can read."""
        run_hook(world, "session-name.sh", {"session_id": "4498c6"}, world["repo_a"])
        run_hook(world, "session-end.sh", {"session_id": "4498c6"}, world["repo_a"])
        last = json.loads(world["ledger"].read_text().splitlines()[-1])
        assert last["name"] == "dk/dkos/dkify-cli"

    def test_it_records_a_session_that_never_reported_done(self, world):
        """Plan 6.7: the ledger survives a session that dies abruptly. That is the whole
        reason the writer lives in the hook pair rather than in a command body."""
        result = run_hook(world, "session-end.sh", {"session_id": "nope"}, world["repo_a"])
        assert result.returncode == 0
        assert json.loads(world["ledger"].read_text().splitlines()[-1])["event"] == "close"

    def test_it_never_fails_a_session_end(self, world, tmp_path):
        for payload, cwd in [
            ({}, world["repo_a"]),
            ({"session_id": ""}, world["repo_a"]),
            ({"unexpected": "shape"}, tmp_path),
        ]:
            assert run_hook(world, "session-end.sh", payload, cwd).returncode == 0

    def test_it_does_nothing_without_dkify_on_path(self, world):
        world["env"]["PATH"] = "/usr/bin:/bin"
        result = run_hook(world, "session-end.sh", {"session_id": "abc"}, world["repo_a"])
        assert result.returncode == 0
        assert not world["ledger"].exists()


# ---------- the plan and the settings must name the same scripts ----------


def test_upgrade_installs_every_hook_settings_json_refers_to(tmp_path):
    """THE ASSERTION THAT WOULD HAVE CAUGHT THE #185/#186 REGRESSION.

    `settings.json` is generated from one list and the hook scripts from another. When the
    naming scheme's three hooks were added to the second only, a project's settings named
    five scripts while two existed — and every reference was to a file the harness would
    try to run. Neither list is wrong on its own; the defect only exists between them, so
    the test has to look at both.
    """
    from dkify.agents.claude import _build_claude_settings
    from dkify.scaffold.artifacts import _claude_artifacts

    settings = _build_claude_settings(tmp_path)
    referenced = set()
    for entries in settings.get("hooks", {}).values():
        for entry in entries:
            for hook in entry.get("hooks", []):
                command = hook.get("command", "")
                for token in command.split():
                    if token.startswith(".claude/hooks/"):
                        referenced.add(token)

    planned = {a.rel for a in _claude_artifacts(tmp_path)}
    missing = referenced - planned
    assert not missing, f"settings.json names scripts the upgrade plan never writes: {missing}"


def test_each_generated_hook_has_its_own_body(tmp_path):
    """Five Artifacts built in a comprehension, five different scripts.

    `render=lambda: body.encode()` in a loop closes over the last value, so every file
    renders the last hook's body — five plausible-looking scripts, all wrong, and nothing
    about the file list looks off.
    """
    from dkify.scaffold.artifacts import _claude_artifacts

    bodies = {}
    for artifact in _claude_artifacts(tmp_path):
        if not artifact.rel.startswith(".claude/hooks/"):
            continue
        body = artifact.render()
        assert body.startswith(b"#!"), f"{artifact.rel} is not a script"
        bodies[artifact.rel] = body

    assert len(bodies) >= 5
    assert len(set(bodies.values())) == len(bodies), "two hooks rendered identical bodies"


def test_every_generated_hook_script_is_wired_in_settings(tmp_path):
    """The mirror of `test_upgrade_installs_every_hook_settings_json_refers_to`.

    That one catches a script settings.json names and the plan never writes. This catches
    the opposite and equally silent case: a script the plan writes that settings.json never
    names, which installs cleanly, looks present on disk, and runs never.
    """
    from dkify.agents.claude import _build_claude_settings
    from dkify.scaffold.artifacts import _claude_artifacts

    settings = _build_claude_settings(tmp_path)
    wired = {
        token
        for entries in settings.get("hooks", {}).values()
        for entry in entries
        for hook in entry.get("hooks", [])
        for token in hook.get("command", "").split()
        if token.startswith(".claude/hooks/")
    }

    produced = {a.rel for a in _claude_artifacts(tmp_path) if a.rel.startswith(".claude/hooks/")}
    unwired = produced - wired
    assert not unwired, f"hook scripts installed but never wired into settings.json: {unwired}"
