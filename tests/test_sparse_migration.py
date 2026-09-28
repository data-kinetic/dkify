"""Legacy intent survives explicit sparse conversion. [NOLOG]"""

from pathlib import Path

import pytest
import yaml

from dkify.config import layered
from dkify.config.sparse_migrate import convert


@pytest.mark.parametrize("name", ["models", "prices", "gates"])
def test_pristine_can_delegate_only_when_lower_values_match(
    tmp_path, monkeypatch, name
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    raw = layered.packaged(name)
    path = tmp_path / ".dk" / f"{name}.yaml"
    text = yaml.safe_dump(raw, sort_keys=False)
    candidate = yaml.safe_load(convert(name, path, text, pristine=True))
    assert candidate["_dk"]["inherit"] == "defaults"
    assert layered.inputs(name, path, candidate, {})[0] == raw
    assert len(candidate) < len(raw) + 1


@pytest.mark.parametrize("name", ["models", "prices", "gates"])
def test_edited_defaults_remain_explicit(tmp_path, monkeypatch, name):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    raw = layered.packaged(name)
    text = "# explicit project choice\n" + yaml.safe_dump(raw, sort_keys=False)
    path = tmp_path / f"{name}.yaml"
    result = convert(name, path, text, pristine=False)
    candidate = yaml.safe_load(result)
    assert "# explicit project choice" in result
    assert layered.inputs(name, path, candidate, {})[0] == raw
    assert candidate["_dk"]["inherit"] == "none"


def test_deleted_gate_tombstone_and_retained_comment(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    raw = layered.packaged("gates")
    removed = raw["gates"].pop(0)["name"]
    text = "# retained\n" + yaml.safe_dump(raw, sort_keys=False)
    candidate = yaml.safe_load(
        convert("gates", tmp_path / "gates.yaml", text, pristine=False)
    )
    assert {"name": removed, "enabled": False} in candidate["gates"]
    assert layered.inputs("gates", tmp_path / "gates.yaml", candidate, {})[0] == raw


@pytest.mark.parametrize(
    "text", ["", "# empty\n", "gates: []\n", "reviewer: {enabled: false}\n"]
)
def test_empty_gate_intent_blocks_future_inheritance(tmp_path, text):
    candidate = yaml.safe_load(
        convert("gates", tmp_path / "gates.yaml", text, pristine=False)
    )
    assert candidate["_dk"]["inherit"] == "none"
    assert layered.inputs("gates", tmp_path / "gates.yaml", candidate, {})[0] == (
        yaml.safe_load(text) or {}
    )


def _tree(root):
    import hashlib

    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file() and not p.is_symlink() and ".git" not in p.parts
    }


@pytest.mark.parametrize("version", ["2.5.1", "2.6.0", "3.0.0rc1"])
def test_historical_check_apply_settle(tmp_path, monkeypatch, version):
    import tarfile

    from typer.testing import CliRunner

    from dkify.cli import app

    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with tarfile.open(
        Path(__file__).parent / f"fixtures/scaffold-{version}.tar.gz"
    ) as archive:
        archive.extractall(
            root,
            members=(
                m
                for m in archive.getmembers()
                if not Path(m.name).name.startswith("._")
            ),
            filter="data",
        )
    monkeypatch.chdir(root)
    runner = CliRunner()
    before = _tree(root)
    checked = runner.invoke(app, ["upgrade", "--check"])
    assert checked.exit_code == 1, checked.output
    assert "would migrate .dk/" in checked.output or "would reduce .dk/" in checked.output
    assert _tree(root) == before
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    settled = runner.invoke(app, ["upgrade", "--check"])
    assert settled.exit_code == 0, settled.output


def test_machine_override_does_not_replace_explicit_project_default(
    tmp_path, monkeypatch
):
    home = tmp_path / "home"
    (home / ".dk").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    path = tmp_path / "models.yaml"
    raw = layered.packaged("models")
    (home / ".dk/models.yaml").write_text("models: {mid: {claude: machine}}\n")
    candidate = yaml.safe_load(
        convert("models", path, yaml.safe_dump(raw), pristine=True)
    )
    assert layered.inputs("models", path, candidate, {"HOME": str(home)})[0] == raw
    assert candidate["models"]["mid"]["claude"] == raw["models"]["mid"]["claude"]


@pytest.mark.parametrize("kind", ["contained", "external", "symlink"])
def test_selected_custom_prices_path_is_preserved(tmp_path, monkeypatch, kind):
    from typer.testing import CliRunner

    from dkify.cli import app
    from dkify.config.yaml_write import write_yaml

    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    runner = CliRunner()
    assert (
        runner.invoke(
            app,
            [
                "init",
                "project",
                "--ai",
                "claude",
                "--no-git",
                "--no-runtime",
                "--no-interactive",
            ],
        ).exit_code
        == 0
    )
    config_path = root / ".dk/config.yaml"
    config = yaml.safe_load(config_path.read_text())
    selected = root / "custom.yaml"
    source = "mid: {prompt_per_mtok: 9, completion_per_mtok: 12, last_verified: 2026-09-01}\n# price agreement\n"
    if kind in ("external", "symlink"):
        outside = tmp_path / "external.yaml"
        outside.write_text(source)
        if kind == "symlink":
            selected.symlink_to(outside)
        else:
            selected = outside
    else:
        selected.write_text(source)
    config["distributor"]["prices_path"] = str(selected)
    write_yaml(config_path, config, original=config_path.read_text())
    inactive = root / ".dk/prices.yaml"
    inactive_before = inactive.read_bytes() if inactive.exists() else None
    before = _tree(root)
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code in (0, 1), check.output
    assert _tree(root) == before
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert layered.effective("prices", root)["mid"]["prompt_per_mtok"] == 9
    assert (inactive.read_bytes() if inactive.exists() else None) == inactive_before
    if kind != "contained":
        assert selected.read_text() == source
        assert "skipped" in result.output and str(selected) in result.output
    else:
        assert yaml.safe_load(selected.read_text())["_dk"]["inherit"] == "none"
        assert "# price agreement" in selected.read_text()
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


def test_init_seeds_are_explicit_and_packaged_prices_are_effective(
    tmp_path, monkeypatch
):
    from typer.testing import CliRunner

    from dkify.cli import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    result = CliRunner().invoke(
        app,
        [
            "init",
            "project",
            "--ai",
            "claude",
            "--distributor",
            "on",
            "--no-git",
            "--no-runtime",
            "--no-interactive",
        ],
    )
    assert result.exit_code == 0, result.output
    for name in ("models", "prices", "gates"):
        assert "_dk" in yaml.safe_load((tmp_path / f".dk/{name}.yaml").read_text())
    assert layered.inputs(
        "prices",
        tmp_path / ".dk/prices.yaml",
        yaml.safe_load((tmp_path / ".dk/prices.yaml").read_text()),
        {},
    )[0] == layered.packaged("prices")


def test_adopt_only_updates_manifest(rc1_project, monkeypatch):
    from typer.testing import CliRunner

    from dkify.cli import app

    monkeypatch.chdir(rc1_project)
    before = _tree(rc1_project)
    result = CliRunner().invoke(app, ["upgrade", "--adopt"])
    assert result.exit_code == 0, result.output
    after = _tree(rc1_project)
    assert {k: v for k, v in after.items() if k != ".dk/manifest.json"} == {
        k: v for k, v in before.items() if k != ".dk/manifest.json"
    }


def test_interrupted_publication_preserves_original(tmp_path, monkeypatch):
    import os

    from dkify.config.sparse_migrate import publish

    path = tmp_path / "models.yaml"
    path.write_text("models: {}\n# keep\n")
    path.chmod(0o640)
    before = path.read_bytes()

    def interrupted(source, target):
        raise OSError("publication interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            publish(path, convert("models", path, path.read_text(), pristine=False))
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]
    publish(path, convert("models", path, path.read_text(), pristine=False))
    assert path.stat().st_mode & 0o777 == 0o640
    assert "# keep" in path.read_text()


def test_unsupported_marker_keeps_original_pin(rc1_project, monkeypatch):
    from typer.testing import CliRunner

    from dkify.cli import app

    path = rc1_project / ".dk/models.yaml"
    path.write_text("_dk: {schema: future}\nmodels: {}\n")
    config = rc1_project / ".dk/config.yaml"
    version = yaml.safe_load(config.read_text())["version"]
    monkeypatch.chdir(rc1_project)
    result = CliRunner().invoke(app, ["upgrade"])
    assert result.exit_code == 1
    assert "unsupported _dk" in result.output
    assert yaml.safe_load(config.read_text())["version"] == version
    assert path.read_text() == "_dk: {schema: future}\nmodels: {}\n"


@pytest.mark.parametrize("selection", ["direct", "traversal", "symlink"])
def test_selected_price_inside_retired_runtime_is_retained(
    rc1_project, monkeypatch, selection
):
    from typer.testing import CliRunner

    from dkify.cli import app
    from dkify.config.yaml_write import write_yaml

    monkeypatch.chdir(rc1_project)
    config_path = rc1_project / ".dk/config.yaml"
    config = yaml.safe_load(config_path.read_text())
    version = config["version"]
    selected = rc1_project / ".dk/distributor/negotiated.yaml"
    selected.write_text(
        "mid: {prompt_per_mtok: 9, completion_per_mtok: 12, last_verified: 2026-09-01}\n"
    )
    chosen = ".dk/distributor/negotiated.yaml"
    if selection == "traversal":
        chosen = ".dk/distributor/../distributor/negotiated.yaml"
    elif selection == "symlink":
        (rc1_project / "selected-price.yaml").symlink_to(selected)
        chosen = "selected-price.yaml"
    config["distributor"]["prices_path"] = chosen
    write_yaml(config_path, config, original=config_path.read_text())
    before = _tree(rc1_project)
    runner = CliRunner()
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 1
    assert _tree(rc1_project) == before
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 1
    assert "selected prices source" in applied.output
    assert (
        _tree(rc1_project)[str(selected.relative_to(rc1_project))]
        == before[str(selected.relative_to(rc1_project))]
    )
    assert yaml.safe_load(config_path.read_text())["version"] == version


def test_comment_count_uses_yaml_tokens():
    from dkify.config.sparse_migrate import removed_comments

    assert (
        removed_comments('a: "# text" # removed\nb: 2 # kept\n', "b: 2 # kept\n") == 1
    )


@pytest.mark.parametrize("models", ["partial", "empty-map", "empty-file", "missing"])
def test_recognized_distributor_alias_does_not_create_native_lane(
    rc1_project, monkeypatch, models
):
    from typer.testing import CliRunner

    from dkify.agents.models import UnknownAlias, dkd_roster, resolve
    from dkify.cli import app
    from dkify.pipeline.retry_policy import packaged_dkd_module

    root = rc1_project
    model_path = root / ".dk/models.yaml"
    if models == "partial":
        model_path.write_text(
            "models:\n  premium:\n    claude: custom-premium\n    codex: custom-codex\n    goose: {provider: openrouter, model: custom/goose}\n"
        )
    elif models == "empty-map":
        model_path.write_text("models: {}\n")
    elif models == "empty-file":
        model_path.write_text("")
    else:
        model_path.unlink()
    dist_path = root / ".dk/distributor.yaml"
    dist = yaml.safe_load(dist_path.read_text())
    dist["models"] = {
        "impl-mid": {
            "provider": "openrouter",
            "id": "custom/id",
            "ctx": 1000,
            "tags": ["code", "family:custom"],
        }
    }
    dist["routes"] = {"default": "impl-mid", "by_task_kind": {"code": "impl-mid"}}
    dist["escalation_chain"] = {"code": ["impl-mid"]}
    dist["allocator"] = {"rules": [{"alias": "impl-mid", "when": {"kind": "code"}}]}
    dist_path.write_text(yaml.safe_dump(dist, sort_keys=False))

    def behavior():
        native = {}
        for lane in ("mid", "premium", "impl-mid"):
            for agent in ("claude", "codex", "goose"):
                try:
                    native[lane, agent] = resolve(lane, agent, root)
                except UnknownAlias as exc:
                    native[lane, agent] = (type(exc).__name__, exc.args)
        standalone = packaged_dkd_module("config").DistributorConfig.load(dist_path)
        return (
            native,
            dkd_roster(root),
            standalone.registry.get("impl-mid").id,
            standalone.load_warnings,
            standalone.routes,
            standalone.escalation_chain,
            standalone.allocator,
        )

    before = behavior()
    if models == "partial":
        assert all(
            before[0]["mid", agent][0] == "UnknownAlias"
            for agent in ("claude", "codex", "goose")
        )
    monkeypatch.chdir(root)
    tree = _tree(root)
    runner = CliRunner()
    checked = runner.invoke(app, ["upgrade", "--check"])
    assert checked.exit_code == 1, checked.output
    assert _tree(root) == tree
    applied = runner.invoke(app, ["upgrade"])
    assert applied.exit_code == 0, applied.output
    assert behavior() == before
    assert (
        yaml.safe_load(dist_path.read_text())["models"]["impl-mid"]["id"] == "custom/id"
    )
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
