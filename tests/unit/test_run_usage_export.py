"""export: attempt x task.usage revision -> one validated dk.run.v3 line (FR-013, FR-014, FR-016). [PRIVY] [NOLOG]

The hand-off is contracts/run-usage-export.md (agreed with dkify-ops run-sync, dk-os #108): NDJSON on
stdout or --out, diagnostics on stderr, exit 0/1/2. The vectors under tests/fixtures/run-v3/ are one
per mapping row, written from literal values; nothing here reads the real ~/.claude or ~/.dk.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

from dkify import emit, paths, report, runlog  # noqa: E402
from dkify import usage as run_v3  # noqa: E402  (packaged since #615: no scripts/ on sys.path)

capture = schema_check = run_v3  # capture, the validator and the projection are one module

VECTORS = REPO / "tests/fixtures/run-v3"
CASES = sorted(p.stem for p in VECTORS.glob("*.json") if p.stem != "merged")
INVALID = sorted(p.stem for p in (VECTORS / "invalid").glob("*.json"))
SCHEMA = schema_check.load_run_v3()
TRANSCRIPTS = REPO / "tests/fixtures/transcripts"
EXPECTED = json.loads((TRANSCRIPTS / "expected.json").read_text())
TRANSCRIPT_TASKS = {
    "2.1.288-worker": "T002",
    "2.1.289-context-mode": "T900",
    "2.1.289-context-mode-failed": "T900",
    "2.1.290-plain": "T900",
    "2.1.290-subagent-compaction": "T900",
}
CANARY = "CANARY-7f3a9e"
NO_USAGE = "exported 0, withheld 0 (cohort-unknown: 0, invalid: 0), without usage 1"


def _vector(name: str) -> dict:
    return json.loads((VECTORS / f"{name}.json").read_text())


BASE = _vector("outcome-done")


@pytest.fixture(autouse=True)
def _emit_state(monkeypatch):
    monkeypatch.delenv("DKIFY_NO_EVENTS", raising=False)
    yield
    emit.configure(json_mode=False, project=None)


@pytest.fixture
def project(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".dk").mkdir(parents=True)
    (proj / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    emit.configure(json_mode=False, project=proj)
    return proj


def _attempt(project: Path, run_id: str, **over) -> dict:
    fields = {k: v for k, v in BASE["attempt"].items() if k != "schema"}
    fields.update(run_id=run_id, **over)
    return runlog.record_attempt(project, **fields)


def _usage(project: Path, attempt: dict, **over) -> dict:
    """One task.usage line appended the way capture appends it (emit.event; empty message: no stdout)."""
    record = {k: v for k, v in BASE["usage"].items() if k not in ("ts", "event", "message")}
    record.update(run_id=attempt["run_id"], feature=attempt["feature"], task=attempt["task"],
                  attempt=attempt["attempt"], agent_session_id=attempt.get("agent_session_id"))
    record.update(over)
    emit.event("task.usage", "", **record)
    return record


def _export(project: Path, **kw) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = run_v3.export(project, stdout=out, stderr=err, **kw)
    return code, out.getvalue(), err.getvalue()


def _docs(stdout: str) -> list[dict]:
    return [json.loads(raw) for raw in stdout.splitlines()]


def _summary(stderr: str) -> str:
    return stderr.strip().splitlines()[-1]


# ----------------------------------------------------------------------------- the mapping


@pytest.mark.parametrize("name", CASES)
def test_vector_projects_exactly_and_validates(name):
    v = _vector(name)
    doc = run_v3.project_run(v["attempt"], v["usage"])
    assert doc == v["expected"]
    assert schema_check.first_problem(doc, SCHEMA) is None
    assert set(doc) == set(SCHEMA["properties"])  # every property, field by field, nothing else


def test_vectors_cover_every_mapping_row():
    vs = [_vector(n) for n in CASES]
    outcomes = {v["attempt"]["outcome"]: v["expected"]["outcome"] for v in vs}
    assert outcomes == {"done": "done", "gate_failed": "gate_failed", "blocked": "blocked", "timeout": "timeout",
                        "env_failed": "blocked", "abandoned": "cancelled", "awaiting_merge": "done"}
    assert {v["expected"]["command"] for v in vs} == {"dk-swarm", "dk-implement"}
    assert any(g["exit"] is None for v in vs for g in v["attempt"]["gates"])
    assert any(v["attempt"]["ts"].endswith("+0000") for v in vs)
    assert any(v["usage"]["unmeasured"] for v in vs)
    assert any(v["expected"]["extensions"] for v in vs)
    assert {"model" in v["attempt"] for v in vs} == {True, False}
    assert _vector("merged")["expected"] is None


def test_outcome_map_covers_every_attempt_outcome_but_merged():
    assert set(run_v3.OUTCOME) == set(runlog.OUTCOMES) - {"merged"}
    assert set(run_v3.OUTCOME.values()) <= set(SCHEMA["properties"]["outcome"]["enum"])


def test_rfc3339_rewrites_dkify_offsets_only():
    assert run_v3.rfc3339("2026-10-06T05:12:44+0000") == "2026-10-06T05:12:44+00:00"
    assert run_v3.rfc3339("2026-10-06T05:12:44-0530") == "2026-10-06T05:12:44-05:30"
    for kept in ("2026-10-06T05:12:44+00:00", "2026-10-06T05:12:44Z", "garbage", "2026-10-06"):
        assert run_v3.rfc3339(kept) == kept


@pytest.mark.parametrize("name", INVALID)
def test_invalid_documents_are_rejected_at_their_pointer(name):
    v = json.loads((VECTORS / "invalid" / f"{name}.json").read_text())
    found = schema_check.first_problem(v["document"], SCHEMA)
    assert found is not None and found[0] == v["pointer"], found


# ----------------------------------------------------------------------------- the golden vectors (T031)
# R0's golden vectors are main's own file (#617, tests/fixtures/dk-run-v3/v1.json, pinned by
# test_run_v3_contract.py), recorded by the 3.0 line's projection. DK-OS and Rocksteady vendor them.

GOLDEN = json.loads((REPO / "tests/fixtures/dk-run-v3/v1.json").read_text())
#: Where the export's validator must point for each golden defect.
GOLDEN_POINTERS = {
    "missing-compactions": "", "missing-extensions": "", "missing-agent_profile": "",
    "sixth-tokens-key": "/tokens/reasoning", "bool-count": "/tokens/cache_read",
    "negative-count": "/compactions/0/tokens_before", "trigger-outside-enum": "/compactions/0/trigger",
    "compaction-without-tokens_before": "/compactions/0", "extension-without-patch_sha": "/extensions/0",
}
#: Fields a 3.7 attempt cannot carry, each by the contract (run-usage-export.md): a subscription session
#: reports no turns, cost or result channel; dkify adapters send agent_profile null (012's dk-os lane
#: filters on it); remote_hash is a key the 3.0 vectors omit and the export always sends as null.
BY_DESIGN = {"turns": None, "cost_actual_usd": None, "cost_is_stale": None, "result_channel": None,
             "agent_profile": None, "remote_hash": None}


def _as_37_records(run: dict) -> tuple[dict, dict]:
    """The dk.task-attempt.v1 line and the task.usage revision a 3.7 session records for `run`."""
    ended, started = (datetime.fromisoformat(run[k]) for k in ("ended_at", "started_at"))
    attempt = {"schema": "dk.task-attempt.v1", "ts": ended.strftime("%Y-%m-%dT%H:%M:%S%z"), "feature": run["feature"],
               "task": run["task_id"], "attempt": run["attempt"], "run_id": run["run_id"], "agent": run["agent"],
               "model": run["model_alias"], "outcome": run["outcome"], "commit": run["commit_sha"],
               "duration_ms": int((ended - started).total_seconds() * 1000),
               "files": [f"f{i}" for i in range(run["files_touched_count"])],
               "gates": [{"name": g["name"], "exit": g["exit_code"], "passed": g["passed"], "ms": g["elapsed_ms"],
                          "log": None, "outcome": "pass" if g["passed"] else "fail", "command": g["command"]}
                         for g in run["gates"]]}
    if run["agent_session_id"] is not None:
        attempt["agent_session_id"] = run["agent_session_id"]
    usage = {"revision": run["revision"], "model_id": run["model_id"], "tokens": run["tokens"],
             "compactions": run["compactions"], "extensions": run["extensions"]}
    return attempt, usage


@pytest.mark.parametrize("index", range(len(GOLDEN["valid"])), ids=[v["name"] for v in GOLDEN["valid"]])
def test_a_37_attempt_projects_to_the_golden_vector_on_every_field_it_records(index):
    """FR-013: what the 3.0 projection sent, the 3.7 export sends, field for field; only BY_DESIGN differs."""
    golden = GOLDEN["valid"][index]["run"]
    doc = run_v3.project_run(*_as_37_records(golden))
    assert schema_check.first_problem(doc, SCHEMA) is None
    shared = set(golden) - set(BY_DESIGN)
    assert len(shared) >= 27  # never a vacuous comparison
    assert {k: doc[k] for k in shared} == {k: golden[k] for k in shared}
    assert {k: doc[k] for k in BY_DESIGN} == BY_DESIGN


def test_the_exports_validator_reaches_the_consumers_verdict_on_every_golden_vector():
    assert [schema_check.first_problem(v["run"], SCHEMA) for v in GOLDEN["valid"]] == [None] * len(GOLDEN["valid"])
    found = {v["name"]: (schema_check.first_problem(v["run"], SCHEMA) or ("accepted",))[0] for v in GOLDEN["invalid"]}
    assert found == GOLDEN_POINTERS


def test_projection_copies_no_sub_object_whole():
    """L039: an attempt's gate detail and a usage record's extra keys never reach the document."""
    v = _vector("cohort-loaded")
    attempt = json.loads(json.dumps(v["attempt"]))
    usage = json.loads(json.dumps(v["usage"]))
    attempt["gates"][0]["tail"] = "x"
    usage["tokens"]["total"] = 1
    usage["compactions"][0]["note"] = "x"
    usage["extensions"][0]["path"] = "/x"
    doc = run_v3.project_run(attempt, usage)
    assert doc == v["expected"]


# ----------------------------------------------------------------------------- export


def test_merged_line_produces_nothing(project):
    v = _vector("merged")
    assert report.attempt_lines([v["attempt"]]) == []
    attempt = runlog.record_attempt(project, **{k: x for k, x in v["attempt"].items() if k != "schema"})
    _usage(project, attempt)
    code, out, err = _export(project)
    assert (code, out) == (0, "")
    assert _summary(err) == "exported 0, withheld 0 (cohort-unknown: 0, invalid: 0), without usage 0"


def test_attempt_without_usage_is_not_exported_but_counted(project):
    _attempt(project, "r-nousage")
    code, out, err = _export(project)
    assert (code, out) == (0, "")
    assert _summary(err) == NO_USAGE


def test_attempt_without_run_id_is_counted_without_usage(project):
    _attempt(project, "")
    code, out, err = _export(project)
    assert (code, out) == (0, "")
    assert "has no run_id" in err and _summary(err) == NO_USAGE


def test_invalid_projection_is_withheld_and_named(project):
    good = _attempt(project, "r-good", ts="2026-10-06T05:00:00+0000")
    bad = _attempt(project, "r-bad", ts="2026-10-06T06:00:00+0000")
    _usage(project, good)
    _usage(project, bad, revision=0)
    code, out, err = _export(project)
    assert code == 1
    assert [d["run_id"] for d in _docs(out)] == ["r-good"]
    named = [x for x in err.splitlines() if "r-bad" in x]
    assert len(named) == 1 and "/revision" in named[0] and "invalid" in named[0]
    assert _summary(err) == "exported 1, withheld 1 (cohort-unknown: 0, invalid: 1), without usage 0"


def test_cohort_unknown_is_withheld_never_exported_as_no_extension(project):
    good = _attempt(project, "r-good", ts="2026-10-06T05:00:00+0000")
    lost = _attempt(project, "r-lost", ts="2026-10-06T06:00:00+0000")
    _usage(project, good)
    _usage(project, lost, extensions=None)
    code, out, err = _export(project)
    assert code == 1
    assert [d["run_id"] for d in _docs(out)] == ["r-good"]
    assert "r-lost" not in out
    named = [x for x in err.splitlines() if "r-lost" in x]
    assert len(named) == 1 and "cohort-unknown" in named[0]
    assert _summary(err) == "exported 1, withheld 1 (cohort-unknown: 1, invalid: 0), without usage 0"


def _mixed(project: Path) -> None:
    """Valid, unmeasured, loaded, invalid, cohort-unknown and usage-less attempts, out of time order."""
    a = _attempt(project, "r-3", ts="2026-10-06T07:00:00+0000", outcome="gate_failed", swarm_run="s-1")
    _usage(project, a)
    b = _attempt(project, "r-1", ts="2026-10-06T09:00:00+0200")  # 07:00 UTC: ties with r-3, sorts by run_id
    _usage(project, b, unmeasured="transcript-missing", model_id=None, compactions=None,
           tokens=dict.fromkeys(BASE["usage"]["tokens"]))
    c = _attempt(project, "r-2", ts="2026-10-06T05:00:00+0000", model="opus")
    _usage(project, c, extensions=[{"name": "context-mode", "version": "1.0.169", "patch_sha": None}])
    _usage(project, _attempt(project, "r-4", ts="2026-10-06T08:00:00+0000"), revision=0)
    _usage(project, _attempt(project, "r-5", ts="2026-10-06T08:30:00+0000"), extensions=None)
    _attempt(project, "r-6", ts="2026-10-06T04:00:00+0000")


def test_stdout_carries_only_valid_record_lines(project):
    _mixed(project)
    code, out, err = _export(project)
    assert code == 1
    assert out.endswith("\n")
    for raw in out.splitlines():
        doc = json.loads(raw)
        assert doc["schema"] == "dk.run.v3"
        assert schema_check.first_problem(doc, SCHEMA) is None
        assert raw == json.dumps(doc, sort_keys=True, separators=(",", ":"))
    assert "exported" not in out and "withheld" not in out and "warning" not in out
    assert _summary(err) == "exported 3, withheld 2 (cohort-unknown: 1, invalid: 1), without usage 1"


def test_order_is_attempt_time_then_run_id_then_revision(project):
    _mixed(project)
    _usage(project, runlog.attempts(project)[2], revision=2)  # r-2 recomputed
    _, out, _ = _export(project)
    assert [(d["run_id"], d["revision"]) for d in _docs(out)] == [("r-2", 1), ("r-2", 2), ("r-1", 1), ("r-3", 1)]


def test_export_is_deterministic(project):
    _mixed(project)
    first, second = _export(project), _export(project)
    assert first == second
    assert first[1]


def test_recompute_adds_a_new_line_and_keeps_revision_1(project):
    a = _attempt(project, "r-1")
    _usage(project, a)
    _, before, _ = _export(project)
    _usage(project, a, revision=2, tokens={**BASE["usage"]["tokens"], "completion": 40000})
    code, after, _ = _export(project)
    assert code == 0
    lines = after.splitlines(keepends=True)
    assert len(lines) == 2 and lines[0] == before
    assert json.loads(lines[1])["revision"] == 2 and json.loads(lines[1])["tokens"]["completion"] == 40000


def test_duplicate_revision_exports_once(project):
    a = _attempt(project, "r-1")
    _usage(project, a)
    _usage(project, a, tokens={**BASE["usage"]["tokens"], "prompt": 1})
    code, out, err = _export(project)
    assert code == 0
    assert len(_docs(out)) == 1 and _docs(out)[0]["tokens"]["prompt"] == BASE["usage"]["tokens"]["prompt"]
    assert "more than one task.usage" in err


def test_shared_run_id_joins_each_task_to_its_own_usage(project):
    one = _attempt(project, "s-1", task="T001", ts="2026-10-06T05:00:00+0000")
    two = _attempt(project, "s-1", task="T002", ts="2026-10-06T05:00:01+0000")
    _usage(project, one, tokens={**BASE["usage"]["tokens"], "prompt": 1})
    _usage(project, two, tokens={**BASE["usage"]["tokens"], "prompt": 2})
    _, out, _ = _export(project)
    assert [(d["task_id"], d["tokens"]["prompt"]) for d in _docs(out)] == [("T001", 1), ("T002", 2)]


def test_out_is_atomic_and_equals_stdout(project, tmp_path):
    _mixed(project)
    code, out, _ = _export(project)
    target_dir = tmp_path / "out"
    target_dir.mkdir()
    target = target_dir / "records.ndjson"
    target.write_text("stale\n")
    code_out, printed, err = _export(project, out=target)
    assert (code_out, printed) == (code, "")
    assert target.read_bytes() == out.encode("utf-8")
    assert sorted(p.name for p in target_dir.iterdir()) == ["records.ndjson"]  # no temp file left
    assert "exported 3" in _summary(err)


def test_out_refuses_a_missing_directory(project, tmp_path):
    _usage(project, _attempt(project, "r-1"))
    code, out, err = _export(project, out=tmp_path / "nope" / "records.ndjson")
    assert (code, out) == (2, "")
    assert "does not exist" in err and not (tmp_path / "nope").exists()
    assert _export(project, out=tmp_path)[0] == 2


def test_transport_ids_are_null_on_every_line(project):
    _mixed(project)
    docs = _docs(_export(project)[1])
    assert docs
    for doc in docs:
        assert doc["workspace_id"] is None and doc["repository_id"] is None
        assert doc["agent_profile"] is None and doc["remote_hash"] is None


def test_canary_paths_never_reach_the_output(project, tmp_path):
    gate = {**BASE["attempt"]["gates"][0], "log": f".dk/runs/r-1/gates/{CANARY}.log"}
    a = _attempt(project, "r-1", files=[f"src/{CANARY}/a.py", "src/b.py"], gates=[gate])
    _usage(project, a)
    _usage(project, _attempt(project, "r-2", files=[f"{CANARY}.py"], gates=[gate]), revision=0)
    code, out, err = _export(project)
    target = tmp_path / "records.ndjson"
    _export(project, out=target)
    assert code == 1 and out
    assert _docs(out)[0]["files_touched_count"] == 2
    for text in (out, err, target.read_text()):
        assert CANARY not in text


def test_export_writes_nothing_under_dk(project):
    _mixed(project)

    def tree() -> dict:
        return {str(p.relative_to(project)): p.read_bytes() for p in (project / ".dk").rglob("*") if p.is_file()}

    before = tree()
    _export(project)
    assert tree() == before


def test_scope_filters(project):
    _usage(project, _attempt(project, "r-1", ts="2026-10-05T23:00:00+0000"))
    _usage(project, _attempt(project, "r-2", ts="2026-10-06T01:00:00+0000", feature="other"))
    assert [d["run_id"] for d in _docs(_export(project, since="2026-10-06")[1])] == ["r-2"]
    assert [d["run_id"] for d in _docs(_export(project, feature="004-context-mode-36")[1])] == ["r-1"]
    assert _export(project, since="2026-10-06T02:30:00+02:00")[1].count("\n") == 1  # 00:30 UTC
    code, out, err = _export(project, since="garbage")
    assert (code, out) == (2, "") and "--since" in err


def test_unreadable_schema_is_exit_2(project, monkeypatch, tmp_path):
    _usage(project, _attempt(project, "r-1"))
    def missing(name: str) -> dict:
        raise FileNotFoundError(tmp_path / f"{name}.json")

    monkeypatch.setattr(paths, "data", missing)
    code, out, err = _export(project)
    assert (code, out) == (2, "") and "schema" in err
    monkeypatch.setattr(paths, "data", lambda name: {"type": "object", "oneOf": []})
    assert _export(project)[:2] == (2, "")


# ----------------------------------------------------------------------------- end to end


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def test_end_to_end_from_captured_fixture_transcripts(project):
    """Attempts recorded, captured from the T012 transcript fixtures, exported: one valid line each."""
    for case, exp in EXPECTED.items():
        start, end = _utc(exp["window"]["started_at"]), _utc(exp["window"]["ended_at"])
        runlog.record_attempt(
            project, feature="004-context-mode-36", task=TRANSCRIPT_TASKS[case], outcome="done",
            run_id=f"run-{case}", attempt=1, agent="claude", agent_session_id=exp["session_id"],
            duration_ms=int((end - start).total_seconds() * 1000), gates=[], files=[], commit=None,
            ts=end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"))
    for case, exp in EXPECTED.items():
        capture.capture(project, session=exp["session_id"],
                        env={"CLAUDE_CONFIG_DIR": str(TRANSCRIPTS / case)})
    code, out, err = _export(project)
    assert code == 0, err
    docs = {d["run_id"]: d for d in _docs(out)}
    assert set(docs) == {f"run-{case}" for case in EXPECTED}
    for case, exp in EXPECTED.items():
        doc = docs[f"run-{case}"]
        assert schema_check.first_problem(doc, SCHEMA) is None
        assert doc["tokens"] == exp["tokens"]
        assert doc["model_id"] == exp["model_id"]
        assert doc["agent_session_id"] == exp["session_id"] and doc["agent_profile"] is None
        assert len(doc["compactions"]) == len(exp["compactions"])
        assert bool(doc["extensions"]) == (exp["cohort"] == "loaded")
        assert _utc(doc["ended_at"]) == _utc(exp["window"]["ended_at"])
        assert _utc(doc["started_at"]) == _utc(exp["window"]["started_at"])
    assert _summary(err) == f"exported {len(EXPECTED)}, withheld 0 (cohort-unknown: 0, invalid: 0), without usage 0"


def test_cli_subprocess(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".dk").mkdir(parents=True)
    (proj / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    emit.configure(json_mode=False, project=proj)
    _usage(proj, _attempt(proj, "r-1"))
    _usage(proj, _attempt(proj, "r-2", ts="2026-10-06T06:00:00+0000"), extensions=None)
    env = {**os.environ, "DKIFY_HOME": str(tmp_path / "home"), "PYTHONPATH": str(REPO / "src")}
    def run(*args: str, cwd: Path = proj) -> subprocess.CompletedProcess:  # the packaged command: `dkify usage …`
        return subprocess.run([sys.executable, "-m", "dkify", "usage", *args], cwd=cwd, env=env, capture_output=True, text=True)

    done = run("export")
    assert done.returncode == 1, done.stderr
    assert [json.loads(x)["run_id"] for x in done.stdout.splitlines()] == ["r-1"]
    assert "cohort-unknown" in done.stderr and "r-2" in done.stderr
    assert done.stderr.strip().splitlines()[-1].startswith("exported 1, withheld 1")

    to_file = run("export", "--out", "records.ndjson", "--feature", "004-context-mode-36", "--since", "2026-10-06")
    assert (to_file.returncode, to_file.stdout) == (1, "")
    assert (proj / "records.ndjson").read_text() == done.stdout

    helped = run("export", "--help")
    assert helped.returncode == 0
    assert all(flag in helped.stdout for flag in ("--since", "--feature", "--out"))
    assert run("export", "--bogus").returncode == 2
    outside = run("export", cwd=tmp_path)
    assert (outside.returncode, outside.stdout) == (2, "")
