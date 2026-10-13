"""Guard parity for Context Mode's shell tools (feature 004, scenario 17, P-11, FR-022).

An opted-in session's per-session settings route `mcp__plugin_context-mode_context-mode__ctx_execute`,
`ctx_execute_file` and `ctx_batch_execute` to `dkify hook plan-gate` / `tag-gate` (scripts/context_mode/wiring.py).
These tests prove the hooks then judge a write made through those tools exactly as they judge a Bash write.
Payloads are shaped like Claude Code's PreToolUse payload for an MCP tool (tool input as the tool's schema
defines it, research R-08). Non-shell code (javascript, python) that writes files itself stays in the class the
hooks already document as uncatchable; CI's `dkify check` and `task verify` are the backstop.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import hooks

TOOL = "mcp__plugin_context-mode_context-mode__"


def ctx(cwd: Path, tool: str, **tool_input: object) -> dict:
    return {"cwd": str(cwd), "hook_event_name": "PreToolUse", "tool_name": TOOL + tool, "tool_input": tool_input}


@pytest.mark.parametrize("tool_input, targets", [
    ({"language": "shell", "code": "echo 'x = 1' > src/x.py"}, ["src/x.py"]),
    ({"language": "shell", "code": "sed -i '' 's/a/b/' src/app.py && cp a.py src/b.py"}, ["src/app.py", "src/b.py"]),
    ({"language": "shell", "code": "ls -la && git status"}, []),
    ({"language": "javascript", "code": "require('fs').writeFileSync('src/x.py', 'x')"}, []),  # documented gap
])
def test_ctx_execute_shell_code_is_read_like_a_bash_command(tool_input, targets) -> None:
    payload = {"tool_name": TOOL + "ctx_execute", "tool_input": tool_input}
    assert hooks.is_shell(payload) is (tool_input["language"] == "shell")
    assert hooks.edited_paths(payload) == targets


def test_ctx_execute_file_reads_its_path_and_writes_only_what_its_code_writes() -> None:
    read_only = {"tool_name": TOOL + "ctx_execute_file",
                 "tool_input": {"path": "logs/big.log", "language": "shell", "code": "wc -l"}}
    assert hooks.edited_paths(read_only) == []  # the file it reads is not an edit
    writes = {"tool_name": TOOL + "ctx_execute_file",
              "tool_input": {"path": "logs/big.log", "language": "shell", "code": "sort > out/sorted.txt"}}
    assert hooks.edited_paths(writes) == ["out/sorted.txt"]
    js = {"tool_name": TOOL + "ctx_execute_file", "tool_input": {"path": "data.csv", "language": "javascript", "code": "x"}}
    assert hooks.edited_paths(js) == [] and not hooks.is_shell(js)


@pytest.mark.parametrize("commands, targets", [
    ([{"label": "a", "command": "echo x > src/a.py"}, {"label": "b", "command": "git status"}], ["src/a.py"]),
    (["echo x > src/a.py", "tee -a run.log < in.txt"], ["src/a.py", "run.log"]),
    ([{"label": "only reads", "command": "cat README.md"}], []),
])
def test_ctx_batch_execute_commands_are_each_read_like_bash(commands, targets) -> None:
    payload = {"tool_name": TOOL + "ctx_batch_execute", "tool_input": {"commands": commands}}
    assert hooks.is_shell(payload)
    assert hooks.edited_paths(payload) == targets


def test_bash_edits_and_patches_read_as_before() -> None:
    assert hooks.edited_paths({"tool_name": "Bash", "tool_input": {"command": "echo x > f.py"}}) == ["f.py"]
    assert hooks.edited_paths({"tool_name": "Edit", "tool_input": {"file_path": "src/a.py"}}) == ["src/a.py"]
    assert hooks.edited_paths({"tool_name": "edit", "tool_input": {"path": "src/a.py", "paths": ["src/b.py"]}}) == [
        "src/a.py", "src/b.py"]
    assert not hooks.is_shell({"tool_name": "Edit", "tool_input": {"file_path": "x"}})


def test_a_planted_ctx_shell_write_is_blocked_like_a_bash_write(project, capsys) -> None:
    """Scenario 17: off a feature branch with no plan, a code write through Context Mode's shell tools is blocked
    by the plan gate exactly as the same write through Bash is; a planning write stays exempt."""
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "switch", "-qc", "fix/foo")
    bash = {"cwd": str(project), "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": "echo 'x = 1' > src/x.py"}}
    assert hooks.plan_gate(project, bash) == hooks.BLOCK
    capsys.readouterr()
    assert hooks.plan_gate(project, ctx(project, "ctx_execute", language="shell", code="echo 'x = 1' > src/x.py")) == hooks.BLOCK
    assert "no plan for this branch" in capsys.readouterr().err
    batch = ctx(project, "ctx_batch_execute", commands=[{"label": "w", "command": "echo 'x = 1' > src/x.py"}])
    assert hooks.plan_gate(project, batch) == hooks.BLOCK
    assert hooks.plan_gate(project, ctx(project, "ctx_execute", language="shell",
                                        code="echo note > .dk/plans/2026-10-06-foo.md")) == 0
    assert hooks.plan_gate(project, ctx(project, "ctx_execute_file", path="src/x.py", language="shell", code="wc -l")) == 0
