"""T064 — phase + parallelism scheduler."""

from __future__ import annotations

from dkd.agent.scheduler import group_by_phase, plan_waves
from dkd.tasks import Task


def _t(task_id: str, phase: str, parallel: bool, *, done: bool = False) -> Task:
    return Task(
        task_id=task_id,
        feature="x",
        kind="code",
        phase_label=phase,
        parallelizable=parallel,
        description="...",
        done=done,
    )


def test_group_by_phase_skips_done() -> None:
    tasks = [
        _t("T1", "Phase 1 — Setup", False, done=True),
        _t("T2", "Phase 1 — Setup", False),
        _t("T3", "Phase 2 — Foundation", True),
    ]
    out = group_by_phase(tasks)
    assert [(label, [t.task_id for t in bucket]) for label, bucket in out] == [
        ("Phase 1 — Setup", ["T2"]),
        ("Phase 2 — Foundation", ["T3"]),
    ]


def test_plan_waves_respects_phase_boundaries() -> None:
    tasks = [
        _t("T1", "Phase 1", False),
        _t("T2", "Phase 1", False),
        _t("T3", "Phase 2", True),
        _t("T4", "Phase 2", True),
        _t("T5", "Phase 2", True),
    ]
    waves = plan_waves(tasks, max_parallel=4)
    # P1 sequential -> 2 single-task waves; P2 [P]x3 within max=4 -> one parallel wave
    assert len(waves) == 3
    assert waves[0].parallel is False and waves[0].tasks[0].task_id == "T1"
    assert waves[1].parallel is False and waves[1].tasks[0].task_id == "T2"
    assert waves[2].parallel is True
    assert [t.task_id for t in waves[2].tasks] == ["T3", "T4", "T5"]


def test_plan_waves_caps_at_max_parallel() -> None:
    tasks = [_t(f"T{i}", "Phase 3", True) for i in range(1, 6)]
    waves = plan_waves(tasks, max_parallel=2)
    # 5 [P] tasks at max=2 -> [2, 2, 1]
    assert [len(w.tasks) for w in waves] == [2, 2, 1]
    assert all(w.parallel == (len(w.tasks) > 1) for w in waves)


def test_non_parallel_in_middle_of_phase_breaks_chunking() -> None:
    tasks = [
        _t("T1", "Phase 3", True),
        _t("T2", "Phase 3", True),
        _t("T3", "Phase 3", False),  # serializer
        _t("T4", "Phase 3", True),
    ]
    waves = plan_waves(tasks, max_parallel=4)
    assert [len(w.tasks) for w in waves] == [2, 1, 1]
    assert [w.parallel for w in waves] == [True, False, False]
