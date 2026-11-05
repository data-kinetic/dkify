"""`dkify intent sweep`: every intent's status derived from what the tree and the refs prove, and nothing else moved.

The rule (feature 023, FR-001): `complete` when every feature the intent lists has every task ticked or held with a
reason and the folder's last commit is on the default branch; `in-progress` when a feature exists with open rows, an
open stage, or on an unmerged ref; `ready` when no feature exists and the shape check is clean; `draft` otherwise.
`deferred` and `superseded` are a person's and are never touched; `complete` with no feature is a person's too (002).
The sweep reads git and the tree only — never `gh` — and a feature folder that is not in the checkout is read from the
refs the way the intent allocator reads them (`git ls-tree <ref>:.dk/specs`), so a `main` checkout sees a branch's work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from dkify import emit, paths

PERSON_SET = ("deferred", "superseded")
NUMBER = re.compile(r"^(\d{3,})-")
ACTIVE = re.compile(r"^\*\*Status\*\*:\s*Active\b", re.M)
UPDATED = re.compile(r"^updated: .*$", re.M)


class SweepError(Exception):
    """A precondition the sweep cannot read past: not a git checkout, an unreadable intent."""


@dataclass
class Evidence:
    """What one listed feature proves, read from the checkout or from a ref."""

    feature: str
    ref: str | None              # None: the folder is in the checkout
    landed: int
    total: int
    held: list[str]
    open: list[str]
    stage_state: str | None      # the stage file's Pipeline state, when it has one
    blockers: int                # active entries in memory/blockers.md
    last_commit: str | None      # the newest commit touching the folder, on the ref read
    merged: bool | None          # on the default branch; None when git cannot say
    default_branch: str | None
    landing: str | None = None   # memory/land.json's merge sha, when the feature landed through `dkify land`

    @property
    def finished(self) -> bool:
        return not self.open and self.total > 0

    def summary(self) -> str:
        where = f"on ref {self.ref}" if self.ref else "in the checkout"
        if self.merged is True:
            merge = f"merged on {self.default_branch}"
        elif self.merged is False:
            merge = f"not merged on {self.default_branch or 'the default branch'}"
        else:
            merge = "merge state unknown"
        stage = f"; stage {self.stage_state}" if self.stage_state else ""
        blockers = f"; {self.blockers} active blocker(s)" if self.blockers else ""
        held = f", {len(self.held)} held ({', '.join(self.held)})" if self.held else ""
        return (f"{self.feature}: {self.landed}/{self.total} ticked{held}, {len(self.open)} open{stage}{blockers}; "
                f"{where}, {merge}")

    def as_dict(self) -> dict:
        return {"feature": self.feature, "ref": self.ref, "landed": self.landed, "total": self.total, "held": self.held,
                "open": self.open, "stage": self.stage_state, "blockers": self.blockers, "last_commit": self.last_commit,
                "merged": self.merged, "landing": self.landing}


@dataclass
class State:
    """One intent: what its file says, what the evidence says, and why."""

    id: str
    path: Path
    status: str
    derived: str
    evidence: list[str]
    features: list[Evidence] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    numbering: list[str] = field(default_factory=list)
    violation: str | None = None
    title: str = ""
    kind: str = ""
    appetite: str = ""
    depends_on: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.derived != self.status

    @property
    def feature(self) -> str | None:
        return self.features[0].feature if self.features else None

    @property
    def ref(self) -> str | None:
        return next((e.ref for e in self.features if e.ref), None)

    def as_dict(self) -> dict:
        return {"id": self.id, "path": self.path.as_posix(), "title": self.title, "kind": self.kind, "appetite": self.appetite,
                "status": self.status, "derived": self.derived, "changed": self.changed, "evidence": self.evidence,
                "features": [e.as_dict() for e in self.features], "missing": self.missing, "numbering": self.numbering,
                "violation": self.violation, "depends_on": self.depends_on}


@dataclass
class Report:
    dry_run: bool
    states: list[State]
    sha: str | None
    date: str
    default_branch: str | None

    @property
    def changes(self) -> list[State]:
        return [s for s in self.states if s.changed]

    @property
    def numbering(self) -> list[str]:
        return [line for s in self.states for line in s.numbering]

    @property
    def missing(self) -> list[str]:
        return [line for s in self.states for line in s.missing]

    def as_dict(self) -> dict:
        return {"dry_run": self.dry_run, "sha": self.sha, "date": self.date, "default_branch": self.default_branch,
                "states": [s.as_dict() for s in self.states], "changes": [s.id for s in self.changes],
                "numbering": self.numbering, "missing": self.missing}


# ----------------------------------------------------------------------------- git: the clone's view


def default_branch(project: Path) -> str | None:
    """`origin/HEAD`'s target when the clone knows it, else the first of origin/main, origin/master, main, master."""
    head = paths.git(project, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if head:
        return head.strip().removeprefix("refs/remotes/")
    for candidate in ("origin/main", "origin/master", "main", "master"):
        if paths.git(project, "rev-parse", "--verify", "-q", f"{candidate}^{{commit}}") is not None:
            return candidate
    return None


def refs(project: Path) -> list[str]:
    """Every branch this clone has, local then remote, as git addresses them (`origin/x`), the allocator's view."""
    out = paths.git(project, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes") or ""
    found = []
    for ref in out.split():
        if ref.endswith("/HEAD"):
            continue
        found.append(ref.removeprefix("refs/heads/").removeprefix("refs/remotes/"))
    return found


def is_ancestor(project: Path, commit: str, branch: str) -> bool | None:
    out = paths.git(project, "merge-base", "--is-ancestor", commit, branch, ok=(0, 1))
    if out is None:
        return None
    return paths.git(project, "merge-base", "--is-ancestor", commit, branch) is not None


def _read(project: Path, ref: str | None, rel: str) -> str | None:
    if ref is None:
        path = project / rel
        return path.read_text(encoding="utf-8") if path.is_file() else None
    return paths.git(project, "show", f"{ref}:{rel}")


def find_feature(project: Path, name: str) -> str | None | bool:
    """Where the folder is: None for the checkout, a ref name, or False when no ref has it."""
    if (project / ".dk" / "specs" / name).is_dir():
        return None
    if paths.git_root(project) is None:
        return False
    candidates = refs(project)
    ordered = sorted(candidates, key=lambda r: (r.split("/")[-1] != name, r.startswith("origin/"), r))
    for ref in ordered:
        listed = (paths.git(project, "ls-tree", "--name-only", f"{ref}:.dk/specs") or "").split()
        if name in listed:
            return ref
    return False


def evidence(project: Path, name: str, default: str | None) -> Evidence | None:
    """The folder's proof, from the checkout or the first ref that holds it; None when nothing has it."""
    from dkify import stage, tasks

    where = find_feature(project, name)
    if where is False:
        return None
    ref = where
    rel = f".dk/specs/{name}"
    text = _read(project, ref, f"{rel}/tasks.md")
    rows = tasks.parse_text(text, Path(rel) / "tasks.md").rows if text else []
    landed = [r.id for r in rows if r.done]
    held = [r.id for r in rows if r.held]
    open_rows = [r.id for r in rows if not r.done and not r.held]
    stage_text = _read(project, ref, f"{rel}/stage-status.md")
    stage_state = stage.parse_text(stage_text).pipeline_state if stage_text else None
    blockers_text = _read(project, ref, f"{rel}/memory/blockers.md") or ""
    blockers = len(ACTIVE.findall(blockers_text))
    last = merged = None
    landing = None
    if paths.git_root(project) is not None:
        out = paths.git(project, "log", "-1", "--format=%H", ref or "HEAD", "--", rel)
        last = out.strip() if out and out.strip() else None
        land_text = _read(project, ref, f"{rel}/memory/land.json")
        if land_text:
            import json

            try:
                record = json.loads(land_text)
            except ValueError:
                record = {}
            if isinstance(record, dict) and record.get("state") == "merged" and record.get("merged"):
                landing = str(record["merged"])
        if default:
            if landing:
                merged = is_ancestor(project, landing, default)
            elif last:
                merged = is_ancestor(project, last, default)
    return Evidence(name, ref, len(landed), len(rows), held, open_rows, stage_state, blockers, last, merged, default, landing)


# ----------------------------------------------------------------------------- the rule


def derive(doc, found: list[Evidence | None], names: list[str]) -> tuple[str, list[str], str | None]:
    """FR-001: (derived state, evidence lines, the shape violation's message when it decides the state)."""
    from dkify import intent

    status = str(doc.meta.get("status") or "draft")
    if status in PERSON_SET:
        return status, [f"`{status}` is set by a person and is kept"], None
    if not names:
        if status == "complete":
            return "complete", ["no feature; `complete` was set by a person (a roadmap phase) and is kept"], None
        violation = intent.first_violation(doc)
        if violation is not None:
            return "draft", [f"shape: {violation.code}: {violation.message} ({doc.path.name}:{violation.line})"], violation.message
        return "ready", ["shape clean; no feature yet"], None
    lines = []
    missing = [n for n, e in zip(names, found) if e is None]
    for e in found:
        if e is not None:
            lines.append(e.summary())
    for n in missing:
        lines.append(f"missing feature {n}: no folder on any ref this clone has; status kept")
    if missing:
        return status, lines, None
    if all(e.finished and e.merged is True and (e.stage_state in (None, "done")) for e in found if e is not None):
        return "complete", lines, None
    if any(e.finished and e.merged is None for e in found if e is not None):
        lines.append("`complete` is never set from an unknown merge state")
    return "in-progress", lines, None


def _set_updated(path: Path, day: str) -> None:
    text = path.read_text(encoding="utf-8")
    new = UPDATED.sub(f'updated: "{day}"', text, count=1)
    if new != text:
        tmp = path.with_name(f".{path.name}.dkify-tmp")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(path)


def sweep(project: Path, *, dry_run: bool = True) -> Report:
    """Derive every intent's state; apply `status:` and `updated:` unless `dry_run`; report every change with evidence."""
    from dkify import intent

    directory = project / ".dk" / "intents"
    files = sorted(p for p in directory.glob("*.md") if intent.NUMBER.match(p.name)) if directory.is_dir() else []
    default = default_branch(project) if paths.git_root(project) is not None else None
    cache: dict[str, Evidence | None] = {}
    states: list[State] = []
    day = intent.today()
    for path in files:
        try:
            doc = intent.Document(path)
        except intent.IntentError as exc:
            raise SweepError(str(exc)) from None
        iid = path.name[:3]
        raw = doc.meta.get("features")
        names = [str(n) for n in raw] if isinstance(raw, list) else ([str(raw)] if raw else [])
        found = []
        for name in names:
            if name not in cache:
                cache[name] = evidence(project, name, default)
            found.append(cache[name])
        derived, lines, violation = derive(doc, found, names)
        numbering = [f"intent {iid} → feature {n} (the numbers differ; nothing is renamed)"
                     for n in names if (m := NUMBER.match(n)) and m[1] != iid]
        missing = [f"intent {iid}: feature {n} exists on no ref" for n, e in zip(names, found) if e is None]
        depends = doc.meta.get("depends_on")
        state = State(iid, path, str(doc.meta.get("status") or "draft"), derived, lines, [e for e in found if e is not None],
                      missing, numbering, violation, str(doc.meta.get("title") or ""), str(doc.meta.get("kind") or ""),
                      str(doc.meta.get("appetite") or ""), [str(d) for d in depends] if isinstance(depends, list) else [])
        states.append(state)
        if state.changed:
            emit.event("intent.state", f"{iid}: {state.status} → {derived}" + (" (dry run)" if dry_run else "") +
                       (f" — {lines[0]}" if lines else ""), intent=iid, status=state.status, derived=derived, dry_run=dry_run,
                       evidence=lines)
            if not dry_run:
                intent.set_status(doc, derived)
                _set_updated(path, day)
    sha = paths.git(project, "rev-parse", "--short", "HEAD") if paths.git_root(project) is not None else None
    return Report(dry_run, states, sha.strip() if sha else None, day, default)


def human(report: Report) -> str:
    lines = []
    for s in report.changes:
        lines.append(f"{s.id} {s.status} → {s.derived}: {s.evidence[0] if s.evidence else ''}")
    lines += report.numbering + report.missing
    if report.changes:
        verb = "would change" if report.dry_run else "changed"
        lines.append(f"{len(report.changes)} of {len(report.states)} intent(s) {verb}" + (" (dry run; nothing written)" if report.dry_run else ""))
    else:
        lines.append(f"{len(report.states)} intent(s), every status as the evidence says; nothing to change")
    return "\n".join(lines)


def cmd_sweep(args) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    if paths.git_root(project) is None:
        emit.event("error", "intent sweep reads the refs, and this directory is not a git repository", log=False)
        return 2
    if not list((project / ".dk" / "intents").glob("0*.md")):
        emit.event("error", "no intents: .dk/intents/ holds nothing to sweep", log=False)
        return 3
    try:
        report = sweep(project, dry_run=bool(args.dry_run))
    except SweepError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(report.as_dict(), human(report))
    return 1 if report.changes else 0
