"""The recorded active feature holds on the branch it was recorded on (plan-gate, 2026-10-20)."""

from __future__ import annotations

from _entries import env, git, project  # noqa: F401
from dkify import features, hooks


def test_a_switch_to_an_unrelated_branch_drops_the_recorded_feature(project):
    """`feature new` left 792-app-contract-checks recorded; on runners-fix (no feature) plan-gate still judged edits
    by 792's missing plan.md and said 'switch branch for an unrelated fix', though the branch was switched."""
    (project / ".dk" / "specs" / "792-app").mkdir(parents=True)
    git(project, "commit", "-q", "--allow-empty", "-m", "base")
    git(project, "switch", "-q", "-c", "work-on-main")
    features.set_active(project, "792-app")  # `feature new --no-branch`: recorded on this branch
    assert features.active(project) == "792-app"
    assert "no plan.md" in (hooks.plan_gate_reason(project, "src/app.py") or "")
    git(project, "switch", "-q", "-c", "runners-fix")
    assert features.active(project) is None and hooks.plan_gate_reason(project, "src/app.py") is None
    git(project, "switch", "-q", "work-on-main")
    assert features.active(project) == "792-app"


def test_a_one_line_pointer_from_before_still_holds_anywhere(project):
    (project / ".dk" / "specs" / "001-old").mkdir(parents=True)
    (project / features.ACTIVE).parent.mkdir(parents=True, exist_ok=True)
    (project / features.ACTIVE).write_text("001-old\n")
    git(project, "commit", "-q", "--allow-empty", "-m", "base")
    git(project, "switch", "-q", "-c", "elsewhere")
    assert features.active(project) == "001-old"
