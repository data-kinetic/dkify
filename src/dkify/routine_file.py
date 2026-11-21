"""How every routine files (dk#719, dk#722): one issue per cause, keyed by the routine's own marker.

Each issue carries `<!-- dk-routine:<name>:<cause> -->` and `<!-- dk-evidence:<fingerprint> -->`. For each finding:
no issue → create; open with the same fingerprint → nothing; open with another → one comment and the fingerprint
updated; closed as completed → reopen as a regression, with a comment, and the fingerprint updated; closed as not
planned → nothing. A second run on the same facts writes nothing.

`GitHub` is the only door: `gh` through `proc.run` (an argv list), or a fixture directory whose JSON files stand in
for GitHub and remember writes (`issues.json`), so tests see a tracker that answers twice. [NSHLL] [NOLOG]
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from dkify import routine

EVIDENCE = re.compile(r"<!-- dk-evidence:([0-9a-f]{16}) -->")


class SourceDown(Exception):
    """A source did not answer; the message is a stable error class (gh-missing, gh-failed, …), never output."""


class GitHub:
    def __init__(self, project: Path, repo: str, source_dir: Path | None) -> None:
        self.project, self.repo, self.dir = project, repo, source_dir

    def gh(self, *args: str, timeout: float = 120) -> str:
        from dkify import proc

        try:
            code, out, _err, timed_out = proc.run(["gh", *args], cwd=self.project, timeout=timeout)
        except OSError as exc:
            raise SourceDown("gh-missing") from exc
        if timed_out:
            raise SourceDown("gh-timeout")
        if code != 0:
            raise SourceDown("gh-failed")
        return out.decode("utf-8", "replace")

    def lines(self, *args: str) -> list[dict]:
        """`gh api … --jq` output, one JSON object per line."""
        return [json.loads(line) for line in self.gh(*args).splitlines() if line.strip()]

    def fixture(self, name: str) -> object:
        path = self.dir / name
        if not path.is_file():
            raise SourceDown("fixture-missing")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise SourceDown("fixture-unreadable") from exc

    def save_fixture(self, name: str, value: object) -> None:
        path = self.dir / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(path)

    def issues(self, name: str) -> list[dict]:
        """Issues (not PRs) whose body carries `name`'s marker."""
        if self.dir is not None:
            return [i for i in self.fixture("issues.json") if f"<!-- dk-routine:{name}:" in (i.get("body") or "")]
        jq = ('.[] | select(.pull_request == null) | select((.body // "") | contains("<!-- dk-routine:' + name
              + ':")) | {number, state, state_reason, title, body}')
        return self.lines("api", "--paginate", f"repos/{self.repo}/issues?state=all&per_page=100", "--jq", jq)

    def apply(self, action: dict) -> str:
        """Do one issue action; returns the target (the new issue's number for a create)."""
        kind, number = action["kind"], action.get("number")
        if self.dir is not None:
            issues = self.fixture("issues.json")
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
            self.save_fixture("issues.json", issues)
            return str(number)
        if kind == "issue.create":
            return self.gh("api", f"repos/{self.repo}/issues", "-f", f"title={action['title']}",
                           "-f", f"body={action['body']}", "--jq", ".number").strip()
        if kind == "issue.comment":
            self.gh("api", f"repos/{self.repo}/issues/{number}/comments", "-f", f"body={action['body']}")
        elif kind == "issue.update":
            self.gh("api", "-X", "PATCH", f"repos/{self.repo}/issues/{number}", "-f", f"body={action['body']}")
        elif kind == "issue.reopen":
            self.gh("api", "-X", "PATCH", f"repos/{self.repo}/issues/{number}", "-f", "state=open")
        return str(number)


def finding(cause: str, klass: str, title: str, source: str, evidence: str) -> dict:
    return {"cause": routine.cause_key(cause), "class": klass, "title": routine.redact(title), "source": source,
            "evidence": routine.redact(evidence), "fingerprint": routine.fingerprint(evidence)}


def unavailable(name: str, source: str, exc: Exception) -> dict:
    return finding(f"source-unavailable-{source}", "unknown", f"dk-routine-{name} could not read its `{source}` source",
                   source, f"source: {source}\nerror: {exc}")


def body(name: str, f: dict) -> str:
    return "\n".join([
        f"**Cause:** `{f['cause']}` · **Class:** {f['class']} · **Source:** {f['source']}", "",
        "```", f["evidence"], "```", "",
        f"Filed by `dk-routine-{name}` (dk#718): one issue per cause; a later run comments only when the evidence "
        "changes.", "",
        routine.marker(name, f["cause"]),
        f"<!-- dk-evidence:{f['fingerprint']} -->",
    ])


def _with_fingerprint(text: str, fp: str) -> str:
    text = text or ""
    if EVIDENCE.search(text):
        return EVIDENCE.sub(f"<!-- dk-evidence:{fp} -->", text, count=1)
    return text.rstrip() + f"\n<!-- dk-evidence:{fp} -->\n"


def by_cause(name: str, issues: list[dict]) -> dict[str, dict]:
    """The issue for each of `name`'s causes: an open one first, else the highest-numbered closed one."""
    out: dict[str, dict] = {}
    for issue in sorted(issues, key=lambda i: (i.get("state") == "open", i.get("number", 0))):
        for marked, cause in routine.markers_in(issue.get("body") or ""):
            if marked == name:
                out[cause] = issue
    return out


def reconcile(name: str, findings: list[dict], issues: list[dict]) -> list[dict]:
    """The writes that bring the tracker in line with the findings. Pure: no I/O."""
    index, plan = by_cause(name, issues), []
    for f in findings:
        issue = index.get(f["cause"])
        if issue is None:
            plan.append({"kind": "issue.create", "cause": f["cause"], "title": f["title"], "body": body(name, f)})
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


def unique(findings: list[dict]) -> list[dict]:
    seen: dict[str, dict] = {}
    for f in findings:
        seen.setdefault(f["cause"], f)
    return list(seen.values())


def apply_plan(run: routine.Run, tracker: GitHub, plan: list[dict]) -> None:
    """Record and (unless dry, refused or failed) do each planned action on `run`.

    A cause's actions run in order (reopen, comment, then the fingerprint update last). After one fails, the rest of
    that cause's are recorded `failed` and not attempted: the fingerprint only moves once everything before it
    landed, so the next run retries what is missing. (If only the final update fails, the next run repeats one
    comment: bounded, and it converges on the next success.)"""
    broken: set[str] = set()
    for action in plan:
        target = str(action.get("number", "new"))
        if routine.check_action(run, action["kind"]) or run.dry_run:
            routine.append_action(run, action["kind"], target, action["cause"])
            continue
        if action["cause"] in broken:
            routine.append_action(run, action["kind"], target, action["cause"], "failed", "earlier-action-failed")
            continue
        try:
            target = tracker.apply(action)
        except SourceDown as exc:
            broken.add(action["cause"])
            routine.append_action(run, action["kind"], target, action["cause"], "failed", str(exc))
        else:
            routine.append_action(run, action["kind"], target, action["cause"])


def file(run: routine.Run, tracker: GitHub, findings: list[dict], issues: list[dict]) -> None:
    """Record each finding on `run`, then reconcile and apply under `run.routine`'s marker."""
    findings = unique(findings)
    for f in findings:
        routine.append_finding(run, f["cause"], f["class"], f["title"], f["source"], f["evidence"])
    apply_plan(run, tracker, reconcile(run.routine, findings, issues))


def file_read(run: routine.Run, tracker: GitHub, findings: list[dict]) -> None:
    """Read `run.routine`'s issues, then file. If they cannot be read, record the findings and write nothing:
    a tracker that is not read cannot be told apart from an empty one, and creating would duplicate."""
    try:
        issues = tracker.issues(run.routine)
    except SourceDown as exc:
        run.sources.append({"name": "issues", "status": "unavailable", "detail": str(exc)})
        for f in unique(findings):
            routine.append_finding(run, f["cause"], f["class"], f["title"], f["source"], f["evidence"])
        return
    run.sources.append({"name": "issues", "status": "ok", "detail": f"{len(issues)} read"})
    file(run, tracker, findings, issues)


def run_routine(project: Path, name: str, repo: str, work, dry_run: bool = False,
                tier: str | None = None) -> routine.Run:
    """Begin `name`, call `work(run)`, save; finish it, or abandon it if `work` raised."""
    run = routine.begin(project, name, tier=tier, dry_run=dry_run, repo=repo)
    try:
        work(run)
        routine.save(project, run)
    except BaseException:
        routine.close(project, run, "abandoned", f"dk-routine-{name} stopped before it finished")
        raise
    return routine.close(project, run, "finished")


def exit_code(run: routine.Run) -> int:
    return 1 if any(a["outcome"] in ("failed", "refused") for a in run.actions) else 0
