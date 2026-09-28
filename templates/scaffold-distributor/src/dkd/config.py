"""Loader for `.dk/distributor.yaml` + commit-policy + sandbox.

Gates are NOT here. They live in `.dk/gates.yaml` and are loaded by the engine
(`dkify.pipeline.gates.load_gates`) for every runner, dkd included.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .lanes import merge_rosters
from .registry import Registry, RegistryError

__all__ = [
    "DEPRECATED_KEYS",
    "Allocator",
    "AllocatorRule",
    "CommitIdentity",
    "DistributorConfig",
    "Policy",
    "RetryPolicy",
    "Routes",
    "Routing",
    "Sandbox",
]

#: Top-level keys an older distributor.yaml may still carry. Never parsed; always reported
#: as a `load_warnings` entry, so a project is told its block does nothing instead of
#: believing it gates anything.
DEPRECATED_KEYS: dict[str, str] = {
    "gates": (
        ".dk/distributor.yaml `gates:` is deprecated and ignored — dkd runs the gates in "
        ".dk/gates.yaml. Move any gate you still need there, then delete the block."
    ),
}


@dataclass(frozen=True)
class CommitIdentity:
    author: str
    trailer_lines: tuple[str, ...]


#: Kinds `dkd.retry.classify_error` can return; the only values `policy.retry.on` should
#: name. An unknown kind is silently never retried (classify_error can't produce it), so
#: the loader warns rather than failing the whole config over a typo.
RETRY_KINDS: tuple[str, ...] = ("rate_limit", "network", "empty_response")
#: Values `policy.retry.backoff` supports. Anything else behaves like "exponential" (see
#: `dkd.retry.delay_for`), so an unrecognized value is a warning, not a load failure.
RETRY_BACKOFFS: tuple[str, ...] = ("exponential", "constant")
#: `policy.retry.max_attempts` is clamped to this range: 0 would never call the provider,
#: and an unbounded value can turn one transient blip into a multi-minute stall.
RETRY_MAX_ATTEMPTS_RANGE = (1, 10)


@dataclass(frozen=True)
class RetryPolicy:
    on: tuple[str, ...]
    max_attempts: int
    backoff: str


@dataclass(frozen=True)
class Policy:
    max_parallel: int
    per_task_timeout_s: int
    auto_commit: bool
    commit_identity: CommitIdentity
    budget_usd_per_run: float | None = None
    retry: RetryPolicy | None = None
    # 003: halt the loop after N consecutive identical (tool, error_signature) pairs.
    # Default 3; minimum 1 (which fires on first error — debug only).
    stuck_loop_streak_threshold: int = 3


@dataclass(frozen=True)
class Routes:
    default: str
    by_task_kind: dict[str, str] = field(default_factory=dict)
    planner: str | None = None


@dataclass(frozen=True)
class Sandbox:
    denylist_patterns: tuple[str, ...] = ()


# --- 002-allocator additions ---


@dataclass(frozen=True)
class AllocatorRule:
    """One row of the planning-time classifier rule table."""

    alias: str
    when_kind: str | None = None
    when_complexity: str | None = None
    when_risk: str | None = None
    when_description_contains: tuple[str, ...] = ()
    when_path_contains: tuple[str, ...] = ()
    #: The lane a row this rule matches falls back to (`[fallback:]`, #414). None: one rung
    #: above the rule's lane on the kind's chain.
    fallback: str | None = None


@dataclass(frozen=True)
class Allocator:
    rules: tuple[AllocatorRule, ...] = ()
    min_description_chars: int = 8
    fallback_chars: int = 20


@dataclass(frozen=True)
class Routing:
    mode: str = "static"  # static | leaderboard | hybrid
    pass_rate_floor: float = 0.80
    cold_start_min_runs: int = 5
    cost_preference: str = "cheapest"  # cheapest | fastest | balanced


@dataclass(frozen=True)
class DistributorConfig:
    registry: Registry
    routes: Routes
    policy: Policy
    sandbox: Sandbox
    allocator: Allocator = Allocator()
    routing: Routing = Routing()
    escalation_chain: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: `alias -> tier` from the `.dk/models.yaml` rows (#414): escalation ranks by the
    #: project's own tiers, with the shipped lane tiers as the fallback — as the engine does.
    lane_tiers: dict[str, str] = field(default_factory=dict)
    #: Things the loader accepted but the operator should change. Printed to stderr by
    #: every `dkd` command; never fatal, so an upgraded project keeps running.
    load_warnings: tuple[str, ...] = ()

    @classmethod
    def load(cls, path: Path | str = ".dk/distributor.yaml") -> DistributorConfig:
        """`.dk/distributor.yaml`, with the model lanes of its sibling `.dk/models.yaml`
        (#414: the one file both execution paths read; its `dkd` column is this registry)."""
        path = Path(path)
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise RegistryError(f"{path}: top level must be a mapping")
        return cls.from_dict(raw, lanes=load_lanes(path.parent / "models.yaml"))

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, lanes: dict[str, Any] | None = None,
                  ) -> DistributorConfig:
        roster, roster_warnings = merge_rosters(lanes, raw.get("models"))
        registry = Registry.from_dict({**raw, "models": roster})

        routes_raw = raw.get("routes") or {}
        if "default" not in routes_raw:
            raise RegistryError("routes.default is required")
        default_alias = str(routes_raw["default"])
        registry.get(default_alias)  # validate exists
        # `raw.get(key)`, not `key in raw`: an explicit empty block (`gates: []`) was already
        # a no-op under the old parser, and warning about it would be noise, not signal.
        warnings: list[str] = [msg for key, msg in DEPRECATED_KEYS.items() if raw.get(key)]
        warnings.extend(roster_warnings)
        # Every reference is normalised to the roster's own key (#414): a route written
        # `sonnet` and a marker written `mid` must be the same rung, or escalation cannot
        # find one on the chain the other names.
        routes = Routes(
            default=registry.get(default_alias).alias,
            by_task_kind={str(k): registry.get(str(v)).alias
                          for k, v in (routes_raw.get("by_task_kind") or {}).items()},
            planner=registry.get(str(routes_raw["planner"])).alias
            if routes_raw.get("planner") else None,
        )
        if "by_phase_label" in routes_raw:
            # Unreachable since kinds became total: every task has one of six kinds and
            # each is a by_task_kind key, so the phase table was never consulted.
            warnings.append(
                "routes.by_phase_label is no longer supported and is ignored; routing uses "
                "the task kind. Delete it from .dk/distributor.yaml, and pin a row with "
                "[kind:<kind>] or [model:<alias>] instead."
            )

        policy_raw = raw.get("policy") or {}
        for k in ("max_parallel", "per_task_timeout_s", "auto_commit", "commit_identity"):
            if k not in policy_raw:
                raise RegistryError(f"policy.{k} is required")
        ci_raw = policy_raw["commit_identity"]
        commit_identity = CommitIdentity(
            author=str(ci_raw["author"]),
            trailer_lines=tuple(str(line) for line in ci_raw["trailer_lines"]),
        )
        retry = None
        if "retry" in policy_raw:
            r = policy_raw["retry"]
            # YAML 1.1, which PyYAML follows, reads the bare key `on:` as the boolean
            # True, so `r.get("on")` was always None and every retry kind was silently
            # dropped. Accept both spellings.
            on_raw = r.get("on", r.get(True))
            on_kinds = tuple(str(kind) for kind in on_raw or ())
            unknown_kinds = [k for k in on_kinds if k not in RETRY_KINDS]
            if unknown_kinds:
                warnings.append(
                    f"policy.retry.on names unknown kind(s) {unknown_kinds}; "
                    f"classify_error only ever returns one of {list(RETRY_KINDS)}, so these "
                    "are never retried. Remove them or fix the spelling."
                )
            backoff = str(r.get("backoff", "exponential"))
            if backoff not in RETRY_BACKOFFS:
                warnings.append(
                    f"policy.retry.backoff={backoff!r} is not one of {list(RETRY_BACKOFFS)}; "
                    "treated as exponential."
                )
            lo, hi = RETRY_MAX_ATTEMPTS_RANGE
            max_attempts_raw = int(r.get("max_attempts", 3))
            max_attempts = min(hi, max(lo, max_attempts_raw))
            if max_attempts != max_attempts_raw:
                warnings.append(
                    f"policy.retry.max_attempts={max_attempts_raw} is outside the supported "
                    f"{lo}..{hi} range; clamped to {max_attempts}."
                )
            retry = RetryPolicy(on=on_kinds, max_attempts=max_attempts, backoff=backoff)
        policy = Policy(
            max_parallel=int(policy_raw["max_parallel"]),
            per_task_timeout_s=int(policy_raw["per_task_timeout_s"]),
            auto_commit=bool(policy_raw["auto_commit"]),
            commit_identity=commit_identity,
            budget_usd_per_run=(
                float(policy_raw["budget_usd_per_run"])
                if "budget_usd_per_run" in policy_raw
                else None
            ),
            retry=retry,
            stuck_loop_streak_threshold=max(
                1, int(policy_raw.get("stuck_loop_streak_threshold", 3))
            ),
        )

        sandbox_raw = raw.get("sandbox") or {}
        sandbox = Sandbox(
            denylist_patterns=tuple(str(p) for p in sandbox_raw.get("denylist_patterns") or ())
        )

        # --- 002-allocator: allocator + routing + escalation_chain ---
        allocator_raw = raw.get("allocator") or {}
        rules: list[AllocatorRule] = []
        for rule_raw in allocator_raw.get("rules") or []:
            if "alias" not in rule_raw:
                raise RegistryError("allocator.rules[]: missing alias")
            target_alias = registry.get(str(rule_raw["alias"])).alias  # validate + normalise
            fallback_raw = rule_raw.get("fallback")
            rule_fallback = (registry.get(str(fallback_raw)).alias
                             if fallback_raw is not None else None)
            when = rule_raw.get("when") or {}
            rules.append(
                AllocatorRule(
                    alias=target_alias,
                    when_kind=when.get("kind"),
                    when_complexity=when.get("complexity"),
                    when_risk=when.get("risk"),
                    when_description_contains=tuple(when.get("description_contains") or ()),
                    when_path_contains=tuple(when.get("path_contains") or ()),
                    fallback=rule_fallback,
                )
            )
        allocator = Allocator(
            rules=tuple(rules),
            min_description_chars=int(allocator_raw.get("min_description_chars", 8)),
            fallback_chars=int(allocator_raw.get("fallback_chars", 20)),
        )

        routing_raw = raw.get("routing") or {}
        mode = str(routing_raw.get("mode", "static"))
        if mode not in {"static", "leaderboard", "hybrid"}:
            raise RegistryError(
                f"routing.mode must be one of static|leaderboard|hybrid, got {mode!r}"
            )
        routing = Routing(
            mode=mode,
            pass_rate_floor=float(routing_raw.get("pass_rate_floor", 0.80)),
            cold_start_min_runs=int(routing_raw.get("cold_start_min_runs", 5)),
            cost_preference=str(routing_raw.get("cost_preference", "cheapest")),
        )

        chains_raw = raw.get("escalation_chain") or {}
        escalation_chain: dict[str, tuple[str, ...]] = {}
        for kind, alias_list in chains_raw.items():
            kind_s = str(kind)
            chain_aliases = tuple(registry.get(str(a)).alias for a in alias_list or ())
            seen_aliases: set[str] = set()
            warned_dupes: set[str] = set()
            for a in chain_aliases:
                model = registry.get(a)  # validate alias exists
                # Implementer-only validation per FR-013, D010
                if any(t in {"review", "judge"} for t in model.tags):
                    raise RegistryError(
                        f"escalation_chain.{kind_s}: alias {a!r} carries review/judge tag; "
                        "implementer chains MUST NOT contain reviewer-eligible aliases. "
                        "(Reviewer escalation is reserved for v2 reviewer_chain.)"
                    )
                # A repeated alias re-enters the retry queue after itself, which looks
                # like escalation stepping down. Warn once per duplicated alias.
                if a in seen_aliases and a not in warned_dupes:
                    warnings.append(
                        f"escalation_chain.{kind_s} lists {a!r} more than once; a "
                        "repeated alias can make escalation appear to step down. Remove "
                        "the duplicate."
                    )
                    warned_dupes.add(a)
                seen_aliases.add(a)
            escalation_chain[kind_s] = chain_aliases

        for kind, alias in routes.by_task_kind.items():
            chain = escalation_chain.get(kind)
            if chain and alias not in chain:
                warnings.append(
                    f"routes.by_task_kind[{kind!r}] = {alias} is not in "
                    f"escalation_chain.{kind} {list(chain)}; a {kind} task that fails on "
                    f"{alias} will not escalate. Put {alias} on the chain."
                )

        lane_tiers = {str(name): row["tier"] for name, row in (lanes or {}).items()
                      if isinstance(row, dict) and isinstance(row.get("tier"), str)}
        return cls(
            lane_tiers=lane_tiers,
            registry=registry,
            routes=routes,
            policy=policy,
            sandbox=sandbox,
            allocator=allocator,
            routing=routing,
            escalation_chain=escalation_chain,
            load_warnings=tuple(warnings),
        )


def load_lanes(path: Path) -> dict[str, Any] | None:
    """The `models:` rows of a `.dk/models.yaml`, or None when there is no readable one.
    An unreadable file is not fatal here: the registry then comes from distributor.yaml
    alone, as it did before 3.0, and `dkify doctor` reports the file."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if isinstance(raw, dict) and "_dk" in raw:
        from .layered_io import read
        raw = read("models", path)
    rows = raw.get("models") if isinstance(raw, dict) else None
    return rows if isinstance(rows, dict) else None
