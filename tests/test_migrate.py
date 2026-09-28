"""`dkify migrate --from dk-cli` — moving a 0.6.x project onto v1.0.

The fixture builds a dk-cli-shaped project by scaffolding a current one and then taking
away everything v1.0 added: the `profile` key, `.dk/commands/`, `tags.yaml`, `gates.yaml`,
`models.yaml`, `pipelines/`. What is left is the shape both live 0.6.x installs are in,
with the markdown tag table as the only record of which constraints the project declared.

The two real projects this was rehearsed against differ in the one way that matters:
`personal-performance` is 0.6.0 and HAS a manifest, `dk-ops` is 0.5.0 and does not. Both
cases are covered below, because they take different paths and only one of them can be
decided without asking.
"""

import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


def test_tool_migration_retires_dk_cli_before_restoring_dkify(monkeypatch):
    from dkify import migrate
    calls = []
    monkeypatch.setattr(migrate.shutil, "which", lambda name: "/usr/bin/uv")
    monkeypatch.setattr(
        migrate.subprocess,
        "run",
        lambda argv, **kwargs: calls.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""),
    )
    migrate._migrate_tool_ownership()
    assert calls == [
        ["/usr/bin/uv", "tool", "uninstall", "dk-cli"],
        ["/usr/bin/uv", "tool", "install", "--force", "dkify"],
    ]

LEGACY_TAGS_MD = """# Principle Tags

One tag per constraint.

## Active Tags

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[NOLOG]` | No secrets, tokens, or credentials in logs | Grep log statements for key patterns |
| `[IDMPT]` | All write operations are idempotent | Test: double-submit produces identical result |

## Available Tags

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[LATER]` | Not activated yet | nothing |
"""

#: The same tag under three headings, which is what a real `tags.md` looks like once a
#: pack has added its own section and somebody has written a summary table.
REPEATED_TAGS_MD = LEGACY_TAGS_MD + """

## Active Tags (pack: ops)

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[NOLOG]` | No secrets, tokens, or credentials in logs | Grep log statements for key patterns |

## Available Tags

| Tag | Principle | Enforcement |
|-----|-----------|-------------|
| `[IDMPT]` | All write operations are idempotent | Test: double-submit |
"""

V1_ONLY = (
    ".dk/commands",
    ".dk/tags.yaml",
    ".dk/gates.yaml",
    ".dk/models.yaml",
    ".dk/pipelines",
)


def _dk_cli_project(tmp_path, monkeypatch, *, manifest=True, tags_md=LEGACY_TAGS_MD, ai="claude"):
    """A project in the shape dk-cli 0.6.x left behind."""
    import shutil

    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", ai, "--no-git", "--profile", "full"])
    assert result.exit_code == 0, result.output

    for rel in V1_ONLY:
        target = tmp_path / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

    config_path = tmp_path / ".dk" / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["version"] = "0.6.0"
    config.pop("profile", None)
    config.pop("profile_overrides", None)
    config_path.write_text(yaml.dump(config, sort_keys=False))

    (tmp_path / ".dk" / "memory" / "tags.md").write_text(tags_md)

    manifest_path = tmp_path / ".dk" / "manifest.json"
    if manifest:
        # dk-cli 0.6.x wrote the same schema, so its rows are readable — but it never knew
        # about the v1.0 files, and forgetting them is what makes them ADD rather than
        # UNTRACKED on the way through.
        import json

        data = json.loads(manifest_path.read_text())
        data["dkify_version"] = "0.6.0"
        data["entries"] = {
            rel: entry
            for rel, entry in data["entries"].items()
            if not any(rel.startswith(v) for v in V1_ONLY)
        }
        manifest_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    else:
        manifest_path.unlink()

    return tmp_path


def _config(root) -> dict:
    return yaml.safe_load((root / ".dk" / "config.yaml").read_text())


def _tags(root) -> dict:
    return {
        str(t["id"]): t for t in (yaml.safe_load((root / ".dk" / "tags.yaml").read_text())["tags"])
    }


# ---------- the happy path: a 0.6.x project with a manifest ----------


def test_it_migrates_a_dk_cli_project(tmp_path, monkeypatch):
    root = _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 0, result.output

    config = _config(root)
    assert config["profile"] == "full"
    assert config["profile_overrides"] == {}
    assert not config["version"].startswith("0."), config["version"]
    from dkify.command_bodies import body as command_body
    assert command_body(root, "dk-plan").source == "wheel"
    assert (root / ".dk" / "pipelines" / "auto.yaml").is_file()
    # dk-cli had no model document. Migration preserves that omission instead
    # of introducing native lanes that the old project never selected.
    assert not (root / ".dk" / "models.yaml").exists()


def test_migrate_keeps_the_comments_in_config_yaml(tmp_path, monkeypatch):
    """#255: migrate wrote config.yaml with `yaml.dump`, dropping every comment in it."""
    root = _dk_cli_project(tmp_path, monkeypatch)
    config_path = root / ".dk" / "config.yaml"
    config_path.write_text("# owned by the platform team\n" + config_path.read_text())
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0
    assert config_path.read_text().startswith("# owned by the platform team\n")
    assert _config(root)["profile"] == "full"


def test_the_profile_is_full_not_the_dev_default(tmp_path, monkeypatch):
    """A pre-profiles project has every command installed.

    Narrowing to the `dev` default as a side effect of migrating would drop five of them,
    and a dropped-and-unmodified command is removed without a prompt.
    """
    root = _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0
    assert _config(root)["profile"] == "full"
    assert (root / ".claude" / "skills" / "dk-mesh" / "SKILL.md").is_file()


def test_a_narrower_profile_has_to_be_asked_for(tmp_path, monkeypatch):
    root = _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--profile", "dev"])
    assert result.exit_code == 0, result.output
    assert _config(root)["profile"] == "dev"


def test_upgrade_is_clean_immediately_afterwards(tmp_path, monkeypatch):
    """The acceptance criterion. A migration that leaves pending drift has not finished."""
    _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0

    result = runner.invoke(app, ["upgrade", "--check"])
    assert result.exit_code == 0, result.output
    assert "Up to date" in result.output


def test_a_second_migrate_says_it_is_already_done(tmp_path, monkeypatch):
    _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0

    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 0
    assert "Already on v1.0" in result.output


def test_check_writes_nothing(tmp_path, monkeypatch):
    root = _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--check"])

    assert result.exit_code == 1, "--check must exit non-zero while there is work pending"
    assert "profile" not in _config(root)
    for rel in V1_ONLY:
        assert not (root / rel).exists(), rel


# ---------- the tags, which is the part `upgrade` gets wrong ----------


def test_active_tags_survive_the_migration(tmp_path, monkeypatch):
    """THE DEFECT. `tags.yaml` is seeded with every tag `active: false`, and `tags.md` is
    seeded too — so a plain upgrade leaves a project whose markdown says four constraints
    are enforced and whose YAML says none are, with no message about the disagreement.
    """
    root = _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0

    tags = _tags(root)
    assert tags["NOLOG"]["active"] is True
    assert tags["IDMPT"]["active"] is True
    assert tags["LATER"]["active"] is False


def test_a_shipped_tag_keeps_its_runnable_check(tmp_path, monkeypatch):
    """NOLOG is in the shipped catalogue with a real grep. The markdown table contributes
    the activation, never the enforcement — a prose sentence must not replace a check."""
    root = _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0

    kinds = [c["kind"] for c in _tags(root)["NOLOG"]["enforce"]]
    assert kinds == ["grep"], kinds


def test_a_project_only_tag_lands_as_countable_debt(tmp_path, monkeypatch):
    """`manual` reports SKIP, never PASS. Promoting the prose to a passing check would be
    the same lie the Enforcement column already told, with a green tick beside it."""
    root = _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 0, result.output

    assert [c["kind"] for c in _tags(root)["IDMPT"]["enforce"]] == ["manual"]
    assert "tag check --lint" in result.output


def test_a_tag_listed_under_several_headings_becomes_one_entry(tmp_path, monkeypatch):
    """A real `tags.md` repeats tags — the project's table, then a pack's, then a summary.

    Every occurrence used to become its own row in `tags.yaml`, and `validate` then
    rejected the file it had just been handed: "declared more than once", six times over.
    """
    root = _dk_cli_project(tmp_path, monkeypatch, tags_md=REPEATED_TAGS_MD)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 0, result.output

    ids = [t["id"] for t in yaml.safe_load((root / ".dk" / "tags.yaml").read_text())["tags"]]
    assert len(ids) == len(set(ids)), ids
    # Active anywhere means active: the Available table is where a tag waits to be enabled,
    # so appearing in both means somebody enabled it.
    assert _tags(root)["IDMPT"]["active"] is True


def test_the_agent_context_names_the_migrated_tags(tmp_path, monkeypatch):
    """The context block renders the active-tag table, and it is written by the same run.

    Reconciling the tags AFTER the file plan left every agent's CLAUDE.md naming the wrong
    constraints — and because it is a merge-class file, that did not even register as drift.
    """
    root = _dk_cli_project(tmp_path, monkeypatch)
    assert runner.invoke(app, ["migrate", "--from", "dk-cli"]).exit_code == 0

    body = (root / "AGENTS.md").read_text()
    assert "`[NOLOG]`" in body
    assert "`[IDMPT]`" in body
    assert "`[LATER]`" not in body


def test_the_original_prose_table_is_kept(tmp_path, monkeypatch):
    """A 0.6.x `tags.md` has no markers, so `splice` appends. Nothing is deleted, and the
    run says so rather than quietly leaving two tables for somebody to find."""
    root = _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 0, result.output

    body = (root / ".dk" / "memory" / "tags.md").read_text()
    assert "One tag per constraint." in body
    assert "dk:generated:begin" in body
    assert "keeps its original prose" in result.output


# ---------- the project with no manifest, which cannot be decided for you ----------


def test_a_project_with_no_manifest_is_refused_with_both_options_named(tmp_path, monkeypatch):
    """`--adopt` freezes the file contents forever; `--force` overwrites edits nobody
    upstreamed. Both lose something, in opposite directions, so neither is a default."""
    root = _dk_cli_project(tmp_path, monkeypatch, manifest=False)
    before = (root / ".claude" / "skills" / "dk-plan" / "SKILL.md").read_text()

    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 2, result.output
    assert "--adopt" in result.output and "--force" in result.output
    assert "profile" not in _config(root)
    assert (root / ".claude" / "skills" / "dk-plan" / "SKILL.md").read_text() == before


def test_adopt_records_a_baseline_and_changes_no_file(tmp_path, monkeypatch):
    root = _dk_cli_project(tmp_path, monkeypatch, manifest=False)
    skill = root / ".claude" / "skills" / "dk-plan" / "SKILL.md"
    before = skill.read_text()

    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--adopt"])
    assert result.exit_code == 0, result.output
    assert skill.read_text() == before
    assert (root / ".dk" / "manifest.json").is_file()
    assert "adopted" in result.output
    # #287 follow-up: adopt writes only the manifest, so it must not announce "Migrated."
    # while the .gitignore credential rules and config merges are still pending.
    text = " ".join(result.output.split())
    assert "Migrated." not in text
    assert "pending" in text and ".gitignore" in text and ".dk/config.yaml" in text


def test_force_takes_dkifys_version_and_backs_up_what_it_replaced(tmp_path, monkeypatch):
    root = _dk_cli_project(tmp_path, monkeypatch, manifest=False)
    skill = root / ".claude" / "skills" / "dk-plan" / "SKILL.md"
    skill.write_text("# my own version\n")

    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--force"])
    assert result.exit_code == 0, result.output
    assert skill.read_text() != "# my own version\n"

    backups = list((root / ".dk" / ".upgrade-backup").rglob("dk-plan/SKILL.md"))
    assert backups, "the replaced file was not backed up"
    assert backups[0].read_text() == "# my own version\n"
    # And the summary must not still be telling you to run --adopt because nothing was
    # written, one line above the path it wrote the backups to.
    assert "Replaced, with no prior record" in result.output


def test_adopt_and_force_contradict_each_other(tmp_path, monkeypatch):
    _dk_cli_project(tmp_path, monkeypatch, manifest=False)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--adopt", "--force"])
    assert result.exit_code == 1
    assert "contradict" in result.output


# ---------- refusals ----------


def test_an_unknown_source_is_refused(tmp_path, monkeypatch):
    _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "speckit"])
    assert result.exit_code == 1
    assert "dk-cli" in result.output


def test_an_unknown_profile_is_refused(tmp_path, monkeypatch):
    _dk_cli_project(tmp_path, monkeypatch)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli", "--profile", "enormous"])
    assert result.exit_code == 1
    assert "minimal" in result.output


def test_a_directory_with_no_dk_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["migrate", "--from", "dk-cli"])
    assert result.exit_code == 1
    assert "dkify init" in result.output


@pytest.mark.parametrize(
    "version,legacy",
    [("0.5.0", True), ("0.6.0", True), ("", True), ("not-a-version", True), ("1.0.0.dev0", False)],
)
def test_which_versions_are_treated_as_dk_cli(version, legacy):
    """`1.0.0.dev0` has to read as 1 and `0.6.0` as 0. Anything unparseable is treated as
    older, which offers a migration rather than refusing to look at the project."""
    from dkify.migrate import looks_like_dk_cli

    assert looks_like_dk_cli({"version": version}) is legacy
