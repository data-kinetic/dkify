"""`task verify` runs Jev in-process after the gates (plan §4.5/§4.6): the verdict is the
attempt's `jev` field, jev.jsonl carries the run_id `report review` joins on, and in enforce
mode a `fail` turns green into red. A recorded System One stands in for OpenRouter."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from dkify import cli, emit, jev, report

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
TASKS = "## Phase 1 — Core\n- [ ] T001 Add the refresh endpoint — `src/refresh.py`\n"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True,
                          env={**os.environ, **ENV}).stdout.strip()


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    for var in ("DK_JEV_MODE", "DK_JEV_ON_ERROR", "DKIFY_WAVE", "DKIFY_SWARM_RUN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "repo"
    (root / ".dk" / "specs" / "001-auth").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text(
        'agents = ["claude"]\n[gates]\npreset = "none"\nextra = [{ name = "ok", run = "true" }]\n')
    (root / ".dk" / "specs" / "001-auth" / "tasks.md").write_text(TASKS)
    (root / ".gitignore").write_text(".dk/runs/\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    monkeypatch.chdir(root)
    emit.configure(json_mode=False, project=root)
    return root


def fake_jev(monkeypatch, implements: float, stub: float = 0.0) -> None:
    def post(url, body, key, timeout):
        answers = {}
        for name, q in body["questions"].items():
            if q["type"] == "noul":
                answers[name] = {"type": "noul", "noul": implements if name == "implements"
                                 else stub if name.startswith("stub_") else 0.9}
            else:
                answers[name] = {"type": "choice", "choice": "complete", "confidence": 0.9, "probabilities": {}}
        return {"model": "typesafe/jev-1.13", "usage": {"input_tokens": 100, "output_tokens": 1}, "answers": answers}
    monkeypatch.setattr(jev, "_post", post)


def attempts(root: Path) -> list[dict]:
    return [json.loads(l) for l in (root / ".dk/runs/tasks.jsonl").read_text().splitlines()]


def test_shadow_verdict_is_recorded_on_the_attempt(project: Path, monkeypatch) -> None:
    fake_jev(monkeypatch, implements=0.95, stub=0.5)
    (project / ".dk" / "config.toml").write_text((project / ".dk" / "config.toml").read_text() + '[jev]\nmode = "shadow"\n')
    assert cli.main(["task", "begin", "T001", "--feature", "001"]) == 0
    (project / "src").mkdir()
    (project / "src" / "refresh.py").write_text("def refresh():\n    return 1\n")
    assert cli.main(["task", "verify", "T001"]) == 0
    [line] = attempts(project)
    assert line["outcome"] == "done"
    assert line["jev"]["mode"] == "shadow" and line["jev"]["verdict"] == "uncertain"
    assert line["jev"]["implements"] == 0.95 and line["jev"]["flags"] == ["stub:src/refresh.py"]
    [row] = [r for r in report.read_jsonl(project / ".dk/runs/jev.jsonl") if r.get("kind") == "gate"]
    assert row["run_id"] == line["run_id"] and row["flags"] == ["stub:src/refresh.py"]
    review = report.review(project, "001-auth")
    assert review["jev"]["judged"] == 1 and review["jev"]["flagged_but_gates_green"][0]["task"] == "T001"


def test_enforce_fail_turns_green_red(project: Path, monkeypatch) -> None:
    fake_jev(monkeypatch, implements=0.05)
    (project / ".dk" / "config.toml").write_text((project / ".dk" / "config.toml").read_text() + '[jev]\nmode = "enforce"\n')
    before = git(project, "rev-parse", "HEAD")
    assert cli.main(["task", "begin", "T001", "--feature", "001"]) == 0
    (project / "src").mkdir()
    (project / "src" / "refresh.py").write_text("pass\n")
    assert cli.main(["task", "verify", "T001"]) == 1
    [line] = attempts(project)
    assert line["outcome"] == "gate_failed" and line["failure"] == "jev"
    assert line["jev"]["verdict"] == "fail" and line["gates"][-1]["name"] == "jev"
    assert git(project, "rev-parse", "HEAD") == before and not (project / "src" / "refresh.py").exists()


def test_off_never_calls_jev(project: Path, monkeypatch) -> None:
    monkeypatch.setenv("DK_JEV_MODE", "off")

    def refuse(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(jev, "_post", refuse)
    assert cli.main(["task", "begin", "T001", "--feature", "001"]) == 0
    (project / "src").mkdir()
    (project / "src" / "refresh.py").write_text("x = 1\n")
    assert cli.main(["task", "verify", "T001"]) == 0
    assert "jev" not in attempts(project)[0]
