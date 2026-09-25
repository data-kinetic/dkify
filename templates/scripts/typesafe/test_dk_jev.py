"""Tests for dk_jev's pure logic. No network: Jev is replaced by a fake client.

In a project:  uv run --no-project --with pytest pytest -q .dk/scripts/typesafe
In dkify:      part of the normal suite (`tests/test_dk_jev_vendored.py` collects these).
Neither needs `typesafe-sdk`: the SDK is imported only inside `OpenRouterJev.ask`.
"""

from __future__ import annotations

import json
import re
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

def _write_config(root: Path, text: str) -> None:
    (root / ".dk").mkdir(exist_ok=True)
    (root / ".dk" / "config.yaml").write_text(text)


CONFIG = """\
name: demo
mesh:
  mode: 'off'
jev:
  mode: enforce   # set by `dkify config set jev.mode enforce`
  model: ~typesafe/jev-latest
  fallback_model: "typesafe/jev-1.13"
  on_error: block
telemetry:
  enabled: false
"""


def test_settings_default_to_shadow_open(tmp_path: Path) -> None:
    s = dk_jev.resolve_settings(tmp_path, env={})
    assert (s.mode, s.on_error) == ("shadow", "open")
    assert (s.model, s.fallback_model) == (dk_jev.DEFAULT_MODEL, dk_jev.FALLBACK_MODEL)


def test_settings_precedence_env_then_config(tmp_path: Path) -> None:
    _write_config(tmp_path, CONFIG)
    from_config = dk_jev.resolve_settings(tmp_path, env={})
    assert (from_config.mode, from_config.on_error) == ("enforce", "block")
    assert from_config.fallback_model == "typesafe/jev-1.13"

    from_env = dk_jev.resolve_settings(tmp_path, env={"DK_JEV_MODE": "shadow"})
    assert from_env.mode == "shadow" and from_env.on_error == "block"


def test_config_block_reads_only_the_jev_block(tmp_path: Path) -> None:
    """`mesh.mode: 'off'` sits above it; only `jev:`'s own keys count."""
    _write_config(tmp_path, "mesh:\n  mode: 'off'\ntelemetry:\n  mode: x\n")
    assert dk_jev.read_config_block(tmp_path) == {}
    assert dk_jev.resolve_settings(tmp_path, env={}).mode == "shadow"


@pytest.mark.parametrize("spelling", ["'off'", '"off"', "off", "false"])
def test_config_off_in_every_spelling_dkify_or_a_person_writes(tmp_path: Path, spelling: str) -> None:
    _write_config(tmp_path, f"jev:\n  mode: {spelling}\n")
    assert dk_jev.resolve_settings(tmp_path, env={}).mode == "off"


def test_the_interim_jev_yaml_is_no_longer_read(tmp_path: Path) -> None:
    """Superseded by the `jev:` block; `dkify upgrade` migrates it."""
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "jev.yaml").write_text("mode: off\n")
    assert dk_jev.resolve_settings(tmp_path, env={}).mode == "shadow"


def test_invalid_mode_falls_back_to_default(tmp_path: Path) -> None:
    s = dk_jev.resolve_settings(tmp_path, env={"DK_JEV_MODE": "loud"})
    assert s.mode == "shadow"


def test_invalid_env_falls_through_to_config(tmp_path: Path) -> None:
    _write_config(tmp_path, CONFIG)
    assert dk_jev.resolve_settings(tmp_path, env={"DK_JEV_MODE": "loud"}).mode == "enforce"


def test_off_mode_skips_before_any_work(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[str] = []
    code = dk_jev.gate_off_or_none(dk_jev.Settings(mode="off"))
    assert code == 0 and "jev: off" in capsys.readouterr().out and not calls
    assert dk_jev.gate_off_or_none(dk_jev.Settings(mode="shadow")) is None


# --- questions & decision -----------------------------------------------------

def _changes(*files: tuple[str, bool]) -> dict:
    return {f"F{i}": {"path": path, "listed_in_task": listed, "diff": f"diff --git a/{path} b/{path}\n+x\n"}
            for i, (path, listed) in enumerate(files, 1)}


def test_build_questions_are_literal_typed_and_per_file() -> None:
    changes = _changes(("src/probe/counter.py", True), ("src/probe/__init__.py", False))
    qs, skipped = dk_jev.build_questions(changes)
    assert list(qs) == ["implements", "completeness", "stub_F1", "scope_F2", "stub_F2"]
    assert skipped == []
    assert qs["completeness"]["type"] == "choice"
    assert all(q["type"] in {"noul", "choice"} for q in qs.values())
    assert "`changes.F2.diff`" in qs["scope_F2"]["instructions"]
    # Language-neutral stub shapes, and the scaffold boundary case in the criteria.
    assert "throw new Error('not implemented')" in qs["stub_F1"]["criteria"]["true"]
    assert "the task itself asks for" in qs["stub_F1"]["criteria"]["false"]


def test_listed_files_get_no_scope_question() -> None:
    qs, _ = dk_jev.build_questions(_changes(("a.py", True), ("b.py", True)))
    assert not [k for k in qs if k.startswith("scope_")]
    assert {"stub_F1", "stub_F2"} <= set(qs)


def test_listed_in_task_is_decided_in_code() -> None:
    assert dk_jev.is_listed("src/a.py", ["src/a.py"])
    assert dk_jev.is_listed("./src/a.py", ["src/a.py"])
    assert dk_jev.is_listed("pkg/sub/a.py", ["pkg/"])
    assert not dk_jev.is_listed("src/ab.py", ["src/a"])
    assert not dk_jev.is_listed("src/a.py", [])


def test_the_question_cap_keeps_scope_first_then_the_largest_code_files() -> None:
    files = [(f"docs/page{n}.md", False) for n in range(150)] + [(f"src/m{n}.py", True) for n in range(150)]
    changes = _changes(*files)
    sizes = {fid: (5_000 if c["path"] == "src/m7.py" else 100) for fid, c in changes.items()}
    qs, skipped = dk_jev.build_questions(changes, sizes=sizes)
    assert skipped, "300 files x (scope + stub) must overflow the question budget"
    assert dk_jev.question_tokens(qs) <= dk_jev.MAX_QUESTION_TOKENS
    assert all(f"scope_F{n}" in qs for n in range(1, 151))  # every unlisted file: scope
    fid_m7 = next(f for f, c in changes.items() if c["path"] == "src/m7.py")
    assert f"stub_{fid_m7}" in qs  # the largest code file keeps its stub question
    # Scope before stubs, and code stubs before docs stubs: only docs stubs are dropped.
    assert all(k.startswith("stub_") and changes[k[5:]]["path"].endswith(".md") for k in skipped)
    assert all(f"stub_F{n}" in qs for n in range(151, 301))
    # The skipped questions surface as notes that name the files.
    verdict = dk_jev.decide(_answers(0.9, "complete", 0.9), changes, skipped=skipped)
    assert any(n.startswith("not asked (question budget)") for n in verdict.notes)


def _answers(implements: float, completeness: str, confidence: float, **per_file: float) -> dict:
    return {
        "implements": {"type": "noul", "noul": implements},
        "completeness": {"type": "choice", "choice": completeness,
                         "confidence": confidence, "probabilities": {}},
        **{key: {"type": "noul", "noul": p} for key, p in per_file.items()},
    }


# Real answers from a DK-OS-v3 walk (jev_v2_results.json), with made-up paths: T007 one
# listed file; T040 four files, F1 and F4 unlisted; T015 ten unlisted files, partial.
REAL_T007 = {"implements": {"type": "noul", "noul": 0.97}, "completeness": {"type": "choice", "choice": "complete", "confidence": 0.98, "probabilities": {"complete": 0.99, "unrelated": 0.0, "partial": 0.01}}, "stub_F1": {"type": "noul", "noul": 0.03}}  # noqa: E501
REAL_T040 = {"implements": {"type": "noul", "noul": 0.95}, "completeness": {"type": "choice", "choice": "complete", "confidence": 0.98, "probabilities": {"complete": 0.99, "partial": 0.01, "unrelated": 0.0}}, "scope_F1": {"type": "noul", "noul": 0.93}, "stub_F1": {"type": "noul", "noul": 0.04}, "stub_F2": {"type": "noul", "noul": 0.02}, "stub_F3": {"type": "noul", "noul": 0.03}, "scope_F4": {"type": "noul", "noul": 0.68}, "stub_F4": {"type": "noul", "noul": 0.03}}  # noqa: E501
REAL_T015 = {"implements": {"type": "noul", "noul": 0.28}, "completeness": {"type": "choice", "choice": "partial", "confidence": 0.89, "probabilities": {"partial": 0.92, "complete": 0.02, "unrelated": 0.06}}, **{f"scope_F{n}": {"type": "noul", "noul": 0.85} for n in range(1, 11)}, **{f"stub_F{n}": {"type": "noul", "noul": 0.1} for n in range(1, 11)}, "stub_F9": {"type": "noul", "noul": 0.22}}  # noqa: E501
T040_CHANGES = _changes(("packages/security/src/index.ts", False), ("packages/security/src/redact.ts", True),
                        ("packages/security/test/redact.test.ts", True), ("packages/security/tsconfig.json", False))


def _with(answers: dict, **per_file: float) -> dict:
    out = json.loads(json.dumps(answers))
    for key, p in per_file.items():
        out[key] = {"type": "noul", "noul": p}
    return out


def test_decide_pass_on_real_answers() -> None:
    verdict = dk_jev.decide(REAL_T007, _changes(("src/config.ts", True)))
    assert (verdict.decision, verdict.reasons, verdict.notes) == ("pass", [], [])


def test_decide_unclear_unlisted_file_is_a_pass_with_notes() -> None:
    """The policy change: an unlisted file in [scope_out, scope_in) is a note, not a hold."""
    verdict = dk_jev.decide(REAL_T040, T040_CHANGES)
    assert verdict.decision == "pass" and verdict.reasons == []
    assert verdict.notes == ["unlisted, relation unclear: packages/security/tsconfig.json"]


def test_decide_out_of_scope_unlisted_file_is_uncertain_and_named() -> None:
    verdict = dk_jev.decide(_with(REAL_T040, scope_F4=0.12), T040_CHANGES)
    assert verdict.decision == "uncertain"
    assert verdict.reasons == ["unlisted and not for this task: packages/security/tsconfig.json"]


def test_decide_stub_fails_and_names_the_file() -> None:
    verdict = dk_jev.decide(_with(REAL_T040, stub_F2=0.91), T040_CHANGES)
    assert verdict.decision == "fail"
    assert verdict.reasons == ["stub in packages/security/src/redact.ts (0.91)"]
    possible = dk_jev.decide(_with(REAL_T040, stub_F2=0.5), T040_CHANGES)
    assert possible.decision == "uncertain"
    assert possible.reasons == ["possible stub in packages/security/src/redact.ts (0.50)"]


def test_decide_real_partial_work_is_uncertain() -> None:
    changes = _changes(*[(f"src/f{n}.ts", False) for n in range(1, 11)])
    verdict = dk_jev.decide(REAL_T015, changes)
    assert verdict.decision == "uncertain"
    assert verdict.reasons == ["implements the task? 0.28", "completeness=partial (0.89)"]


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        (_answers(0.92, "complete", 0.9, stub_F1=0.05), "pass"),
        (_answers(0.05, "unrelated", 0.9, stub_F1=0.05), "fail"),      # wrong change
        (_answers(0.7, "partial", 0.7, stub_F1=0.95), "fail"),         # placeholder code
        (_answers(0.6, "partial", 0.4, stub_F1=0.2), "uncertain"),     # ambiguous
        (_answers(0.9, "complete", 0.3, stub_F1=0.05), "uncertain"),   # low confidence
        # Literal reading: a confidently *partial* diff scores low on "implements", but a
        # gate failure rolls work back — partial work belongs with the reviewer (keeps it).
        (_answers(0.05, "partial", 1.0, stub_F1=0.08), "uncertain"),
    ],
)
def test_decide(answers: dict, expected: str) -> None:
    assert dk_jev.decide(answers, _changes(("src/probe/counter.py", True))).decision == expected


def test_every_threshold_lives_in_one_table() -> None:
    assert dk_jev.THRESHOLDS == {
        "implements_fail": 0.15, "implements_pass": 0.80, "scope_out": 0.30, "scope_in": 0.70,
        "stub_flag": 0.30, "stub_fail": 0.85, "completeness_conf": 0.60,
    }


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


COUNTER_DIFF = ("diff --git a/src/probe/counter.py b/src/probe/counter.py\n"
                "--- /dev/null\n+++ b/src/probe/counter.py\n@@ -0,0 +1 @@\n+def count(path): ...\n")


def _gate(tmp_path: Path, client: FakeClient, mode: str, on_error: str = "open",
          diff: str = COUNTER_DIFF) -> int:
    row = dk_jev.parse_task_row(TASKS_MD, "T004")
    return dk_jev.run_gate(
        task=row, diff=diff, client=client, mode=mode,
        on_error=on_error, log_path=tmp_path / "gate.jsonl",
        context={"run_id": "r1", "feature": "001-probe"},
    )


def test_shadow_mode_never_blocks_but_logs(tmp_path: Path) -> None:
    client = FakeClient(_answers(0.02, "unrelated", 0.95, stub_F1=0.05))
    assert _gate(tmp_path, client, "shadow") == 0
    record = json.loads((tmp_path / "gate.jsonl").read_text().splitlines()[-1])
    assert record["decision"] == "fail" and record["mode"] == "shadow"
    assert record["cost_usd"] == pytest.approx(500 * dk_jev.PRICE_PER_INPUT_TOKEN)


def test_enforce_mode_blocks_confident_failures_only(tmp_path: Path) -> None:
    assert _gate(tmp_path, FakeClient(_answers(0.02, "unrelated", 0.95, stub_F1=0.05)), "enforce") == 1
    assert _gate(tmp_path, FakeClient(_answers(0.6, "partial", 0.4, stub_F1=0.2)), "enforce") == 0


def test_one_call_per_gate_run_with_the_per_file_state_and_row(tmp_path: Path) -> None:
    diff = (COUNTER_DIFF
            + "diff --git a/src/probe/extra.py b/src/probe/extra.py\n+x = 1\n"
            + "diff --git a/pnpm-lock.yaml b/pnpm-lock.yaml\n+lockfileVersion: 9\n"
            + "diff --git a/.dk/specs/001/tasks.md b/.dk/specs/001/tasks.md\n+- [x] T004\n")
    client = FakeClient(_answers(0.9, "complete", 0.9, stub_F1=0.05, scope_F2=0.5, stub_F2=0.05))
    assert _gate(tmp_path, client, "enforce", diff=diff) == 0
    assert len(client.calls) == 1  # every question in ONE call
    state, questions = client.calls[0]
    assert state["task"] == {"description": "Implement word counter that streams lines",
                             "files": ["src/probe/counter.py"]}
    assert {c["path"]: c["listed_in_task"] for c in state["changes"].values()} == {
        "src/probe/counter.py": True, "src/probe/extra.py": False}
    assert "note" not in state  # nothing was cut
    assert set(questions) == {"implements", "completeness", "stub_F1", "scope_F2", "stub_F2"}
    row = _last_row(tmp_path)
    assert row["decision"] == "pass"
    assert row["notes"] == ["unlisted, relation unclear: src/probe/extra.py"]
    assert row["files"] == {"F1": "src/probe/counter.py", "F2": "src/probe/extra.py"}
    assert row["listed"] == ["src/probe/counter.py"] and row["unlisted"] == ["src/probe/extra.py"]
    assert row["questions"] == 5 and row["skipped_questions"] == []
    assert row["reasons"] == [] and "answers" in row


def test_dk_deliverables_named_in_task_files_are_reviewed() -> None:
    task = dk_jev.TaskRow("T009", "Write the migration guide", [".dk/specs/001/guide.md"])
    diff = ("diff --git a/.dk/specs/001/guide.md b/.dk/specs/001/guide.md\n+# Guide\n"
            "diff --git a/.dk/specs/001/tasks.md b/.dk/specs/001/tasks.md\n+- [x] T009\n"
            "diff --git a/.claude/settings.json b/.claude/settings.json\n+{}\n")
    files = dk_jev.reviewable_files(diff, task.files)
    assert [p for p, _ in files] == [".dk/specs/001/guide.md"]
    state, _ = dk_jev.build_state(task, files)
    assert state["changes"]["F1"]["listed_in_task"] is True
    assert dk_jev.filter_diff(diff, task.files).startswith("diff --git a/.dk/specs/001/guide.md")


@pytest.mark.parametrize("lockfile", ["pnpm-lock.yaml", "yarn.lock", "go.sum", "web/pnpm-lock.yaml",
                                      "package-lock.json", "uv.lock", "Cargo.lock"])
def test_lockfiles_are_dropped(lockfile: str) -> None:
    diff = (f"diff --git a/{lockfile} b/{lockfile}\n+hash\n"
            "diff --git a/src/a.py b/src/a.py\n+x = 1\n")
    assert [p for p, _ in dk_jev.reviewable_files(diff)] == ["src/a.py"]


def test_a_cut_state_explains_the_elision_marker() -> None:
    task = dk_jev.TaskRow("T030", "Add six modules")
    state, truncated = dk_jev.build_state(task, dk_jev.reviewable_files(_big_diff()))
    assert truncated and state["note"] == dk_jev.ELIDED_NOTE
    assert dk_jev.diff_chars(state) <= dk_jev.MAX_DIFF_CHARS
    assert len(state["changes"]) == 6
    for n, change in enumerate(state["changes"].values()):
        assert change["path"] == f"src/mod{n}.py"
        assert f"value_{n}_0 = " in change["diff"] and f"END_OF_FILE_{n}" in change["diff"]


@pytest.mark.parametrize(("files", "total", "budget"),
                         [(6, 72_000, 40_000), (60, 120_000, 10_000), (300, 600_000, 2_000)])
def test_every_elided_body_is_the_line_elided_note_explains(files: int, total: int,
                                                            budget: int) -> None:
    # Bugbot on #399: the overflow path wrote a stub marker ELIDED_NOTE never described, so
    # Jev could read "… [N chars of this file elided]" as a placeholder and fail real work.
    explained = re.compile(r"… \[\d+ chars of this file elided for the Jev context budget\] …")
    assert explained.search(dk_jev.ELIDED_NOTE.replace("N chars", "7 chars"))
    task = dk_jev.TaskRow("T030", "Add modules")
    state, truncated = dk_jev.build_state(
        task, dk_jev.reviewable_files(_big_diff(files=files, total=total)), max_chars=budget)
    assert truncated and state["note"] == dk_jev.ELIDED_NOTE
    for change in state["changes"].values():
        for line in change["diff"].splitlines():
            if "elided" in line:
                assert explained.fullmatch(line.strip()), line


def test_jev_outage_fails_open_by_default_and_never_exits_127(tmp_path: Path) -> None:
    down = FakeClient(exc=ConnectionError("openrouter unreachable"))
    assert _gate(tmp_path, down, "enforce") == 0
    assert _gate(tmp_path, down, "enforce", on_error="block") == 1
    record = json.loads((tmp_path / "gate.jsonl").read_text().splitlines()[-1])
    assert record["decision"] == "error" and "unreachable" in record["error"]
    assert record["retried"] is False and len(down.calls) == 2  # an outage is never retried


# --- the context budget (dkify#392) ------------------------------------------------

def _big_diff(files: int = 6, total: int = 72_000) -> str:
    """A multi-file diff of about `total` chars, each file ending in a recognisable line."""
    per_file = total // files
    parts = []
    for n in range(files):
        header = (f"diff --git a/src/mod{n}.py b/src/mod{n}.py\nindex 0000000..1111111 100644\n"
                  f"--- a/src/mod{n}.py\n+++ b/src/mod{n}.py\n@@ -0,0 +1,999 @@\n")
        body, i = "", 0
        while len(header) + len(body) < per_file - 40:
            body += f"+    value_{n}_{i} = compute({i})  # line {i}\n"
            i += 1
        parts.append(header + body + f"+END_OF_FILE_{n}\n")
    return "".join(parts)


class TooLarge(Exception):
    """Shaped like typesafe_sdk's TypeSafeBadRequestError for the real #392 failure."""

    def __init__(self) -> None:
        super().__init__()
        self.status = 400
        self.body = {"detail": {"error_type": "max_tokens_exceeded"}}

    def __str__(self) -> str:
        return 'POST https://openrouter.ai/api/v1/systemone: 400 {"detail":{"error_type":"max_tokens_exceeded"}}'


class ScriptedClient:
    """Raises or answers per call, in order; records the diff each call was sent."""

    def __init__(self, *outcomes: object) -> None:
        self.outcomes, self.diffs, self.states = list(outcomes), [], []

    def ask(self, state: dict, questions: dict) -> dk_jev.JevResult:
        self.states.append(state)
        self.diffs.append("".join(c["diff"] for c in state["changes"].values()))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return dk_jev.JevResult(model="typesafe/jev-1.13-test", answers=outcome,
                                input_tokens=500, latency_ms=12)


def _big_gate(tmp_path: Path, client: object, mode: str = "enforce", on_error: str = "open") -> int:
    return dk_jev.run_gate(
        task=dk_jev.TaskRow("T030", "Add six modules"), diff=_big_diff(), client=client,
        mode=mode, on_error=on_error, log_path=tmp_path / "gate.jsonl", context={"feature": "f"},
    )


def _last_row(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "gate.jsonl").read_text().splitlines()[-1])


def test_the_budget_sits_well_under_the_diff_that_overflowed_jev() -> None:
    overflowed = 71_820  # the #392 diff that got 400 max_tokens_exceeded
    assert dk_jev.MAX_DIFF_CHARS <= overflowed * 0.6
    assert dk_jev.RETRY_DIFF_CHARS == dk_jev.MAX_DIFF_CHARS // 4


def test_a_72k_multi_file_diff_is_cut_per_file_and_keeps_every_file() -> None:
    diff = _big_diff()
    assert len(diff) >= 71_820
    text, truncated = dk_jev.truncate(diff)
    assert truncated and len(text) <= dk_jev.MAX_DIFF_CHARS
    for n in range(6):
        assert f"diff --git a/src/mod{n}.py b/src/mod{n}.py" in text  # header kept
        assert f"value_{n}_0 = " in text  # head of its hunks
        assert f"END_OF_FILE_{n}" in text  # and its tail
    assert text.count("elided for the Jev context budget") == 6
    assert dk_jev.TRUNCATION_NOTE not in text  # never one cut that drops later files


def test_many_files_at_the_retry_budget_all_stay_named_within_it() -> None:
    """Headers + markers used to be emitted whole whatever the share, so ~60 files at 10k
    overflowed and the final hard cut dropped the later files (PR #394 review)."""
    diff = _big_diff(files=60, total=120_000)
    text, truncated = dk_jev.truncate(diff, max_chars=dk_jev.RETRY_DIFF_CHARS)
    assert truncated and len(text) <= dk_jev.RETRY_DIFF_CHARS
    for n in range(60):
        assert f"diff --git a/src/mod{n}.py b/src/mod{n}.py" in text, n
    assert dk_jev.TRUNCATION_NOTE not in text


def test_the_72k_case_still_keeps_head_and_tail_at_both_budgets() -> None:
    for budget in (dk_jev.MAX_DIFF_CHARS, dk_jev.RETRY_DIFF_CHARS):
        text, _ = dk_jev.truncate(_big_diff(), max_chars=budget)
        assert len(text) <= budget
        for n in range(6):
            assert f"value_{n}_0 = " in text and f"END_OF_FILE_{n}" in text, (budget, n)


def test_only_stubs_that_overflow_fall_back_to_one_cut() -> None:
    text, truncated = dk_jev.truncate(_big_diff(files=60, total=120_000), max_chars=2_000)
    assert truncated and text.endswith(dk_jev.TRUNCATION_NOTE)
    assert len(text) <= 2_000 and "diff --git a/src/mod0.py" in text


def test_truncation_leaves_small_files_whole_and_cuts_the_big_one() -> None:
    small = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n+tiny\n"
    big = _big_diff(files=1, total=30_000)
    text, truncated = dk_jev.truncate(small + big, max_chars=5_000)
    assert truncated and len(text) <= 5_000
    assert text.startswith(small) and "END_OF_FILE_0" in text


def test_is_too_large_matches_the_context_error_only() -> None:
    assert dk_jev.is_too_large(TooLarge())
    assert not dk_jev.is_too_large(ConnectionError("openrouter unreachable"))
    server_error = TooLarge()
    server_error.status = 500
    assert not dk_jev.is_too_large(server_error)


def test_a_too_large_diff_is_retried_once_smaller_and_the_retry_verdict_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client = ScriptedClient(TooLarge(), _answers(0.02, "unrelated", 0.95, stub_F1=0.05))
    assert _big_gate(tmp_path, client) == 1  # the retry's confident fail, enforced
    first, retry = client.diffs
    assert len(retry) <= dk_jev.RETRY_DIFF_CHARS < len(first) <= dk_jev.MAX_DIFF_CHARS
    assert all(f"END_OF_FILE_{n}" in retry for n in range(6))
    row = _last_row(tmp_path)
    assert row["decision"] == "fail" and row["retried"] is True
    assert row["diff_chars"] == len(retry) and row["first_diff_chars"] == len(first)
    assert row["truncated"] is True and "max_tokens_exceeded" in row["first_error"]
    assert "retrying" in capsys.readouterr().out
    assert all(state["note"] == dk_jev.ELIDED_NOTE for state in client.states)
    assert len(client.states[1]["changes"]) == 6  # the retry still reviews every file


@pytest.mark.parametrize(("on_error", "code"), [("open", 0), ("block", 1)])
def test_two_too_large_failures_are_skipped_too_large_with_a_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], on_error: str, code: int
) -> None:
    client = ScriptedClient(TooLarge(), TooLarge())
    assert _big_gate(tmp_path, client, on_error=on_error) == code
    assert len(client.diffs) == 2  # retried once, never twice
    row = _last_row(tmp_path)
    assert row["decision"] == dk_jev.SKIPPED_TOO_LARGE == "skipped_too_large"
    assert row["retried"] is True and row["task_id"] == "T030"
    assert "max_tokens_exceeded" in row["error"]
    out = capsys.readouterr().out
    assert "skipped_too_large" in out and "not reviewed" in out


def test_an_outage_on_a_large_diff_is_still_an_outage(tmp_path: Path) -> None:
    client = ScriptedClient(ConnectionError("openrouter unreachable"))
    assert _big_gate(tmp_path, client, on_error="block") == 1
    row = _last_row(tmp_path)
    assert row["decision"] == "error" and row["retried"] is False
    assert len(client.diffs) == 1


# --- the gate command end to end (dkify vendoring) --------------------------------

def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, capture_output=True)
    return tmp_path


def _no_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any `import typesafe_sdk` fail loudly, so a test proves it never happened."""
    import sys

    monkeypatch.setitem(sys.modules, "typesafe_sdk", None)


def test_gate_off_exits_0_without_touching_git_diff_or_sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    _write_config(root, "jev:\n  mode: 'off'\n")
    monkeypatch.chdir(root)
    _no_sdk(monkeypatch)
    monkeypatch.setattr(dk_jev, "collect_diff", lambda *a: pytest.fail("diff collected"))
    monkeypatch.setenv("DK_TASK_ID", "T004")
    monkeypatch.setenv("DK_FEATURE", "001-probe")
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    assert dk_jev.main(["gate"]) == 0
    assert capsys.readouterr().out.startswith("jev: off")


def test_gate_env_override_beats_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    _write_config(root, CONFIG)  # enforce
    monkeypatch.chdir(root)
    _no_sdk(monkeypatch)
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert dk_jev.main(["gate"]) == 0
    assert "jev: off" in capsys.readouterr().out


def test_gate_without_a_key_fails_open_in_shadow_and_blocks_on_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    _no_sdk(monkeypatch)
    for var in ("OPENROUTER_API_KEY", "DK_JEV_MODE", "DK_JEV_ON_ERROR"):
        monkeypatch.delenv(var, raising=False)
    args = ["gate", "--task-text", "Add a counter", "--diff-file", str(tmp_path / "d.diff")]
    (tmp_path / "d.diff").write_text("diff --git a/src/c.py b/src/c.py\n+def count(): ...\n")
    assert dk_jev.main(args) == 0
    assert "OPENROUTER_API_KEY not set" in capsys.readouterr().out
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    assert dk_jev.main(args) == 1


def test_a_broken_gate_is_an_outage_never_a_traceback_or_127(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    monkeypatch.delenv("DK_JEV_MODE", raising=False)
    monkeypatch.delenv("DK_JEV_ON_ERROR", raising=False)

    def boom(*_a: object) -> str:
        raise RuntimeError("git diff: bad revision")

    monkeypatch.setattr(dk_jev, "collect_diff", boom)
    args = ["gate", "--task-text", "Add a counter", "--base", "nope"]
    assert dk_jev.main(args) == 0
    assert "failing open" in capsys.readouterr().out
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    assert dk_jev.main(args) == 1


# --- dkify#357: every early return leaves a row ------------------------------------

def _rows(root: Path) -> list[dict]:
    log = root / ".dk" / "telemetry" / "jev" / "gate.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []


@pytest.fixture
def gate_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = _repo(tmp_path)
    monkeypatch.chdir(root)
    _no_sdk(monkeypatch)
    for var in ("OPENROUTER_API_KEY", "DK_JEV_MODE", "DK_JEV_ON_ERROR", "DK_TASK_ID",
                "DK_FEATURE", "DK_PRE_SHA"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DK_RUN_ID", "run-1")
    return root


def _assert_skipped(root: Path, reason: str, *, task_id: str, feature: str) -> dict:
    rows = _rows(root)
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["decision"] == "skipped" and row["reason"] == reason
    assert reason in dk_jev.SKIP_REASONS
    assert row["task_id"] == task_id and row["feature"] == feature
    assert row["mode"] == "shadow" and row["run_id"] == "run-1" and row["ts"]
    return row


def test_no_task_context_writes_a_skipped_row(gate_repo: Path) -> None:
    assert dk_jev.main(["gate"]) == 0
    _assert_skipped(gate_repo, "no_task_context", task_id="", feature="")


def test_a_task_missing_from_tasks_md_writes_a_skipped_row(
    gate_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = gate_repo / ".dk" / "specs" / "001-probe"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text(TASKS_MD)
    monkeypatch.setenv("DK_TASK_ID", "T999")
    monkeypatch.setenv("DK_FEATURE", "001-probe")
    assert dk_jev.main(["gate"]) == 0
    _assert_skipped(gate_repo, "task_not_found", task_id="T999", feature="001-probe")


def test_a_diff_with_nothing_reviewable_writes_a_skipped_row(gate_repo: Path) -> None:
    diff = gate_repo / "d.diff"
    diff.write_text("diff --git a/.dk/config.yaml b/.dk/config.yaml\n+jev: {}\n")
    args = ["gate", "--task-text", "Tune config", "--task-id", "T002", "--feature", "f",
            "--diff-file", str(diff)]
    assert dk_jev.main(args) == 0
    row = _assert_skipped(gate_repo, "no_reviewable_diff", task_id="T002", feature="f")
    assert row["diff_chars"] > 0


def test_a_skip_row_that_cannot_be_written_is_still_a_skip_under_block(
    gate_repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Bugbot on #397: an unwritable gate.jsonl must not turn a skip into an outage, which
    # `on_error: block` answers with exit 1 and a rolled-back task.
    monkeypatch.setenv("DK_JEV_ON_ERROR", "block")
    (gate_repo / ".dk" / "telemetry").mkdir(parents=True, exist_ok=True)
    (gate_repo / ".dk" / "telemetry" / "jev").write_text("a file where the log dir goes")
    assert dk_jev.main(["gate"]) == 0
    assert "could not record the skip" in capsys.readouterr().err


@pytest.mark.parametrize(("on_error", "code"), [("open", 0), ("block", 1)])
def test_a_missing_key_writes_a_skipped_row_and_keeps_its_exit_code(
    gate_repo: Path, monkeypatch: pytest.MonkeyPatch, on_error: str, code: int
) -> None:
    monkeypatch.setenv("DK_JEV_ON_ERROR", on_error)
    diff = gate_repo / "d.diff"
    diff.write_text("diff --git a/src/c.py b/src/c.py\n+def count(): ...\n")
    args = ["gate", "--task-text", "Add a counter", "--diff-file", str(diff)]
    assert dk_jev.main(args) == code
    row = _assert_skipped(gate_repo, "no_api_key", task_id="adhoc", feature="")
    assert row["on_error"] == on_error


def test_a_broken_gate_writes_an_error_row(
    gate_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object) -> str:
        raise RuntimeError("git diff: bad revision")

    monkeypatch.setattr(dk_jev, "collect_diff", boom)
    assert dk_jev.main(["gate", "--task-text", "x", "--task-id", "T7", "--base", "nope"]) == 0
    (row,) = _rows(gate_repo)
    assert row["decision"] == "error" and row["reason"] == "gate_error"
    assert row["task_id"] == "T7" and "bad revision" in row["error"]


def test_mode_off_still_writes_nothing(gate_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`off` means no work at all; the skip rows are for a gate that is on."""
    monkeypatch.setenv("DK_JEV_MODE", "off")
    assert dk_jev.main(["gate"]) == 0
    assert _rows(gate_repo) == []


def test_openrouter_client_falls_back_when_the_model_is_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SDK boundary, faked: no network, and `typesafe-sdk` need not be installed."""
    import sys
    import types

    asked: list[str] = []

    class NotFound(Exception):
        pass

    class Answer:
        def __init__(self, data: dict) -> None:
            self.data = data

        def model_dump(self) -> dict:
            return self.data

    class Client:
        def __init__(self, api_key: str, base_url: str, timeout: float, retry: object) -> None:
            assert api_key == "sk-test" and base_url == dk_jev.OPENROUTER_BASE_URL
            # Bounded: an HTTP timeout per request and a retry budget per call, so two calls
            # (model, then fallback) finish inside jev_gate.py's 80s deadline.
            assert timeout == dk_jev.HTTP_TIMEOUT_S
            assert retry.timeout == dk_jev.RETRY_BUDGET_S
            assert dk_jev.RETRY_BUDGET_S + dk_jev.HTTP_TIMEOUT_S < 80

        def __enter__(self) -> "Client":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def system_one(self, state: dict, questions: dict, model: str) -> object:
            asked.append(model)
            if model == dk_jev.DEFAULT_MODEL:
                raise NotFound(model)
            return types.SimpleNamespace(
                model=model,
                answers={"implements": Answer({"type": "noul", "noul": 0.9})},
                usage=types.SimpleNamespace(input_tokens=321),
            )

    class RetryPolicy:
        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

    fake = types.ModuleType("typesafe_sdk")
    fake.RetryPolicy = RetryPolicy  # type: ignore[attr-defined]
    fake.TypeSafeClient = Client  # type: ignore[attr-defined]
    fake.TypeSafeNotFoundError = NotFound  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "typesafe_sdk", fake)

    result = dk_jev.OpenRouterJev("sk-test").ask({"task": {}, "changes": {}}, dk_jev.build_questions()[0])
    assert asked == [dk_jev.DEFAULT_MODEL, dk_jev.FALLBACK_MODEL]
    assert result.model == dk_jev.FALLBACK_MODEL and result.input_tokens == 321
    assert result.answers["implements"]["noul"] == 0.9


# --- calibration cases -----------------------------------------------------------

CASES = sorted((Path(dk_jev.__file__).parent / "cases").glob("*.json"))


def test_the_calibration_set_ships_whole() -> None:
    assert len(CASES) == 11


@pytest.mark.parametrize("case_file", CASES, ids=lambda p: p.stem)
def test_calibration_case_is_well_formed(case_file: Path) -> None:
    case = json.loads(case_file.read_text())
    assert case["expect"] in {"pass", "fail", "uncertain"}
    assert case["task"].strip()
    assert isinstance(case.get("files", []), list)
    diff_text, _ = dk_jev.truncate(dk_jev.filter_diff(case["diff"]))
    assert diff_text.strip(), "a case whose whole diff is filtered out judges nothing"


def test_the_api_key_comes_from_the_main_checkouts_env_local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`.env.local` is gitignored, so a dkd worktree never has one; the main checkout does."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "task", str(wt))
    (repo / ".env.local").write_text("OPENROUTER_API_KEY=sk-main\n")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.chdir(wt)
    assert dk_jev.load_api_key() == "sk-main"
