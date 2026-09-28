"""#414 fix round 1: `dkify upgrade` of a real pre-lanes project leaves dkd loadable.

The template refresh replaces a pristine distributor.yaml; the lane migration must run
first, or the provider blocks it moves into models.yaml are gone. Each case upgrades a
project whose seeds are byte-identical to what an earlier release shipped, then loads
dkd's registry the way `dkd run` does and resolves every lane on the engine too.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.scaffold import manifest as mf

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures"
SEEDS = {".dk/distributor.yaml": "distributor.yaml", ".dk/prices.yaml": "prices.yaml",
         ".dk/models.yaml": "models.yaml"}
LANES = ("fast", "docs", "mid", "premium", "judge")


def _project(tmp_path, monkeypatch, release: str, *, edit_models: bool = False) -> Path:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], capture_output=True, check=False)
    result = runner.invoke(app, ["init", "x", "--ai", "claude", "--no-git",
                                 "--no-interactive", "--distributor", "on"])
    assert result.exit_code == 0, result.output
    m = mf.load(tmp_path)
    for rel, name in SEEDS.items():
        data = (FIXTURES / release / name).read_bytes()
        (tmp_path / rel).write_bytes(data)
        m.entries[rel].sha256 = mf.sha256_bytes(data)
    mf.save(tmp_path, m, dkify_version="2.6.0")
    if edit_models:
        models = tmp_path / ".dk/models.yaml"
        models.write_text(models.read_text() + "  # my own note\n")
    config = yaml.safe_load((tmp_path / ".dk/config.yaml").read_text())
    config.setdefault("execution", {})["escalation_chain"] = {
        "code": ["impl-mid", "impl-premium"], "docs": ["docs-cheap", "impl-mid"]}
    (tmp_path / ".dk/config.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    return tmp_path


def _dkd_loads_every_lane(root: Path) -> None:
    from dkd.config import DistributorConfig

    config = DistributorConfig.load(root / ".dk/distributor.yaml")
    for lane in LANES:
        assert config.registry.get(lane).alias == lane, lane
    for kind, chain in config.escalation_chain.items():
        assert all(config.registry.get(a) is not None for a in chain), (kind, chain)


def _engine_resolves_every_lane(root: Path) -> None:
    from dkify.agents.models import resolve
    from dkify.pipeline.escalation import escalation_settings

    from dkify.agents.models import load_models
    # Missing legacy lanes stay missing; upgrade no longer adds a new capability.
    for lane in ("fast", "docs", "mid", "premium"):
        if lane in load_models(root):
            assert resolve(lane, "claude", root)
    chain = escalation_settings(root).chain
    assert chain["code"] == ("mid", "premium")


def _renames(output: str) -> list[str]:
    lines = output.splitlines()
    at = next((i for i, line in enumerate(lines)
               if re.search(r"(would rename|renamed) \d+ pre-3\.0", line)), None)
    if at is None:
        return []
    out = []
    for line in lines[at + 1:]:
        if not line.startswith("    "):
            break
        out.append(line.strip())
    return out


@pytest.mark.parametrize("release, edit_models", [
    ("scaffold-2.6.0", False),     # repro A with the 2.6.0 render recognised: refreshed
    ("scaffold-2.6.0", True),      # repro A as reported: models.yaml kept
    ("scaffold-pre-lanes", False),  # a DK-OS-v3-shaped project, untouched
    ("scaffold-pre-lanes", True),   # repro B: DK-OS-v3 with a one-line models.yaml edit
])
def test_upgrade_leaves_dkd_and_the_engine_able_to_run_every_lane(
        tmp_path, monkeypatch, release, edit_models):
    root = _project(tmp_path, monkeypatch, release, edit_models=edit_models)
    from dkify.agents.models import resolve
    def resolutions():
        result = {}
        for lane in LANES:
            for agent in ('claude', 'codex', 'goose'):
                try:
                    result[lane, agent] = resolve(lane, agent, root)
                except Exception as exc:
                    result[lane, agent] = type(exc).__name__
        return result
    legacy = resolutions()
    check = runner.invoke(app, ["upgrade", "--check"])
    real = runner.invoke(app, ["upgrade"])
    assert real.exit_code == 0, real.output
    # --check reports exactly what the real run does.
    assert _renames(check.output) == _renames(real.output)
    _dkd_loads_every_lane(root)
    _engine_resolves_every_lane(root)
    assert resolutions() == legacy
    if edit_models:
        assert "# my own note" in (root / ".dk/models.yaml").read_text()
    again = runner.invoke(app, ["upgrade"])
    assert _renames(again.output) == []


def test_a_pristine_distributor_yaml_gives_up_a_projects_own_id_before_it_is_replaced(
        tmp_path, monkeypatch):
    """The refresh replaces distributor.yaml only when it is pristine, so a project's own id
    can only reach models.yaml from an EDITED one — which the refresh keeps. Either way the
    migration reads the file on disk before anything replaces it."""
    root = _project(tmp_path, monkeypatch, "scaffold-pre-lanes", edit_models=True)
    dist = root / ".dk/distributor.yaml"
    dist.write_text(dist.read_text().replace(
        "    id: anthropic/claude-sonnet-5\n", "    id: my/custom-sonnet   # USER custom id\n", 1))
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    models = (root / ".dk/models.yaml").read_text()
    assert "id: my/custom-sonnet   # USER custom id" in models
    assert yaml.safe_load(models)["models"]["mid"]["dkd"]["id"] == "my/custom-sonnet"
    _dkd_loads_every_lane(root)
    from dkd.config import DistributorConfig

    assert DistributorConfig.load(dist).registry.get("mid").id == "my/custom-sonnet"


def test_a_lane_with_no_dkd_column_falls_back_to_the_shipped_one(tmp_path):
    """(b) Defensive: a models.yaml kept without dkd columns still gives dkd every lane."""
    from dkd.config import DistributorConfig

    dk = tmp_path / ".dk"
    dk.mkdir()
    (dk / "models.yaml").write_text(
        "models:\n  mid:\n    tier: mid\n    claude: sonnet\n"
        "    dkd: {provider: openrouter, id: my/mid, ctx: 1000, tags: [\"family:x\"]}\n"
        "  premium:\n    tier: premium\n    claude: opus\n")
    (dk / "distributor.yaml").write_text(yaml.safe_dump({
        "providers": {"openrouter": {"api_key_env": "OPENROUTER_API_KEY"}},
        "routes": {"default": "mid", "by_task_kind": {"review": "judge"}},
        "policy": {"max_parallel": 1, "per_task_timeout_s": 60, "auto_commit": True,
                   "commit_identity": {"author": "A <a@b.c>", "trailer_lines": []}}}))
    config = DistributorConfig.load(dk / "distributor.yaml")
    assert config.registry.get("mid").id == "my/mid"               # the project's own
    assert config.registry.get("premium").id == "anthropic/claude-opus-5.5"  # shipped
    assert config.registry.get("judge").family == "openai"


def test_moving_a_projects_own_id_into_a_refreshable_models_yaml_says_it_is_now_theirs(
        tmp_path, monkeypatch):
    root = _project(tmp_path, monkeypatch, "scaffold-pre-lanes")
    dist = root / ".dk/distributor.yaml"
    dist.write_text(dist.read_text().replace(
        "    id: anthropic/claude-sonnet-5\n", "    id: my/custom-sonnet\n", 1))
    check = runner.invoke(app, ["upgrade", "--check"])
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    for output in (check.output, result.output):
        flat = " ".join(output.split())
        assert ".dk/models.yaml:" in flat
        assert ".dk/models.yaml to explicit replacement" in flat
    models = yaml.safe_load((root / ".dk/models.yaml").read_text())["models"]
    assert models["mid"]["dkd"]["id"] == "my/custom-sonnet"
