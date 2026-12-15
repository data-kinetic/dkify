"""`dkify ci review --since <w> [--write] [--issues] [--now]`: the daily report from the recorded two days of CI (FR-003,
FR-007, FR-008, FR-009, FR-013, SC-003; research R1, R2). The recording is `fixtures/ci-review/scenario.json` (T001); the
stub `gh` here also answers prefix keys (`issue create*`) and sequences, so the issue path can be replayed twice.

Nothing reaches the network; the report is rendered from computed numbers, so the metrics table is byte-stable."""

from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import textwrap
from pathlib import Path

import pytest

from dkify import ci_review
from test_ci_queue import FIXTURES, NOW, SCENARIO, git

STUB = """\
import json, os, sys
path = os.environ["CI_REVIEW_SCENARIO"]
scenario = json.load(open(path))["calls"]
state_path = path + ".state"
state = json.load(open(state_path)) if os.path.exists(state_path) else {}
argv = sys.argv[1:]
drop_next = {"--json", "--limit", "-R", "--repo", "-H", "--jq", "-q", "--method", "-X", "-f", "-F", "--created"}
keep, skip = [], False
for a in argv:
    if skip:
        skip = False
        continue
    if a in drop_next:
        skip = True
        continue
    if a in ("--paginate", "--slurp", "--allow-escape-sequences"):
        continue
    keep.append(a)
key = " ".join(keep)
with open(path + ".calls", "a") as fh:
    fh.write(key + "\\n")
match = key if key in scenario else None
if match is None:
    prefixes = sorted((k for k in scenario if k.endswith("*") and key.startswith(k[:-1])), key=len)
    match = prefixes[-1] if prefixes else None
if match is None:
    sys.stderr.write("stub gh: no recording for %r\\n" % key)
    sys.exit(1)
resp = scenario[match]
if isinstance(resp, dict) and "__seq__" in resp:
    i = state.get(match, 0)
    resp = resp["__seq__"][min(i, len(resp["__seq__"]) - 1)]
    state[match] = i + 1
    json.dump(state, open(state_path, "w"))
if isinstance(resp, dict) and "__zip__" in resp:
    import io, zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in resp["__zip__"].items():
            z.writestr(name, json.dumps(body))
    sys.stdout.buffer.write(buf.getvalue())
elif isinstance(resp, dict) and "__text__" in resp:
    sys.stdout.write(resp["__text__"])
else:
    sys.stdout.write(json.dumps(resp))
"""

PLAN = ("# Plan\n\n## What CI costs today\n\nHand-written numbers from 2 Nov stay here.\n\n"
        "<!-- dk:generated:start -->\n<!-- dk:generated:end -->\n\n## Design rule\n\nMore hand text.\n")


class Project:
    def __init__(self, root: Path, scenario: Path) -> None:
        self.root, self.scenario = root, scenario

    def extend(self, extra: dict) -> None:
        data = json.loads(self.scenario.read_text())
        data["calls"].update(extra)
        self.scenario.write_text(json.dumps(data))
        for suffix in (".state", ".calls"):
            Path(str(self.scenario) + suffix).unlink(missing_ok=True)

    def calls(self) -> list[str]:
        log = Path(str(self.scenario) + ".calls")
        return log.read_text().splitlines() if log.exists() else []

    def reset_calls(self) -> None:
        Path(str(self.scenario) + ".calls").unlink(missing_ok=True)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (root / "common" / "plan").mkdir(parents=True)
    (root / "common" / "plan" / "hub-target-plan.md").write_text(PLAN)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=T", "add", "-A")
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-qm", "init")
    git(root, "remote", "add", "origin", "https://github.com/data-kinetic/dk.git")
    scenario = tmp_path / "scenario.json"
    recorded = json.loads((FIXTURES / "scenario.json").read_text())
    # T007 reads each queue run's jobs to compare conclusions commit by commit; T001's recording predates that read
    for run in recorded["calls"]["run list --workflow ci.yml --event merge_group"]:
        rid = run["databaseId"]
        recorded["calls"][f"api repos/data-kinetic/dk/actions/runs/{rid}/jobs"] = {"total_count": 2, "jobs": [
            {"id": rid * 10 + 1, "name": "replay (lint, typecheck, test, dkify check)", "conclusion": run["conclusion"],
             "started_at": run["createdAt"], "completed_at": run["updatedAt"]},
            {"id": rid * 10 + 2, "name": "proof: clean clone", "conclusion": run["conclusion"],
             "started_at": run["createdAt"], "completed_at": run["updatedAt"]}]}
    scenario.write_text(json.dumps(recorded))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "gh"
    # Each review starts many gh processes. The recorder only needs the standard library.
    stub.write_text(f"#!{sys.executable} -S\n" + textwrap.dedent(STUB))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(scenario))
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.chdir(root)
    from dkify import emit

    emit.configure(json_mode=False, project=root)
    return Project(root, scenario)


def test_review_stub_keeps_sequence_state_across_json_zip_and_text(project: Project) -> None:
    import io
    import zipfile

    project.extend({"api fixture/*": {"__seq__": [
        {"ready": False}, {"__zip__": {"receipt.json": {"ready": True}}}, {"__text__": "done"},
    ]}})
    assert ci_review.gh_json("api", "fixture/status") == {"ready": False}
    archive = ci_review.gh_bytes("api", "fixture/archive")
    assert archive is not None
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        assert json.loads(bundle.read("receipt.json")) == {"ready": True}
    assert ci_review.gh_bytes("api", "missing") is None
    assert ci_review.gh_bytes("api", "fixture/result") == b"done"
    assert ci_review.gh_bytes("api", "fixture/result") == b"done"
    assert project.calls() == ["api fixture/status", "api fixture/archive", "api missing",
                               "api fixture/result", "api fixture/result"]


def section(text: str, heading: str) -> str:
    assert heading in text, heading
    rest = text.split(heading, 1)[1]
    cut = [rest.index(h) for h in ("\n## ", "\n### ") if h in rest]
    return rest[: min(cut)] if cut else rest


# ----------------------------------------------------------------------------- the report (FR-007)


def test_the_report_has_its_sections_in_order_and_one_row_per_metric(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    text = ci_review.render_report(data)
    order = ["# CI review 2026-11-05", "## Metrics", "### Publish refusals by reason", "### Cache hit rate by package",
             "## Deltas", "## Ladder", "## Recommendations"]
    positions = [text.index(h) for h in order]
    assert positions == sorted(positions)
    rows = [line.split(" | ")[0][2:] for line in section(text, "## Metrics").splitlines() if line.startswith("| ") and not line.startswith("| Metric")]
    assert rows == list(ci_review.REVIEW_METRICS)
    assert list(data["metrics"]) == list(ci_review.REVIEW_METRICS)
    for row in data["metrics"].values():
        assert set(row) == {"name", "value", "unit", "window", "inputs", "method"} and row["method"]
    assert data["metrics"]["landings_per_day"]["value"] == round(4 / 7, 2) and data["metrics"]["queue_wait_p50"]["value"] == 1051
    assert data["metrics"]["deployments_per_day"]["value"] == "no updater" and data["metrics"]["landing_to_stage_p95"]["value"] == "no updater"
    assert data["metrics"]["flake_rate"]["value"] == "unmeasured" and "never a retry" in data["metrics"]["flake_rate"]["method"]
    assert "No entries" in section(text, "## Ladder")


def test_review_is_reproducible(project: Project) -> None:
    """FR-008: the same inputs render the same table bytes; a second --write changes nothing."""
    first = ci_review.review(project.root, since="7d", now=NOW)
    second = ci_review.review(project.root, since="7d", now=NOW)
    assert ci_review.metrics_table(first) == ci_review.metrics_table(second)
    assert ci_review.render_report(first) == ci_review.render_report(second)
    written = ci_review.write_report(project.root, first)
    report = project.root / written["report"]
    bytes_first = report.read_bytes()
    again = ci_review.write_report(project.root, second)
    assert again["report_changed"] is False and again["plan_changed"] is False and report.read_bytes() == bytes_first


def test_review_reports_a_planted_refusal(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    refusals = data["metrics"]["publish_refusals"]
    assert refusals["value"] == 1 and refusals["inputs"] == [6001, 6002, 6003] and refusals["unit"] == "runs"
    assert data["refusals_by_reason"] == {"queue_proof_pending": [6002]}
    text = ci_review.render_report(data)
    assert "- queue_proof_pending: 1 (run 6002)" in section(text, "### Publish refusals by reason")
    assert any(c == "api repos/data-kinetic/dk/actions/jobs/60021/logs" for c in project.calls()), "the reason is read from the failed job's log"


def test_replay_timing_is_split_cold_and_warm_by_the_cache_line_and_the_hit_rate_is_summed(project: Project) -> None:
    """Cold: 7001 840 s, 7003 900, 7005 780, 8001 780, 8002 840, 8003 720 → p50 780, p95 900. Warm: 7002 660, 7004 600."""
    data = ci_review.review(project.root, since="7d", now=NOW)
    m = data["metrics"]
    assert (m["replay_p50_cold"]["value"], m["replay_p95_cold"]["value"]) == (780, 900)
    assert m["replay_p50_cold"]["inputs"] == [7001, 7003, 7005, 8001, 8002, 8003]
    assert (m["replay_p50_warm"]["value"], m["replay_p95_warm"]["value"]) == (600, 660) and m["replay_p50_warm"]["inputs"] == [7002, 7004]
    assert m["cache_hit_rate"]["value"] == round(21 / 168, 3) and m["cache_hit_rate"]["inputs"] == [7001, 7002, 7003, 7004, 7005, 8001, 8002, 8003]
    assert data["cache_by_package"] == {} and data["replay_unclassified"] == []
    text = ci_review.render_report(data)
    assert "unmeasured — the replay log carries only Turbo's total" in section(text, "### Cache hit rate by package")


def test_split_legs_time_from_the_first_start_and_a_kept_js_leg_still_classifies_a_rerun(project: Project) -> None:
    """The gate only waits on its legs, so a run's replay seconds run from its first job's start to the gate's end; and
    "re-run failed jobs" keeps a green `replay-js` from attempt 1, whose log is the one with Turbo's `Cached:` line."""
    scenario = json.loads(project.scenario.read_text())
    scenario["calls"]["api repos/data-kinetic/dk/actions/runs/7001/jobs"] = {"total_count": 4, "jobs": [
        {"id": 90011, "name": "replay-js (lint, typecheck, test)", "conclusion": "success", "run_attempt": 1,
         "started_at": "2026-11-03T10:00:00Z", "completed_at": "2026-11-03T10:01:00Z"},
        {"id": 90012, "name": "replay-py (dkify shard 1/3)", "conclusion": "failure", "run_attempt": 1,
         "started_at": "2026-11-03T10:00:10Z", "completed_at": "2026-11-03T10:03:00Z"},
        {"id": 90021, "name": "replay-py (dkify shard 1/3)", "conclusion": "success", "run_attempt": 2,
         "started_at": "2026-11-03T10:10:00Z", "completed_at": "2026-11-03T10:13:00Z"},
        {"id": 90022, "name": "replay (lint, typecheck, test, dkify check)", "conclusion": "success", "run_attempt": 2,
         "started_at": "2026-11-03T10:13:05Z", "completed_at": "2026-11-03T10:13:10Z"}]}
    scenario["calls"]["api repos/data-kinetic/dk/actions/jobs/90011/logs"] = {"__text__": "Cached:    7 cached, 21 total\n"}
    for jid in (90012, 90021, 90022):
        scenario["calls"][f"api repos/data-kinetic/dk/actions/jobs/{jid}/logs"] = {"__text__": "no turbo here\n"}
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert 7001 in data["metrics"]["replay_p50_warm"]["inputs"], "the kept attempt-1 JS log classifies the rerun"
    assert 7001 not in data["replay_unclassified"]
    row = next(r for r in ci_review.replay_runs("data-kinetic/dk", NOW.replace(day=1), NOW) if r["id"] == 7001)
    assert row["seconds"] == 190 and (row["cached"], row["total"]) == (7, 21), "attempt 2's first start to the gate's end"


def test_deltas_stand_against_the_previous_dated_report_or_say_na(project: Project) -> None:
    first = ci_review.review(project.root, since="7d", now=NOW)
    assert first["previous"] is None and all(d["delta"] == "n/a" and d["previous"] == "n/a" for d in first["deltas"])
    assert "n/a (first report" in section(ci_review.render_report(first), "## Deltas")
    reports = project.root / "common" / "ci-reviews"
    reports.mkdir(parents=True)
    shutil.copy(FIXTURES / "previous-report.md", reports / "2026-11-04.md")
    (reports / "2026-11-05.md").write_text("# today's own file is never its own previous\n")
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["previous"] == "common/ci-reviews/2026-11-04.md"
    by = {d["metric"]: d for d in data["deltas"]}
    assert by["queue_wait_p50"] == {"metric": "queue_wait_p50", "previous": 1200, "now": 1051, "delta": -149}
    assert by["replay_p50_warm"]["previous"] == "unmeasured" and by["replay_p50_warm"]["delta"] == "n/a"
    assert by["deployments_per_day"]["delta"] == "n/a" and by["cache_hit_rate"]["delta"] == round(21 / 168 - 0.0, 3)
    text = ci_review.render_report(data)
    assert "| queue_wait_p50 | 1200 | 1051 | -149 |" in section(text, "## Deltas")


# ----------------------------------------------------------------------------- recommendations (FR-009)


def test_recommendations_are_rule_based_capped_at_five_and_complete(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    recs = data["recommendations"]
    assert [r["id"] for r in recs] == ["queue-batching", "replay-reuse", "cache-inputs", "queue-wait", "publish-refusals"]
    for rec in recs:
        assert set(rec) == {"id", "title", "keeps", "strains", "predicate", "horizon_days", "tier", "phase", "why", "issue"}
        assert rec["keeps"] != rec["strains"] and rec["tier"] == "shadow" and rec["phase"] == "pre-launch"
        assert isinstance(rec["horizon_days"], int) and rec["predicate"] and rec["issue"] is None
    assert "queue_proof_pending (1)" in recs[-1]["title"]
    text = ci_review.render_report(data)
    assert "1. **Raise the merge queue's group size" in section(text, "## Recommendations") and "issue not filed" in text


def test_too_few_landings_make_no_recommendation_and_the_floor_is_configurable(project: Project) -> None:
    day = ci_review.review(project.root, since="24h", now=NOW)
    assert day["recommendations"] == [] and len(day["metrics"]["landings_per_day"]["inputs"]) == 1
    assert "None: fewer than 3 landings" in ci_review.render_report(day)
    (project.root / ".dk" / "config.toml").write_text('agents = ["claude"]\n\n[ci-review]\nlandings_min = 1\nreplay_p50_cold_s = 100000\n')
    again = ci_review.review(project.root, since="24h", now=NOW)
    assert again["settings"]["landings_min"] == 1 and again["recommendations"], "one landing is enough when the floor says so"
    assert "replay-reuse" not in [r["id"] for r in again["recommendations"]], "a raised threshold silences its rule"


# ----------------------------------------------------------------------------- --write (FR-003, FR-013)


def test_write_puts_the_report_in_the_folder_and_the_capacity_block_between_the_plan_markers(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    written = ci_review.write_report(project.root, data)
    assert written["report"] == "common/ci-reviews/2026-11-05.md" and written["report_changed"] is True
    assert written["plan"] == "common/plan/hub-target-plan.md" and written["plan_changed"] is True and written["plan_skipped"] is None
    plan = (project.root / "common" / "plan" / "hub-target-plan.md").read_text()
    assert plan.startswith("# Plan\n\n## What CI costs today\n\nHand-written numbers from 2 Nov stay here.\n") and plan.endswith("## Design rule\n\nMore hand text.\n")
    block = plan.split("<!-- dk:generated:start -->", 1)[1].split("<!-- dk:generated:end -->", 1)[0]
    assert "### Measured by `dkify ci review` — 2026-11-05, window 7d" in block and "| queue_wait_p50 | 1051 | s |" in block
    assert "`common/ci-reviews/2026-11-05.md`" in block and (project.root / "common" / "ci-reviews" / "2026-11-05.md").is_file()
    assert "never by hand" in block
    report = (project.root / written["report"]).read_text()
    assert report == ci_review.render_report(data)


def test_a_plan_without_markers_is_left_alone_and_said_so(project: Project) -> None:
    plan = project.root / "common" / "plan" / "hub-target-plan.md"
    plan.write_text("# Plan\n\nno markers here\n")
    data = ci_review.review(project.root, since="7d", now=NOW)
    written = ci_review.write_report(project.root, data)
    assert written["plan"] is None and "markers" in written["plan_skipped"] and plan.read_text() == "# Plan\n\nno markers here\n"
    assert (project.root / written["report"]).is_file(), "the report is written regardless"


# ----------------------------------------------------------------------------- --issues (FR-009; marker idempotence)


def issue_rows(data: dict, numbers: dict[str, int], *, moved: str | None = None) -> list[dict]:
    rows = []
    for rec in data["recommendations"]:
        body = ci_review.issue_body(rec, data)
        if rec["id"] == moved:
            body = body.replace("- Why today", "- Why yesterday")
        rows.append({"number": numbers[rec["id"]], "title": rec["title"], "body": body, "state": "OPEN", "labels": [{"name": "ci-eval"}]})
    return rows


def test_issues_are_created_once_then_left_alone_and_edited_only_when_the_body_moved(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    numbers = {rec["id"]: 70 + i for i, rec in enumerate(data["recommendations"])}
    project.extend({
        "label create*": "",
        "issue list --state all --search dk-ci-eval in:body": {"__seq__": [[], issue_rows(data, numbers), issue_rows(data, numbers, moved="cache-inputs")]},
        "issue create*": {"__seq__": [f"https://github.com/data-kinetic/dk/issues/{n}" for n in numbers.values()]},
        "issue edit*": "",
    })
    first = ci_review.file_issues(data)
    assert [c["number"] for c in first["created"]] == list(numbers.values()) and first["updated"] == [] and first["not_filed"] == []
    assert [rec["issue"] for rec in data["recommendations"]] == list(numbers.values())
    made = project.calls()
    assert sum(c.startswith("issue create ") for c in made) == 5 and not any(c.startswith("issue edit") for c in made)
    create = next(c for c in made if c.startswith("issue create "))
    assert "--label ci-eval --label pre-launch" in create and "<!-- dk-ci-eval:queue-batching -->" in create
    assert any(c.startswith("label create ci-eval") for c in made)
    text = ci_review.render_report(data)
    assert "issue #70)" in text, "the report names the issue once it exists"

    project.reset_calls()
    second = ci_review.file_issues(ci_review.review(project.root, since="7d", now=NOW))
    assert len(second["existing"]) == 5 and second["created"] == second["updated"] == []
    assert not any(c.startswith(("issue create", "issue edit")) for c in project.calls())

    project.reset_calls()
    third = ci_review.file_issues(ci_review.review(project.root, since="7d", now=NOW))
    assert [u["id"] for u in third["updated"]] == ["cache-inputs"] and len(third["existing"]) == 4
    edits = [c for c in project.calls() if c.startswith("issue edit")]
    assert len(edits) == 1 and edits[0].startswith(f"issue edit {numbers['cache-inputs']} --body")


def test_an_issue_that_cannot_be_filed_is_listed_and_the_rest_still_are(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    project.extend({"label create*": "", "issue list --state all --search dk-ci-eval in:body": [],
                    "issue create*": {"__seq__": ["https://github.com/data-kinetic/dk/issues/90", {"__exit__": 1}]}})
    # the stub has no __exit__ support: an unknown dict answer is printed as JSON, which has no issue number → not a number
    outcome = ci_review.file_issues(data)
    assert outcome["created"][0] == {"id": "queue-batching", "number": 90}
    assert all(c["number"] is None for c in outcome["created"][1:]), "a create without a URL leaves no number"
    written = ci_review.write_report(project.root, data)
    assert (project.root / written["report"]).is_file()


# ----------------------------------------------------------------------------- the command


def test_the_command_writes_only_with_write_and_refuses_before_any_write_without_gh(project: Project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from dkify import cli

    assert cli.main(["--json", "ci", "review", "--since", "7d", "--now", "2026-11-05T00:00:00Z"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    result = next(line for line in lines if line.get("event") == "result")
    assert result["schema"] == "dk.ci-review.v1" and result["written"] is None and result["issues"] is None
    assert len(result["recommendations"]) == 5 and "queue" not in result
    assert not (project.root / "common" / "ci-reviews").exists()

    assert cli.main(["ci", "review", "--now", "2026-11-05T00:00:00Z", "--write"]) == 0, "24h is the default window"
    out = capsys.readouterr().out
    assert "Written: common/ci-reviews/2026-11-05.md and common/plan/hub-target-plan.md" in out and "Recommendations: 0" in out
    assert (project.root / "common" / "ci-reviews" / "2026-11-05.md").is_file()

    (project.root / "common" / "ci-reviews" / "2026-11-05.md").unlink()
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert cli.main(["--json", "ci", "review", "--since", "7d", "--write", "--issues", "--now", "2026-11-05T00:00:00Z"]) == 2
    assert "gh" in capsys.readouterr().out
    assert not (project.root / "common" / "ci-reviews" / "2026-11-05.md").exists(), "refused before any write"


def test_an_empty_window_exits_three(project: Project, capsys) -> None:
    from dkify import cli

    assert cli.main(["--json", "ci", "review", "--since", "1h", "--now", "2026-11-05T00:00:00Z"]) == 3
    assert "nothing to review" in capsys.readouterr().out


# ----------------------------------------------------------------------------- T014: the judges' follow-ups


def test_a_same_day_rerun_with_write_and_issues_keeps_the_issue_numbers_in_the_report(project: Project, capsys) -> None:
    """T014 (judge on T003): the issues are filed before the one write, so a rerun whose issues are all `existing` still
    names them; the report never says `not filed` for an issue that exists."""
    from dkify import cli

    data = ci_review.review(project.root, since="7d", now=NOW)
    numbers = {rec["id"]: 80 + i for i, rec in enumerate(data["recommendations"])}
    project.extend({
        "label create*": "",
        "issue list --state all --search dk-ci-eval in:body": {"__seq__": [[], issue_rows(data, numbers)]},
        "issue create*": {"__seq__": [f"https://github.com/data-kinetic/dk/issues/{n}" for n in numbers.values()]},
    })
    assert cli.main(["--json", "ci", "review", "--since", "7d", "--now", "2026-11-05T00:00:00Z", "--write", "--issues"]) == 0
    report = project.root / "common" / "ci-reviews" / "2026-11-05.md"
    first = report.read_text()
    assert "issue #80)" in first and "not filed" not in first
    capsys.readouterr()
    assert cli.main(["--json", "ci", "review", "--since", "7d", "--now", "2026-11-05T00:00:00Z", "--write", "--issues"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    result = next(line for line in lines if line.get("event") == "result")
    assert len(result["issues"]["existing"]) == 5 and result["written"]["report_changed"] is False
    assert report.read_text() == first, "the rerun renders the same report, numbers included"
    assert not any(c.startswith("issue edit") for c in project.calls())


def test_previous_values_read_only_the_metrics_table_not_the_per_package_one(project: Project) -> None:
    """T014 (judge on T003): a package named like a metric under `### Cache hit rate by package` is not a previous value."""
    reports = project.root / "common" / "ci-reviews"
    reports.mkdir(parents=True)
    (reports / "2026-11-04.md").write_text(
        "# CI review 2026-11-04\n\n## Metrics\n\n| Metric | Value | Unit | Window | Inputs | Method |\n|---|---|---|---|---|---|\n"
        "| proof_p50 | 700 | s | 24h | 1 | m |\n\n### Cache hit rate by package\n\n| Package | Hit rate |\n|---|---|\n| proof_p50 | 0.9 |\n| queue_wait_p50 | 0.1 |\n\n## Deltas\n")
    values = ci_review.previous_values(reports / "2026-11-04.md")
    assert values == {"proof_p50": 700}
    data = ci_review.review(project.root, since="7d", now=NOW)
    by = {d["metric"]: d for d in data["deltas"]}
    assert by["proof_p50"]["delta"] == 200 and by["queue_wait_p50"]["previous"] == "n/a"


def test_a_listing_at_the_limit_is_a_note_in_the_report(project: Project, tmp_path: Path) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["notes"] == [] and "Notes:" not in ci_review.render_report(data)
    scenario = json.loads(project.scenario.read_text())
    runs = scenario["calls"]["run list --workflow publish.yml"]
    base = runs[0]
    for i in range(200 - len(runs)):
        runs.append(dict(base, databaseId=7000 + i, conclusion="skipped"))
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert len(data["notes"]) == 1 and "publish.yml" in data["notes"][0] and "limit of 200" in data["notes"][0]
    assert "Notes: `gh run list --workflow publish.yml` returned the limit" in ci_review.render_report(data)


# ----------------------------------------------------------------------------- T007: flakes (FR-004)


def with_a_flip(project: Project) -> None:
    """Run 7006 reruns commit a103 (7005 failed its replay job) and passes: one job, two conclusions, one commit."""
    scenario = json.loads(project.scenario.read_text())
    runs = scenario["calls"]["run list --workflow ci.yml --event pull_request"]
    red = next(r for r in runs if r["databaseId"] == 7005)
    runs.append(dict(red, databaseId=7006, conclusion="success", createdAt="2026-11-03T13:40:00Z", updatedAt="2026-11-03T13:52:00Z"))
    scenario["calls"]["api repos/data-kinetic/dk/actions/runs/7006/jobs"] = {"total_count": 1, "jobs": [
        {"id": 70061, "name": "replay (lint, typecheck, test, dkify check)", "conclusion": "success",
         "started_at": "2026-11-03T13:40:00Z", "completed_at": "2026-11-03T13:52:00Z"}]}
    scenario["calls"]["api repos/data-kinetic/dk/actions/jobs/70061/logs"] = {"__text__": "Cached:    0 cached, 21 total\n"}
    project.scenario.write_text(json.dumps(scenario))


def test_a_job_that_flips_on_one_commit_is_a_flake_with_both_runs_and_a_quarantine_date(project: Project) -> None:
    control = ci_review.review(project.root, since="7d", now=NOW)
    assert control["flakes"] == [] and control["metrics"]["flake_rate"]["value"] == "unmeasured", "no commit ran twice: nothing to compare"
    assert "unmeasured — no commit ran more than once" in section(ci_review.render_report(control), "### Flakes")
    with_a_flip(project)
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["flakes"] == [{"name": "replay (lint, typecheck, test, dkify check)", "id": "replay-lint-typecheck-test-dkify-check",
                              "commit": "a103" * 10, "runs": [7005, 7006], "outcomes": {"7005": "failure", "7006": "success"}, "until": "2026-11-19", "issue": None}]
    rate = data["metrics"]["flake_rate"]
    assert rate["value"] == 1.0 and rate["inputs"] == [7005, 7006] and "never a retry" in rate["method"]
    text = ci_review.render_report(data)
    flakes = section(text, "### Flakes")
    assert "run 7005 failure, run 7006 success" in flakes and "quarantine proposed until 2026-11-19" in flakes
    assert ci_review.metrics_table(data) == ci_review.metrics_table(ci_review.review(project.root, since="7d", now=NOW))


def test_a_rerun_that_agrees_is_not_a_flake_but_counts_as_compared(project: Project) -> None:
    with_a_flip(project)
    scenario = json.loads(project.scenario.read_text())
    scenario["calls"]["api repos/data-kinetic/dk/actions/runs/7006/jobs"]["jobs"][0]["conclusion"] = "failure"
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["flakes"] == [] and data["metrics"]["flake_rate"]["value"] == 0.0 and data["metrics"]["flake_rate"]["inputs"] == [7005, 7006]
    assert "none" in section(ci_review.render_report(data), "### Flakes")


def test_a_flake_is_one_issue_keyed_by_its_marker_with_the_flake_label(project: Project) -> None:
    with_a_flip(project)
    (project.root / ".dk" / "config.toml").write_text('agents = ["claude"]\n\n[ci-review]\nlandings_min = 100\n')  # no recommendation: the flake alone is filed
    data = ci_review.review(project.root, since="24h", now=NOW.replace(day=4))
    assert data["recommendations"] == [] and len(data["flakes"]) == 1
    project.extend({"label create*": "", "issue list --state all --search dk-flake in:body": {"__seq__": [[], [
        {"number": 95, "title": "x", "body": ci_review.flake_body(data["flakes"][0], data), "state": "OPEN", "labels": [{"name": "flake"}]}]]},
        "issue create*": "https://github.com/data-kinetic/dk/issues/95"})
    first = ci_review.file_issues(data)
    assert first["created"] == [{"id": "replay-lint-typecheck-test-dkify-check", "number": 95}] and first["not_filed"] == []
    raw = Path(str(project.scenario) + ".calls").read_text()  # the body spans lines; the per-line log splits it
    create = raw[raw.index("issue create "):]
    assert create.startswith("issue create --title Flake: replay (lint, typecheck, test, dkify check) on a103a103a103 --label flake"), "no run ids in the title"
    assert "<!-- dk-flake:replay-lint-typecheck-test-dkify-check -->" in create and "run 7005" in create and "run 7006" in create
    assert "quarantine #<this issue> until 2026-11-18" in create and "a103" * 10 in create  # 14 days after the window end (2026-11-04)
    assert any(c.startswith("label create flake") for c in project.calls())
    assert not any("dk-ci-eval" in c for c in project.calls()), "no recommendation: the ci-eval search is not even made"
    second = ci_review.file_issues(ci_review.review(project.root, since="24h", now=NOW.replace(day=4)))
    assert second["existing"] == [{"id": "replay-lint-typecheck-test-dkify-check", "number": 95}] and second["created"] == []


def test_a_rerun_attempt_that_turns_red_into_green_is_the_flake_it_is(project: Project) -> None:
    """T015 (judge on T007): `jobs?filter=all` lists every attempt; attempt 1 failure and attempt 2 success on one run id."""
    scenario = json.loads(project.scenario.read_text())
    jobs = scenario["calls"]["api repos/data-kinetic/dk/actions/runs/7005/jobs"]["jobs"]
    jobs[0]["run_attempt"] = 1
    jobs.append(dict(jobs[0], id=70052, conclusion="success", run_attempt=2))
    scenario["calls"]["api repos/data-kinetic/dk/actions/jobs/70052/logs"] = {"__text__": "Cached:    0 cached, 21 total\n"}
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["flakes"] == [{"name": "replay (lint, typecheck, test, dkify check)", "id": "replay-lint-typecheck-test-dkify-check",
                              "commit": "a103" * 10, "runs": [7005], "outcomes": {"7005": "failure", "7005#2": "success"}, "until": "2026-11-19", "issue": None}]
    assert data["metrics"]["flake_rate"]["inputs"] == [7005]
    assert any("runs/7005/jobs" in c for c in project.calls()), "read through the same endpoint, with filter=all as a field"
    text = ci_review.render_report(data)
    assert "run 7005 failure, run 7005#2 success" in text and "`quarantine #<issue> until 2026-11-19`" in text


def test_pull_request_runs_are_compared_only_with_pull_request_runs(project: Project) -> None:
    """A `pull_request` run tests the merge ref, a `push` run the commit: the same sha across the two kinds is not one tree."""
    scenario = json.loads(project.scenario.read_text())
    pushes = scenario["calls"]["run list --workflow ci.yml --event push"]
    pushes.append(dict(pushes[0], databaseId=8004, headSha="a103" * 10, conclusion="success", createdAt="2026-11-03T13:50:00Z", updatedAt="2026-11-03T14:02:00Z"))
    scenario["calls"]["api repos/data-kinetic/dk/actions/runs/8004/jobs"] = {"total_count": 1, "jobs": [
        {"id": 80041, "name": "replay (lint, typecheck, test, dkify check)", "conclusion": "success", "started_at": "2026-11-03T13:50:00Z", "completed_at": "2026-11-03T14:02:00Z"}]}
    scenario["calls"]["api repos/data-kinetic/dk/actions/jobs/80041/logs"] = {"__text__": "Cached:    0 cached, 21 total\n"}
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert data["flakes"] == [] and data["metrics"]["flake_rate"]["value"] == "unmeasured"


def test_the_jobs_read_is_an_explicit_get_with_its_filter_field(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    """T016: `gh api` posts once a field is given unless told otherwise; the first live run got 404 (run 42123186315)."""
    from dkify import watch

    seen = []
    real = watch.gh

    def spy(*args, repo=None):
        seen.append(args)
        return real(*args, repo=repo)

    monkeypatch.setattr(watch, "gh", spy)
    ci_review.jobs_of("data-kinetic/dk", 7001)
    call = next(a for a in seen if "repos/data-kinetic/dk/actions/runs/7001/jobs" in a)
    assert call[call.index("-X") + 1] == "GET" and "filter=all" in call and call.index("-X") < call.index("-F")


def test_an_unreadable_timeline_makes_the_wait_and_landing_rows_unmeasured_never_zero(project: Project) -> None:
    """T017 (the first real report, run 42129828347): the job token could not read the PRs' timelines and the report said
    0.0 landings a day while eight PRs had landed. A partial read is no number at all, and the note names the PRs."""
    scenario = json.loads(project.scenario.read_text())
    del scenario["calls"]["api repos/data-kinetic/dk/issues/104/timeline"]
    project.scenario.write_text(json.dumps(scenario))
    data = ci_review.review(project.root, since="7d", now=NOW)
    m = data["metrics"]
    assert m["queue_wait_p50"]["value"] == "unmeasured" and m["queue_wait_p95"]["value"] == "unmeasured"
    assert m["landings_per_day"]["value"] == "unmeasured" and m["landings_per_day"]["inputs"] == []
    assert data["unreadable_timelines"] == [104]
    assert any("PR #104 unreadable" in n and "pull-requests: read" in n for n in data["notes"])
    assert "Notes: timeline(s) of PR #104 unreadable" in ci_review.render_report(data)
    assert m["group_size_mean"]["value"] == 1.5 and m["proof_p50"]["value"] == 900, "the runs' own numbers stand"
    assert data["recommendations"] == [], "no landings count: no recommendation floor is met"


def test_the_reports_group_rows_carry_the_batch_method(project: Project) -> None:
    """T018: the daily table says how a group is found, so a reader of the 2026-11-06 report knows why it changed."""
    data = ci_review.review(project.root, since="7d", now=NOW)
    for name in ("group_size_mean", "group_size_max"):
        assert "previous entry's head" in data["metrics"][name]["method"] and "sharing one base" in data["metrics"][name]["method"]


def test_report_distinguishes_merged_pr_from_missing_proof(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    report = section(ci_review.render_report(data), "### Queue proof requiring attention")
    assert "#105" in report and "run 5006" in report and "missing_receipt" in report
    assert "clean-proof" in report and "run 5003" in report
    assert "run 5002" not in report
