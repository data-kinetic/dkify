"""`dkify ci queue` and `dkify ci review`: CI and CD numbers from the runs the hub already produces (feature 022).

Every metric is computed from four things `gh` returns and nothing else: the `merge_group` runs of `ci.yml`, the
`proof-receipt-<head>` artifact each queue run uploads, the PRs' issue timelines (`added_to_merge_queue` → `merged`),
and the run's head branch (`gh-readonly-queue/main/pr-<n>-<base_sha>`), which names the PR and the base the group was
built on. Each row says which run ids it used and how it was computed; an absent input is `unmeasured`, never a number
(D-20261104-ci-metrics-from-existing-producers). Nothing here writes, and nothing applies a change anywhere.

`ci review --since <w> [--write] [--issues] [--now <iso>]` (FR-003, FR-007 to FR-009, FR-013) adds the replay runs (job
timings and the Turbo cache line of their logs) and the `publish.yml` runs (a refused run's `verify` job log names the
reason), renders the day's metrics table, the deltas against the previous report, the ladder section and at most five
rule-based recommendations, and with `--write` puts them in `<reports>/YYYY-MM-DD.md` and the capacity block of the plan
between `dk:generated` markers; `--issues` files each recommendation as one `ci-eval` issue keyed by a body marker. The
table is computed, never model output, so two runs on the same inputs render the same bytes (FR-008).
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dkify import emit, paths

RUN_FIELDS = "databaseId,headSha,headBranch,status,conclusion,event,name,createdAt,updatedAt,url"
WINDOW = re.compile(r"^(\d+)([hd])$")
QUEUE_BRANCH = re.compile(r"/pr-(\d+)-([0-9a-f]{7,40})$")
RECEIPT = "proof-receipt-"
QUEUE_METRICS = ("queue_wait_p50", "queue_wait_p95", "group_size_mean", "group_size_max", "rebuilds_per_red_entry",
                 "landings_per_hour", "proof_p50", "proof_p95")


class CiReviewError(Exception):
    """A refusal with its exit code: 2 a precondition (`--since`, `gh`, `origin`), 3 nothing in the window."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


# ----------------------------------------------------------------------------- time


def parse_since(text: str) -> timedelta:
    """`24h`, `7d`: the window's length."""
    m = WINDOW.match(str(text or "").strip())
    if not m or int(m.group(1)) == 0:
        raise CiReviewError(f"--since {text!r}: write a count of hours or days, like `24h` or `7d`", code=2)
    count, unit = int(m.group(1)), m.group(2)
    return timedelta(hours=count) if unit == "h" else timedelta(days=count)


def parse_now(text: str | None) -> datetime:
    """`--now` (ISO-8601, UTC when naive) for a reproducible window; the clock otherwise."""
    if not text:
        return datetime.now(timezone.utc).replace(microsecond=0)
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        raise CiReviewError(f"--now {text!r}: not an ISO-8601 time", code=2) from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def when(text: object) -> datetime | None:
    """A timestamp as gh prints it (`2026-11-03T10:00:00Z`), or None."""
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return round((end - start).total_seconds())


def percentile(values: list[int], share: float) -> int:
    """Nearest rank: the value at ceil(share · n), so a reported number is always one that was measured."""
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1))]


# ----------------------------------------------------------------------------- gh


def repository(project: Path) -> str:
    """`owner/repo` behind `origin`; refuses before any read when `gh` or a GitHub origin is missing (exit 2)."""
    if not shutil.which("gh"):
        raise CiReviewError("`gh` is not on PATH: the queue's runs, receipts and timelines are read through it", code=2)
    url = (paths.git(project, "remote", "get-url", "origin") or "").strip()
    if not url:
        raise CiReviewError("no `origin` remote: set it to the GitHub repository whose queue this reads", code=2)
    from dkify import gitsrc

    ident = gitsrc.identity(url)
    if not ident.startswith("github.com/"):
        raise CiReviewError(f"`origin` ({url}) is not a GitHub repository; the queue lives on GitHub", code=2)
    return ident[len("github.com/"):]


def gh_json(*args: str, repo: str | None = None) -> object:
    from dkify import watch

    try:
        return watch.gh(*args, repo=repo)
    except watch.GhError as exc:
        raise CiReviewError(f"gh: {exc}", code=2) from None


def gh_bytes(*args: str) -> bytes | None:
    """The raw body of a gh call (an artifact zip); None when gh refuses."""
    try:
        done = subprocess.run(["gh", *args], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


# ----------------------------------------------------------------------------- sources (research R1)


LIMIT = 200


def listed_runs(repo: str, start: datetime, end: datetime, *selectors: str, notes: list[str] | None = None) -> list[dict]:
    """`gh run list <selectors> --created >=<start date>` narrowed to the runs created inside [start, end), oldest id
    first. A listing that comes back at the limit is named in `notes`: older in-window runs may be missing."""
    listed = gh_json("run", "list", *selectors, "--created", f">={start.date().isoformat()}", "--json", RUN_FIELDS,
                     "--limit", str(LIMIT), repo=repo)
    items = listed if isinstance(listed, list) else []
    if len(items) >= LIMIT and notes is not None:
        notes.append(f"`gh run list {' '.join(selectors)}` returned the limit of {LIMIT} runs: older runs inside the window may be missing")
    runs = []
    for item in items:
        if not isinstance(item, dict) or item.get("databaseId") is None:
            continue
        created = when(item.get("createdAt"))
        if created is None or not (start <= created < end):
            continue
        runs.append({"id": int(item["databaseId"]), "head": str(item.get("headSha") or ""), "event": str(item.get("event") or ""),
                     "branch": str(item.get("headBranch") or ""), "created": created, "updated": when(item.get("updatedAt")),
                     "status": str(item.get("status") or ""), "conclusion": str(item.get("conclusion") or "")})
    return sorted(runs, key=lambda r: r["id"])


def queue_runs(repo: str, start: datetime, end: datetime, notes: list[str] | None = None) -> list[dict]:
    """The `merge_group` runs of `ci.yml` in the window, with the PR and base their head branch names."""
    runs = []
    for run in listed_runs(repo, start, end, "--workflow", "ci.yml", "--event", "merge_group", notes=notes):
        m = QUEUE_BRANCH.search(run["branch"])
        runs.append(dict(run, pr=int(m.group(1)) if m else None, base=m.group(2) if m else None))
    return runs


def receipt(repo: str, run: dict) -> dict | None:
    """The run's `proof-receipt-<head>` document, read from the artifact zip; None when the run uploaded none."""
    import io
    import json
    import zipfile
    import zlib

    if run["status"] != "completed" or not run["head"]:
        return None
    listing = gh_json("api", f"repos/{repo}/actions/runs/{run['id']}/artifacts")
    artifacts = listing.get("artifacts") if isinstance(listing, dict) else None
    if not isinstance(artifacts, list) or listing.get("total_count") != len(artifacts):
        return None
    matches = [a for a in artifacts if isinstance(a, dict) and a.get("name") == RECEIPT + run["head"]
               and a.get("expired") is False]
    if len(matches) != 1 or type(matches[0].get("id")) is not int:
        return None
    chosen = matches[0]
    body = gh_bytes("api", f"repos/{repo}/actions/artifacts/{chosen['id']}/zip")
    if not body:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as bundle:
            if bundle.namelist() != ["proof-receipt.json"]:
                return None
            info = bundle.getinfo("proof-receipt.json")
            if info.file_size > 1024 * 1024 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                return None
            document = json.loads(bundle.read(info).decode("utf-8"))
    except (zipfile.BadZipFile, zlib.error, ValueError, RuntimeError, EOFError, RecursionError):
        return None
    if not isinstance(document, dict) or type(document.get("run_id")) is not int:
        return None
    owner_repo = document.get("repository")
    if not isinstance(owner_repo, str) or not owner_repo.isascii() or owner_repo.lower() != repo.lower():
        return None
    identity = (document["run_id"], document.get("event"), document.get("head_sha"))
    if identity != (run["id"], "merge_group", run["head"]):
        return None
    return document


def proof_attention(runs: list[dict], receipts: dict, merged: set[int]) -> list[dict]:
    """Operational signals only. The publisher independently validates eligibility and the full receipt."""
    attention = []
    for run in runs:
        doc = receipts[run["id"]]
        failed = []
        if run["status"] != "completed":
            state = "pending"
        elif doc is None:
            state = "missing_receipt"
        else:
            jobs = doc.get("jobs")
            expected = {"clean-proof", "compat", "docker"}
            if not isinstance(jobs, list) or len(jobs) != len(expected) or not all(
                isinstance(j, dict) and isinstance(j.get("job"), str) for j in jobs
            ) or {j["job"] for j in jobs} != expected:
                state = "invalid_jobs"
            else:
                failed = sorted(j["job"] for j in jobs if not (
                    (j.get("selected") is True and j.get("result") == "success" and j.get("reason") is None) or
                    (j.get("selected") is False and j.get("result") == "skipped" and
                     isinstance(j.get("reason"), str) and j["reason"].strip())
                ))
                if not failed and run["conclusion"] == "success":
                    continue
                state = "unproven_jobs" if failed else "run_unsuccessful"
        attention.append({"run": run["id"], "pr": run["pr"], "pr_merged_in_window": run["pr"] in merged,
                          "state": state, "jobs": failed})
    return attention


def proof_lines(result: dict) -> list[str]:
    lines = []
    for item in result.get("proof_attention", []):
        pr = f"#{item['pr']}" if item["pr"] is not None else "unmapped PR"
        suffix = " (PR merged in window)" if item["pr_merged_in_window"] else ""
        jobs = " " + ", ".join(item["jobs"]) if item["jobs"] else ""
        lines.append(f"{pr}{suffix} · run {item['run']} · {item['state']}{jobs}")
    return lines


def queue_entry(repo: str, pr: int) -> dict:
    """What the PR's issue timeline says about its time in the queue: the last `added_to_merge_queue` before it merged,
    the removals with their reasons, and the `merged` event with its commit."""
    from dkify import watch

    try:
        events = watch.gh("api", f"repos/{repo}/issues/{pr}/timeline", "--paginate")
    except watch.GhError:
        events = None
    entry: dict = {"pr": pr, "added": None, "removed": [], "merged": None, "merge_commit": None, "readable": events is not None}
    for event in events if isinstance(events, list) else []:
        if not isinstance(event, dict):
            continue
        kind, at = str(event.get("event") or ""), when(event.get("created_at"))
        if kind == "added_to_merge_queue" and entry["merged"] is None:
            entry["added"] = at
        elif kind == "removed_from_merge_queue":
            entry["removed"].append({"at": iso(at) if at else None, "reason": event.get("reason")})
        elif kind == "merged" and entry["merged"] is None:
            entry["merged"], entry["merge_commit"] = at, event.get("commit_id")
    return entry


# ----------------------------------------------------------------------------- the queue metrics (FR-001)


def metric(name: str, value: object, unit: str, window: str, inputs: list[int], method: str) -> dict:
    return {"name": name, "value": value, "unit": unit, "window": window, "inputs": sorted(set(inputs)), "method": method}


BATCH_WINDOW_S = 600   # entries of one ALLGREEN batch get their runs within seconds; the next batch comes after the queue's wait


def groups_of(runs: list[dict]) -> list[dict]:
    """The queue's batches. ALLGREEN builds one run per entry, each entry on the previous entry's merge-group head
    (the rehearsal of 2026-11-06: ten runs, `pr-60`'s base is `pr-59`'s head), so a run joins the group whose head it
    builds on when the two were created within `BATCH_WINDOW_S` of each other; runs sharing one base are one group too.
    A later batch starts on `main`'s tip, which is the last batch's head, hence the time bound."""
    parent: dict[int, int] = {run["id"]: run["id"] for run in runs}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        parent[find(a)] = find(b)

    by_base: dict[str, list[dict]] = {}
    by_head: dict[str, dict] = {}
    for run in runs:
        if run["base"]:
            by_base.setdefault(run["base"], []).append(run)
        if run["head"]:
            by_head[run["head"]] = run
    for run in runs:
        for other in by_base.get(run["base"] or "", []):
            union(run["id"], other["id"])
        previous = by_head.get(run["base"] or "")
        if previous is not None and previous["id"] != run["id"] and run["created"] and previous["created"] \
                and abs((run["created"] - previous["created"]).total_seconds()) <= BATCH_WINDOW_S:
            union(run["id"], previous["id"])
    groups: dict[int, dict] = {}
    for run in runs:  # runs arrive sorted by id: the first member's base is the batch's base
        root = find(run["id"])
        group = groups.setdefault(root, {"base": run["base"] or f"run-{run['id']}", "runs": [], "prs": []})
        group["runs"].append(run["id"])
        if run["pr"] is not None and run["pr"] not in group["prs"]:
            group["prs"].append(run["pr"])
    return list(groups.values())


def rebuilds_of(runs: list[dict], groups: list[dict]) -> tuple[list[dict], list[dict]]:
    """Red entries (a run that concluded `failure`, one per PR) and, per red entry, the other PRs of its group that were
    built again afterwards, with the group size of that rebuild. A rebuild run is credited once, to the first red entry
    by id (two reds in one group do not count the same rebuild twice)."""
    group_of = {rid: group for group in groups for rid in group["runs"]}
    red, rebuilds, seen, credited = [], [], set(), set()
    for run in runs:
        if run["conclusion"] != "failure" or run["pr"] in seen:
            continue
        seen.add(run["pr"])
        red.append({"pr": run["pr"], "run": run["id"]})
        group = group_of[run["id"]]
        rebuilt, rebuild_runs, size = [], [], 0
        for other in group["prs"]:
            if other == run["pr"]:
                continue
            later = next((r for r in runs if r["pr"] == other and r["id"] > run["id"] and r["id"] not in group["runs"]
                          and r["id"] not in credited), None)
            if later is not None:
                credited.add(later["id"])
                rebuilt.append(other)
                rebuild_runs.append(later["id"])
                size = max(size, len(group_of[later["id"]]["runs"]))
        rebuilds.append({"red_entry": run["pr"], "rebuilt": rebuilt, "runs": rebuild_runs, "group_size": size})
    return red, rebuilds


def queue(project: Path, *, since: str = "7d", now: datetime | None = None) -> dict:
    """`dk.ci-queue.v1`: the queue metrics for the window, each with the run ids it used (FR-001)."""
    length = parse_since(since)
    end = now or parse_now(None)
    start = end - length
    repo = repository(project)
    notes: list[str] = []
    runs = queue_runs(repo, start, end, notes)
    if not runs:
        raise CiReviewError(f"no merge_group run of ci.yml in the last {since} (to {iso(end)}): nothing to measure", code=3)
    hours = length.total_seconds() / 3600
    window = {"since": since, "start": iso(start), "end": iso(end), "hours": int(hours) if hours.is_integer() else round(hours, 2)}
    ids = [run["id"] for run in runs]
    groups = groups_of(runs)
    receipts = {run["id"]: receipt(repo, run) for run in runs}
    entries = {pr: queue_entry(repo, pr) for pr in sorted({run["pr"] for run in runs if run["pr"] is not None})}

    waits, landing_runs = [], []
    merged_prs: set[int] = set()
    for pr, entry in entries.items():
        merged = entry["merged"]
        if merged is None or not (start <= merged < end):
            continue
        own = [run for run in runs if run["pr"] == pr]
        landing = next((run for run in reversed(own) if run["conclusion"] == "success"), own[-1])
        landing_runs.append(landing["id"])
        merged_prs.add(pr)
        wait = seconds(entry["added"], merged)
        if wait is not None:
            waits.append(wait)
    red, rebuilds = rebuilds_of(runs, groups)
    rebuild_runs = [rid for item in rebuilds for rid in item["runs"]]
    rebuild_inputs = [item["run"] for item in red] + rebuild_runs
    for item in rebuilds:
        for pr in item["rebuilt"]:
            rebuild_inputs += [run["id"] for run in runs if run["pr"] == pr and run["id"] < min(item["runs"], default=run["id"] + 1)]
    proofs = {run["id"]: seconds(run["created"], run["updated"]) for run in runs if receipts[run["id"]] is not None}
    proofs = {rid: value for rid, value in proofs.items() if value is not None}
    no_receipt = [run["id"] for run in runs if receipts[run["id"]] is None]

    unreadable = [pr for pr, entry in entries.items() if not entry["readable"]]
    if unreadable:  # fail closed: a wait or a landing count read from part of the queue would be a wrong number, not a smaller one
        notes.append(f"timeline(s) of PR {', '.join(f'#{pr}' for pr in unreadable)} unreadable (does the token have pull-requests: read?): "
                     "queue wait and landings are unmeasured")
        waits, landing_runs = [], []
    wait_method = "the PR's issue timeline: `added_to_merge_queue` → `merged`, for PRs merged in the window; nearest rank"
    group_method = ("a batch: queue runs created together where each entry's base is the previous entry's head (ALLGREEN builds one run "
                    "per entry), or runs sharing one base")
    rows = [
        metric("queue_wait_p50", percentile(waits, 0.5) if waits else "unmeasured", "s", since, landing_runs, wait_method),
        metric("queue_wait_p95", percentile(waits, 0.95) if waits else "unmeasured", "s", since, landing_runs, wait_method),
        metric("group_size_mean", round(len(runs) / len(groups), 2), "PRs", since, ids, group_method),
        metric("group_size_max", max(len(group["runs"]) for group in groups), "PRs", since, ids, group_method),
        metric("rebuilds_per_red_entry", round(len(rebuild_runs) / len(red), 2) if red else "unmeasured", "rebuilds", since,
               rebuild_inputs, "runs built again for the other PRs of a group after one of its runs concluded `failure`, per red entry; "
               "a rebuild run is credited once, to the first red entry by id"),
        metric("landings_per_hour", "unmeasured" if unreadable else round(len(landing_runs) / hours, 3), "PRs/h", since, landing_runs,
               "PRs with a `merged` timeline event in the window, over the window's hours"),
        metric("proof_p50", percentile(list(proofs.values()), 0.5) if proofs else "unmeasured", "s", since, list(proofs),
               "queue run createdAt → updatedAt, completed runs with a matching proof receipt, including failed runs; nearest rank"),
        metric("proof_p95", percentile(list(proofs.values()), 0.95) if proofs else "unmeasured", "s", since, list(proofs),
               "queue run createdAt → updatedAt, completed runs with a matching proof receipt, including failed runs; nearest rank"),
    ]
    return {"schema": "dk.ci-queue.v1", "repository": repo, "window": window, "runs": ids, "groups": groups,
            "heads": {str(run["id"]): run["head"] for run in runs},
            "proof_attention": proof_attention(runs, receipts, merged_prs),
            "red_entries": red, "rebuilds": rebuilds, "no_receipt": no_receipt,
            "unreadable_timelines": unreadable, "notes": notes,
            "metrics": {row["name"]: row for row in rows}}


def render_queue(result: dict) -> str:
    lines = [f"Merge queue of {result['repository']} — {result['window']['since']} to {result['window']['end']} "
             f"({len(result['runs'])} queue runs, {len(result['groups'])} groups)"]
    width = max(len(name) for name in result["metrics"])
    for name, row in result["metrics"].items():
        inputs = ", ".join(str(i) for i in row["inputs"]) or "—"
        lines.append(f"  {name.ljust(width)}  {str(row['value']).rjust(10)} {row['unit']:<8} runs {inputs}")
    lines.extend(f"  {line}" for line in proof_lines(result))
    if result["no_receipt"]:
        lines.append(f"  no receipt: {', '.join(str(i) for i in result['no_receipt'])} (counted for wait and group size, not for proof timing)")
    if result["red_entries"]:
        red = ", ".join(f"#{entry['pr']} (run {entry['run']})" for entry in result["red_entries"])
        lines.append(f"  red entries: {red}")
    for item in result["rebuilds"]:
        if item["rebuilt"]:
            lines.append(f"  rebuild after PR #{item['red_entry']} went red: PR(s) {', '.join(f'#{p}' for p in item['rebuilt'])} "
                         f"rebuilt in run(s) {', '.join(str(r) for r in item['runs'])} (group of {item['group_size']})")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- the command


# ----------------------------------------------------------------------------- review sources (research R1)

CACHE_LINE = re.compile(r"Cached:\s+(\d+) cached,\s+(\d+) total")
PACKAGE_CACHE = re.compile(r"^(?:\S+\s+)?([@\w./-]+):([\w:-]+): cache (hit|miss)", re.M)
REFUSAL_LINE = re.compile(r"(?:the landed subject is refused: |queue proof still pending[^:]*: )([a-z_]+)")
REPLAY_JOB = "replay"
REVIEW_METRICS = ("replay_p50_cold", "replay_p95_cold", "replay_p50_warm", "replay_p95_warm", "cache_hit_rate",
                  "queue_wait_p50", "queue_wait_p95", "group_size_mean", "group_size_max", "rebuilds_per_red_entry",
                  "flake_rate", "landings_per_day", "deployments_per_day", "landing_to_stage_p95", "proof_p50", "proof_p95",
                  "publish_refusals")
TABLE_ROW = re.compile(r"^\| (\w+) \| ([^|]*?) \|", re.M)
LABEL = ("ci-eval", "1D76DB", "A recommendation of the daily CI review (dkify ci review); graduated by a person's label")
FLAKE_LABEL = ("flake", "D93F0B", "A test or job whose outcome differed across runs of one commit (dkify ci review); quarantine it, never retry it")
MARKER = "<!-- dk-ci-eval:{id} -->"
MARKER_RE = re.compile(r"<!-- dk-ci-eval:([\w-]+) -->")
FLAKE_MARKER = "<!-- dk-flake:{id} -->"
FLAKE_MARKER_RE = re.compile(r"<!-- dk-flake:([\w.-]+) -->")
QUARANTINE_DAYS = 14
ISSUE_FIELDS = "number,title,body,labels,state"
DEFAULTS = {"reports": "common/ci-reviews", "plan": "common/plan/hub-target-plan.md", "replay_p50_cold_s": 600,
            "queue_wait_p50_s": 600, "group_size_mean_min": 2, "proof_p95_s": 1200, "cache_hit_rate_min_pct": 50,
            "refusals_max": 0, "landings_min": 3}


ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def gh_text(*args: str) -> str | None:
    """A gh call's body as text with terminal escapes removed (a job log carries colours)."""
    body = gh_bytes(*args)
    return ANSI.sub("", body.decode("utf-8", errors="replace")) if body is not None else None


def job_log(repo: str, job_id: object) -> str:
    """The job's log; `gh api` refuses to print escape sequences unless told they are wanted."""
    return gh_text("api", f"repos/{repo}/actions/jobs/{job_id}/logs", "--allow-escape-sequences") or ""


def jobs_of(repo: str, run_id: int) -> list[dict]:
    """Every job of every attempt of the run (`filter=all`): a re-run that turned red into green keeps the run id, and
    its first attempt is the evidence a flake needs."""
    # `-X GET`: with a field given, gh would POST, and GitHub answers 404 (the first live run, 2026-11-05)
    listing = gh_json("api", f"repos/{repo}/actions/runs/{run_id}/jobs", "-X", "GET", "-F", "filter=all")
    jobs = listing.get("jobs") if isinstance(listing, dict) else None
    return [j for j in jobs or [] if isinstance(j, dict) and j.get("id") is not None]


def attempts_of(jobs: list[dict]) -> dict[int, dict[str, str]]:
    """{run_attempt: {job name: conclusion}}; a job without `run_attempt` is attempt 1."""
    out: dict[int, dict[str, str]] = {}
    for j in jobs:
        if j.get("name"):
            out.setdefault(int(j.get("run_attempt") or 1), {})[str(j["name"])] = str(j.get("conclusion") or "")
    return out


def replay_runs(repo: str, start: datetime, end: datetime, notes: list[str] | None = None) -> list[dict]:
    """The `pull_request` and `push` runs of `ci.yml` with their replay job's seconds and the Turbo cache line of its
    log: `cached`/`total` tasks, so a run is cold (0 cached) or warm, and per-package hits when the log carries them."""
    runs = listed_runs(repo, start, end, "--workflow", "ci.yml", "--event", "pull_request", notes=notes)
    runs += listed_runs(repo, start, end, "--workflow", "ci.yml", "--event", "push", notes=notes)
    out = []
    for run in sorted(runs, key=lambda r: r["id"]):
        jobs = jobs_of(repo, run["id"])
        latest = max((int(j.get("run_attempt") or 1) for j in jobs), default=1)
        current = [j for j in jobs if int(j.get("run_attempt") or 1) == latest]
        family = [j for j in current if str(j.get("name") or "").startswith(REPLAY_JOB)]
        # The gate is the required `replay (…)` job; its legs (`replay-js`, `replay-py`, `replay-rest`) run beside it
        # and it only waits on them, so the replay's seconds run from the first job's start to the gate's end.
        job = next((j for j in family if str(j.get("name") or "").startswith(f"{REPLAY_JOB} (")), None)
        job = job or next(iter(family), None)
        row = dict(run, seconds=None, cached=None, total=None, packages={}, attempts=attempts_of(jobs))
        if job is not None:
            starts = [t for t in (when(j.get("started_at")) for j in current) if t is not None]
            row["seconds"] = seconds(min(starts) if starts else when(job.get("started_at")), when(job.get("completed_at")))
            # The Turbo line is in whichever leg ran Turbo (`replay-js` today): read the legs until one carries it. Every
            # attempt counts, newest first: "re-run failed jobs" keeps a green `replay-js` from the earlier attempt.
            legs = [j for j in jobs if str(j.get("name") or "").startswith(REPLAY_JOB)]
            for leg in sorted(legs, key=lambda j: (not str(j.get("name") or "").startswith("replay-js"),
                                                   -int(j.get("run_attempt") or 1), j is not job)):
                log = job_log(repo, leg["id"])
                if (m := CACHE_LINE.search(log)) is None:
                    continue
                row["cached"], row["total"] = int(m.group(1)), int(m.group(2))
                for package, _task, outcome in PACKAGE_CACHE.findall(log):
                    hits = row["packages"].setdefault(package, {"hit": 0, "total": 0})
                    hits["total"] += 1
                    hits["hit"] += outcome == "hit"
                break
        out.append(row)
    return out


def publish_runs(repo: str, start: datetime, end: datetime, notes: list[str] | None = None) -> list[dict]:
    """`publish.yml` runs; a failed run's `verify` job log names the refusal reason (a refused run uploads nothing)."""
    out = []
    for run in listed_runs(repo, start, end, "--workflow", "publish.yml", notes=notes):
        row = dict(run, refusal=None)
        if run["conclusion"] == "failure":
            failed = next((j for j in jobs_of(repo, run["id"]) if j.get("conclusion") == "failure"), None)
            log = job_log(repo, failed["id"]) if failed else ""
            m = REFUSAL_LINE.search(log)
            row["refusal"] = m.group(1) if m else "unstated"
        out.append(row)
    return out


# ----------------------------------------------------------------------------- flakes (FR-004)


def flakes_of(runs: list[dict], today: str) -> tuple[list[dict], list[int], int]:
    """A job whose conclusion differs across completed attempts of one commit, compared within one kind of run (a
    `pull_request` run checks out the merge ref, a `push` or `merge_group` run the commit itself), is a flake: name,
    the attempts on each side (`<run>` or `<run>#<attempt>`), the commit, and a proposed quarantine date. Also returned:
    the comparable set (every run whose commit has more than one completed attempt of its kind) and the number of
    (commit, job) pairs observed in it, the flake rate's denominator."""
    from datetime import date, timedelta

    by_key: dict[tuple[str, str], list[tuple[str, int, dict]]] = {}
    for run in runs:
        if run.get("status") != "completed" or not run.get("head"):
            continue
        kind = "pull_request" if run.get("event") == "pull_request" else "landed"
        for attempt, jobs in sorted((run.get("attempts") or {}).items()):
            if jobs:
                label = str(run["id"]) if attempt == 1 else f"{run['id']}#{attempt}"
                by_key.setdefault((run["head"], kind), []).append((label, int(run["id"]), jobs))
    until = (date.fromisoformat(today) + timedelta(days=QUARANTINE_DAYS)).isoformat()
    flakes, comparable, observed = [], [], 0
    for (head, _kind), group in sorted(by_key.items()):
        if len(group) < 2:
            continue
        comparable += [rid for _, rid, _ in group]
        for name in sorted({n for _, _, jobs in group for n in jobs}):
            seen = {label: jobs[name] for label, _, jobs in group if name in jobs and jobs[name] not in ("", "skipped", "cancelled")}
            if len(seen) < 2:
                continue
            observed += 1
            if len(set(seen.values())) > 1:
                flakes.append({"name": name, "id": re.sub(r"[^\w.-]+", "-", name).strip("-").lower()[:60], "commit": head,
                               "runs": sorted({rid for label, rid, jobs in group if label in seen}), "outcomes": dict(sorted(seen.items())),
                               "until": until, "issue": None})
    return flakes, sorted(set(comparable)), observed


# ----------------------------------------------------------------------------- the ladder (FR-010 to FR-012, FR-016; research R5)

LADDER_SCHEMA = "dk.ci-ladder.v1"
LADDER_REL = ".dk/ci/ladder.json"
BASELINE_REL = "baseline.md"
TIERS = ("shadow", "canary", "enforced")
TIER_HORIZON_DAYS = {"shadow": 7, "canary": 14, "enforced": 30}
ENFORCED_AFTER = {"landings": 500, "days": 30, "rule": "whichever is later, with a daily full run as the backstop"}
GRADUATE_LABEL = "ladder:graduate"
CLAUSE = re.compile(r"^(delta\((\w+)\)|\w+)\s*(<=|>=|==|!=|<|>)\s*(-?\d+(?:\.\d+)?)$")
LADDER_MARKER = "<!-- dk-ladder:{id} -->"
LADDER_MARKER_RE = re.compile(r"<!-- dk-ladder:([\w-]+) -->")


def empty_ladder() -> dict:
    return {"schema": LADDER_SCHEMA, "changes": []}


def load_ladder(project: Path) -> dict:
    """`.dk/ci/ladder.json`, or an empty ladder when the file is absent; another schema is a refusal (exit 2)."""
    import json

    path = project / LADDER_REL
    if not path.is_file():
        return empty_ladder()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise CiReviewError(f"{LADDER_REL}: not JSON ({exc})", code=2) from None
    if not isinstance(data, dict) or data.get("schema") != LADDER_SCHEMA or not isinstance(data.get("changes"), list):
        raise CiReviewError(f"{LADDER_REL}: not a {LADDER_SCHEMA} document", code=2)
    return data


def save_ladder(project: Path, ladder: dict) -> Path:
    import json
    import os

    path = project / LADDER_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ladder, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def evaluate_predicate(predicate: str, data: dict) -> dict:
    """`metric <op> number`, clauses joined by `and`, `delta(metric)` against the previous report, `divergence == 0`
    (017's equivalence metric, absent until it emits). Any operand that is not a number makes the day `unmeasured`;
    a clause that is not of that shape is a refusal."""
    values: dict[str, object] = {}
    verdicts = []
    for clause in [c.strip() for c in str(predicate).split(" and ")]:
        m = CLAUSE.match(clause)
        if not m:
            raise CiReviewError(f"predicate {predicate!r}: {clause!r} is not `metric <op> number` or `delta(metric) <op> number`", code=2)
        operand, delta_of, op, number = m.group(1), m.group(2), m.group(3), float(m.group(4))
        if delta_of:
            row = next((d for d in data.get("deltas", []) if d["metric"] == delta_of), None)
            value = row["delta"] if row else "unmeasured"
        else:
            row = data["metrics"].get(operand)
            value = row["value"] if row else "unmeasured"
        values[operand] = value
        if not isinstance(value, (int, float)):
            verdicts.append("unmeasured")
            continue
        ok = {"<": value < number, "<=": value <= number, ">": value > number, ">=": value >= number,
              "==": value == number, "!=": value != number}[op]
        verdicts.append("validated" if ok else "refuted")
    result = "unmeasured" if "unmeasured" in verdicts else ("refuted" if "refuted" in verdicts else "validated")
    return {"result": result, "values": values}


def tier_below(tier: str) -> str:
    return TIERS[max(0, TIERS.index(tier) - 1)] if tier in TIERS else "shadow"


def tier_above(tier: str) -> str | None:
    i = TIERS.index(tier) if tier in TIERS else 0
    return TIERS[i + 1] if i + 1 < len(TIERS) else None


def snapshot(data: dict) -> dict:
    return {name: row["value"] for name, row in data["metrics"].items()}


def evaluate_ladder(ladder: dict, data: dict, has_label: Callable[[object], bool]) -> list[dict]:
    """One review day over every change (mutates `ladder`): a true predicate is a validated day; a false one reverts a
    tier, resets the count and asks for an issue with the day's numbers; `unmeasured` counts nothing. N validated days
    make a change eligible; it graduates only when `has_label(issue)` says the person put `ladder:graduate` on its
    issue, and only then does the baseline change (FR-011). A day already recorded (`last.date` is today) is reported
    from the record and changes nothing: a rerun never counts or reverts twice. A predicate the language refuses marks
    that entry `refused` and the day goes on."""
    today = data["date"]
    results = []
    for change in ladder["changes"]:
        before = change.get("tier", "shadow")
        last = change.get("last") or {}
        res = {"id": change["id"], "title": change.get("title", ""), "tier_before": before, "tier": before, "result": None,
               "values": {}, "predicate": change.get("predicate", ""), "validated_days": change.get("validated_days", 0),
               "horizon_days": change.get("horizon_days", TIER_HORIZON_DAYS.get(before, 7)), "eligible": False, "graduated": False,
               "issue": None, "issue_number": change.get("issue"), "repeated": False, "refused": None}
        if last.get("date") == today:
            res.update({"result": last.get("result", "unmeasured"), "repeated": True,
                        "eligible": tier_above(before) is not None and int(change.get("validated_days", 0)) >= int(res["horizon_days"])})
            results.append(res)
            continue
        try:
            verdict = evaluate_predicate(change.get("predicate", ""), data)
        except CiReviewError as exc:
            res.update({"result": "refused", "refused": str(exc)})
            change["last"] = {"result": "refused", "date": today}
            results.append(res)
            continue
        res.update({"result": verdict["result"], "values": verdict["values"]})
        change["last"] = {"result": verdict["result"], "date": today}
        if verdict["result"] == "validated":
            change["validated_days"] = int(change.get("validated_days", 0)) + 1
            res["validated_days"] = change["validated_days"]
            above = tier_above(before)
            if above and change["validated_days"] >= int(res["horizon_days"]):
                res["eligible"] = True
                if change.get("issue") is not None and has_label(change["issue"]):
                    change.update({"tier": above, "entered": today, "horizon_days": TIER_HORIZON_DAYS[above], "validated_days": 0,
                                   "baseline": snapshot(data)})
                    change.setdefault("history", []).append({"date": today, "event": "graduated", "from": before, "to": above})
                    res.update({"tier": above, "graduated": True, "validated_days": 0})
        elif verdict["result"] == "refuted":
            below = tier_below(before)
            change.update({"tier": below, "validated_days": 0, "horizon_days": TIER_HORIZON_DAYS[below]})
            change.setdefault("history", []).append({"date": today, "event": "reverted", "from": before, "to": below, "values": verdict["values"]})
            res["tier"] = below
            res["issue"] = ladder_issue(change, res, data)  # the refutation goes to the change's own issue, with the day's numbers
        results.append(res)
    return results


def ladder_issue(change: dict, res: dict, data: dict) -> dict:
    """The change's one issue (`<!-- dk-ladder:<id> -->`): where the person puts `ladder:graduate`, and where a refuted
    day's numbers go. Its body moves only when the tier, the eligibility or a refutation does, so a quiet day edits
    nothing."""
    shown = "; ".join(f"{k} = {v}" for k, v in res["values"].items()) or "—"
    lines = [f"**Ladder change `{change['id']}`** — {change.get('title', '')}", "",
             f"- Tier: {change.get('tier')} (entered {change.get('entered')}, horizon {change.get('horizon_days')} days)",
             f"- Predicate: `{change.get('predicate', '')}`", f"- Canary scope: {change.get('canary_scope', '—')}", ""]
    if res["result"] == "refuted":
        lines += [f"**Refuted on {data['date']}** ({res['tier_before']} → {res['tier']}): {shown}. The validated-day count is 0; the baseline is unchanged"
                  + (". An enforced change that refutes reverts to canary; nothing re-enforces it without the ladder." if res["tier_before"] == "enforced" else "."), ""]
    elif res["eligible"] and not res["graduated"]:
        lines += [f"**Eligible for {tier_above(change.get('tier', 'shadow'))}**: {change.get('validated_days')} validated days of {change.get('horizon_days')}. "
                  f"Add the label `{GRADUATE_LABEL}` to graduate it; the next review day moves it and takes the baseline.", ""]
    elif res["graduated"]:
        lines += [f"**Graduated on {data['date']}** ({res['tier_before']} → {res['tier']}); the baseline is the day's metrics.", ""]
    lines += [f"Graduation needs a person's `{GRADUATE_LABEL}` label; a refuted day reverts the tier automatically "
              "(D-20261104-ladder-predicates-and-labels). The enforced tier's 500-landings rule is not counted by this build: a person reads the "
              "landings off the daily reports."]
    phase = "pre-launch" if res["result"] == "refuted" else None
    return {"id": change["id"], "change": change, "phase": phase, "title": f"Ladder: {change['id']} — {change.get('title', '')}"[:120],
            "body": "\n".join(lines)}


def gh_has_label(issue: object) -> bool:
    """Whether the issue carries `ladder:graduate`; a read that fails is `False` (nothing graduates on a guess)."""
    try:
        view = gh_json("issue", "view", str(issue), "--json", "labels")
    except CiReviewError:
        return False
    labels = view.get("labels") if isinstance(view, dict) else None
    return any(isinstance(lb, dict) and lb.get("name") == GRADUATE_LABEL for lb in labels or [])


def render_baseline(ladder: dict, date: str = "") -> str:
    """Only the baselines: the file changes when a change graduates and not otherwise (FR-011). The day's state is in
    the report and in `dkify ci ladder`."""
    lines = ["# Baseline", "",
             f"Rendered by `dkify ci review --write` from `{LADDER_REL}` (`{LADDER_SCHEMA}`). A change's baseline is the metrics snapshot it "
             "graduated from; this file changes only on graduation (FR-011). The enforced tier's 500-landings rule is not counted by this build. "
             "Edit the ladder through `dkify ci ladder`, not here.", "",
             "| Change | Baseline taken | Baseline |", "|---|---|---|"]
    for change in ladder["changes"]:
        base = change.get("baseline")
        shown = ", ".join(f"{k} {v}" for k, v in sorted(base.items())) if isinstance(base, dict) and base else "none yet"
        taken = next((h.get("date") for h in reversed(change.get("history", [])) if h.get("event") == "graduated"), "—") if base else "—"
        lines.append(f"| {change['id']} | {taken} | {shown} |")
    if not ladder["changes"]:
        lines.append("| — | — | the ladder is empty |")
    return "\n".join(lines) + "\n"


def ladder_issue_body(item: dict, data: dict) -> str:
    return LADDER_MARKER.format(id=item["id"]) + "\n" + item["body"] + "\n"


# ----------------------------------------------------------------------------- the review (FR-003, FR-007, FR-008)


def settings(project: Path) -> dict:
    from dkify import config

    cfg, _ = config.load(project)
    found = config.get(cfg, "ci-review", {}) or {}
    return {key: found.get(key, value) if isinstance(found, dict) else value for key, value in DEFAULTS.items()}


def previous_report(reports: Path, today: str) -> Path | None:
    """The latest dated report before `today` in the reports folder, or None (first run, or a gap)."""
    dated = sorted(p for p in reports.glob("????-??-??.md") if p.is_file() and p.stem < today)
    return dated[-1] if dated else None


def previous_values(path: Path | None) -> dict[str, object]:
    """{metric: value} from a report's Metrics table; numbers as numbers, anything else as the text it shows."""
    if path is None:
        return {}
    text = path.read_text(encoding="utf-8")
    body = text.split("## Metrics", 1)[1] if "## Metrics" in text else ""
    body = re.split(r"\n##+ ", body, maxsplit=1)[0]  # the next heading of any depth: the per-package table is not a metric
    values: dict[str, object] = {}
    for name, shown in TABLE_ROW.findall(body):
        if name in ("Metric",):
            continue
        shown = shown.strip()
        try:
            values[name] = float(shown) if "." in shown else int(shown)
        except ValueError:
            values[name] = shown
    return values


def review(project: Path, *, since: str = "24h", now: datetime | None = None) -> dict:
    """`dk.ci-review.v1`: the day's metrics with their inputs, the deltas, the ladder section and the recommendations.
    Reads only; `write_report` and `file_issues` act on it."""
    length = parse_since(since)
    end = now or parse_now(None)
    start = end - length
    repo = repository(project)
    conf = settings(project)
    hours = length.total_seconds() / 3600
    window = {"since": since, "start": iso(start), "end": iso(end), "hours": int(hours) if hours.is_integer() else round(hours, 2)}
    notes: list[str] = []
    replays = replay_runs(repo, start, end, notes)
    publishes = publish_runs(repo, start, end, notes)
    try:
        queued = queue(project, since=since, now=end)
    except CiReviewError as exc:
        if exc.code != 3:
            raise
        queued = None
    if queued is not None:
        notes += queued.get("notes", [])
    if not replays and not publishes and queued is None:
        raise CiReviewError(f"nothing to review: no ci.yml or publish.yml run in the last {since} (to {iso(end)})", code=3)
    queue_jobs = []
    heads = (queued or {}).get("heads", {})
    for rid in (queued or {}).get("runs", []):
        try:
            jobs = jobs_of(repo, rid)
        except CiReviewError as exc:  # the run stays in every queue metric; it just cannot be compared job by job
            notes.append(f"jobs of queue run {rid} unreadable ({exc}): not compared for flakes")
            continue
        queue_jobs.append({"id": rid, "status": "completed", "event": "merge_group", "head": heads.get(str(rid)), "attempts": attempts_of(jobs)})
    flakes, comparable, observed = flakes_of(replays + queue_jobs, iso(end)[:10])

    def pick(name: str) -> dict:
        if queued is None:
            return metric(name, "unmeasured", "s", since, [], "no merge_group run in the window")
        return dict(queued["metrics"][name])

    timed = [r for r in replays if r["seconds"] is not None and r["status"] == "completed"]
    cold = [r for r in timed if r["cached"] == 0]
    warm = [r for r in timed if r["cached"] is not None and r["cached"] > 0]
    cache_runs = [r for r in replays if r["total"]]
    cached, total = sum(r["cached"] for r in cache_runs), sum(r["total"] for r in cache_runs)
    packages: dict[str, dict] = {}
    for r in replays:
        for package, counts in r["packages"].items():
            agg = packages.setdefault(package, {"hit": 0, "total": 0})
            agg["hit"] += counts["hit"]
            agg["total"] += counts["total"]
    by_package = {p: round(c["hit"] / c["total"], 3) for p, c in sorted(packages.items()) if c["total"]}
    refused = [r for r in publishes if r["refusal"]]
    by_reason: dict[str, list[int]] = {}
    for r in refused:
        by_reason.setdefault(r["refusal"], []).append(r["id"])
    landings = queued["metrics"]["landings_per_hour"]["inputs"] if queued else []
    replay_method = "the run's first job started_at → the replay gate's completed_at on pull_request and push runs; cold = the log's `Cached: 0 cached`; nearest rank"
    rows = [
        metric("replay_p50_cold", percentile([r["seconds"] for r in cold], 0.5) if cold else "unmeasured", "s", since, [r["id"] for r in cold], replay_method),
        metric("replay_p95_cold", percentile([r["seconds"] for r in cold], 0.95) if cold else "unmeasured", "s", since, [r["id"] for r in cold], replay_method),
        metric("replay_p50_warm", percentile([r["seconds"] for r in warm], 0.5) if warm else "unmeasured", "s", since, [r["id"] for r in warm], replay_method),
        metric("replay_p95_warm", percentile([r["seconds"] for r in warm], 0.95) if warm else "unmeasured", "s", since, [r["id"] for r in warm], replay_method),
        metric("cache_hit_rate", round(cached / total, 3) if total else "unmeasured", "ratio", since, [r["id"] for r in cache_runs],
               "cached / total Turbo tasks from the replay log's `Cached:` line, summed over the runs"),
        pick("queue_wait_p50"), pick("queue_wait_p95"), pick("group_size_mean"), pick("group_size_max"), pick("rebuilds_per_red_entry"),
        metric("flake_rate", round(len(flakes) / observed, 3) if observed else "unmeasured",
               "ratio", since, comparable, "jobs whose conclusion differs across completed runs of one commit, over the commits that ran more than once; "
               "a flake is an issue to quarantine, never a retry"),
        metric("landings_per_day", round(len(landings) / (hours / 24), 2) if queued and not queued["unreadable_timelines"] else "unmeasured",
               "PRs", since, landings, "PRs with a `merged` timeline event in the window, over the window's days"),
        metric("deployments_per_day", "no updater", "pins", since, [], "007-alchemy's updater and the `dk` tenant row do not exist yet (T012)"),
        metric("landing_to_stage_p95", "no updater", "s", since, [], "007-alchemy's updater and the `dk` tenant row do not exist yet (T012)"),
        pick("proof_p50"), pick("proof_p95"),
        metric("publish_refusals", len(refused), "runs", since, [r["id"] for r in publishes],
               "publish.yml runs whose `verify` job failed; the reason is the job log's refusal line"),
    ]
    metrics = {row["name"]: row for row in rows}
    reports = project / conf["reports"]
    today = iso(end)[:10]
    previous = previous_report(reports, today)
    before = previous_values(previous)
    deltas = []
    for name, row in metrics.items():
        was = before.get(name, "n/a") if before else "n/a"
        now_value = row["value"]
        delta = round(now_value - was, 3) if isinstance(was, (int, float)) and isinstance(now_value, (int, float)) else "n/a"
        deltas.append({"metric": name, "previous": was, "now": now_value, "delta": delta})
    sha = (paths.git(project, "rev-parse", "HEAD") or "").strip()
    data = {"schema": "dk.ci-review.v1", "repository": repo, "date": today, "sha": sha, "window": window,
            "previous": str(previous.relative_to(project)) if previous else None, "metrics": metrics,
            "refusals_by_reason": {reason: sorted(ids) for reason, ids in sorted(by_reason.items())},
            "cache_by_package": by_package, "replay_unclassified": [r["id"] for r in timed if r["cached"] is None],
            "deltas": deltas, "ladder": [], "queue": queued, "settings": conf, "notes": notes, "flakes": flakes,
            "unreadable_timelines": (queued or {}).get("unreadable_timelines", [])}
    data["recommendations"] = recommend(data)
    ladder = load_ladder(project)
    if ladder["changes"]:
        results = evaluate_ladder(ladder, data, gh_has_label)
        data["ladder"] = results
        by_id = {c["id"]: c for c in ladder["changes"]}
        data["ladder_issues"] = [ladder_issue(by_id[r["id"]], r, data) for r in results]
        data["_ladder"] = ladder
    return data


# ----------------------------------------------------------------------------- recommendations (FR-009; research R5 tiers)

PRINCIPLES = {"verify": "Verify before done", "closed": "Fail closed", "small": "Small, reviewable changes",
              "clean": "Leave the tree clean", "say": "Say what you could not do"}


def recommend(data: dict) -> list[dict]:
    """At most five rule-based recommendations from the thresholds in `[ci-review]` (the top-level `ci` key is a boolean, so the table cannot nest under it); none when the window holds fewer
    landings than `landings_min`. Each names the principle it keeps and the one it could strain, its predicate, horizon,
    tier and phase; prose, if a model ever writes any, never touches the numbers (FR-008, FR-009)."""
    conf, m = data["settings"], data["metrics"]
    landings = len(m["landings_per_day"]["inputs"])
    if landings < int(conf["landings_min"]):
        return []

    def value(name: str) -> object:
        return m[name]["value"]

    out: list[dict] = []

    def add(rid: str, title: str, keeps: str, strains: str, predicate: str, horizon: int, why: str) -> None:
        out.append({"id": rid, "title": title, "keeps": PRINCIPLES[keeps], "strains": PRINCIPLES[strains], "predicate": predicate,
                    "horizon_days": horizon, "tier": "shadow", "phase": "pre-launch", "why": why, "issue": None})

    gs = value("group_size_mean")
    if isinstance(gs, (int, float)) and gs < float(conf["group_size_mean_min"]):
        add("queue-batching", "Raise the merge queue's group size so one proof lands many PRs (research R6 settings)",
            "closed", "small", f"group_size_mean >= {conf['group_size_mean_min']} and rebuilds_per_red_entry <= 1", 7,
            f"group_size_mean is {gs} over {landings} landings: every PR pays its own proof")
    cold = value("replay_p50_cold")
    if isinstance(cold, (int, float)) and cold > float(conf["replay_p50_cold_s"]):
        add("replay-reuse", "Reuse the replay's cached task results (intent 017 W1: remote cache, deterministic inputs)",
            "verify", "closed", "replay_p50_warm < replay_p50_cold and divergence == 0", 7,
            f"replay_p50_cold is {cold} s, above {conf['replay_p50_cold_s']} s")
    rate = value("cache_hit_rate")
    floor = int(conf["cache_hit_rate_min_pct"]) / 100
    if isinstance(rate, (int, float)) and rate < floor:
        add("cache-inputs", "Declare each task's inputs in turbo.json so the cache can hit", "verify", "closed",
            f"cache_hit_rate >= {floor}", 7, f"cache_hit_rate is {rate}, below {floor}")
    wait = value("queue_wait_p50")
    if isinstance(wait, (int, float)) and wait > float(conf["queue_wait_p50_s"]):
        add("queue-wait", "Shorten the queue's proof (split the clean-clone lane; selection in shadow first)", "closed", "small",
            f"queue_wait_p50 <= {conf['queue_wait_p50_s']}", 14, f"queue_wait_p50 is {wait} s, above {conf['queue_wait_p50_s']} s")
    tail = value("proof_p95")
    if isinstance(tail, (int, float)) and tail > float(conf["proof_p95_s"]):
        add("proof-tail", "Find the proof lane behind the p95 and give it its own budget", "closed", "small",
            f"proof_p95 <= {conf['proof_p95_s']}", 14, f"proof_p95 is {tail} s, above {conf['proof_p95_s']} s")
    refusals = value("publish_refusals")
    if isinstance(refusals, int) and refusals > int(conf["refusals_max"]):
        reasons = ", ".join(f"{k} ({len(v)})" for k, v in data["refusals_by_reason"].items()) or "unstated"
        add("publish-refusals", f"Investigate the publish refusals: {reasons}", "closed", "clean", "publish_refusals == 0", 7,
            f"{refusals} refused publish run(s) in the window")
    return out[:5]


# ----------------------------------------------------------------------------- rendering (the table is bytes-stable)


def shown(value: object) -> str:
    return str(value)


def metrics_table(data: dict) -> str:
    lines = ["| Metric | Value | Unit | Window | Inputs | Method |", "|---|---|---|---|---|---|"]
    for row in data["metrics"].values():
        inputs = ", ".join(str(i) for i in row["inputs"]) or "—"
        lines.append(f"| {row['name']} | {shown(row['value'])} | {row['unit']} | {row['window']} | {inputs} | {row['method']} |")
    return "\n".join(lines)


def render_report(data: dict) -> str:
    out = [f"# CI review {data['date']}", "",
           f"**Window**: {data['window']['since']} to {data['window']['end']} · **Sha**: `{data['sha']}` · "
           f"**Previous**: {('`' + data['previous'] + '`') if data['previous'] else 'none'} · **Repository**: {data['repository']}",
           "", "Written by `dkify ci review --write`. Every number is computed from the runs named in its Inputs column and "
           "the Method beside it; `unmeasured` means the inputs were absent, `no updater` that the producer does not exist "
           "yet. Edit the inputs, not this file.", ""]
    if data.get("notes"):
        out += [f"Notes: {' · '.join(data['notes'])}", ""]
    out += ["## Metrics", "", metrics_table(data), ""]
    attention = proof_lines(data.get("queue") or {})
    if attention:
        out += ["### Queue proof requiring attention", "", *(f"- {line}" for line in attention), ""]
    out += ["### Flakes", ""]
    if data.get("flakes"):
        out += [f"- `{f['name']}` on `{f['commit'][:12]}`: " + ", ".join(f"run {rid} {outcome}" for rid, outcome in f["outcomes"].items())
                + f" — quarantine proposed until {f['until']} (`quarantine #{f['issue'] or '<issue>'} until {f['until']}`)"
                + (f", issue #{f['issue']}" if f.get("issue") else "") for f in data["flakes"]]
    else:
        out.append("none" if data["metrics"]["flake_rate"]["value"] != "unmeasured" else "unmeasured — no commit ran more than once in the window")
    out += ["", "### Publish refusals by reason", ""]
    if data["refusals_by_reason"]:
        out += [f"- {reason}: {len(ids)} (run{'s' if len(ids) > 1 else ''} {', '.join(str(i) for i in ids)})" for reason, ids in data["refusals_by_reason"].items()]
    else:
        out.append("none")
    out += ["", "### Cache hit rate by package", ""]
    if data["cache_by_package"]:
        out += ["| Package | Hit rate |", "|---|---|"] + [f"| {p} | {r} |" for p, r in data["cache_by_package"].items()]
    else:
        out.append("unmeasured — the replay log carries only Turbo's total until intent 017's per-task cache markers land")
    if data["replay_unclassified"]:
        out += ["", f"Replay runs without a cache line (counted in neither cold nor warm): {', '.join(str(i) for i in data['replay_unclassified'])}"]
    out += ["", "## Deltas", ""]
    if data["previous"]:
        out += ["| Metric | Previous | Now | Delta |", "|---|---|---|---|"]
        out += [f"| {d['metric']} | {shown(d['previous'])} | {shown(d['now'])} | {shown(d['delta'])} |" for d in data["deltas"]]
    else:
        out.append("n/a (first report, or a gap: no earlier dated report in the folder)")
    out += ["", "## Ladder", ""]
    if data["ladder"]:
        for r in data["ladder"]:
            values = "; ".join(f"{k} = {v}" for k, v in r["values"].items()) or "—"
            if r.get("repeated"):
                verdict = f"already recorded today as {r['result']}: a rerun counts nothing"
            elif r["result"] == "refused":
                verdict = f"refused: {r['refused']} — fix the entry in {LADDER_REL}; the day is not counted"
            elif r["result"] == "refuted":
                verdict = f"refuted ({r['tier_before']} → {r['tier']}), count reset"
            elif r["result"] == "validated" and r["graduated"]:
                verdict = f"validated and graduated ({r['tier_before']} → {r['tier']}): new baseline"
            elif r["result"] == "validated" and r["eligible"]:
                verdict = (f"validated, day {r['validated_days']} of {r['horizon_days']}: eligible for {tier_above(r['tier'])} — a person adds the label "
                           f"`{GRADUATE_LABEL}` to " + (f"#{r['issue_number']}" if r["issue_number"] else "its issue (none yet)"))
            elif r["result"] == "validated" and r["tier"] == "enforced":
                verdict = (f"validated, day {r['validated_days']} of {r['horizon_days']} enforced; the 500-landings rule (FR-016) is not counted by "
                           "this build — a person reads the landings off the daily reports")
            elif r["result"] == "validated":
                verdict = f"validated, day {r['validated_days']} of {r['horizon_days']} in {r['tier']}"
            else:
                verdict = f"unmeasured (an operand has no number yet): the day is not counted, {r['tier']} stays"
            out.append(f"- `{r['id']}` — {verdict}; predicate `{r['predicate']}`; {values}")
    else:
        out.append("No entries (`.dk/ci/ladder.json` is absent or empty; a gap is neither validated nor refuted).")
    out += ["", "## Recommendations", ""]
    if data["recommendations"]:
        for n, rec in enumerate(data["recommendations"], 1):
            issue = f"#{rec['issue']}" if rec.get("issue") else "not filed"
            out.append(f"{n}. **{rec['title']}** (`{rec['id']}`, tier {rec['tier']}, horizon {rec['horizon_days']} days, phase "
                       f"{rec['phase']}, issue {issue}) — keeps: {rec['keeps']}; could strain: {rec['strains']}; predicate: "
                       f"`{rec['predicate']}`; why: {rec['why']}")
    else:
        floor = data["settings"]["landings_min"]
        out.append(f"None: fewer than {floor} landings in the window, or no threshold crossed.")
    return "\n".join(out) + "\n"


CAPACITY_ROWS = ("queue_wait_p50", "queue_wait_p95", "group_size_mean", "group_size_max", "rebuilds_per_red_entry",
                 "landings_per_day", "proof_p50", "proof_p95", "replay_p50_cold", "replay_p50_warm", "cache_hit_rate",
                 "publish_refusals")


def capacity_block(data: dict, report_rel: str) -> str:
    lines = [f"### Measured by `dkify ci review` — {data['date']}, window {data['window']['since']}", "",
             "| Metric | Value | Unit | Inputs |", "|---|---|---|---|"]
    for name in CAPACITY_ROWS:
        row = data["metrics"][name]
        lines.append(f"| {name} | {shown(row['value'])} | {row['unit']} | {', '.join(str(i) for i in row['inputs']) or '—'} |")
    lines += ["", f"From `{report_rel}`; rewritten by every `dkify ci review --write`, never by hand (FR-003)."]
    return "\n".join(lines)


def write_report(project: Path, data: dict) -> dict:
    """`<reports>/YYYY-MM-DD.md` and the plan's capacity block between the dk:generated markers (write-temp-then-replace).
    Returns what was written; the plan is skipped (and said so) when it has no markers or `[ci-review] plan` is empty."""
    import os

    from dkify import context

    conf = data["settings"]
    reports = project / conf["reports"]
    reports.mkdir(parents=True, exist_ok=True)
    target = reports / f"{data['date']}.md"
    text = render_report(data)
    changed = not target.is_file() or target.read_text(encoding="utf-8") != text
    if changed:
        tmp = target.with_suffix(".md.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
    written = {"report": str(target.relative_to(project)), "report_changed": changed, "plan": None, "plan_changed": False, "plan_skipped": None,
               "ladder": None, "baseline": None}
    if data.get("_ladder") is not None:
        save_ladder(project, data["_ladder"])
        written["ladder"] = LADDER_REL
        baseline = reports / BASELINE_REL
        rendered = render_baseline(data["_ladder"], data["date"])
        if not baseline.is_file() or baseline.read_text(encoding="utf-8") != rendered:
            tmp = baseline.with_suffix(".md.tmp")
            tmp.write_text(rendered, encoding="utf-8")
            os.replace(tmp, baseline)
        written["baseline"] = str(baseline.relative_to(project))
    plan_rel = str(conf["plan"] or "")
    plan = project / plan_rel if plan_rel else None
    if plan is None:
        written["plan_skipped"] = "[ci-review] plan is empty"
    elif not plan.is_file():
        written["plan_skipped"] = f"{plan_rel} does not exist"
    else:
        existing = plan.read_text(encoding="utf-8")
        if context.MD_START not in existing or context.MD_END not in existing:
            written["plan_skipped"] = f"{plan_rel} has no dk:generated markers; add them where the capacity table belongs"
        else:
            updated = context.replace_block(existing, capacity_block(data, written["report"]), context.MD_START, context.MD_END)
            if updated != existing:
                tmp = plan.with_suffix(plan.suffix + ".tmp")
                tmp.write_text(updated, encoding="utf-8")
                os.replace(tmp, plan)
            written["plan"], written["plan_changed"] = plan_rel, updated != existing
    return written


# ----------------------------------------------------------------------------- issues (FR-009; the 021 marker pattern)


def issue_body(rec: dict, data: dict) -> str:
    return "\n".join([
        MARKER.format(id=rec["id"]),
        f"**Recommendation of the CI review** ({data['date']}, window {data['window']['since']}, `{data['repository']}` at `{data['sha'][:12]}`).",
        "",
        f"- Keeps: {rec['keeps']}",
        f"- Could strain: {rec['strains']}",
        f"- Validation predicate: `{rec['predicate']}`",
        f"- Horizon: {rec['horizon_days']} days · Tier: {rec['tier']} · Phase: {rec['phase']}",
        f"- Why today: {rec['why']}",
        "",
        "Graduation needs a person's `ladder:graduate` label; a refuted day reverts the tier automatically "
        "(D-20261104-ladder-predicates-and-labels). Nothing in this issue is applied by the review; a person makes the change.",
    ]) + "\n"


def flake_body(flake: dict, data: dict) -> str:
    sides = "\n".join(f"- run {rid}: `{outcome}` — https://github.com/{data['repository']}/actions/runs/{rid}" for rid, outcome in flake["outcomes"].items())
    return "\n".join([
        FLAKE_MARKER.format(id=flake["id"]),
        f"**Flake found by the CI review** ({data['date']}, window {data['window']['since']}): `{flake['name']}` concluded differently on two runs "
        f"of commit `{flake['commit']}` (one tree, one checkset).",
        "", sides, "",
        f"Quarantine it, never retry it (FR-004, FR-005): mark the test `quarantine #<this issue> until {flake['until']}: <why>` in its own "
        "runner's skip syntax; `dkify check` fails when the date passes. The retry anti-pattern is refused by the `guardrails` leg.",
    ]) + "\n"


def _file(items: list[dict], data: dict, *, search: str, marker_re: re.Pattern, label: tuple, title: Callable[[dict], str],
          body_of: Callable[[dict, dict], str], extra_labels: Callable[[dict], list[str]], outcome: dict, dry_run: bool) -> None:
    """Create, edit or leave alone, by body marker (the 021 pattern); every failure lands in `not_filed`."""
    if not items:
        return
    try:
        listed = gh_json("issue", "list", "--state", "all", "--search", search, "--json", ISSUE_FIELDS, "--limit", "200")
    except CiReviewError as exc:
        outcome["not_filed"].append({"id": "*", "why": str(exc)})
        return
    by_marker: dict[str, dict] = {}
    for issue in listed if isinstance(listed, list) else []:
        for m in marker_re.finditer(str(issue.get("body") or "")):
            by_marker.setdefault(m.group(1), issue)
    if not dry_run:
        try:
            gh_json("label", "create", label[0], "--color", label[1], "--description", label[2], "--force")
        except CiReviewError as exc:
            outcome["not_filed"].append({"id": f"label {label[0]}", "why": str(exc)})
    for item in items:
        body = body_of(item, data)
        have = by_marker.get(item["id"])
        try:
            if have is None:
                if dry_run:
                    outcome["created"].append({"id": item["id"], "number": None})
                    continue
                labels = [a for extra in extra_labels(item) for a in ("--label", extra)]
                url = str(gh_json("issue", "create", "--title", title(item), "--label", label[0], *labels, "--body", body) or "")
                number = int(m.group(1)) if (m := re.search(r"/issues/(\d+)", url)) else None
                item["issue"] = number
                outcome["created"].append({"id": item["id"], "number": number})
                emit.event("ci.review.issue", f"created #{number}: {title(item)}", id=item["id"], number=number, status="created")
                continue
            number = int(have["number"])
            item["issue"] = number
            if str(have.get("body") or "") == body:
                outcome["existing"].append({"id": item["id"], "number": number})
                continue
            if not dry_run:
                gh_json("issue", "edit", str(number), "--body", body)
            outcome["updated"].append({"id": item["id"], "number": number})
            emit.event("ci.review.issue", f"updated #{number}: {title(item)}", id=item["id"], number=number, status="updated")
        except CiReviewError as exc:
            outcome["not_filed"].append({"id": item["id"], "why": str(exc)})


def file_issues(data: dict, *, dry_run: bool = False) -> dict:
    """One `ci-eval` issue per recommendation and one `flake` issue per flake, idempotent by the body marker: create
    when none carries it, edit when the body moved, leave alone when equal. Failures are listed under `not_filed`; the
    report is written regardless."""
    outcome = {"created": [], "updated": [], "existing": [], "not_filed": [], "dry_run": dry_run}
    _file(data["recommendations"], data, search="dk-ci-eval in:body", marker_re=MARKER_RE, label=LABEL,
          title=lambda rec: rec["title"], body_of=issue_body, extra_labels=lambda rec: [rec["phase"]], outcome=outcome, dry_run=dry_run)
    _file(data.get("flakes", []), data, search="dk-flake in:body", marker_re=FLAKE_MARKER_RE, label=FLAKE_LABEL,
          title=lambda f: f"Flake: {f['name']} on {f['commit'][:12]}", body_of=flake_body,
          extra_labels=lambda f: [], outcome=outcome, dry_run=dry_run)
    _file(data.get("ladder_issues", []), data, search="dk-ladder in:body", marker_re=LADDER_MARKER_RE, label=LABEL,
          title=lambda item: item["title"], body_of=ladder_issue_body, extra_labels=lambda item: [item["phase"]] if item.get("phase") else [],
          outcome=outcome, dry_run=dry_run)
    for item in data.get("ladder_issues", []):
        if item.get("issue") is not None and isinstance(item.get("change"), dict):
            item["change"]["issue"] = item["issue"]  # the number lives in the ladder: graduation reads it from there
    return outcome


def render_review(data: dict, written: dict | None, issues: dict | None) -> str:
    lines = [f"CI review {data['date']} — {data['repository']}, window {data['window']['since']} to {data['window']['end']}"]
    width = max(len(name) for name in data["metrics"])
    for name, row in data["metrics"].items():
        lines.append(f"  {name.ljust(width)}  {shown(row['value']).rjust(10)} {row['unit']}")
    lines.append(f"Recommendations: {len(data['recommendations'])}" + "".join(f"\n  - {r['id']}: {r['title']}" for r in data["recommendations"]))
    if written:
        lines.append(f"Written: {written['report']}" + (f" and {written['plan']}" if written["plan"] else "") +
                     (f" (plan skipped: {written['plan_skipped']})" if written["plan_skipped"] else ""))
    else:
        lines.append("Not written (no --write)")
    if issues:
        lines.append(f"Issues: {len(issues['created'])} created, {len(issues['updated'])} updated, {len(issues['existing'])} existing, "
                     f"{len(issues['not_filed'])} not filed")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- the command


def run(args: argparse.Namespace) -> int:
    """`dkify ci <action>` for the actions that are not `checkset`."""
    project = paths.require_project()
    try:
        since = args.since or ("24h" if args.action == "review" else "7d")
        if args.action == "queue":
            result = queue(project, since=since, now=parse_now(args.now))
            emit.result(result, render_queue(result))
            return 0
        if args.action == "review":
            now = parse_now(args.now)
            data = review(project, since=since, now=now)
            issues = file_issues(data) if args.issues else None  # before the write: the report names the issue numbers
            written = write_report(project, data) if args.write else None
            if written:
                emit.event("ci.review.write", f"wrote {written['report']}" + (f" and {written['plan']}" if written["plan"] else ""), **written)
            result = dict(data, written=written, issues=issues)
            result.pop("queue", None)
            result.pop("_ladder", None)
            result["ladder_issues"] = [{k: v for k, v in item.items() if k != "change"} for item in result.get("ladder_issues", [])]
            emit.result(result, render_review(data, written, issues))
            return 0
        if args.action == "ladder":
            return cmd_ladder(project, list(getattr(args, "target", []) or []), getattr(args, "because", None))
        raise CiReviewError(f"ci {args.action}: not a verb of this build", code=2)
    except CiReviewError as exc:
        emit.event("error", str(exc), log=False)
        return exc.code


def render_ladder(ladder: dict) -> str:
    if not ladder["changes"]:
        return f"Ladder: empty ({LADDER_REL})"
    width = max(len(c["id"]) for c in ladder["changes"])
    lines = [f"Ladder ({LADDER_REL}): {len(ladder['changes'])} change(s); the enforced tier's 500-landings rule (FR-016) is not counted by this build"]
    for c in ladder["changes"]:
        last = c.get("last") or {}
        lines.append(f"  {c['id'].ljust(width)}  {c.get('tier', '?'):<8} {c.get('validated_days', 0):>3}/{c.get('horizon_days', '?'):<3} "
                     f"last {last.get('result', '—')} {last.get('date') or ''}  `{c.get('predicate', '')}`" + (f"  #{c['issue']}" if c.get("issue") else ""))
    return "\n".join(lines)


def cmd_ladder(project: Path, target: list[str], because: str | None) -> int:
    """`ci ladder` lists; `ci ladder graduate <id>` moves a change up only with the label and the validated days;
    `ci ladder revert <id> --because <why>` moves it down and says why. Both write the file at once."""
    from datetime import date

    ladder = load_ladder(project)
    if not target:
        emit.result(ladder, render_ladder(ladder))
        return 0
    verb, cid = target[0], (target[1] if len(target) > 1 else None)
    if verb not in ("graduate", "revert") or not cid:
        raise CiReviewError("usage: dkify ci ladder [graduate <id> | revert <id> --because <why>]", code=2)
    change = next((c for c in ladder["changes"] if c["id"] == cid), None)
    if change is None:
        raise CiReviewError(f"ladder: no change `{cid}` in {LADDER_REL}", code=2)
    today = date.today().isoformat()
    if verb == "revert":
        if not because:
            raise CiReviewError("ladder revert: say why with --because", code=2)
        before, below = change.get("tier", "shadow"), tier_below(change.get("tier", "shadow"))
        change.update({"tier": below, "validated_days": 0, "horizon_days": TIER_HORIZON_DAYS[below]})
        change.setdefault("history", []).append({"date": today, "event": "reverted", "from": before, "to": below, "because": because})
        save_ladder(project, ladder)
        emit.result({"id": cid, "from": before, "to": below, "because": because}, f"{cid}: {before} → {below} ({because})")
        return 0
    above = tier_above(change.get("tier", "shadow"))
    if above is None:
        raise CiReviewError(f"{cid} is enforced: there is no tier above", code=1)
    if change.get("issue") is None or not gh_has_label(change["issue"]):
        raise CiReviewError(f"{cid}: graduation needs the label `{GRADUATE_LABEL}` on its issue" + (f" #{change['issue']}" if change.get("issue") else " (it has none)"), code=1)
    if int(change.get("validated_days", 0)) < int(change.get("horizon_days", TIER_HORIZON_DAYS[change.get("tier", "shadow")])):
        raise CiReviewError(f"{cid}: {change.get('validated_days', 0)} validated day(s) of {change.get('horizon_days')}: not eligible yet", code=1)
    data = review(project, since="24h")  # the baseline is the raw metrics of the day, the same snapshot a graduation day takes
    before = change.get("tier", "shadow")
    change.update({"tier": above, "entered": today, "horizon_days": TIER_HORIZON_DAYS[above], "validated_days": 0, "baseline": snapshot(data)})
    change.setdefault("history", []).append({"date": today, "event": "graduated", "from": before, "to": above, "by": "dkify ci ladder graduate"})
    save_ladder(project, ladder)
    emit.result({"id": cid, "from": before, "to": above, "baseline_from": f"ci review --since 24h at {data['sha'][:12]}"}, f"{cid}: {before} → {above}")
    return 0
