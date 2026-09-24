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
