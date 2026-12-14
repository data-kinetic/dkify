"""The ladder (feature 022, US4; FR-010, FR-011, FR-012, FR-016, SC-004; research R5): `.dk/ci/ladder.json` holds every
change with its tier, validated-day count, last predicate result and baseline. The daily review evaluates each predicate
against the day's metrics: true is a validated day, false a refuted one that reverts a tier and opens an issue, a
missing metric is `unmeasured` and never validates. N validated days graduate a tier only with the person's label
`ladder:graduate` on the change's issue; the baseline changes only then.

Red first: these tests skip until T009 lands `evaluate_ladder`. The fixture ladder is `fixtures/ci-review/ladder.json`,
evaluated against the 7-day metrics of `scenario.json` through the stub gh of `test_ci_review.py`."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dkify import ci_review
from test_ci_queue import FIXTURES, NOW
from test_ci_review import Project, project  # noqa: F401  (the fixture)

pytestmark = pytest.mark.skipif(not hasattr(ci_review, "evaluate_ladder"), reason="T009 lands the ladder")

LADDER = Path(".dk") / "ci" / "ladder.json"


def seeded(project: Project) -> Path:
    path = project.root / LADDER
    path.parent.mkdir(parents=True)
    shutil.copy(FIXTURES / "ladder.json", path)
    return path


def day(project: Project, *, labels: set[int] = frozenset(), since: str = "7d", previous: bool = False) -> tuple[dict, dict]:
    """One review day over the fixture ladder; `labels` are the issues that carry `ladder:graduate`."""
    if previous:
        reports = project.root / "common" / "ci-reviews"
        reports.mkdir(parents=True, exist_ok=True)
        shutil.copy(FIXTURES / "previous-report.md", reports / "2026-11-04.md")
    data = ci_review.review(project.root, since=since, now=NOW)
    ladder = ci_review.load_ladder(project.root)
    results = ci_review.evaluate_ladder(ladder, data, has_label=lambda issue: issue in labels)
    return ladder, results


def entry(ladder: dict, cid: str) -> dict:
    return next(c for c in ladder["changes"] if c["id"] == cid)


def result(results: list[dict], cid: str) -> dict:
    return next(r for r in results if r["id"] == cid)


# ----------------------------------------------------------------------------- the file (FR-010, FR-012)


def test_the_seeded_ladder_holds_017s_selection_in_shadow_with_the_fixed_horizons(project: Project) -> None:
    """The hub's own `.dk/ci/ladder.json`, as T009 seeds it (FR-012, FR-016)."""
    hub = Path(__file__).resolve().parents[5] / LADDER
    if not hub.is_file():
        pytest.skip("monorepo-only: requires .dk/ci/ladder.json from the dk monorepo")
    ladder = json.loads(hub.read_text())
    assert ladder["schema"] == "dk.ci-ladder.v1"
    sel = entry(ladder, "selection-017")
    assert sel["tier"] == "shadow" and sel["horizon_days"] == 7 and sel["validated_days"] == 0 and sel["baseline"] is None
    assert sel["predicate"] == "divergence == 0" and sel["enforced_after"] == {"landings": 500, "days": 30, "rule": sel["enforced_after"]["rule"]}
    assert "later" in sel["enforced_after"]["rule"] and "017" in sel["title"]
    assert ci_review.TIER_HORIZON_DAYS == {"shadow": 7, "canary": 14, "enforced": 30}


def test_load_refuses_a_file_of_another_schema_and_save_is_temp_then_replace(project: Project) -> None:
    path = seeded(project)
    ladder = ci_review.load_ladder(project.root)
    assert [c["id"] for c in ladder["changes"]] == ["selection-017", "canary-day3", "shadow-eligible", "enforced-refuted", "delta-holds"]
    ci_review.save_ladder(project.root, ladder)
    assert json.loads(path.read_text()) == ladder and not list(path.parent.glob("*.tmp"))
    path.write_text('{"schema": "dk.something-else.v1", "changes": []}')
    with pytest.raises(ci_review.CiReviewError) as exc:
        ci_review.load_ladder(project.root)
    assert exc.value.code == 2 and "dk.ci-ladder.v1" in str(exc.value)


# ----------------------------------------------------------------------------- the predicate (FR-010; R5)


@pytest.mark.parametrize("predicate, expected", [
    ("queue_wait_p50 <= 600", "refuted"),
    ("queue_wait_p50 > 600", "validated"),
    ("group_size_max >= 1 and replay_p50_cold < 1000", "validated"),
    ("group_size_max >= 1 and replay_p50_cold < 100", "refuted"),
    ("divergence == 0", "unmeasured"),
    ("flake_rate < 0.1", "unmeasured"),
    ("publish_refusals == 0", "refuted"),
    ("publish_refusals != 0", "validated"),
])
def test_a_predicate_is_evaluated_against_the_days_metrics(project: Project, predicate: str, expected: str) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert ci_review.evaluate_predicate(predicate, data)["result"] == expected


def test_a_delta_predicate_needs_the_previous_report_and_a_bad_predicate_is_a_refusal(project: Project) -> None:
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert ci_review.evaluate_predicate("delta(queue_wait_p50) < 0", data)["result"] == "unmeasured", "no previous report: no delta"
    reports = project.root / "common" / "ci-reviews"
    reports.mkdir(parents=True)
    shutil.copy(FIXTURES / "previous-report.md", reports / "2026-11-04.md")
    data = ci_review.review(project.root, since="7d", now=NOW)
    out = ci_review.evaluate_predicate("delta(queue_wait_p50) < 0", data)
    assert out["result"] == "validated" and out["values"] == {"delta(queue_wait_p50)": -149}
    with pytest.raises(ci_review.CiReviewError) as exc:
        ci_review.evaluate_predicate("queue_wait_p50 ~ 3", data)
    assert "predicate" in str(exc.value)
    with pytest.raises(ci_review.CiReviewError):
        ci_review.evaluate_predicate("import os", data)


# ----------------------------------------------------------------------------- the day (FR-010, FR-011, FR-016; SC-004)


def test_a_canary_refuted_on_day_three_reverts_to_shadow_resets_and_opens_an_issue_with_the_numbers(project: Project) -> None:
    seeded(project)
    ladder, results = day(project)
    change, res = entry(ladder, "canary-day3"), result(results, "canary-day3")
    assert res["result"] == "refuted" and res["values"] == {"queue_wait_p50": 1051}
    assert change["tier"] == "shadow" and change["validated_days"] == 0 and change["last"] == {"result": "refuted", "date": "2026-11-05"}
    assert change["history"][-1] == {"date": "2026-11-05", "event": "reverted", "from": "canary", "to": "shadow", "values": {"queue_wait_p50": 1051}}
    assert change["baseline"] == {"queue_wait_p50": 590}, "a refutation never touches the baseline"
    assert res["issue"]["title"].startswith("Ladder: canary-day3 —") and "Refuted on 2026-11-05" in res["issue"]["body"]
    assert "1051" in res["issue"]["body"] and res["issue"]["phase"] == "pre-launch"


def test_validated_days_graduate_only_with_the_label_else_the_day_says_eligible(project: Project) -> None:
    seeded(project)
    ladder, results = day(project)
    change, res = entry(ladder, "shadow-eligible"), result(results, "shadow-eligible")
    assert res["result"] == "validated" and change["validated_days"] == 7 and change["tier"] == "shadow"
    assert res["eligible"] is True and res["graduated"] is False and change["baseline"] is None, "eligible is not graduated"
    seeded_again = seeded_reset(project)
    ladder, results = day(project, labels={72})
    change, res = entry(ladder, "shadow-eligible"), result(results, "shadow-eligible")
    assert res["graduated"] is True and change["tier"] == "canary" and change["validated_days"] == 0 and change["entered"] == "2026-11-05"
    assert change["horizon_days"] == 14, "the next tier's horizon"
    assert change["baseline"] == {name: row["value"] for name, row in ci_review.review(project.root, since="7d", now=NOW)["metrics"].items()}
    assert change["history"][-1]["event"] == "graduated" and change["history"][-1]["to"] == "canary"
    assert seeded_again is not None


def seeded_reset(project: Project) -> Path:
    path = project.root / LADDER
    shutil.copy(FIXTURES / "ladder.json", path)
    return path


def test_a_missing_metric_is_unmeasured_and_never_validates(project: Project) -> None:
    seeded(project)
    ladder, results = day(project)
    change, res = entry(ladder, "selection-017"), result(results, "selection-017")
    assert res["result"] == "unmeasured" and change["validated_days"] == 0 and change["tier"] == "shadow"
    assert change["last"] == {"result": "unmeasured", "date": "2026-11-05"} and res.get("issue") is None and res["eligible"] is False


def test_an_enforced_change_refuted_reverts_to_canary_and_opens_a_pre_launch_issue(project: Project) -> None:
    seeded(project)
    ladder, results = day(project)
    change, res = entry(ladder, "enforced-refuted"), result(results, "enforced-refuted")
    assert change["tier"] == "canary" and change["validated_days"] == 0 and change["horizon_days"] == 14
    assert res["issue"]["phase"] == "pre-launch" and "publish_refusals" in res["issue"]["body"] and "enforced" in res["issue"]["body"]
    assert change["baseline"] == {"publish_refusals": 0}


def test_the_baseline_changes_only_on_graduation(project: Project) -> None:
    seeded(project)
    before = {c["id"]: c["baseline"] for c in ci_review.load_ladder(project.root)["changes"]}
    ladder, _ = day(project, labels={71, 73})  # labels on the refuted ones change nothing: refuted beats eligible
    after = {c["id"]: c["baseline"] for c in ladder["changes"]}
    assert after == before


def test_a_delta_predicate_validates_against_the_previous_report(project: Project) -> None:
    seeded(project)
    ladder, results = day(project, previous=True)
    assert result(results, "delta-holds")["result"] == "validated" and entry(ladder, "delta-holds")["validated_days"] == 2


# ----------------------------------------------------------------------------- the report and the baseline file


def test_the_review_carries_the_ladder_results_and_writes_the_baseline(project: Project) -> None:
    seeded(project)
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert [r["id"] for r in data["ladder"]] == ["selection-017", "canary-day3", "shadow-eligible", "enforced-refuted", "delta-holds"]
    text = ci_review.render_report(data)
    ladder_section = text.split("## Ladder", 1)[1].split("\n## ", 1)[0]
    assert "canary-day3" in ladder_section and "refuted" in ladder_section and "canary → shadow" in ladder_section
    assert "shadow-eligible" in ladder_section and "eligible" in ladder_section and "ladder:graduate" in ladder_section
    assert "selection-017" in ladder_section and "unmeasured" in ladder_section
    written = ci_review.write_report(project.root, data)
    assert written["ladder"] == ".dk/ci/ladder.json" and written["baseline"] == "common/ci-reviews/baseline.md"
    saved = ci_review.load_ladder(project.root)
    assert entry(saved, "canary-day3")["tier"] == "shadow", "--write saves the day's ladder"
    baseline = (project.root / "common" / "ci-reviews" / "baseline.md").read_text()
    assert "# Baseline" in baseline and "canary-day3" in baseline and "590" in baseline and "selection-017" in baseline
    assert "| Change | Baseline taken | Baseline |" in baseline and "| shadow |" not in baseline and "Validated" not in baseline, "only baselines: no tier, count or last result"


def test_without_write_the_ladder_file_is_untouched(project: Project) -> None:
    path = seeded(project)
    before = path.read_bytes()
    ci_review.review(project.root, since="7d", now=NOW)
    assert path.read_bytes() == before


# ----------------------------------------------------------------------------- the verbs


def test_ci_ladder_lists_graduate_refuses_without_the_label_and_revert_records_why(project: Project, capsys) -> None:
    from dkify import cli

    seeded(project)
    assert cli.main(["--json", "ci", "ladder"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    out = next(line for line in lines if line.get("event") == "result")
    assert out["schema"] == "dk.ci-ladder.v1" and [c["id"] for c in out["changes"]] == ["selection-017", "canary-day3", "shadow-eligible", "enforced-refuted", "delta-holds"]
    project.extend({"issue view*": {"labels": [{"name": "ci-eval"}]}})
    assert cli.main(["--json", "ci", "ladder", "graduate", "shadow-eligible"]) == 1
    assert "ladder:graduate" in capsys.readouterr().out
    project.extend({"issue view*": {"labels": [{"name": "ci-eval"}, {"name": "ladder:graduate"}]}})
    assert cli.main(["--json", "ci", "ladder", "graduate", "shadow-eligible"]) == 1, "eligible needs the validated days too"
    assert "validated" in capsys.readouterr().out
    assert cli.main(["--json", "ci", "ladder", "revert", "canary-day3", "--because", "the queue wait regressed on day 3"]) == 0
    saved = ci_review.load_ladder(project.root)
    assert entry(saved, "canary-day3")["tier"] == "shadow" and entry(saved, "canary-day3")["history"][-1]["because"] == "the queue wait regressed on day 3"
    assert cli.main(["--json", "ci", "ladder", "revert", "canary-day3"]) == 2, "--because is required"
    assert cli.main(["--json", "ci", "ladder", "graduate", "nope"]) == 2


# ----------------------------------------------------------------------------- T015 (judge on T009): the follow-ups


def test_a_same_day_rerun_counts_nothing_and_reverts_nothing(project: Project) -> None:
    seeded(project)
    ladder, first = day(project)
    ci_review.save_ladder(project.root, ladder)
    again = ci_review.load_ladder(project.root)
    results = ci_review.evaluate_ladder(again, ci_review.review(project.root, since="7d", now=NOW), has_label=lambda issue: False)
    assert again == ladder, "the second evaluation of one day changes nothing"
    rerun = {r["id"]: r for r in results}
    assert all(r["repeated"] for r in results) and rerun["canary-day3"]["result"] == "refuted" and entry(again, "canary-day3")["tier"] == "shadow"
    assert rerun["shadow-eligible"]["eligible"] is True and entry(again, "shadow-eligible")["validated_days"] == 7
    text = ci_review.render_report(dict(ci_review.review(project.root, since="7d", now=NOW), ladder=results))
    assert "already recorded today" in text


def test_every_change_owns_one_issue_whose_number_is_written_into_the_ladder(project: Project) -> None:
    seeded(project)
    (project.root / ".dk" / "config.toml").write_text('agents = ["claude"]\n\n[ci-review]\nlandings_min = 100\n')
    data = ci_review.review(project.root, since="7d", now=NOW)
    assert [i["id"] for i in data["ladder_issues"]] == ["selection-017", "canary-day3", "shadow-eligible", "enforced-refuted", "delta-holds"]
    numbers = {cid: 60 + i for i, cid in enumerate(i["id"] for i in data["ladder_issues"])}
    project.extend({"label create*": "", "issue list --state all --search dk-ladder in:body": [],
                    "issue create*": {"__seq__": [f"https://github.com/data-kinetic/dk/issues/{n}" for n in numbers.values()]}})
    outcome = ci_review.file_issues(data)
    assert [c["number"] for c in outcome["created"]] == list(numbers.values()) and outcome["not_filed"] == []
    assert {c["id"]: c["issue"] for c in data["_ladder"]["changes"]} == numbers, "graduation reads the number from the ladder"
    raw = Path(str(project.scenario) + ".calls").read_text()
    assert "<!-- dk-ladder:shadow-eligible -->" in raw and "Eligible for canary" in raw and "ladder:graduate" in raw
    assert "--label ci-eval --label pre-launch" in raw.split("issue create --title Ladder: canary-day3", 1)[1].split("\n", 1)[0]
    quiet = raw.split("issue create --title Ladder: selection-017", 1)[1].split("\n", 1)[0]
    assert "--label ci-eval --body" in quiet and "pre-launch" not in quiet, "a quiet change gets no phase label"
    written = ci_review.write_report(project.root, data)
    assert entry(ci_review.load_ladder(project.root), "shadow-eligible")["issue"] == numbers["shadow-eligible"]
    assert written["ladder"] == ".dk/ci/ladder.json"


def test_a_malformed_predicate_refuses_its_entry_and_the_day_goes_on(project: Project) -> None:
    path = seeded(project)
    ladder = json.loads(path.read_text())
    entry(ladder, "delta-holds")["predicate"] = "queue_wait_p50 ~ 3"
    path.write_text(json.dumps(ladder))
    data = ci_review.review(project.root, since="7d", now=NOW)
    by = {r["id"]: r for r in data["ladder"]}
    assert by["delta-holds"]["result"] == "refused" and "predicate" in by["delta-holds"]["refused"]
    assert by["canary-day3"]["result"] == "refuted" and by["shadow-eligible"]["result"] == "validated"
    assert "refused:" in ci_review.render_report(data) and entry(data["_ladder"], "delta-holds")["validated_days"] == 1


def test_the_enforced_tiers_uncounted_landings_are_said(project: Project, capsys) -> None:
    from dkify import cli

    path = seeded(project)
    ladder = json.loads(path.read_text())
    entry(ladder, "enforced-refuted")["predicate"] = "publish_refusals == 1"  # validated today, so it stays enforced
    path.write_text(json.dumps(ladder))
    data = ci_review.review(project.root, since="7d", now=NOW)
    text = ci_review.render_report(data)
    assert "500-landings rule (FR-016) is not counted" in text
    assert cli.main(["ci", "ladder"]) == 0 and "500-landings" in capsys.readouterr().out
    ci_review.write_report(project.root, data)
    assert "500-landings" in (project.root / "common" / "ci-reviews" / "baseline.md").read_text()


def test_the_baseline_file_is_byte_stable_across_days_without_a_graduation(project: Project) -> None:
    seeded(project)
    first = ci_review.write_report(project.root, ci_review.review(project.root, since="7d", now=NOW))
    baseline = project.root / first["baseline"]
    before = baseline.read_bytes()
    ladder = ci_review.load_ladder(project.root)
    for change in ladder["changes"]:
        change["last"] = {"result": "validated", "date": "2026-11-04"}  # yesterday: tomorrow's run counts again
    ci_review.save_ladder(project.root, ladder)
    ci_review.write_report(project.root, ci_review.review(project.root, since="7d", now=NOW))
    assert baseline.read_bytes() == before
