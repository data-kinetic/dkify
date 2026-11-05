"""The `guardrails` leg of `dkify check` (feature 022, FR-005, FR-006, SC-002; research R4): a workflow that retries a
job, marks a required job `continue-on-error`, filters a gate by path, or merges on a check that may not be the branch
head fails the leg naming file and line; an expired quarantine marker in a test fails naming the test and the issue.
Every negative is paired with its control: the committed workflows pass, a future quarantine passes, a `# ladder: <id>`
exception passes when the id exists in `.dk/ci/ladder.json`.

Red first: these tests skip until T006 lands `check.leg_guardrails`."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dkify import check

pytestmark = pytest.mark.skipif(not hasattr(check, "leg_guardrails"), reason="T006 lands the guardrails leg")

HUB = Path(__file__).resolve().parents[5]
PLANTS = Path(__file__).resolve().parent / "fixtures" / "ci-review" / "workflows"
# built from pieces so this file is not itself an expired marker when the hub's own check scans it
MARKER = "quarantine #"
EXPIRED = MARKER + "12 until 2026-01-01: flips on alternate runs"
FUTURE = MARKER + "13 until 2099-01-01: flips on alternate runs"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / "tests").mkdir()
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    return root


def leg(root: Path) -> dict:
    return check.leg_guardrails(root, {"cfg": {}, "violations": []})


def plant(root: Path, name: str) -> Path:
    target = root / ".github" / "workflows" / "ci.yml"
    shutil.copy(PLANTS / name, target)
    return target


# ----------------------------------------------------------------------------- workflows (FR-006)


@pytest.mark.parametrize("name, rule, needle", [
    ("retry.yml", "retry", "nick-fields/retry"),
    ("continue-on-error.yml", "continue-on-error", "continue-on-error: true"),
    ("paths.yml", "paths", "paths-ignore:"),
    ("stale-head.yml", "stale-head", "gh pr merge"),
    ("indent.yml", "continue-on-error", "continue-on-error: true"),
    ("flow.yml", "paths", "paths:"),
])
def test_each_planted_workflow_fails_the_leg_naming_the_file_and_the_line(project: Path, name: str, rule: str, needle: str) -> None:
    plant(project, name)
    out = leg(project)
    assert out["leg"] == "guardrails" and out["status"] == "FAIL", out
    hits = [f for f in out["findings"] if f["rule"] == rule]
    assert len(hits) == 1, out["findings"]
    hit = hits[0]
    assert hit["file"] == ".github/workflows/ci.yml" and isinstance(hit["line"], int)
    text = (project / ".github" / "workflows" / "ci.yml").read_text().splitlines()[hit["line"] - 1]
    assert needle in text, (text, needle)
    assert f".github/workflows/ci.yml:{hit['line']}" in out["detail"] and rule in out["detail"]


def test_the_committed_workflows_pass_the_same_leg(project: Path) -> None:
    """The control at the same version: every workflow in the hub, copied as is."""
    for path in sorted((HUB / ".github" / "workflows").glob("*.yml")):
        shutil.copy(path, project / ".github" / "workflows" / path.name)
    out = leg(project)
    assert out["status"] == "PASS", out
    assert out["findings"] == [] and out["scanned"]["workflows"] == len(list((HUB / ".github" / "workflows").glob("*.yml")))


def test_a_plant_passes_with_a_ladder_exception_whose_id_exists_and_fails_when_it_does_not(project: Path) -> None:
    target = plant(project, "paths.yml")
    text = target.read_text().replace("    paths-ignore:\n", "    paths-ignore:  # ladder: selection-017\n", 1)
    target.write_text(text)
    out = leg(project)
    assert out["status"] == "FAIL" and any(f["rule"] == "paths" and "selection-017" in f["detail"] and "no ladder entry" in f["detail"] for f in out["findings"]), out
    (project / ".dk" / "ci").mkdir()
    (project / ".dk" / "ci" / "ladder.json").write_text(json.dumps({"schema": "dk.ci-ladder.v1", "changes": [{"id": "selection-017", "tier": "shadow"}]}))
    out = leg(project)
    assert out["status"] == "PASS" and out["findings"] == [] and out["exceptions"] == [{"file": ".github/workflows/ci.yml", "line": out["exceptions"][0]["line"], "ladder": "selection-017"}]


def test_a_workflow_without_a_gate_job_may_filter_by_path(project: Path) -> None:
    """`paths:` is a cheap skip only where a gate runs; a docs workflow with no required job is not one."""
    (project / ".github" / "workflows" / "docs.yml").write_text(
        "name: docs\non:\n  pull_request:\n    paths:\n      - 'docs/**'\njobs:\n  spell:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n")
    out = leg(project)
    assert out["status"] == "PASS" and out["findings"] == []


def test_an_auto_merge_handed_to_the_queue_is_not_a_stale_head_merge(project: Path) -> None:
    (project / ".github" / "workflows" / "land.yml").write_text(
        "name: land\non:\n  workflow_dispatch:\njobs:\n  open:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - run: gh pr merge \"${N}\" --merge --auto\n")
    assert leg(project)["status"] == "PASS"
    (project / ".github" / "workflows" / "land.yml").write_text(
        "name: land\non:\n  workflow_dispatch:\njobs:\n  open:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - run: gh api -X PUT repos/o/r/pulls/${N}/merge\n")
    out = leg(project)
    assert out["status"] == "FAIL" and out["findings"][0]["rule"] == "stale-head" and out["findings"][0]["line"] == 8


# ----------------------------------------------------------------------------- quarantine markers (FR-005)


def test_an_expired_quarantine_fails_naming_the_test_and_the_issue_and_a_future_one_passes(project: Path) -> None:
    flaky = project / "tests" / "test_flaky.py"
    flaky.write_text(f'import pytest\n\n\n@pytest.mark.skip(reason="{EXPIRED}")\ndef test_flips():\n    assert True\n')
    out = leg(project)
    assert out["status"] == "FAIL"
    hit = out["findings"][0]
    assert hit["rule"] == "quarantine" and hit["file"] == "tests/test_flaky.py" and hit["line"] == 4
    assert hit["issue"] == 12 and hit["until"] == "2026-01-01" and hit["test"] == "test_flips"
    assert "tests/test_flaky.py:4" in out["detail"] and "#12" in out["detail"] and "test_flips" in out["detail"]
    flaky.write_text(f'import pytest\n\n\n@pytest.mark.skip(reason="{FUTURE}")\ndef test_flips():\n    assert True\n')
    out = leg(project)
    assert out["status"] == "PASS" and out["findings"] == [] and out["scanned"]["quarantines"] == 1


def test_the_three_runner_syntaxes_are_read_and_fixtures_are_not(project: Path) -> None:
    (project / "tests" / "a.test.ts").write_text(f"it.skip('renders ({EXPIRED})', () => {{}});\n")
    (project / "tests" / "b.test.mjs").write_text(f"test('parses', {{ skip: '{EXPIRED}' }}, () => {{}});\n")
    (project / "tests" / "fixtures").mkdir()
    (project / "tests" / "fixtures" / "test_planted.py").write_text(f'# {EXPIRED}\n')
    out = leg(project)
    assert out["status"] == "FAIL" and sorted(f["file"] for f in out["findings"]) == ["tests/a.test.ts", "tests/b.test.mjs"]
    assert {f["test"] for f in out["findings"]} == {"renders", "parses"}


# ----------------------------------------------------------------------------- wiring (D-20261104-guardrails-are-a-check-leg)


def test_the_leg_runs_after_harness_inside_dkify_check(project: Path) -> None:
    names = [name for name, _ in check.LEGS]
    assert names.index("guardrails") == names.index("harness") + 1
    plant(project, "retry.yml")
    legs = {l["leg"]: l for l in check.run(project)}
    assert legs["guardrails"]["status"] == "FAIL" and legs["guardrails"]["findings"][0]["rule"] == "retry"


# ----------------------------------------------------------------------------- T015 (judge on T006): the blind spots


def test_a_pinned_head_merge_a_continued_auto_and_shell_text_are_not_findings(project: Path) -> None:
    (project / ".github" / "workflows" / "land.yml").write_text(
        "name: land\non:\n  workflow_dispatch:\njobs:\n  replay:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - run: gh pr merge \"${N}\" --merge --match-head-commit \"${SHA}\"\n"
        "      - run: |\n          gh pr merge \"${N}\" \\\n            --merge --auto\n"
        "      - run: |\n          retries: 3\n          echo \"it's\" # gh pr merge is only mentioned here\n")
    out = leg(project)
    assert out["status"] == "PASS", out["findings"]


def test_required_jobs_come_from_config_when_a_project_sets_them(project: Path) -> None:
    (project / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\non:\n  pull_request:\n    paths: ['src/**']\njobs:\n  verify:\n    continue-on-error: true\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n")
    assert leg(project)["status"] == "PASS", "no `replay` job: not a gate workflow by the default"
    out = check.leg_guardrails(project, {"cfg": {"check": {"required_jobs": ["verify"]}}, "violations": []})
    assert out["status"] == "FAIL" and sorted(f["rule"] for f in out["findings"]) == ["continue-on-error", "paths"] and out["required_jobs"] == ["verify"]
