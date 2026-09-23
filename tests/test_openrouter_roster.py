"""DK-OS PR 1: the OpenRouter-only scaffold and the fixed five-alias roster.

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

runner = CliRunner()

ROSTER = {
    "flash": ("deepseek/deepseek-v4.1-flash", "deepseek", 1048576, 0.30, 1.20),
    "sonnet": ("anthropic/claude-sonnet-5", "anthropic", 1000000, 2.00, 10.00),
    "opus": ("anthropic/claude-opus-5.5", "anthropic", 1000000, 4.00, 20.00),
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


def test_openrouter_is_the_only_live_provider(project):
    data = _yaml(project, ".dk/distributor.yaml")
    assert set(data["providers"]) == {"openrouter"}
    assert data["providers"]["openrouter"]["api_key_env"] == "OPENROUTER_API_KEY"


def test_nvidia_and_openai_stay_documented_as_opt_in_blocks(project):
    text = (project / ".dk/distributor.yaml").read_text()
    assert "# nvidia:" in text and "#   api_key_env: NVIDIA_API_KEY" in text
    assert "# openai:" in text and "#   api_key_env: OPENAI_API_KEY" in text


def test_the_roster_is_exactly_the_five_fixed_aliases(project):
    models = _yaml(project, ".dk/distributor.yaml")["models"]
    assert set(models) == set(ROSTER)
    for alias, (model_id, family, ctx, _, _) in ROSTER.items():
        body = models[alias]
        assert body["provider"] == "openrouter"
        assert body["id"] == model_id
        assert body["ctx"] == ctx
        assert f"family:{family}" in body["tags"]
        assert "~" not in body["id"] and "latest" not in body["id"]


def test_only_the_judge_is_reviewer_eligible(project):
    models = _yaml(project, ".dk/distributor.yaml")["models"]
    reviewers = {a for a, b in models.items() if {"review", "judge"} & set(b["tags"])}
    assert reviewers == {"judge"}


def test_routes_chains_rules_and_policy_match_the_brief(project):
    data = _yaml(project, ".dk/distributor.yaml")
    assert data["routes"] == {
        "default": "sonnet",
        "by_task_kind": {"setup": "flash", "test": "flash", "code": "sonnet",
                         "refactor": "opus", "docs": "docs", "review": "judge"},
    }
    assert data["escalation_chain"] == {
        "setup": ["flash", "sonnet"], "test": ["flash", "sonnet"],
        "code": ["sonnet", "opus"], "docs": ["docs", "sonnet"], "refactor": ["opus"],
    }
    assert data["allocator"]["rules"] == [
        {"alias": "opus", "when": {"complexity": "high"}},
        {"alias": "opus", "when": {"risk": "high"}},
        {"alias": "flash", "when": {"kind": "setup"}},
        {"alias": "flash", "when": {"kind": "test"}},
        {"alias": "docs", "when": {"kind": "docs"}},
        {"alias": "opus", "when": {"kind": "refactor"}},
        {"alias": "sonnet", "when": {"kind": "code"}},
    ]
    assert data["routing"]["mode"] == "static"
    assert data["policy"]["budget_usd_per_run"] == 15.00


def test_prices_cover_the_roster_at_the_brief_rates(project):
    prices = _yaml(project, ".dk/prices.yaml")
    rows = {k: v for k, v in prices.items() if k != "_meta"}
    assert set(rows) == set(ROSTER)
    for alias, (_, _, _, prompt, completion) in ROSTER.items():
        assert rows[alias]["prompt_per_mtok"] == prompt
        assert rows[alias]["completion_per_mtok"] == completion
        assert rows[alias]["last_verified"] == date(2026, 9, 22)


def test_thinking_is_priced_as_completion_on_every_row(project):
    """OpenRouter bills reasoning tokens as output tokens."""
    prices = _yaml(project, ".dk/prices.yaml")
    for alias, row in prices.items():
        if alias == "_meta":
            continue
        assert row["thinking_per_mtok"] == row["completion_per_mtok"], alias


def test_a_fresh_price_table_claims_no_sync(project):
    from dkify.distributor import prices_stamp

    assert _yaml(project, ".dk/prices.yaml")["_meta"] == {"last_synced": None}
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
    assert cfg.routes.by_phase_label == {}
