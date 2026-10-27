"""Hook contract, from recorded payloads (tests/fixtures/hooks/<agent>/*.json).

`{cwd}` and `{file}` in a fixture are filled in here. Claude and OMP send an absolute
`tool_input.file_path`; Codex's apply_patch sends a patch body whose paths are relative
to `cwd`. The OMP shape is what `.omp/extensions/dkify.ts` forwards from `tool_call`.
Exit 2 blocks; the reason goes to stderr.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO, SLACK

from dkify import __version__

FIXTURES = REPO / "tests" / "fixtures" / "hooks"
EDIT_FIXTURE = {"claude": "pre_tool_use_edit.json", "codex": "pre_tool_use_apply_patch.json", "omp": "tool_call_edit.json"}
AGENTS = tuple(EDIT_FIXTURE)
HOOK_P95_MS = 80
FEATURE = "001-demo"


def payload(agent: str, name: str, *, cwd: Path, file: str = "") -> str:
    text = (FIXTURES / agent / name).read_text()
    fill = lambda s: json.dumps(str(s))[1:-1]  # noqa: E731 — JSON-escape into the string literal
    data = text.replace("{cwd}", fill(cwd)).replace("{file}", fill(file))
    json.loads(data)
    return data


def edit(agent: str, root: Path, rel: str, cwd: Path | None = None) -> str:
    cwd = cwd or root
    target = (root / rel).relative_to(cwd).as_posix() if agent == "codex" else str(root / rel)
    return payload(agent, EDIT_FIXTURE[agent], cwd=cwd, file=target)


@pytest.fixture
def project(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo)
    res = dk.ok("--json", "feature", "new", "demo", cwd=repo)
    assert res.result()["feature"] == FEATURE
    assert (repo / ".dk" / "specs" / FEATURE).is_dir()
    return repo


def test_fixtures_are_recorded_for_every_agent():
    for agent, name in EDIT_FIXTURE.items():
        data = json.loads((FIXTURES / agent / name).read_text())
        assert data["cwd"] == "{cwd}" and "tool_name" in data and "tool_input" in data


@pytest.mark.parametrize("agent", AGENTS)
def test_code_edit_without_plan_is_blocked(dk, project, agent):
    res = dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, "src/x.py"))
    assert res.returncode == 2, res.stdout + res.stderr
    assert "BLOCKED" in res.stderr and FEATURE in res.stderr


@pytest.mark.parametrize("agent", AGENTS)
def test_spec_edit_is_allowed_before_plan(dk, project, agent):
    res = dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, f".dk/specs/{FEATURE}/spec.md"))
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("agent", AGENTS)
def test_code_edit_allowed_once_plan_exists(dk, project, agent):
    (project / ".dk" / "specs" / FEATURE / "plan.md").write_text("# Plan\n")
    res = dk("hook", "plan-gate", cwd=project, stdin=edit(agent, project, "src/x.py"))
    assert res.returncode == 0, res.stderr


def test_heredoc_and_quoted_text_is_not_a_write_but_its_target_is(dk, project):
    """#673: `Python >=3.11` in a heredoc read as a write to `=3.11`; the heredoc's own target still counts."""
    def gate(command: str):
        bash = {"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
        return dk("hook", "plan-gate", cwd=project, stdin=json.dumps(bash))
    doc = "<<'EOF'\nRequires Python >=3.11 (see \"a > b\")\nEOF"
    for allowed in (f"python3 - {doc}", f"cat > .dk/specs/{FEATURE}/plan.md {doc}", 'echo "Python >=3.11"',
                    f'gh pr create --body "$(cat {doc}\n)"', "# it's <<EOF\necho ok", f"python3 {doc}"):
        res = gate(allowed)
        assert res.returncode == 0, (allowed, res.stderr)
    for blocked in (f"cat > src/x.py {doc}", f"cat {doc}\necho x > src/x.py", 'echo x > "src/x.py"', "[[ a > b ]] && tee src/x.py",
                    "# don't\necho > src/x.py", "bash -c 'echo > src/x.py; true'", 'echo "$(echo "a" > src/x.py)"',
                    "cat <<E\"OF\" >/dev/null\nEOF\necho > src/x.py\nE", "exec 3>src/x.py",
                    "cat <<EOF > src/x.py\n$(date)\nEOF", "bash -c 'echo '\"'\"'hi'\"'\"' > src/x.py'", "{ sh -c 'cp a src/x.py'; }",
                    "cat <<'EOF' | bash\necho > src/x.py\nEOF", "env A=1 bash -ec 'echo > src/x.py'", "echo | tee /dev/null src/x.py",
                    "find . -exec cp {} src/x.py \\;", "( cp a src/x.py )",
                    "sudo -u postgres bash -c 'echo hi > src/x.py; echo done'", "echo x | sudo -u root tee src/x.py",
                    "cat <<EOF |\necho > src/x.py\nEOF\nsh", "cp a src/x.py & true", "case x in x) tee src/x.py < a;; esac",
                    "mysql <<'EOF' > /dev/null\nselect 1 > src/x.py\nEOF", 'echo "$((echo hi) > src/x.py)"',
                    'echo "$(case x in x) echo hi > src/x.py;; esac)"', "cat <<EOF\n EOF\necho it's\nEOF\necho 'a' > src/x.py; echo 'b'",
                    "cat <<EOF\nEOF \necho it's\nEOF\necho 'a' > src/x.py; echo 'b'", "cat <<EOF\nsee a > src/x.py\nEOF",
                    "echo \"$(cat <<'EOF'\n$(echo hi > src/x.py)\nEOF\n)\" | sh"):
        res = gate(blocked)
        assert res.returncode == 2 and "BLOCKED" in res.stderr, (blocked, res.stderr)


@pytest.mark.parametrize("agent", AGENTS)
def test_outside_a_dkify_project_is_allowed(dk, make_repo, agent):
    plain = make_repo("python", name="plain")
    res = dk("hook", "plan-gate", cwd=plain, stdin=edit(agent, plain, "src/x.py"))
    assert (res.returncode, res.stderr) == (0, "")


@pytest.mark.parametrize("agent", AGENTS)
def test_main_branch_needs_a_plan_in_progress(dk, make_repo, agent):
    """guards.plan_gate = "branch" (DKOSPLAT-77): main is gated like any non-feature branch."""
    repo = make_repo("python")
    dk.init(repo)
    res = dk("hook", "plan-gate", cwd=repo, stdin=edit(agent, repo, "src/x.py"))
    assert res.returncode == 2 and "no plan for this branch (main)" in res.stderr
    (repo / ".dk" / "plans").mkdir(parents=True)
    (repo / ".dk" / "plans" / "2026-09-30-x.md").write_text("# x\n")
    assert dk("hook", "plan-gate", cwd=repo, stdin=edit(agent, repo, "src/x.py")).returncode == 0


def test_codex_relative_paths_resolve_against_cwd(dk, project):
    spec_dir = project / ".dk" / "specs" / FEATURE
    res = dk("hook", "plan-gate", cwd=spec_dir, stdin=edit("codex", project, f".dk/specs/{FEATURE}/spec.md", spec_dir))
    assert res.returncode == 0, res.stderr
    src = project / "src"
    src.mkdir(exist_ok=True)
    res = dk("hook", "plan-gate", cwd=src, stdin=edit("codex", project, "src/x.py", src))
    assert res.returncode == 2 and "BLOCKED" in res.stderr


def test_plan_gate_off(dk, project):
    dk.ok("config", "set", "--local", "guards.plan_gate", "off", cwd=project)
    res = dk("hook", "plan-gate", cwd=project, stdin=edit("claude", project, "src/x.py"))
    assert res.returncode == 0


def test_garbage_payload_never_blocks(dk, project):
    for stdin in ("", "not json", "[]"):
        res = dk("hook", "plan-gate", cwd=project, stdin=stdin)
        assert res.returncode == 0, (stdin, res.stderr)


@pytest.mark.parametrize("agent", AGENTS)
def test_brief_prints_session_context(dk, project, agent):
    res = dk("hook", "brief", cwd=project, stdin=payload(agent, "session_start.json", cwd=project))
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    context = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert FEATURE in context and "principles.md" in context


def test_rendered_hook_settings_call_the_same_entry(dk, project):
    claude = json.loads((project / ".claude" / "settings.local.json").read_text())
    codex = json.loads((project / ".codex" / "hooks.json").read_text())
    for settings, tail in ((claude, "hook plan-gate"), (codex, "hook plan-gate --agent codex")):
        commands = {h["command"] for g in settings["hooks"]["PreToolUse"] for h in g["hooks"]}
        # hooks go through the stable shim `dkify setup` writes, never whatever dkify is on PATH;
        # Codex's say so, so their messages name `$dk-x` (#521)
        assert any(c.endswith(f"/bin/dkify {tail}") or c.endswith(f'/bin/dkify" {tail}')
                   or c == f'{SHIM_FIRST} dkify {tail}' for c in commands), commands
    assert "Bash(dkify:*)" in claude["permissions"]["allow"]
    assert "apply_patch" in codex["hooks"]["PreToolUse"][0]["matcher"]


SHIM_FIRST = 'PATH="${DKIFY_HOME:-$HOME/.dk}/bin:$PATH"'  # the shim's directory, through the session's DKIFY_HOME


def _commands(path: Path) -> set[str]:
    return {h["command"] for groups in json.loads(path.read_text())["hooks"].values() for g in groups for h in g["hooks"]}


def test_a_hooks_file_git_may_track_never_carries_a_machine_path(dk, make_repo, tmp_path):
    """dk-web-v3 (3.7.2 adoption, defect 3): with DKIFY_HOME anywhere but ~/.dk, sync wrote that home's absolute
    path into .codex/hooks.json (and into .claude/settings.json under commit_renders). A committed file then
    worked on one machine, and every other machine's sync rewrote it. Such a file now finds the shim through the
    session's DKIFY_HOME, else ~/.dk, else `dkify` on PATH, as .omp/extensions/dkify.ts does."""
    repo = make_repo("python")
    dk.init(repo, agents="claude,codex")
    dk.setup()
    assert str(dk.home) not in (repo / ".codex/hooks.json").read_text()
    assert all(c.startswith(f"{SHIM_FIRST} dkify hook ") for c in _commands(repo / ".codex/hooks.json"))
    # settings.local.json is this machine's own, always gitignored: it keeps the plain path of its shim
    assert all(c.startswith(f"{dk.home}/bin/dkify hook ") for c in _commands(repo / ".claude/settings.local.json"))
    dk.ok("config", "set", "commit_renders", "true", cwd=repo)
    dk.ok("sync", cwd=repo)
    assert str(dk.home) not in (repo / ".claude/settings.json").read_text()
    assert all(c.startswith(f"{SHIM_FIRST} dkify hook ") for c in _commands(repo / ".claude/settings.json"))

    # the command as an agent runs it: the shim of the session's DKIFY_HOME answers; without one, PATH's dkify
    brief = next(c for c in _commands(repo / ".codex/hooks.json") if " hook brief" in c)
    path = tmp_path / "onpath"
    path.mkdir()
    (path / "dkify").write_text("#!/bin/sh\necho from-PATH\n")
    (path / "dkify").chmod(0o755)
    env = {**dk.env, "PATH": f"{path}:/usr/bin:/bin"}
    ran = subprocess.run(["sh", "-c", brief], cwd=repo, env=env, input=json.dumps({"cwd": str(repo)}),
                         capture_output=True, text=True)
    assert ran.returncode == 0 and "hookSpecificOutput" in ran.stdout, ran.stdout + ran.stderr
    del env["DKIFY_HOME"]  # HOME is the test's empty one: no ~/.dk/bin there
    ran = subprocess.run(["sh", "-c", brief], cwd=repo, env=env, input="{}", capture_output=True, text=True)
    assert ran.stdout == "from-PATH\n", ran.stdout + ran.stderr


def test_the_default_home_spelling_is_unchanged_and_machines_do_not_rewrite_each_other(dk, make_repo):
    """In ~/.dk the hooks stay `"$HOME/.dk/bin/dkify" hook x` to the byte: Codex trusts a hook by its hash, and a
    new spelling would switch every project's Codex hooks off until /hooks approves them again. A default-home
    machine that meets the DKIFY_HOME spelling in a tracked file keeps it: it resolves to the same shim there."""
    default = {"DKIFY_HOME": str(dk.user_home / ".dk")}
    repo = make_repo("python")
    dk.ok("init", "--agents", "claude,codex", cwd=repo, env=default)
    classic = _commands(repo / ".codex/hooks.json")
    assert all(c.startswith('"$HOME/.dk/bin/dkify" hook ') for c in classic) and len(classic) == 6
    assert all(c.startswith('"$HOME/.dk/bin/dkify" hook ') for c in _commands(repo / ".claude/settings.local.json"))
    dk.ok("sync", cwd=repo)  # a machine with another DKIFY_HOME takes the file over, without its own path
    theirs = (repo / ".codex/hooks.json").read_text()
    assert str(dk.home) not in theirs and SHIM_FIRST in json.loads(theirs)["hooks"]["Stop"][0]["hooks"][0]["command"]
    res = dk.ok("sync", cwd=repo, env=default)  # back on the default-home machine: nothing to rewrite
    assert (repo / ".codex/hooks.json").read_text() == theirs and "hooks.json" not in res.stdout


@pytest.mark.timing
def test_plan_gate_p95_latency(dk, project):
    stdin = edit("claude", project, "src/x.py")
    dk("hook", "plan-gate", cwd=project, stdin=stdin)  # warm the page cache
    times = []
    for _ in range(20):
        res = dk("hook", "plan-gate", cwd=project, stdin=stdin)
        assert res.returncode == 2
        times.append(res.elapsed * 1000)
    p95 = statistics.quantiles(times, n=20)[-1]
    assert p95 < HOOK_P95_MS * SLACK, f"plan-gate p95 {p95:.1f} ms (budget {HOOK_P95_MS} ms × {SLACK}); runs: {sorted(times)}"


@pytest.mark.timing
def test_plan_gate_stays_in_budget_on_a_10_mb_events_log(dk, project):
    line = json.dumps({"ts": "2026-10-18T10:00:00+0000", "event": "task.verify", "task": "T002", "message": "x" * 120}) + "\n"
    (project / ".dk" / "runs").mkdir(parents=True, exist_ok=True)
    (project / ".dk" / "runs" / "events.jsonl").write_text(line * (10 * 1024 * 1024 // len(line)))
    stdin = edit("claude", project, "src/x.py")
    dk("hook", "plan-gate", cwd=project, stdin=stdin)
    times = []
    for _ in range(20):
        res = dk("hook", "plan-gate", cwd=project, stdin=stdin)
        assert res.returncode == 2
        times.append(res.elapsed * 1000)
    p95 = statistics.quantiles(times, n=20)[-1]
    assert p95 < HOOK_P95_MS * SLACK, f"plan-gate p95 {p95:.1f} ms on 10 MB events.jsonl; runs: {sorted(times)}"


PROMPT_PROBE = (
    "import json, sys\nfrom pathlib import Path\nfrom dkify import hooks\n"
    "rc = hooks.prompt(Path(sys.argv[1]), json.loads(sys.argv[2]))\n"
    "print(rc, 'dkify.nudge' in sys.modules)\n"
)


def _prompt_probe(root: Path, prompt: str) -> tuple[str, bool]:
    """Run `hooks.prompt` in a fresh interpreter: its return code, and whether `dkify.nudge` got imported."""
    out = subprocess.run([sys.executable, "-c", PROMPT_PROBE, str(root), json.dumps({"session_id": "s-1", "prompt": prompt})],
                         capture_output=True, text=True, check=True).stdout.split()
    return out[0], out[1] == "True"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: hooks.prompt imports dkify.nudge for every prompt (#826)")
def test_an_ordinary_prompt_never_imports_nudge(tmp_path):
    assert _prompt_probe(tmp_path, "fix the tests") == ("0", False)
    assert not (tmp_path / ".dk/runs/nudge.auto").exists()


@pytest.mark.parametrize("prompt", ["/dk-build 012-x", "  $dk-build"])
def test_a_dk_build_prompt_still_claims_the_session(tmp_path, prompt):
    assert _prompt_probe(tmp_path, prompt) == ("0", True)
    assert (tmp_path / ".dk/runs/nudge.auto").read_text() == "s-1"


@pytest.mark.timing
def test_prompt_p95_latency(dk, project):
    """A guard: on a warm machine this can pass before the fix; `test_an_ordinary_prompt_never_imports_nudge` is the red-first proof."""
    stdin = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s-1", "prompt": "fix the tests", "cwd": str(project)})
    dk("hook", "prompt", cwd=project, stdin=stdin)  # warm the page cache
    times = []
    for _ in range(20):
        res = dk("hook", "prompt", cwd=project, stdin=stdin)
        assert res.returncode == 0
        times.append(res.elapsed * 1000)
    p95 = statistics.quantiles(times, n=20)[-1]
    assert p95 < HOOK_P95_MS * SLACK, f"prompt p95 {p95:.1f} ms (budget {HOOK_P95_MS} ms × {SLACK}); runs: {sorted(times)}"


BLOCKERS = f".dk/specs/{FEATURE}/memory/blockers.md"


@pytest.fixture
def memhy(dk, project):
    dk.ok("tag", "add", "MEMHY", cwd=project)
    (project / BLOCKERS).parent.mkdir(parents=True, exist_ok=True)
    return project


@pytest.mark.parametrize("agent", AGENTS)
def test_tag_gate_blocks_a_resolved_blocker_and_passes_once_it_is_archived(dk, memhy, agent):
    (memhy / BLOCKERS).write_text("# Blockers\n\n## T001-B001 — x\n**Status**: Resolved\nFixed.\n")
    res = dk("hook", "tag-gate", cwd=memhy, stdin=edit(agent, memhy, BLOCKERS))
    assert res.returncode == 2, res.stdout + res.stderr
    assert f"[MEMHY] {BLOCKERS}:4 a resolved blocker is still in blockers.md" in res.stderr
    archive = memhy / BLOCKERS.replace("blockers.md", "archive/blockers-resolved.md")
    archive.parent.mkdir(parents=True)
    archive.write_text("# Resolved blockers\n\n## T001-B001 — x\n**Status**: Resolved\nFixed.\n")
    (memhy / BLOCKERS).write_text("# Blockers\n\n> T001-B001 resolved: `memory/archive/blockers-resolved.md`.\n")
    assert dk("hook", "tag-gate", cwd=memhy, stdin=edit(agent, memhy, BLOCKERS)).returncode == 0


def test_tag_gate_leaves_out_of_scope_edits_alone(dk, memhy):
    (memhy / BLOCKERS).write_text("# Blockers\n\n**Status**: Resolved\n")  # still wrong, but not what is edited
    (memhy / "src").mkdir(exist_ok=True)
    (memhy / "src" / "x.py").write_text("x = 1\n")
    res = dk("hook", "tag-gate", cwd=memhy, stdin=edit("claude", memhy, "src/x.py"))
    assert res.returncode == 0, res.stderr


@pytest.mark.timing
def test_tag_gate_p95_latency_with_memhy(dk, memhy):
    (memhy / BLOCKERS).write_text("# Blockers\n\n**Status**: Resolved\n")
    stdin = edit("claude", memhy, BLOCKERS)
    dk("hook", "tag-gate", cwd=memhy, stdin=stdin)  # warm the page cache
    times = []
    for _ in range(20):
        res = dk("hook", "tag-gate", cwd=memhy, stdin=stdin)
        assert res.returncode == 2
        times.append(res.elapsed * 1000)
    p95 = statistics.quantiles(times, n=20)[-1]
    assert p95 < HOOK_P95_MS * SLACK, f"tag-gate p95 {p95:.1f} ms (budget {HOOK_P95_MS} ms × {SLACK}); runs: {sorted(times)}"


def test_init_with_omp_wires_the_extension(dk, project):
    """OMP guards are the rendered extension: init with omp writes it, from the shipped source."""
    ext = project / ".omp" / "extensions" / "dkify.ts"
    shipped = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "hooks" / "omp-dkify.ts"
    assert ext.read_text() == shipped.read_text()
    text = ext.read_text()
    for hook in ("plan-gate", "tag-gate", "brief", "stop", "session-end", "prompt"):
        assert f'"{hook}"' in text, hook
    assert "HOOK_TIMEOUT_MS = 30_000" in text  # dkify's own hook budget, not 15 s
    assert 'pi.on("session_shutdown"' in text and 'pi.on("input"' in text
    # committed, not ignored: OMP skips gitignored extensions (L0 spike 4)
    assert ".omp/extensions/dkify.ts" not in (project / ".gitignore").read_text()
    dk.ok("sync", "--check", cwd=project)


def test_setup_writes_a_working_shim(dk, project):
    import subprocess

    shim = dk.home / "bin" / "dkify"
    assert shim.is_file(), "dkify setup wrote no hook shim"
    out = subprocess.run([str(shim), "--version"], capture_output=True, text=True)
    assert out.returncode == 0 and f"dkify {__version__}" in out.stdout, out


def test_omp_extension_is_not_gitignored(dk, make_repo):
    repo = make_repo("node")
    dk.init(repo, agents="omp")
    assert (repo / ".omp" / "extensions" / "dkify.ts").is_file()
    import subprocess

    ignored = subprocess.run(["git", "check-ignore", ".omp/extensions/dkify.ts"], cwd=repo, capture_output=True)
    assert ignored.returncode == 1, "OMP skips gitignored extensions (L0 spike 4)"


def test_codex_hooks_name_dollar_commands_and_others_slash(dk, make_repo):
    """#521: Codex rejects `/dk-specify` as an unknown slash command; it runs skills as `$dk-specify`."""
    repo = make_repo("python")
    dk.init(repo)  # no feature yet, so the brief points at /dk-specify
    stdin = payload("claude", "session_start.json", cwd=repo)
    assert "/dk-specify starts one" in dk("hook", "brief", cwd=repo, stdin=stdin).stdout
    codex = dk("hook", "brief", "--agent", "codex", cwd=repo, stdin=stdin).stdout
    assert "$dk-specify starts one" in codex and "/dk-specify" not in codex
    assert dk("hook", "brief", "--agent", cwd=repo, stdin=stdin).returncode == 2  # malformed, not a silent allow


def test_init_says_how_each_agent_starts(dk, make_repo):
    both = dk.init(make_repo("python", "both")).stdout
    assert "Next: /dk-constitution, then /dk-specify <brief>; in Codex: $dk-constitution, then $dk-specify <brief>." in both
    dk.setup()
    codex = dk.ok("init", "--agents", "codex", cwd=make_repo("python", "codex-only")).stdout
    assert "Next: $dk-constitution, then $dk-specify <brief>." in codex and "Next: /dk-" not in codex


def test_codex_skill_bodies_and_the_agents_block(dk, project):
    codex_skill = (project / ".agents" / "skills" / "dk-auto" / "SKILL.md").read_text()
    claude_skill = (project / ".claude" / "skills" / "dk-auto" / "SKILL.md").read_text()
    assert "$dk-" in codex_skill and not re.search(r"(?<![\w./$-])/dk-[a-z]", codex_skill), codex_skill[:400]
    assert "/dk-" in claude_skill and "$dk-" not in claude_skill
    block = (project / "AGENTS.md").read_text()
    assert "In Codex, type `$dk-<name>`" in block
