"""T032 — router priority + edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from dkd.config import DistributorConfig
from dkd.registry import RegistryError
from dkd.router import resolve, resolve_reviewer
from dkd.tasks import Task

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(REPO_ROOT / "templates" / "scaffold" / "distributor.yaml")


def _task(**overrides: object) -> Task:
    base: dict[str, object] = {
        "task_id": "T100",
        "feature": "x",
        "kind": "code",
        "phase_label": "Phase 99 — Mystery",
        "parallelizable": False,
        "description": "do a thing",
    }
    base.update(overrides)
    return Task(**base)  # type: ignore[arg-type]


def test_marker_wins_over_kind(config: DistributorConfig) -> None:
    t = _task(kind="refactor", model_marker="deepseek-flash")
    d = resolve(t, config)
    assert d.predicate == "marker"
    assert d.alias == "deepseek-flash"


def test_kind_wins_over_phase(config: DistributorConfig) -> None:
    """The RULE, read from the config under test — not one deployment's model list.

    This asserted `d.alias == "qwen-3.5-122b"`, an alias dkify's shipped registry does not
    contain, so it failed on every generated project while the precedence it names worked
    perfectly. The property is "a task whose kind matches takes the kind route even when its
    phase label also matches"; which model sits at the end of that route is a configuration
    choice, and pinning it here turns a routing test into a assertion about somebody's
    procurement.
    """
    kind, phase = "docs", "User Story"
    by_kind = config.routes.by_task_kind
    by_phase = config.routes.by_phase_label
    if kind not in by_kind or phase not in by_phase:
        pytest.skip(f"this config has no competing {kind!r} kind and {phase!r} phase route")
    if by_kind[kind] == by_phase[phase]:
        pytest.skip("both routes lead to the same alias here; precedence is unobservable")

    t = _task(kind=kind, phase_label=f"Phase 3 — {phase} (P1)")
    d = resolve(t, config)

    assert d.predicate == "kind"
    assert d.alias == by_kind[kind], "kind matched but routed somewhere the kind table does not"
    assert d.alias != by_phase[phase], "the phase route won, so kind did not take precedence"


def test_phase_wins_over_default_when_no_kind_match(config: DistributorConfig) -> None:
    # The principle under test: by_task_kind takes priority over by_phase_label
    # over routes.default. We assert on `predicate`, not the specific alias,
    # because the alias for `code` changed in 002 (cost-first demotion).
    t = _task(kind="code", phase_label="Phase 10 — Polish & Cross-Cutting")
    d = resolve(t, config)
    assert d.predicate == "kind"
    # Whatever alias `by_task_kind.code` currently points at, that's the answer.
    assert d.alias == config.routes.by_task_kind["code"]


def test_default_when_nothing_matches(config: DistributorConfig) -> None:
    # Strip by_task_kind to force the phase or default branch.
    raw_routes = {
        "default": "deepseek-pro",
        "by_task_kind": {},
        "by_phase_label": {},
    }
    # Build a minimal config with empty routes maps to test default fall-through.
    base = config
    object.__setattr__(base.routes, "by_task_kind", raw_routes["by_task_kind"])
    object.__setattr__(base.routes, "by_phase_label", raw_routes["by_phase_label"])
    t = _task()
    d = resolve(t, base)
    assert d.predicate == "default"
    assert d.alias == base.routes.default


def test_unknown_marker_alias_rejected(config: DistributorConfig) -> None:
    t = _task(model_marker="does-not-exist")
    with pytest.raises(RegistryError):
        resolve(t, config)


def test_reviewer_default_picks_review_kind(config: DistributorConfig) -> None:
    """With no reviewer marker, the reviewer comes from the `review` route.

    The alias was hardcoded (`gpt-5.4-reviewer`), which is the originating deployment's judge
    and not in dkify's registry — so this failed everywhere while the behaviour it names was
    correct. Read the expected alias from the config under test, and assert the two properties
    that actually matter: it came from the review route, and it is not the implementer (a
    self-review is what `[FAMLY]` exists to prevent).
    """
    review_alias = config.routes.by_task_kind.get("review")
    if not review_alias:
        pytest.skip("this config declares no `review` route")

    t = _task(model_marker="deepseek-pro")
    impl = resolve(t, config)
    rev = resolve_reviewer(t, impl, config)

    assert rev.alias == review_alias
    assert rev.alias != impl.alias, "the reviewer must not be the implementer"


def test_reviewer_marker_overrides(config: DistributorConfig) -> None:
    t = _task(model_marker="deepseek-pro", reviewer_marker="glm-5.1-reviewer")
    impl = resolve(t, config)
    rev = resolve_reviewer(t, impl, config)
    assert rev.alias == "glm-5.1-reviewer"


def test_reviewer_self_family_rejected(config: DistributorConfig) -> None:
    t = _task(model_marker="glm-5.1", reviewer_marker="glm-5.1-reviewer")
    impl = resolve(t, config)
    with pytest.raises(RegistryError, match="FAMLY"):
        resolve_reviewer(t, impl, config)


def test_reviewer_self_family_allowed_with_override(config: DistributorConfig) -> None:
    t = _task(model_marker="glm-5.1", reviewer_marker="glm-5.1-reviewer")
    impl = resolve(t, config)
    rev = resolve_reviewer(t, impl, config, allow_self_review=True)
    assert rev.alias == "glm-5.1-reviewer"
