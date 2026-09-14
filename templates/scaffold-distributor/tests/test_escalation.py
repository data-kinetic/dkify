"""T253-T255 — escalation coordinator: retry success, exhaustion, [FAMLY]."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from dkd.agent.executor import ExecuteResult
from dkd.config import DistributorConfig
from dkd.escalation import EscalationResult, _patch_superseded_by, run_with_escalation
from dkd.registry import RegistryError
from dkd.tasks import Task

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def config_with_chain() -> DistributorConfig:
    raw = yaml.safe_load((REPO_ROOT / "templates" / "scaffold" / "distributor.yaml").read_text())
    return DistributorConfig.from_dict(raw)


def _task(**overrides: object) -> Task:
    base: dict[str, object] = {
        "task_id": "T100",
        "feature": "x",
        "kind": "code",
        "phase_label": "Phase 3 — User Story (P1)",
        "parallelizable": False,
        "description": "Implement a thing",
    }
    base.update(overrides)
    return Task(**base)  # type: ignore[arg-type]


def _init_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@e"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def test_invalid_chain_with_reviewer_alias_rejected() -> None:
    """FR-013 — config load rejects a reviewer alias appearing in any chain."""
    raw = yaml.safe_load((REPO_ROOT / "templates" / "scaffold" / "distributor.yaml").read_text())
    raw["escalation_chain"]["code"] = ["gpt-5.4-reviewer", "deepseek-pro"]
    with pytest.raises(RegistryError, match="review"):
        DistributorConfig.from_dict(raw)


def test_patch_superseded_by_round_trip(tmp_path: Path) -> None:
    """The coordinator's helper must rewrite the prior run's summary JSON."""
    runs = tmp_path / "runs"
    runs.mkdir()
    prior_id = "abc-prior"
    summary_path = runs / f"{prior_id}.json"
    summary_path.write_text(
        json.dumps({"run_id": prior_id, "outcome": "reviewer_rejected"}),
        encoding="utf-8",
    )
    _patch_superseded_by(runs, prior_run_id=prior_id, superseded_by="def-next")
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert data["superseded_by"] == "def-next"


def test_escalation_retries_on_retryable_outcome(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First attempt rejected, second attempt accepted: both records exist; the
    second's commit_sha is non-None; prior run record's superseded_by is set."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()

    sequence = iter(
        [
            ExecuteResult(
                run_id="r1-flash",
                run=_fake_run("r1-flash", "deepseek-flash", "reviewer_rejected"),
                outcome="reviewer_rejected",
                commit_sha=None,
                impl_decision=_fake_decision("deepseek-flash"),
                reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
            ),
            ExecuteResult(
                run_id="r2-qwen",
                run=_fake_run("r2-qwen", "qwen-coder-480b", "done"),
                outcome="done",
                commit_sha="deadbeef",
                impl_decision=_fake_decision("qwen-coder-480b"),
                reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
            ),
        ]
    )

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        result = next(sequence)
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        # Drop a per-run summary file so _patch_superseded_by can rewrite it later.
        (runs / f"{result.run_id}.json").write_text(
            json.dumps({"run_id": result.run_id}), encoding="utf-8"
        )
        return result

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)

    result = run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    assert isinstance(result, EscalationResult)
    assert result.final.outcome == "done"
    assert len(result.attempts) == 2
    assert result.attempts[0].outcome == "reviewer_rejected"
    assert result.attempts[1].outcome == "done"

    # Prior record's superseded_by has been patched to point at the success.
    prior = json.loads((runs_dir / "r1-flash.json").read_text(encoding="utf-8"))
    assert prior["superseded_by"] == "r2-qwen"


def test_escalation_exhausted_when_all_retries_fail(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If every chain entry fails, return exhausted=True and no commit."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()

    # The `code` chain in distributor.yaml is [flash, qwen-coder-480b, pro].
    # First attempt uses the static rule (flash on 002 defaults); chain retries
    # then walk qwen-coder-480b and deepseek-pro.
    aliases = ["deepseek-flash", "qwen-coder-480b", "deepseek-pro"]
    seq_iter = iter(aliases)

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        try:
            alias = next(seq_iter)
        except StopIteration:
            raise AssertionError("execute_task called more times than chain length")
        rid = f"r-{alias}"
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"{rid}.json").write_text(json.dumps({"run_id": rid}), encoding="utf-8")
        return ExecuteResult(
            run_id=rid,
            run=_fake_run(rid, alias, "reviewer_rejected"),
            outcome="reviewer_rejected",
            commit_sha=None,
            impl_decision=_fake_decision(alias),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        )

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)

    result = run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    assert result.exhausted is True
    assert len(result.attempts) == 3
    assert all(a.outcome == "reviewer_rejected" for a in result.attempts)
    assert result.final.commit_sha is None


def test_non_retryable_outcome_does_not_escalate(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sandbox_violation / conflict / budget_halt / reviewer_unavailable
    must NOT trigger a retry."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()

    calls: list[str] = []

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        calls.append("call")
        return ExecuteResult(
            run_id="r-only",
            run=_fake_run("r-only", "deepseek-flash", "sandbox_violation"),
            outcome="sandbox_violation",
            commit_sha=None,
            impl_decision=_fake_decision("deepseek-flash"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        )

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)

    result = run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    assert len(calls) == 1
    assert len(result.attempts) == 1
    assert result.final.outcome == "sandbox_violation"
    assert result.exhausted is False


# --- helpers ---


def _fake_run(run_id: str, alias: str, outcome: str) -> object:
    """Stub Run object for tests — only the fields the coordinator inspects."""
    from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now

    now = utc_now()
    return Run(
        run_id=run_id,
        task_id="T100",
        feature="x",
        model=ModelRef(alias=alias, id=f"v/{alias}", provider="nvidia"),
        started_at=now,
        ended_at=now,
        turns=1,
        tool_calls=[],
        tokens=TokenUsage(),
        files_touched=[],
        gates=[],
        outcome=outcome,  # type: ignore[arg-type]
    )


def _fake_decision(alias: str) -> object:
    from dkd.router import RouteDecision

    return RouteDecision(
        task_id="T100",
        alias=alias,
        predicate="kind",
        matched_value="code",
        explanation="test",
    )


# --- 003 additions: stuck_loop trigger + retry-with-prior-feedback ---


def test_stuck_loop_triggers_chain_progression(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T333 — when first attempt halts via stuck_loop, escalation progresses."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()

    sequence = iter([
        ExecuteResult(
            run_id="r1-stuck",
            run=_fake_run("r1-stuck", "deepseek-flash", "stuck_loop"),
            outcome="stuck_loop",
            commit_sha=None,
            impl_decision=_fake_decision("deepseek-flash"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
        ExecuteResult(
            run_id="r2-qwen",
            run=_fake_run("r2-qwen", "qwen-coder-480b", "done"),
            outcome="done",
            commit_sha="deadbeef",
            impl_decision=_fake_decision("qwen-coder-480b"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
    ])

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        result = next(sequence)
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"{result.run_id}.json").write_text(
            json.dumps({"run_id": result.run_id}), encoding="utf-8"
        )
        return result

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)

    result = run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    assert isinstance(result, EscalationResult)
    assert result.attempts[0].outcome == "stuck_loop"
    assert result.final.outcome == "done"


def test_retry_prompt_includes_prior_blockers(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T343 — second attempt's user prompt contains 'What went wrong on prior
    attempts' with the first attempt's blocker text."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()

    captured_prior_attempts: list[tuple] = []

    sequence = iter([
        # Attempt 1: reviewer_rejected with specific blockers
        _make_rejected_result(
            "r1-flash", "deepseek-flash",
            blockers=("HELLO.md is missing the trailing newline", "extra_blocker_2"),
        ),
        # Attempt 2: succeeds
        ExecuteResult(
            run_id="r2-qwen",
            run=_fake_run("r2-qwen", "qwen-coder-480b", "done"),
            outcome="done",
            commit_sha="aabbcc",
            impl_decision=_fake_decision("qwen-coder-480b"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
    ])

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        # Capture each attempt's prior_attempts for inspection
        captured_prior_attempts.append(kwargs.get("prior_attempts", ()))
        result = next(sequence)
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"{result.run_id}.json").write_text(
            json.dumps({"run_id": result.run_id}), encoding="utf-8"
        )
        return result

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)

    run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    # First attempt: empty prior_attempts (FR-014 — no section).
    assert captured_prior_attempts[0] == ()
    # Second attempt: one PriorAttemptSummary describing the first.
    assert len(captured_prior_attempts[1]) == 1
    p = captured_prior_attempts[1][0]
    assert p.attempt_index == 1
    assert p.alias == "deepseek-flash"
    assert p.outcome == "reviewer_rejected"
    # Blockers carried forward verbatim.
    assert "HELLO.md is missing the trailing newline" in p.blockers
    assert "extra_blocker_2" in p.blockers


def test_retry_prompt_omits_section_on_first_attempt(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T344 — first attempt has empty prior_attempts; user prompt MUST NOT
    contain the 'What went wrong' header."""
    from pathlib import Path as P

    from dkd.agent.loop import assemble_user_prompt

    out_first = assemble_user_prompt("do the thing", repo_root=P("/tmp/repo"))
    assert "What went wrong" not in out_first

    # And confirm the test scaffolding works on the actual coordinator path:
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()
    captured: list[tuple] = []
    sequence = iter([
        ExecuteResult(
            run_id="r1-only",
            run=_fake_run("r1-only", "deepseek-flash", "done"),
            outcome="done",
            commit_sha="aa",
            impl_decision=_fake_decision("deepseek-flash"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
    ])

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        captured.append(kwargs.get("prior_attempts", ()))
        result = next(sequence)
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"{result.run_id}.json").write_text(
            json.dumps({"run_id": result.run_id}), encoding="utf-8",
        )
        return result

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)
    run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    assert captured[0] == ()


def test_stuck_loop_attempt_summary_includes_top_error(
    config_with_chain: DistributorConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T345 — when prior outcome is stuck_loop, the next attempt's
    PriorAttemptSummary.top_error_pattern is populated."""
    repo = _init_repo(tmp_path)
    runs_dir = repo / "runs"
    runs_dir.mkdir()
    captured: list[tuple] = []

    sequence = iter([
        ExecuteResult(
            run_id="r1-stuck",
            run=_fake_run("r1-stuck", "deepseek-flash", "stuck_loop"),
            outcome="stuck_loop",
            commit_sha=None,
            impl_decision=_fake_decision("deepseek-flash"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
        ExecuteResult(
            run_id="r2-pro",
            run=_fake_run("r2-pro", "deepseek-pro", "done"),
            outcome="done",
            commit_sha="bb",
            impl_decision=_fake_decision("deepseek-pro"),
            reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
        ),
    ])

    def fake_execute_task(**kwargs: object) -> ExecuteResult:
        captured.append(kwargs.get("prior_attempts", ()))
        result = next(sequence)
        runs = kwargs["runs_dir"]
        assert isinstance(runs, Path)
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"{result.run_id}.json").write_text(
            json.dumps({"run_id": result.run_id}), encoding="utf-8",
        )
        return result

    monkeypatch.setattr("dkd.escalation.execute_task", fake_execute_task)
    run_with_escalation(
        task=_task(),
        config=config_with_chain,
        repo_root=repo,
        runs_dir=runs_dir,
        feature="x",
    )
    # Second attempt's prior summary references the stuck_loop attempt
    # with a populated top_error_pattern.
    assert len(captured[1]) == 1
    p = captured[1][0]
    assert p.outcome == "stuck_loop"
    assert p.top_error_pattern is not None


def _make_rejected_result(run_id: str, alias: str, *, blockers: tuple) -> ExecuteResult:
    """Helper — Run with a reviewer that rejected with given blockers."""
    from dkd.telemetry.schema import ModelRef, ReviewerVerdict, Run, TokenUsage, utc_now

    now = utc_now()
    return ExecuteResult(
        run_id=run_id,
        run=Run(
            run_id=run_id,
            task_id="T100",
            feature="x",
            model=ModelRef(alias=alias, id=f"v/{alias}", provider="nvidia"),
            started_at=now,
            ended_at=now,
            turns=3,
            tool_calls=[],
            tokens=TokenUsage(),
            files_touched=[],
            gates=[],
            outcome="reviewer_rejected",
            reviewer=ReviewerVerdict(
                model="gpt-5.4-reviewer",
                score=2,
                approved=False,
                blockers=list(blockers),
                nits=[],
            ),
        ),
        outcome="reviewer_rejected",
        commit_sha=None,
        impl_decision=_fake_decision(alias),
        reviewer_decision=_fake_decision("gpt-5.4-reviewer"),
    )
