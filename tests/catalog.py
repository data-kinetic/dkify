"""Test helper: the command catalog, as the suite used to get it from `init.COMMANDS`.

`COMMANDS` was a hardcoded list of `(name, description)` tuples. In v1.0 the declaration
moved into each command template's own frontmatter, so the suite reads it the same way
the CLI does. `ALL_COMMANDS` keeps the old tuple shape so the assertions that walk it did
not have to change.

Tests that assert EVERY command is rendered must scaffold with `--profile full`, because
the default profile is `dev` and deliberately leaves out the commands that cannot do
anything without a Plane workspace, a mesh coordinator, or a Grafana stack. A test that
scaffolds `dev` and asserts 21 files is asserting a bug.
"""

from dkify.commands import load_catalog, resolve
from dkify.scaffold.init import _find_templates_dir


def catalog():
    return load_catalog(_find_templates_dir())


#: Every command, regardless of profile — the `--profile full` set.
ALL_COMMANDS = [(s.name, s.summary) for s in catalog()]

#: Just the names, same order.
ALL_NAMES = [name for name, _ in ALL_COMMANDS]


def names_for(profile: str) -> list[str]:
    return [s.name for s in resolve(catalog(), profile)]
