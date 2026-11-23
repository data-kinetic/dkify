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


def test_a_prepared_wave_whose_branch_moved_is_named_in_the_brief(tmp_path):
    """#787: a lead commit mid-wave moves HEAD under the lanes, and a worker that picks it up folds the wave in."""
    import json
    import subprocess

    root = tmp_path / "p"
    root.mkdir()

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout

    run("init", "-q", "-b", "main")
    (root / "f.txt").write_text("x\n")
    run("add", "-A")
    run("-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qm", "base")
    base = run("rev-parse", "HEAD").strip()
    manifest = root / ".dk" / "runs" / "r1" / "swarm.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"run": "r1", "status": "prepared", "base": base, "wave": 1, "lead_branch": "main"}))
    assert hooks._swarm_head_moved(root) is None  # HEAD is still the base

    (root / "f.txt").write_text("y\n")
    run("-c", "user.name=t", "-c", "user.email=t@e", "commit", "-qam", "lead moved")
    moved = hooks._swarm_head_moved(root)
    assert moved and "still prepared" in moved and base[:12] in moved
    manifest.write_text(json.dumps({"run": "r1", "status": "merged", "base": base, "wave": 1}))
    assert hooks._swarm_head_moved(root) is None
