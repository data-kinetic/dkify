"""dkify watch: wait for a state change, report it as one event block, exit with a code
that says what happened — so a background caller is woken by the watcher, never polls.

    dkify watch pr <n>        [--until clean|merged]   GitHub checks + review findings
    dkify watch ci <run-id>                            one Actions run
    dkify watch feature [F]   [--until change|done]    task-state deltas, blockers, stage
    dkify watch session       [--idle 10m] [--nudge]   no new events and no commits

Rules, from the dev-watcher brief that worked (_research/briefs/dev-watcher/):
- one event per state change, never a stream; unchanged polls print nothing;
- review findings are recorded for EVERY commit seen (original_commit_id), deduped by
  comment id — never head-only (#450: head-only hid two findings for three rounds);
- every event is appended to .dk/runs/watch/<key>.jsonl as {ts, source, key, event, data};
- polls back off (x1.5 up to 4x --interval) while nothing changes.

Exit codes: 0 clean / merged / done, 1 checks (or a task) failed, 2 usage,
4 timeout, 5 review findings present (checks green).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

from dkify import emit, paths

OK, FAILED, USAGE, TIMEOUT, FINDINGS = 0, 1, 2, 4, 5
SLEEP = time.sleep  # tests replace this


class Watcher:
    """Event sink: stdout via emit (and events.jsonl), plus .dk/runs/watch/<key>.jsonl."""

    def __init__(self, project: Path | None, source: str, key: str):
        self.project, self.source, self.key = project, source, key
        self.path = project / ".dk" / "runs" / "watch" / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', key)}.jsonl" if project else None

    def event(self, kind: str, text: str, /, **data: object) -> None:
        emit.event(kind, text, source="watch", watch=self.key, **data)
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": emit._now(), "source": self.source, "key": self.key, "event": kind,
                                 "data": data}, default=str) + "\n")


class Clock:
    """Interval with backoff and a deadline."""

    def __init__(self, interval: float, timeout: float | None):
        self.base = self.current = max(0.0, interval)
        self.deadline = time.monotonic() + timeout if timeout else None

    def expired(self) -> bool:
        return self.deadline is not None and time.monotonic() >= self.deadline

    def wait(self, changed: bool) -> None:
        """Sleep the current interval; a change resets it to --interval, quiet polls stretch it."""
        if changed:
            self.current = self.base
        if self.current:
            SLEEP(self.current if self.deadline is None else max(0.0, min(self.current, self.deadline - time.monotonic())))
        self.current = min(self.base * 4, self.current * 1.5)


# ----------------------------------------------------------------------------- gh


class GhError(Exception):
    pass


def gh(*args: str, repo: str | None = None) -> object:
    """Run gh and parse JSON output. `{owner}/{repo}` placeholders are gh api's own."""
    argv = ["gh", *args]
    if repo:
        if args[0] == "api":
            argv = ["gh", *(a.replace("{owner}/{repo}", repo) for a in args)]
        else:
            argv += ["-R", repo]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GhError(f"{' '.join(argv)}: {exc}") from None
    if out.returncode not in (0, 8):  # gh pr checks exits 8 while checks are pending
        raise GhError(f"{' '.join(argv)}: {out.stderr.strip() or f'exit {out.returncode}'}")
    text = out.stdout.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        # --paginate concatenates JSON arrays: "[...][...]"
        try:
            return json.loads("[" + re.sub(r"\]\s*\[", ",", text)[1:-1] + "]")
        except ValueError:
            return text


def _severity(body: str) -> str | None:
    m = re.search(r"\*\*(Critical|High|Medium|Low)\s+Severity\*\*", body or "", re.I)
    return m.group(1).lower() if m else None


def _title(body: str) -> str:
    for line in (body or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line and not line.startswith("<!--"):
            return line[:160]
    return ""


def findings_from(comments: list, reviews: list) -> list[dict]:
    """Every inline comment and every substantive review, each attributed to the commit it was
    made on (original_commit_id), not the PR head."""
    found = []
    for c in comments or []:
        if not isinstance(c, dict):
            continue
        found.append({"id": f"c{c.get('id')}", "commit": (c.get("original_commit_id") or c.get("commit_id") or "")[:7],
                      "path": c.get("path"), "line": c.get("original_line") or c.get("line"),
                      "title": _title(c.get("body", "")), "severity": _severity(c.get("body", "")),
                      "author": (c.get("user") or {}).get("login")})
    for r in reviews or []:
        if not isinstance(r, dict):
            continue
        if r.get("state") != "CHANGES_REQUESTED" and not (r.get("body") or "").strip():
            continue
        found.append({"id": f"r{r.get('id')}", "commit": (r.get("commit_id") or "")[:7], "path": None, "line": None,
                      "title": _title(r.get("body", "")) or r.get("state", "").lower(),
                      "severity": _severity(r.get("body", "")) or ("high" if r.get("state") == "CHANGES_REQUESTED" else None),
                      "author": (r.get("user") or {}).get("login")})
    return found


def watch_pr(project: Path | None, number: str, until: str, interval: float, timeout: float | None,
             repo: str | None = None) -> int:
    w = Watcher(project, "pr", f"pr-{number}")
    clock = Clock(interval, timeout)
    head = settled = None
    seen: set[str] = set()
    findings: list[dict] = []
    failed: list[str] = []
    while True:
        changed = False
        view = gh("pr", "view", number, "--json", "headRefOid,mergeStateStatus,headRefName,baseRefName,state", repo=repo)
        if not isinstance(view, dict):
            raise GhError(f"gh pr view {number}: unexpected output")
        if view.get("state") == "MERGED":
            w.event("merged", f"#{number} merged", pr=number, head=view.get("headRefOid"))
            return OK
        new_head = view.get("headRefOid") or ""
        if head and new_head != head:
            w.event("head_moved", f"#{number} head {head[:7]} -> {new_head[:7]}", pr=number, previous=head, head=new_head)
            changed = True
        head = new_head
        try:
            checks = gh("pr", "checks", number, "--json", "name,state,bucket", repo=repo) or []
        except GhError as exc:
            if "no checks reported" not in str(exc):
                raise
            checks = []  # a repo without CI: settled as soon as it is looked at
        buckets = [c.get("bucket") or str(c.get("state", "")).lower() for c in checks if isinstance(c, dict)]
        pending = any(b in ("pending", "queued", "in_progress", "") for b in buckets)
        if not pending and settled != (head, view.get("mergeStateStatus")):
            failed = [c.get("name") for c in checks if isinstance(c, dict) and (c.get("bucket") in ("fail", "cancel"))]
            behind = None
            try:
                cmp_ = gh("api", f"repos/{{owner}}/{{repo}}/compare/{view.get('baseRefName') or 'main'}...{view.get('headRefName')}",
                          repo=repo)
                behind = cmp_.get("behind_by") if isinstance(cmp_, dict) else None
            except GhError:
                pass
            settled = (head, view.get("mergeStateStatus"))
            w.event("checks_settled", f"#{number} head={head[:7]} {view.get('mergeStateStatus')} behind={behind}"
                    + (f" failed={','.join(failed)}" if failed else ""), pr=number, head=head,
                    merge_state=view.get("mergeStateStatus"), behind=behind, failed=failed)
            changed = True
        comments = gh("api", "--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/comments", repo=repo) or []
        reviews = gh("api", "--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/reviews", repo=repo) or []
        for f in findings_from(comments if isinstance(comments, list) else [], reviews if isinstance(reviews, list) else []):
            if f["id"] in seen:
                continue
            seen.add(f["id"])
            findings.append(f)
            where = f"{f['path']}:{f['line']}" if f["path"] else "(review)"
            w.event("review_finding", f"---[{f['commit']}] {where} {f['title']}", pr=number,
                    **{k: f[k] for k in ("id", "commit", "path", "line", "title", "severity", "author")})
            changed = True
        if settled == (head, view.get("mergeStateStatus")):
            if failed:
                return FAILED
            if until == "clean":
                return FINDINGS if findings else OK
        if clock.expired():
            w.event("timeout", f"#{number}: timed out waiting for {until}", pr=number, until=until)
            return TIMEOUT
        clock.wait(changed)


def watch_ci(project: Path | None, run_id: str, interval: float, timeout: float | None, repo: str | None = None) -> int:
    w = Watcher(project, "ci", f"ci-{run_id}")
    clock = Clock(interval, timeout)
    status = None
    jobs_done: set[str] = set()
    while True:
        changed = False
        run = gh("run", "view", run_id, "--json", "status,conclusion,jobs,headSha,name,url", repo=repo)
        if not isinstance(run, dict):
            raise GhError(f"gh run view {run_id}: unexpected output")
        if run.get("status") != status:
            status = run.get("status")
            w.event("ci_status", f"run {run_id} ({run.get('name')}) {status}", run=run_id, status=status,
                    head=run.get("headSha"))
            changed = True
        for job in run.get("jobs") or []:
            if job.get("status") == "completed" and job.get("name") not in jobs_done:
                jobs_done.add(job.get("name"))
                w.event("job_finished", f"  {job.get('conclusion')}: {job.get('name')}", run=run_id,
                        name=job.get("name"), conclusion=job.get("conclusion"))
                changed = True
        if status == "completed":
            bad = [j.get("name") for j in run.get("jobs") or [] if j.get("conclusion") not in ("success", "skipped", "neutral")]
            w.event("ci_completed", f"run {run_id} {run.get('conclusion')}" + (f" failed={','.join(bad)}" if bad else ""),
                    run=run_id, conclusion=run.get("conclusion"), failed=bad, url=run.get("url"))
            return OK if run.get("conclusion") == "success" else FAILED
        if clock.expired():
            w.event("timeout", f"run {run_id}: timed out", run=run_id)
            return TIMEOUT
        clock.wait(changed)


def feature_snapshot(project: Path, fdir: Path) -> dict:
    from dkify import report

    stage = report.stage_status(fdir)
    return {"tasks": {t["id"]: t["status"] for t in report.task_states(project, fdir)},
            "blockers": {b["id"]: b["title"] for b in report.blockers(fdir) if b["active"]},
            "stage": (stage["current_stage"], stage["pipeline_state"])}


def watch_feature(project: Path, fdir: Path, until: str, interval: float, timeout: float | None) -> int:
    w = Watcher(project, "feature", f"feature-{fdir.name}")
    clock = Clock(interval, timeout)
    before = feature_snapshot(project, fdir)
    while True:
        clock.wait(False)
        after = feature_snapshot(project, fdir)
        failed = new_blocker = False
        for task, state in after["tasks"].items():
            if before["tasks"].get(task) != state:
                w.event("task_state", f"{task}: {before['tasks'].get(task) or 'new'} -> {state}", feature=fdir.name,
                        task=task, previous=before["tasks"].get(task), state=state)
                failed |= state == "failed"
        for bid, title in after["blockers"].items():
            if bid not in before["blockers"]:
                w.event("blocker_opened", f"blocker {bid}: {title}", feature=fdir.name, id=bid, title=title)
                new_blocker = True
        for bid in before["blockers"]:
            if bid not in after["blockers"]:
                w.event("blocker_closed", f"blocker {bid} closed", feature=fdir.name, id=bid)
        if after["stage"] != before["stage"]:
            w.event("stage_changed", f"stage {before['stage'][0]} -> {after['stage'][0]} ({after['stage'][1]})",
                    feature=fdir.name, previous=before["stage"], stage=after["stage"])
        changed = after != before
        before = after
        all_landed = after["tasks"] and all(s == "landed" for s in after["tasks"].values())
        if all_landed:
            return OK
        if changed and until == "change":
            return FAILED if failed else FINDINGS if new_blocker else OK
        if clock.expired():
            w.event("timeout", f"feature {fdir.name}: no {until} before timeout", feature=fdir.name)
            return TIMEOUT


def _progress_marker(project: Path) -> tuple[int, str | None]:
    """(events.jsonl lines not written by a watcher or a nudge, HEAD sha)."""
    count = 0
    path = project / ".dk" / "runs" / "events.jsonl"
    if path.is_file():
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"source": "watch"' in raw or '"event": "nudge' in raw:
                continue
            count += 1
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True,
                              timeout=10).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        head = None
    return count, head


def watch_session(project: Path, idle: float, nudge: bool, interval: float, timeout: float | None,
                  feature: str | None = None) -> int:
    w = Watcher(project, "session", "session")
    clock = Clock(interval, timeout)
    marker = _progress_marker(project)
    last_change = time.monotonic()
    while True:
        clock.wait(False)
        current = _progress_marker(project)
        if current != marker:
            marker, last_change = current, time.monotonic()
        idle_for = time.monotonic() - last_change
        if idle_for >= idle:
            w.event("idle", f"session idle for {idle_for / 60:.0f}m (no events, no commits)", minutes=round(idle_for / 60, 1),
                    head=marker[1])
            if not nudge:
                return OK
            from dkify import nudge as nudge_mod

            code = nudge_mod.run(project, feature, send=True, source="watch")
            if code != 0:  # rails refused or handed off to a human: stop watching
                return OK
            marker, last_change = _progress_marker(project), time.monotonic()
        if clock.expired():
            w.event("timeout", "session watch timed out", idle=idle)
            return TIMEOUT


# ----------------------------------------------------------------------------- CLI


def _durations(args: argparse.Namespace) -> tuple[float, float | None]:
    from dkify import report

    return float(args.interval), report.parse_duration(args.timeout)


def _then_nudge(project: Path | None, feature: str | None, code: int, wanted: bool) -> int:
    """--nudge on pr/ci/feature: a failure or findings wake the agent with one instruction.
    The watcher's exit code is kept; the nudge's outcome is its own event."""
    if wanted and project is not None and code in (FAILED, FINDINGS):
        from dkify import nudge

        nudge.run(project, feature, send=True, source="watch")
    return code


def cmd_watch(args: argparse.Namespace) -> int:
    from dkify import report

    project = paths.find_project()
    try:
        interval, timeout = _durations(args)
        if args.watch_command in ("pr", "ci"):
            if args.watch_command == "pr":
                code = watch_pr(project, str(args.number), args.until or "clean", interval, timeout, args.repo)
            else:
                code = watch_ci(project, str(args.run_id), interval, timeout, args.repo)
            return _then_nudge(project, None, code, args.nudge)
        if project is None:
            emit.event("error", "not inside a dkify project (no .dk/config.toml)", log=False)
            return USAGE
        if args.watch_command == "feature":
            fdir = report.feature_dir(project, args.feature)
            if fdir is None:
                emit.event("error", "not on a feature branch; name the feature", log=False)
                return USAGE
            code = watch_feature(project, fdir, args.until or "change", interval, timeout)
            return _then_nudge(project, fdir.name, code, args.nudge)
        return watch_session(project, report.parse_duration(args.idle) or 600, args.nudge, interval, timeout,
                             args.feature)
    except ValueError as exc:
        emit.event("error", str(exc), log=False)
        return USAGE
    except GhError as exc:
        emit.event("error", f"gh: {exc}", log=False)
        return USAGE
    except Exception as exc:  # FeatureError and friends
        if type(exc).__name__ == "FeatureError":
            emit.event("error", str(exc), log=False)
            return USAGE
        raise


def _common(p: argparse.ArgumentParser, interval: int = 30) -> None:
    p.add_argument("--interval", type=float, default=interval, help=f"seconds between polls (default {interval}; backs off to 4x)")
    p.add_argument("--timeout", default="45m", help="give up after this long (e.g. 45m, 2h; 0 = never); exit 4")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="NDJSON events")
    p.add_argument("--nudge", action="store_true", help="on idle/stall, send a nudge (dkify nudge --send)")
    p.set_defaults(fn=cmd_watch)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("watch", help="wait for a PR, CI run, feature or session to change; exit code = outcome",
                       description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ws = p.add_subparsers(dest="watch_command", metavar="<target>", required=True)

    r = ws.add_parser("pr", help="checks + review findings per commit; exit 0 clean/merged, 1 failed, 4 timeout, 5 findings")
    r.add_argument("number", help="pull request number")
    r.add_argument("--until", choices=["clean", "merged"], help="clean (default): checks settle; merged: wait for merge")
    r.add_argument("--repo", help="owner/repo (default: the current repo)")
    _common(r)

    r = ws.add_parser("ci", help="one GitHub Actions run; exit 0 success, 1 failure, 4 timeout")
    r.add_argument("run_id", help="workflow run id")
    r.add_argument("--repo", help="owner/repo (default: the current repo)")
    _common(r)

    r = ws.add_parser("feature", help="task-state changes, blockers, stage; exit 0 change/done, 1 a task failed, 5 new blocker")
    r.add_argument("feature", nargs="?", help="feature (default: this branch's)")
    r.add_argument("--until", choices=["change", "done"], help="change (default): first change; done: all tasks landed")
    _common(r, interval=15)

    r = ws.add_parser("session", help="idle = no new events.jsonl lines and no new commits for --idle")
    r.add_argument("--idle", default="10m", help="idle threshold (default 10m)")
    r.add_argument("--feature", help="feature for --nudge (default: this branch's)")
    _common(r, interval=30)
