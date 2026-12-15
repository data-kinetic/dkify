"""A single native view steers workers and operators."""

from test_swarm import TWO_WAVES, make_repo


def test_snapshot_holds_busy_wave_and_separates_operators(tmp_path):
    repo = make_repo(tmp_path, TWO_WAVES.replace("T001 Add", "T001 [intent:verify] Add"))
    before = repo.result("tasks", "--execution")["execution"]
    assert before["worker_wave"] == ["T002"] and before["human"] == ["T001"]
    prepared = repo.result("swarm", "prepare", "--task", "T002")
    active = repo.result("tasks", "--execution")["execution"]
    assert active["worker_wave"] == [] and active["active_runs"] == [prepared["run"]]


def test_open_local_task_holds_the_entire_worker_wave(tmp_path):
    repo = make_repo(tmp_path, TWO_WAVES)
    repo.dk("task", "begin", "T001", expect=0)
    snapshot = repo.result("tasks", "--execution")["execution"]
    assert snapshot["worker_wave"] == []
    assert snapshot["open_tasks"] == ["T001"]
    repo.dk("swarm", "prepare", expect=2)
