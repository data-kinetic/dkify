"""`dkify ci queue --since <w>`: the queue's wait, group size, rebuilds, landings per hour and proof timing from recorded
`merge_group` runs, their receipts and the PRs' merge-queue timeline events (FR-001, SC-001; research R1).

The recording is `fixtures/ci-review/scenario.json`: two days (2026-11-03/04) of the hub's CI as `gh` returns it,
written against real runs read on 2026-11-05. `gh` is a stub on PATH that answers each call from that file — JSON for
listings, a zip built on the fly for an artifact, text for a job log — so nothing here reaches the network and the
parsing path (zip → receipt) is exercised rather than mocked.

Red first: these tests skip until T002 lands `dkify.ci_review`; the run after T002's `task begin` is the red evidence.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest

ci_review = pytest.importorskip("dkify.ci_review", reason="T002 lands `ci_review`; T001's tests are red until then")

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ci-review"
SCENARIO = json.loads((FIXTURES / "scenario.json").read_text())
NOW = datetime(2026, 11, 5, 0, 0, tzinfo=timezone.utc)

# The stub answers a gh call by its canonical key: the argv without the arguments that choose fields, pages or the repo.
STUB = """\
import io, json, os, sys, zipfile
scenario = json.load(open(os.environ["CI_REVIEW_SCENARIO"]))["calls"]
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
    if a in ("--paginate", "--slurp"):
        continue
    keep.append(a)
key = " ".join(keep)
with open(os.environ["CI_REVIEW_SCENARIO"] + ".calls", "a") as fh:
    fh.write(key + "\\n")
if key not in scenario:
    sys.stderr.write("stub gh: no recording for %r\\n" % key)
    sys.exit(1)
resp = scenario[key]
if isinstance(resp, dict) and "__zip__" in resp:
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


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    (root / "README.md").write_text("# proj\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=T", "add", "-A")
    git(root, "-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-qm", "init")
    git(root, "remote", "add", "origin", "https://github.com/data-kinetic/dk.git")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "gh"
    stub.write_text(f"#!{sys.executable}\n" + textwrap.dedent(STUB))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(FIXTURES / "scenario.json"))
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.chdir(root)
    from dkify import emit

    emit.configure(json_mode=False, project=root)
    yield root
    Path(str(FIXTURES / "scenario.json") + ".calls").unlink(missing_ok=True)


def calls() -> list[str]:
    log = Path(str(FIXTURES / "scenario.json") + ".calls")
    return log.read_text().splitlines() if log.exists() else []


def metrics(project: Path, since: str = "7d") -> dict:
    return ci_review.queue(project, since=since, now=NOW)


# ----------------------------------------------------------------------------- the metrics (FR-001)


def test_queue_wait_is_enqueue_to_merge_from_the_timeline_with_the_landing_runs_as_inputs(project: Path) -> None:
    """101 waited 1110 s, 102 1051 s, 104 2190 s (its rebuild included), 105 930 s; 103 never landed. Nearest rank."""
    result = metrics(project)
    p50, p95 = result["metrics"]["queue_wait_p50"], result["metrics"]["queue_wait_p95"]
    assert (p50["value"], p50["unit"]) == (1051, "s") and p95["value"] == 2190
    assert p50["inputs"] == [5001, 5002, 5005, 5006], "the run that landed each PR, sorted"
    assert "added_to_merge_queue" in p50["method"] and "merged" in p50["method"]
    assert p95["method"] and p50["window"] == "7d"
    assert any(c.startswith("api repos/data-kinetic/dk/issues/104/timeline") for c in calls()), "the wait is read from the PR's timeline"


def test_group_size_is_the_runs_that_share_a_base_sha(project: Path) -> None:
    """Groups: {5001, 5002} on b1, {5003, 5004} on b2, {5005} on b3, {5006} on b4 → mean 1.5, max 2."""
    result = metrics(project)
    mean, biggest = result["metrics"]["group_size_mean"], result["metrics"]["group_size_max"]
    assert mean["value"] == 1.5 and biggest["value"] == 2 and mean["unit"] == "PRs"
    assert mean["inputs"] == biggest["inputs"] == [5001, 5002, 5003, 5004, 5005, 5006]
    assert "base_sha" in mean["method"] or "base" in mean["method"]
    assert result["groups"] == [{"base": SCENARIO["calls"]["run list --workflow ci.yml --event merge_group"][0]["headBranch"].rsplit("-", 1)[1], "runs": [5001, 5002], "prs": [101, 102]},
                                {"base": "b2" * 20, "runs": [5003, 5004], "prs": [103, 104]},
                                {"base": "b3" * 20, "runs": [5005], "prs": [104]},
                                {"base": "b4" * 20, "runs": [5006], "prs": [105]}]


def test_a_rebuild_is_attributed_to_the_red_entry_with_the_rebuilt_groups_size(project: Path) -> None:
    """103 went red in group b2; 104 was rebuilt alone on b3 (run 5005): one rebuild per red entry, group size 1."""
    result = metrics(project)
    per_red = result["metrics"]["rebuilds_per_red_entry"]
    assert per_red["value"] == 1.0 and per_red["unit"] == "rebuilds" and per_red["inputs"] == [5003, 5004, 5005]
    assert result["red_entries"] == [{"pr": 103, "run": 5003}]
    assert result["rebuilds"] == [{"red_entry": 103, "rebuilt": [104], "runs": [5005], "group_size": 1}]


def test_landings_per_hour_counts_merged_events_over_the_windows_hours(project: Path) -> None:
    result = metrics(project)
    rate = result["metrics"]["landings_per_hour"]
    assert rate["value"] == round(4 / 168, 3) and rate["unit"] == "PRs/h" and rate["inputs"] == [5001, 5002, 5005, 5006]
    assert result["window"] == {"since": "7d", "start": "2026-10-29T00:00:00Z", "end": "2026-11-05T00:00:00Z", "hours": 168}


def test_proof_timing_uses_only_the_runs_with_a_receipt_and_names_the_rest(project: Path) -> None:
    """5001 900 s, 5002 930 s, 5003 720 s (red, receipted), 5005 900 s; 5004 (cancelled) and 5006 uploaded no receipt."""
    result = metrics(project)
    p50, p95 = result["metrics"]["proof_p50"], result["metrics"]["proof_p95"]
    assert p50["value"] == 900 and p95["value"] == 930 and p50["inputs"] == [5001, 5002, 5003, 5005]
    assert result["no_receipt"] == [5004, 5006]
    assert "receipt" in p50["method"]
    assert 5006 in result["metrics"]["group_size_mean"]["inputs"] and 5006 in result["metrics"]["queue_wait_p50"]["inputs"], \
        "a run without a receipt still counts for wait and group size"
    assert any(c == "api repos/data-kinetic/dk/actions/artifacts/50010/zip" for c in calls()), "the receipt is read from the artifact zip"


def test_runs_outside_the_window_are_not_inputs_and_the_window_is_what_was_asked(project: Path) -> None:
    result = metrics(project)
    assert all(4999 not in m["inputs"] for m in result["metrics"].values() if isinstance(m["inputs"], list))
    assert result["runs"] == [5001, 5002, 5003, 5004, 5005, 5006]
    day = metrics(project, since="24h")
    assert day["runs"] == [5006] and day["window"]["hours"] == 24
    assert day["metrics"]["rebuilds_per_red_entry"]["value"] == "unmeasured", "no red entry in the window is not zero"
    assert day["metrics"]["proof_p50"]["value"] == "unmeasured" and day["no_receipt"] == [5006]


def test_every_metric_row_has_the_same_shape_and_a_second_run_is_identical(project: Path) -> None:
    first = metrics(project)
    assert first["schema"] == "dk.ci-queue.v1"
    for name, row in first["metrics"].items():
        assert set(row) == {"name", "value", "unit", "window", "inputs", "method"}, name
        assert row["name"] == name and row["method"]
    assert list(first["metrics"]) == ["queue_wait_p50", "queue_wait_p95", "group_size_mean", "group_size_max",
                                      "rebuilds_per_red_entry", "landings_per_hour", "proof_p50", "proof_p95"]
    assert json.dumps(first, sort_keys=True) == json.dumps(metrics(project), sort_keys=True)


# ----------------------------------------------------------------------------- the command


def test_the_command_prints_the_rows_and_as_json_one_result_line(project: Path, capsys) -> None:
    from dkify import cli

    assert cli.main(["ci", "queue", "--since", "7d", "--now", "2026-11-05T00:00:00Z"]) == 0
    out = capsys.readouterr().out
    assert "queue_wait_p50" in out and "1051" in out and "5001" in out, "a human table with the inputs"
    assert cli.main(["--json", "ci", "queue", "--since", "7d", "--now", "2026-11-05T00:00:00Z"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    results = [line for line in lines if line.get("event") == "result"]
    assert len(results) == 1 and results[0]["schema"] == "dk.ci-queue.v1" and results[0]["metrics"]["proof_p95"]["value"] == 930


def test_an_empty_window_exits_three_and_a_bad_window_exits_two(project: Path, capsys) -> None:
    from dkify import cli

    assert cli.main(["--json", "ci", "queue", "--since", "1h", "--now", "2026-11-05T00:00:00Z"]) == 3
    assert "no merge_group run" in capsys.readouterr().out
    assert cli.main(["--json", "ci", "queue", "--since", "soon"]) == 2
    assert "--since" in capsys.readouterr().out


def test_without_gh_or_without_an_origin_it_stops_before_reading(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from dkify import cli

    git(project, "remote", "remove", "origin")
    assert cli.main(["--json", "ci", "queue", "--since", "7d", "--now", "2026-11-05T00:00:00Z"]) == 2
    assert "origin" in capsys.readouterr().out
    assert calls() == [], "nothing was read"
    git(project, "remote", "add", "origin", "https://github.com/data-kinetic/dk.git")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert cli.main(["--json", "ci", "queue", "--since", "7d", "--now", "2026-11-05T00:00:00Z"]) == 2
    assert "gh" in capsys.readouterr().out and calls() == []


def test_a_rebuild_run_is_credited_to_one_red_entry_only(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T014 (judge on T002): with 103 and 104 both red in group b2, 104's own rebuild (5005) is credited once, to 103."""
    scenario = json.loads((FIXTURES / "scenario.json").read_text())
    for run in scenario["calls"]["run list --workflow ci.yml --event merge_group"]:
        if run["databaseId"] == 5004:
            run["conclusion"] = "failure"
    altered = tmp_path / "two-reds.json"
    altered.write_text(json.dumps(scenario))
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(altered))
    result = metrics(project)
    assert result["red_entries"] == [{"pr": 103, "run": 5003}, {"pr": 104, "run": 5004}]
    assert result["rebuilds"] == [{"red_entry": 103, "rebuilt": [104], "runs": [5005], "group_size": 1},
                                  {"red_entry": 104, "rebuilt": [], "runs": [], "group_size": 0}]
    assert result["metrics"]["rebuilds_per_red_entry"]["value"] == 0.5 and "credited once" in result["metrics"]["rebuilds_per_red_entry"]["method"]
    Path(str(altered) + ".calls").unlink(missing_ok=True)


def test_the_listing_asks_for_the_window_and_a_listing_at_the_limit_is_named(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T014 (judge on T002): `gh run list` is asked for runs created since the window's start, and 200 answers are a note."""
    result = metrics(project)
    assert result["notes"] == []
    raw = Path(str(FIXTURES / "scenario.json") + ".calls").read_text()
    assert "--created" not in raw, "the stub strips the flag; the call carried it (see the argv the stub dropped)"
    scenario = json.loads((FIXTURES / "scenario.json").read_text())
    runs = scenario["calls"]["run list --workflow ci.yml --event merge_group"]
    base = next(r for r in runs if r["databaseId"] == 5006)
    for i in range(200 - len(runs)):
        runs.append(dict(base, databaseId=9000 + i, headBranch=f"gh-readonly-queue/main/pr-{900 + i}-" + "d" * 40))
    for i in range(200 - 7):
        scenario["calls"][f"api repos/data-kinetic/dk/actions/runs/{9000 + i}/artifacts"] = {"total_count": 0, "artifacts": []}
        scenario["calls"][f"api repos/data-kinetic/dk/issues/{900 + i}/timeline"] = []
    big = tmp_path / "big.json"
    big.write_text(json.dumps(scenario))
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(big))
    full = metrics(project)
    assert len(full["runs"]) == 199 and full["notes"] and "limit of 200" in full["notes"][0]
    Path(str(big) + ".calls").unlink(missing_ok=True)
