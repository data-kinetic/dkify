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
import json, os, sys
scenario = json.load(open(os.environ["CI_REVIEW_SCENARIO"]))["calls"]
argv = sys.argv[1:]
if argv[:2] == ["run", "list"]:
    with open(os.environ["CI_REVIEW_SCENARIO"] + ".listing", "w") as fh:
        json.dump(argv, fh)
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
    # Hundreds of short-lived gh processes per full listing. The stub needs only the standard library.
    stub.write_text(f"#!{sys.executable} -S\n" + textwrap.dedent(STUB))
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    scenario = tmp_path / "scenario.json"   # a copy per test: the stub's call log sits beside it, never shared across xdist workers
    scenario.write_bytes((FIXTURES / "scenario.json").read_bytes())
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(scenario))
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "dkhome"))
    monkeypatch.chdir(root)
    from dkify import emit

    emit.configure(json_mode=False, project=root)
    return root


def calls() -> list[str]:
    log = Path(os.environ["CI_REVIEW_SCENARIO"] + ".calls")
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


def assert_listing_window() -> None:
    argv = json.loads(Path(os.environ["CI_REVIEW_SCENARIO"] + ".listing").read_text())
    assert argv[argv.index("--created") + 1] == ">=2026-10-29"
    assert argv[argv.index("--limit") + 1] == "200"


def test_the_listing_asks_for_the_window_and_a_listing_at_the_limit_is_named(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T014 (judge on T002): `gh run list` is asked for runs created since the window's start, and 200 answers are a note."""
    result = metrics(project)
    assert result["notes"] == []
    assert_listing_window()
    assert all("--created" not in call for call in calls())
    scenario = json.loads((FIXTURES / "scenario.json").read_text())
    runs = scenario["calls"]["run list --workflow ci.yml --event merge_group"]
    base = next(r for r in runs if r["databaseId"] == 5006)
    expected = set()
    for i in range(200 - len(runs)):
        runs.append(dict(base, databaseId=9000 + i, headBranch=f"gh-readonly-queue/main/pr-{900 + i}-" + "d" * 40))
        artifacts = f"api repos/data-kinetic/dk/actions/runs/{9000 + i}/artifacts"
        timeline = f"api repos/data-kinetic/dk/issues/{900 + i}/timeline"
        scenario["calls"][artifacts] = {"total_count": 0, "artifacts": []}
        scenario["calls"][timeline] = []
        expected.update((artifacts, timeline))
    big = tmp_path / "big.json"
    big.write_text(json.dumps(scenario))
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(big))
    full = metrics(project)
    assert_listing_window()
    assert expected <= set(calls())
    assert len(full["runs"]) == 199 and full["notes"] and "limit of 200" in full["notes"][0]


def test_a_batch_is_a_chain_of_runs_each_built_on_the_previous_entrys_head(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T018 (the rehearsal of 2026-11-06): ten entries enqueued inside 17 s got ten runs created within 7 s, `pr-60`'s base
    being `pr-59`'s head and so on; they are one group of ten. A run an hour later that builds on the last head is the
    next batch, not this one."""
    scenario = json.loads((FIXTURES / "scenario.json").read_text())
    runs = scenario["calls"]["run list --workflow ci.yml --event merge_group"]
    head = "e0" * 20
    for i in range(10):
        pr, rid = 201 + i, 9001 + i
        new_head = f"e{i + 1:x}" * 20 if i < 9 else "ea" * 20
        new_head = (f"{i + 1:02x}" * 20)[:40]
        runs.append({"databaseId": rid, "headSha": new_head, "headBranch": f"gh-readonly-queue/main/pr-{pr}-{head}", "status": "completed",
                     "conclusion": "success", "event": "merge_group", "name": "ci", "createdAt": f"2026-11-04T12:00:{i:02d}Z",
                     "updatedAt": f"2026-11-04T12:14:{i:02d}Z", "startedAt": f"2026-11-04T12:00:{i:02d}Z", "url": ""})
        scenario["calls"][f"api repos/data-kinetic/dk/actions/runs/{rid}/artifacts"] = {"total_count": 0, "artifacts": []}
        scenario["calls"][f"api repos/data-kinetic/dk/issues/{pr}/timeline"] = [
            {"event": "added_to_merge_queue", "created_at": f"2026-11-04T11:59:{i:02d}Z"},
            {"event": "merged", "created_at": "2026-11-04T12:16:00Z", "commit_id": new_head}]
        head = new_head
    # the next batch, an hour later, builds on the last head: not this group
    runs.append({"databaseId": 9100, "headSha": "ff" * 20, "headBranch": f"gh-readonly-queue/main/pr-300-{head}", "status": "completed",
                 "conclusion": "success", "event": "merge_group", "name": "ci", "createdAt": "2026-11-04T13:10:00Z",
                 "updatedAt": "2026-11-04T13:24:00Z", "startedAt": "2026-11-04T13:10:00Z", "url": ""})
    scenario["calls"]["api repos/data-kinetic/dk/actions/runs/9100/artifacts"] = {"total_count": 0, "artifacts": []}
    scenario["calls"]["api repos/data-kinetic/dk/issues/300/timeline"] = []
    altered = tmp_path / "batch.json"
    altered.write_text(json.dumps(scenario))
    monkeypatch.setenv("CI_REVIEW_SCENARIO", str(altered))
    result = metrics(project)
    batch = next(g for g in result["groups"] if 9001 in g["runs"])
    assert batch["runs"] == list(range(9001, 9011)) and batch["prs"] == list(range(201, 211)) and batch["base"] == "e0" * 20
    assert next(g for g in result["groups"] if 9100 in g["runs"])["runs"] == [9100], "an hour later is the next batch"
    assert result["metrics"]["group_size_max"]["value"] == 10
    assert "each entry's base is the previous entry's head" in result["metrics"]["group_size_mean"]["method"]
    assert result["groups"][:4] == [{"base": "b1" * 20, "runs": [5001, 5002], "prs": [101, 102]}, {"base": "b2" * 20, "runs": [5003, 5004], "prs": [103, 104]},
                                    {"base": "b3" * 20, "runs": [5005], "prs": [104]}, {"base": "b4" * 20, "runs": [5006], "prs": [105]}], "the recorded groups stand"


def test_an_active_queue_run_never_contributes_proof_timing_or_fetches_artifacts(project: Path) -> None:
    path = Path(os.environ["CI_REVIEW_SCENARIO"])
    source = json.loads(path.read_text())
    runs = next(value for key, value in source["calls"].items() if "merge_group" in key)
    runs[0].update(status="in_progress", conclusion=None)
    path.write_text(json.dumps(source))
    result = metrics(project)
    assert 5001 not in result["metrics"]["proof_p50"]["inputs"]
    assert not any("/runs/5001/artifacts" in call for call in calls())
    attention = {item["run"]: item for item in result["proof_attention"]}
    assert attention[5001]["state"] == "pending"
    assert attention[5003]["jobs"] == ["clean-proof"]
    assert attention[5006]["state"] == "missing_receipt"
    assert attention[5006]["pr_merged_in_window"]
    assert 5002 not in attention
    assert "run 5006" in ci_review.render_queue(result)


@pytest.mark.parametrize("problem", ["wrong_name", "wrong_run", "wrong_repo", "wrong_head", "duplicate",
                                     "expired", "wrong_file", "incomplete_listing"])
def test_only_the_queue_runs_own_receipt_counts(project: Path, problem: str) -> None:
    path = Path(os.environ["CI_REVIEW_SCENARIO"])
    source = json.loads(path.read_text())
    responses = source["calls"]
    listing = responses["api repos/data-kinetic/dk/actions/runs/5001/artifacts"]
    artifact = listing["artifacts"][0]
    files = responses["api repos/data-kinetic/dk/actions/artifacts/50010/zip"]["__zip__"]
    receipt = files["proof-receipt.json"]
    if problem == "wrong_name":
        artifact["name"] = "proof-receipt-other"
    elif problem == "wrong_run":
        receipt["run_id"] = 5010
    elif problem == "wrong_repo":
        receipt["repository"] = "elsewhere/dk"
    elif problem == "wrong_head":
        receipt["head_sha"] = "a" * 40
    elif problem == "duplicate":
        listing["artifacts"].append(dict(artifact))
        listing["total_count"] = 2
    elif problem == "expired":
        artifact["expired"] = True
    elif problem == "wrong_file":
        files["other.json"] = files.pop("proof-receipt.json")
    else:
        listing["total_count"] = 2
    path.write_text(json.dumps(source))
    result = metrics(project)
    assert result["metrics"]["proof_p50"]["inputs"] == [5002, 5003, 5005]
    assert 5001 in result["no_receipt"]


def test_malformed_skips_and_failed_runs_cannot_disappear_from_the_report():
    run = {"id": 11, "status": "completed", "conclusion": "success", "pr": 12}
    jobs = [{"job": name, "selected": True, "result": "success"} for name in ("clean-proof", "compat", "docker")]
    receipt = {11: {"jobs": jobs}}
    assert ci_review.proof_attention([run], receipt, set()) == []
    jobs[-1].update(selected=False, result="skipped")
    assert ci_review.proof_attention([run], receipt, set())[0]["jobs"] == ["docker"]
    jobs[-1]["reason"] = "no matching paths"
    assert ci_review.proof_attention([run], receipt, set()) == []
    assert ci_review.proof_attention([{**run, "conclusion": "failure"}], receipt, set())[0]["state"] == "run_unsuccessful"
    jobs[-1]["job"] = "compat"
    assert ci_review.proof_attention([run], receipt, set())[0]["state"] == "invalid_jobs"


@pytest.mark.parametrize("damaged", [True, False])
def test_corrupt_or_oversized_archives_are_unusable(monkeypatch, damaged):
    import io
    import zipfile

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        name = "proof-receipt.json"
        document = {"repository": "org/repo", "run_id": 51, "event": "merge_group", "head_sha": "b" * 40}
        bundle.writestr(name, json.dumps(document) + (" " * (1024 * 1024) if not damaged else ""))
    data = bytearray(archive.getvalue())
    if damaged:
        data[30 + len(name)] = 7  # invalid DEFLATE block in an otherwise readable zip
    item = {"id": 92, "name": "proof-receipt-" + document["head_sha"], "expired": False}
    monkeypatch.setattr(ci_review, "gh_json", lambda *args: {"total_count": 1, "artifacts": [item]})
    monkeypatch.setattr(ci_review, "gh_bytes", lambda *args: bytes(data))
    run = {"id": 51, "head": document["head_sha"], "status": "completed"}
    assert ci_review.receipt("org/repo", run) is None


def test_repository_case_is_insensitive_but_head_case_is_exact(project: Path) -> None:
    path = Path(os.environ["CI_REVIEW_SCENARIO"])
    source = json.loads(path.read_text())
    files = source["calls"]["api repos/data-kinetic/dk/actions/artifacts/50010/zip"]["__zip__"]
    files["proof-receipt.json"]["repository"] = "Data-Kinetic/DK"
    path.write_text(json.dumps(source))
    assert 5001 in metrics(project)["metrics"]["proof_p50"]["inputs"]
    files["proof-receipt.json"]["head_sha"] = files["proof-receipt.json"]["head_sha"].upper()
    path.write_text(json.dumps(source))
    assert 5001 in metrics(project)["no_receipt"]
