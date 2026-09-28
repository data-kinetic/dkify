"""One hook call per tool call: OMP sends every target file in tool_input.paths."""

from dkify import hooks


def test_edited_paths_reads_the_paths_list():
    payload = {"tool_input": {"file_path": "a.py", "paths": ["a.py", "b.py", "c/d.py"]}}
    assert hooks.edited_paths(payload) == ["a.py", "a.py", "b.py", "c/d.py"]


def test_own_hook_matches_json_escaped_shim_commands():
    """A settings file stores `"$HOME/.dk/bin/dkify" hook x` as `\\"$HOME/.dk/bin/dkify\\" hook x`;
    unwiring a dropped agent searches the raw text, so the escaped form must match too."""
    import json

    from dkify import context

    raw = json.dumps({"command": '"$HOME/.dk/bin/dkify" hook plan-gate'})
    assert context.OWN_HOOK.search(raw)
    assert context.OWN_HOOK.search("dkify hook stop") and not context.OWN_HOOK.search("mydkify hooks")
