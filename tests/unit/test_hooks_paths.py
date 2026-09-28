"""One hook call per tool call: OMP sends every target file in tool_input.paths."""

from dkify import hooks


def test_edited_paths_reads_the_paths_list():
    payload = {"tool_input": {"file_path": "a.py", "paths": ["a.py", "b.py", "c/d.py"]}}
    assert hooks.edited_paths(payload) == ["a.py", "a.py", "b.py", "c/d.py"]
