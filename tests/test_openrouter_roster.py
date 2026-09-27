"""DK-OS PR 1: the OpenRouter-only scaffold and the fixed five-lane roster.

Since #414 the roster is the `dkd` column of `.dk/models.yaml`'s lanes (fast, docs, mid,
premium, judge), not a `models:` block in distributor.yaml.

Owner decisions 1 and 2 (dkos-handoff.md). Every assertion reads what `dkify init`
actually writes into a project, not the template, because the scaffold is what ships.
"""

from __future__ import annotations

import subprocess
from datetime import date

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config.layered import effective

runner = CliRunner()

ROSTER = {
    "fast": ("deepseek/deepseek-v4.1-flash", "deepseek", 1048576, 0.30, 1.20),
    "mid": ("anthropic/claude-sonnet-5", "anthropic", 1000000, 2.00, 10.00),
    "premium": ("anthropic/claude-opus-5.5", "anthropic", 1000000, 4.00, 20.00),
    "docs": ("google/gemini-3.5-flash-lite", "google", 1048576, 0.30, 2.50),
    "judge": ("openai/gpt-6-sol", "openai", 1050000, 2.00, 10.00),
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Exactly the acceptance scaffold: `dkify init x --ai claude,goose` (distributor defaults on)."""
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    result = runner.invoke(
        app, ["init", "x", "--ai", "claude,goose", "--no-git", "--no-interactive"]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dk/distributor.yaml").is_file(), "distributor must default on"
    return tmp_path


def _yaml(project, rel):
    return yaml.safe_load((project / rel).read_text())


def _dkd_column(project):
    """dkd's roster: the `dkd` column of every models.yaml lane."""
    return {lane: row["dkd"] for lane, row in effective("models", project)["models"].items()
            if "dkd" in row}


def test_openrouter_is_the_only_live_provider(project):
    data = _yaml(project, ".dk/distributor.yaml")
    assert set(data["providers"]) == {"openrouter"}
    assert data["providers"]["openrouter"]["api_key_env"] == "OPENROUTER_API_KEY"


def test_nvidia_and_openai_stay_documented_as_opt_in_blocks(project):
    text = (project / ".dk/distributor.yaml").read_text()
    assert "# nvidia:" in text and "#   api_key_env: NVIDIA_API_KEY" in text
    assert "# openai:" in text and "#   api_key_env: OPENAI_API_KEY" in text


def test_the_roster_is_exactly_the_five_fixed_aliases(project):
    assert "models" not in _yaml(project, ".dk/distributor.yaml")
    models = _dkd_column(project)
    assert set(models) == set(ROSTER)
    for alias, (model_id, family, ctx, _, _) in ROSTER.items():
        body = models[alias]
        assert body["provider"] == "openrouter"
        assert body["id"] == model_id
        assert body["ctx"] == ctx
        assert f"family:{family}" in body["tags"]
        assert "~" not in body["id"] and "latest" not in body["id"]


def test_only_the_judge_is_reviewer_eligible(project):
    models = _dkd_column(project)
    reviewers = {a for a, b in models.items() if {"review", "judge"} & set(b["tags"])}
    assert reviewers == {"judge"}


def test_routes_chains_rules_and_policy_match_the_brief(project):
    data = _yaml(project, ".dk/distributor.yaml")
    assert data["routes"] == {
        "default": "mid",
        "by_task_kind": {"setup": "fast", "test": "fast", "code": "mid",
                         "refactor": "premium", "docs": "docs", "review": "judge"},
    }
    assert data["escalation_chain"] == {
        "setup": ["fast", "mid"], "test": ["fast", "mid"],
        "code": ["mid", "premium"], "docs": ["docs", "mid"], "refactor": ["premium"],
    }
    assert data["allocator"]["rules"] == [
        {"alias": "premium", "when": {"complexity": "high"}},
        {"alias": "premium", "when": {"risk": "high"}},
        {"alias": "fast", "when": {"kind": "setup"}},
        {"alias": "fast", "when": {"kind": "test"}},
        {"alias": "docs", "when": {"kind": "docs"}},
        {"alias": "premium", "when": {"kind": "refactor"}},
        {"alias": "mid", "when": {"kind": "code"}},
    ]
    # One vocabulary (#414): the engine's chains are dkd's chains.
    assert _yaml(project, ".dk/config.yaml")["execution"]["escalation_chain"] == \
        data["escalation_chain"]
    assert data["routing"]["mode"] == "static"
    assert data["policy"]["budget_usd_per_run"] == 15.00


def test_prices_cover_the_roster_at_the_brief_rates(project):
    prices = effective("prices", project)
    rows = {k: v for k, v in prices.items() if k != "_meta"}
    assert set(rows) == set(ROSTER)
    for alias, (_, _, _, prompt, completion) in ROSTER.items():
        assert rows[alias]["prompt_per_mtok"] == prompt
        assert rows[alias]["completion_per_mtok"] == completion
        assert rows[alias]["last_verified"] == date(2026, 9, 22)


def test_thinking_is_priced_as_completion_on_every_row(project):
    """OpenRouter bills reasoning tokens as output tokens."""
    prices = effective("prices", project)
    for alias, row in prices.items():
        if alias == "_meta":
            continue
        assert row["thinking_per_mtok"] == row["completion_per_mtok"], alias


def test_a_fresh_price_table_claims_no_sync(project):
    from dkify.distributor import prices_stamp

    assert "_meta" not in _yaml(project, ".dk/prices.yaml")
    assert effective("prices", project)["_meta"] == {"last_synced": None}
    stamp = prices_stamp(project)
    assert stamp.source == "last_verified"
    assert stamp.when == date(2026, 9, 22)


def test_the_shipped_config_loads_in_the_vendored_runtime(project):
    import sys

    sys.path.insert(0, str(project / ".dk" / "distributor" / "src"))
    try:
        from dkd.config import DistributorConfig

        cfg = DistributorConfig.load(project / ".dk" / "distributor.yaml")
    finally:
        sys.path.pop(0)
    assert cfg.routes.planner is None
    assert not hasattr(cfg.routes, "by_phase_label")
    # DK-OS PR 4 task 4: the shipped template no longer carries a `gates:` block
    # (.dk/gates.yaml is the one gate definition, run by dkd through the engine), so a
    # fresh scaffold's config loads with no warnings at all. Pins that "no warning on a
    # fresh scaffold" stays true.
    assert cfg.load_warnings == ()


# ---------- dkify check ----------


def _provider_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if "_API_KEY" in line]


def test_check_with_only_openrouter_set_gives_no_provider_warn(project, monkeypatch):
    """The acceptance check DK-OS-v3 runs after `dkify upgrade`."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    result = runner.invoke(app, ["check"])

    lines = _provider_lines(result.output)
    assert not [line for line in lines if "WARN" in line], result.output
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY"):
        assert any(var in line and "optional, not configured" in line for line in lines), result.output


def test_check_with_openrouter_only_in_env_local_gives_no_provider_warn(project, monkeypatch):
    """Item 14 acceptance: `dkify check` must see `.env.local` the way `dkd` does. With
    OPENROUTER_API_KEY present only in .env.local (never exported), there is no provider WARN
    and the opt-in keys still read as optional. The secret itself must never be printed."""
    for var in ("OPENROUTER_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    secret = "sk-or-v1-0123456789abcdefSECRET"
    (project / ".env.local").write_text(f'OPENROUTER_API_KEY="{secret}"\n')

    result = runner.invoke(app, ["check"])

    lines = _provider_lines(result.output)
    assert not [line for line in lines if "WARN" in line], result.output
    for var in ("NVIDIA_API_KEY", "OPENAI_API_KEY"):
        assert any(var in line and "optional, not configured" in line for line in lines), result.output
    assert secret not in result.output
    assert "0123456789abcdef" not in result.output


def test_check_still_warns_when_openrouter_is_missing(project, monkeypatch):
    for var in ("OPENROUTER_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    result = runner.invoke(app, ["check"])

    warned = [line for line in _provider_lines(result.output) if "WARN" in line]
    assert len(warned) == 1 and "OPENROUTER_API_KEY" in warned[0], result.output


def test_a_provider_the_project_opts_into_is_required_again(project, monkeypatch):
    """Opt-in means: uncomment the block AND route a model to it. Then its key is required."""
    from dkify.distributor import missing_env_vars, optional_env_vars

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    path = project / ".dk/distributor.yaml"
    data = yaml.safe_load(path.read_text())
    data["providers"]["nvidia"] = {"base_url": "https://integrate.api.nvidia.com/v1",
                                   "api_key_env": "NVIDIA_API_KEY"}
    data.setdefault("models", {})["deepseek-pro"] = {"provider": "nvidia", "id": "deepseek-ai/deepseek-v4-pro",
                                      "ctx": 131072, "tags": ["code", "family:deepseek"]}
    path.write_text(yaml.dump(data, sort_keys=False))

    assert missing_env_vars(project) == ["NVIDIA_API_KEY"]
    assert "NVIDIA_API_KEY" not in optional_env_vars(project)


def test_a_declared_provider_no_model_uses_is_optional(project, monkeypatch):
    from dkify.distributor import missing_env_vars, optional_env_vars

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    path = project / ".dk/distributor.yaml"
    data = yaml.safe_load(path.read_text())
    data["providers"]["openai"] = {"base_url": "https://api.openai.com/v1",
                                   "api_key_env": "OPENAI_API_KEY"}
    path.write_text(yaml.dump(data, sort_keys=False))

    assert missing_env_vars(project) == []
    assert "OPENAI_API_KEY" in optional_env_vars(project)


# ---------- .dk/models.yaml ----------


def test_models_yaml_names_no_retired_goose_id(project):
    models = effective("models", project)["models"]
    goose_ids = {row["goose"]["model"] for row in models.values() if "goose" in row}
    assert "deepseek/deepseek-v4-flash-0731:batch" not in goose_ids
    assert models["docs"]["goose"] == {
        "provider": "openrouter", "model": "google/gemini-3.5-flash-lite",
    }


def test_models_yaml_supported_native_rows_use_current_ids(project):
    models = effective("models", project)["models"]
    assert models["premium"]["claude"] == "opus"
    assert models["mid"]["claude"] == "sonnet"
    assert models["premium"]["codex"] == "gpt-6-astra"
    assert models["docs"]["goose"] == {
        "provider": "openrouter", "model": "google/gemini-3.5-flash-lite",
    }
