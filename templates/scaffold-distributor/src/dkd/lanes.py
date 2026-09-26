"""The model LANE vocabulary both execution paths share (#414). Standard library ONLY.

ONE VOCABULARY. A lane names a capability, never a vendor's model id:

    fast     high-volume mechanical work (setup, tests, bulk edits)
    docs     documentation and small prose edits
    mid      ordinary code
    premium  design, refactors, anything high-risk or high-complexity
    judge    the independent reviewer (dkd's reviewer route; never an implementer)

Before 3.0 there were two vocabularies for the same four capabilities: `.dk/models.yaml`
named them `bulk-mechanical`/`docs-cheap`/`impl-mid`/`impl-premium` for the agent CLIs,
and `.dk/distributor.yaml` named them `flash`/`docs`/`sonnet`/`opus` for dkd.
`/dk-allocate` wrote the second into tasks.md, the engine could resolve only the first,
and a row's `[model:sonnet]` reached the engine as nothing at all.

WHERE A LANE IS MAPPED. `.dk/models.yaml` is the one file: each lane row carries the
concrete id for every backend that can run it — `claude`, `codex`, `cursor`, `gemini`,
`qwen`, `opencode`, `goose` (provider + model) and `dkd` (the provider block dkd's
registry needs). The engine resolves a lane through the agent columns; dkd builds its
registry from the `dkd` column. `DEFAULT_LANES` below is the shipped table `dkify init`
renders into that file — the one definition of the defaults.

WHY THIS FILE LIVES IN dkd. The vendored distributor must run without dkify installed
(`.dk/distributor/` is a standalone package), so the vocabulary cannot live only inside
dkify. dkify loads THIS file from the templates tree it ships
(`dkify.pipeline.retry_policy.packaged_dkd_module("lanes")`), exactly as it loads
`dkd/retry_policy.py` (#405). Nothing here imports outside the standard library, does I/O
or reads config: callers pass values in.

LEGACY NAMES. Every pre-3.0 alias maps to the lane of the same capability tier
(`LEGACY_ALIASES`). Readers accept both spellings — a tasks.md written before 3.0 keeps
its `[model:sonnet]` markers, and nothing rewrites a user's tasks.md — and
`dkify upgrade` renames the config files.
"""

from __future__ import annotations

from collections.abc import Iterable

#: The implementer lanes, cheapest first, then the reviewer role.
IMPLEMENTER_LANES: tuple[str, ...] = ("fast", "docs", "mid", "premium")
REVIEWER_LANE = "judge"
LANES: tuple[str, ...] = (*IMPLEMENTER_LANES, REVIEWER_LANE)

#: Each lane's capability tier (`bulk < cheap < mid < premium`), the band efficiency
#: budgets and "never down" compare. `fast` and `docs` are both below `mid`, and `fast` is
#: below `docs` only because the tier order says so: a fallback never moves between them
#: sideways-down, and no shipped chain steps from one to the other.
TIER_ORDER: tuple[str, ...] = ("bulk", "cheap", "mid", "premium")
LANE_TIERS: dict[str, str] = {
    "fast": "bulk",
    "docs": "cheap",
    "mid": "mid",
    "premium": "premium",
    "judge": "premium",
}

#: Pre-3.0 alias -> lane, by capability tier (the model ids behind each, as shipped):
#:
#:   flash            deepseek-v4.1-flash (dkd)                       -> fast
#:   bulk-mechanical  claude haiku / deepseek-v4-flash (goose)        -> fast
#:   docs             gemini-3.5-flash-lite (dkd)                     -> docs
#:   docs-cheap       claude haiku / gemini-3.5-flash-lite (goose)    -> docs
#:   sonnet           claude-sonnet-5 (dkd)                           -> mid
#:   impl-mid         claude sonnet / deepseek-v4.1-flash (goose)     -> mid
#:   opus             claude-opus-5.5 (dkd)                           -> premium
#:   impl-premium     claude opus / deepseek-v4-pro (goose)           -> premium
#:   judge            gpt-6-sol (dkd reviewer)                        -> judge
LEGACY_ALIASES: dict[str, str] = {
    "flash": "fast",
    "bulk-mechanical": "fast",
    "docs": "docs",
    "docs-cheap": "docs",
    "sonnet": "mid",
    "impl-mid": "mid",
    "opus": "premium",
    "impl-premium": "premium",
    "judge": "judge",
}

#: dkd aliases earlier releases shipped in `.dk/distributor.yaml` that are NOT the names of a
#: capability band (so not renamed): what each is closest to, for a message. A tasks.md
#: allocated under 2.x may carry them. dkd honours one while its registry still defines it;
#: the engine never could, and ignores it with a warning naming the lane to use instead.
RETIRED_DKD_ALIASES: dict[str, str] = {
    "deepseek-flash": "fast",
    "claude-haiku-cheap": "fast",
    "qwen-coder-or": "fast",
    "qwen-3.5-122b": "fast",
    "gemini-flash-lite": "docs",
    "gemini-flash-impl": "mid",
    "grok-fast-impl": "mid",
    "glm-5.1": "mid",
    "claude-sonnet-impl": "mid",
    "qwen-coder-480b": "mid",
    "deepseek-pro": "premium",
    "plan-premium": "premium",
    "claude-opus-reviewer": "judge",
    "gemini-pro-reviewer": "judge",
    "glm-5.1-reviewer": "judge",
    "gpt-codex-reviewer": "judge",
}

#: The shipped per-backend mapping. `dkify init` renders it into `.dk/models.yaml`; dkd
#: falls back to its `dkd` column only when a project configures no model anywhere.
#: OpenRouter ids are fixed (never a floating `~…-latest`): `.dk/prices.yaml` prices each
#: lane, and a floating id would change the model and the rate behind a row unnoticed.
DEFAULT_LANES: dict[str, dict] = {
    "fast": {
        "tier": "bulk",
        "claude": "haiku",
        "codex": "gpt-5.6-luna",
        "cursor": "grok-build-0.1",
        "gemini": "gemini-2.5-flash-lite",
        "qwen": "qwen3-coder-flash",
        "opencode": "anthropic/claude-haiku-4-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4-flash-0731"},
        "dkd": {
            "provider": "openrouter",
            "id": "deepseek/deepseek-v4.1-flash",
            "thinking": True,
            "ctx": 1048576,
            "tags": ["code", "fast", "cheap", "long", "family:deepseek"],
        },
    },
    "docs": {
        "tier": "cheap",
        "claude": "haiku",
        "codex": "gpt-5.6-luna",
        "cursor": "grok-build-0.1",
        "gemini": "gemini-2.5-flash-lite",
        "qwen": "qwen3-coder-flash",
        "opencode": "anthropic/claude-haiku-4-5",
        "goose": {"provider": "openrouter", "model": "google/gemini-3.5-flash-lite"},
        "dkd": {
            "provider": "openrouter",
            "id": "google/gemini-3.5-flash-lite",
            "thinking": True,
            "ctx": 1048576,
            "tags": ["docs", "cheap", "long", "family:google"],
        },
    },
    "mid": {
        "tier": "mid",
        "claude": "sonnet",
        "codex": "gpt-5.6-terra",
        "cursor": "grok-4.3",
        "gemini": "gemini-2.5-flash",
        "qwen": "qwen3-coder-plus",
        "opencode": "anthropic/claude-sonnet-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4.1-flash"},
        "dkd": {
            "provider": "openrouter",
            "id": "anthropic/claude-sonnet-5",
            "thinking": True,
            "ctx": 1000000,
            "tags": ["reasoning", "code", "long", "family:anthropic"],
        },
    },
    "premium": {
        "tier": "premium",
        "claude": "opus",
        "codex": "gpt-6-astra",
        "cursor": "grok-4.6",
        "gemini": "gemini-2.5-pro",
        "qwen": "qwen3-coder-plus",
        "opencode": "anthropic/claude-opus-5-5",
        "goose": {"provider": "openrouter", "model": "deepseek/deepseek-v4-pro-0813"},
        "dkd": {
            "provider": "openrouter",
            "id": "anthropic/claude-opus-5.5",
            "thinking": True,
            "ctx": 1000000,
            "tags": ["reasoning", "code", "long", "family:anthropic"],
        },
    },
    # The reviewer. Its family is shared by NO implementer lane above, which is what lets
    # [FAMLY] pass for every task without --allow-self-review. dkd only: the engine's
    # reviewer is another agent (`--reviewer`), not a lane.
    "judge": {
        "tier": "premium",
        "dkd": {
            "provider": "openrouter",
            "id": "openai/gpt-6-sol",
            "thinking": True,
            "ctx": 1050000,
            "tags": ["review", "judge", "reasoning", "long", "family:openai"],
        },
    },
}

#: The shipped escalation chains, per implementer kind, cheap to premium. Both
#: `execution.escalation_chain` (engine, `.dk/config.yaml`) and `escalation_chain` (dkd,
#: `.dk/distributor.yaml`) are written from this.
DEFAULT_CHAINS: dict[str, list[str]] = {
    "setup": ["fast", "mid"],
    "test": ["fast", "mid"],
    "code": ["mid", "premium"],
    "docs": ["docs", "mid"],
    "refactor": ["premium"],
}

#: The column in a `.dk/models.yaml` lane row that holds dkd's provider block.
DKD_COLUMN = "dkd"


def canonical(name: str | None) -> str | None:
    """The lane `name` means: a lane unchanged, a pre-3.0 alias as its lane, anything else
    (a project's own alias) unchanged. `None` stays `None`."""
    if name is None:
        return None
    name = str(name).strip()
    return LEGACY_ALIASES.get(name, name)


def is_lane(name: str | None) -> bool:
    return name in LANES


def is_legacy(name: str | None) -> bool:
    """A pre-3.0 alias whose spelling differs from its lane (`docs`/`judge` are not)."""
    return name in LEGACY_ALIASES and LEGACY_ALIASES[name] != name


def legacy_names(lane: str) -> tuple[str, ...]:
    """The pre-3.0 aliases that mean `lane`, excluding `lane` itself."""
    return tuple(old for old, new in LEGACY_ALIASES.items() if new == lane and old != lane)


def tier_rank(tier: str | None) -> int | None:
    return TIER_ORDER.index(tier) if tier in TIER_ORDER else None


def rank(name: str | None, tiers: dict[str, str] | None = None) -> int | None:
    """`name`'s capability rank (higher is more capable), or None when unknown.

    `tiers` is a project's own `alias -> tier` map (`.dk/models.yaml`); it wins, so a
    project that retiers a lane is compared by what it said. A lane or legacy alias the
    map does not mention falls back to the shipped `LANE_TIERS`."""
    if name is None:
        return None
    if tiers:
        for key in (name, canonical(name)):
            if key in tiers:
                return tier_rank(tiers[key])
    return tier_rank(LANE_TIERS.get(canonical(name) or ""))


def lookup(mapping: dict, name: str | None):
    """`mapping`'s key for `name`, trying the name as written, its lane, then any legacy
    alias of that lane. `None` when none is present. Lets a file written with either
    vocabulary answer a question asked in either one."""
    if name is None or not isinstance(mapping, dict):
        return None
    if name in mapping:
        return name
    lane = canonical(name)
    if lane in mapping:
        return lane
    for old in legacy_names(lane or ""):
        if old in mapping:
            return old
    return None


def next_lane_above(name: str, tiers: dict[str, str] | None = None,
                    candidates: Iterable[str] = IMPLEMENTER_LANES) -> str | None:
    """The least capable implementer lane strictly above `name` (one rung), or None."""
    own = rank(name, tiers)
    if own is None:
        return None
    above = [(rank(c, tiers), i, c) for i, c in enumerate(candidates)]
    above = [item for item in above if item[0] is not None and item[0] > own]
    return min(above)[2] if above else None


def fallback_for(first: str | None, chain: Iterable[str] | None,
                 tiers: dict[str, str] | None = None) -> str | None:
    """The lane a row falls back to when its first lane fails: ONE rung up, never down.

    The first entry of the kind's chain strictly above `first`; with none (off the chain,
    or at its top), the next implementer lane above `first`; None at the top. A `first`
    of unknown rank has no known rung above it: None."""
    if first is None:
        return None
    own = rank(first, tiers)
    if own is None:
        return None
    for alias in chain or ():
        r = rank(alias, tiers)
        if r is not None and r > own and canonical(alias) != canonical(first):
            return canonical(alias)
    return next_lane_above(first, tiers)


def merge_rosters(lane_rows: dict | None, distributor_models: dict | None,
                  ) -> tuple[dict[str, dict], list[str]]:
    """dkd's registry roster: `(alias -> provider block, warnings)`.

    1. The `dkd` column of every `.dk/models.yaml` row (`lane_rows`): the one file.
    2. `.dk/distributor.yaml`'s own `models:` (`distributor_models`), for any name no lane
       row already answers for — a pre-3.0 file (`sonnet`, …), or a project's extra alias
       (an opt-in provider). A name that DOES collide (the same key, or a pre-3.0 alias of
       a lane the models file maps) is superseded by the models file, with a warning:
       two definitions of one lane is the split this vocabulary exists to end.
    3. Any shipped lane still missing — when there is a models file (`lane_rows` is not
       None), or when neither configures anything — gets its shipped `DEFAULT_LANES` dkd
       column. A models file kept through an upgrade (edited, or written by a release
       whose render is not recognised) has rows with no dkd column; without this, dkd
       cannot resolve `mid`, and every allocated row fails with `unknown alias`.
    """
    roster: dict[str, dict] = {}
    warnings: list[str] = []
    for name, row in (lane_rows or {}).items():
        if isinstance(row, dict) and isinstance(row.get(DKD_COLUMN), dict):
            roster[str(name)] = dict(row[DKD_COLUMN])
    from_lanes = set(roster)
    for name, body in (distributor_models or {}).items():
        name = str(name)
        owner = lookup({k: None for k in from_lanes}, name)
        if owner is not None:
            if body != roster.get(owner):
                warnings.append(
                    f".dk/distributor.yaml models.{name} is superseded by the `{owner}` lane's "
                    f"`dkd` column in .dk/models.yaml; `dkify upgrade` moves it there. Delete "
                    f"one of the two.")
            continue
        roster[name] = body
    if lane_rows is not None or not roster:
        for lane, row in DEFAULT_LANES.items():
            if DKD_COLUMN in row and lookup(roster, lane) is None:
                roster[lane] = dict(row[DKD_COLUMN])
    return roster, warnings
