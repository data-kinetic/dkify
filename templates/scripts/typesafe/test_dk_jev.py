"""Tests for dk_jev's pure logic. No network: Jev is replaced by a fake client.

Run: uv run --no-project --with pytest --with 'typesafe-sdk>=0.7.1' pytest -q .dk/scripts/typesafe
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import dk_jev

TASKS_MD = """\
# Tasks

## Phase 1: Setup

- [x] T001 Create package scaffold — `pyproject.toml`, `src/probe/__init__.py`

## Phase 3: User Story 1

- [ ] T004 [P] [US1] [needs:T001] [model:flash] Implement word counter that streams lines — `src/probe/counter.py`
- [ ] T005 [US1] Add a code review checklist to CONTRIBUTING — `CONTRIBUTING.md`
"""


# --- task rows ---------------------------------------------------------------

def test_parse_task_row_strips_markers_and_collects_paths() -> None:
    row = dk_jev.parse_task_row(TASKS_MD, "T004")
    assert row.task_id == "T004"
    assert row.description == "Implement word counter that streams lines"
    assert row.files == ["src/probe/counter.py"]


def test_parse_task_row_multiple_paths_and_done_box() -> None:
    row = dk_jev.parse_task_row(TASKS_MD, "T001")
    assert row.description == "Create package scaffold"
    assert row.files == ["pyproject.toml", "src/probe/__init__.py"]


def test_parse_task_row_missing_returns_none() -> None:
    assert dk_jev.parse_task_row(TASKS_MD, "T999") is None


# --- diff shaping -------------------------------------------------------------

def test_filter_diff_drops_pipeline_state_and_lockfiles() -> None:
    diff = (
        "diff --git a/src/probe/counter.py b/src/probe/counter.py\n+def count(): ...\n"
        "diff --git a/.dk/specs/001/tasks.md b/.dk/specs/001/tasks.md\n+- [x] T004\n"
        "diff --git a/uv.lock b/uv.lock\n+hash\n"
    )
    out = dk_jev.filter_diff(diff)
    assert "src/probe/counter.py" in out
    assert ".dk/specs" not in out
    assert "uv.lock" not in out


def test_truncate_marks_truncation() -> None:
    text, truncated = dk_jev.truncate("x" * 100, max_chars=40)
    assert truncated and len(text) <= 40 + len(dk_jev.TRUNCATION_NOTE)
    text, truncated = dk_jev.truncate("short", max_chars=40)
    assert not truncated and text == "short"


def test_collect_diff_includes_untracked_files(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=tmp_path, check=True,
                              capture_output=True, text=True).stdout

    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD").strip()
    (tmp_path / "new_module.py").write_text("def hello():\n    return 1\n")
    diff = dk_jev.collect_diff(tmp_path, base)
    assert "new_module.py" in diff and "+def hello():" in diff
    # The index must be untouched: nothing staged by collecting the diff.
    assert git("diff", "--cached", "--name-only") == ""


def test_log_root_is_main_checkout_even_from_a_worktree(tmp_path: Path) -> None:
    # dkd --parallel runs each task in a git worktree that is removed or moved after the
    # task; a shadow log written inside it is lost. Logs belong to the main checkout.
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str, cwd: Path = repo) -> None:
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "task", str(wt))
    assert dk_jev.work_root(wt).resolve() == wt.resolve()
    assert dk_jev.log_root(wt).resolve() == repo.resolve()
    assert dk_jev.log_root(repo).resolve() == repo.resolve()


# --- settings resolution ---------------------------------------------------------

def _no_config(key: str) -> str | None:
    return None


def test_settings_default_to_shadow_open(tmp_path: Path) -> None:
    s = dk_jev.resolve_settings(tmp_path, env={}, config_get=_no_config)
    assert (s.mode, s.on_error) == ("shadow", "open")
    assert (s.model, s.fallback_model) == (dk_jev.DEFAULT_MODEL, dk_jev.FALLBACK_MODEL)


def test_settings_precedence_env_then_config_then_file(tmp_path: Path) -> None:
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "jev.yaml").write_text(
        "# local interim settings\nmode: off\non_error: block  # comment\nmodel: 'typesafe/jev-1.13'\n"
    )
    file_only = dk_jev.resolve_settings(tmp_path, env={}, config_get=_no_config)
    assert (file_only.mode, file_only.on_error, file_only.model) == ("off", "block", "typesafe/jev-1.13")

    config = {"jev.mode": "enforce"}.get
    from_config = dk_jev.resolve_settings(tmp_path, env={}, config_get=config)
    assert from_config.mode == "enforce" and from_config.on_error == "block"

    from_env = dk_jev.resolve_settings(tmp_path, env={"DK_JEV_MODE": "shadow"}, config_get=config)
    assert from_env.mode == "shadow"


def test_invalid_mode_falls_back_to_default(tmp_path: Path) -> None:
    s = dk_jev.resolve_settings(tmp_path, env={"DK_JEV_MODE": "loud"}, config_get=_no_config)
    assert s.mode == "shadow"


def test_off_mode_skips_before_any_work(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[str] = []
    code = dk_jev.gate_off_or_none(dk_jev.Settings(mode="off"))
    assert code == 0 and "jev: off" in capsys.readouterr().out and not calls
    assert dk_jev.gate_off_or_none(dk_jev.Settings(mode="shadow")) is None


# --- questions & decision -----------------------------------------------------

def test_build_questions_are_literal_and_typed() -> None:
    qs = dk_jev.build_questions()
    assert set(qs) == {"implements", "only_task", "placeholder", "completeness"}
    assert qs["completeness"]["type"] == "choice"
    assert all(q["type"] in {"noul", "choice"} for q in qs.values())


def _answers(implements: float, only_task: float, placeholder: float,
             completeness: str, confidence: float) -> dict:
    return {
        "implements": {"type": "noul", "noul": implements},
        "only_task": {"type": "noul", "noul": only_task},
        "placeholder": {"type": "noul", "noul": placeholder},
        "completeness": {"type": "choice", "choice": completeness,
                         "confidence": confidence, "probabilities": {}},
    }


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        (_answers(0.92, 0.85, 0.05, "complete", 0.9), "pass"),
        (_answers(0.05, 0.9, 0.05, "unrelated", 0.9), "fail"),      # wrong change
        (_answers(0.7, 0.9, 0.95, "partial", 0.7), "fail"),         # placeholder code
        (_answers(0.6, 0.5, 0.2, "partial", 0.4), "uncertain"),     # ambiguous
        (_answers(0.9, 0.9, 0.05, "complete", 0.3), "uncertain"),   # low confidence
        # Literal reading: a confidently *partial* diff scores low on "implements", but a
        # gate failure rolls work back — partial work belongs with the reviewer (keeps it).
        (_answers(0.05, 0.28, 0.08, "partial", 1.0), "uncertain"),
    ],
)
def test_decide(answers: dict, expected: str) -> None:
    assert dk_jev.decide(answers).decision == expected


# --- gate exit policy -----------------------------------------------------------

class FakeClient:
    def __init__(self, answers: dict | None = None, exc: Exception | None = None) -> None:
        self.answers, self.exc, self.calls = answers, exc, []

    def ask(self, state: dict, questions: dict) -> dk_jev.JevResult:
        self.calls.append((state, questions))
        if self.exc:
            raise self.exc
        return dk_jev.JevResult(model="typesafe/jev-1.13-test", answers=self.answers or {},
                                input_tokens=500, latency_ms=12)


def _gate(tmp_path: Path, client: FakeClient, mode: str, on_error: str = "open") -> int:
    row = dk_jev.parse_task_row(TASKS_MD, "T004")
    return dk_jev.run_gate(
        task=row, diff="+def count(path): ...", client=client, mode=mode,
        on_error=on_error, log_path=tmp_path / "gate.jsonl",
        context={"run_id": "r1", "feature": "001-probe"},
    )


def test_shadow_mode_never_blocks_but_logs(tmp_path: Path) -> None:
    client = FakeClient(_answers(0.02, 0.9, 0.05, "unrelated", 0.95))
    assert _gate(tmp_path, client, "shadow") == 0
    record = json.loads((tmp_path / "gate.jsonl").read_text().splitlines()[-1])
    assert record["decision"] == "fail" and record["mode"] == "shadow"
    assert record["cost_usd"] == pytest.approx(500 * dk_jev.PRICE_PER_INPUT_TOKEN)


def test_enforce_mode_blocks_confident_failures_only(tmp_path: Path) -> None:
    assert _gate(tmp_path, FakeClient(_answers(0.02, 0.9, 0.05, "unrelated", 0.95)), "enforce") == 1
    assert _gate(tmp_path, FakeClient(_answers(0.6, 0.5, 0.2, "partial", 0.4)), "enforce") == 0


def test_jev_outage_fails_open_by_default_and_never_exits_127(tmp_path: Path) -> None:
    down = FakeClient(exc=ConnectionError("openrouter unreachable"))
    assert _gate(tmp_path, down, "enforce") == 0
    assert _gate(tmp_path, down, "enforce", on_error="block") == 1
    record = json.loads((tmp_path / "gate.jsonl").read_text().splitlines()[-1])
    assert record["decision"] == "error" and "unreachable" in record["error"]
