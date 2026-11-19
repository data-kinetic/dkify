"""dk-routine-triage's deterministic core (dk#719): gather findings, then file them once per cause.

Sources: the repository's issues that carry a triage marker, dkify's own open incidents (`dkify feedback`), and the
latest run of each workflow on the default branch. A source that does not answer is recorded `unavailable` and
becomes a finding of class `unknown` whose evidence is stable (the source and its error class), so a source that
stays down is filed once. Filing (create, comment, reopen or nothing, by marker and evidence fingerprint) is
`routine_file`'s, shared by every routine. `--from DIR` reads `issues.json`, `incidents.json` and `runs.json`
instead of GitHub. Everything gathered is redacted before it is recorded or written. [NOLOG] [SECRT] [NSHLL]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from dkify import emit, routine, routine_file

NAME = "triage"
FAILED = ("failure", "timed_out", "startup_failure")
EVIDENCE = routine_file.EVIDENCE
SourceDown = routine_file.SourceDown


class GitHub(routine_file.GitHub):
    def runs(self) -> list[dict]:
        if self.dir is not None:
            return self.fixture("runs.json")
        branch = self.gh("api", f"repos/{self.repo}", "--jq", ".default_branch").strip() or "main"
        flows = self.lines("api", "--paginate", f"repos/{self.repo}/actions/workflows?per_page=100",
                           "--jq", '.workflows[] | select(.state == "active") | {id}')
        jq = ".workflow_runs[] | {name, status, conclusion, head_sha, html_url}"
        out: list[dict] = []
        for flow in flows:  # each workflow's own latest completed run: one busy workflow cannot hide another
            out += self.lines("api", f"repos/{self.repo}/actions/workflows/{flow['id']}/runs?branch={branch}"
                              "&status=completed&per_page=1", "--jq", jq)
        return out

    def incidents(self) -> list[dict]:
        if self.dir is not None:
            return self.fixture("incidents.json")
        from dkify import feedback

        return feedback.incidents()


_finding = routine_file.finding


def from_incidents(incidents: list[dict]) -> list[dict]:
    out = []
    for rec in incidents:
        if rec.get("status", "open") != "open":
            continue
        fp = str(rec.get("fp") or rec.get("fingerprint") or "")
        summary = str(rec.get("summary") or rec.get("exc_type") or "")
        evidence = "\n".join(f"{k}: {rec.get(k) or ''}" for k in ("kind", "command", "exc_type", "frame", "summary"))
        out.append(_finding(f"dkify-incident-{fp[:16]}", "bug",
                            f"dkify {rec.get('kind', 'incident')} in `{rec.get('command') or 'dkify'}`: {summary[:80]}",
                            "incidents", evidence))
    return out


def from_runs(runs: list[dict]) -> list[dict]:
    """The latest completed run of each workflow (runs come newest first); a red one is a finding."""
    seen, out = set(), []
    for run in runs:
        name = run.get("name") or "workflow"
        if run.get("status") != "completed" or name in seen:
            continue
        seen.add(name)
        if run.get("conclusion") in FAILED:
            evidence = f"workflow: {name}\nconclusion: {run['conclusion']}\nhead: {run.get('head_sha') or ''}"
            out.append(_finding(f"ci-red-{name}", "bug", f"`{name}` is red on the default branch", "runs", evidence))
    return out


def gather(gh: GitHub, run: routine.Run) -> tuple[list[dict], list[dict]]:
    """(findings, the issues that carry a triage marker); each source recorded on `run`."""
    findings: list[dict] = []
    issues: list[dict] = []
    for source, read in (("issues", lambda: gh.issues(NAME)), ("incidents", gh.incidents), ("runs", gh.runs)):
        try:
            rows = read()
        except SourceDown as exc:
            run.sources.append({"name": source, "status": "unavailable", "detail": str(exc)})
            findings.append(routine_file.unavailable(NAME, source, exc))
            continue
        run.sources.append({"name": source, "status": "ok", "detail": f"{len(rows)} read"})
        if source == "issues":
            issues = rows
        elif source == "incidents":
            findings += from_incidents(rows)
        else:
            findings += from_runs(rows)
    return routine_file.unique(findings), issues


def body(finding: dict) -> str:
    return routine_file.body(NAME, finding)


def reconcile(findings: list[dict], issues: list[dict]) -> list[dict]:
    return routine_file.reconcile(NAME, findings, issues)


def run_triage(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    gh = GitHub(project, repo, source_dir)

    def work(run: routine.Run) -> None:
        findings, issues = gather(gh, run)
        routine_file.file(run, gh, findings, issues)

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_triage(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)
