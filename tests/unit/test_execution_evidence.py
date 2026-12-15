import shutil

import pytest

from dkify import gates, runlog, swarm


def test_exact_selector_wins_and_unknown_suffix_refuses():
    configured = [gates.Gate("test", "false"), gates.Gate("test:py:dkify", "true")]

    def pick(key):
        return gates.lane_gates({"gates": {"lane": [key]}}, configured)[0]

    assert pick("test:py:dkify") == configured[1]
    assert pick("test:py:dkify:.py").changed_only == [".py"]
    with pytest.raises(gates.GateConfigError):
        pick("test:py:typo")


def test_copy_failure_preserves_cursor_and_attempts(tmp_path, monkeypatch):
    wt = tmp_path / "lane"
    (runlog.run_dir(wt, "attempt") / "log").write_text("ok")
    runlog.record_attempt(wt, task="T001", feature="001-demo", outcome="done")

    def fail(*args, **kwargs):
        raise shutil.Error("disk full")

    monkeypatch.setattr(shutil, "copytree", fail)
    with pytest.raises(swarm.SwarmError):
        swarm.mirror(tmp_path, {"run": "r1"}, "T001", wt)
    assert not runlog.attempts(tmp_path)
    assert not (runlog.runs_dir(tmp_path) / "r1/T001/mirror.json").exists()
