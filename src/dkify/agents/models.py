"""`.dk/models.yaml` — one alias, seven concrete model ids.

WHY AN ALIAS LAYER

`dk-swarm` hardcodes `--model sonnet`. That string means something to Claude Code, means
nothing to codex, and is a different string again for goose, which does not take a model
flag at all in the way the others do — it resolves models through a provider block in
`~/.config/goose/config.yaml`. So "use the good model for this task" cannot be expressed
once unless something maps it.

The alias is also what makes routing possible later: `[model:impl-premium]` in a tasks.md
row, a tier ceiling in an efficiency budget, and a leaderboard column all want to name a
CAPABILITY, not `claude-sonnet-4-5-20250929`.

WHY GOOSE'S VALUE IS AN OBJECT

Goose 1.50 accepts --provider and --model independently. Mapping both makes
provider selection explicit and allows OpenRouter and other configured providers,
without rewriting the operator's global config or copying credentials.

UNKNOWN ALIASES RAISE

There is no fallback to "whatever the agent defaults to". A run that silently used a
different model than the one requested produces a leaderboard row, a cost figure and a
review verdict that are all attributed to the wrong thing.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

MODELS_REL = ".dk/models.yaml"

#: Shipped defaults. A project overrides any row by writing its own `.dk/models.yaml`;
#: `init` seeds this file so the mapping is visible and editable rather than buried here.
#:
#: Tiers are capability bands, not vendors: `bulk` for high-volume mechanical work,
#: `cheap` for docs and small edits, `mid` for ordinary code and tests, `premium` for
#: design and review. Routing ceilings in the efficiency budgets refer to these names.
#:
#: `bulk` was added below `cheap` rather than inserted mid-order on purpose: TIER_ORDER
#: is cheapest-first and budgets compare rank, so appending at the bottom leaves every
#: existing floor and ceiling meaning exactly what it meant before.
#:
#: An agent with fewer native bands than tiers maps more than one tier to the same model.
#: That is expected, not a gap to fill with a worse model.
DEFAULT_MODELS: dict[str, dict] = {
    "impl-premium": {
        "tier": "premium",
        "claude": "opus",
        "codex": "gpt-6-astra",
        "cursor": "grok-4.6",
        "gemini": "gemini-2.5-pro",
        "qwen": "qwen3-coder-plus",
        "opencode": "anthropic/claude-opus-4-8",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4-pro-0813"},
    },
    "impl-mid": {
        "tier": "mid",
        "claude": "sonnet",
        "codex": "gpt-5.6-terra",
        "cursor": "grok-4.3",
        "gemini": "gemini-2.5-flash",
        "qwen": "qwen3-coder-plus",
        "opencode": "anthropic/claude-sonnet-4-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4.1-flash"},
    },
    "docs-cheap": {
        "tier": "cheap",
        "claude": "haiku",
        "codex": "gpt-5.6-luna",
        "cursor": "grok-build-0.1",
        "gemini": "gemini-2.5-flash-lite",
        "qwen": "qwen3-coder-flash",
        "opencode": "anthropic/claude-haiku-4-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4-flash-0731:batch"},
    },
    "bulk-mechanical": {
        "tier": "bulk",
        "claude": "haiku",
        "codex": "gpt-5.6-luna",
        "cursor": "grok-build-0.1",
        "gemini": "gemini-2.5-flash-lite",
        "qwen": "qwen3-coder-flash",
        "opencode": "anthropic/claude-haiku-4-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4-flash-0731"},
    },
}

#: Cheapest-first. `tags/budgets.py` and `routing.py` compare rank against this order.
TIERS = ("bulk", "cheap", "mid", "premium")

# Existing projects own their seeded models file, so upgrades intentionally do not
# overwrite it. Translate only the exact Codex values dkify shipped for these aliases;
# every other project-selected model remains untouched.
LEGACY_CODEX_DEFAULTS = {
    ("impl-premium", "gpt-5"): "gpt-6-astra",
    ("impl-mid", "gpt-5-codex"): "gpt-5.6-terra",
    ("docs-cheap", "gpt-5-mini"): "gpt-5.6-luna",
}


class UnknownAlias(KeyError):
    """An alias no `.dk/models.yaml` defines. Never falls back to the agent's default."""

    def __init__(self, alias: str, known: list[str]):
        self.alias = alias
        super().__init__(
            f"unknown model alias {alias!r}. Defined: {', '.join(known) or '(none)'}. "
            f"Add it to {MODELS_REL}."
        )


@dataclass(frozen=True)
class GooseProvider:
    """Explicit Goose provider and model identity."""

    provider: str
    model: str
    base_url: str | None = None

    def config_yaml(self, api_key: str | None) -> str:
        """The `~/.config/goose/config.yaml` goose needs before a headless run.

        Written by the adapter as an `ArgvSpec.prewrite` entry rather than by a separate
        setup step, so a run either has its provider configured or does not happen.
        """
        lines = [f"active_provider: {self.provider}", "GOOSE_TELEMETRY_ENABLED: false", "providers:"]
        lines.append(f"  {self.provider}:")
        lines.append("    enabled: true")
        lines.append(f"    model: {self.model}")
        if self.base_url:
            lines.append(f"    base_url: {self.base_url}")
        if api_key:
            lines.append(f"    api_key: {api_key}")
        lines.append("    configured: true")
        return "\n".join(lines) + "\n"


def load_models(project_root: Path | None = None) -> dict[str, dict]:
    """The project's alias map, or the shipped defaults when it has none."""
    if project_root is None:
        return dict(DEFAULT_MODELS)
    path = Path(project_root) / MODELS_REL
    if not path.exists():
        return dict(DEFAULT_MODELS)
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError:
        return dict(DEFAULT_MODELS)
    models = data.get("models")
    return models if isinstance(models, dict) and models else dict(DEFAULT_MODELS)


def resolve(alias: str, agent: str, project_root: Path | None = None) -> str | GooseProvider:
    """The concrete model this agent should be given for `alias`."""
    models = load_models(project_root)
    if alias not in models:
        raise UnknownAlias(alias, sorted(models))
    row = models[alias] or {}
    if agent not in row:
        raise UnknownAlias(f"{alias}[{agent}]", sorted(k for k in row if k != "tier"))
    value = row[agent]
    if isinstance(value, dict):
        if agent == "goose" and any(not isinstance(value.get(key), str) or not value[key].strip() for key in ("provider", "model")):
            from dkify.agents.runtime import UnsupportedInvocation
            raise UnsupportedInvocation("Goose aliases require nonempty provider and model strings")
        return GooseProvider(
            provider=str(value.get("provider", "")),
            model=str(value.get("model", "")),
            base_url=value.get("base_url"),
        )
    concrete = str(value)
    if agent == "codex":
        return LEGACY_CODEX_DEFAULTS.get((alias, concrete), concrete)
    return concrete


def tier_of(alias: str, project_root: Path | None = None) -> str | None:
    row = load_models(project_root).get(alias) or {}
    return row.get("tier")


def render_models_yaml() -> str:
    """The seeded `.dk/models.yaml`, with the reasoning a reader needs to edit it."""
    header = """\
# Model aliases — one name per capability, mapped to what each agent calls it.
#
# Commands and routing rules name an ALIAS, never a provider's model id: the same
# capability is a different string in every CLI, and a `[model:...]` marker in a
# tasks.md row has to mean the same thing whichever agent picks the row up.
#
# `tier` is the capability band (bulk | cheap | mid | premium), cheapest first.
# Efficiency budgets set floors and ceilings against these names, so a docs task
# cannot silently route to a premium model. An agent with fewer native bands than
# tiers maps more than one tier to the same model; that is expected.
#
# Goose mappings select both --provider and --model for the child process.
# No global config is rewritten and credentials remain in Goose/environment.
# Without --model, optional goose.provider/model in .dk/config.yaml wins over
# active Goose environment/config. Configure the model your provider supports.
#
# Model ids move. `dkify doctor` reports an alias its agent no longer recognises.

"""
    return header + yaml.dump({"models": DEFAULT_MODELS}, default_flow_style=False, sort_keys=False)
