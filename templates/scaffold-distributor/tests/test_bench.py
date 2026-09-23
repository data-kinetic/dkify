"""T085 — bench harness: case loader, runner outcome classification, matrix shape."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dkd.bench.matrix import render_matrix_md, write_matrix
from dkd.bench.runner import BenchCellResult, _is_runnable, _run_checks, run_case
from dkd.bench.suite import BenchSuiteError, load_case, load_suite
from dkd.config import Sandbox
from dkd.registry import ModelAlias
from dkd.telemetry.schema import TokenUsage

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(
    not (REPO_ROOT / ".dk" / "bench" / "cases").is_dir(),
    reason="needs a benchmark corpus at .dk/bench/cases/ — dkify ships none, so this asserts "
           "the originating deployment's own six cases",
)
def test_load_real_six_cases() -> None:
    cases = load_suite(REPO_ROOT / ".dk" / "bench" / "cases")
    ids = sorted(c.id for c in cases)
    assert ids == [
        "001-add-validator",
        "002-fix-bug-off-by-one",
        "003-refactor-extract-fn",
        "004-add-failing-test-then-fix",
        "005-large-context-rename",
        "006-doc-rewrite",
    ]
    for c in cases:
        assert c.budget.max_turns >= 1
        assert c.success
        assert c.initial_tree.is_dir()


def test_missing_case_yaml_raises(tmp_path: Path) -> None:
    case_dir = tmp_path / "X"
    case_dir.mkdir()
    with pytest.raises(BenchSuiteError):
        load_case(case_dir)


def test_run_checks_pass(tmp_path: Path) -> None:
    from dkd.bench.suite import SuccessCheck

    outcome, _ = _run_checks((SuccessCheck(cmd="true", must_exit=0),), tmp_path)
    assert outcome == "pass"


def test_run_checks_fail(tmp_path: Path) -> None:
    from dkd.bench.suite import SuccessCheck

    outcome, _ = _run_checks((SuccessCheck(cmd="false", must_exit=0),), tmp_path)
    assert outcome == "fail"


def test_run_checks_partial(tmp_path: Path) -> None:
    from dkd.bench.suite import SuccessCheck

    outcome, _ = _run_checks(
        (
            SuccessCheck(cmd="true", must_exit=0),
            SuccessCheck(cmd="false", must_exit=0),
        ),
        tmp_path,
    )
    assert outcome == "partial"


def test_is_runnable_detects_missing_command() -> None:
    from dkd.bench.suite import SuccessCheck

    runnable, _ = _is_runnable(
        (SuccessCheck(cmd="this-command-does-not-exist-anywhere x y", must_exit=0),)
    )
    assert runnable is False


def test_render_matrix_md_shape() -> None:
    cells = [
        BenchCellResult(
            case_id="001",
            model_alias="alpha",
            outcome="pass",
            latency_s=10.0,
            tokens=TokenUsage(prompt=100, completion=50, total=150),
            transcript_path="",
            worktree_path="",
        ),
        BenchCellResult(
            case_id="002",
            model_alias="alpha",
            outcome="fail",
            latency_s=20.0,
            tokens=TokenUsage(prompt=200, completion=100, total=300),
            transcript_path="",
            worktree_path="",
        ),
        BenchCellResult(
            case_id="001",
            model_alias="beta",
            outcome="partial",
            latency_s=30.0,
            tokens=TokenUsage(prompt=300, completion=200, total=500),
            transcript_path="",
            worktree_path="",
        ),
    ]
    md = render_matrix_md(cells)
    assert "| `alpha` |" in md
    assert "| `beta` |" in md
    assert "✓" in md  # pass
    assert "✗" in md  # fail
    assert "~" in md  # partial
    # alpha: 1/2 pass = 50%
    assert "50%" in md
    # beta: 0/1 (partial isn't pass) = 0%
    assert "0%" in md


def test_write_matrix_creates_files(tmp_path: Path) -> None:
    cell = BenchCellResult(
        case_id="001",
        model_alias="x",
        outcome="pass",
        latency_s=1.0,
        tokens=TokenUsage(),
        transcript_path="",
        worktree_path="",
    )
    md_path, json_path = write_matrix(tmp_path, [cell])
    assert md_path.is_file()
    assert json_path.is_file()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data[0]["case_id"] == "001"


def test_run_case_handles_unrunnable(tmp_path: Path) -> None:
    """If success_checks reference a missing binary, outcome should be unrunnable."""
    from dkd.bench.suite import BenchCase, CaseBudget, SuccessCheck

    initial = tmp_path / "initial"
    initial.mkdir()
    (initial / "x.txt").write_text("hi", encoding="utf-8")
    case = BenchCase(
        id="999-test",
        kind="code",
        prompt="do nothing",
        allowed_paths=("x.txt",),
        success=(SuccessCheck(cmd="this-binary-does-not-exist arg", must_exit=0),),
        budget=CaseBudget(max_turns=1, max_seconds=10),
        initial_tree=initial,
    )
    model = ModelAlias(
        alias="m",
        provider="nvidia",
        id="m/m",
        thinking=False,
        ctx=8192,
        tags=("code", "family:m"),
    )

    # Build a minimal config the runner needs.
    class _FakeReg:
        def provider(self, name: str) -> object:
            raise AssertionError("should not be reached for unrunnable case")

    class _FakeCfg:
        registry = _FakeReg()
        sandbox = Sandbox(denylist_patterns=())

    cell = run_case(
        case=case,
        model=model,
        config=_FakeCfg(),  # type: ignore[arg-type]
        bench_root=tmp_path / "bench",
        runs_subdir=tmp_path / "bench" / "transcripts",
    )
    assert cell.outcome == "unrunnable"
    assert "this-binary-does-not-exist" in cell.detail


class _StatusError(Exception):
    def __init__(self, status_code: int, message: str = "x") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def test_run_case_retries_a_rate_limit_on_the_same_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Item 8 fold-in (fix round 1): bench's own client also retries transient failures,
    with the SDK's hidden retries off, same as the worker adapter."""
    from types import SimpleNamespace

    import dkd.bench.runner as runner_mod
    from dkd.agent.loop import LoopResult
    from dkd.bench.suite import BenchCase, CaseBudget, SuccessCheck

    initial = tmp_path / "initial"
    initial.mkdir()
    (initial / "x.txt").write_text("hi", encoding="utf-8")
    case = BenchCase(
        id="998-test",
        kind="code",
        prompt="do nothing",
        allowed_paths=("x.txt",),
        success=(SuccessCheck(cmd="true", must_exit=0),),
        budget=CaseBudget(max_turns=1, max_seconds=10),
        initial_tree=initial,
    )
    model = ModelAlias(
        alias="m", provider="nvidia", id="m/m", thinking=False, ctx=8192,
        tags=("code", "family:m"),
    )

    class _FakeReg:
        def provider(self, name: str) -> object:
            return object()

    class _FakeCfg:
        registry = _FakeReg()
        sandbox = Sandbox(denylist_patterns=())
        policy = SimpleNamespace(retry=None, budget_usd_per_run=None)

    models: list[str] = []

    def create(**kwargs):
        models.append(kwargs["model"])
        if len(models) < 2:
            raise _StatusError(429, "slow down")
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def loop(**kwargs):
        kwargs["client"].chat.completions.create(
            model=kwargs["model"].id, messages=[{"role": "user", "content": "hi"}], max_tokens=10)
        return LoopResult(1, [], TokenUsage(), "", True)

    monkeypatch.setattr(runner_mod, "_client_for", lambda *a: fake)
    monkeypatch.setattr(runner_mod, "run_loop", loop)
    monkeypatch.setattr("dkd.retry.time.sleep", lambda s: None)

    cell = run_case(
        case=case,
        model=model,
        config=_FakeCfg(),  # type: ignore[arg-type]
        bench_root=tmp_path / "bench",
        runs_subdir=tmp_path / "bench" / "transcripts",
    )
    assert cell.outcome == "pass", cell.detail
    assert len(models) == 2
    assert len(set(models)) == 1
