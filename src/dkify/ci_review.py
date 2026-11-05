"""`dkify ci queue --since <w>`: the merge queue's numbers from the runs the hub already produces (feature 022, FR-001).

Every metric is computed from four things `gh` returns and nothing else: the `merge_group` runs of `ci.yml`, the
`proof-receipt-<head>` artifact each queue run uploads, the PRs' issue timelines (`added_to_merge_queue` → `merged`),
and the run's head branch (`gh-readonly-queue/main/pr-<n>-<base_sha>`), which names the PR and the base the group was
built on. Each row says which run ids it used and how it was computed; an absent input is `unmeasured`, never a number
(D-20261104-ci-metrics-from-existing-producers). Nothing here writes, and nothing applies a change anywhere.

The `review` verb (the daily report) builds on these sources in T003.
"""

from __future__ import annotations

import argparse
import math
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


def queue_runs(repo: str, start: datetime, end: datetime) -> list[dict]:
    """The `merge_group` runs of `ci.yml` created inside [start, end), oldest id first, with the PR and base their
    head branch names."""
    listed = gh_json("run", "list", "--workflow", "ci.yml", "--event", "merge_group", "--json", RUN_FIELDS,
                     "--limit", "200", repo=repo)
    runs = []
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict) or item.get("databaseId") is None:
            continue
        created = when(item.get("createdAt"))
        if created is None or not (start <= created < end):
            continue
        m = QUEUE_BRANCH.search(str(item.get("headBranch") or ""))
        runs.append({"id": int(item["databaseId"]), "pr": int(m.group(1)) if m else None, "base": m.group(2) if m else None,
                     "head": str(item.get("headSha") or ""), "created": created, "updated": when(item.get("updatedAt")),
                     "status": str(item.get("status") or ""), "conclusion": str(item.get("conclusion") or "")})
    return sorted(runs, key=lambda r: r["id"])


def receipt(repo: str, run: dict) -> dict | None:
    """The run's `proof-receipt-<head>` document, read from the artifact zip; None when the run uploaded none."""
    import io
    import json
    import zipfile

    listing = gh_json("api", f"repos/{repo}/actions/runs/{run['id']}/artifacts")
    artifacts = listing.get("artifacts") if isinstance(listing, dict) else None
    chosen = next((a for a in artifacts or [] if isinstance(a, dict) and str(a.get("name") or "").startswith(RECEIPT)
                   and not a.get("expired")), None)
    if chosen is None or chosen.get("id") is None:
        return None
    body = gh_bytes("api", f"repos/{repo}/actions/artifacts/{chosen['id']}/zip")
    if not body:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as bundle:
            name = next(n for n in bundle.namelist() if n.endswith(".json"))
            document = json.loads(bundle.read(name).decode("utf-8", errors="replace"))
    except (zipfile.BadZipFile, StopIteration, ValueError):
        return None
    return document if isinstance(document, dict) else None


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


def groups_of(runs: list[dict]) -> list[dict]:
    """Runs that share a base sha were built as one group (ALLGREEN builds every entry on the group's base)."""
    found: dict[str, dict] = {}
    for run in runs:
        base = run["base"] or f"run-{run['id']}"
        group = found.setdefault(base, {"base": base, "runs": [], "prs": []})
        group["runs"].append(run["id"])
        if run["pr"] is not None and run["pr"] not in group["prs"]:
            group["prs"].append(run["pr"])
    return list(found.values())


def rebuilds_of(runs: list[dict], groups: list[dict]) -> tuple[list[dict], list[dict]]:
    """Red entries (a run that concluded `failure`, one per PR) and, per red entry, the other PRs of its group that were
    built again afterwards, with the group size of that rebuild."""
    group_of = {rid: group for group in groups for rid in group["runs"]}
    red, rebuilds, seen = [], [], set()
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
            later = next((r for r in runs if r["pr"] == other and r["id"] > run["id"] and r["id"] not in group["runs"]), None)
            if later is not None:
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
    runs = queue_runs(repo, start, end)
    if not runs:
        raise CiReviewError(f"no merge_group run of ci.yml in the last {since} (to {iso(end)}): nothing to measure", code=3)
    hours = length.total_seconds() / 3600
    window = {"since": since, "start": iso(start), "end": iso(end), "hours": int(hours) if hours.is_integer() else round(hours, 2)}
    ids = [run["id"] for run in runs]
    groups = groups_of(runs)
    receipts = {run["id"]: receipt(repo, run) for run in runs}
    entries = {pr: queue_entry(repo, pr) for pr in sorted({run["pr"] for run in runs if run["pr"] is not None})}

    waits, landing_runs = [], []
    for pr, entry in entries.items():
        merged = entry["merged"]
        if merged is None or not (start <= merged < end):
            continue
        own = [run for run in runs if run["pr"] == pr]
        landing = next((run for run in reversed(own) if run["conclusion"] == "success"), own[-1])
        landing_runs.append(landing["id"])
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

    wait_method = "the PR's issue timeline: `added_to_merge_queue` → `merged`, for PRs merged in the window; nearest rank"
    group_method = "queue runs sharing one base_sha (the `pr-<n>-<base>` head branch) are one group"
    rows = [
        metric("queue_wait_p50", percentile(waits, 0.5) if waits else "unmeasured", "s", since, landing_runs, wait_method),
        metric("queue_wait_p95", percentile(waits, 0.95) if waits else "unmeasured", "s", since, landing_runs, wait_method),
        metric("group_size_mean", round(len(runs) / len(groups), 2), "PRs", since, ids, group_method),
        metric("group_size_max", max(len(group["runs"]) for group in groups), "PRs", since, ids, group_method),
        metric("rebuilds_per_red_entry", round(len(rebuild_runs) / len(red), 2) if red else "unmeasured", "rebuilds", since,
               rebuild_inputs, "runs built again for the other PRs of a group after one of its runs concluded `failure`, per red entry"),
        metric("landings_per_hour", round(len(landing_runs) / hours, 3), "PRs/h", since, landing_runs,
               "PRs with a `merged` timeline event in the window, over the window's hours"),
        metric("proof_p50", percentile(list(proofs.values()), 0.5) if proofs else "unmeasured", "s", since, list(proofs),
               "queue run createdAt → updatedAt, only for runs whose proof-receipt artifact exists; nearest rank"),
        metric("proof_p95", percentile(list(proofs.values()), 0.95) if proofs else "unmeasured", "s", since, list(proofs),
               "queue run createdAt → updatedAt, only for runs whose proof-receipt artifact exists; nearest rank"),
    ]
    return {"schema": "dk.ci-queue.v1", "repository": repo, "window": window, "runs": ids, "groups": groups,
            "red_entries": red, "rebuilds": rebuilds, "no_receipt": no_receipt,
            "unreadable_timelines": [pr for pr, entry in entries.items() if not entry["readable"]],
            "metrics": {row["name"]: row for row in rows}}


def render_queue(result: dict) -> str:
    lines = [f"Merge queue of {result['repository']} — {result['window']['since']} to {result['window']['end']} "
             f"({len(result['runs'])} queue runs, {len(result['groups'])} groups)"]
    width = max(len(name) for name in result["metrics"])
    for name, row in result["metrics"].items():
        inputs = ", ".join(str(i) for i in row["inputs"]) or "—"
        lines.append(f"  {name.ljust(width)}  {str(row['value']).rjust(10)} {row['unit']:<8} runs {inputs}")
    if result["no_receipt"]:
        lines.append(f"  no receipt: {', '.join(str(i) for i in result['no_receipt'])} (counted for wait and group size, not for proof timing)")
    for item in result["rebuilds"]:
        lines.append(f"  rebuild after PR #{item['red_entry']} went red: PR(s) {', '.join(f'#{p}' for p in item['rebuilt']) or 'none'} "
                     f"rebuilt in run(s) {', '.join(str(r) for r in item['runs']) or '—'} (group of {item['group_size']})")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- the command


def run(args: argparse.Namespace) -> int:
    """`dkify ci <action>` for the actions that are not `checkset`."""
    project = paths.require_project()
    try:
        if args.action == "queue":
            result = queue(project, since=args.since, now=parse_now(args.now))
            emit.result(result, render_queue(result))
            return 0
        raise CiReviewError(f"ci {args.action}: not a verb of this build", code=2)
    except CiReviewError as exc:
        emit.event("error", str(exc), log=False)
        return exc.code
