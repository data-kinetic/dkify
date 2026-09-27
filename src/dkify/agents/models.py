"""`.dk/models.yaml` — one lane per capability, a concrete model id per backend (#414).

The lane VOCABULARY (`fast`, `docs`, `mid`, `premium`, `judge`), its tiers, the pre-3.0
alias map and the shipped mapping live in `dkd/lanes.py`, shared with the vendored dkd;
this module is the engine's reader of the project's copy.

WHY AN ALIAS LAYER

`dk-swarm` hardcodes `--model sonnet`. That string means something to Claude Code, means
nothing to codex, and is a different string again for goose, which does not take a model
flag at all in the way the others do — it resolves models through a provider block in
`~/.config/goose/config.yaml`. So "use the good model for this task" cannot be expressed
once unless something maps it.

The alias is also what makes routing possible later: `[model:premium]` in a tasks.md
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

def _lanes():
    """The shared lane vocabulary, `dkd/lanes.py` (#414) — the one definition of the lane
    names, their tiers, the pre-3.0 alias map and the shipped per-backend mapping."""
    from dkify.pipeline.retry_policy import lanes

    return lanes()


def _default_models() -> dict[str, dict]:
    """Shipped defaults: `dkd/lanes.py`'s `DEFAULT_LANES`, one row per lane. A project
    overrides any row by writing its own `.dk/models.yaml`; `init` seeds that file so the
    mapping is visible and editable rather than buried here.

    Tiers are capability bands, not vendors: `bulk` for high-volume mechanical work
    (`fast`), `cheap` for docs and small edits (`docs`), `mid` for ordinary code, `premium`
    for design and review. An agent with fewer native bands than lanes maps more than one
    lane to the same model. That is expected, not a gap to fill with a worse model."""
    import copy

    return copy.deepcopy(_lanes().DEFAULT_LANES)


def __getattr__(name: str):
    # `DEFAULT_MODELS` is computed on first use, not at import: the lane table is loaded
    # from the templates tree, and resolving that path imports `dkify.scaffold.init`,
    # which imports this module.
    if name == "DEFAULT_MODELS":
        return _default_models()
    raise AttributeError(name)


#: Cheapest-first. `tags/budgets.py` and `routing.py` compare rank against this order.
TIERS = ("bulk", "cheap", "mid", "premium")

# Existing projects own their seeded models file, so upgrades intentionally do not
# overwrite it. Translate only the exact Codex values dkify shipped for these lanes;
# every other project-selected model remains untouched.
LEGACY_CODEX_DEFAULTS = {
    ("premium", "gpt-5"): "gpt-6-astra",
    ("mid", "gpt-5-codex"): "gpt-5.6-terra",
    ("docs", "gpt-5-mini"): "gpt-5.6-luna",
}


class UnknownAlias(KeyError):
    """A lane (or alias) no `.dk/models.yaml` row maps for the agent. Never falls back to
    the agent's default: a run that silently used another model is attributed wrongly."""

    def __init__(self, alias: str, known: list[str]):
        self.alias = alias
        super().__init__(
            f"unknown model alias {alias!r} (no such lane). Defined: "
            f"{', '.join(known) or '(none)'}. "
            f"Lanes are {', '.join(_lanes().LANES)}; add or map it in {MODELS_REL}."
        )


def lane_key(models: dict, name: str | None) -> str | None:
    """The key in `models` that answers for `name` — as written, as its lane, or as a
    pre-3.0 alias of that lane — or None. A models.yaml written before 3.0 (`impl-mid`)
    answers for `mid`, and a migrated one (`mid`) for a tasks.md's `[model:sonnet]`."""
    return _lanes().lookup(models, name)


def canonical(name: str | None) -> str | None:
    """The lane `name` means (`sonnet` -> `mid`); a project's own alias unchanged."""
    return _lanes().canonical(name)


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
        return _default_models()
    path = Path(project_root) / MODELS_REL
    if not path.exists():
        return _default_models()
    try:
        data = config_load(MODELS_REL, project_root, collect=True).data
    except ConfigError as exc:
        from dkify.config.layered import LayeredConfigError
        if isinstance(exc, LayeredConfigError):
            raise
        return _default_models()
    models = data.get("models")
    return models if isinstance(models, dict) and models else _default_models()


def resolve(alias: str, agent: str, project_root: Path | None = None) -> str | GooseProvider:
    """The concrete model this agent should be given for `alias`."""
    models = load_models(project_root)
    key = lane_key(models, alias)
    if key is None:
        raise UnknownAlias(alias, sorted(models))
    row = models[key] or {}
    if agent not in row:
        raise UnknownAlias(f"{alias}[{agent}]",
                           sorted(k for k in row if k not in ("tier", _lanes().DKD_COLUMN)))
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
        return LEGACY_CODEX_DEFAULTS.get((canonical(key), concrete), concrete)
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
    from dkify.config import read_raw
    try:
        if "_dk" in read_raw(MODELS_REL, project_root):
            return []  # Explicit inheritance/replacement is never materialized by upgrade.
        data = config_load(MODELS_REL, project_root).data
    except ConfigError:
        return []  # a file we cannot parse is a doctor finding, not ours to rewrite
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        return []

    defaults = _default_models()
    # A pre-3.0 key (`impl-mid`) answers for its lane (`mid`): never add a second row
    # for a capability the project already maps. `dkify upgrade` renames it.
    missing = [lane for lane in defaults if lane_key(data["models"], lane) is None]
    if not missing:
        return []

    rendered = [
        "",
        f"# Added by dkify {__version__}: capability bands this project did not have yet.",
        "# Edit freely — these are defaults, not a managed section.",
    ]
    for alias in missing:
        rendered.append(
            yaml.dump({alias: defaults[alias]}, default_flow_style=False,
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
    """`alias`'s tier from `.dk/models.yaml` (either vocabulary), else the lane's shipped
    tier, else None."""
    models = load_models(project_root)
    row = models.get(lane_key(models, alias) or "") or {}
    tier = row.get("tier") if isinstance(row, dict) else None
    return tier or _lanes().LANE_TIERS.get(canonical(alias) or "")


def model_tiers(project_root: Path | None = None) -> dict[str, str]:
    """`alias -> tier` for every `.dk/models.yaml` row that declares one."""
    return {name: row["tier"] for name, row in load_models(project_root).items()
            if isinstance(row, dict) and isinstance(row.get("tier"), str)}


def dkd_roster(project_root: Path) -> tuple[dict[str, dict], list[str]]:
    """dkd's model registry as dkd itself builds it: the `dkd` column of every
    `.dk/models.yaml` lane, then `.dk/distributor.yaml`'s own `models:` for any name no
    lane covers (a pre-3.0 file, or a project's extra alias), then — only when neither
    configures anything — the shipped lanes. `(roster, warnings)`; one merge rule,
    `dkd/lanes.py`'s `merge_rosters`, shared with the vendored dkd."""
    def rows(rel: str) -> dict:
        if not (Path(project_root) / rel).is_file():
            return {}
        try:
            data = config_load(rel, project_root, collect=True).data
        except ConfigError as exc:
            from dkify.config.layered import LayeredConfigError
            if isinstance(exc, LayeredConfigError):
                raise
            return {}  # unreadable: a doctor finding; this roster just lacks its rows
        models = data.get("models") if isinstance(data, dict) else None
        return models if isinstance(models, dict) else {}

    lanes_rows = rows(MODELS_REL) if (Path(project_root) / MODELS_REL).is_file() else None
    dist = rows(".dk/distributor.yaml")
    return _lanes().merge_rosters(lanes_rows, dist if isinstance(dist, dict) else {})


def render_models_yaml() -> str:
    """The seeded `.dk/models.yaml`, with the reasoning a reader needs to edit it."""
    header = """\
# Model lanes — one name per capability, mapped to what each backend calls it (#414).
#
#   fast     high-volume mechanical work (setup, tests, bulk edits)
#   docs     documentation and small prose edits
#   mid      ordinary code
#   premium  design, refactors, high-risk or high-complexity work
#   judge    dkd's independent reviewer (never an implementer)
#
# This ONE file serves both execution paths. `dkify implement` / `swarm` resolve a lane
# through the agent columns (claude, codex, cursor, gemini, qwen, opencode, goose);
# `dkify distributor run` (dkd) builds its registry from the `dkd` column, the provider
# block it calls. A tasks.md row's `[model:<lane>]` is that task's first model on both,
# `[fallback:<lane>]` the one it retries on, and every escalation chain names lanes.
#
# Commands and routing rules name a LANE, never a provider's model id: the same
# capability is a different string in every CLI, and a `[model:...]` marker in a
# tasks.md row has to mean the same thing whichever backend picks the row up. Pre-3.0
# names (`impl-mid`, `sonnet`, …) still resolve to their lane; `dkify upgrade` renames them.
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
    return header + yaml.dump({"models": _default_models()}, default_flow_style=False,
                              sort_keys=False)
