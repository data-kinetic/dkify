"""Tests for dk_jev's planning commands (`coverage`, `kinds`) and their launcher `jev_run`.

No network and no SDK: Jev is a fake client that answers from tables, and the launcher's
`uv` is a fake `Popen`.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import dk_jev
import jev_run

FEATURE = "001-probe"
SPEC_MD = """\
# Spec

## Requirements

- **FR-001**: Users MUST be able to export a report as CSV.
- **FR-002**: The system MUST email the report every Monday.
- **FR-003**: Admins MUST be able to revoke a user's access.
- **SC-001**: An export of 10k rows finishes in under 5 seconds.
"""
TASKS_MD = """\
# Tasks

## Phase 1: Setup (shared)

- [x] T001 [kind:setup] Create the package scaffold (FR-001) — `pyproject.toml`

## Phase 3: User Story 1

- [ ] T002 [P] [US1] Implement the CSV exporter (FR-001, SC-001) — `src/export.py`
- [ ] T003 [US1] [needs:T002] Write tests for the exporter (FR-001) — `tests/test_export.py`
- [ ] T004 [docs] Document the export command (FR-003) — `docs/export.md`
- [ ] T005 Schedule the Monday email job — `src/jobs/email.py`
"""


class FakeJev:
    """Answers where-, pair- and kind-questions from tables; records every call."""

    def __init__(self, where: dict[str, dict[str, float]] | None = None,
                 pair: dict[tuple[str, str], float] | None = None,
                 kinds: dict[str, tuple[str, float]] | None = None,
                 exc: Exception | None = None) -> None:
        self.where, self.pair, self.kinds = where or {}, pair or {}, kinds or {}
        self.exc, self.calls = exc, []

    def ask(self, state: dict[str, Any], questions: dict[str, dict[str, Any]]) -> dk_jev.JevResult:
        self.calls.append((state, questions))
        if self.exc:
            raise self.exc
        answers: dict[str, dict[str, Any]] = {}
        for key, q in questions.items():
            if key.startswith("where_"):
                req = key[len("where_"):]
                probs = {tid: 0.0 for tid in q["criteria"]}
                probs.update(self.where.get(req, {}))
                answers[key] = {"choice": max(probs, key=probs.get), "confidence": max(probs.values()),
                                "probabilities": probs}
            elif key.startswith("pair_"):
                _, req, tid = key.split("_")
                answers[key] = {"noul": self.pair.get((req, tid), 0.05)}
            else:
                kind, conf = self.kinds.get(key, ("code", 0.5))
                answers[key] = {"choice": kind, "confidence": conf}
        return dk_jev.JevResult("typesafe/jev-1.13-test", answers, 1000, 5)


def _project(tmp_path: Path, tasks: str = TASKS_MD, spec: str = SPEC_MD) -> Path:
    feature = tmp_path / ".dk" / "specs" / FEATURE
    feature.mkdir(parents=True)
    (feature / "tasks.md").write_text(tasks)
    (feature / "spec.md").write_text(spec)
    return feature


@pytest.fixture
def jev_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")


def _use(monkeypatch: pytest.MonkeyPatch, fake: FakeJev) -> None:
    monkeypatch.setattr(dk_jev, "OpenRouterJev", lambda *a, **k: fake)


def _run(tmp_path: Path, *args: str) -> int:
    return dk_jev.main([args[0], "--feature", FEATURE, "--root", str(tmp_path), *args[1:]])


# --- parsing -------------------------------------------------------------------------------

def test_rows_are_stripped_of_markers_and_requirement_refs() -> None:
    rows = {r.task_id: r for r in dk_jev.parse_plan_rows(TASKS_MD)}
    assert rows["T002"].text == "Implement the CSV exporter — `src/export.py`"
    assert rows["T002"].refs == ("FR-001", "SC-001")
    assert rows["T002"].phase == "Phase 3" and rows["T001"].phase == "Phase 1"
    assert rows["T001"].done and rows["T001"].explicit_kind
    assert rows["T004"].explicit_kind  # the [docs] flag is an explicit kind
    assert not rows["T005"].explicit_kind and rows["T005"].refs == ()
    for r in rows.values():
        assert not any(s in r.text for s in ("FR-", "SC-", "[kind:", "[P]", "[US", "[needs:"))


def test_declared_refs_expand_ranges() -> None:
    assert dk_jev.declared_refs("(FR-001–FR-003, SC-002) and FR-010-012") == (
        "FR-001", "FR-002", "FR-003", "FR-010", "FR-011", "FR-012", "SC-002")


def test_requirements_are_frs_unless_scs_are_asked_for() -> None:
    assert list(dk_jev.parse_requirements(SPEC_MD)) == ["FR-001", "FR-002", "FR-003"]
    assert "SC-001" in dk_jev.parse_requirements(SPEC_MD, ("FR", "SC"))
    assert dk_jev.parse_requirements("- **FR-009:** bold colon\n") == {"FR-009": "bold colon"}


# --- coverage ------------------------------------------------------------------------------

def _coverage_fake(**pair: float) -> FakeJev:
    return FakeJev(
        where={"FR-001": {"T002": 0.8, "T003": 0.15}, "FR-002": {"T005": 0.9},
               "FR-003": {"T004": 0.6, "T002": 0.2}},
        pair={("FR-001", "T002"): pair.get("fr1", 0.95), ("FR-001", "T003"): 0.6,
              ("FR-002", "T005"): pair.get("fr2", 0.65),
              ("FR-003", "T004"): pair.get("fr3", 0.2), ("FR-003", "T002"): 0.1})


def test_coverage_statuses_read_the_max_pair_noul_against_the_thresholds() -> None:
    rows = dk_jev.parse_plan_rows(TASKS_MD)
    reqs = dk_jev.parse_requirements(SPEC_MD)
    spend = dk_jev.Spend()
    result = dk_jev.run_coverage(rows, reqs, _coverage_fake(), spend)
    r = result["requirements"]
    assert (r["FR-001"]["status"], r["FR-001"]["covered"]) == ("covered", 0.95)
    assert (r["FR-002"]["status"], r["FR-002"]["covered"]) == ("weak", 0.65)
    assert (r["FR-003"]["status"], r["FR-003"]["covered"]) == ("gap", 0.2)
    assert [c["row"] for c in r["FR-001"]["candidates"]][:2] == ["T002", "T003"]
    assert len(r["FR-001"]["candidates"]) == dk_jev.COVERAGE_THRESHOLDS["candidates"]
    assert result["summary"] | {"cited_unmatched": None} == {
        "covered": 1, "weak": 1, "gap": 1, "total": 3, "uncited": ["FR-002"],
        "cited_unmatched": None}
    # T004 cites FR-003 but its pair Noul is 0.2; T001 cites FR-001 but is no candidate.
    unmatched = {(u["row"], u["requirement"]) for u in result["summary"]["cited_unmatched"]}
    assert unmatched == {("T001", "FR-001"), ("T004", "FR-003")}
    assert spend.calls == 2  # one where call, one pair call


@pytest.mark.parametrize(("score", "status"), [
    (0.0, "gap"), (0.49, "gap"), (0.5, "weak"), (0.69, "weak"), (0.7, "covered"), (1.0, "covered")])
def test_coverage_status_boundaries(score: float, status: str) -> None:
    assert dk_jev.coverage_status(score) == status


def test_every_coverage_number_lives_in_one_table() -> None:
    assert dk_jev.COVERAGE_THRESHOLDS == {"gap": 0.5, "weak": 0.7, "candidates": 3}


def test_coverage_state_and_questions_are_the_measured_ones() -> None:
    fake = _coverage_fake()
    dk_jev.run_coverage(dk_jev.parse_plan_rows(TASKS_MD), dk_jev.parse_requirements(SPEC_MD),
                        fake, dk_jev.Spend())
    (state1, where), (state2, pairs) = fake.calls
    assert state1 == state2 and set(state1) == {"requirements", "rows"}
    assert set(state1["rows"]) == {"T001", "T002", "T003", "T004", "T005"}
    assert "FR-" not in json.dumps(state1["rows"])
    assert where["where_FR-001"] == {
        "type": "choice", "criteria": {t: None for t in state1["rows"]},
        "instructions": "Which task row in `rows` does the work that requirement "
                        "`requirements.FR-001` asks for?"}
    assert pairs["pair_FR-001_T002"]["type"] == "noul"
    assert pairs["pair_FR-001_T002"]["instructions"] == (
        "Does task row `rows.T002` do the work that requirement `requirements.FR-001` asks for?")


def test_requirement_batches_split_to_the_token_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [dk_jev.PlanRow(f"T{i:03d}", "Phase 3", False, f"Build part {i} " + "x" * 300, False)
            for i in range(60)]
    reqs = {f"FR-{i:03d}": f"Requirement {i} " + "y" * 200 for i in range(40)}
    monkeypatch.setattr(dk_jev, "PLAN_REQUEST_TOKENS", 20_000)
    fake = FakeJev()
    dk_jev.run_coverage(rows, reqs, fake, dk_jev.Spend())
    where_calls = [q for _, q in fake.calls if next(iter(q)).startswith("where_")]
    assert len(where_calls) > 1
    assert sorted(k for q in where_calls for k in q) == sorted(f"where_{r}" for r in reqs)
    for state, questions in fake.calls:
        total = (dk_jev.PLAN_OVERHEAD_TOKENS + dk_jev.est_tokens(state)
                 + sum(map(dk_jev.plan_question_tokens, questions.values())))
        assert total <= 20_000
        assert dk_jev.est_tokens(state) + max(map(dk_jev.plan_question_tokens,
                                                  questions.values())) <= dk_jev.PLAN_STATE_Q_TOKENS


def test_a_state_too_big_for_jev_is_refused_before_any_call() -> None:
    with pytest.raises(dk_jev.PlanTooLarge):
        dk_jev.pack_questions({"q": {"criteria": {}}}, dk_jev.PLAN_STATE_Q_TOKENS)


def test_coverage_command_markdown_json_and_saved_file(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None) -> None:
    feature = _project(tmp_path)
    _use(monkeypatch, _coverage_fake())
    assert _run(tmp_path, "coverage") == 0
    out, err = capsys.readouterr()
    assert "| FR-003 | gap | 0.20 |" in out and "Cited by no row: FR-002" in out
    assert "Spend: 2 Jev call(s), 2,000 input tokens, $0.00008" in out
    assert err.strip().endswith(f"{dk_jev.SENTINEL} (exit 0)")
    saved = json.loads((feature / "coverage.jev.json").read_text())
    assert saved["schema"] == dk_jev.COVERAGE_SCHEMA and saved["feature"] == FEATURE
    assert set(saved) >= {"generated_at", "tasks_sha256", "spec_sha256", "thresholds",
                          "requirements", "summary", "spend"}
    assert saved["spend"] == {"calls": 2, "input_tokens": 2000, "cost_usd": 8.4e-05,
                              "model": "typesafe/jev-1.13-test"}
    assert set(saved["requirements"]["FR-001"]) == {"status", "covered", "candidates", "cited_by"}

    assert _run(tmp_path, "coverage", "--json") == 0
    printed = json.loads(capsys.readouterr().out)  # stdout is pure JSON under --json
    assert printed["requirements"] == saved["requirements"]


def test_coverage_with_sc_asks_about_success_criteria(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jev_on: None) -> None:
    _project(tmp_path)
    fake = FakeJev()
    _use(monkeypatch, fake)
    assert _run(tmp_path, "coverage", "--with-sc", "--out", str(tmp_path / "c.json")) == 0
    assert "where_SC-001" in fake.calls[0][1]
    assert "SC-001" in json.loads((tmp_path / "c.json").read_text())["requirements"]


def test_coverage_off_skips_without_the_sdk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            capsys: pytest.CaptureFixture[str]) -> None:
    feature = _project(tmp_path)
    monkeypatch.setenv("DK_JEV_MODE", "off")
    monkeypatch.setitem(sys.modules, "typesafe_sdk", None)
    monkeypatch.setattr(dk_jev, "OpenRouterJev", lambda *a, **k: pytest.fail("client built"))
    assert _run(tmp_path, "coverage") == 0
    assert capsys.readouterr().out.startswith("jev: off — coverage skipped")
    assert _run(tmp_path, "coverage", "--json") == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "off"
    assert not (feature / "coverage.jev.json").exists()


def test_coverage_without_a_key_says_how_to_set_one(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _project(tmp_path)
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert _run(tmp_path, "coverage") == 0
    out = capsys.readouterr().out
    assert "OPENROUTER_API_KEY not set" in out and ".env.local" in out
    assert "jev.mode off" in out


def test_a_jev_error_is_a_note_and_the_manual_pass(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None) -> None:
    feature = _project(tmp_path)
    _use(monkeypatch, FakeJev(exc=RuntimeError("503")))
    assert _run(tmp_path, "coverage") == 0
    assert "do the manual coverage pass" in capsys.readouterr().out
    assert not (feature / "coverage.jev.json").exists()


def test_the_spend_guard_stops_before_the_call(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None) -> None:
    _project(tmp_path)
    fake = FakeJev()
    _use(monkeypatch, fake)
    assert _run(tmp_path, "coverage", "--max-usd", "0.0000001") == 0
    assert fake.calls == [] and "--max-usd" in capsys.readouterr().out


# --- kinds ---------------------------------------------------------------------------------

def test_kinds_asks_only_open_rows_without_an_explicit_kind(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None) -> None:
    feature = _project(tmp_path)
    fake = FakeJev(kinds={"T002": ("code", 0.97), "T003": ("test", 0.99), "T005": ("setup", 0.6)})
    _use(monkeypatch, fake)
    assert _run(tmp_path, "kinds", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["kinds"] == {"T002": {"kind": "code", "confidence": 0.97},
                            "T003": {"kind": "test", "confidence": 0.99},
                            "T005": {"kind": "setup", "confidence": 0.6}}
    [(state, questions)] = fake.calls
    assert set(state) == {"rows"} and set(state["rows"]) == {"T002", "T003", "T005"}
    assert questions["T002"] == {
        "type": "choice", "criteria": dk_jev.KIND_CRITERIA,
        "instructions": "Which kind of work does task row `rows.T002` ask for?"}
    assert doc["min_confidence"] == dk_jev.KIND_MIN_CONFIDENCE == 0.8
    assert json.loads((feature / "kinds.jev.json").read_text())["kinds"] == doc["kinds"]


def test_kinds_are_reused_for_the_same_tasks_md(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None) -> None:
    feature = _project(tmp_path)
    fake = FakeJev(kinds={"T002": ("code", 0.97)})
    _use(monkeypatch, fake)
    assert _run(tmp_path, "kinds") == 0
    assert _run(tmp_path, "kinds") == 0
    assert len(fake.calls) == 1 and "Cached for this tasks.md" in capsys.readouterr().out
    assert _run(tmp_path, "kinds", "--refresh") == 0
    assert len(fake.calls) == 2
    (feature / "tasks.md").write_text(TASKS_MD + "- [ ] T006 Add a health endpoint — `src/h.py`\n")
    assert _run(tmp_path, "kinds") == 0
    assert len(fake.calls) == 3 and "T006" in fake.calls[-1][1]


def test_kinds_batch_to_the_budget_with_each_batchs_own_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [dk_jev.PlanRow(f"T{i:03d}", "Phase 3", False, "Build a thing " + "z" * 400, False)
            for i in range(40)]
    monkeypatch.setattr(dk_jev, "PLAN_REQUEST_TOKENS", 8_000)
    fake = FakeJev()
    out = dk_jev.run_kinds(rows, fake, dk_jev.Spend())
    assert len(fake.calls) > 1 and len(out) == 40
    for state, questions in fake.calls:
        assert set(state["rows"]) == set(questions)
        assert (dk_jev.PLAN_OVERHEAD_TOKENS + dk_jev.est_tokens(state)
                + sum(map(dk_jev.plan_question_tokens, questions.values()))) <= 8_000


def test_kinds_off_and_no_key_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    _project(tmp_path)
    monkeypatch.setattr(dk_jev, "OpenRouterJev", lambda *a, **k: pytest.fail("client built"))
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert _run(tmp_path, "kinds", "--json") == 0
    assert json.loads(capsys.readouterr().out) == {
        "skipped": "off", "note": "jev: off — kinds skipped (set jev.mode to shadow or enforce "
                                  "to enable)"}
    monkeypatch.delenv("DK_JEV_MODE")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert _run(tmp_path, "kinds", "--json") == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "no_api_key"


def test_kinds_without_tasks_md_is_a_usage_error(tmp_path: Path, jev_on: None) -> None:
    assert _run(tmp_path, "kinds") == 2


# --- which checkout: the worktree's feature, the main checkout's settings and key ----------

def _worktree_with_branch_only_spec(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(main checkout, worktree, the worktree's feature dir). FEATURE's spec is committed
    on the worktree's branch only, so the main checkout has no `.dk/specs/` at all. The
    worktree's own config turns Jev off: reading settings there would skip the command."""
    repo, wt = tmp_path / "repo", tmp_path / "wt"
    repo.mkdir()

    def git(*args: str, cwd: Path = repo) -> None:
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
                       cwd=cwd, check=True, capture_output=True)

    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("worktree", "add", "-q", "-b", "feature", str(wt))
    feature = _project(wt)
    (wt / ".dk" / "config.yaml").write_text("jev:\n  mode: off\n")
    git("add", ".dk", cwd=wt)
    git("commit", "-q", "-m", "spec", cwd=wt)
    # The main checkout's settings, and its .env.local: gitignored, so no worktree has one.
    (repo / ".dk").mkdir()
    (repo / ".dk" / "config.yaml").write_text("jev:\n  mode: shadow\n  model: typesafe/jev-main\n")
    (repo / ".env.local").write_text("OPENROUTER_API_KEY=sk-or-main\n")
    return repo, wt, feature


def _client_from(monkeypatch: pytest.MonkeyPatch, fake: FakeJev) -> list[tuple[Any, ...]]:
    built: list[tuple[Any, ...]] = []
    monkeypatch.setattr(dk_jev, "OpenRouterJev", lambda *a: built.append(a) or fake)
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    monkeypatch.delenv("DK_JEV_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    return built


def test_coverage_in_a_worktree_reads_the_worktrees_spec_with_the_main_settings(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    # DKOSPLAT-93: run from a worktree, coverage looked for tasks.md in the MAIN checkout
    # and exited 2 ("jev: no tasks.md at <main>/.dk/specs/<f>/tasks.md").
    repo, wt, feature = _worktree_with_branch_only_spec(tmp_path)
    built = _client_from(monkeypatch, _coverage_fake())
    monkeypatch.chdir(wt / ".dk")  # anywhere inside the worktree
    assert dk_jev.main(["coverage", "--feature", FEATURE, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["feature"] == FEATURE
    assert doc["tasks_sha256"] == dk_jev._sha256(feature / "tasks.md")
    assert json.loads((feature / "coverage.jev.json").read_text()) == doc
    assert not (repo / ".dk" / "specs").exists()  # nothing written to the main checkout
    assert built == [("sk-or-main", "typesafe/jev-main", dk_jev.FALLBACK_MODEL)]


@pytest.mark.parametrize("explicit_tasks", [False, True], ids=["default", "dkd-tasks-flag"])
def test_kinds_in_a_worktree_saves_its_answers_next_to_the_worktrees_tasks_md(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        explicit_tasks: bool) -> None:
    # dkd allocate passes `--tasks <path>` and runs from the project root. The tasks were
    # found, but the answers were cached under the main checkout's .dk/specs/<f>/.
    repo, wt, feature = _worktree_with_branch_only_spec(tmp_path)
    built = _client_from(monkeypatch, FakeJev(kinds={"T002": ("code", 0.97)}))
    monkeypatch.chdir(wt)
    tasks = ["--tasks", str(feature / "tasks.md")] if explicit_tasks else []
    assert dk_jev.main(["kinds", "--feature", FEATURE, "--json", *tasks]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["kinds"]["T002"] == {"kind": "code", "confidence": 0.97}
    assert json.loads((feature / "kinds.jev.json").read_text())["kinds"] == doc["kinds"]
    assert not (repo / ".dk" / "specs").exists()
    assert [a[:2] for a in built] == [("sk-or-main", "typesafe/jev-main")]


def test_an_explicit_root_is_the_one_root_for_feature_settings_and_key(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    # `--root` keeps its meaning: one project root for everything. Here that root is the
    # worktree, whose config turns Jev off.
    _repo, wt, _feature = _worktree_with_branch_only_spec(tmp_path)
    _client_from(monkeypatch, FakeJev())
    monkeypatch.chdir(tmp_path)
    assert dk_jev.main(["coverage", "--feature", FEATURE, "--root", str(wt), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "off"


# --- the launcher --------------------------------------------------------------------------

class FakeProc:
    def __init__(self, stderr: bytes, code: int, hang: bool = False) -> None:
        self.stderr, self.code, self.hang, self.pid = io.BytesIO(stderr), code, hang, 0

    def wait(self, timeout: float | None = None) -> int:
        if self.hang:
            import subprocess

            raise subprocess.TimeoutExpired("uv", timeout or 0)
        return self.code

    def poll(self) -> int:
        return self.code


def _launcher_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, proc: FakeProc | None) -> list:
    calls: list = []
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    monkeypatch.setattr(jev_run.shutil, "which", lambda name: "/usr/bin/uv")
    monkeypatch.setattr(jev_run.jev_gate, "config_root", lambda: tmp_path)
    monkeypatch.setattr(jev_run.jev_gate, "_kill_group", lambda proc: None)

    def popen(cmd: list[str], **kwargs: object) -> FakeProc:
        calls.append((cmd, kwargs))
        if proc is None:
            pytest.fail("uv was started")
        return proc

    monkeypatch.setattr(jev_run.subprocess, "Popen", popen)
    return calls


def test_launcher_off_answers_without_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    _launcher_env(monkeypatch, tmp_path, None)
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert jev_run.main(["kinds", "--feature", FEATURE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "off"


def test_launcher_config_off_answers_without_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    _launcher_env(monkeypatch, tmp_path, None)
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text("jev:\n  mode: off\n")
    assert jev_run.main(["coverage", "--feature", FEATURE]) == 0
    assert capsys.readouterr().out.startswith("jev: off — coverage skipped")


def test_launcher_without_uv_is_a_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    _launcher_env(monkeypatch, tmp_path, None)
    monkeypatch.setattr(jev_run.shutil, "which", lambda name: None)
    assert jev_run.main(["kinds", "--feature", FEATURE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "uv_missing"


def test_launcher_runs_the_command_and_returns_the_scripts_code(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _launcher_env(monkeypatch, tmp_path, FakeProc(b"jev: done (exit 2)\n", 0))
    assert jev_run.main(["coverage", "--feature", FEATURE, "--json"]) == 2
    [(cmd, _)] = calls
    assert cmd[:4] == ["uv", "run", "--quiet", "--script"]
    assert cmd[4].endswith("dk_jev.py") and cmd[5:] == ["coverage", "--feature", FEATURE, "--json"]


def test_launcher_uv_failing_to_start_is_a_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                capsys: pytest.CaptureFixture[str]) -> None:
    _launcher_env(monkeypatch, tmp_path, FakeProc(b"error: Failed to fetch typesafe-sdk\n", 2))
    assert jev_run.main(["kinds", "--feature", FEATURE, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["skipped"] == "failed_to_start" and "Failed to fetch" in doc["note"]


def test_launcher_timeout_is_a_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                    capsys: pytest.CaptureFixture[str]) -> None:
    _launcher_env(monkeypatch, tmp_path, FakeProc(b"", 0, hang=True))
    assert jev_run.main(["kinds", "--feature", FEATURE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == "timeout"


def test_launcher_refuses_other_commands() -> None:
    assert jev_run.main(["gate"]) == 2


def test_a_byte_order_mark_does_not_hide_the_first_row_or_heading() -> None:
    rows = dk_jev.parse_plan_rows("﻿## Phase 1: Setup\n- [ ] T001 Create the scaffold — `a.py`\n")
    assert [(r.task_id, r.phase) for r in rows] == [("T001", "Phase 1")]
    rows = dk_jev.parse_plan_rows("﻿- [ ] T001 Create the scaffold — `a.py`\n")
    assert [r.task_id for r in rows] == ["T001"]
    assert list(dk_jev.parse_requirements("﻿- **FR-001**: first\n")) == ["FR-001"]


@pytest.mark.parametrize("command", ["coverage", "kinds"])
def test_json_is_one_compact_last_line_and_settings_notes_go_to_stderr(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        jev_on: None, command: str) -> None:
    feature = _project(tmp_path)
    (tmp_path / ".dk" / "config.yaml").write_text("jev:\n  - not a mapping\n")  # a parse note
    monkeypatch.setenv("DK_JEV_MODEL", "")
    _use(monkeypatch, FakeJev(kinds={"T002": ("code", 0.9)}) if command == "kinds"
         else _coverage_fake())
    assert _run(tmp_path, command, "--json") == 0
    out, err = capsys.readouterr()
    assert out.count("\n") == 1  # one line: the document
    doc = json.loads(out)
    assert doc["schema"] in (dk_jev.COVERAGE_SCHEMA, dk_jev.KINDS_SCHEMA)
    assert dk_jev.PARSE_NOTE in err
    assert (feature / f"{command}.jev.json").is_file()
