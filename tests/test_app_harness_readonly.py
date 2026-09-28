"""FR-014: dkify never creates, modifies or deletes a path under `harness/` (T025). [NOHRN]

A tree hash of `harness/` (paths, directories, file modes, contents and mtimes) is taken
before and after every command that reads a harness, on every fixture state. The command
may succeed, refuse or report drift; whatever it does, `harness/` must be untouched.

This file is the enforcement of the `[NOHRN]` tag in `.dk/tags.yaml`.
"""
from __future__ import annotations

import hashlib
import os
import stat

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from tests.app_harness_fixtures import fake_cli, make_harness

runner = CliRunner()
AGENTS = ("claude", "codex", "goose")
INIT_FLAGS = ("--no-git", "--no-interactive", "--no-github-ci", "--no-runtime")
PILOT = {v: f"Do the {v} step.\n" for v in ("onboard", "status")}

COMMANDS = {
    "init": ["init", "demo", "--ai", ",".join(AGENTS), *INIT_FLAGS, "--force"],
    "upgrade": ["upgrade"],
    "upgrade --check": ["upgrade", "--check"],
    "upgrade --force": ["upgrade", "--force"],
    "upgrade --adopt": ["upgrade", "--adopt"],
    "upgrade --packs": ["upgrade", "--packs"],
    "context refresh": ["context", "refresh"],
    "harness verify": ["harness", "verify"],
    "harness verify --json": ["harness", "verify", "--json"],
}
STATES = ("valid", "invalid", "stale", "deleted-render")


def harness_tree(root) -> str:
    """Every entry under `harness/`: its path, kind, mode, and a file's bytes and mtime.

    The mtime catches a rewrite of identical bytes, which a content hash cannot see.
    """
    base = root / "harness"
    h = hashlib.sha256()
    for path in sorted([base, *base.rglob("*")]):
        st = path.lstat()
        rel = path.relative_to(root).as_posix()
        h.update(f"{rel}\0{stat.S_IFMT(st.st_mode)}\0{stat.S_IMODE(st.st_mode)}\0".encode())
        if path.is_symlink():
            h.update(os.readlink(path).encode())
        elif path.is_file():
            h.update(f"{st.st_mtime_ns}\0".encode())
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def _harness(root) -> None:
    hdir = root / "harness" / "dataset"
    argv = fake_cli(hdir / "bin", commands=[{"name": "onboard"}, {"name": "status"}])
    make_harness(root, "dataset", skills=PILOT, cli=argv, rules="Keep data local.\n")


def _project(state, scaffold_factory):
    """A scaffolded project whose `harness/` is in `state`, and is the cwd."""
    root = scaffold_factory(agents=AGENTS)
    _harness(root)
    if state == "invalid":
        make_harness(root, "broken", extra={"version": 7, "skills": []})
        return root
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    if state == "stale":
        skill = root / "harness/dataset/skills/onboard/SKILL.md"
        skill.write_text(skill.read_text() + "One more step.\n")
    elif state == "deleted-render":
        (root / ".claude/skills/dataset-onboard/SKILL.md").unlink()
    return root


@pytest.mark.parametrize("command", list(COMMANDS))
@pytest.mark.parametrize("state", STATES)
def test_no_command_touches_harness(state, command, scaffold_factory):
    root = _project(state, scaffold_factory)
    before = harness_tree(root)
    result = runner.invoke(app, COMMANDS[command])
    assert result.exception is None or isinstance(result.exception, SystemExit), result.output
    assert harness_tree(root) == before, (state, command, result.output)


@pytest.mark.parametrize("state", ("valid", "invalid"))
def test_init_in_a_fresh_directory_never_touches_harness(state, tmp_path, monkeypatch):
    root = tmp_path / "fresh"
    root.mkdir()
    _harness(root)
    if state == "invalid":
        make_harness(root, "broken", extra={"version": 7, "skills": []})
    monkeypatch.chdir(root)
    before = harness_tree(root)
    result = runner.invoke(app, ["init", "demo", "--ai", ",".join(AGENTS), *INIT_FLAGS])
    assert result.exit_code == (0 if state == "valid" else 1), result.output
    assert harness_tree(root) == before
    if state == "valid":
        assert (root / ".claude/skills/dataset-onboard/SKILL.md").is_file()


def test_the_fixtures_exercise_what_they_claim(scaffold_factory):
    """Each state produces the outcome it is named for, so the gate is not vacuous."""
    outcomes = {}
    for state in STATES:
        root = _project(state, scaffold_factory)
        outcomes[state] = (runner.invoke(app, ["upgrade", "--check"]).exit_code,
                           runner.invoke(app, ["harness", "verify"]).exit_code)
    assert outcomes["valid"] == (0, 0)
    assert outcomes["invalid"][0] == 1 and outcomes["invalid"][1] == 1
    assert outcomes["stale"][0] == 1 and outcomes["stale"][1] == 1
    assert outcomes["deleted-render"][0] == 1 and outcomes["deleted-render"][1] == 1


def test_the_tree_hash_sees_a_rewrite_of_identical_bytes(tmp_path):
    make_harness(tmp_path, "dataset")
    skill = tmp_path / "harness/dataset/skills/onboard/SKILL.md"
    before = harness_tree(tmp_path)
    text = skill.read_bytes()
    st = skill.stat()
    os.utime(skill, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    skill.write_bytes(text)
    assert harness_tree(tmp_path) != before
