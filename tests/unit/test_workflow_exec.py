"""`dkify workflow run`: the dispatch, the record, and the dry run — no model call anywhere."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from dkify import __version__, cli, gitsrc, install, lock

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "agents" / "agent.py"
STEPS = Path(__file__).resolve().parents[1] / "fixtures" / "steps"
CONFIG = """agents = ["omp"]

[lanes.fast]
omp = "fast-model"

[lanes.mid]
omp = "mid-model"
"""


def path_with(monkeypatch: pytest.MonkeyPatch, bindir: Path) -> None:
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}")


def agent_bin(tmp_path: Path, *names: str) -> Path:
    """A bin directory holding the fake agent under each of `names`."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in names:
        target = bindir / name
        shutil.copy2(FIXTURE, target)
        target.chmod(0o755)
    return bindir


def root_with(tmp_path: Path, gates: tuple[str, ...] = ("true", "true"),
              on_failure: str = "stop", config: str = CONFIG, minutes: float = 5,
              kinds: tuple[str | None, ...] | None = None,
              inputs: tuple[str, ...] = ()) -> Path:
    root = tmp_path / "app"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text(config)
    kinds = kinds or (None,) * len(gates)
    steps = "".join(
        f"  - id: step-{index}\n"
        "    agent: fast\n"
        + (f"    kind: {name}\n" if name else "")
        + f"    task: do step {index}\n"
        f"    inputs: {json.dumps(list(inputs))}\n"
        f"    gate: {json.dumps(gate)}\n"
        f"    on_failure: {on_failure}\n"
        "    budget:\n"
        f"      minutes: {minutes}\n"
        for index, (gate, name) in enumerate(zip(gates, kinds, strict=True), 1))
    (root / "workflow.yaml").write_text(f"name: demo\nversion: 0.1.0\nsteps:\n{steps}")
    return root


def record(root: Path) -> dict:
    [file] = root.glob(".dk/runs/*/workflow.json")
    return json.loads(file.read_text())


def calls(path: Path) -> list[list[str]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_step_is_dispatched_once_and_recorded(tmp_path, monkeypatch):
    root = root_with(tmp_path)
    log = tmp_path / "argv.jsonl"
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_RECORD", str(log))
    assert cli.main(["workflow", "run", str(root)]) == 0
    run = record(root)
    assert [(row["step"], row["state"], row["exit"]) for row in run["steps"]] == [
        ("step-1", "ran", 0), ("step-2", "ran", 0)]
    assert [(row["agent"], row["model"], row["kind"], row["attempts"], row["reason"])
            for row in run["steps"]] == [
        ("omp", "fast-model", None, 1, None), ("omp", "fast-model", None, 1, None)]
    assert all(row["seconds"] >= 0 for row in run["steps"])
    assert run["executor"]["dkify"] == __version__
    assert [call[2] for call in calls(log)] == ["do step 1", "do step 2"]


def test_a_failed_gate_fails_the_step_and_stops_the_run(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true", "exit 1", "true"))
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    rows = record(root)["steps"]
    assert [(row["step"], row["state"], row["reason"]) for row in rows] == [
        ("step-1", "ran", None), ("step-2", "failed", "gate"), ("step-3", "skipped", None)]
    assert rows[1]["exit"] == 1
    assert (rows[2]["attempts"], rows[2]["exit"], rows[2]["agent"]) == (0, None, "omp")


def test_a_failing_agent_fails_the_step_without_its_gate(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true",))
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_EXIT", "2")
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["exit"], row["reason"]) == ("failed", 2, "runner")


def test_the_dry_run_prints_the_plan_and_writes_nothing(tmp_path, monkeypatch, capsys):
    root = root_with(tmp_path)
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "1. step-1 — fast/omp (fast-model) — task do step 1 — gate true" in out
    assert not (root / ".dk" / "runs").exists()


def test_the_stub_calls_no_agent(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true", "exit 1"))
    log = tmp_path / "argv.jsonl"
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_RECORD", str(log))
    assert cli.main(["workflow", "run", str(root), "--stub"]) == 1
    assert calls(log) == []
    assert [row["state"] for row in record(root)["steps"]] == ["ran", "failed"]


def test_a_refused_plan_writes_no_record(tmp_path, monkeypatch):
    root = root_with(tmp_path, config='agents = ["codex"]\n')  # codex ships no lane model
    path_with(monkeypatch, agent_bin(tmp_path, "codex"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert not (root / ".dk" / "runs").exists()


def test_a_slow_agent_breaches_its_budget(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true",), minutes=0.02)
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    monkeypatch.setenv("AGENT_SLEEP", "5")
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["reason"]) == ("failed", "budget")
    assert row["seconds"] < 5


def test_a_slow_gate_breaches_its_budget(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("sleep 5",), minutes=0.02)
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["reason"]) == ("failed", "budget")
    assert row["seconds"] < 5


def test_continue_runs_every_step_and_the_run_still_fails(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("exit 1", "true"), on_failure="continue")
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert [row["state"] for row in record(root)["steps"]] == ["failed", "ran"]


def test_a_retry_that_keeps_failing_stops_the_run(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("exit 1", "true"), on_failure="retry")
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 1
    rows = record(root)["steps"]
    assert (rows[0]["state"], rows[0]["attempts"], rows[0]["reason"]) == ("failed", 2, "gate")
    assert rows[1]["state"] == "skipped"


def test_a_retry_that_passes_is_recorded_as_two_attempts(tmp_path, monkeypatch):
    once = "test -e once || { touch once; exit 1; }"
    root = root_with(tmp_path, (once,), on_failure="retry")
    path_with(monkeypatch, agent_bin(tmp_path, "omp"))
    assert cli.main(["workflow", "run", str(root)]) == 0
    [row] = record(root)["steps"]
    assert (row["state"], row["attempts"], row["reason"]) == ("ran", 2, None)


def test_a_missing_agent_binary_fails_before_the_first_step(tmp_path, monkeypatch, capsys):
    root = root_with(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert 'step "step-1": lane "fast" runs omp, which is not on PATH' in capsys.readouterr().out
    assert not (root / ".dk" / "runs").exists()


def test_the_dry_run_refuses_a_missing_runner_too(tmp_path, monkeypatch):
    root = root_with(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert cli.main(["workflow", "run", str(root), "--dry-run"]) == 1
    assert not (root / ".dk" / "runs").exists()


def test_an_uninstalled_kind_fails_before_the_first_dispatch(tmp_path, capsys):
    root = root_with(tmp_path, ("true",), kinds=("qbo.reconcile",))
    assert cli.main(["workflow", "run", str(root)]) == 1
    out = capsys.readouterr().out
    assert 'step "step-1": no installed plugin declares kind "qbo.reconcile"' in out
    assert not (root / ".dk" / "runs").exists()


def test_an_unreadable_plugin_fails_before_the_first_dispatch(tmp_path, capsys):
    from dkify import lock

    root = root_with(tmp_path, ("true",), kinds=("demo.echo",))
    lock.write(root, {"demo": lock.row("plugin", "local", "demo", "0.1.0", "e" * 40,
                                       "sha256:" + "0" * 64)})
    assert cli.main(["workflow", "run", str(root)]) == 1
    assert "plugin demo is not in this machine's cache" in capsys.readouterr().out
    assert not (root / ".dk" / "runs").exists()


def install_demo(root: Path) -> None:
    """`demo`'s kinds in this machine's cache and the project's lock: no network, no installer."""
    sha = "f" * 40
    files = [gitsrc.TreeFile(rel, data) for rel, data in gitsrc.dir_files(STEPS)]
    _cache, digest = gitsrc.store("demo", sha, files, {"kind": "plugin"})
    lock.write(root, {"demo": lock.row("plugin", "local", "demo", "0.1.0", sha, digest)})


def test_a_kind_step_runs_and_the_record_holds_no_payload(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true",), kinds=("demo.echo",), inputs=("text=secret-42",))
    install_demo(root)
    seen = {}

    def fake(project_, name, args, *, stdin=None, timeout=None, kind=None):
        seen.update(name=name, kind=kind, stdin=stdin)
        return 0, '{"echoed": "secret-42"}'

    monkeypatch.setattr(install, "plugin_exec", fake)
    assert cli.main(["workflow", "run", str(root)]) == 0
    [row] = record(root)["steps"]
    assert (row["kind"], row["state"], row["reason"], row["attempts"]) == (
        "demo.echo", "ran", None, 1)
    assert (seen["name"], seen["kind"]) == ("demo", "echo")
    assert json.loads(seen["stdin"]) == {"text": "secret-42"}
    [file] = root.glob(".dk/runs/*/workflow.json")
    assert "secret-42" not in file.read_text()


def test_a_kind_result_that_breaks_its_schema_fails_the_step(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("true",), kinds=("demo.mismatch",))
    install_demo(root)
    monkeypatch.setattr(install, "plugin_exec", lambda *a, **k: (0, '{"count": "not a number"}'))
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["reason"], row["kind"]) == ("failed", "output", "demo.mismatch")


def test_a_kind_step_still_runs_its_gate(tmp_path, monkeypatch):
    root = root_with(tmp_path, ("exit 1",), kinds=("demo.echo",), inputs=("text=hi",))
    install_demo(root)
    monkeypatch.setattr(install, "plugin_exec", lambda *a, **k: (0, '{"echoed": "hi"}'))
    assert cli.main(["workflow", "run", str(root)]) == 1
    [row] = record(root)["steps"]
    assert (row["state"], row["reason"], row["exit"]) == ("failed", "gate", 1)


def test_resume_never_replays_completed_or_uncertain_work(tmp_path):
    root = root_with(tmp_path, ("echo first >> effects", "echo second >> effects"))
    args = ["workflow", "run", str(root), "--stub"]
    assert cli.main(args) == 0
    prior = record(root)
    resume = args + ["--resume", prior["run_id"]]
    assert cli.main(resume) == 0
    assert (root / "effects").read_text() == "first\nsecond\n"
    path = root / ".dk/runs" / prior["run_id"] / "workflow.json"
    prior["steps"].pop()
    prior["in_flight"] = {"step": "step-2", "attempt": 1}
    path.write_text(json.dumps(prior))
    assert cli.main(resume) != 0
    assert (root / "effects").read_text() == "first\nsecond\n"
    prior["in_flight"] = None
    path.write_text(json.dumps(prior))
    (root / "effects").write_text("first\n")
    assert cli.main(resume) == 0
    assert (root / "effects").read_text() == "first\nsecond\n"
    path = root / "workflow.yaml"
    path.write_text(path.read_text().replace("echo first", "echo other"))
    assert cli.main(resume) != 0


def test_expired_step_budget_never_starts_a_retry(tmp_path):
    root = root_with(tmp_path, ("echo ran >> effects && sleep 2",), on_failure="retry", minutes=0.01)
    assert cli.main(["workflow", "run", str(root), "--stub"]) == 1
    assert (root / "effects").read_text() == "ran\n"
    assert record(root)["steps"][0]["attempts"] == 1
