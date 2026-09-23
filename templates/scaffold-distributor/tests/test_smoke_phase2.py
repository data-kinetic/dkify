"""Phase 2 smoke: registry + config + tasks parser + router happy paths."""

from __future__ import annotations

import pytest
import yaml

from dkd.config import DistributorConfig
from dkd.registry import RegistryError
from dkd.router import resolve, resolve_reviewer
from dkd.tasks import Task, parse_tasks_md
from tests._config import CONFIG_PATH, FIXTURE_PATH


@pytest.fixture
def config() -> DistributorConfig:
    return DistributorConfig.load(CONFIG_PATH)


def test_distributor_yaml_loads_with_a_populated_registry(config: DistributorConfig) -> None:
    """The count was `== 8`, which was the originating deployment's registry.

    dkify's shipped `distributor.yaml` carries a different, larger set — so the literal failed
    on every generated project while telling the reader nothing about whether the registry was
    usable. What matters is that the config LOADS (the fixture already proves that; it raised
    `RegistryError` on every fresh project until the seed config was fixed) and that it carries
    enough aliases to route with. Pinning an exact number pins one deployment's model list.
    """
    aliases = config.registry.aliases()
    reviewers = config.registry.reviewer_aliases()
    implementers = [a for a in aliases if a not in reviewers]

    assert len(aliases) >= 2, f"a registry with {len(aliases)} alias(es) cannot route or escalate"
    # Both pools must be populated, and they are what make a review a review: the named
    # aliases here were `deepseek-pro` and `gpt-5.4-reviewer`, one deployment's picks, and the
    # reviewer one is not in dkify's registry at all.
    assert implementers, "no implementer alias — every route would resolve to a reviewer"
    assert reviewers, "no reviewer alias — `dkd` cannot judge its own output"


def test_every_alias_has_exactly_one_family_tag(config: DistributorConfig) -> None:
    for alias in config.registry.aliases():
        m = config.registry.get(alias)
        family_tags = [t for t in m.tags if t.startswith("family:")]
        assert len(family_tags) == 1, f"{alias}: {family_tags}"


def test_routes_targets_all_resolve(config: DistributorConfig) -> None:
    config.registry.get(config.routes.default)
    for alias in config.routes.by_task_kind.values():
        config.registry.get(alias)
    for alias in config.routes.by_phase_label.values():
        config.registry.get(alias)


def test_unknown_alias_in_routes_rejected() -> None:
    bad = yaml.safe_load(CONFIG_PATH.read_text())
    bad["routes"]["default"] = "nonexistent"
    with pytest.raises(RegistryError):
        DistributorConfig.from_dict(bad)


SAMPLE_TASKS = """\
# Task Breakdown — sample

## Phase 1 — Setup

- [ ] T001 Setup the package — `pyproject.toml`. [model:deepseek-flash]

## Phase 3 — US-1 Routing CLI (P1)

- [ ] T010 [P] [US1] [model:qwen-coder-480b] Implement `src/dkd/foo.py`.
- [x] T011 [US1] Already done.
"""


def test_parse_tasks_extracts_markers() -> None:
    tasks = parse_tasks_md(SAMPLE_TASKS, feature="sample")
    assert [t.task_id for t in tasks] == ["T001", "T010", "T011"]
    t10 = tasks[1]
    assert t10.parallelizable is True
    assert t10.story_label == "US1"
    assert t10.model_marker == "qwen-coder-480b"
    assert "src/dkd/foo.py" in t10.file_paths
    t11 = tasks[2]
    assert t11.done is True


def test_router_priority() -> None:
    config = DistributorConfig.load(FIXTURE_PATH)
    tasks = parse_tasks_md(SAMPLE_TASKS, feature="sample")
    by_id = {t.task_id: t for t in tasks}
    # T010 has [model:qwen-coder-480b] → marker
    d10 = resolve(by_id["T010"], config)
    assert d10.predicate == "marker"
    assert d10.alias == "qwen-coder-480b"
    # T011 has no marker; phase "User Story" matches the substring rule
    d11 = resolve(by_id["T011"], config)
    assert d11.predicate in {"phase", "kind"}


def test_router_default_when_nothing_matches(config: DistributorConfig) -> None:
    fake = Task(
        task_id="T999",
        feature="x",
        kind="code",
        phase_label="Phase 99 — Mystery",
        parallelizable=False,
        description="...",
    )
    # routes.by_task_kind["code"] = deepseek-pro, so this won't fall to default.
    d = resolve(fake, config)
    assert d.alias in {config.routes.default, "deepseek-pro"}


def test_reviewer_family_separation_enforced(config: DistributorConfig) -> None:
    """A cross-family reviewer is accepted; a same-family one is refused unless overridden.

    Both aliases used to be hardcoded, and one of them (`gpt-5.4-reviewer`) is not in dkify's
    registry — so this raised `RegistryError: unknown alias` from the SETUP and never reached
    the behaviour it names. The pairs are now derived from the config under test, which is what
    makes the test about `[FAMLY]` rather than about one deployment's model list.
    """
    reviewers = config.registry.reviewer_aliases()
    implementers = [a for a in config.registry.aliases() if a not in reviewers]

    def family(alias: str) -> str:
        return config.registry.get(alias).family

    cross = next(
        ((i, r) for i in implementers for r in reviewers if family(i) != family(r)), None
    )
    same = next(
        ((i, r) for i in implementers for r in reviewers if family(i) == family(r)), None
    )
    if cross is None:
        pytest.skip("this registry has no cross-family implementer/reviewer pair")

    def _task_for(impl_alias: str, rev_alias: str, task_id: str) -> Task:
        return Task(task_id=task_id, feature="x", kind="code",
                    phase_label="Phase 3 — User Story (P1)", parallelizable=False,
                    description="...", model_marker=impl_alias, reviewer_marker=rev_alias)

    # Cross-family: accepted.
    impl_alias, rev_alias = cross
    t = _task_for(impl_alias, rev_alias, "T1")
    assert resolve_reviewer(t, resolve(t, config), config).alias == rev_alias

    if same is None:
        pytest.skip("this registry has no same-family pair to refuse")

    # Same family: refused — a model reviewing its own family is not a review …
    impl_alias2, rev_alias2 = same
    t2 = _task_for(impl_alias2, rev_alias2, "T2")
    impl2 = resolve(t2, config)
    with pytest.raises(RegistryError):
        resolve_reviewer(t2, impl2, config)

    # … unless the caller says so explicitly.
    assert resolve_reviewer(t2, impl2, config, allow_self_review=True).alias == rev_alias2


def test_the_mechanism_fixture_is_multi_provider_and_multi_family() -> None:
    """Routing-mechanism tests need a registry the shipped roster does not have to provide:
    two providers, and a same-family implementer/reviewer pair for [FAMLY]."""
    from tests._config import FIXTURE_PATH

    cfg = DistributorConfig.load(FIXTURE_PATH)
    providers = {cfg.registry.get(a).provider for a in cfg.registry.aliases()}
    assert len(providers) >= 2
    reviewers = cfg.registry.reviewer_aliases()
    implementers = [a for a in cfg.registry.aliases() if a not in reviewers]
    assert any(
        cfg.registry.get(i).family == cfg.registry.get(r).family
        for i in implementers for r in reviewers
    )
