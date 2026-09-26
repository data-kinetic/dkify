"""T032 — router priority + edge cases."""

from __future__ import annotations

import pytest

from dkd.config import DistributorConfig
from dkd.registry import RegistryError
from dkd.router import resolve, resolve_reviewer
from dkd.tasks import Task
from tests.dkd._config import FIXTURE_PATH


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(FIXTURE_PATH)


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


def test_kind_route_ignores_the_phase_heading(config: DistributorConfig) -> None:
    # by_phase_label is gone: a Polish heading no longer changes a code task's route.
    # We assert on `predicate`, not the specific alias, because the alias for `code`
    # is a configuration choice.
    t = _task(kind="code", phase_label="Phase 10 — Polish & Cross-Cutting")
    d = resolve(t, config)
    assert d.predicate == "kind"
    # Whatever alias `by_task_kind.code` currently points at, that's the answer.
    assert d.alias == config.routes.by_task_kind["code"]


def test_default_when_nothing_matches(config: DistributorConfig) -> None:
    # Strip by_task_kind to force the default branch.
    base = config
    object.__setattr__(base.routes, "by_task_kind", {})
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
