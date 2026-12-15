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


def test_byte_cursor_handles_torn_utf8_and_noop(tmp_path):
    wt = tmp_path / "lane"
    folder = runlog.runs_dir(wt)
    folder.mkdir(parents=True)
    path = folder / "events.jsonl"
    path.write_bytes(b'{}\n{"value":"\xc3')
    for i in range(3):
        if i == 1:
            with path.open("ab") as stream:
                stream.write(b'\xa9"}\n')
        swarm.mirror(tmp_path, {"run": "r1"}, "T001", wt)
    assert (runlog.runs_dir(tmp_path) / "events.jsonl").read_text() == '{}\n{"value":"é"}\n'


def test_escaped_feature_and_invalid_rows(tmp_path):
    folder = runlog.runs_dir(tmp_path)
    folder.mkdir(parents=True)
    (folder / "tasks.jsonl").write_text('{"feature":"\\u0061","task":"T001"}\n["a"]\n{"feature":"b","note":"a"}\n')
    assert list(runlog.latest_by_task(tmp_path, "a")) == ["T001"]


def test_gate_metrics(tmp_path, monkeypatch):
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    result = gates.run_one(tmp_path, gates.Gate("ok", "true", workers=1), run_id="run",
                           changed=None, env={}, cfg={})
    metrics = result.record()["metrics"]
    assert metrics["requested"] == metrics["granted"] == 1
    assert metrics["wait_ms"] >= 0 and result.passed
