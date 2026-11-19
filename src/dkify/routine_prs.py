"""dk-routine-prs (dk#722): classify every open PR, arm the green ones, nudge the cancelled ones, name the stale.

Classes (from dk-home's `scripts/loop/prs.py`): `draft`; `dirty` (GitHub says it conflicts); `unknown` (no checks,
or some still running); `green` (every check passed, skipped or neutral); `blocked-cancelled` (the only failures are
cancellations); `blocked-other`.

- **Arm** a non-draft `green` PR that is not armed yet, and only when its base's ruleset (read, never assumed) has a
  merge queue and a workflow in the checkout listens to `merge_group`. A queue nobody's CI listens to is one finding
  (`merge-group-missing-<base>`), and nothing is armed on that base.
- **Update the branch** of a `blocked-cancelled` PR at most once per head: the routine's last finished run says
  whether it already asked for that head.
- **Stale** (non-draft, no update for two days) and **dirty** PRs are one issue each per repo, filed through
  `routine_file`, so a second run on the same facts writes nothing.

`--from DIR` reads `prs.json` (each PR with `checks` and `mergeable_state`), `rules.json` ({base: [rule types]}) and
`issues.json`, and remembers arming and updates in `prs.json`. [NSHLL] [NOLOG]
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

from dkify import emit, routine, routine_file

NAME = "prs"
PASSED = ("success", "skipped", "neutral")
STALE_S = 2 * 24 * 3600
SourceDown = routine_file.SourceDown


class GitHub(routine_file.GitHub):
    def prs(self) -> list[dict]:
        if self.dir is not None:
            return self.fixture("prs.json")
        jq = (".[] | {number, draft, title, updated_at, head_sha: .head.sha, base: .base.ref, "
              "auto_merge: (.auto_merge != null)}")
        prs = self.lines("api", "--paginate", f"repos/{self.repo}/pulls?state=open&per_page=100", "--jq", jq)
        for pr in prs:
            pr["mergeable_state"] = self.gh("api", f"repos/{self.repo}/pulls/{pr['number']}",
                                            "--jq", ".mergeable_state").strip()
            pr["checks"] = self.lines("api", f"repos/{self.repo}/commits/{pr['head_sha']}/check-runs?per_page=100",
                                      "--jq", ".check_runs[] | {name, status, conclusion}")
        return prs

    def rules(self, base: str) -> list[str]:
        if self.dir is not None:
            return list(self.fixture("rules.json").get(base, []))
        return [r["type"] for r in self.lines("api", f"repos/{self.repo}/rules/branches/{base}", "--jq", ".[]")]

    def act(self, action: dict) -> str:
        number, sha = action["number"], action.get("head_sha", "")
        if self.dir is not None:
            prs = self.fixture("prs.json")
            pr = next(p for p in prs if p["number"] == number)
            if action["kind"] == "pr.arm":
                pr["auto_merge"] = True
            else:
                pr["updates"] = pr.get("updates", 0) + 1
            self.save_fixture("prs.json", prs)
        elif action["kind"] == "pr.arm":
            self.gh("pr", "merge", str(number), "--auto", "--repo", self.repo)
        else:
            self.gh("api", "-X", "PUT", f"repos/{self.repo}/pulls/{number}/update-branch", "-f",
                    f"expected_head_sha={sha}")
        return f"{number}@{sha}"


def classify(pr: dict) -> str:
    if pr.get("draft"):
        return "draft"
    if pr.get("mergeable_state") == "dirty":
        return "dirty"
    checks = pr.get("checks") or []
    if not checks or any(c.get("status") != "completed" for c in checks):
        return "unknown"
    failed = [c for c in checks if c.get("conclusion") not in PASSED]
    if not failed:
        return "green"
    return "blocked-cancelled" if all(c.get("conclusion") == "cancelled" for c in failed) else "blocked-other"


def listens_to_merge_group(project: Path) -> bool:
    flows = project / ".github" / "workflows"
    pattern = re.compile(r"^\s*merge_group\s*:", re.M)
    return any(pattern.search(p.read_text(encoding="utf-8", errors="replace"))
               for p in (*flows.glob("*.yml"), *flows.glob("*.yaml")))


def _age(pr: dict, now: float) -> float:
    stamp = pr.get("updated_at") or ""
    import calendar

    try:
        return now - calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


def plan(prs: list[dict], queue: dict[str, bool], listening: bool, asked: set[str], now: float
         ) -> tuple[list[dict], list[dict], dict[int, str]]:
    """(PR actions, findings, class by PR) from the facts. Pure."""
    actions, findings, classes = [], [], {}
    stale, dirty, missing = [], [], set()
    for pr in sorted(prs, key=lambda p: p["number"]):
        klass = classes[pr["number"]] = classify(pr)
        if klass == "dirty":
            dirty.append(pr)
        if not pr.get("draft") and _age(pr, now) >= STALE_S:
            stale.append(pr)
        if klass == "green" and not pr.get("auto_merge"):
            if not queue.get(pr["base"]):
                continue  # no merge queue on this base: no merge path for the routine to arm
            if not listening:
                missing.add(pr["base"])
                continue
            actions.append({"kind": "pr.arm", "number": pr["number"], "head_sha": pr.get("head_sha", ""),
                            "cause": f"arm-{pr['number']}"})
        elif klass == "blocked-cancelled" and f"{pr['number']}@{pr.get('head_sha', '')}" not in asked:
            actions.append({"kind": "pr.update-branch", "number": pr["number"], "head_sha": pr.get("head_sha", ""),
                            "cause": f"update-{pr['number']}"})
    for base in sorted(missing):
        findings.append(routine_file.finding(
            f"merge-group-missing-{base}", "bug", f"`{base}` has a merge queue but no workflow listens to merge_group",
            "rules", f"base: {base}\nrule: merge_queue\nworkflows: none with merge_group"))
    for cause, rows, what in (("stale-prs", stale, "stale (no update for two days)"), ("dirty-prs", dirty, "dirty")):
        if rows:
            listing = "\n".join(f"#{p['number']} {p.get('title', '')}" for p in rows)
            findings.append(routine_file.finding(cause, "improve", f"{len(rows)} open PR(s) are {what}", "prs",
                                                 listing))
    return actions, findings, classes


def run_prs(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False,
            now: float | None = None) -> routine.Run:
    gh = GitHub(project, repo, source_dir)
    asked = _carry(project)
    now = time.time() if now is None else now

    def work(run: routine.Run) -> None:
        try:
            prs = gh.prs()
        except SourceDown as exc:
            run.sources.append({"name": "prs", "status": "unavailable", "detail": str(exc)})
            routine_file.file(run, gh, [routine_file.unavailable(NAME, "prs", exc)], _issues(gh, run))
            return
        run.sources.append({"name": "prs", "status": "ok", "detail": f"{len(prs)} open"})
        queue, findings = {}, []
        for base in sorted({p["base"] for p in prs}):
            try:
                queue[base] = "merge_queue" in gh.rules(base)
            except SourceDown as exc:
                run.sources.append({"name": f"rules:{base}", "status": "unavailable", "detail": str(exc)})
                findings.append(routine_file.unavailable(NAME, "rules", exc))
                queue[base] = False  # unread: arm nothing on it
        actions, found, _ = plan(prs, queue, listens_to_merge_group(project), asked, now)
        for action in actions:
            target = f"{action['number']}@{action['head_sha']}"
            if routine.check_action(run, action["kind"]) or run.dry_run:
                routine.append_action(run, action["kind"], target, action["cause"])
                continue
            try:
                gh.act(action)
            except SourceDown as exc:
                routine.append_action(run, action["kind"], target, action["cause"], "failed", str(exc))
            else:
                routine.append_action(run, action["kind"], target, action["cause"])
        routine_file.file(run, gh, findings + found, _issues(gh, run))

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def _issues(gh: GitHub, run: routine.Run) -> list[dict]:
    try:
        rows = gh.issues(NAME)
    except SourceDown as exc:
        run.sources.append({"name": "issues", "status": "unavailable", "detail": str(exc)})
        return []
    run.sources.append({"name": "issues", "status": "ok", "detail": f"{len(rows)} read"})
    return rows


def _carry(project: Path) -> set[str]:
    """Every `pr.update-branch` target any finished real run already did: once per head, ever."""
    d = routine.store(project) / NAME
    done: set[str] = set()
    for path in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            run = routine.Run.load(path)
        except routine.RoutineError:
            continue
        done |= {a["target"] for a in run.actions if a["kind"] == "pr.update-branch" and a["outcome"] == "done"}
    return done


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_prs(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)
