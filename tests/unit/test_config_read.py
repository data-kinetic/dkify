"""A config file nothing can read is a ConfigError that names it, for the readers and for the writers.
The black-box side is tests/acceptance/test_config_unreadable.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkify import config


@pytest.mark.parametrize("data,said", [(b'stack = = "auto"\n', ":1:9: Invalid value"),
                                       (b'stack = "\xff"\n', ": 'utf-8' codec can't decode byte 0xff")])
def test_a_file_nothing_can_read_is_a_config_error_naming_it(tmp_path: Path, data, said) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(data)
    with pytest.raises(config.ConfigError) as err:
        config.read_toml(path)
    assert str(err.value).startswith(f"{path}{said}")  # file:line:col, as a compiler says it
    with pytest.raises(config.ConfigError, match="Is a directory"):
        config.read_toml(tmp_path)
    assert config.read_toml(tmp_path / "absent.toml") == {}


def test_no_writer_edits_a_file_it_cannot_read_or_leaves_one_behind(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('agents = ["claude"]\nstack = = "auto"\n')
    for value in ("dkify", None):  # another key: the file would still not parse, so its own line is what is said
        with pytest.raises(config.ConfigError) as err:
            config.set_value(path, "attribution", value)
        assert str(err.value) == f"{path}:2:9: Invalid value"
    assert path.read_text() == 'agents = ["claude"]\nstack = = "auto"\n'
    path.write_bytes(b'stack = "\xff"\n')
    with pytest.raises(config.ConfigError, match="codec can't decode"):
        config.set_value(path, "attribution", "dkify")
    path.write_text('agents = ["claude"]\nstack = = "auto"\n')
    config.set_value(path, "stack", None)  # the broken line's own key: removing (or rewriting) it is the repair
    assert path.read_text() == 'agents = ["claude"]\n'
    path.write_text('agents = ["claude"]\n')
    with pytest.raises(config.ConfigError, match=r"agents.claude: .*\(at line \d+, column \d+\); nothing was written"):
        config.set_value(path, "agents.claude", "x")  # `agents` is an array: the edit would not parse
    assert path.read_text() == 'agents = ["claude"]\n'
