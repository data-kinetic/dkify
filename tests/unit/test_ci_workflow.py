"""The `proof` jobs run for the paths they prove, and a docs-only merge is exempt (FR-004).

`merge_group` and `schedule` accept no `paths:` filter, so the decision is made by the `changes` job and carried in
each proof job's `if`. This test reads the workflow and applies the *actual* patterns to path lists, so a regex that
stops matching (or a job that loses its gate) fails here rather than costing an hour of proof on a docs commit.

The `receipt` job publishes those decisions for the publisher to bind a landed commit to (FR-013), so its exclusions
must still quote the patterns this file applies: a pattern that moves leaves a reason behind that has stopped being
true.

The queue reads the required `ci` check on the merge group's own commit, so `replay` must run there too, and the
`receipt` job's last step reads its uploaded receipt back through `--require-pass`: a queue run whose in-scope proof
failed has to be a failing check, not a green one with a red receipt attached.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[5] / ".github" / "workflows" / "ci.yml"
pytestmark = pytest.mark.skipif(
    not WORKFLOW.is_file(),
    reason="monorepo-only: requires .github/workflows/ci.yml from the dk monorepo",
)
DOCS_ONLY = ["docs/readme.md", ".dk/specs/006-replay-under-six/spec.md", "_attic/roadmap.md", "common/plan/x.md"]
CODE = "packages/py/dkify/src/dkify/gates.py"
TOOLS = "tools/scripts/checkset.mjs"


@pytest.fixture(scope="module")
def jobs() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]


def patterns(jobs: dict) -> dict[str, str]:
    """The three `hits '<regex>'` patterns, read from the step that computes them."""
    run = next(step for step in jobs["changes"]["steps"] if step.get("id") == "paths")["run"]
    found = dict(re.findall(r'echo "(\w+)=\$\(hits \'([^\']+)\'\)"', run))
    assert set(found) == {"docker", "compat", "clean"}, found
    return found


def matches(pattern: str, paths: list[str]) -> bool:
    return any(re.search(pattern, path) for path in paths)


def test_the_changes_job_runs_where_proof_runs(jobs):
    condition = str(jobs["changes"]["if"])
    assert "github.event_name != 'pull_request'" in condition
    assert "github.event_name != 'push'" in condition, "the queue and the nightly run, not a push"
    assert jobs["changes"]["outputs"].keys() == {"docker", "compat", "clean"}


def test_every_proof_job_depends_on_its_own_subject(jobs):
    proof = {name: job for name, job in jobs.items() if str(job.get("name", "")).startswith("proof:")}
    assert {"clean-proof", "compat", "docker"} <= set(proof), proof.keys()
    for name in ("clean-proof", "compat", "docker"):
        assert proof[name]["needs"] == "changes", name
        output = {"clean-proof": "clean", "compat": "compat", "docker": "docker"}[name]
        assert f"needs.changes.outputs.{output} == 'true'" in str(proof[name]["if"]), name


def test_a_docs_only_change_matches_nothing(jobs):
    """The exemption, applied to the real patterns: no subject moved, so every proof job skips."""
    found = patterns(jobs)
    assert not any(matches(pattern, DOCS_ONLY) for pattern in found.values()), found


def test_a_dkify_change_proves_compatibility_and_the_clean_clone_but_not_docker(jobs):
    found = patterns(jobs)
    assert matches(found["compat"], [CODE])
    assert matches(found["clean"], [CODE])
    assert not matches(found["docker"], [CODE]), "a Python CLI change needs no docker-marked suite"


def test_a_change_to_the_compose_stack_proves_docker(jobs):
    """The proof's own inputs: a change to the compose stack or its specs runs the compose proof."""
    found = patterns(jobs)
    stack = ["infra/compose/compose.yaml", "tests/e2e/j2-controls.spec.ts", "tests/e2e/support/harness.ts"]
    assert matches(found["docker"], stack), found["docker"]
    assert matches(found["clean"], stack), "the clean clone builds the same image"
    assert not matches(found["compat"], stack), "and nothing of it is the dkify package"


def test_a_tools_change_proves_only_the_clean_clone(jobs):
    found = patterns(jobs)
    assert matches(found["clean"], [TOOLS])
    assert not matches(found["compat"], [TOOLS]) and not matches(found["docker"], [TOOLS])


# The receipt's job name for each `changes` subject: what the publisher reads back per proof (FR-013).
RECEIPT_SUBJECT = {"clean-proof": "clean", "compat": "compat", "docker": "docker"}


def receipt_step(jobs: dict, needle: str) -> dict:
    """The `receipt` step whose `run` mentions `needle`."""
    return next(step for step in jobs["receipt"]["steps"] if needle in str(step.get("run", "")))


def test_the_budget_lane_uses_the_slack_it_defines(jobs):
    """`DKIFY_BUDGET_SLACK` exists for a slow runner; the lane that runs on one must set it, and not to a value that hides a regression."""
    step = next(s for s in jobs["docker"]["steps"] if s.get("name") == "dkify wall-clock budgets")
    slack = float((step.get("env") or {})["DKIFY_BUDGET_SLACK"])
    assert 1.0 < slack <= 2.0, slack
    assert "test:timing" in str(step["run"])


def test_dkify_replays_surface_skips_and_slow_phases(jobs):
    """Preserve the failure and error summary when showing skips. Profile only the replay lanes."""
    root = WORKFLOW.parents[2]
    clean = json.loads((root / "package.json").read_text())["scripts"]["check:replay:py"]
    commands = [clean.split("&&", 1)[0]]
    for job in ("replay-py", "replay-rest"):
        commands.append(next(line for step in jobs[job]["steps"] for line in step.get("run", "").splitlines()
                             if "--package dkify pytest" in line))
    for command in commands:
        assert '-m "not timing"' in command
        assert {"-rfEs", "--durations=10", "--durations-min=1"} <= set(command.split())
    timing = next(step for step in jobs["docker"]["steps"] if "test:timing" in step.get("run", ""))
    assert timing["env"].get("PYTEST_ADDOPTS") == "-rfEs"


def test_the_receipt_job_runs_on_the_queue_whatever_the_proofs_did(jobs):
    """`always()`: a failed or cancelled proof must still produce the receipt the publisher refuses on."""
    receipt = jobs["receipt"]
    assert receipt["name"] == "proof: receipt"
    condition = str(receipt["if"])
    assert "always()" in condition, "a failed proof must be recorded, not hidden behind a skipped job"
    assert "github.event_name == 'merge_group'" in condition, "only the queue's run proves a landing"
    assert receipt["timeout-minutes"] == 10
    assert receipt["permissions"] == {"contents": "read"}
    for step in receipt["steps"]:
        pinned = str(step.get("uses", ""))
        if pinned:
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", pinned), f"{pinned} is not pinned to a commit"


def test_the_receipt_records_each_proof_job_own_outcome(jobs):
    """Every recorded result is that job's `needs.<job>.result`, and every selection the subject's own output."""
    receipt = jobs["receipt"]
    assert set(receipt["needs"]) == {"changes", *RECEIPT_SUBJECT}
    env = receipt_step(jobs, "proof-receipt.mjs")["env"]
    observed = env["DK_JOBS"]
    for job, subject in RECEIPT_SUBJECT.items():
        assert f'"{job}"' in observed, job
        assert f"needs.{job}.result" in observed, f"{job} must record its own outcome"
        assert f"needs.changes.outputs.{subject} == 'true'" in observed, f"{job} must record its selection"
    assert "needs.changes.result" in env["DK_CHANGES_RESULT"], "an undecided selection is not a receipt"


def test_the_receipt_is_uploaded_under_the_queue_head(jobs):
    upload = next(
        step
        for step in jobs["receipt"]["steps"]
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    )
    name = upload["with"]["name"]
    assert name.startswith("proof-receipt-"), name
    assert name == "proof-receipt-${{ github.event.merge_group.head_sha }}", name
    assert upload["with"]["path"] == "proof-receipt.json"
    assert upload["with"]["if-no-files-found"] == "error", "a receipt that was not written must fail the job"
    assert "--out proof-receipt.json" in receipt_step(jobs, "proof-receipt.mjs")["run"]


EXCLUSION = re.compile(r"^no path matching (.+) moved in the queue diff$")


def test_each_documented_exclusion_quotes_its_pattern(jobs):
    """The reason must quote *the* pattern the `changes` job tests, not merely contain it.

    A membership check lets a half-merged change through: the reason keeps the old pattern while the gate tests the
    new one, the receipt still reads as true, and a subject silently stops being proved (2026-11-08, #106 → #108
    landed the sentence and lost the pattern). Equality is the invariant — both are regex source, so compare the
    strings.
    """
    exclusions = json.loads(receipt_step(jobs, "proof-receipt.mjs")["env"]["DK_EXCLUSIONS"])
    assert set(exclusions) == set(RECEIPT_SUBJECT)
    found = patterns(jobs)
    for job, subject in RECEIPT_SUBJECT.items():
        quoted = EXCLUSION.match(exclusions[job])
        assert quoted, f"{job}'s exclusion is not in the expected shape: {exclusions[job]!r}"
        assert quoted.group(1) == found[subject], (
            f"{job}'s reason quotes {quoted.group(1)!r} while the gate tests {found[subject]!r}")


def test_replay_reports_a_result_on_every_ref_the_queue_reads(jobs):
    """The queue evaluates the required `ci` check on the merge group's commit, so `replay` runs there too.

    Drop `merge_group` (back to `pull_request || push`) and the required check is never reported on the merge group's
    ref, so nothing the queue can read says the replay passed. Every other ref keeps its run: a pull request and a
    push are still replayed, and the two runs a person starts on purpose stay out of it.
    """
    condition = str(jobs["replay"]["if"])
    assert condition == "always() && github.event_name != 'schedule' && github.event_name != 'workflow_dispatch'", (
        "replay must run for a pull request, a push and a merge group, and only for those: " + condition
    )
    serialised = json.dumps(jobs["replay"]["steps"])
    assert "github.event.pull_request" not in serialised, (
        "a merge-group run has no pull_request payload; a step reading it would fail on the queue's ref"
    )


def test_the_required_check_is_red_when_any_leg_is_not_green(jobs):
    """`replay` gates every leg and runs whatever they did: a job skipped because a need failed reports *skipped*, and
    GitHub counts a skipped required check as passing, so without `always()` a red shard would let the queue land."""
    replay = jobs["replay"]
    legs = {"scope", "replay-py", "replay-js", "replay-rest"}
    assert set(replay["needs"]) == legs
    assert str(replay["if"]).startswith("always() && ")
    run = replay["steps"][-1]["run"]
    assert f"length == {len(legs)}" in run and "exit 1" in run
    start = run.index("jq -e '") + len("jq -e '")
    gate = run[start:run.index("' <<<\"$LEGS\"", start)]

    def green(**results: str) -> bool:
        legs_json = {leg: {"result": "success", "outputs": {}} for leg in legs}
        legs_json["scope"]["outputs"]["full"] = results.pop("full", "true")
        for leg, result in results.items():
            legs_json[leg.replace("_", "-")]["result"] = result
        out = subprocess.run(["jq", "-e", gate], input=json.dumps(legs_json), capture_output=True, text=True)
        return out.returncode == 0

    assert green()
    assert not green(replay_py="failure"), "a red shard is a red gate"
    assert not green(replay_py="skipped"), "a skipped shard needs a k8s-only scope"
    assert green(replay_py="skipped", full="false"), "a k8s-only change skips the shards"
    assert not green(replay_py="skipped", full="false", replay_js="cancelled")
    assert not green(replay_py="skipped", full="false", scope="failure"), "an undecided scope is not a narrowed one"


def scope_says(tmp_path: Path, script: str, event: str, paths: list[str]) -> str:
    """Run the scope step's own script in a throwaway repo whose merge commit touches `paths`."""
    repo = tmp_path / event
    repo.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True)  # noqa: E731
    git("init", "-q", "-b", "main")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD").stdout.strip()
    for rel in paths:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("x")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "change")
    out_file = tmp_path / f"{event}.out"
    env = {"PATH": os.environ["PATH"], "EVENT": event, "QUEUE_BASE": base if event == "merge_group" else "",
           "GITHUB_OUTPUT": str(out_file), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    subprocess.run(["bash", "-c", script], cwd=repo, env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out_file.read_text().splitlines())["full"]


@pytest.mark.parametrize("event", ["pull_request", "merge_group"])
def test_only_a_k8s_only_change_narrows_the_replay(jobs, tmp_path, event):
    """The shards are skipped for a pin and for nothing else; a push to main always gets the full replay."""
    script = next(step for step in jobs["scope"]["steps"] if step.get("id") == "diff")["run"]
    pin = ["k8s/overlays/stage/kustomization.yaml"]
    assert scope_says(tmp_path / "pin", script, event, pin) == "false"
    assert scope_says(tmp_path / "mixed", script, event, [*pin, CODE]) == "true"
    assert scope_says(tmp_path / "docs", script, event, DOCS_ONLY) == "true"
    assert scope_says(tmp_path / "empty", script, event, []) == "true", "an empty diff is not a pin"
    assert scope_says(tmp_path / "push", script, "push", pin) == "true", "main always replays everything"
    assert "needs.scope.outputs.full == 'true'" in str(jobs["replay-py"]["if"])


def test_the_receipt_job_gates_itself_on_the_receipt(jobs):
    """Upload first, then read the same file back: the evidence survives and the job fails with the receipt.

    The gate is the last step, after `upload-artifact`: a receipt that records an in-scope proof as `failure` or
    `cancelled` fails the job, and the artifact that records why is already published.
    """
    steps = jobs["receipt"]["steps"]
    upload = next(
        index
        for index, step in enumerate(steps)
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    )
    last = steps[-1]
    run = str(last.get("run", ""))
    assert "tools/scripts/proof-receipt.mjs --require-pass proof-receipt.json" in run, last
    assert "actions/upload-artifact" not in str(last.get("uses", "")), "the gate reads a file, it uploads nothing"
    assert upload == len(steps) - 2, "the gate is the step straight after the upload, and the job's last"


def test_no_proof_job_runs_for_a_pull_request_or_a_push(jobs):
    """The expensive proofs stay on the queue and the nightly run: widening `replay` must not widen these."""
    for name in ("changes", "clean-proof", "compat", "docker", "verdict-reader"):
        condition = str(jobs[name]["if"])
        assert "github.event_name != 'pull_request'" in condition, f"{name} must not run per pull request"
        assert "github.event_name != 'push'" in condition, f"{name} must not run per push"


# ----------------------------------------------------------------------------- ci-review.yml (feature 022, FR-015; research R3)

REVIEW_WORKFLOW = WORKFLOW.with_name("ci-review.yml")
PINNED = re.compile(r"^\s*-?\s*uses:\s*[^\s@#]+@[0-9a-f]{40}\s+#\s*v\S+", re.M)


@pytest.fixture(scope="module")
def review() -> dict:
    return yaml.safe_load(REVIEW_WORKFLOW.read_text())


def review_steps(review: dict) -> list[dict]:
    assert list(review["jobs"]) == ["review"], "one job: the review"
    return review["jobs"]["review"]["steps"]


def test_the_review_runs_daily_and_on_demand_and_on_nothing_else(review):
    on = review[True] if True in review else review["on"]  # PyYAML reads the bare key `on` as a boolean
    assert on["schedule"] == [{"cron": "47 5 * * *"}]
    assert "workflow_dispatch" in on
    assert not ({"pull_request", "push", "merge_group"} & set(on)), "a report is never produced per push or per PR"
    assert review["concurrency"] == {"group": "ci-review", "cancel-in-progress": False}
    assert review["jobs"]["review"]["timeout-minutes"] <= 20


def test_the_review_token_reads_runs_writes_a_branch_and_files_issues_and_nothing_more(review):
    assert review["permissions"] == {"actions": "read", "contents": "write", "issues": "write", "pull-requests": "read"}, \
        "T017: without pull-requests: read the job token cannot read a PR's timeline, and the first real report had no landings"
    assert "permissions" not in review["jobs"]["review"], "no job-level widening"


def test_every_action_in_the_review_workflow_is_pinned_by_sha_with_its_version_beside_it():
    text = REVIEW_WORKFLOW.read_text()
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.M)
    assert uses and all(re.fullmatch(r"[^@]+@[0-9a-f]{40}", u) for u in uses), uses
    assert len(PINNED.findall(text)) == len(uses), "each pin carries its version as a comment"
    assert "actions/create-github-app-token@fee1f7d63c2ff003460e3d139729b119787bc349" in text, "the same pin ci.yml uses"


def test_the_review_step_runs_the_verb_with_write_and_issues_and_treats_an_empty_window_as_no_report(review):
    step = next(s for s in review_steps(review) if s.get("id") == "review")
    run = str(step["run"])
    assert "dkify --json ci review --since 24h --write --issues" in run
    assert step["env"] == {"GH_TOKEN": "${{ github.token }}"}, "runs, logs, artifacts and issues go through the job's token"
    assert '-eq 3' in run and "exit 0" in run, "exit 3 (nothing in the window) is a quiet day, not a failure"
    assert "exit \"${status}\"" in run, "any other non-zero exit fails the run"


def test_the_report_lands_on_a_dated_branch_and_never_on_main(review):
    step = next(s for s in review_steps(review) if s.get("id") == "branch")
    run = str(step["run"])
    assert 'branch="ci-review/${DATE}"' in run and 'git push --force origin "HEAD:refs/heads/${branch}"' in run
    assert "refs/heads/main" not in run and not re.search(r"git push[^\n]*\bmain\b", run), "nothing is pushed to main"
    assert "git add common/ci-reviews common/plan/hub-target-plan.md" in run, "only the report and the plan block"
    assert step["if"] == "steps.review.outputs.report != ''"


def test_the_pull_request_is_opened_with_the_app_token_or_not_at_all(review):
    steps = review_steps(review)
    mint = steps[0]
    assert mint["id"] == "app" and "if" not in mint, "minted first, always: the checkout and the opener read its output"
    assert mint["continue-on-error"] is True and mint["with"]["permission-contents"] == "write" and mint["with"]["permission-pull-requests"] == "write"
    assert "DKIFY_UPDATER_APP_ID" in mint["with"]["app-id"] and "DKIFY_UPDATER_PRIVATE_KEY" in mint["with"]["private-key"]
    assert set(mint["with"]) == {"app-id", "private-key", "permission-contents", "permission-pull-requests"}, \
        "no owner/repositories: on a schedule event the payload has no repository, and a token for every installed repo is too wide"
    opener = next(s for s in steps if str(s.get("name", "")).startswith("Open the pull request"))
    run = str(opener["run"])
    assert opener["env"]["GH_TOKEN"] == "${{ steps.app.outputs.token }}"
    assert 'if [ -z "${GH_TOKEN}" ]' in run and "exit 1" in run, "no App token: refuse, never a PR the queue cannot prove"
    assert 'gh pr create --base main --head "${BRANCH}"' in run and 'gh pr merge "${number}" --merge --auto' in run
    assert "--admin" not in run and "--squash" not in run and "--rebase" not in run, "the queue's own method, no bypass"
    assert opener["if"] == "steps.branch.outputs.pushed == 'true'"


def test_the_dated_branch_is_pushed_with_the_app_token_when_there_is_one(review):
    """T014 (judge on T004): a push by the job token starts no `ci` run, so a same-day rerun would leave the open PR
    unproven; the checkout carries the App token when minted, the job's otherwise."""
    checkout = review_steps(review)[1]
    assert str(checkout["uses"]).startswith("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1")
    assert checkout["with"]["token"] == "${{ steps.app.outputs.token || github.token }}"
    assert checkout["with"]["persist-credentials"] is True


def test_the_branch_date_comes_from_the_report_and_unfiled_issues_fail_the_run_last(review):
    """T014 (judge on T004): one date (the review's), and `issues.not_filed` is read, after the report has landed."""
    steps = review_steps(review)
    step = next(s for s in steps if s.get("id") == "review")
    run = str(step["run"])
    assert 'print("date=" + result["date"])' in run and "date -u" not in run
    assert 'not_filed' in run and 'print("report=" + result["written"]["report"])' in run
    last = steps[-1]
    assert str(last["name"]).startswith("Fail the run when a recommendation could not be filed")
    assert last["if"] == "always() && steps.review.outputs.not_filed != '' && steps.review.outputs.not_filed != '0'"
    assert "exit 1" in str(last["run"]) and "::error::" in str(last["run"])
    text = REVIEW_WORKFLOW.read_text()
    assert "FR-015" in text and "research R3" in text, "the contents: write deviation is named"


def test_the_review_workflow_installs_dkify_from_this_tree_with_the_pinned_uv(review):
    steps = review_steps(review)
    uv = next(s for s in steps if str(s.get("uses", "")).startswith("astral-sh/setup-uv@"))
    assert uv["with"]["version"] == "0.12.23" and uv["with"]["python-version"] == "3.12"
    install = next(s for s in steps if "uv tool install ./packages/py/dkify" in str(s.get("run", "")))
    assert "dkify --version" in install["run"]
    assert str(steps[1]["uses"]).startswith("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1")


def probe_picks(tmp_path: Path, script: str, shards: str, runners: list[dict] | None, token: str = "t") -> str:
    """Run the probe's own script with `gh` stubbed to print `runners` (None: the API refuses)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    body = "exit 1" if runners is None else f"cat <<'JSON'\n{json.dumps({'runners': runners})}\nJSON"
    (bin_dir / "gh").write_text(f"#!/bin/bash\n{body}\n")
    (bin_dir / "gh").chmod(0o755)
    out = tmp_path / "out"
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "GH_TOKEN": token, "ORG": "o", "SHARDS": shards,
           "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    subprocess.run(["bash", "-c", script], env=env, check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.read_text().splitlines())["label"]


def test_the_pool_is_chosen_only_when_every_shard_can_start_on_it(jobs, tmp_path):
    """Waiting for a pool slot cost 6-8 minutes; a hosted runner starts at once, so a busy pool overflows to hosted."""
    step = next(s for s in jobs["runner"]["steps"] if s.get("id") == "pick")
    shards = str(len(jobs["replay-py"]["strategy"]["matrix"]["shard"]))
    assert step["env"]["SHARDS"] == shards, "the probe must count the shards the matrix runs"
    script = step["run"]

    def runner(busy: bool, status: str = "online", label: str = "trinity") -> dict:
        return {"status": status, "busy": busy, "labels": [{"name": "self-hosted"}, {"name": label}]}

    pool, hosted = '["self-hosted","trinity"]', '["ubuntu-latest"]'
    idle = [runner(False) for _ in range(int(shards))]
    assert probe_picks(tmp_path / "a", script, shards, idle) == pool
    assert probe_picks(tmp_path / "b", script, shards, [*idle[:-1], runner(True)]) == hosted, "one shard would queue"
    assert probe_picks(tmp_path / "c", script, shards, [*idle[:-1], runner(False, "offline")]) == hosted
    assert probe_picks(tmp_path / "d", script, shards, [*idle[:-1], runner(False, label="other")]) == hosted
    assert probe_picks(tmp_path / "e", script, shards, None) == hosted, "an API refusal falls back to hosted"
    assert probe_picks(tmp_path / "f", script, shards, idle, token="") == hosted
