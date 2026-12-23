"""dk-routine-ci (dk#722): flaky jobs and required checks that never ran on the default branch, once per cause.

- **Flaky.** Over the default branch's recent runs (the newest 100), a job is flaky when it failed in one attempt and
  the workflow then passed on the same commit: a re-run attempt that succeeded (the job's failure is read from the
  attempt before it), or a later run of the same workflow on the same `head_sha` that succeeded. One finding per
  workflow and job, `flaky-<workflow>-<job>`, whose evidence is the job's name only, so it is filed once, and a flake
  that comes back after the issue is closed reopens it.
- **Missing.** Every context the default branch's ruleset requires (`required_status_checks`) that has no check run
  and no commit status on the branch's head is one finding, `required-missing-<context>`; its evidence names the
  context, not the sha, so a new head does not re-comment.

A source that does not answer is one `unknown` finding (feature 880). `--from DIR` reads `runs.json` (rows with id,
name, head_sha, status, conclusion, run_attempt), `jobs.json` ({"<run id>/<attempt>": [{name, conclusion}]}),
`required.json` ([context]), `head.json` ({"sha", "checks": [name]}) and `issues.json`. [NSHLL] [NOLOG]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from dkify import emit, routine, routine_file

NAME = "ci"
FAILED = ("failure", "timed_out")
SourceDown = routine_file.SourceDown


class GitHub(routine_file.GitHub):
    def branch(self) -> str:
        if not getattr(self, "_branch", None):
            self._branch = self.gh("api", f"repos/{self.repo}", "--jq", ".default_branch").strip() or "main"
        return self._branch

    def runs(self) -> list[dict]:
        if self.dir is not None:
            return self.fixture("runs.json")
        jq = ".workflow_runs[] | {id, name, head_sha, status, conclusion, run_attempt}"
        return self.lines("api", f"repos/{self.repo}/actions/runs?branch={self.branch()}&per_page=100", "--jq", jq)

    def jobs(self, run_id: int, attempt: int) -> list[dict]:
        if self.dir is not None:
            return list(self.fixture("jobs.json").get(f"{run_id}/{attempt}", []))
        return self.lines("api", "--paginate",
                          f"repos/{self.repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100",
                          "--jq", ".jobs[] | {name, conclusion}")

    def required(self) -> list[str]:
        if self.dir is not None:
            return list(self.fixture("required.json"))
        jq = '.[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context'
        return [line for line in self.gh("api", f"repos/{self.repo}/rules/branches/{self.branch()}",
                                         "--jq", jq).splitlines() if line.strip()]

    def head(self) -> tuple[str, set[str]]:
        """(the default branch's head sha, every check run name and status context on it)."""
        if self.dir is not None:
            data = self.fixture("head.json")
            return data["sha"], set(data["checks"])
        sha = self.gh("api", f"repos/{self.repo}/commits/{self.branch()}", "--jq", ".sha").strip()
        names = self.gh("api", "--paginate", f"repos/{self.repo}/commits/{sha}/check-runs?per_page=100",
                        "--jq", ".check_runs[].name").splitlines()
        names += self.gh("api", f"repos/{self.repo}/commits/{sha}/status", "--jq", ".statuses[].context").splitlines()
        return sha, {n for n in names if n.strip()}


def flaky_attempts(runs: list[dict]) -> list[tuple[str, int, int]]:
    """(workflow, run id, attempt) for every failed attempt the same workflow passed later on the same commit: a re-run
    attempt that passed, or a later run (a higher id) that passed. A failure after the last pass is not flaky."""
    out: list[tuple[str, int, int]] = []
    done = [r for r in runs if r.get("status") == "completed"]
    for r in done:
        name, attempt = r.get("name") or "workflow", int(r.get("run_attempt") or 1)
        if r.get("conclusion") == "success" and attempt > 1:
            out.append((name, r["id"], attempt - 1))  # a re-run that passed: the attempt before it failed
    last_pass: dict[tuple, int] = {}  # (workflow, sha) -> the latest successful run's id (ids grow with time)
    for r in done:
        if r.get("conclusion") == "success":
            key = (r.get("name"), r.get("head_sha"))
            last_pass[key] = max(last_pass.get(key, 0), int(r["id"]))
    for r in done:
        if r.get("conclusion") in FAILED and int(r["id"]) < last_pass.get((r.get("name"), r.get("head_sha")), 0):
            out.append((r.get("name") or "workflow", r["id"], int(r.get("run_attempt") or 1)))
    return sorted(set(out))


def flaky(gh: GitHub, runs: list[dict]) -> list[dict]:
    jobs: set[tuple[str, str]] = set()
    for workflow, run_id, attempt in flaky_attempts(runs):
        jobs |= {(workflow, j.get("name") or "job") for j in gh.jobs(run_id, attempt)
                 if j.get("conclusion") in FAILED}
    return [routine_file.finding(f"flaky-{w}-{j}", "bug", f"`{j}` in `{w}` is flaky on the default branch", "runs",
                                 f"workflow: {w}\njob: {j}\nfailed, then passed on the same commit")
            for w, j in sorted(jobs)]


def missing(required: list[str], head: str, checks: set[str]) -> list[dict]:
    return [routine_file.finding(f"required-missing-{c}", "bug",
                                 f"required check `{c}` has no run on the default branch's head", "rules",
                                 f"required: {c}\nno check run or status on the default branch's head")
            for c in sorted(set(required) - checks)]


def run_ci(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    gh = GitHub(project, repo, source_dir)

    def work(run: routine.Run) -> None:
        found: list[dict] = []
        try:
            runs = gh.runs()
            found += flaky(gh, runs)
        except SourceDown as exc:
            run.sources.append({"name": "runs", "status": "unavailable", "detail": str(exc)})
            found.append(routine_file.unavailable(NAME, "runs", exc))
        else:
            run.sources.append({"name": "runs", "status": "ok", "detail": f"{len(runs)} read"})
        try:
            required = gh.required()
            sha, checks = gh.head()
        except SourceDown as exc:
            run.sources.append({"name": "rules", "status": "unavailable", "detail": str(exc)})
            found.append(routine_file.unavailable(NAME, "rules", exc))
        else:
            run.sources.append({"name": "rules", "status": "ok", "detail": f"{len(required)} required"})
            found += missing(required, sha, checks)
        routine_file.file_read(run, gh, found)

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_ci(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)
