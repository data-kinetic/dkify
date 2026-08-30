"""Surviving a clone or a move — the "redeploy on another system" half.

Some generated files must carry absolute paths (goose resolves `slash_commands` by
`recipe_path` and will not take a relative one). That is fine until the repository is cloned
onto a second machine, and then every one of those paths names a directory that does not exist
there. goose reports "recipe not found", which reads as a missing recipe rather than a wrong
root — so the symptom appears a long way from the cause.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold.rehome import relocate, scan

runner = CliRunner()


def _init(root: Path, monkeypatch, *agents: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(root)], capture_output=True)
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", ",".join(agents or ("goose",)), "--no-git"]
    )
    assert result.exit_code == 0, result.output


# ---------- the safety property ----------


def test_relocate_repoints_a_path_that_lives_in_this_project(tmp_path):
    (tmp_path / ".goose" / "recipes").mkdir(parents=True)
    (tmp_path / ".goose" / "recipes" / "dk.plan.yaml").write_text("x")
    old = "/somewhere/else/entirely/.goose/recipes/dk.plan.yaml"
    assert relocate(old, tmp_path) == str(tmp_path / ".goose/recipes/dk.plan.yaml")


def test_relocate_leaves_a_genuine_cross_repo_path_alone(tmp_path):
    """THE CASE THAT MAKES THIS SAFE.

    A real deployment's pack config carries `path: /Users/<someone>/Code/dk-cap-table` — a
    deliberate pointer at a DIFFERENT repository. Nothing in it resolves inside this project,
    so it must come back None. A rule of "rewrite absolute paths" would have broken it.
    """
    (tmp_path / ".goose").mkdir()
    assert relocate("/Users/someone/Code/dk-cap-table", tmp_path) is None


def test_relocate_returns_none_when_the_path_already_points_here(tmp_path):
    (tmp_path / ".goose").mkdir()
    assert relocate(str(tmp_path / ".goose"), tmp_path) is None


def test_relocate_ignores_relative_paths(tmp_path):
    assert relocate(".goose/recipes/x.yaml", tmp_path) is None


def test_relocate_prefers_the_longest_matching_tail(tmp_path):
    """`.goose/recipes/dk.plan.yaml` must win over a shallower coincidental `dk.plan.yaml`."""
    (tmp_path / ".goose" / "recipes").mkdir(parents=True)
    (tmp_path / ".goose" / "recipes" / "dk.plan.yaml").write_text("x")
    (tmp_path / "dk.plan.yaml").write_text("a decoy")
    got = relocate("/old/root/.goose/recipes/dk.plan.yaml", tmp_path)
    assert got == str(tmp_path / ".goose/recipes/dk.plan.yaml")


# ---------- end to end ----------


def test_a_fresh_project_has_nothing_stale(tmp_path, monkeypatch):
    _init(tmp_path / "proj", monkeypatch)
    assert scan(tmp_path / "proj") == []


def test_moving_a_project_makes_its_goose_paths_stale(tmp_path, monkeypatch):
    src = tmp_path / "before"
    _init(src, monkeypatch)
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))

    stale = scan(dst)
    assert stale, "a moved project must report stale paths"
    assert any(s.rel == ".goose/slash-commands.yaml" for s in stale)


def test_upgrade_repairs_a_moved_project(tmp_path, monkeypatch):
    """THE HEADLINE. Clone or move the repo, run upgrade, and goose works again."""
    src = tmp_path / "before"
    _init(src, monkeypatch)
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output

    data = yaml.safe_load((dst / ".goose" / "slash-commands.yaml").read_text())
    for entry in data["slash_commands"]:
        assert entry["recipe_path"].startswith(str(dst)), entry
        assert Path(entry["recipe_path"]).exists()
    assert scan(dst) == []


def test_check_reports_stale_paths_without_fixing_them(tmp_path, monkeypatch):
    src = tmp_path / "before"
    _init(src, monkeypatch)
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)

    before = (dst / ".goose" / "slash-commands.yaml").read_text()
    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 1
    assert "another checkout" in result.output
    assert (dst / ".goose" / "slash-commands.yaml").read_text() == before


def test_no_rehome_leaves_them_alone(tmp_path, monkeypatch):
    """Asserted on `.goose/extensions.yaml`, deliberately.

    `slash-commands.yaml` is regenerated wholesale on every upgrade, so it comes out correct
    whether or not rehoming ran — which makes it useless for observing this flag.
    `extensions.yaml` is merge-only (it holds MCP servers a user may have added), so a stale
    path in it survives until something repairs it.
    """
    src = tmp_path / "before"
    _init(src, monkeypatch)
    launcher = src / ".dk" / "scripts" / "bash" / "some-mcp-launch.sh"
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text("#!/usr/bin/env bash\n")
    (src / ".goose" / "extensions.yaml").write_text(
        yaml.dump({"extensions": {"demo": {"type": "stdio", "cmd": str(launcher)}}})
    )

    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)

    assert scan(dst), "fixture assumption: the moved project has a stale path"
    runner.invoke(app, ["upgrade", "--no-rehome"])
    assert scan(dst), "--no-rehome must not repair"

    runner.invoke(app, ["upgrade"])
    assert scan(dst) == [], "a plain upgrade must repair it"


def test_rehome_does_not_touch_a_cross_repo_pointer(tmp_path, monkeypatch):
    """A pack config naming another repository must survive a rehome untouched."""
    src = tmp_path / "before"
    _init(src, monkeypatch, "goose")
    other = tmp_path / "some-other-repo"
    other.mkdir()
    pointer = src / ".dk" / "packs-pointer.yaml"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(f"path: {other}\n")

    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))
    monkeypatch.chdir(dst)
    runner.invoke(app, ["upgrade"])

    # Untouched, both because it is not in the locator list and because nothing in that path
    # resolves inside this project.
    assert (dst / ".dk" / "packs-pointer.yaml").read_text() == f"path: {other}\n"


# ---------- env.sh ----------


def test_env_sh_is_emitted(tmp_path, monkeypatch):
    _init(tmp_path / "proj", monkeypatch)
    assert (tmp_path / "proj" / ".goose" / "env.sh").is_file()


def test_env_sh_bakes_no_absolute_path(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    text = (proj / ".goose" / "env.sh").read_text()
    assert str(proj) not in text, "env.sh must derive its root, not bake it in"


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_env_sh_resolves_from_its_own_location_after_a_move(tmp_path, monkeypatch):
    """Run it for real, after moving the tree, and check where it points."""
    src = tmp_path / "before"
    _init(src, monkeypatch)
    dst = tmp_path / "after"
    shutil.move(str(src), str(dst))

    out = subprocess.run(
        ["bash", "-c", 'source .goose/env.sh; printf "%s" "$GOOSE_RECIPE_PATH"'],
        cwd=dst,
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.startswith(str(dst / ".goose" / "recipes"))


@pytest.mark.skipif(not shutil.which("zsh"), reason="needs zsh")
def test_env_sh_works_under_zsh(tmp_path, monkeypatch):
    """zsh leaves BASH_SOURCE unset — the default shell on macOS, where this is mostly used."""
    proj = tmp_path / "proj"
    _init(proj, monkeypatch)
    out = subprocess.run(
        ["zsh", "-c", 'source .goose/env.sh; printf "%s" "$GOOSE_RECIPE_PATH"'],
        cwd=proj,
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.startswith(str(proj / ".goose" / "recipes"))


# ---------- the sweep ----------


#: A path into somebody's home directory — the only shape that is unambiguously a leak of the
#: machine that generated the file. `/tmp/...` is excluded on purpose: several command
#: templates legitimately instruct the agent to write scratch files there (dk.swarm's worker
#: logs, dk.mesh's decision bodies), and those are documentation, not configuration.
_HOME_PATH = re.compile(r"(?<![\w.])(/(?:Users|home)/[^\s\"':,)\]]+)")

#: Vendored third-party trees. Their own tests and fixtures mention paths we do not author and
#: must not police — the invariant here is about what dkify GENERATES.
_VENDORED = (".dk/distributor/", ".dk/plane/")


def test_no_generated_file_names_a_home_directory(tmp_path, monkeypatch):
    """The guard that would have caught this whole class of defect.

    Modelled on the `$ARGUMENTS` placeholder invariant in test_goose.py: assert the property
    over everything generated, rather than remembering to check each new file by hand. A path
    under `/Users/` or `/home/` that is not inside this project is a path baked in from the
    machine that ran the generator, and it will be wrong on every other machine.
    """
    proj = tmp_path / "proj"
    _init(proj, monkeypatch, "claude", "goose", "codex", "opencode")

    offenders = []
    for path in sorted(proj.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        rel = str(path.relative_to(proj))
        if rel.startswith(_VENDORED):
            continue
        try:
            text = path.read_text()
        except (UnicodeDecodeError, OSError):
            continue
        for m in set(_HOME_PATH.findall(text)):
            if not m.startswith(str(proj)):
                offenders.append((rel, m))
    assert not offenders, f"generated files naming a home directory: {offenders}"
