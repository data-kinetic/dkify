"""Tool annotations do not void a certificate; content edits do; old certificates survive."""

import subprocess

import pytest

from dkify.graph.fingerprint import FINGERPRINT
from dkify.ledger import Ledger, Run, make_run_id, utc_now
from dkify.pipeline.refinement import (
    PHASES,
    RefinementRequired,
    artifact_evidence,
    require_refinement,
)
from tests.test_implement_engine import project  # noqa: F401  (fixture: adopted + committed)

TASKS = ".dk/specs/001-x/tasks.md"


def _commit(root, message):
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", message], cwd=root, check=True, capture_output=True)


def _save_legacy(root):
    """A certificate exactly as dkify <= 6d0953b recorded it: legacy digest, no stamp."""
    Ledger(root).save(Run(
        run_id=make_run_id("dk-refinement-adopt", "dkify"), command="dk-refinement-adopt",
        kind="phase", feature="001-x", started_at=utc_now(), ended_at=utc_now(), outcome="done",
        result={"refinement": {"schema": "dk.refinement.v1", "mode": "adopt",
                               "artifacts": artifact_evidence(root, "001-x", scheme=None),
                               "clarify_evidence": None, "phases": list(PHASES)}},
    ))


def test_new_certificates_are_stamped(project):
    assert require_refinement(project, "001-x")["fingerprint"] == FINGERPRINT


@pytest.mark.parametrize("edit", [
    lambda t: t.replace("T001 First", "T001 [model:impl-premium] First"),
    lambda t: t.replace("T001 First", "T001 [kind:code] First"),
    lambda t: t.replace("[needs:T001] ", ""),
    lambda t: t.replace("- [ ] T001", "- [ ] ⏸ T001 (deferred — operator-sign-off)"),
    lambda t: t.replace("\n", "  \n"),
], ids=["allocate-model", "kind", "needs", "stage-defer", "trailing-ws"])
def test_tooling_edits_do_not_void_the_certificate(project, edit):
    path = project / TASKS
    path.write_text(edit(path.read_text()))
    require_refinement(project, "001-x")


def test_task_content_edits_still_void_it_and_say_which_file(project):
    path = project / TASKS
    path.write_text(path.read_text().replace("Second thing", "Second thing, plus a cache"))
    with pytest.raises(RefinementRequired, match=r"stale \(.*tasks\.md changed since certification\)"):
        require_refinement(project, "001-x")


def test_an_analyze_fix_to_the_spec_voids_it(project):
    spec = project / ".dk/specs/001-x/spec.md"
    spec.write_text(spec.read_text() + "\nFR-009: a new requirement.\n")
    with pytest.raises(RefinementRequired, match=r"spec\.md changed"):
        require_refinement(project, "001-x")


def test_a_legacy_certificate_still_holds_on_unchanged_and_ticked_text(project):
    _save_legacy(project)
    require_refinement(project, "001-x")
    path = project / TASKS
    path.write_text(path.read_text().replace("- [ ] T001", "- [x] T001"))
    assert "fingerprint" not in require_refinement(project, "001-x")


def test_a_legacy_certificate_survives_marker_edits_proven_from_history(project):
    _save_legacy(project)  # of the text the fixture committed
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [model:impl-premium] First")
                    .replace("- [ ] T002", "- [ ] ⏸ T002 (deferred — hw)"))
    assert "fingerprint" not in require_refinement(project, "001-x")


def test_a_legacy_certificate_is_not_rescued_by_a_content_edit(project):
    _save_legacy(project)
    path = project / TASKS
    path.write_text(path.read_text().replace("First thing", "Different thing"))
    with pytest.raises(RefinementRequired, match="stale"):
        require_refinement(project, "001-x")


def test_a_legacy_certificate_of_uncommitted_text_is_stale_not_guessed(project):
    path = project / TASKS
    path.write_text(path.read_text() + "- [ ] T004 Fourth — `src/d.txt`\n")  # never committed
    _save_legacy(project)
    path.write_text(path.read_text().replace("T004 Fourth", "T004 [kind:code] Fourth"))
    with pytest.raises(RefinementRequired, match="stale"):
        require_refinement(project, "001-x")


def test_a_crlf_legacy_certificate_is_rescued_from_history(project):
    path = project / TASKS
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _commit(project, "crlf")
    _save_legacy(project)
    path.write_bytes(path.read_bytes().replace(b"T001 First", b"T001 [kind:code] First"))
    assert "fingerprint" not in require_refinement(project, "001-x")


def test_a_certificate_from_a_newer_dkify_is_refused_not_misread(project):
    record = Ledger(project).latest(command="dk-refinement-adopt")
    full = Ledger(project).load(record["run_id"])
    full["result"]["refinement"]["fingerprint"] = "dk.tasks-fingerprint.v9"
    Ledger(project).save(Run(
        run_id=make_run_id("dk-refinement-adopt", "dkify"), command="dk-refinement-adopt",
        kind="phase", feature="001-x", started_at=utc_now(), ended_at=utc_now(),
        outcome="done", result=full["result"],
    ))
    with pytest.raises(RefinementRequired, match="newer dkify"):
        require_refinement(project, "001-x")


# --- Fix round 1 -------------------------------------------------------------------------

import shutil  # noqa: E402

from dkify.pipeline import refinement  # noqa: E402

UNPROVEN = r"predates dk\.tasks-fingerprint\.v1 and the certified tasks\.md wasn't found"


def _save_legacy_evidence(root, artifacts, feature="001-x"):
    Ledger(root).save(Run(
        run_id=make_run_id("dk-refinement-adopt", "dkify"), command="dk-refinement-adopt",
        kind="phase", feature=feature, started_at=utc_now(), ended_at=utc_now(), outcome="done",
        result={"refinement": {"schema": "dk.refinement.v1", "mode": "adopt",
                               "artifacts": artifacts, "clarify_evidence": None,
                               "phases": list(PHASES)}},
    ))


def _toggle_tick(path):
    text = path.read_text()
    path.write_text(text.replace("- [ ] T001", "- [x] T001") if "- [ ] T001" in text
                    else text.replace("- [x] T001", "- [ ] T001"))


def test_a_rescued_legacy_certificate_survives_a_long_implement_run(project):
    """implement_task commits a tick per task; tick-only revisions must not use up the budget."""
    _save_legacy(project)
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [model:impl-premium] First"))
    _commit(project, "allocate")
    for i in range(60):
        _toggle_tick(path)
        _commit(project, f"tick {i}")
    refinement._LEGACY_MEMO.clear()
    assert "fingerprint" not in require_refinement(project, "001-x")


def test_the_history_budget_counts_content_revisions(project, monkeypatch):
    monkeypatch.setattr(refinement, "LEGACY_HISTORY_LIMIT", 3)
    _save_legacy(project)
    path = project / TASKS
    original = path.read_text()
    marked = original.replace("T001 First", "T001 [kind:code] First")  # same content as original
    for i in range(3):  # three content detours, each undone: 3 counted revisions, within budget
        path.write_text(original.replace("First thing", f"Detour {i}"))
        _commit(project, f"detour {i}")
        path.write_text(marked)
        _commit(project, f"undo {i}")
    refinement._LEGACY_MEMO.clear()
    require_refinement(project, "001-x")
    path.write_text(original.replace("First thing", "Detour 3"))  # a fourth: beyond the budget
    _commit(project, "detour 3")
    path.write_text(marked)
    refinement._LEGACY_MEMO.clear()
    with pytest.raises(RefinementRequired, match=UNPROVEN):
        require_refinement(project, "001-x")


def test_a_rescue_is_remembered_for_the_process(project):
    _save_legacy(project)
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [kind:code] First"))
    refinement._LEGACY_MEMO.clear()
    require_refinement(project, "001-x")
    shutil.rmtree(project / ".git")  # history gone: only the memo can still prove it
    require_refinement(project, "001-x")


def test_uncommitted_legacy_text_says_it_is_unproven_not_changed(project):
    path = project / TASKS
    path.write_text(path.read_text() + "- [ ] T004 Fourth — `src/d.txt`\n")
    _save_legacy(project)
    path.write_text(path.read_text().replace("T004 Fourth", "T004 [kind:code] Fourth"))
    with pytest.raises(RefinementRequired, match=UNPROVEN) as caught:
        require_refinement(project, "001-x")
    assert "dkify graph adopt --feature 001-x" in str(caught.value)
    assert "changed since certification" not in str(caught.value)


def test_a_legacy_content_edit_found_in_history_reads_as_a_content_change(project):
    _save_legacy(project)
    path = project / TASKS
    path.write_text(path.read_text().replace("First thing", "Different thing"))
    with pytest.raises(RefinementRequired, match=r"tasks\.md changed since certification"):
        require_refinement(project, "001-x")


def test_a_newer_fingerprint_says_upgrade_not_changed(project):
    record = Ledger(project).latest(command="dk-refinement-adopt")
    full = Ledger(project).load(record["run_id"])
    full["result"]["refinement"]["fingerprint"] = "dk.tasks-fingerprint.v9"
    Ledger(project).save(Run(
        run_id=make_run_id("dk-refinement-adopt", "dkify"), command="dk-refinement-adopt",
        kind="phase", feature="001-x", started_at=utc_now(), ended_at=utc_now(),
        outcome="done", result=full["result"],
    ))
    with pytest.raises(RefinementRequired,
                       match=r"written by a newer dkify \(fingerprint 'dk\.tasks-fingerprint\.v9'\); upgrade dkify") as caught:
        require_refinement(project, "001-x")
    assert "changed since certification" not in str(caught.value)


def test_without_git_a_legacy_marker_edit_is_unproven_not_a_crash(project):
    _save_legacy(project)
    shutil.rmtree(project / ".git")
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [kind:code] First"))
    refinement._LEGACY_MEMO.clear()
    with pytest.raises(RefinementRequired, match=UNPROVEN):
        require_refinement(project, "001-x")


def test_a_shallow_clone_beyond_the_certified_revision_is_unproven(project, tmp_path_factory):
    evidence = artifact_evidence(project, "001-x", scheme=None)  # of the committed base text
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [kind:code] First"))
    _commit(project, "allocate")
    clone = tmp_path_factory.mktemp("shallow") / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{project}", str(clone)],
                   check=True, capture_output=True)
    _save_legacy_evidence(clone, evidence)
    refinement._LEGACY_MEMO.clear()
    with pytest.raises(RefinementRequired, match=UNPROVEN):
        require_refinement(clone, "001-x")
    _save_legacy_evidence(project, evidence)  # the same certificate, full history: proven
    require_refinement(project, "001-x")


def test_a_project_below_the_repository_top_level_is_rescued(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_TELEMETRY", "0")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", name, value], cwd=tmp_path, check=True)
    root = tmp_path / "service"
    feature = root / ".dk/specs/001-x"
    feature.mkdir(parents=True)
    (feature / "spec.md").write_text("# F\n## Clarifications\nAccepted.\n")
    (feature / "plan.md").write_text("# Plan\nDo it.\n")
    (feature / "tasks.md").write_text("- [ ] T001 First thing — `src/a.txt`\n")
    _save_legacy_evidence(root, artifact_evidence(root, "001-x", scheme=None))
    _commit(tmp_path, "base")
    tasks = feature / "tasks.md"
    tasks.write_text(tasks.read_text().replace("T001 First", "T001 [kind:code] First"))
    refinement._LEGACY_MEMO.clear()
    assert "fingerprint" not in require_refinement(root, "001-x")


# --- Final wave F2: the history reader never raises out of require_refinement ----------

class _DeadPipe:
    def write(self, _data):
        raise BrokenPipeError(32, "Broken pipe")

    def flush(self):
        raise BrokenPipeError(32, "Broken pipe")

    def close(self):
        raise BrokenPipeError(32, "Broken pipe")


class _DeadBatch:
    """A `git cat-file --batch` that died before the first request: every step raises."""

    def __init__(self, *_args, **_kwargs):
        self.stdin = _DeadPipe()
        self.stdout = None

    def kill(self):
        raise ProcessLookupError

    def wait(self):
        raise OSError("already reaped")


def _patch_batch(monkeypatch, factory):
    """Replace only the `git cat-file --batch` spawn; `subprocess.run` also uses Popen."""
    real_popen = subprocess.Popen

    def popen(args, *rest, **kwargs):
        if list(args[:2]) == ["git", "cat-file"]:
            return factory(real_popen, args, *rest, **kwargs)
        return real_popen(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", popen)


def _dead(_real, *_args, **_kwargs):
    return _DeadBatch()


def test_a_dead_batch_process_reads_as_not_found(project, monkeypatch):
    _patch_batch(monkeypatch, _dead)
    assert list(refinement._history_blobs(project, TASKS)) == []


def test_a_dead_batch_process_leaves_a_legacy_certificate_unproven_not_crashed(project, monkeypatch):
    _save_legacy(project)
    path = project / TASKS
    path.write_text(path.read_text().replace("T001 First", "T001 [kind:code] First"))
    refinement._LEGACY_MEMO.clear()
    _patch_batch(monkeypatch, _dead)
    with pytest.raises(RefinementRequired, match=UNPROVEN):
        require_refinement(project, "001-x")


def test_a_batch_process_killed_mid_iteration_ends_the_walk_cleanly(project, monkeypatch):
    path = project / TASKS
    for i in range(3):
        path.write_text(path.read_text() + f"- [ ] T00{4 + i} More {i} — `src/m{i}.txt`\n")
        _commit(project, f"more {i}")
    spawned = []

    def recording(real_popen, *args, **kwargs):
        proc = real_popen(*args, **kwargs)
        spawned.append(proc)
        return proc

    _patch_batch(monkeypatch, recording)
    walk = refinement._history_blobs(project, TASKS)
    assert "T006" in next(walk)
    spawned[0].kill()
    spawned[0].wait()
    assert list(walk) == [], "a dead child ends the walk; nothing raises"
