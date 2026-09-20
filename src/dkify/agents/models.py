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

from dkify.config import ConfigError, load as config_load

from dkify import __version__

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
    """The project's alias map, or the shipped defaults when it has none.

    READ COLLECTING, and that is the point rather than a detail. T025 migrated the
    read and left the typing undone because this loader falls back to
    `DEFAULT_MODELS` when the file will not parse: under a fail-fast schema, one
    misspelled key would have stopped being ignored and started discarding the
    project's ENTIRE alias map in silence — every `[model:...]` marker in every
    tasks.md resolving to a shipped default instead of what the project chose, with
    no error, no exit code, and a bill that looks slightly wrong at the end of the
    month.

    `validate` removes that trade. A row that does not read is dropped and reported;
    the rows that do read still apply. So a typo now costs the one alias it is in,
    where before it was ignored entirely and after a naive typing it would have cost
    all of them.

    The whole-file fallback stays for the cases it was always for — no project, no
    file, or nothing usable left — because "this project has not chosen" and "this
    project chose badly" want the same answer from a resolver on a hot path.

    NOTHING IS PRINTED HERE. `resolve()` runs for every dispatched task, and a loader
    that warns on each call teaches people to ignore it. The problems reach the user
    through the paths built for that: DK006 in `doctor`, generated from the registry,
    and `dkify config validate .dk/models.yaml`.
    """
    if project_root is None:
        return dict(DEFAULT_MODELS)
    path = Path(project_root) / MODELS_REL
    if not path.exists():
        return dict(DEFAULT_MODELS)
    try:
        data = config_load(MODELS_REL, project_root, collect=True).data
    except ConfigError:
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


def ensure_model_aliases(project_root: Path) -> list[str]:
    """Append shipped aliases the project's `.dk/models.yaml` does not define yet.

    Append-only, and it never touches a row that already exists — `models.yaml` is
    user-owned, and `init` seeds it precisely so a project can edit it. Same posture as
    `ensure_gitignore`, for the same reason: the one thing worse than a missing row is a
    tool that discards the row somebody set by hand.

    WHY IT IS NEEDED. `init` writes `models.yaml` only when missing, and upgrade
    deliberately does not overwrite it. That is right for existing rows and wrong for new
    ones: `bulk-mechanical` shipped as a fourth capability band and reached new projects
    only. Every existing project kept three tiers, and a `[model:bulk-mechanical]` marker
    in its tasks.md would raise UnknownAlias — a hard failure, since resolution never
    falls back to an agent default (see `UnknownAlias`).

    `LEGACY_CODEX_DEFAULTS` cannot cover this: it translates a stale VALUE at resolve
    time, and a missing alias has no value to translate.
    """
    path = project_root / MODELS_REL
    if not path.is_file():
        return []
    try:
        data = config_load(MODELS_REL, project_root).data
    except ConfigError:
        return []  # a file we cannot parse is a doctor finding, not ours to rewrite
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        return []

    missing = [alias for alias in DEFAULT_MODELS if alias not in data["models"]]
    if not missing:
        return []

    rendered = [
        "",
        f"# Added by dkify {__version__}: capability bands this project did not have yet.",
        "# Edit freely — these are defaults, not a managed section.",
    ]
    for alias in missing:
        rendered.append(
            yaml.dump({alias: DEFAULT_MODELS[alias]}, default_flow_style=False,
                      sort_keys=False).rstrip()
        )
    # One level of indent throughout, comments included: these are entries under the
    # top-level `models:` mapping, and a comment at column 0 reads like a new section.
    lines = [line for chunk in rendered for line in chunk.split("\n")]
    body = "\n".join("" if not line else "  " + line for line in lines)
    with open(path, "a") as handle:
        handle.write(body.rstrip() + "\n")
    return missing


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
# Model ids move, and nothing here verifies one. `dkify distributor drift` checks every
# OpenRouter-backed id — the goose rows below, and the distributor pool — against the live
# catalogue, and reports ids the provider has retired and prices that have changed. It
# cannot check an id that is private to an agent CLI (claude's `opus`, cursor's model
# names): there is no catalogue to ask, and the first sign is the CLI rejecting it.
#
# Two consequences worth knowing. The claude rows are capability ALIASES on purpose —
# `opus`/`sonnet`/`haiku` float to whatever that CLI currently calls best, so they do not
# rot. The cursor rows are concrete ids and do.

"""
    return header + yaml.dump({"models": DEFAULT_MODELS}, default_flow_style=False, sort_keys=False)
