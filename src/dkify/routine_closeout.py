"""dk#722 / feature 893: the closeout names work that exists outside the record, and proves what it does not.

One run reads four kinds of source — the tree and its refs, the intents, the tracker, the declared pins — and appends
one finding per unaccounted unit. It writes nothing but marked issues, and only when the run is raised to the routine's
`file` ceiling; every other action belongs to the owner verb named on the finding's line.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from dkify import emit, intent_sweep, routine, routine_file, routine_sweep, runlog, state, tasks

NAME = "closeout"

#: The verb that owns the change each class of finding implies. The closeout never substitutes for it.
OWNERS = {
    "row": "dkify stage close",
    "intent": "dkify intent sweep",
    "ref": "dkify routine sweep",
    "worktree": "a person",
    "issue": "a person",
    "pin": "the promoter",
}

#: A unit of work the record does not account for: what it is, where, and which verb closes it.
@dataclass(frozen=True)
class Item:
    kind: str
    unit: str
    klass: str
    proof: str

    @property
    def owner(self) -> str:
        return OWNERS.get(self.kind, "a person")

    @property
    def cause(self) -> str:
        return routine.cause_key(f"{self.kind}-{self.klass}")

    @property
    def finding_class(self) -> str:
        """Record drift is an improvement to our own bookkeeping; work at risk is a bug."""
        return "improve" if self.kind in ("row", "intent", "pin") else "bug"

    def line(self) -> str:
        return f"{self.kind} {self.unit}: {self.klass} — {self.proof} → {self.owner}"


def record(run: routine.Run, items: list[Item]) -> None:
    """Append one finding per item; `dk.routine-run.v1` is the report, so a second run can be compared with it."""
    for item in items:
        routine.append_finding(run, item.cause, item.finding_class, f"{item.kind} {item.unit}: {item.klass}",
                               item.kind, f"unit: {item.unit}\nclass: {item.klass}\nproof: {item.proof}")


def human(run: routine.Run, items: list[Item]) -> str:
    head = f"closeout {run.run_id} [{run.tier}{', dry run' if run.dry_run else ''}] {run.state}: " \
           f"{len(run.sources)} source(s), {len(items)} unaccounted"
    return "\n".join([head, *(f"  {item.line()}" for item in items)])


def exit_code(run: routine.Run, items: list[Item]) -> int:
    """1 when a source did not answer or a unit is unaccounted; 0 only when every source answered and none is."""
    if any(source.get("status") == "unavailable" for source in run.sources):
        return 1
    return 1 if items else 0


def rows(project: Path, default: str) -> list[Item]:
    """Every row the default branch does not account for, in four classes, each with its proof.

    A tick is checked against the branch too: a ticked row whose attempt commit is known and absent from the branch is
    the record running ahead of the refs, which the fold alone cannot say (a tick wins over git)."""
    ref = f"origin/{default}"
    items: list[Item] = []
    root = project / ".dk" / "specs"
    if not root.is_dir():
        return items
    for feature_dir in sorted(p for p in root.glob("*") if (p / "tasks.md").is_file()):
        feature = feature_dir.name
        taskfile = tasks.parse(feature_dir / "tasks.md")
        latest = runlog.latest_by_task(project, feature)
        view = state.fold(feature, taskfile, latest,
                          lambda commits: state.commits_in(project, ref, commits),
                          lambda commits: state.commits_unreachable(project, commits))
        ticked: dict[str, str] = {}
        for row in taskfile.rows:
            commit = str((latest.get(row.id) or {}).get("commit") or "").strip()
            if row.done and commit:
                ticked[row.id] = commit
        in_ref = state.commits_in(project, ref, ticked.values()) if ticked else set()
        for tid, ts in view.tasks.items():
            unit = f"{feature}/{tid}"
            sha = str((ts.attempt or {}).get("commit") or "").strip()
            if ts.row.done:
                if tid in ticked and sha not in in_ref:
                    items.append(Item("row", unit, "record-ahead-of-refs",
                                      f"ticked, but commit {sha[:12]} is not in {ref}"))
                continue
            if ts.state == state.LANDED:
                proof = f"commit {sha[:12]} is in {ref}" if sha else (ts.reasons or ["recorded merged"])[0]
                items.append(Item("row", unit, "landed-but-unticked", proof))
            elif any("unreachable" in reason for reason in ts.reasons):
                items.append(Item("row", unit, "stranded", "; ".join(ts.reasons)))
            elif ts.state == state.AWAITING:
                items.append(Item("row", unit, "awaiting-ref",
                                  f"commit {sha[:12] or '?'} is not in {ref}; waiting to merge"))
    return items


def _tree_names(project: Path) -> set[str]:
    """Every branch or feature name an intent or a feature directory already claims."""
    names = {path.name for path in (project / ".dk" / "specs").glob("*")}
    root = project / ".dk" / "intents"
    for path in sorted(root.glob("*.md")) if root.is_dir() else []:
        names |= set(re.findall(r"\b[0-9]{3}-[a-z0-9][a-z0-9-]*\b",
                                path.read_text(encoding="utf-8", errors="replace")))
    return names


def refs(project: Path, default: str, heads: set[str]) -> list[Item]:
    """Remote branches and worktrees that hold work; nothing is deleted, pruned or reset here."""
    items: list[Item] = []
    named = _tree_names(project)
    worktree_branches = routine_sweep.worktree_branches(project)
    for branch in routine_sweep.remote_branches(project):
        if branch == default or branch.startswith("gh-readonly-queue/"):
            continue
        if branch in heads:
            items.append(Item("ref", branch, "open-pr", "an open pull request holds it"))
        elif branch in worktree_branches:
            items.append(Item("ref", branch, "worktree", "a worktree holds it"))
        elif routine_sweep.contained(project, branch, default):
            items.append(Item("ref", branch, "sweepable",
                              f"merge-base says origin/{default} contains it; no pull request, no worktree"))
        elif branch not in named:
            items.append(Item("ref", branch, "unnamed", f"origin/{default} does not contain it, and nothing names it"))
        else:
            items.append(Item("ref", branch, "unmerged", f"origin/{default} does not contain it"))
    code, out = routine_sweep._git(project, "worktree", "list", "--porcelain")
    for block in out.split("\n\n") if code == 0 else []:
        path = next((line.removeprefix("worktree ") for line in block.splitlines()
                     if line.startswith("worktree ")), "")
        branch = next((line.removeprefix("branch refs/heads/") for line in block.splitlines()
                       if line.startswith("branch ")), "")
        if not path or Path(path).resolve() == project.resolve():
            continue
        clean, status = routine_sweep._git(Path(path), "status", "--porcelain")
        if clean == 0 and status.strip():
            unclaimed = "" if branch and branch in named else "; no intent or feature names it"
            items.append(Item("worktree", Path(path).name, "dirty",
                              f"{len(status.splitlines())} uncommitted file(s) on {branch or 'a detached head'}"
                              f"{unclaimed}"))
    return items


def _named_issues(project: Path) -> set[int]:
    """Issue numbers an intent or a feature already claims, by `#N` or `/issues/N`."""
    named: set[int] = set()
    for root in (project / ".dk" / "intents", project / ".dk" / "specs"):
        for path in root.rglob("*.md") if root.is_dir() else []:
            named |= {int(match) for match in re.findall(r"(?:#|/issues/)([0-9]{1,6})\b",
                                                         path.read_text(encoding="utf-8", errors="replace"))}
    return named


def open_issues(project: Path, tracker: routine_file.GitHub) -> tuple[list[Item], int]:
    """Open issues no intent or feature names and no routine already tracks: work whose only home is an issue."""
    if tracker.dir is not None:
        rows = tracker.fixture("open-issues.json")
    else:
        rows = tracker.lines("api", "--paginate", f"repos/{tracker.repo}/issues?state=open&per_page=100", "--jq",
                             ".[] | select(.pull_request == null) | {number, title, body}")
    named = _named_issues(project)
    items = [Item("issue", f"#{row['number']}", "unnamed",
                  f"open, {str(row.get('title') or '').strip()[:80]!r}; no intent or feature names it")
             for row in rows
             if row.get("number") not in named and "<!-- dk-routine:" not in (row.get("body") or "")]
    return items, len(rows)


def pins(project: Path, images: dict[str, str]) -> list[Item]:
    """Declared prd digests no published verdict names *for that component* on a default-branch ancestor."""
    items: list[Item] = []
    for name, component, digest in _declared_pins(project):
        value = str(images.get(component) or "")
        if not (value.startswith(name + "@") and value.endswith("@" + digest)):
            items.append(Item("pin", name, "ungraded",
                              f"{component}: {digest[:19]}… is not named by the verdict for origin's history"))
    return items


def _declared_pins(project: Path) -> list[tuple[str, str, str]]:
    """`(repository, component, digest)` — the component is the verdict's key for that image."""
    path = project / "k8s" / "overlays" / "prd" / "kustomization.yaml"
    if not path.is_file():
        return []
    import yaml

    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    by_repository = _app_images(project)
    out: list[tuple[str, str, str]] = []
    for row in doc.get("images") or []:
        digest = str(row.get("digest") or "")
        name = str(row.get("name") or "image")
        if digest.startswith("sha256:"):
            repository = str(row.get("newName") or name)
            component = (by_repository.get(repository)
                         or (name if "/" not in name else name.rsplit("/", 1)[-1] or "image"))
            out.append((repository, component, digest))
    return out


def _app_images(project: Path) -> dict[str, str]:
    """`.dk/app.toml`'s `[images]` as repository -> component: the keys a verdict names an image by."""
    path = project / ".dk" / "app.toml"
    if not path.is_file():
        return {}
    import tomllib

    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError):
        return {}
    return {str(repository): str(component) for component, repository in (doc.get("images") or {}).items()}


def verdict_images(tracker: routine_file.GitHub) -> tuple[dict[str, str], str]:
    """The `images` map of the newest published `verdict-<sha>` artifact and its commit; SourceDown when none answers."""
    if tracker.dir is not None:
        doc = tracker.fixture("verdict.json")
        return dict(doc.get("images") or {}), str(doc.get("commit") or "")
    import json
    import subprocess
    import tempfile
    import zipfile

    listing = json.loads(tracker.gh("api", f"repos/{tracker.repo}/actions/artifacts?per_page=100"))
    artifacts = [a for a in listing.get("artifacts") or [] if str(a.get("name") or "").startswith("verdict-")]
    if not artifacts:
        raise routine_file.SourceDown("no-verdict-artifact")
    newest = max(artifacts, key=lambda a: int(a.get("id") or 0))
    commit = str((newest.get("workflow_run") or {}).get("head_sha") or "")
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "artifact.zip"
        done = subprocess.run(["gh", "api", f"repos/{tracker.repo}/actions/artifacts/{newest['id']}/zip"],
                              cwd=tracker.project, capture_output=True, timeout=120)
        if done.returncode:
            raise routine_file.SourceDown("verdict-download-failed")
        bundle.write_bytes(done.stdout)
        try:
            with zipfile.ZipFile(bundle) as archive:
                member = next(n for n in archive.namelist() if n.endswith("verdict.json"))
                doc = json.loads(archive.read(member).decode("utf-8"))
        except (zipfile.BadZipFile, StopIteration, ValueError) as exc:
            raise routine_file.SourceDown("verdict-unreadable") from exc
    return dict(doc.get("images") or {}), commit


def intents(project: Path) -> list[Item]:
    """Every intent whose file lags what the tree and refs derive. The derive runs dry; the file is never written."""
    report = intent_sweep.sweep(project, dry_run=True)
    return [Item("intent", row.id, f"{row.status}-to-{row.derived}", "; ".join(row.evidence) or row.derived)
            for row in report.changes]


#: Classes whose work is at risk, so a marked issue is warranted. A sweepable branch or a lagging intent is not.
RISK = frozenset({"dirty", "stranded", "unnamed"})


def file_items(run: routine.Run, tracker: routine_file.GitHub, items: list[Item]) -> None:
    """Reconcile the at-risk items under the routine's marker: one issue per cause, none on a rerun.

    `record()` already appended every item once, so this reads the tracker and applies the plan; it never appends a
    second copy (the record is append-only and one finding per cause is the contract)."""
    findings = [routine_file.finding(item.cause, item.finding_class, f"{item.kind} {item.unit}: {item.klass}",
                                     item.kind, f"unit: {item.unit}\nclass: {item.klass}\nproof: {item.proof}")
                for item in items if item.klass in RISK]
    if not findings:
        return
    try:
        issues = tracker.issues(run.routine)
    except routine_file.SourceDown as exc:
        run.sources.append({"name": "issues", "status": "unavailable", "detail": str(exc)})
        return
    run.sources.append({"name": "issues", "status": "ok", "detail": f"{len(issues)} read"})
    routine_file.apply_plan(run, tracker,
                            routine_file.reconcile(run.routine, routine_file.unique(findings), issues))


def _fetch(project: Path) -> str | None:
    """`None` when origin answered a fetch, else the stable reason no row may be classified from its refs."""
    code, _ = routine_sweep._git(project, "remote", "get-url", "origin")
    if code != 0:
        return "default-branch-unknown"
    code, _ = routine_sweep._git(project, "fetch", "--quiet", "--prune", "origin", timeout=300)
    return None if code == 0 else "git-fetch-failed"


def run_closeout(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False,
                 tier: str | None = None, verdict: bool = False) -> tuple[routine.Run, list[Item]]:
    """Begin the routine, gather, record; return the finished run and what it found."""
    items: list[Item] = []

    def work(run: routine.Run) -> None:
        fetched = _fetch(project)
        default = None if fetched else routine_sweep.default_branch(project)
        if fetched is not None:
            run.sources.append({"name": "origin", "status": "unavailable", "detail": fetched})
        elif default is None:
            run.sources.append({"name": "origin", "status": "unavailable",
                                "detail": "default-branch-unknown"})
        else:
            run.sources.append({"name": "origin", "status": "ok", "detail": default})
        heads: set[str] | None = None
        try:
            heads = routine_sweep.open_heads(project, repo, source_dir)
        except routine_file.SourceDown as exc:
            run.sources.append({"name": "open-prs", "status": "unavailable", "detail": str(exc)})
        else:
            run.sources.append({"name": "open-prs", "status": "ok", "detail": f"{len(heads)} open"})
        if default is not None:
            items.extend(rows(project, default))
            if heads is not None:
                items.extend(refs(project, default, heads))
        tracker = routine_file.GitHub(project, repo, source_dir)
        try:
            loose, total = open_issues(project, tracker)
        except routine_file.SourceDown as exc:
            run.sources.append({"name": "open-issues", "status": "unavailable", "detail": str(exc)})
        else:
            run.sources.append({"name": "open-issues", "status": "ok", "detail": f"{total} open"})
            items.extend(loose)
        if verdict:
            try:
                images, commit = verdict_images(tracker)
            except routine_file.SourceDown as exc:
                run.sources.append({"name": "verdict", "status": "unavailable", "detail": str(exc)})
            else:
                if default is None:
                    detail = "default-branch-unknown"
                elif not commit:
                    detail = "verdict-commit-unknown"
                elif not state.commits_in(project, f"origin/{default}", [commit]):
                    detail = f"verdict-commit-not-an-ancestor:{commit[:12]}"
                else:
                    detail = ""
                if detail:
                    run.sources.append({"name": "verdict", "status": "unavailable", "detail": detail})
                else:
                    run.sources.append({"name": "verdict", "status": "ok", "detail": f"{len(images)} image(s)"})
                    items.extend(pins(project, images))
        if default is not None:
            items.extend(intents(project))
        record(run, items)
        file_items(run, tracker, items)

    run = routine_file.run_routine(project, NAME, repo, work, dry_run, tier=tier or "read")
    return run, items


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if getattr(args, "source_dir", None) else None
    run, items = run_closeout(project, args.repo or routine._repo(project), source_dir, args.dry_run,
                              tier=getattr(args, "tier", None), verdict=getattr(args, "verdict", False))
    emit.result(run.record(), human(run, items))
    return exit_code(run, items)
