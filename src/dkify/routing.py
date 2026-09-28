"""Task/phase routing, shared by previews and execution. [NOLOG]

Policy is opt-in and defaults to shadow. Evidence contains hashes, never source text.
Prices and quality are observations: missing values must never become free or perfect.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from dataclasses import asdict, dataclass, field, replace
from collections import OrderedDict
from pathlib import Path

import yaml

SCHEMA = "dk.routing.v1"
_EVIDENCE_CACHE: OrderedDict[str, Evidence] = OrderedDict()


def _canonical(command: str) -> str:
    """`command` in the canonical dashed form, or unchanged if it is not a dk command.

    Deliberately non-raising. This is a classification heuristic, not a validator — an
    unrecognised string should simply fail to match the sets below, exactly as it did
    before. It resolves through the command registry (spec 015 FR-009): a core or other
    `dk` spelling is dashed, and an app or unknown ID is kept as written, so it falls
    through to the default route and is never rewritten to `dk-<id>`. The core catalog is
    enough: no pack or harness may claim the `dk` namespace.

    Note this does NOT canonicalize the digest on line ~136, which still hashes the
    command as given. That digest keys the evidence cache and is recorded on decisions, so
    changing it would give the same work a different evidence id than its own history.
    Worth doing under 009's config work, not as part of a spelling fix.
    """
    from dkify.command_names import recorded_command_id
    from dkify.command_registry import reader_registry

    return recorded_command_id(command, reader_registry())


class RoutingError(ValueError):
    pass


@dataclass(frozen=True)
class Evidence:
    command: str
    kind: str
    complexity: str
    risk: str
    context_tokens: int
    output_tokens: int
    required_tools: tuple[str, ...]
    fingerprint: str
    explicit_alias: str | None = None
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class Candidate:
    alias: str
    agent: str
    model: str
    provider: str = ""
    billing: str = "unknown"
    tier: str = "mid"
    context_window: int | None = None
    tools: tuple[str, ...] = ("shell", "files")
    available: bool = True
    input_per_million: float | None = None
    output_per_million: float | None = None
    pass_rate: float | None = None
    samples: int = 0
    mean_cost_usd: float | None = None
    retry_cost_usd: float | None = None
    review_cost_usd: float | None = None
    quota_remaining: float | None = None
    reasoning: str | None = None
    family: str | None = None

    def __post_init__(self):
        if any(not isinstance(v, str) or not v.strip() for v in (self.alias, self.agent, self.model)):
            raise RoutingError("candidate needs nonempty alias, agent and concrete model")
        if type(self.available) is not bool or self.tier not in {"bulk", "cheap", "mid", "premium"}:
            raise RoutingError("candidate availability/tier is invalid")
        if not isinstance(self.tools, (tuple, list)) or any(not isinstance(t, str) or not t for t in self.tools):
            raise RoutingError("candidate tools must be a sequence of names")
        for key in ("context_window", "input_per_million", "output_per_million", "pass_rate", "samples", "mean_cost_usd", "retry_cost_usd", "review_cost_usd", "quota_remaining"):
            _number(getattr(self, key), key, integer=key in {"samples", "context_window"})
        if self.pass_rate is not None and self.pass_rate > 1:
            raise RoutingError("pass_rate must be between zero and one")
        if self.samples is None:
            raise RoutingError("samples must be an integer")
        if self.family is not None and (not isinstance(self.family, str) or not self.family.strip()):
            raise RoutingError("candidate family must be an explicit nonempty name")
        if self.reasoning is not None:
            raise RoutingError("routing does not yet enforce model-specific reasoning settings")


@dataclass(frozen=True)
class Decision:
    schema: str
    evidence: Evidence
    mode: str
    selected: Candidate
    recommended: Candidate
    expected_cost_usd: float | None
    reason: str
    rejected: dict[str, str] = field(default_factory=dict)
    budget_enforcement: str = "advisory"

    def to_dict(self) -> dict:
        return asdict(self)


_MARKER_RE = re.compile(r"\[model:[^\]]+\]")


def with_marker(row: str, alias: str) -> str:
    """`row` with its `[model:]` marker naming `alias` — replaced, or added when it has
    none. The text twin of dkd's `_replace_marker` (`dkd/escalation.py`): an escalated
    retry is routed as if the row named its new rung. Never written back to tasks.md."""
    if _MARKER_RE.search(row):
        return _MARKER_RE.sub(f"[model:{alias}]", row)
    return f"{row} [model:{alias}]"


def evaluate(root: Path, command: str, body: str, arguments: str, *, output_tokens: int = 4096, policy_fingerprint: str = "",
             row_marker: str | None = None) -> Evidence:
    """Conservative deterministic assessment; no provider call, cache write or shell.

    `row_marker` routes the task's row as if its `[model:]` marker named that alias (an
    escalated retry, #407); tasks.md is read, never written."""
    if not _number(output_tokens, "output_tokens", integer=True):
        raise RoutingError("output_tokens must be positive")
    root = root.resolve()
    parts = arguments.split()
    text = body + "\n" + arguments
    paths: set[str] = set()
    if parts and re.fullmatch(r"[A-Za-z0-9_.-]+", parts[0]):
        feature = root / ".dk/specs" / parts[0]
        if feature.is_dir():
            for name in ("spec.md", "plan.md", "tasks.md"):
                path = feature / name
                if path.is_file() and path.resolve().is_relative_to(root):
                    content = path.read_text()
                    text += "\n" + content
                    paths.add(str(path.relative_to(root)))
                    if name == "tasks.md" and len(parts) > 1:
                        row = next((line for line in content.splitlines()
                                    if re.match(r"^- \[[ xX]\]\s+" + re.escape(parts[1]) + r"\b", line)), "")
                        if row and row_marker:
                            row = with_marker(row, row_marker)
                        arguments += "\n" + row
    for match in re.findall(r"`([^`\n]+)`", arguments):
        path = (root / match).resolve()
        if path.is_relative_to(root) and path.is_file():
            paths.add(str(path.relative_to(root)))
    for rel in sorted(paths):
        if not rel.startswith(".dk/specs/"):
            text += "\n" + (root / rel).read_text(errors="replace")
    for rel in (".dk/memory/principles.md", ".dk/memory/tags.md"):
        p = root / rel
        if p.is_file() and p.resolve().is_relative_to(root):
            text += "\n" + p.read_text()
    pin = re.search(r"\[model:([^\]]+)\]", arguments)
    if pin:
        from dkify.agents.models import canonical as _lane
    explicit = _lane(pin.group(1)) if pin else None
    signal = (arguments + " " + " ".join(paths)).lower()
    high_risk = bool(re.search(r"auth|credential|migration|rollback|payment|tenant|security|encrypt", signal))
    # `command` arrives in either spelling. Catalog commands are dashed (`dk-plan`); the
    # v1 wire is dotted (`dk.plan`); and `dk.review` is an internal pseudo-command that is
    # dotted EVERYWHERE and must stay that way, because `pipeline/reviewer.py:232`
    # compares it against persisted ledger rows. Normalize once, here, so every comparison
    # below is written in the canonical dashed form and is right for both spellings.
    #
    # Both lines below were wrong before this:
    #
    #   * the membership test mixed three dashed ids with the dotted `dk.review`, and
    #     worked only because that one id happens to be dotted everywhere. Normalizing
    #     command ids anywhere upstream — which is what 010's A-INV proposes for the
    #     executor — would have silently classified every review as not-complex.
    #   * `removeprefix("dk.")` strips only the DOTTED prefix, so after the 2.5.1 rename
    #     every dashed command produced `kind="dk-plan"` rather than `"plan"`. Only
    #     `dk.review` still came out right, for the same accidental reason.
    canonical = _canonical(command)
    complex_work = high_risk or canonical in {"dk-plan", "dk-analyze", "dk-specify", "dk-review"} or len(paths) > 5
    kind = "docs" if "[docs]" in arguments else ("code" if canonical == "dk-implement" else canonical.removeprefix("dk-"))
    digest = hashlib.sha256(json.dumps([command, text, arguments, output_tokens, policy_fingerprint], ensure_ascii=False).encode()).hexdigest()
    if digest in _EVIDENCE_CACHE:
        _EVIDENCE_CACHE.move_to_end(digest)
        return _EVIDENCE_CACHE[digest]
    # UTF-8 bytes is a deliberately conservative upper estimate for input tokenizers.
    result = Evidence(command, kind, "high" if complex_work else "low" if kind == "docs" else "medium",
                    "high" if high_risk else "normal", len(text.encode()) + 1024, output_tokens,
                    ("shell", "files"), digest, explicit, tuple(sorted(paths)))
    _EVIDENCE_CACHE[digest] = result
    if len(_EVIDENCE_CACHE) > 256:
        _EVIDENCE_CACHE.popitem(last=False)
    return result


def expected_cost(candidate: Candidate, evidence: Evidence) -> float | None:
    if candidate.pass_rate == 0:
        return None
    if candidate.mean_cost_usd is not None and candidate.pass_rate:
        worker = candidate.mean_cost_usd / candidate.pass_rate
    elif candidate.input_per_million is not None and candidate.output_per_million is not None:
        worker = (evidence.context_tokens * candidate.input_per_million
                  + evidence.output_tokens * candidate.output_per_million) / 1_000_000
        if candidate.retry_cost_usd is None:
            return None
        worker += candidate.retry_cost_usd
    else:
        return None
    if candidate.review_cost_usd is None:
        return None
    total = worker + candidate.review_cost_usd
    return total if math.isfinite(total) else None


def select(evidence: Evidence, candidates: list[Candidate], incumbent: Candidate, *,
           mode: str = "shadow", pass_rate_floor: float = .9, min_samples: int = 20,
           budget_usd: float | None = None, promotion: dict | None = None,
           reviewer: Candidate | None = None) -> Decision:
    if mode not in {"shadow", "active"}:
        raise RoutingError("routing mode must be shadow or active")
    _number(pass_rate_floor, "pass_rate_floor")
    _number(min_samples, "min_samples", integer=True)
    _number(budget_usd, "budget_usd")
    if pass_rate_floor is None or min_samples is None or not 0 < pass_rate_floor <= 1 or min_samples < 1:
        raise RoutingError("routing needs a positive quality floor and sample count")
    if not candidates or incumbent not in candidates:
        raise RoutingError("incumbent must be a configured candidate")
    if len({(c.agent, c.alias) for c in candidates}) != len(candidates):
        raise RoutingError("duplicate routing candidate")
    for key in ("context_tokens", "output_tokens"):
        if not _number(getattr(evidence, key), key, integer=True):
            raise RoutingError("context and output tokens must be positive")
    rejected, eligible = {}, []
    rank = {"cheap": 0, "mid": 1, "premium": 2}
    minimum = 2 if evidence.complexity == "high" else 0 if evidence.kind == "docs" else 1
    for c in candidates:
        key = f"{c.agent}:{c.alias}"
        reason = ""
        if not c.available or c.quota_remaining == 0:
            reason = "unavailable or quota exhausted"
        elif reviewer is not None and c.agent != reviewer.agent and (not c.family or not reviewer.family):
            reason = "cross-executor reviewer family is unknown"
        elif reviewer is not None and (c.model == reviewer.model or (c.family and c.family == reviewer.family)):
            reason = "worker and reviewer must use distinct concrete models"
        elif not set(evidence.required_tools) <= set(c.tools):
            reason = "required tools unavailable"
        elif c.context_window is None or c.context_window < evidence.context_tokens + evidence.output_tokens:
            reason = "context capacity unknown or insufficient"
        elif rank.get(c.tier, -1) < minimum:
            reason = "below required capability tier"
        elif c != incumbent and (c.samples < min_samples or c.pass_rate is None or c.pass_rate < pass_rate_floor):
            reason = "insufficient verified quality evidence"
        cost = expected_cost(c, evidence)
        if not reason and budget_usd is not None and (cost is None or cost > budget_usd):
            reason = "cost unknown or exceeds budget"
        if reason:
            rejected[key] = reason
        else:
            eligible.append(c)
    if evidence.explicit_alias:
        pinned = next((c for c in candidates if c.alias == evidence.explicit_alias and c.agent == incumbent.agent), None)
        if pinned is None:
            raise RoutingError("explicit model alias is unavailable for the selected agent")
        hard_error = reviewer is not None and (pinned.model == reviewer.model or (pinned.family and pinned.family == reviewer.family) or (pinned.agent != reviewer.agent and (not pinned.family or not reviewer.family)))
        hard_error |= not pinned.available or pinned.quota_remaining == 0 or not set(evidence.required_tools) <= set(pinned.tools)
        hard_error |= pinned.context_window is None or pinned.context_window < evidence.context_tokens + evidence.output_tokens
        if hard_error:
            raise RoutingError("explicit model cannot meet availability, tool or context constraints")
        cost = expected_cost(pinned, evidence)
        if budget_usd is not None and (cost is None or cost > budget_usd):
            raise RoutingError("explicit model cost is unknown or exceeds budget")
        return Decision(SCHEMA, evidence, mode, pinned, pinned, cost, "explicit model pin",
                        budget_enforcement="metered-reservations" if pinned.agent == "dkd" else "advisory")
    priced = [c for c in eligible if expected_cost(c, evidence) is not None]
    recommended = min(priced, key=lambda c: (expected_cost(c, evidence), c.agent, c.alias)) if priced else incumbent
    if mode == "active" and recommended not in eligible:
        raise RoutingError("no candidate meets quality, availability, context and budget constraints")
    requested = mode
    qualified = isinstance(promotion, dict) and promotion.get("schema") == "dk.routing-comparison.v1" and promotion.get("eligible") is True and promotion.get("quality_parity") is True and promotion.get("cost_improved") is True and promotion.get("unknown_metrics") is False and promotion.get("baseline") == incumbent.alias and promotion.get("candidate") == recommended.alias and bool(re.fullmatch(r"[0-9a-f]{64}", str(promotion.get("evidence_digest", ""))))
    if mode == "active" and recommended != incumbent and not qualified:
        if incumbent not in eligible:
            raise RoutingError("promotion is unavailable and incumbent cannot meet execution constraints")
        mode = "shadow"
    chosen = incumbent if mode == "shadow" else recommended
    return Decision(SCHEMA, evidence, mode, chosen, recommended, expected_cost(recommended, evidence),
                    ("promotion comparison missing or not eligible; incumbent retained" if requested == "active" and mode == "shadow" else "shadow comparison; incumbent retained") if mode == "shadow" else "lowest estimated cost per verified completion",
                    rejected, budget_enforcement="metered-reservations" if chosen.agent == "dkd" else "advisory")


def _number(value, name: str, *, integer=False):
    if value is None:
        return None
    try:
        finite = isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        finite = False
    if isinstance(value, bool) or not finite or value < 0:
        raise RoutingError(f"{name} must be a finite nonnegative number")
    if integer and int(value) != value:
        raise RoutingError(f"{name} must be an integer")
    return int(value) if integer else float(value)


#: Registered `.dk` paths this module reads. Named rather than inlined so the
#: Phase 2 gate can see them and so a rename is one edit.
ROUTING_REL = ".dk/routing.yaml"
MODELS_REL = ".dk/models.yaml"
DISTRIBUTOR_REL = ".dk/distributor.yaml"


def _registered(rel: str, root: Path) -> dict:
    """One registered config file, through the registry, as a `RoutingError`.

    `_mapping` below still exists for paths nothing registers. This wrapper is
    the registry equivalent and keeps the error type every caller in this module
    already handles.
    """
    from dkify.config import ConfigError, load as config_load

    try:
        return config_load(rel, root).data
    except ConfigError as exc:
        raise RoutingError(str(exc)) from None


def _mapping(path: Path, *, optional=False) -> dict:
    if optional and not path.exists():
        return {}
    try:
        value = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError):
        raise RoutingError(f"invalid {path.name}") from None
    if not isinstance(value, dict):
        raise RoutingError(f"{path.name} must contain a mapping")
    return value


def _history(root: Path, evidence: Evidence, candidates: list[Candidate], days: int) -> list[Candidate]:
    """Use only actual, dimension-matched finalized ledger observations; never migrate."""
    import sqlite3
    from dkify.agents.models import canonical as _lane
    from datetime import datetime, timedelta, timezone
    from dkify.store.db import db_path
    from dkify.config import read_config
    _number(days, "history.days", integer=True)
    if not days or days > 365:
        raise RoutingError("history.days must be between 1 and 365")
    path = db_path(root, read_config(root))
    observations = []
    # Immutable read avoids creating SQLite sidecars in preview. A nonempty WAL
    # cannot safely be ignored, so defer history rather than read stale evidence.
    wal = Path(str(path) + "-wal")
    if path.exists() and not (wal.exists() and wal.stat().st_size):
        try:
            with sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as con:
                for row in con.execute(
                    "SELECT payload, agent, model_alias, model_id, outcome, commit_sha, ended_at "
                    "FROM runs WHERE ended_at IS NOT NULL"
                ):
                    detail = json.loads(row[0])
                    detail.update(zip(
                        ("agent", "model_alias", "model_id", "outcome", "commit_sha", "ended_at"),
                        row[1:], strict=True,
                    ))
                    observations.append(detail)
        except (sqlite3.Error, ValueError):
            raise RoutingError("routing history cannot be read from the existing ledger") from None
    now = datetime.now(timezone.utc)
    relevant = []
    for row in observations:
        if not isinstance(row, dict) or row.get("dry_run") or row.get("outcome") in {"blocked", "deferred", "cancelled", "interrupted"}:
            continue
        try:
            ended = datetime.fromisoformat(row["ended_at"].replace("Z", "+00:00"))
            dimensions = row.get("result", {}).get("routing", {}).get("evidence", {})
            if not now - timedelta(days=days) <= ended <= now:
                continue
            if any(dimensions.get(key) != getattr(evidence, key) for key in ("command", "kind", "complexity", "risk")):
                continue
            # Similar prompt size: a short edit is not evidence for a context-heavy migration.
            size = dimensions.get("context_tokens")
            if type(size) is not int or not evidence.context_tokens / 2 <= size <= evidence.context_tokens * 2:
                continue
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        relevant.append(row)
    result = []
    for c in candidates:
        # A run recorded under a pre-3.0 alias is evidence for its lane (#414).
        rows = [r for r in relevant if r.get("agent") == c.agent and _lane(r.get("model_alias")) == c.alias and r.get("model_id") == c.model]
        passed = [r for r in rows if r.get("outcome") == "done" and r.get("gates") and all(type(g.get("exit_code")) is int and g["exit_code"] == 0 for g in r["gates"]) and (evidence.kind != "code" or r.get("commit_sha"))]
        costs = [_number(r.get("cost_actual_usd"), "history.cost_actual_usd") for r in rows]
        result.append(replace(c, samples=len(rows), pass_rate=len(passed) / len(rows) if rows else None,
                              mean_cost_usd=sum(costs) / len(costs) if costs and all(v is not None for v in costs) else None))
    return result


def project_decision(root: Path, command: str, body: str, arguments: str,
                     agent: str, model: str | None, budget_usd: float | None = None,
                     *, default_alias: str | None = None,
                     row_marker: str | None = None) -> Decision | None:
    """Only explicit routing configuration enables selection; existing projects retain behavior."""
    from dkify.agents import INTEGRATIONS
    from dkify.agents.models import load_models
    path = root / ".dk/routing.yaml"
    if not path.exists():
        return None
    # T022. `_mapping` stays for non-registered paths; these three go through
    # the registry, which is also where "must contain a mapping" now lives.
    config = _registered(ROUTING_REL, root)
    if not isinstance(config, dict) or config.get("schema") != SCHEMA:
        raise RoutingError(f"routing configuration requires schema: {SCHEMA}")
    output_tokens = _number(config.get("output_tokens", 4096), "output_tokens", integer=True)
    if not output_tokens:
        raise RoutingError("output_tokens must be positive")
    policy_inputs = [path.read_bytes()] + [(root / rel).read_bytes() for rel in (".dk/models.yaml", ".dk/distributor.yaml") if (root / rel).is_file()]
    policy_fingerprint = hashlib.sha256(b"\0".join(policy_inputs)).hexdigest()
    evidence = evaluate(root, command, body, arguments, output_tokens=output_tokens, policy_fingerprint=policy_fingerprint,
                        row_marker=row_marker)
    if model:
        from dkify.agents.models import canonical as _lane
        model = _lane(model)
        if evidence.explicit_alias and evidence.explicit_alias != model:
            raise RoutingError("CLI model and task model pin disagree")
        evidence = replace(evidence, explicit_alias=model)
    candidates = []
    entries = config.get("candidates", [])
    if not isinstance(entries, list):
        raise RoutingError("routing candidates must be a list")
    aliases = (_registered(MODELS_REL, root).get("models")
               if (root / MODELS_REL).exists() else load_models(root))
    if not isinstance(aliases, dict):
        raise RoutingError("models.yaml requires a models mapping")
    from dkify.agents.models import canonical as _lane, dkd_roster, lane_key
    direct = {}
    direct_path = root / ".dk/distributor.yaml"
    if direct_path.exists():
        direct = _registered(DISTRIBUTOR_REL, root)
        if not isinstance(direct.get("models", {}), dict) or not isinstance(direct.get("providers", {}), dict):
            raise RoutingError("distributor models/providers must be mappings")
    # dkd's registry: the `dkd` column of every models.yaml lane, then distributor.yaml's
    # own extras (#414) — the roster dkd itself builds.
    roster = dkd_roster(root)[0]
    keys = set()
    central_available: bool | None = None
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get("agent"), str) or row["agent"] not in {*INTEGRATIONS, "dkd"}:
            raise RoutingError("candidate must identify a registered agent and configured model alias")
        name, alias = row["agent"], row.get("alias")
        if not isinstance(alias, str) or not alias:
            raise RoutingError("candidate alias is required")
        alias = _lane(alias)  # a pre-3.0 alias is its lane (#414)
        if row.get("reasoning") is not None:
            raise RoutingError("model-specific reasoning is not supported by routing execution")
        if (name, alias) in keys:
            raise RoutingError("duplicate routing candidate")
        keys.add((name, alias))
        source = (roster.get(lane_key(roster, alias) or "") if name == "dkd"
                  else aliases.get(lane_key(aliases, alias) or "")) or {}
        if not isinstance(source, dict):
            raise RoutingError("model alias definition must be a mapping")
        mapping = source if name == "dkd" else source.get(name)
        if not mapping:
            raise RoutingError("candidate alias has no mapping for its agent")
        if isinstance(mapping, dict) and name not in {"dkd", "goose"}:
            raise RoutingError("this agent requires a scalar model mapping")
        concrete = mapping.get("id", mapping.get("model")) if isinstance(mapping, dict) else mapping
        if not isinstance(concrete, str) or not concrete.strip():
            raise RoutingError("model mapping requires a concrete model id")
        if name == "dkd":
            if not isinstance(source.get("provider"), str):
                raise RoutingError("direct model requires a provider name")
            provider = direct.get("providers", {}).get(source.get("provider"), {})
            if not isinstance(provider, dict) or not isinstance(provider.get("api_key_env", ""), str):
                raise RoutingError("distributor provider must declare its credential environment name")
            available = bool(os.environ.get(provider.get("api_key_env", "")))
            if central_available is None:
                from dkify.dkd_runtime import ready
                central_available = ready() is not None
            available &= central_available
        else:
            cls = INTEGRATIONS[name]
            available = cls.capabilities.headless and bool(shutil.which(cls().cli_binary))
        row = {**row}
        if name == "dkd":
            row.setdefault("context_window", source.get("ctx"))
        nums = {k: _number(row.get(k), k, integer=k in {"samples", "context_window"}) for k in (
            "context_window", "samples", "pass_rate", "input_per_million", "output_per_million",
            "mean_cost_usd", "retry_cost_usd", "review_cost_usd", "quota_remaining")}
        nums["samples"] = nums["samples"] or 0
        if nums["pass_rate"] is not None and nums["pass_rate"] > 1:
            raise RoutingError("pass_rate must be between zero and one")
        tools = row.get("tools", ["shell", "files"])
        if not isinstance(tools, list) or any(not isinstance(tool, str) for tool in tools):
            raise RoutingError("candidate tools must be a list of names")
        family = row.get("family", source.get("family"))
        if family is None and isinstance(source.get("tags"), list):
            families = [tag.removeprefix("family:") for tag in source["tags"] if isinstance(tag, str) and tag.startswith("family:")]
            if len(set(families)) > 1:
                raise RoutingError("model declares conflicting family tags")
            family = families[0] if families else None
        candidates.append(Candidate(alias, name, concrete, family=family, provider=row.get("provider", source.get("provider", "")),
            billing=row.get("billing", "metered_api" if name == "dkd" else "unknown"), tier=row.get("tier", source.get("tier", "mid")),
            available=row.get("available", True) is True and available,
            tools=tuple(tools), **nums))
    history = config.get("history")
    if history is not None:
        if not isinstance(history, dict):
            raise RoutingError("history must be a mapping")
        candidates = _history(root, evidence, candidates, history.get("days", 30))
    defaults = config.get("defaults", {})
    if not isinstance(defaults, dict):
        raise RoutingError("defaults must be an agent-to-alias mapping")
    default = _lane(model or default_alias or defaults.get(agent) or config.get("default_alias"))
    incumbent = next((c for c in candidates if c.agent == agent and c.alias == default), None)
    if incumbent is None:
        raise RoutingError("routing default_alias must name a candidate for the requested agent")
    promotion = None
    proof = config.get("promotion")
    if proof is not None:
        from dkify.routing_cli import compare_results
        if not isinstance(proof, dict) or not isinstance(proof.get("matrix"), str):
            raise RoutingError("promotion requires a measured comparison matrix path")
        matrix_path = (root / proof["matrix"]).resolve()
        if not matrix_path.is_relative_to(root.resolve()):
            raise RoutingError("promotion matrix must be within the project")
        try:
            cells = json.loads(matrix_path.read_text())
        except (OSError, ValueError):
            raise RoutingError("promotion matrix could not be read") from None
        promotion = compare_results(cells, proof.get("baseline", incumbent.alias), proof.get("candidate"),
                                    min_cases=proof.get("min_cases", 1), max_latency_ratio=proof.get("max_latency_ratio", 1.1))
    reviewer = None
    review = config.get("reviewer")
    if review is not None:
        if not isinstance(review, dict):
            raise RoutingError("reviewer must identify an agent and alias")
        reviewer = next((c for c in candidates if c.agent == review.get("agent") and c.alias == _lane(review.get("alias"))), None)
        if reviewer is None or not reviewer.available:
            raise RoutingError("independent reviewer candidate is unavailable")
    return select(evidence, candidates, incumbent, mode=config.get("mode", "shadow"),
                  pass_rate_floor=config.get("pass_rate_floor", .9), min_samples=config.get("min_samples", 20),
                  budget_usd=budget_usd, promotion=promotion, reviewer=reviewer)
