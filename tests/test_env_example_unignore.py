"""New projects commit their `.env.example`; upgrade refuses to un-ignore one holding values.

DKOSPLAT-98. The scaffold's `.env.*` rule (meant for `.env.local.bak-<date>`) also matched
`.env.example`, the value-free template the same scaffold writes and means to be committed.
So every project ignored its own template, and each fresh clone reported `+ .env.example` as
drift. `!.env.example` now follows `.env.*`, but an existing project may have put real values
in a file it believed ignored, so un-ignoring that one would make them stageable. Upgrade
holds the rule back, says so loudly, names the variables and never prints a value. [NOLOG]
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import init as scaffold_init
from dkify.scaffold.init import ENV_EXAMPLE_RULE, env_example_held_values

runner = CliRunner()
FAKE = "not-a-real-value-0451"   # never credential-shaped: the hygiene scan greps for those

#: GITIGNORE_ENTRIES as every project created before DKOSPLAT-98 got it.
PRE_98_ENTRIES = [e for e in scaffold_init.GITIGNORE_ENTRIES
                  if e.strip() != ENV_EXAMPLE_RULE and ".env.example is the committed" not in e]


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _ignored(root: Path, rel: str) -> bool:
    return _git(root, "check-ignore", "-q", rel).returncode == 0


def _init(root: Path, monkeypatch, *, pre_98: bool = False) -> None:
    _git(root, "init", "-q")
    with monkeypatch.context() as m:
        if pre_98:
            m.setattr(scaffold_init, "GITIGNORE_ENTRIES", PRE_98_ENTRIES)
        result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git",
                                     "--no-interactive", "--no-runtime"])
    assert result.exit_code == 0, result.output


def _snapshot(root: Path) -> dict[str, bytes]:
    return {rel: (root / rel).read_bytes() for rel in (".gitignore", ".env.example", ".dk/manifest.json")}


def test_a_fresh_project_commits_its_env_example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, monkeypatch)
    assert not _ignored(tmp_path, ".env.example")
    _git(tmp_path, "add", "-A")
    assert _git(tmp_path, "ls-files", ".env.example").stdout.strip() == ".env.example"
    # The rule un-ignores the template and nothing else `.env.*` covers.
    for rel in (".env", ".env.local", ".env.local.bak-20260810", ".env.production"):
        assert _ignored(tmp_path, rel), rel
    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert lines.index(ENV_EXAMPLE_RULE) > lines.index(".env.*")   # a negation must come after


def test_a_pre_98_project_ignores_its_env_example(tmp_path, monkeypatch):
    """The bug, reproduced: the fixture the upgrade tests below start from is faithful."""
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, monkeypatch, pre_98=True)
    assert _ignored(tmp_path, ".env.example")
    assert ENV_EXAMPLE_RULE not in (tmp_path / ".gitignore").read_text().split()


def test_upgrade_un_ignores_a_value_free_env_example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, monkeypatch, pre_98=True)

    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1 and ".gitignore" in check.output
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    assert not _ignored(tmp_path, ".env.example")
    assert _ignored(tmp_path, ".env.local")
    assert "WARNING" not in result.output
    tail = (tmp_path / ".gitignore").read_text().splitlines()[-2:]
    assert tail == ["# .env.example is the committed, value-free template (values go in .env.local).",
                    ENV_EXAMPLE_RULE]   # no repeated section heading above it
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_upgrade_refuses_to_un_ignore_an_env_example_holding_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, monkeypatch, pre_98=True)
    example = tmp_path / ".env.example"
    example.write_text(example.read_text() + f"OPENROUTER_API_KEY={FAKE}\nexport OTHER_TOKEN=\"{FAKE}\"\nEMPTY=\n")
    before = _snapshot(tmp_path)

    for args in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output   # nothing to write is not drift
        out = " ".join(result.output.split())
        assert "WARNING: .env.example holds values, so dkify left it gitignored." in out
        assert "sets 2 value(s): OPENROUTER_API_KEY (line" in out and "OTHER_TOKEN (line" in out
        assert "EMPTY" not in out
        assert FAKE not in result.output                   # names only, never a value
        assert "cp .env.example .env.local" in out and "`NAME=`" in out
    assert _snapshot(tmp_path) == before                   # .gitignore, template, manifest
    assert _ignored(tmp_path, ".env.example")

    # The remedy the warning prints works: empty the values, upgrade again.
    example.write_text(example.read_text().replace(f'"{FAKE}"', "").replace(FAKE, ""))
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0 and "WARNING" not in result.output
    assert not _ignored(tmp_path, ".env.example")


def test_init_into_a_repo_whose_env_example_holds_values_keeps_it_ignored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.example").write_text(f"DATABASE_URL={FAKE}\n")
    _git(tmp_path, "init", "-q")
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git",
                                 "--no-interactive", "--no-runtime"])
    assert result.exit_code == 0, result.output
    assert "WARNING: .env.example holds values" in " ".join(result.output.split())
    assert FAKE not in result.output
    assert _ignored(tmp_path, ".env.example")
    assert ENV_EXAMPLE_RULE not in (tmp_path / ".gitignore").read_text().split()


def test_no_warning_once_the_rule_is_in_place(tmp_path, monkeypatch):
    """The refusal guards the moment of un-ignoring. Once the rule is there the template is
    committed by design, and what goes into it is the project's call, as for any tracked file."""
    monkeypatch.chdir(tmp_path)
    _init(tmp_path, monkeypatch)
    example = tmp_path / ".env.example"
    example.write_text(example.read_text() + f"SHARED_DEFAULT={FAKE}\n")
    before = _snapshot(tmp_path)
    for args in (["upgrade", "--check"], ["upgrade"]):
        result = runner.invoke(app, args)
        # Not drift either: the contribution keeps the rule the file already has, so its
        # recorded hash does not move just because the template now holds a value.
        assert result.exit_code == 0, result.output
        assert "WARNING" not in result.output
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("text", [
    "", "KEY=\n", 'KEY=""\n', "KEY=''\n", "KEY=   # set it in .env.local\n", "export KEY=\n",
    "# KEY=commented-out\n", "    # KEY=indented comment\n", "not an assignment\n", "\n\n",
])
def test_value_free_forms_hold_nothing(tmp_path, text):
    (tmp_path / ".env.example").write_text(text)
    assert env_example_held_values(tmp_path) == []


@pytest.mark.parametrize("text", [
    "KEY=v\n", "export KEY=v\n", 'KEY="v"\n', "KEY='v'\n", "KEY=v # note\n", " KEY = v\n",
    "KEY=#v\n",   # dotenv: a `#` with no whitespace before it is part of the value
])
def test_any_value_is_held(tmp_path, text):
    (tmp_path / ".env.example").write_text("# header\n" + text)
    assert env_example_held_values(tmp_path) == ["KEY (line 2)"]


def test_a_file_that_cannot_be_checked_counts_as_held(tmp_path):
    (tmp_path / ".env.example").write_bytes(b"KEY=\xff\xfe\n")
    assert env_example_held_values(tmp_path) == [".env.example itself (not readable as UTF-8 text)"]
    (tmp_path / ".env.example").unlink()
    (tmp_path / "elsewhere").write_text("KEY=\n")
    (tmp_path / ".env.example").symlink_to(tmp_path / "elsewhere")
    assert env_example_held_values(tmp_path)[0].startswith(".env.example itself (a symbolic link")


def test_no_file_holds_nothing(tmp_path):
    assert env_example_held_values(tmp_path) == []
