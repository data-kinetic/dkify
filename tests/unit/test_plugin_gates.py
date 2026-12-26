"""dkify#546: installed plugins judge a task in `task verify` (dk.plugin-gate.v1): exit 0 passes,
anything else blocks, a listed plugin that is not installed fails closed, and the jev connector's
result is also the attempt's `jev` field (dk.task-attempt.v1 only gains fields)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from dkify import install, runlog, taskrun


def verify(tmp_path, plugins=("jev",)):
    return SimpleNamespace(project=tmp_path, cfg={"gates": {"plugins": list(plugins)}},
                           snap={"feature": "001-demo", "task": "T001", "pre_sha": "a" * 40, "run_id": "r1"},
                           row=SimpleNamespace(description="Add the thing —", files=["src/a.py"]),
                           spans=runlog.Spans(), plugin_gates=None, jev=None,
                           ch=taskrun.Changes(files=["src/a.py"], touched=["src/a.py", ".dk/plugins/jev/jev.jsonl"]))


@pytest.fixture
def fake_exec(monkeypatch):
    calls = []

    def install_fake(reply):
        def fake(project, name, args, *, stdin=None, timeout=None, env=None):
            calls.append({"name": name, "args": args, "request": json.loads(stdin), "timeout": timeout})
            if isinstance(reply, BaseException):
                raise reply
            return reply
        monkeypatch.setattr(install, "plugin_exec", fake)
        return calls
    return install_fake


def test_a_passing_plugin_gate_records_its_verdict(tmp_path, fake_exec):
    calls = fake_exec((0, "reviewing…\n" + json.dumps({"verdict": "pass", "score": 0.9}) + "\n"))
    v, results = verify(tmp_path), []
    assert taskrun._plugin_gates(v, results) is None and results == []
    assert v.plugin_gates == {"jev": {"exit": 0, "verdict": "pass", "score": 0.9}}
    [call] = calls
    assert call["timeout"] == 300  # [gates] plugin_timeout_s's default
    assert call["args"] == ["gate"] and call["request"] == {
        "schema": "dk.plugin-gate.v1", "project": str(tmp_path), "feature": "001-demo", "task": "T001",
        "description": "Add the thing", "files": ["src/a.py"], "base": "a" * 40, "run_id": "r1"}


@pytest.mark.parametrize("parent_delta", [None, "outer/src.py\nouter/test_src.py"])
def test_plugin_gates_get_the_task_delta_in_DK_CHANGED_FILES(tmp_path, monkeypatch, parent_delta):
    # A surrounding task verifier passes its own changed paths to this test's process.
    # The plugin's JSON file belongs only to its child, even during plugin_exec.
    if parent_delta is None:
        monkeypatch.delenv("DK_CHANGED_FILES", raising=False)
    else:
        monkeypatch.setenv("DK_CHANGED_FILES", parent_delta)
    seen = {}

    def fake(project, name, args, *, stdin=None, timeout=None, env=None):
        seen["parent"] = os.environ.get("DK_CHANGED_FILES")
        seen["env"] = (env or {}).get("DK_CHANGED_FILES")  # #747: passed to the child, never set in os.environ
        seen["files"] = json.loads(Path(seen["env"]).read_text())
        seen["request"] = json.loads(stdin)
        return 0, "{}"
    monkeypatch.setattr(install, "plugin_exec", fake)
    v = verify(tmp_path)
    v.ch.files = ["src/a.py", "tests/test_a.py"]
    assert taskrun._plugin_gates(v, []) is None
    assert seen["files"] == ["src/a.py", "tests/test_a.py"] and "changed_files" not in seen["request"]
    assert seen["env"].endswith("/r1/changed-files.json")
    assert seen["parent"] == parent_delta
    assert os.environ.get("DK_CHANGED_FILES") == parent_delta


def test_a_blocking_plugin_gate_names_its_reasons(tmp_path, fake_exec):
    fake_exec((1, json.dumps({"verdict": "fail", "reasons": ["no test covers T001"]})))
    v, results = verify(tmp_path), []
    assert taskrun._plugin_gates(v, results) == "plugin gate jev: no test covers T001"
    assert results[0]["name"] == "plugin:jev" and results[0]["passed"] is False


def test_a_blocking_plugin_gates_entry_names_the_command_that_ran(tmp_path, fake_exec):
    fake_exec((1, json.dumps({"verdict": "fail"})))  # DKDEVOPS-418 FR-002: every gate entry carries its command
    results = []
    taskrun._plugin_gates(verify(tmp_path), results)
    assert results[0]["command"] == "dkify plugin exec jev gate"


@pytest.mark.parametrize("reply, why", [(2, "exit 2, no result"), ((3, "Traceback …"), "exit 3, no result")])
def test_a_missing_or_broken_plugin_fails_closed(tmp_path, fake_exec, reply, why):
    fake_exec(reply)  # a bare 2 is plugin_exec's early refusal: not installed / not cached / no runtime
    assert taskrun._plugin_gates(verify(tmp_path), []) == f"plugin gate jev: {why}"


def test_no_plugin_gates_runs_nothing(tmp_path, fake_exec):
    calls = fake_exec((1, ""))
    assert taskrun._plugin_gates(verify(tmp_path, plugins=()), []) is None and calls == []


def test_the_jev_connectors_result_is_the_attempts_jev_field(tmp_path, fake_exec):
    """Step 3: the in-core Jev is gone; report and dashboards keep reading the attempt's `jev`."""
    fake_exec((0, json.dumps({"verdict": "uncertain", "flags": ["thin-tests"]})))
    v = verify(tmp_path, plugins=("jev", "other"))
    taskrun._plugin_gates(v, [])
    assert v.jev == {"exit": 0, "verdict": "uncertain", "flags": ["thin-tests"]} == v.plugin_gates["jev"]
    v = verify(tmp_path, plugins=("other",))
    taskrun._plugin_gates(v, [])
    assert v.jev is None


def test_report_reads_plugin_gates_jev_alone():
    from dkify import report

    line = {"schema": "dk.task-attempt.v1", "feature": "f", "task": "T001", "attempt": 1, "run_id": "r1",
            "outcome": "done", "gates": [], "plugin_gates": {"jev": {"exit": 0, "verdict": "pass"}}}
    [pair] = report.jev_pairs([line])
    assert pair["verdict"] == "pass"


def test_a_plugin_gate_that_times_out_blocks_as_a_timeout(tmp_path, fake_exec):
    """A hung plugin gate is stopped at `[gates] plugin_timeout_s` (its whole group: `dkify.proc`) and is a
    timeout, never a pass."""
    calls = fake_exec(TimeoutError())
    v, results = verify(tmp_path), []
    v.cfg["gates"]["plugin_timeout_s"] = 7
    assert taskrun._plugin_gates(v, results) == "plugin gate jev: timed out after 7s"
    assert calls[0]["timeout"] == 7
    assert v.plugin_gates["jev"] == {"exit": -1, "verdict": "timeout"} == v.jev
    assert [(r["name"], r["outcome"], r["passed"], r["exit"]) for r in results] == [("plugin:jev", "timeout", False, -1)]


def test_a_plugin_gate_that_did_not_judge_is_named_with_its_reason():
    """Only pass, fail and uncertain judge the task; a skip, an error, a timeout or no verdict at all did not."""
    gates = {"jev": {"exit": 0, "verdict": "skipped", "skipped": "no_api_key"}, "ok": {"exit": 0, "verdict": "pass"},
             "err": {"exit": 0, "verdict": "error", "error": "unreachable"}, "mute": {"exit": 0},
             "hung": {"exit": -1, "verdict": "timeout"}, "no": {"exit": 1, "verdict": "fail"},
             "maybe": {"exit": 0, "verdict": "uncertain"}}
    assert runlog.unjudged(gates) == {"jev": ("skipped", "no_api_key"), "err": ("error", "unreachable"),
                                      "mute": ("no verdict (exit 0)", None), "hung": ("timeout", None)}
    assert runlog.unjudged(None) == {} == runlog.unjudged({"x": "not a result"})


def test_report_review_lists_the_attempts_a_plugin_gate_did_not_judge():
    from dkify import report

    lines = [{"schema": "dk.task-attempt.v1", "feature": "f", "task": "T001", "attempt": 1, "run_id": "r1",
              "outcome": "done", "gates": [], "jev": {"exit": 0, "verdict": "skipped", "skipped": "no_api_key"},
              "plugin_gates": {"jev": {"exit": 0, "verdict": "skipped", "skipped": "no_api_key"}}},
             {"schema": "dk.task-attempt.v1", "feature": "f", "task": "T002", "attempt": 2, "run_id": "r2",
              "outcome": "done", "gates": [], "plugin_gates": {"jev": {"exit": 0, "verdict": "pass"}}}]
    rows = report.not_judged(lines)
    assert rows == [{"feature": "f", "task": "T001", "attempt": 1, "gate": "jev", "verdict": "skipped",
                     "why": "no_api_key"}]
    assert [p["task"] for p in report.jev_pairs(lines)] == ["T002"]  # a skip is still not a judgement
