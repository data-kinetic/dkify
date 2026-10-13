"""Which lines of a dotenv text set a value (DKOSPLAT-98). sync refuses to un-ignore a .env.example
that holds one, and names the variable and its line without ever repeating the value."""

from __future__ import annotations

import pytest

from dkify import context

NOTHING = ["", "# a comment", "NAME=", "NAME=   ", 'NAME=""', "NAME=''", "NAME= # note", 'NAME="" # note',
           "export NAME=", "#NAME=value", "  # NAME=value", "not an assignment"]
VALUES = ["NAME=value", "export NAME=value", 'NAME="value"', "NAME = value", "  NAME=0", "NAME=a # note",
          "NAME=#x", 'NAME=" "']


@pytest.mark.parametrize("line", NOTHING)
def test_a_line_that_sets_nothing_holds_no_value(line):
    assert context.env_values(f"{line}\n") == []


@pytest.mark.parametrize("line", VALUES)
def test_a_line_that_sets_a_value_is_named_by_variable_and_line_only(line):
    assert context.env_values(f"# header\n{line}\n") == ["NAME (line 2)"]


def test_every_value_is_reported_in_order():
    text = 'A=1\nB=\nexport C="x"\r\nD=y\n'
    assert context.env_values(text) == ["A (line 1)", "C (line 3)", "D (line 4)"]
