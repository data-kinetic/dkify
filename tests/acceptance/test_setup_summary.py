"""#920: install.sh printed `dkify setup failed` after an install that worked, because two registered
projects refused to sync. `setup --sync-all` now names every registered project's outcome and the ones that
need attention, and only `--fail-on-attention` (DKIFY_FAIL_ON_ATTENTION=1 in install.sh) lets a peer
project's state become the exit status.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SKILL = "commands/dk-specify.md"
SURFACES = (".claude/skills/dk-specify/SKILL.md", ".agents/skills/dk-specify/SKILL.md")
AWAY = Path("/Volumes/dkify-test-never-mounted/app")


def body(marker: str) -> str:
    return f"---\nname: dk-specify\ndescription: {marker} description\n---\n\n{marker} BODY\n"


def refusing(repo: Path) -> Path:
    """The refusal the owner met on 2026-10-25 in ~/Projects/plane-ops: `.dk/.sync.json` is no ownership record."""
    (repo / ".dk" / ".sync.json").write_text(json.dumps({"files": {"AGENTS.md": 3}}) + "\n")
    return repo


def summary_line(stdout: str) -> str:
    lines = [line for line in stdout.splitlines() if line.startswith("dkify sync: ")]
    assert len(lines) == 1, stdout
    return lines[0]


def test_setup_sync_all_names_the_project_that_refused_and_still_exits_zero(dk, make_repo):
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    healthy, broken = make_repo("python", "healthy"), make_repo("go", "broken")
    dk.init(healthy)
    dk.init(broken)
    refusing(broken)
    (dk.home / "overrides" / "commands").mkdir(parents=True)
    (dk.home / "overrides" / SKILL).write_text(body("MACHINE"))
    (healthy / SURFACES[0]).unlink()  # proof the healthy project really synced in this run

    res = dk.ok("setup", "--sync-all", cwd=dk.user_home)  # the default: one peer's refusal is not an exit status

    assert f"  refused  {broken.resolve()}" in res.stdout
    assert ".dk/.sync.json: invalid ownership record" in res.stdout
    assert all("MACHINE BODY" in (healthy / rel).read_text() for rel in SURFACES)
    line = summary_line(res.stdout)
    assert "2 registered projects, 1 synced, 1 needs attention:" in line
    assert f"{broken.resolve()} (refused: .dk/.sync.json: invalid ownership record" in line
    assert str(healthy.resolve()) not in line


def test_fail_on_attention_makes_the_refusal_the_exit_status(dk, make_repo):
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    healthy, broken = make_repo("python", "healthy"), make_repo("node", "broken")
    dk.init(healthy)
    dk.init(broken)
    refusing(broken)
    (healthy / SURFACES[0]).unlink()  # the peers sync anyway: a refusal is named, not fatal to the run

    res = dk("setup", "--sync-all", "--fail-on-attention", cwd=dk.user_home)

    assert res.returncode == 1, res.stdout + res.stderr
    assert "1 needs attention:" in summary_line(res.stdout)
    assert (healthy / SURFACES[0]).is_file()


def test_fail_on_attention_says_so_when_every_project_synced(dk, make_repo):
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    first, second = make_repo("python", "first"), make_repo("go", "second")
    dk.init(first)
    dk.init(second)

    res = dk.ok("setup", "--sync-all", "--fail-on-attention", cwd=dk.user_home)

    assert "2 registered projects, 2 synced, none need attention" in summary_line(res.stdout)


def test_a_project_that_is_gone_needs_attention_but_is_never_dropped(dk):
    dk.env["DKIFY_REGISTER_TEMP"] = "1"
    dk.setup()
    (dk.home / "projects.txt").write_text(f"{AWAY}\n")

    res = dk.ok("setup", "--sync-all", cwd=dk.user_home)  # default stays 0, an unmounted volume is not an error
    assert f"{AWAY} (held: unreachable" in summary_line(res.stdout)
    assert (dk.home / "projects.txt").read_text() == f"{AWAY}\n"

    assert dk("setup", "--sync-all", "--fail-on-attention", cwd=dk.user_home).returncode == 1


ROOT = Path(__file__).resolve().parents[2]
REFUSED = "1 needs attention: /elsewhere/plane-ops (refused: .dk/.sync.json: invalid ownership record)"
SUMMARY = f"2 registered projects, 1 synced, {REFUSED}"


def installer(tmp_path: Path, status: int) -> tuple[dict[str, str], Path]:
    """install.sh with Git, uv and dkify stubbed: what it says about the projects is the stub's to say."""
    commands, binary, source = tmp_path / "commands", tmp_path / "bin", tmp_path / "source"
    for path in (commands, binary, source):
        path.mkdir()
    (commands / "git").write_text('#!/bin/sh\nif [ "$1" = clone ]; then for last; do :; done; '
                                  f'mkdir -p "$last/src/dkify"; else printf "%s\\n" {"a1" * 20}; fi\n')
    (commands / "uv").write_text('#!/bin/sh\n'
                                 'if [ "$1 $2" = "tool install" ]; then exit 0; fi\n'
                                 'if [ "$1 $2" = "tool dir" ]; then printf "%s\\n" "$STUB_BIN"; exit 0; fi\n'
                                 'if [ "$1" = run ]; then shift 5; exec "$STUB_PYTHON" "$@"; fi\n')
    (binary / "dkify").write_text('#!/bin/sh\n'
                                  'if [ "$1" = --version ]; then echo "dkify 3.10.1"; exit 0; fi\n'
                                  'printf "%s\\n" "$*" >> "$STUB_LOG"\n'
                                  'printf "dkify sync: %s\\n" "$STUB_SUMMARY"\n'
                                  'exit "$STUB_STATUS"\n')
    for path in (commands / "git", commands / "uv", binary / "dkify"):
        path.chmod(0o755)
    env = {"HOME": str(tmp_path / "home"), "TMPDIR": str(tmp_path / "tmp"), "LANG": "C.UTF-8",
           "PATH": f"{commands}:/usr/bin:/bin", "DKIFY_SOURCE": str(source), "DKIFY_REF": "fixture-branch",
           "STUB_BIN": str(binary), "STUB_PYTHON": sys.executable, "STUB_LOG": str(tmp_path / "calls.log"),
           "STUB_SUMMARY": SUMMARY, "STUB_STATUS": str(status)}
    for name in ("home", "tmp"):
        (tmp_path / name).mkdir()
    return env, tmp_path / "calls.log"


def test_installer_ends_on_the_summary_and_never_fails_over_a_refused_project(tmp_path):
    env, calls = installer(tmp_path, status=0)

    res = subprocess.run(["/bin/bash", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 0, res.stderr
    assert res.stdout.rstrip().endswith(f"dkify install: {SUMMARY}")  # the install ends on the summary
    assert "--fail-on-attention" not in calls.read_text()  # a peer's refusal is not the install's status


def test_installer_fails_on_attention_only_when_it_is_asked(tmp_path):
    env, calls = installer(tmp_path, status=1)
    env["DKIFY_FAIL_ON_ATTENTION"] = "1"

    res = subprocess.run(["/bin/bash", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, check=False)

    assert res.returncode == 1
    assert "--fail-on-attention" in calls.read_text()
    assert "need attention" in res.stderr
