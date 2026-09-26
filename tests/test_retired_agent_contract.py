"""End-to-end target migration against released consumer input. [NOLOG]"""

from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import read_config, write_config
from dkify.scaffold import manifest as mf

runner = CliRunner()


def test_upgrade_retires_released_commands_and_migrates_ai(rc1_project):
    command = rc1_project / ".gemini/commands/dk-plan.toml"
    assert command.is_file()
    config_path = rc1_project / ".dk/config.yaml"
    config_path.write_text("# chosen for this project\n" + config_path.read_text())
    before = mf.tree_hash(rc1_project, ignore=mf.TREE_IGNORE + (".git",))
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert ".gemini/commands/dk-plan.toml" in check.output
    assert mf.tree_hash(rc1_project, ignore=mf.TREE_IGNORE + (".git",)) == before
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    assert not command.exists()
    assert read_config(rc1_project)["ai"] == ["claude", "codex", "goose"]
    assert "# chosen for this project" in config_path.read_text()
    after = runner.invoke(app, ["upgrade", "--check"])
    assert after.exit_code == 0, after.output


def test_all_retired_released_project_refuses_upgrade_without_pin_change(rc1_project):
    cfg = read_config(rc1_project)
    cfg["ai"] = ["gemini", "qwen"]
    write_config(rc1_project, cfg)
    before = (rc1_project / ".dk/config.yaml").read_bytes()
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "no supported agent" in result.output
    assert (rc1_project / ".dk/config.yaml").read_bytes() == before
