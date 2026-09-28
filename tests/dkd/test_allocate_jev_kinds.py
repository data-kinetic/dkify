"""Allocation takes a confident Jev kind over the regex, never over the author. [TESTE]

No uv, no SDK, no network: the launcher is faked (a `runner` stand-in, or a stub script
at `.dk/scripts/typesafe/jev_run.py` that prints the JSON the real one would).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dkd.allocator import (
    JEV_KIND_MIN_CONFIDENCE,
    JEV_LAUNCHER_REL,
    JevKinds,
    allocate_feature,
    jev_kinds,
)
from dkd.router import resolve
from dkd.tasks import load_tasks_md, recommendation_path
from tests.dkd._roster import KIND_ROUTES, roster

FEATURE = "001-probe"
#: T001 is the author's (docs), T002-T004 are regex `code` (fallback), T005 is done.
TASKS_MD = """\
# Tasks

## Phase 2: Build

- [ ] T001 [kind:docs] Wire the payment webhook handler into the router — `src/app/hooks.py`
- [ ] T002 Add a CI job that runs the migration suite on every pull request — `.github/workflows/ci.yml`
- [ ] T003 Wire the payment webhook handler into the router with retries — `src/app/router.py`
- [ ] T004 Wire the refund webhook handler into the router with retries — `src/app/refunds.py`
- [x] T005 Wire the old handler — `src/app/old.py`
"""


def _project(tmp_path: Path) -> Path:
    tasks = tmp_path / ".dk" / "specs" / FEATURE / "tasks.md"
    tasks.parent.mkdir(parents=True)
    tasks.write_text(TASKS_MD, encoding="utf-8")
    return tasks


def _doc(kinds: dict[str, tuple[str, float]]) -> str:
    return json.dumps({"schema": "dk.jev.kinds.v1", "kinds": {
        tid: {"kind": k, "confidence": c} for tid, (k, c) in kinds.items()}})


class FakeRunner:
    """Stands in for `subprocess.run` of the launcher; records every call."""

    def __init__(self, stdout: str = "", exc: BaseException | None = None) -> None:
        self.stdout, self.exc, self.calls = stdout, exc, []

    def __call__(self, cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        self.calls.append((cmd, kwargs))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(cmd, 0, self.stdout, "")


def _launcher(root: Path) -> None:
    path = root / JEV_LAUNCHER_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# stub\n")


def _kinds_via(runner: FakeRunner):
    return lambda root, feature, tasks: jev_kinds(root, feature, tasks, runner=runner)


@pytest.fixture(autouse=True)
def _jev_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DK_JEV_MODE", raising=False)


def test_explicit_marker_beats_confident_jev_which_beats_the_regex(tmp_path: Path) -> None:
    tasks = _project(tmp_path)
    _launcher(tmp_path)
    runner = FakeRunner(_doc({"T001": ("code", 0.99), "T002": ("setup", 0.95),
                              "T003": ("test", JEV_KIND_MIN_CONFIDENCE - 0.01)}))
    classes, _ = allocate_feature(tasks, roster(), feature=FEATURE, dry_run=True,
                                  kinds=_kinds_via(runner))
    by_id = {c.task_id: c for c in classes}
    assert (by_id["T001"].kind, by_id["T001"].kind_source) == ("docs", "marker")
    assert (by_id["T002"].kind, by_id["T002"].kind_source) == ("setup", "jev")
    assert by_id["T002"].kind_confidence == 0.95 and by_id["T002"].regex_kind == "code"
    assert (by_id["T003"].kind, by_id["T003"].kind_source) == ("code", "regex")  # below 0.8
    assert (by_id["T004"].kind, by_id["T004"].kind_source) == ("code", "regex")  # not answered
    assert "T005" not in by_id  # done rows are not allocated
    assert by_id["T002"].proposed_alias == KIND_ROUTES["setup"]
    # One launcher call, through the current interpreter, never the SDK.
    [(cmd, kwargs)] = runner.calls
    assert cmd[:2] == [sys.executable, str(tmp_path / JEV_LAUNCHER_REL)]
    assert cmd[2:5] == ["kinds", "--feature", FEATURE] and "--json" in cmd
    assert kwargs["cwd"] == tmp_path.resolve() and kwargs["timeout"]


@pytest.mark.parametrize("runner", [
    FakeRunner(exc=subprocess.TimeoutExpired(["python3"], 180)),
    FakeRunner(stdout="Traceback (most recent call last): ..."),
    FakeRunner(stdout='{"schema": "dk.jev.kinds.v1"}'),
    FakeRunner(stdout='{"kinds": {"T002": {"kind": "setup"}}}'),
    FakeRunner(stdout='{"skipped": "no_api_key", "note": "jev: OPENROUTER_API_KEY not set"}'),
    FakeRunner(stdout='{"skipped": "uv_missing", "note": "jev: uv not found"}'),
    FakeRunner(exc=OSError("no python")),
], ids=["timeout", "not-json", "no-kinds", "no-confidence", "no-key", "no-uv", "oserror"])
def test_any_failure_falls_back_to_the_regex_with_one_note(tmp_path: Path,
                                                           runner: FakeRunner) -> None:
    tasks = _project(tmp_path)
    _launcher(tmp_path)
    notes: list[str] = []
    classes, _ = allocate_feature(tasks, roster(), feature=FEATURE, kinds=_kinds_via(runner),
                                  notes=notes)
    assert all(c.kind_source in ("marker", "regex") for c in classes)
    assert [c.kind for c in classes] == ["docs", "code", "code", "code"]
    assert len(notes) == 1 and notes[0].startswith("jev") and "regex kinds" in notes[0]
    saved = json.loads(recommendation_path(tasks).read_text())
    assert saved["kinds_note"] == notes[0]


def test_off_never_calls_the_launcher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tasks = _project(tmp_path)
    _launcher(tmp_path)
    monkeypatch.setenv("DK_JEV_MODE", "off")
    runner = FakeRunner(exc=AssertionError("the launcher was called while Jev is off"))
    notes: list[str] = []
    classes, _ = allocate_feature(tasks, roster(), feature=FEATURE, kinds=_kinds_via(runner),
                                  notes=notes)
    assert runner.calls == []
    assert {c.kind_source for c in classes} == {"marker", "regex"}
    assert notes == ["jev kinds: off (DK_JEV_MODE); regex kinds"]


def test_no_launcher_in_the_project_is_the_regex(tmp_path: Path) -> None:
    tasks = _project(tmp_path)
    runner = FakeRunner(exc=AssertionError("called"))
    notes: list[str] = []
    allocate_feature(tasks, roster(), feature=FEATURE, kinds=_kinds_via(runner), notes=notes)
    assert runner.calls == [] and "not found" in notes[0]


def test_routing_records_each_kinds_source_and_keeps_jevs_lane(tmp_path: Path) -> None:
    tasks = _project(tmp_path)
    _launcher(tmp_path)
    runner = FakeRunner(_doc({"T002": ("setup", 0.97), "T003": ("code", 0.99)}))
    notes: list[str] = []
    allocate_feature(tasks, roster(), feature=FEATURE, kinds=_kinds_via(runner), notes=notes)
    saved = json.loads(recommendation_path(tasks).read_text())
    assert notes == [] and "kinds_note" not in saved
    assert saved["kinds"] == {
        "T001": {"kind": "docs", "source": "marker"},
        "T002": {"kind": "setup", "source": "jev", "confidence": 0.97, "regex_kind": "code"},
        "T003": {"kind": "code", "source": "jev", "confidence": 0.99},
        "T004": {"kind": "code", "source": "regex"},
    }
    # The router re-infers kinds by regex, so a Jev kind that changes the lane is written
    # down even when it came from the kind route; an agreeing one is not.
    assert saved["recommendations"] == {"T002": KIND_ROUTES["setup"]}
    routed = {t.task_id: resolve(t, roster()).alias
              for t in load_tasks_md(tasks, feature=FEATURE) if not t.done}
    assert routed["T002"] == KIND_ROUTES["setup"]
    assert routed["T003"] == routed["T004"] == KIND_ROUTES["code"]


def test_kinds_none_skips_jev_entirely(tmp_path: Path) -> None:
    tasks = _project(tmp_path)
    classes, _ = allocate_feature(tasks, roster(), feature=FEATURE, dry_run=True, kinds=None)
    assert {c.kind_source for c in classes} == {"marker", "regex"}


def test_the_launcher_protocol_end_to_end_through_a_real_subprocess(tmp_path: Path) -> None:
    """A stub launcher at the real path, run with the real `subprocess.run`."""
    tasks = _project(tmp_path)
    path = tmp_path / JEV_LAUNCHER_REL
    path.parent.mkdir(parents=True)
    path.write_text("import sys\nassert sys.argv[1:4] == ['kinds', '--feature', "
                    f"{FEATURE!r}]\nprint('jev: a stray note line')\n"
                    f"print({_doc({'T004': ('refactor', 0.9)})!r})\n")
    result = jev_kinds(tmp_path, FEATURE, tasks)
    assert result == JevKinds(kinds={"T004": ("refactor", 0.9)})


@pytest.mark.parametrize("stdout", [
    # A settings note on stdout, then the document pretty-printed (an older dk_jev.py).
    "jev: could not parse the `jev:` block in .dk/config.yaml; using the defaults\n"
    + json.dumps(json.loads(_doc({"T002": ("setup", 0.95)})), indent=2) + "\n",
    # The same note, then the one compact line `kinds --json` prints now.
    "jev: ignoring invalid mode='x'\n" + _doc({"T002": ("setup", 0.95)}) + "\n",
], ids=["note-then-pretty", "note-then-compact"])
def test_jev_answers_survive_a_note_printed_before_the_json(tmp_path: Path, stdout: str) -> None:
    tasks = _project(tmp_path)
    _launcher(tmp_path)
    result = jev_kinds(tmp_path, FEATURE, tasks, runner=FakeRunner(stdout))
    assert result == JevKinds(kinds={"T002": ("setup", 0.95)})
