"""dk-routine-triage's deterministic core (dk#719): gather findings, reconcile them against marked issues, apply.

One cause has one issue. Each finding is keyed by its cause; the issue carries `<!-- dk-routine:triage:<cause> -->`
and `<!-- dk-evidence:<fingerprint> -->`. On the next run, for each finding:

- no issue with its marker → create one;
- an open issue with the same fingerprint → nothing;
- an open issue with another fingerprint → one comment with the new evidence, and the body's fingerprint updated;
- a closed issue (completed) → reopen it as a regression, with a comment, and the fingerprint updated;
- a closed issue a person closed as not planned → nothing.

So a second run on the same facts writes nothing (the dk#719 exit). Sources: the repository's issues that carry a
triage marker, dkify's own open incidents (`dkify feedback`), and the latest run of each workflow on the default
branch. A source that does not answer is recorded `unavailable` and becomes a finding of class `unknown` whose
evidence is stable (the source and its error class), so a source that stays down is filed once.

GitHub is reached only through `gh` (`proc.run`, an argv list); `--from DIR` reads `issues.json`, `incidents.json`
and `runs.json` instead and applies writes to `issues.json`, so tests see a GitHub that remembers. Everything
gathered is redacted before it is recorded or written. [NOLOG] [SECRT] [NSHLL]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from dkify import emit, routine

NAME = "triage"
FAILED = ("failure", "timed_out", "startup_failure")
EVIDENCE = re.compile(r"<!-- dk-evidence:([0-9a-f]{16}) -->")


class SourceDown(Exception):
    """A source did not answer; its class name is the stable evidence."""


# --- GitHub, or a fixture directory -----------------------------------------------------------------------------

class GitHub:
    def __init__(self, project: Path, repo: str, source_dir: Path | None) -> None:
        self.project, self.repo, self.dir = project, repo, source_dir

    def _gh(self, *args: str) -> str:
        from dkify import proc

        try:
            code, out, _err, timed_out = proc.run(["gh", *args], cwd=self.project, timeout=120)
        except OSError as exc:
            raise SourceDown("gh-missing") from exc
        if timed_out:
            raise SourceDown("gh-timeout")
        if code != 0:
            raise SourceDown("gh-failed")
        return out.decode("utf-8", "replace")

    def _fixture(self, name: str) -> list:
        path = self.dir / name
        if not path.is_file():
            raise SourceDown("fixture-missing")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise SourceDown("fixture-unreadable") from exc

    def issues(self) -> list[dict]:
        if self.dir is not None:
            return self._fixture("issues.json")
        jq = ('.[] | select(.pull_request == null) | select((.body // "") | contains("<!-- dk-routine:' + NAME
              + ':")) | {number, state, state_reason, title, body}')
        out = self._gh("api", "--paginate", f"repos/{self.repo}/issues?state=all&per_page=100", "--jq", jq)
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    def runs(self) -> list[dict]:
        if self.dir is not None:
            return self._fixture("runs.json")
        branch = self._gh("api", f"repos/{self.repo}", "--jq", ".default_branch").strip() or "main"
        jq = ".workflow_runs[] | {name, status, conclusion, head_sha, html_url}"
        out = self._gh("api", f"repos/{self.repo}/actions/runs?branch={branch}&per_page=50", "--jq", jq)
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    def incidents(self) -> list[dict]:
        if self.dir is not None:
            return self._fixture("incidents.json")
        from dkify import feedback

        return feedback.incidents()

    # writes ---------------------------------------------------------------------------------------------------

    def _save(self, issues: list[dict]) -> None:
        path = self.dir / "issues.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(issues, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(path)

    def apply(self, action: dict) -> str:
        """Do one planned action; returns the target (the new issue's number for a create)."""
        kind, number = action["kind"], action.get("number")
        if self.dir is not None:
            issues = self._fixture("issues.json")
            if kind == "issue.create":
                number = max((i["number"] for i in issues), default=0) + 1
                issues.append({"number": number, "state": "open", "state_reason": None, "title": action["title"],
                               "body": action["body"], "comments": []})
            else:
                issue = next(i for i in issues if i["number"] == number)
                if kind == "issue.comment":
                    issue.setdefault("comments", []).append(action["body"])
                elif kind == "issue.update":
                    issue["body"] = action["body"]
                elif kind == "issue.reopen":
                    issue["state"], issue["state_reason"] = "open", "reopened"
            self._save(issues)
            return str(number)
        if kind == "issue.create":
            out = self._gh("api", f"repos/{self.repo}/issues", "-f", f"title={action['title']}",
                           "-f", f"body={action['body']}", "--jq", ".number")
            return out.strip()
        if kind == "issue.comment":
            self._gh("api", f"repos/{self.repo}/issues/{number}/comments", "-f", f"body={action['body']}")
        elif kind == "issue.update":
            self._gh("api", "-X", "PATCH", f"repos/{self.repo}/issues/{number}", "-f", f"body={action['body']}")
        elif kind == "issue.reopen":
            self._gh("api", "-X", "PATCH", f"repos/{self.repo}/issues/{number}", "-f", "state=open")
        return str(number)


# --- gather -----------------------------------------------------------------------------------------------------

def _finding(cause: str, klass: str, title: str, source: str, evidence: str) -> dict:
    return {"cause": routine.cause_key(cause), "class": klass, "title": routine.redact(title), "source": source,
            "evidence": routine.redact(evidence), "fingerprint": routine.fingerprint(evidence)}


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
    for source, read in (("issues", gh.issues), ("incidents", gh.incidents), ("runs", gh.runs)):
        try:
            rows = read()
        except SourceDown as exc:
            run.sources.append({"name": source, "status": "unavailable", "detail": str(exc)})
            findings.append(_finding(f"source-unavailable-{source}", "unknown",
                                     f"dk-routine-triage could not read its `{source}` source", source,
                                     f"source: {source}\nerror: {exc}"))
            continue
        run.sources.append({"name": source, "status": "ok", "detail": f"{len(rows)} read"})
        if source == "issues":
            issues = rows
        elif source == "incidents":
            findings += from_incidents(rows)
        else:
            findings += from_runs(rows)
    unique: dict[str, dict] = {}
    for f in findings:
        unique.setdefault(f["cause"], f)
    return list(unique.values()), issues


# --- reconcile --------------------------------------------------------------------------------------------------

def body(finding: dict) -> str:
    return "\n".join([
        f"**Cause:** `{finding['cause']}` · **Class:** {finding['class']} · **Source:** {finding['source']}", "",
        "```", finding["evidence"], "```", "",
        "Filed by `dk-routine-triage` (dk#719): one issue per cause; a later run comments only when the evidence "
        "changes.", "",
        routine.marker(NAME, finding["cause"]),
        f"<!-- dk-evidence:{finding['fingerprint']} -->",
    ])


def _with_fingerprint(text: str, fp: str) -> str:
    text = text or ""
    if EVIDENCE.search(text):
        return EVIDENCE.sub(f"<!-- dk-evidence:{fp} -->", text, count=1)
    return text.rstrip() + f"\n<!-- dk-evidence:{fp} -->\n"


def _by_cause(issues: list[dict]) -> dict[str, dict]:
    """The issue for each triage cause: an open one first, else the highest-numbered closed one."""
    out: dict[str, dict] = {}
    for issue in sorted(issues, key=lambda i: (i.get("state") == "open", i.get("number", 0))):
        for name, cause in routine.markers_in(issue.get("body") or ""):
            if name == NAME:
                out[cause] = issue
    return out


def reconcile(findings: list[dict], issues: list[dict]) -> list[dict]:
    """The writes that bring the tracker in line with the findings. Pure: no I/O."""
    index, plan = _by_cause(issues), []
    for f in findings:
        issue = index.get(f["cause"])
        if issue is None:
            plan.append({"kind": "issue.create", "cause": f["cause"], "title": f["title"], "body": body(f)})
            continue
        number, have = issue["number"], (EVIDENCE.search(issue.get("body") or "") or [None, None])[1]
        if issue.get("state") == "open":
            if have == f["fingerprint"]:
                continue
            note = f"New evidence for `{f['cause']}`:\n\n```\n{f['evidence']}\n```"
            plan.append({"kind": "issue.comment", "cause": f["cause"], "number": number, "body": note})
        elif issue.get("state_reason") == "not_planned":
            continue
        else:
            plan.append({"kind": "issue.reopen", "cause": f["cause"], "number": number})
            plan.append({"kind": "issue.comment", "cause": f["cause"], "number": number,
                         "body": f"Regression: `{f['cause']}` is found again.\n\n```\n{f['evidence']}\n```"})
        plan.append({"kind": "issue.update", "cause": f["cause"], "number": number,
                     "body": _with_fingerprint(issue.get("body") or "", f["fingerprint"])})
    return plan


# --- run --------------------------------------------------------------------------------------------------------

def run_triage(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    run = routine.begin(project, NAME, dry_run=dry_run, repo=repo)
    try:
        gh = GitHub(project, repo, source_dir)
        findings, issues = gather(gh, run)
        for f in findings:
            routine.append_finding(run, f["cause"], f["class"], f["title"], f["source"], f["evidence"])
        for action in reconcile(findings, issues):
            target = str(action.get("number", "new"))
            if routine.check_action(run, action["kind"]) or dry_run:
                routine.append_action(run, action["kind"], target, action["cause"])
                continue
            try:
                target = gh.apply(action)
            except SourceDown as exc:
                routine.append_action(run, action["kind"], target, action["cause"], "failed", str(exc))
            else:
                routine.append_action(run, action["kind"], target, action["cause"])
        routine.save(project, run)
    except BaseException:
        routine.close(project, run, "abandoned", "triage stopped before it finished")
        raise
    return routine.close(project, run, "finished")


def _repo_of(project: Path, given: str | None) -> str:
    if given:
        return given
    return routine._repo(project)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_triage(project, _repo_of(project, args.repo), source_dir, args.dry_run)
    bad = [a for a in run.actions if a["outcome"] in ("failed", "refused")]
    emit.result(run.record(), routine._human(run))
    return 1 if bad else 0
