"""`/dk-allocate` can never route a task worse than by_task_kind would (DK-OS A1). [TESTE]"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dkd.allocator import allocate_feature, classify
from dkd.router import resolve
from dkd.tasks import load_tasks_md, parse_tasks_md, recommendation_path
from tests.dkd._roster import (
    KIND_ROUTES,
    MIRROR_RULES,
    SAMPLE_KINDS,
    SAMPLE_TASKS_PATH,
    roster,
    roster_raw,
)


def _sample(tmp_path: Path) -> Path:
    path = tmp_path / "tasks.md"
    shutil.copyfile(SAMPLE_TASKS_PATH, path)
    return path


def _expected() -> dict[str, str]:
    return {tid: KIND_ROUTES[kind] for tid, kind in SAMPLE_KINDS.items()}


def test_with_empty_rules_every_proposal_is_the_kind_route() -> None:
    cfg = roster()
    tasks = parse_tasks_md(SAMPLE_TASKS_PATH.read_text(encoding="utf-8"), feature="sample")
    proposals = {t.task_id: classify(t, cfg).proposed_alias for t in tasks}
    assert proposals == _expected()


def test_generic_short_description_falls_back_to_the_kind_route() -> None:
    cfg = roster()
    task = parse_tasks_md("## Phase 1 — Setup\n- [ ] T001 add a thing\n", feature="x")[0]
    c = classify(task, cfg)
    assert c.proposed_alias == "flash"
    assert "by_task_kind" in c.reason


@pytest.mark.parametrize("rules", [[], MIRROR_RULES], ids=["empty-rules", "mirror-rules"])
def test_routing_is_unchanged_by_allocate(tmp_path: Path, rules: list[dict]) -> None:
    raw = roster_raw()
    raw["allocator"]["rules"] = rules
    cfg = roster(raw)
    path = _sample(tmp_path)

    before = {t.task_id: resolve(t, cfg).alias for t in load_tasks_md(path, feature="sample")}
    allocate_feature(path, cfg, feature="sample")
    after = {t.task_id: resolve(t, cfg).alias for t in load_tasks_md(path, feature="sample")}

    assert before == _expected()
    assert after == _expected()


def test_a_rule_can_still_raise_a_task_above_its_kind_route(tmp_path: Path) -> None:
    raw = roster_raw()
    raw["allocator"]["rules"] = [{"alias": "opus", "when": {"description_contains": ["parser"]}}]
    cfg = roster(raw)
    path = _sample(tmp_path)
    allocate_feature(path, cfg, feature="sample")
    t005 = next(t for t in load_tasks_md(path, feature="sample") if t.task_id == "T005")
    decision = resolve(t005, cfg)
    assert decision.alias == "opus"
    assert decision.predicate == "recommendation"


def test_allocate_with_empty_rules_writes_no_recommendations(tmp_path: Path) -> None:
    """Important 1: a bare kind-route fallback (no allocator.rules match) must not be
    persisted to the sidecar — only a genuine rule match may be. Otherwise the sidecar
    freezes `by_task_kind`'s answer at allocate-time and a later edit to it has no
    effect on any row allocate already touched."""
    cfg = roster()  # allocator.rules: []
    path = _sample(tmp_path)
    allocate_feature(path, cfg, feature="sample")
    saved = json.loads(recommendation_path(path).read_text())
    assert saved["recommendations"] == {}


def test_allocate_with_mirror_rules_persists_every_matched_row(tmp_path: Path) -> None:
    raw = roster_raw()
    raw["allocator"]["rules"] = MIRROR_RULES
    cfg = roster(raw)
    path = _sample(tmp_path)
    allocate_feature(path, cfg, feature="sample")
    saved = json.loads(recommendation_path(path).read_text())
    assert set(saved["recommendations"]) == set(SAMPLE_KINDS)


def test_editing_kind_route_after_allocate_changes_an_unmatched_rows_resolution(
    tmp_path: Path,
) -> None:
    """The controller's ruling, at the resolve() level: allocate (empty rules, so every
    row is a fallback), then change `by_task_kind.code`; resolve() for an unmatched code
    row must pick up the new alias, because allocate wrote nothing for it."""
    raw = roster_raw()
    cfg = roster(raw)
    path = _sample(tmp_path)
    allocate_feature(path, cfg, feature="sample")

    raw["routes"]["by_task_kind"]["code"] = "opus"
    cfg2 = roster(raw)
    t002 = next(t for t in load_tasks_md(path, feature="sample") if t.task_id == "T002")
    decision = resolve(t002, cfg2)
    assert decision.alias == "opus"
    assert decision.predicate == "kind"


def test_a_v1_sidecar_from_the_old_allocator_is_ignored(tmp_path: Path) -> None:
    """Every v1 sidecar written with empty rules says `routes.default` for every row.
    Honouring it after the upgrade would keep the downgrade the fix removes."""
    import hashlib

    cfg = roster()
    path = _sample(tmp_path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    recommendation_path(path).write_text(json.dumps({
        "schema": "dk.routing.recommendations.v1",
        "tasks_sha256": digest,
        "recommendations": {tid: "sonnet" for tid in SAMPLE_KINDS},
    }))
    routed = {t.task_id: resolve(t, cfg).alias for t in load_tasks_md(path, feature="sample")}
    assert routed == _expected()
