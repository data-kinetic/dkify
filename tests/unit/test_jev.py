"""jev.py: modes (off never calls), verdict thresholds, diff budget, retry, jsonl logging,
coverage and kinds against recorded fake System One responses."""

from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path

import pytest

from dkify import cli, jev

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(root: Path, *args: str) -> None:
    import os
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env={**os.environ, **ENV})


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    for var in ("OPENROUTER_API_KEY", "DK_JEV_MODE", "DK_TASK_ID", "DK_FEATURE", "DK_PRE_SHA"):
        monkeypatch.delenv(var, raising=False)
    root = tmp_path / "repo"
    feature = root / ".dk" / "specs" / "001-auth"
    feature.mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (feature / "tasks.md").write_text(
        "## Phase 1 — Core\n"
        "- [ ] T001 [kind:code] Add the refresh endpoint (FR-001) — `src/refresh.py`\n"
        "- [ ] T002 Write docs for the endpoint — `docs/refresh.md`\n"
        "- [ ] T003 Configure CI lint job\n")
    (feature / "spec.md").write_text("- **FR-001**: Refresh tokens.\n- **FR-002**: Revoke tokens.\n")
    (root / "src").mkdir()
    (root / "src" / "old.py").write_text("x = 1\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    monkeypatch.chdir(root)
    return root


def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def fake_system_one(monkeypatch, noul: dict[str, float], completeness=("complete", 0.9), calls=None):
    """A recorded System One: answers every question; noul by question-name prefix."""
    def post(url, body, key, timeout):
        if calls is not None:
            calls.append(body)
        assert url.endswith("/v1/systemone") and key == "sk-test"
        answers = {}
        for name, q in body["questions"].items():
            if q["type"] == "noul":
                answers[name] = {"type": "noul", "noul": next((v for p, v in noul.items() if name.startswith(p)), 0.5)}
            else:
                answers[name] = {"type": "choice", "choice": completeness[0], "confidence": completeness[1],
                                 "probabilities": {completeness[0]: completeness[1]}}
        return {"model": "typesafe/jev-1.13", "usage": {"input_tokens": 1000, "output_tokens": 5}, "answers": answers}
    monkeypatch.setattr(jev, "_post", post)


def rows(project: Path) -> list[dict]:
    path = project / ".dk" / "runs" / "jev.jsonl"
    return [json.loads(l) for l in path.read_text().splitlines()] if path.is_file() else []


# ------------------------------------------------------------------ modes

def test_off_makes_no_network_call_even_with_a_key(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "off")
    no_network(monkeypatch)
    (project / "src" / "refresh.py").write_text("def refresh(): ...\n")
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0
    assert cli.main(["jev", "coverage", "--feature", "001"]) == 0
    assert cli.main(["jev", "kinds", "--feature", "001"]) == 0
    assert [r["skipped"] for r in rows(project)] == ["off", "off", "off"]


def test_auto_without_key_is_off(project, monkeypatch):
    no_network(monkeypatch)
    assert jev.settings(project)["mode"] == "off"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    assert jev.settings(project)["mode"] == "shadow"


def test_key_from_env_local(project, monkeypatch):
    (project / ".env.local").write_text("OPENROUTER_API_KEY='sk-file'\n")
    assert jev.api_key(project) == "sk-file"


def test_shadow_without_key_notices_once_and_exits_0(project, monkeypatch, capsys):
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    no_network(monkeypatch)
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0
    out = capsys.readouterr().out
    assert out.count("OPENROUTER_API_KEY") == 1
    assert rows(project)[-1]["skipped"] == "no_api_key"


def test_enforce_blocks_on_fail_only(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "enforce")
    (project / "src" / "refresh.py").write_text("def refresh():\n    raise NotImplementedError\n")
    fake_system_one(monkeypatch, {"implements": 0.9, "stub_": 0.95})
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 1
    fake_system_one(monkeypatch, {"implements": 0.5, "stub_": 0.1})       # uncertain
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    fake_system_one(monkeypatch, {"implements": 0.9, "stub_": 0.95})       # fail, but shadow
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0
    assert [r["verdict"] for r in rows(project)] == ["fail", "uncertain", "fail"]


def test_gate_logs_a_full_row(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    (project / "src" / "refresh.py").write_text("def refresh(t):\n    return t + 1\n")
    (project / "src" / "old.py").write_text("x = 2\n")                  # unlisted change
    calls: list = []
    fake_system_one(monkeypatch, {"implements": 0.95, "stub_": 0.05, "scope_": 0.9}, calls=calls)
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0
    [body] = calls
    assert body["model"] == "~typesafe/jev-latest"
    assert body["state"]["task"] == {"description": "Add the refresh endpoint (FR-001)", "files": ["src/refresh.py"]}
    listed = {c["path"]: c["listed_in_task"] for c in body["state"]["changes"].values()}
    assert listed == {"src/old.py": False, "src/refresh.py": True}
    assert set(body["questions"]) == {"implements", "completeness", "scope_F1", "stub_F1", "stub_F2"}
    row = rows(project)[-1]
    for key in ("ts", "kind", "feature", "task", "verdict", "scores", "model", "cost_estimate"):
        assert key in row
    assert row["verdict"] == "pass" and row["feature"] == "001-auth" and row["task"] == "T001"
    assert row["cost_estimate"] == pytest.approx(1000 * jev.PRICE_PER_INPUT_TOKEN)


def test_gate_skips_are_logged(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    no_network(monkeypatch)
    assert cli.main(["jev", "gate", "--task", "T001", "--feature", "001"]) == 0       # no diff
    assert cli.main(["jev", "gate", "--task", "T999", "--feature", "001"]) == 0
    assert cli.main(["jev", "gate", "--feature", "001"]) == 0
    assert [r["skipped"] for r in rows(project)] == ["no_reviewable_diff", "task_not_found", "no_task_context"]


def test_excluded_paths_are_not_reviewed(project):
    diff = ("diff --git a/.dk/x b/.dk/x\n+a\n"
            "diff --git a/pnpm-lock.yaml b/pnpm-lock.yaml\n+b\n"
            "diff --git a/app.min.js b/app.min.js\n+c\n"
            "diff --git a/.dk/specs/f/notes.md b/.dk/specs/f/notes.md\n+d\n"
            "diff --git a/src/a.py b/src/a.py\n+e\n")
    kept = [p for p, _ in jev.reviewable_files(diff, [".dk/specs/f/notes.md"])]
    assert kept == [".dk/specs/f/notes.md", "src/a.py"]


# ------------------------------------------------------------------ verdict table

def answers(implements, completeness="complete", conf=0.9, stub=None, scope=None):
    a = {"implements": {"noul": implements}, "completeness": {"choice": completeness, "confidence": conf}}
    if stub is not None:
        a["stub_F1"] = {"noul": stub}
    if scope is not None:
        a["scope_F2"] = {"noul": scope}
    return a


CHANGES = {"F1": {"path": "src/a.py"}, "F2": {"path": "src/b.py"}}


@pytest.mark.parametrize("given,verdict", [
    (answers(0.95, stub=0.1, scope=0.9), "pass"),
    (answers(0.10), "fail"),                                   # below implements_fail
    (answers(0.10, "partial", 0.70), "uncertain"),             # confidently partial: not a fail
    (answers(0.10, "partial", 0.50), "fail"),                  # partial but unsure
    (answers(0.15), "uncertain"),                              # at implements_fail
    (answers(0.79), "uncertain"),                              # below implements_pass
    (answers(0.80), "pass"),
    (answers(0.95, stub=0.29), "pass"),
    (answers(0.95, stub=0.30), "uncertain"),                   # stub_flag
    (answers(0.95, stub=0.85), "fail"),                        # stub_fail
    (answers(0.95, scope=0.29), "uncertain"),                  # scope_out
    (answers(0.95, scope=0.30), "pass"),                       # unclear -> note only
    (answers(0.95, "complete", 0.59), "uncertain"),            # completeness_conf
    (answers(0.95, "partial", 0.9), "uncertain"),
])
def test_thresholds(given, verdict):
    assert jev.decide(given, CHANGES)["verdict"] == verdict


def test_unclear_scope_is_a_note():
    result = jev.decide(answers(0.95, scope=0.5), CHANGES)
    assert result["verdict"] == "pass" and result["notes"] == ["unlisted, relation unclear: src/b.py"]


def test_threshold_values_are_ported_exactly():
    assert jev.THRESHOLDS == {"implements_fail": 0.15, "implements_pass": 0.80, "scope_out": 0.30,
                              "scope_in": 0.70, "stub_flag": 0.30, "stub_fail": 0.85, "completeness_conf": 0.60}
    assert (jev.MAX_DIFF_CHARS, jev.RETRY_DIFF_CHARS) == (40_000, 10_000)


# ------------------------------------------------------------------ budgets

def big_diff(n_files=3, lines=4000):
    return "".join(f"diff --git a/src/f{i}.py b/src/f{i}.py\n--- a/src/f{i}.py\n+++ b/src/f{i}.py\n@@ -0,0 +1 @@\n"
                   + "".join(f"+line {j} of file {i}\n" for j in range(lines)) for i in range(n_files))


def test_diff_budget_cuts_head_and_tail_per_file():
    files = jev.reviewable_files(big_diff(), [])
    state, truncated = jev.build_state("task", [], files)
    assert truncated and state["note"] == jev.ELIDED_NOTE
    assert jev.diff_chars(state) <= jev.MAX_DIFF_CHARS
    for i, change in enumerate(state["changes"].values()):
        body = change["diff"]
        assert body.startswith(f"diff --git a/src/f{i}.py")
        assert "chars of this file elided for the Jev context budget" in body
        assert f"+line 0 of file {i}" in body and f"+line 3999 of file {i}" in body


def test_small_diff_is_untouched():
    files = jev.reviewable_files(big_diff(1, 10), [])
    state, truncated = jev.build_state("task", [], files)
    assert not truncated and "note" not in state


def test_too_large_retries_once_then_skips(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "enforce")
    seen: list[int] = []

    def post(url, body, key, timeout):
        seen.append(sum(len(c["diff"]) for c in body["state"]["changes"].values()))
        raise jev.JevHTTPError(400, '{"detail":{"error_type":"max_tokens_exceeded"}}')

    monkeypatch.setattr(jev, "_post", post)
    st = jev.settings(project)
    files_diff = big_diff()
    assert jev.run_gate(project, st, task_id="T001", feature="001-auth", description="d",
                        listed=[], diff=files_diff) == 0             # on_error open
    assert len(seen) == 2 and seen[1] <= jev.RETRY_DIFF_CHARS < seen[0]
    row = rows(project)[-1]
    assert row["verdict"] == "skipped_too_large" and row["retried"] is True


def test_retry_succeeds_at_the_smaller_budget(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    state = {"n": 0}
    good = []
    fake_system_one(monkeypatch, {"implements": 0.9, "stub_": 0.0, "scope_": 0.9}, calls=good)
    ok_post = jev._post

    def post(url, body, key, timeout):
        state["n"] += 1
        if state["n"] == 1:
            raise jev.JevHTTPError(400, "max_tokens_exceeded")
        return ok_post(url, body, key, timeout)

    monkeypatch.setattr(jev, "_post", post)
    assert jev.run_gate(project, jev.settings(project), task_id="T001", feature="001-auth", description="d",
                        listed=[], diff=big_diff()) == 0
    assert rows(project)[-1]["retried"] is True and rows(project)[-1]["verdict"] == "pass"


def test_outage_fails_open_or_blocks(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "enforce")

    def post(url, body, key, timeout):
        raise jev.JevHTTPError(401, "bad key")

    monkeypatch.setattr(jev, "_post", post)
    args = dict(task_id="T001", feature="f", description="d", listed=[], diff=big_diff(1, 3))
    assert jev.run_gate(project, jev.settings(project), **args) == 0
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    assert jev.run_gate(project, jev.settings(project), **args) == 1
    assert rows(project)[-1]["verdict"] == "error"


def test_not_found_falls_back_to_fallback_model(monkeypatch):
    models = []

    def post(url, body, key, timeout):
        models.append(body["model"])
        if body["model"] == jev.DEFAULT_MODEL:
            raise jev.JevHTTPError(404, "no such model")
        return {"model": body["model"], "usage": {"input_tokens": 1}, "answers": {"q": {"type": "noul", "noul": 0.4}}}

    monkeypatch.setattr(jev, "_post", post)
    out = jev._system_one({}, {"q": {"type": "noul"}}, jev.DEFAULT_MODEL, key="k", fallback_model=jev.FALLBACK_MODEL)
    assert models == [jev.DEFAULT_MODEL, jev.FALLBACK_MODEL] and out["model"] == jev.FALLBACK_MODEL


def test_transport_wire_shape(monkeypatch):
    captured = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"model": "m", "usage": {"input_tokens": 7},
                               "answers": {"q": {"type": "noul", "noul": 0.9}}}).encode()

    def urlopen(request, timeout):
        captured.update(url=request.full_url, headers=dict(request.header_items()), body=json.loads(request.data))
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    out = jev._system_one({"s": 1}, {"q": {"type": "noul"}}, "mdl", key="sk-x")
    assert captured["url"] == "https://openrouter.ai/api/v1/systemone"
    assert captured["headers"]["Authorization"] == "Bearer sk-x"
    assert captured["body"] == {"state": {"s": 1}, "model": "mdl", "questions": {"q": {"type": "noul"}}}
    assert out["input_tokens"] == 7


# ------------------------------------------------------------------ planning

def test_strip_refs_hides_the_answer():
    assert jev.strip_refs("Add refresh (FR-001, FR-002) — `a.py`") == "Add refresh — `a.py`"
    assert jev.declared_refs("covers FR-001–FR-003 and SC-02") == ["FR-001", "FR-002", "FR-003", "SC-02"]
    assert jev.coverage_status(0.49) == "gap" and jev.coverage_status(0.5) == "weak"
    assert jev.coverage_status(0.69) == "weak" and jev.coverage_status(0.7) == "covered"


def test_coverage_end_to_end(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    calls = []

    def post(url, body, key, timeout):
        calls.append(body)
        rendered = json.dumps(body["state"])
        assert "FR-001" not in json.dumps(body["state"]["rows"]) and "[kind:" not in rendered
        answers = {}
        for name, q in body["questions"].items():
            if name.startswith("where_"):
                answers[name] = {"type": "choice", "choice": "T001", "confidence": 0.8,
                                 "probabilities": {"T001": 0.8, "T002": 0.15, "T003": 0.05}}
            else:
                good = name in ("pair_FR-001_T001",)
                answers[name] = {"type": "noul", "noul": 0.9 if good else (0.6 if name == "pair_FR-002_T001" else 0.1)}
        return {"model": "typesafe/jev-1.13", "usage": {"input_tokens": 500}, "answers": answers}

    monkeypatch.setattr(jev, "_post", post)
    assert cli.main(["jev", "coverage", "--feature", "001"]) == 0
    doc = json.loads((project / ".dk" / "specs" / "001-auth" / "coverage.jev.json").read_text())
    assert doc["requirements"]["FR-001"]["status"] == "covered"
    assert doc["requirements"]["FR-002"]["status"] == "weak"
    assert doc["summary"]["uncited"] == ["FR-002"]
    assert len(calls) == 2                      # where batch + pair batch
    assert rows(project)[-1]["kind"] == "coverage"


def test_kinds_only_trusts_high_confidence_and_caches(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "shadow")
    calls = []

    def post(url, body, key, timeout):
        calls.append(body)
        conf = {"T002": 0.95, "T003": 0.6}
        return {"model": "m", "usage": {"input_tokens": 100},
                "answers": {k: {"type": "choice", "choice": "docs" if k == "T002" else "setup", "confidence": conf[k]}
                            for k in body["questions"]}}

    monkeypatch.setattr(jev, "_post", post)
    assert cli.main(["jev", "kinds", "--feature", "001"]) == 0
    assert set(calls[0]["questions"]) == {"T002", "T003"}          # T001 has [kind:]
    doc = json.loads((project / ".dk" / "specs" / "001-auth" / "kinds.jev.json").read_text())
    assert doc["kinds"]["T002"] == {"kind": "docs", "confidence": 0.95, "use": True}
    assert doc["kinds"]["T003"]["use"] is False
    assert cli.main(["jev", "kinds", "--feature", "001"]) == 0
    assert len(calls) == 1                                          # cached by tasks.md hash


def test_planning_budget_guard_never_fails(project, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setenv("DK_JEV_MODE", "enforce")
    no_network(monkeypatch)
    assert cli.main(["jev", "coverage", "--feature", "001", "--max-usd", "0"]) == 0
    assert rows(project)[-1]["skipped"] == "over_budget"
