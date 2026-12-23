"""Tilly-tally feedback #1: a repo without git. `feature new` must still work, the feature
becomes the active one, and later commands find it without --feature."""

import json


def test_feature_new_without_git_records_the_active_feature(dk, tmp_path):
    repo = tmp_path / "nogit"
    repo.mkdir()
    dk.ok("init", "--agents", "claude", cwd=repo)
    res = dk("--json", "feature", "new", "tally expense tracker", cwd=repo)
    assert res.returncode == 0, res.stdout + res.stderr
    result = [json.loads(l) for l in res.stdout.splitlines() if '"result"' in l][-1]
    assert result["feature"] == "001-tally-expense-tracker" and result["branch"] is None
    assert "None" not in res.stdout.replace('"branch": null', "")
    (repo / ".dk/specs/001-tally-expense-tracker/tasks.md").write_text("- [ ] T001 Do it — `a.py`\n")
    shown = dk("--json", "tasks", cwd=repo)
    assert shown.returncode == 0, shown.stdout + shown.stderr
    doctor = dk("doctor", cwd=repo)
    assert "not a git repository" in doctor.stdout


def test_feature_use_switches_the_active_feature(dk, tmp_path):
    repo = tmp_path / "nogit2"
    repo.mkdir()
    dk.ok("init", "--agents", "claude", cwd=repo)
    dk.ok("feature", "new", "first", cwd=repo)
    dk.ok("feature", "new", "second", cwd=repo)
    dk.ok("feature", "use", "001", cwd=repo)
    shown = dk("--json", "feature", "show", cwd=repo)
    assert '"feature": "001-first"' in shown.stdout
