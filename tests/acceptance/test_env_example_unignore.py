"""A project that still carries dkify 3.x's `.env.*` ignore rule commits its .env.example again
(DKOSPLAT-98).

3.x wrote `.env.*` into every project's .gitignore, and that also hid `.env.example`: the names-only
template dkify itself writes and means to be committed. 3.5's own block never ignores it, but `adopt`
keeps the project's .gitignore, so every adopted project went on hiding the file. With
`commit_renders = true` a fresh clone then failed `dkify check` on `create .env.example`, and no
`dkify sync` could fix that, because the file could not be committed.

sync now un-ignores it with `!.env.example` in its own block. It refuses while the file holds values:
someone may have filled them into a file they believed ignored, and un-ignored, `git add -A` takes them.
"""

from __future__ import annotations

import subprocess

import pytest

from conftest import committable, git
from test_adopt import build_3x

# What 3.x's scaffold wrote (release/3.0, scaffold/init.py GITIGNORE_ENTRIES).
RULE_3X = ("# DK - credentials. `.env.*` covers the backup shapes (.env.local.bak-<date>);\n"
           "# it does not match .envrc, which is commonly committed.\n.env\n.env.*\n")
VALUE = "sk-or-v1-0123456789abcdef0123"
SECRETS = [".env", ".env.local", ".env.local.bak-20260810", ".env.production"]


def ignored(repo, *paths: str) -> list[str]:
    out = subprocess.run(["git", "check-ignore", *paths], cwd=repo, capture_output=True, text=True)
    return out.stdout.split()


@pytest.fixture
def carried(make_repo):
    """A repo whose .gitignore has 3.x's credentials rule, as `adopt` leaves it."""
    repo = make_repo("python")
    (repo / ".gitignore").write_text(RULE_3X)
    return repo


def test_the_3x_rule_hides_the_template(carried):  # the fixture is faithful: this is the bug's precondition
    assert ignored(carried, ".env.example") == [".env.example"]


def test_a_fresh_clone_passes_check_when_renders_are_committed(dk, carried, tmp_path):
    dk.init(carried, agents="claude")
    dk.ok("config", "set", "commit_renders", "true", cwd=carried)
    config = carried / ".dk" / "config.toml"  # one real tag: `dkify check` fails a project that enforces none (#647)
    config.write_text(config.read_text() + '\n[tags.NOTODO]\ntitle = "x"\nscope = { include = ["**/*.py"] }\n'
                                           'enforce = [{ grep = "TODO-NEVER", must = "absent" }]\n')
    dk.ok("sync", cwd=carried)
    assert ".env.example" in committable(carried)
    git(carried, "add", "-A")
    git(carried, "commit", "-qm", "dkify")
    git(tmp_path, "clone", "-q", str(carried), "clone")
    dk.ok("check", cwd=tmp_path / "clone")


def test_only_the_template_is_un_ignored(dk, carried):
    dk.init(carried, agents="claude")
    assert ignored(carried, ".env.example", *SECRETS) == SECRETS
    dk.ok("sync", "--check", cwd=carried)


def test_adopt_leaves_the_template_committable(dk, tmp_path):
    legacy = build_3x(tmp_path / "legacy")
    (legacy / ".gitignore").write_text(RULE_3X)
    (legacy / ".env.example").write_text("# jev\nOPENROUTER_API_KEY=\n")
    assert ignored(legacy, ".env.example") == [".env.example"]
    dk.ok("adopt", cwd=legacy)
    assert ignored(legacy, ".env.example", *SECRETS) == SECRETS
    assert ".env.example" in committable(legacy)


def test_a_template_holding_values_stays_ignored_and_sync_says_which(dk, carried):
    (carried / ".env.example").write_text(f'OPENROUTER_API_KEY={VALUE}\nexport OTHER_TOKEN="{VALUE}"\nEMPTY=\n')
    said = [dk.init(carried, agents="claude"), dk.ok("sync", "--check", cwd=carried), dk.ok("sync", cwd=carried)]
    for res in said:  # init, --check and sync all say it; none prints a value; nothing is left to write
        out = res.stdout + res.stderr
        assert ".env.example holds values" in out, out
        assert "OPENROUTER_API_KEY (line 1)" in out and "OTHER_TOKEN (line 2)" in out and "EMPTY" not in out
        assert VALUE not in out
    assert ignored(carried, ".env.example") == [".env.example"]
    assert "!.env.example" not in (carried / ".gitignore").read_text()
    # the remedy the warning gives: keep the names, empty the values, sync again
    (carried / ".env.example").write_text('OPENROUTER_API_KEY=\nexport OTHER_TOKEN=""\nEMPTY=\n')
    res = dk.ok("sync", cwd=carried)
    assert "holds values" not in res.stdout + res.stderr
    assert ignored(carried, ".env.example") == [] and ".env.example" in committable(carried)


def test_once_un_ignored_a_later_value_is_the_projects_to_review(dk, carried):
    dk.init(carried, agents="claude")
    rules = (carried / ".gitignore").read_text()
    assert "!.env.example" in rules
    with (carried / ".env.example").open("a") as fh:
        fh.write(f"LATER={VALUE}\n")
    for args in (("sync", "--check"), ("sync",)):  # no warning, and the rule does not flip back
        res = dk.ok(*args, cwd=carried)
        assert "holds values" not in res.stdout + res.stderr
    assert (carried / ".gitignore").read_text() == rules


def test_a_project_without_the_3x_rule_is_left_alone(dk, make_repo):
    repo = make_repo("python")
    (repo / ".env.example").write_text("DATABASE_URL=postgres://localhost/dev\n")  # a committed example with a default
    res = dk.init(repo, agents="claude")
    assert "holds values" not in res.stdout + res.stderr
    assert "!.env.example" not in (repo / ".gitignore").read_text()
    assert ".env.example" in committable(repo)
