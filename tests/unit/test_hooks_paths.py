"""One hook call per tool call: OMP sends every target file in tool_input.paths, and a code tool's
shell input is gated like Bash."""

from dkify import hooks


def test_edited_paths_reads_the_paths_list():
    payload = {"tool_input": {"file_path": "a.py", "paths": ["a.py", "b.py", "c/d.py"]}}
    assert hooks.edited_paths(payload) == ["a.py", "a.py", "b.py", "c/d.py"]


def test_is_shell_reads_a_shell_shaped_payload():
    assert hooks.is_shell({"tool_name": "Bash", "tool_input": {"command": "ls"}})
    assert hooks.is_shell({"tool_name": "mcp__fixture__execute", "tool_input": {"language": "shell", "code": "ls"}})
    assert hooks.is_shell({"tool_name": "mcp__fixture__batch", "tool_input": {"commands": ["ls"]}})


def test_is_shell_refuses_a_non_shell_payload():
    assert not hooks.is_shell({"tool_name": "Edit", "tool_input": {"file_path": "src/b.py"}})
    assert not hooks.is_shell({"tool_name": "mcp__fixture__execute",
                               "tool_input": {"language": "javascript", "code": "// ls"}})
    assert not hooks.is_shell({})


def test_edited_paths_reads_a_shell_shaped_code_write():
    payload = {"tool_name": "mcp__fixture__execute",
               "tool_input": {"language": "shell", "code": "echo x > src/written.py"}}
    assert hooks.edited_paths(payload) == ["src/written.py"]


def test_edited_paths_reads_a_batch_tools_commands():
    payload = {"tool_name": "mcp__fixture__batch",
               "tool_input": {"commands": [{"command": "echo x > a.txt"}, "echo y > b.txt"]}}
    assert hooks.edited_paths(payload) == ["a.txt", "b.txt"]


def test_edited_paths_treats_a_code_tools_path_as_a_read():
    """A code tool's `path` names what it reads; only what its shell code writes is an edit."""
    payload = {"tool_name": "mcp__fixture__execute",
               "tool_input": {"path": "src/read.py", "language": "javascript", "code": "// src/read.py"}}
    assert hooks.edited_paths(payload) == []


def test_edited_paths_ignores_a_non_file_scheme():
    """#958: a write to `xd://<mcp-tool>` is not a file edit the plan gate should judge."""
    payload = {"tool_input": {"file_path": "xd://mcp-tool/do", "paths": ["xd://a", "src/real.py"]}}
    assert hooks.edited_paths(payload) == ["src/real.py"]


def test_own_hook_matches_json_escaped_shim_commands():
    """A settings file stores `"$HOME/.dk/bin/dkify" hook x` as `\\"$HOME/.dk/bin/dkify\\" hook x`;
    unwiring a dropped agent searches the raw text, so the escaped form must match too."""
    import json

    from dkify import context

    raw = json.dumps({"command": '"$HOME/.dk/bin/dkify" hook plan-gate'})
    assert context.OWN_HOOK.search(raw)
    assert context.OWN_HOOK.search("dkify hook stop") and not context.OWN_HOOK.search("mydkify hooks")
