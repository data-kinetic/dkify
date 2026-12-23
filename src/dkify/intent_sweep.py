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
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cached_property
from pathlib import Path

from dkify import emit, paths

_PROOF_FILES = ("tasks.md", "stage-status.md", "memory/blockers.md")
_LANDING_FILE = "memory/land.json"
PERSON_SET = ("deferred", "superseded")
NUMBER = re.compile(r"^(\d{3,})-")
ACTIVE = re.compile(r"^\*\*Status\*\*:\s*Active\b", re.M)
HELD_NOTE = re.compile(r"\((?:deferred|blocked)\s*[—\-–:]\s*(.*?)\)(?=\s*\[|\s*$)")  # up to the note's own close
BLOCKER_HEADING = re.compile(r"^##\s+(?P<id>T\d+-B\d+|B\d+)\s*[—\-–]\s*(?P<title>.+?)\s*(?:\((?P<date>\d{4}-\d{2}-\d{2})\))?\s*$", re.M)
ROADMAP_ROW = re.compile(
    r"^\|\s*(?:`(?P<id_a>\d{3})-(?P<slug_a>[a-z0-9-]+)`|(?P<id_b>\d{3})\s*\|\s*`(?P<slug_b>[a-z0-9-]+)`)"
    r"\s*\|(?P<rest>.*)\|\s*$", re.M)
# A reserved row handed to the intent that carries it: backticked `NNN-slug` → backticked `NNN-slug`, the shape
# `_attic/roadmap.md` uses where it records "reserved rows that now have a real intent".
ROADMAP_MAPPING = re.compile(r"`(?P<reserved>\d{3})-[a-z0-9-]+`\s*(?:→|->)\s*`(?P<intent>\d{3})-[a-z0-9-]+`")
PARKED_ROW = re.compile(r"^\|(?P<cells>.+)\|\s*$", re.M)
BOARD_SCHEMA = "dk.intent-board.v1"
APPETITE_RANK = {"one pr": 1, "one stage": 2, "two stages": 3, "three stages": 4}
NEEDS_PRS = re.compile(r"needs\s+(\d+)\s+PRs?\b", re.I)
UNTIL = re.compile(r"\b(?:until|due)\s+(\d{4}-\d{2}-\d{2})\b", re.I)   # R3's two words; "superseded by 2026-…" is not a date
BOARD = Path(".dk") / "intents" / "STATUS.md"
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
    pr: int | None = None        # memory/land.json's PR number, when present
    held_reasons: dict[str, str] = field(default_factory=dict)   # held row id → its (deferred — …) note
    blocker_entries: list[dict] = field(default_factory=list)    # active memory/blockers.md entries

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
        held_open = [f"{tid}: {self.held_reasons.get(tid, 'held')}" for tid in self.held if tid in self.open]
        still = f"; held but open: {'; '.join(held_open)}" if held_open else ""
        return (f"{self.feature}: {self.landed}/{self.total} ticked{held}, {len(self.open)} open{still}{stage}{blockers}; "
                f"{where}, {merge}")

    def as_dict(self) -> dict:
        return {"feature": self.feature, "ref": self.ref, "landed": self.landed, "total": self.total, "held": self.held,
                "open": self.open, "stage": self.stage_state, "blockers": self.blockers, "last_commit": self.last_commit,
                "merged": self.merged, "landing": self.landing, "pr": self.pr}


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
    applied: bool = False        # this sweep wrote the change: the file no longer lags the evidence

    now: bool = False
    complexity: str = ""
    value: int | None = None
    impact: int | None = None

    @property
    def changed(self) -> bool:
        return self.derived != self.status

    @property
    def lagging(self) -> bool:
        return self.changed and not self.applied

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
                "violation": self.violation, "depends_on": self.depends_on, "applied": self.applied, "lagging": self.lagging}


@dataclass
class Report:
    dry_run: bool
    states: list[State]
    sha: str | None
    date: str
    default_branch: str | None
    skipped: list[str] = field(default_factory=list)   # intent files not yet committed: still being written, not swept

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
                "numbering": self.numbering, "missing": self.missing, "skipped": self.skipped}


# ----------------------------------------------------------------------------- git: the clone's view


def default_branch(project: Path) -> str | None:
    """The configured default branch (`tags.default_branch`: `origin/HEAD` from disk, else main/master; R1), else
    `origin/HEAD` by git, else the first of origin/main, origin/master, main, master that exists."""
    from dkify import tags

    configured = tags.default_branch(project)
    if configured and paths.git(project, "rev-parse", "--verify", "-q", f"{configured}^{{commit}}") is not None:
        return configured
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
    """One git call: the merge base equals the commit when the commit is on the branch; exit 1 (no common history)
    is False; any other failure is None (unknown, and `complete` is never set from it)."""
    out = paths.git(project, "merge-base", commit, branch, ok=(0, 1))
    if out is None:
        return None
    base = out.strip()
    if not base:
        return False
    full = paths.git(project, "rev-parse", "--verify", "-q", f"{commit}^{{commit}}")
    return bool(full) and base == full.strip()


def _read(project: Path, ref: str | None, rel: str) -> str | None:
    if ref is None:
        path = project / rel
        return path.read_text(encoding="utf-8") if path.is_file() else None
    return paths.git(project, "show", f"{ref}:{rel}")


def _newer(project: Path, current: str, other: str) -> str:
    """Of two refs holding the same folder, the one whose tip is newer: `other` when it is ahead of
    `current` and `current` is not ahead of it; `current` when the reverse; and the later commit's
    date when the two have diverged. `current` wins when git cannot say — the caller's order already
    prefers the checkout's own branch."""
    ahead = paths.git(project, "rev-list", "--count", f"{current}..{other}", ok=(0, 1))
    behind = paths.git(project, "rev-list", "--count", f"{other}..{current}", ok=(0, 1))
    if ahead is None or behind is None:
        return current
    forward, backward = int(ahead.strip() or 0), int(behind.strip() or 0)
    if forward and not backward:
        return other
    if backward and not forward:
        return current
    if not forward and not backward:
        return current
    left = paths.git(project, "log", "-1", "--format=%ct", current)
    right = paths.git(project, "log", "-1", "--format=%ct", other)
    try:
        return other if int(right) > int(left) else current
    except (TypeError, ValueError):
        return current


@dataclass
class _SweepRefs:
    """Share successful Git discovery within one sweep. Retry failed reads on the next feature."""

    project: Path
    in_git: bool = False
    branches: list[str] = field(default_factory=list)
    trees: dict[str, set[str]] = field(default_factory=dict)

    def available(self) -> bool:
        if not self.in_git:
            self.in_git = paths.git_root(self.project) is not None
        return self.in_git

    @cached_property
    def changed_proof(self) -> set[str] | None:
        """Dirty evidence relative to .dk/specs, including ignored files and both sides of renames."""
        patterns = [f":(glob).dk/specs/*/{path}" for path in (*_PROOF_FILES, _LANDING_FILE)]
        out = paths.git(self.project, "--no-optional-locks", "status", "--porcelain=v1", "-z", "--no-renames",
                        "--untracked-files=all", "--ignored", "--", *patterns)
        if out is None:
            return None
        return {entry[3:].rpartition(".dk/specs/")[2] for entry in out.split("\0") if entry}

    def clean_proof(self, name: str, landing: str | None) -> bool:
        changed = self.changed_proof
        if changed is None or any(f"{name}/{path}" in changed for path in _PROOF_FILES):
            return False
        if landing and f"{name}/{_LANDING_FILE}" in changed:
            # land pr saves its checkpoint before sweeping. A squash can have a different SHA,
            # but the recorded commit must contain the same feature as the local committed tree.
            if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", landing):
                return False
            return paths.git(self.project, "diff", "--no-ext-diff", "--quiet", "HEAD", landing,
                             "--", f":(literal).dk/specs/{name}") is not None
        return True

    def contains(self, ref: str, name: str) -> bool:
        if ref not in self.trees:
            out = paths.git(self.project, "ls-tree", "--name-only", f"{ref}:.dk/specs")
            if out is None:
                return False
            self.trees[ref] = set(out.split())
        return name in self.trees[ref]


def find_feature(project: Path, name: str) -> str | None | bool:
    """Where the folder is: None for the checkout, a ref name, or False when no ref has it.

    Several refs can hold the folder — a local branch of the feature's name, its `origin/<name>`
    remote-tracking branch. The newer commit wins (#76): a stale local branch must not shadow the
    remote's newer `tasks.md` and stage status, or the sweep derives a state the refs no longer
    prove."""
    return _find_feature(_SweepRefs(project), name)


def _find_feature(view: _SweepRefs, name: str) -> str | None | bool:
    project = view.project
    if (project / ".dk" / "specs" / name).is_dir():
        return None
    if not view.available():
        return False
    if not view.branches:
        view.branches = refs(project)
    ordered = sorted(view.branches, key=lambda r: (r.split("/")[-1] != name, r.startswith("origin/"), r))
    holders = [ref for ref in ordered if view.contains(ref, name)]
    if not holders:
        return False
    best = holders[0]
    for ref in holders[1:]:
        best = _newer(project, best, ref)
    return best


def evidence(project: Path, name: str, default: str | None) -> Evidence | None:
    """The folder's proof, from the checkout or the first ref that holds it; None when nothing has it."""
    return _evidence(_SweepRefs(project), name, default)


def _evidence(view: _SweepRefs, name: str, default: str | None) -> Evidence | None:
    from dkify import stage, tasks

    project = view.project
    where = _find_feature(view, name)
    if where is False:
        return None
    ref = where
    rel = f".dk/specs/{name}"
    text = _read(project, ref, f"{rel}/tasks.md")
    rows = tasks.parse_text(text, Path(rel) / "tasks.md").rows if text else []
    landed = [r.id for r in rows if r.done]
    held = [r.id for r in rows if r.held]
    reasons = {r.id: (m[1].strip() if (m := HELD_NOTE.search(r.raw)) else "") for r in rows if r.held}
    # FR-001: only a ticked row or a ⏸ deferred row with a reason counts towards complete; a ⛔ blocked row, and a
    # held row with no reason, are open work (T011, judge finding)
    open_rows = [r.id for r in rows if not r.done and not (r.held == "deferred" and reasons.get(r.id))]
    stage_text = _read(project, ref, f"{rel}/stage-status.md")
    stage_state = stage.parse_text(stage_text).pipeline_state if stage_text else None
    blockers_text = _read(project, ref, f"{rel}/memory/blockers.md") or ""
    entries = active_blockers(blockers_text)
    blockers = len(entries)
    reasons = {rid: (why or f"{next(r.held for r in rows if r.id == rid)} without a reason") for rid, why in reasons.items()}
    last = merged = None
    landing = None
    pr = None
    if view.available():
        out = paths.git(project, "log", "-1", "--format=%H", ref or "HEAD", "--", rel)
        last = out.strip() if out and out.strip() else None
        land_text = _read(project, ref, f"{rel}/{_LANDING_FILE}")
        if land_text:
            import json

            try:
                record = json.loads(land_text)
            except ValueError:
                record = {}
            if isinstance(record, dict) and record.get("state") == "merged" and record.get("merged"):
                landing = str(record["merged"])
            if isinstance(record, dict) and record.get("pr") is not None:
                pr = int(record["pr"])
        if default and (ref is not None or view.clean_proof(name, landing)):
            if landing:
                merged = is_ancestor(project, landing, default)
            elif last:
                merged = is_ancestor(project, last, default)
    return Evidence(name, ref, len(landed), len(rows), held, open_rows, stage_state, blockers, last, merged, default, landing,
                    pr, reasons, entries)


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


def _write_through(path: Path, text: str) -> None:
    """Atomic write that preserves symlinks by writing through to the symlink target."""
    target = path.resolve() if path.is_symlink() else path
    tmp = target.with_name(f".{target.name}.dkify-tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(target)


def _set_updated(path: Path, day: str) -> None:
    text = path.read_text(encoding="utf-8")
    new = UPDATED.sub(f'updated: "{day}"', text, count=1)
    if new != text:
        _write_through(path, new)


def is_linked_worktree(project: Path) -> bool:
    """True when `project` is inside a linked git worktree (`git-dir != git-common-dir`)."""
    gdir = (paths.git(project, "rev-parse", "--path-format=absolute", "--git-dir") or "").strip()
    cdir = (paths.git(project, "rev-parse", "--path-format=absolute", "--git-common-dir") or "").strip()
    return bool(gdir and cdir and gdir != cdir)


def _worktree_intent_ids(project: Path, docs: list[tuple[str, object]]) -> set[str]:
    """Intent IDs owned by the current linked worktree's branch or active feature."""
    from dkify import features

    owned: set[str] = set()
    active = features.active(project)
    branch = (paths.git(project, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    names = {n for n in (active, branch) if n and n not in ("HEAD", "main", "master")}
    nums = {m[1] for n in names if (m := NUMBER.match(n))}
    for iid, doc in docs:
        raw = doc.meta.get("features")
        listed = [str(x) for x in raw] if isinstance(raw, list) else ([str(raw)] if raw else [])
        if iid in nums or any(f in names for f in listed):
            owned.add(iid)
    return owned


def pr_state(project: Path, number: int) -> str | None:
    """A PR's state from `gh`, or None when gh cannot answer (#989): an unreadable PR proves nothing."""
    from dkify import proc

    try:
        code, out, _, _ = proc.run(["gh", "pr", "view", str(number), "--json", "state", "-q", ".state"], cwd=project,
                                   timeout=30)
    except OSError:
        return None
    return out.decode(errors="replace").strip() if code == 0 else None


def spec_brief(lines: Iterable[str]) -> str | None:
    """Read the first explicit intent link in a feature header."""
    for line in lines:
        if line.startswith("## "):
            break
        if not line.startswith(("**Input**:", "**Intent**:")):
            continue
        if match := re.search(r"(?<![\w.-])\.dk/intents/([0-9]{3,}-[a-z0-9-]+\.md)\b", line):
            return match[1]
    return None


def spec_links(project: Path) -> dict[str, list[str]]:
    """Index explicit input headers once. Body examples and incidental references do not claim a brief."""
    from dkify import features

    links: dict[str, list[str]] = {}
    for name in features.all_features(project):
        spec = features.specs_dir(project) / name / "spec.md"
        if not spec.is_file() or spec.is_symlink() or spec.parent.is_symlink():
            continue
        with spec.open(encoding="utf-8", errors="replace") as stream:
            if brief := spec_brief(stream):
                links.setdefault(brief, []).append(name)
    return links


def sweep(project: Path, *, dry_run: bool = True, github: bool = False,
          only: set[str] | list[str] | None = None, allow_all: bool = False) -> Report:
    """Derive every intent's state; apply `status:` and `updated:` unless `dry_run`; report every change with evidence.

    `github=True` adds one proof the refs cannot give (#989): an intent with no feature and no branch whose work landed
    as pull requests, read through `gh`. Off by default — the sweep stays a tree-and-refs reader unless asked.
    `only` limits writes to those intent IDs; inside a linked git worktree, writes automatically scope to the worktree's
    own intent(s) unless `allow_all=True` so parallel lanes never rewrite sibling intents."""
    from dkify import intent

    directory = project / ".dk" / "intents"
    files = sorted(p for p in directory.glob("*.md") if intent.NUMBER.match(p.name)) if directory.is_dir() else []
    in_git = paths.git_root(project) is not None
    default = default_branch(project) if in_git else None
    skipped: list[str] = []
    if in_git and files:
        untracked = set((paths.git(project, "ls-files", "--others", "--exclude-standard", "--", ".dk/intents") or "").split())
        kept = []
        for path in files:
            rel = path.relative_to(project).as_posix()
            if rel in untracked:
                skipped.append(f"{rel}: not committed yet (still being written); not swept")
            else:
                kept.append(path)
        files = kept
    parsed_docs: list[tuple[str, Path, intent.Document]] = []
    for path in files:
        try:
            doc = intent.Document(path)
        except intent.IntentError as exc:
            raise SweepError(str(exc)) from None
        parsed_docs.append((path.name.split("-", 1)[0], path, doc))
    write_scope: set[str] | None = None
    if only is not None:
        write_scope = {f"{int(x):03d}" if str(x).isdigit() and len(str(x)) < 3 else str(x).split("-", 1)[0] for x in only}
    elif not dry_run and not allow_all and in_git and is_linked_worktree(project):
        write_scope = _worktree_intent_ids(project, [(iid, doc) for iid, _, doc in parsed_docs])
    view = _SweepRefs(project, in_git)
    cache: dict[str, Evidence | None] = {}
    states: list[State] = []
    day = intent.today()
    links = spec_links(project)
    for iid, path, doc in parsed_docs:
        raw = doc.meta.get("features")
        if raw == [] and doc.meta.get("status") in ("draft", "ready", "in-progress"):
            raw = links.get(path.name, [])
        names = [str(n) for n in raw] if isinstance(raw, list) else ([str(raw)] if raw else [])
        found = []
        for name in names:
            if name not in cache:
                cache[name] = _evidence(view, name, default)
            found.append(cache[name])
        derived, lines, violation = derive(doc, found, names)
        if not names:  # #989: a fix delivered by PRs has no feature folder for the refs to prove anything from
            prs = sorted({int(n) for n in re.findall(r"#(\d+)", path.read_text(encoding="utf-8"))})
            if prs and github:
                seen = {n: pr_state(project, n) for n in prs}
                unread = [n for n, s in seen.items() if s is None]
                if unread:
                    lines = [f"no feature and no branch; gh could not read "
                             f"{', '.join(f'#{n}' for n in unread)}"] + lines
                elif all(s == "MERGED" for s in seen.values()):
                    derived = "complete"
                    lines = [f"PRs {', '.join(f'#{n}' for n in prs)} merged (gh)"] + lines
                else:
                    open_prs = [f"#{n} {s.lower()}" for n, s in seen.items() if s != "MERGED"]
                    lines = [f"PR(s) not merged: {', '.join(open_prs)}"] + lines
            elif prs:
                lines = ([f"no feature and no branch; {', '.join(f'#{n}' for n in prs)}: pass --github to read their "
                          f"state"] + lines)
        numbering = [f"intent {iid} → feature {n} (the numbers differ; nothing is renamed)"
                     for n in names if (m := NUMBER.match(n)) and m[1] != iid]
        missing = [f"intent {iid}: feature {n} exists on no ref" for n, e in zip(names, found) if e is None]
        depends = doc.meta.get("depends_on")
        state = State(iid, path, str(doc.meta.get("status") or "draft"), derived, lines, [e for e in found if e is not None],
                      missing, numbering, violation, str(doc.meta.get("title") or ""), str(doc.meta.get("kind") or ""),
                      str(doc.meta.get("appetite") or ""), [str(d) for d in depends] if isinstance(depends, list) else [],
                      now=doc.meta.get("now") is True, complexity=doc.meta.get("complexity", ""),
                      value=doc.meta.get("value"), impact=doc.meta.get("impact"))
        states.append(state)
        if state.changed:
            if write_scope is not None and iid not in write_scope:
                skipped.append(f"{path.relative_to(project).as_posix()}: outside sweep scope (pass --all to update)")
                continue
            emit.event("intent.state", f"{iid}: {state.status} → {derived}" + (" (dry run)" if dry_run else "") +
                       (f" — {lines[0]}" if lines else ""), intent=iid, status=state.status, derived=derived, dry_run=dry_run,
                       evidence=lines)
            if not dry_run:
                intent.set_status(doc, derived)
                _set_updated(path, day)
                state.applied = True
    sha = (paths.git(project, "rev-parse", "--short", default) if default
           else paths.git(project, "rev-parse", "--short", "HEAD")) if in_git else None
    return Report(dry_run, states, sha.strip() if sha else None, day, default, skipped)


def human(report: Report) -> str:
    lines = []
    for s in report.changes:
        lines.append(f"{s.id} {s.status} → {s.derived}: {s.evidence[0] if s.evidence else ''}")
    lines += report.numbering + report.missing + report.skipped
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
    if not any(NUMBER.match(p.name) for p in (project / ".dk" / "intents").glob("*.md")):
        emit.event("error", "no intents: .dk/intents/ holds nothing to sweep", log=False)
        return 3
    try:
        only = getattr(args, "only", None) or None
        report = sweep(project, dry_run=bool(args.dry_run), github=bool(getattr(args, "github", False)),
                       only=only, allow_all=bool(getattr(args, "all", False)))
    except SweepError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    payload = report.as_dict()
    text = human(report)
    if getattr(args, "write_board", False) and not args.dry_run:
        bdata = board(project, report=report)
        bpath, bchanged = write_board(project, bdata)
        written = {"path": bpath.relative_to(project).as_posix(), "changed": bchanged}
        payload["board"] = written
        text += f"\n{written['path']} {'written' if bchanged else 'unchanged'}"
    emit.result(payload, text)
    if getattr(args, "exit_zero", False):
        return 0
    return 1 if report.changes else 0


def active_blockers(text: str) -> list[dict]:
    """The Active entries of a memory/blockers.md: id, title, and the `**Needs**:` line as the release condition."""
    found = []
    heads = list(BLOCKER_HEADING.finditer(text))
    for i, m in enumerate(heads):
        body = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        if not ACTIVE.search(body):
            continue
        needs = re.search(r"^\*\*Needs\*\*:\s*(.+)$", body, re.M)
        affects = re.search(r"^\*\*Affects\*\*:\s*(.+)$", body, re.M)
        found.append({"id": m["id"], "title": m["title"].strip(), "date": m["date"], "needs": needs[1].strip() if needs else "",
                      "affects": affects[1].strip() if affects else ""})
    return found


# ----------------------------------------------------------------------------- the board


# Where a repo keeps the roadmap its reserved rows come from (#1007). `_attic/roadmap.md` was the only
# place; a repo that folded its archive into `common/plan/` lost its reservation source. `[intents] roadmap`
# names another file; an explicit setting that does not exist is a miss, never a silent switch to a guess.
ROADMAP_CANDIDATES = ("_attic/roadmap.md", "common/plan/roadmap.md", "common/plan/ops-plan.md")


def roadmap_path(project: Path) -> Path | None:
    """The roadmap file to read: `[intents] roadmap` when set, else the first candidate that exists."""
    from dkify import config

    try:
        chosen = str(config.get(config.load(project)[0], "intents.roadmap", "") or "").strip()
    except Exception:  # an unreadable config must not hide the board; the default files are still read
        chosen = ""
    if chosen:
        found = project / chosen
        return found if found.is_file() else None
    return next((p for p in (project / rel for rel in ROADMAP_CANDIDATES) if p.is_file()), None)


def roadmap_rows(project: Path) -> list[dict]:
    """Every roadmap row (an `NNN-slug` in backticks, then serves, appetite, done when, deps), in file order, the
    first row per id — whether or not an intent serves it. The two callers below decide which of them is which.
    A row may put the number in its own cell (`| 006 | `plugin-plane` | …`); both shapes are read (#993)."""
    path = roadmap_path(project)
    if path is None:
        return []
    seen: dict[str, dict] = {}
    for m in ROADMAP_ROW.finditer(path.read_text(encoding="utf-8")):
        ident, slug = m["id_a"] or m["id_b"], m["slug_a"] or m["slug_b"]
        cells = [c.strip() for c in m["rest"].split("|")]
        seen.setdefault(ident, {"id": ident, "slug": f"{ident}-{slug}", "serves": cells[0] if cells else "",
                                 "appetite": cells[1] if len(cells) > 1 else "",
                                 "depends_on": cells[-1] if len(cells) > 2 else ""})
    return [seen[k] for k in sorted(seen)]


def mapping_lines(project: Path) -> dict[str, str]:
    """The roadmap's mapping lines: a reserved row handed to the intent that carries its work (FR-003).

    The roadmap records them in prose — "reserved rows that now have a real intent, recorded so the numbers never
    appear to align by accident" — as backticked `NNN-slug` → `NNN-slug` pairs. Only that shape is read: two equal
    numbers are never a mapping, and a line that does not match contributes nothing.
    """
    path = roadmap_path(project)
    if path is None:
        return {}
    return {m["reserved"]: m["intent"] for m in ROADMAP_MAPPING.finditer(path.read_text(encoding="utf-8"))}


def reserved(project: Path, present: set[str]) -> list[dict]:
    """The roadmap's rows no intent serves: none of their own, and no mapping to an intent that exists (FR-001,
    FR-004). A mapping whose intent has no file leaves its row here — nobody is doing that work."""
    lines = mapping_lines(project)
    return [r for r in roadmap_rows(project) if r["id"] not in present and lines.get(r["id"]) not in present]


def mapped_rows(project: Path, present: set[str]) -> list[dict]:
    """The roadmap's rows a mapping hands to an intent that exists, each naming it (FR-002)."""
    lines = mapping_lines(project)
    return [{**r, "intent": lines[r["id"]]} for r in roadmap_rows(project)
            if r["id"] not in present and lines.get(r["id"]) in present]


def parked(project: Path) -> list[dict]:
    """Rows of common/parked-items.md whose Returns-when cell names an intent (`intent 018`, a backticked `NNN-slug` or `NNN`,
    or `NNN's`); the Earliest cell is a build-plan stage number and is not read as an intent."""
    path = project / "common" / "parked-items.md"
    if not path.is_file():
        return []
    out = []
    for m in PARKED_ROW.finditer(path.read_text(encoding="utf-8")):
        cells = [c.strip() for c in m["cells"].split("|")]
        if len(cells) < 7 or cells[0] in ("Item", "---") or set(cells[0]) <= {"-"}:
            continue
        earliest, status, returns = cells[-2], cells[-1], cells[-3]
        # the Earliest cell is a build-plan stage, not an intent; the intent, when one is named, is in Returns-when
        hit = (re.search(r"[Ii]ntent\s+`?(\d{3})\b", returns) or re.search(r"`(\d{3})-[a-z0-9-]+`", returns)
               or re.search(r"`(\d{3})`", returns) or re.search(r"\b(\d{3})'s\b", returns))
        if not hit:
            continue
        out.append({"intent": hit[1], "item": _plain(cells[0]), "status": _plain(status), "returns_when": _plain(returns),
                    "earliest": _plain(earliest)})
    return sorted(out, key=lambda r: (r["intent"], r["item"]))


def board(project: Path, report: Report | None = None) -> dict:
    """The board as data (`dk.intent-board.v1`); a dry-run sweep supplies the evidence when none is given. Reads only."""
    if report is None:
        report = sweep(project, dry_run=True)
    index = _dependant_index(report)
    rec = recommend(project, report, index=index)
    ranks = {iid: rank for rank, iid in enumerate(rec.candidates, 1)}
    present = {s.id for s in report.states}
    intents = []
    blockers = []
    for s in report.states:
        feats = s.features
        in_checkout = [e for e in feats if e.ref is None and (project / ".dk" / "specs" / e.feature).is_dir()]
        intents.append({**s.as_dict(), "tasks": ", ".join(f"{e.landed}/{e.total}" for e in feats) or None,
                        "stage": ", ".join(e.stage_state or "—" for e in feats) or None,
                        "blockers": sum(e.blockers for e in feats), "held": sum(len(e.held) for e in feats),
                        "last_pr": next((e.pr for e in feats if e.pr), None),
                        "paths": [f".dk/specs/{e.feature}" for e in in_checkout]})
        if s.derived == "ready":
            intents[-1].update(rank=ranks.get(s.id), why=rec.reasons[s.id])
        for e in feats:
            for tid in e.held:
                reason = e.held_reasons.get(tid, "held")
                tag, _, release = reason.partition(":")
                blockers.append({"intent": s.id, "feature": e.feature, "id": tid, "kind": "held", "reason": _plain(reason),
                                 "tag": tag.strip() if release else "", "release": _plain(release.strip() or reason)})
            for entry in e.blocker_entries:
                blockers.append({"intent": s.id, "feature": e.feature, "id": entry["id"], "kind": "blocker",
                                 "reason": _plain(entry["title"]), "tag": "", "release": _plain(entry["needs"] or "a person")})
    rm = roadmap_path(project)
    sources = [p for p in (".dk/intents", "common/parked-items.md") if (project / p).exists()]
    if rm is not None:
        sources.insert(1, str(rm.relative_to(project)))
    return {"schema": BOARD_SCHEMA, "swept": {"date": report.date, "sha": report.sha}, "default_branch": report.default_branch,
            "roadmap": str(rm.relative_to(project)) if rm is not None else None,
            "intents": intents, "reserved": reserved(project, present), "mapped": mapped_rows(project, present),
            "blockers": blockers, "parked": parked(project),
            "drift": [s.id for s in report.states if s.lagging],
            "path": [p.as_dict() for p in cleanup_path(project, report, index=index)],
            "next": rec.as_dict(), "sources": sources}


def _plain(text: object) -> str:
    """Free text copied into the board (a held reason, a blocker's title or needs, a parked cell) loses its backticks:
    the block may name only paths it read (FR-006, R2), and a quoted `path` in someone's note is not one."""
    return str(text or "").replace("`", "")


def _cell(text: object) -> str:
    return str(text if text not in (None, "", []) else "—").replace("|", "\\|").replace("\n", " ")


def render_board(data: dict) -> str:
    """The markdown between the markers: deterministic for the same data."""
    out = ["Generated by `dkify intent status --write` from a sweep of the tree (its date and commit are in Resume). Read: "
           + ", ".join(f"`{p}`" for p in data.get("sources", [])) + ".", ""]
    out += ["## Intents", "", "| Id | Title | Status | Kind | Appetite | Feature | Tasks | Stage | Blockers | Last PR |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for i in data["intents"]:
        feats = []
        for e in i["features"]:
            if e["ref"]:
                feats.append(f"{e['feature']} (ref {e['ref']})")
            elif f".dk/specs/{e['feature']}" in i.get("paths", []):
                feats.append(f"`.dk/specs/{e['feature']}`")
            else:
                feats.append(e["feature"])
        held = i.get("held") or 0
        blockers = i.get("blockers") or 0
        bcell = ", ".join(x for x in (f"{blockers} blocker{'s' if blockers != 1 else ''}" if blockers else "",
                                       f"{held} held" if held else "") if x) or "—"
        status = i["derived"] + (f" (file: {i['status']})" if i.get("lagging") else "")
        out.append(f"| {i['id']} | {_cell(i['title'])} | {status} | {_cell(i['kind'])} | {_cell(i['appetite'])} | "
                   f"{_cell(', '.join(feats))} | {_cell(i['tasks'])} | {_cell(i['stage'])} | {bcell} | "
                   f"{('#' + str(i['last_pr'])) if i.get('last_pr') else '—'} |")
    if data["drift"]:
        out += ["", f"{len(data['drift'])} intent(s) whose file status lags the evidence ({', '.join(data['drift'])}): "
                    "run `dkify intent sweep`."]
    for line in [n for i in data["intents"] for n in i.get("numbering", [])]:
        out.append(f"- {line}")
    if data["parked"]:
        out += ["", "### Parked", "", "Items in `common/parked-items.md` whose return trigger names an intent:", ""]
        for p in data["parked"]:
            out.append(f"- {p['intent']} — {p['item']} ({p['status']}; returns when: {p['returns_when']})")
    out += ["", "## Reserved", ""]
    if data["reserved"] or data.get("mapped"):
        if data["reserved"]:
            out.append(f"Numbers held by `{data.get('roadmap') or '_attic/roadmap.md'}` rows with no intent file yet:")
            out.append("")
            for r in data["reserved"]:
                out.append(f"- `{r['slug']}` — {r['appetite'] or 'appetite not set'}; depends on {r['depends_on'] or '—'}")
        if data.get("mapped"):
            out.append("")
            out.append("Reserved rows a mapping hands to the intent that carries them:")
            out.append("")
            for r in data["mapped"]:
                out.append(f"- `{r['slug']}` → intent `{r['intent']}`")
    else:
        out.append("None: every roadmap row has its file." if data.get("roadmap")
                   else "None: no roadmap file to read (`[intents] roadmap` names one).")
    out += ["", "## Blockers", ""]
    if data["blockers"]:
        out.append("Every held row (⏸/⛔) and active `memory/blockers.md` entry across the features, with what releases it:")
        out.append("")
        for b in data["blockers"]:
            glyph = "⏸" if b["kind"] == "held" else "⛔"
            tail = "" if b["release"] in b["reason"] else f" — release: {b['release']}"
            out.append(f"- {b['feature']} {b['id']} {glyph} — {b['reason']}{tail}")
    else:
        out.append("None.")
    out += ["", "## Resume", "",
            f"- Last sweep: {data['swept']['date']} at {data['swept']['sha'] or 'no commit'}" + (f" (default branch {data['default_branch']})" if data.get("default_branch") else ""),
            (f"- Next: {data['next']['intent']} — {data['next']['reason']}" if data.get("next") and data["next"].get("intent")
             else f"- Next: none eligible — {data['next']['reason']}" if data.get("next") else "- Next: none recommended yet"),
            (f"- Command: {data['next']['command']}" if data.get("next") and data["next"].get("command")
             else "- Command: `dkify intent sweep --dry-run`")]
    if data.get("next") and data["next"].get("excluded"):
        out.append("- Not eligible: " + "; ".join(f"{x['intent']} ({x['reason']})" for x in data["next"]["excluded"]))
    if data.get("path"):
        out += ["- Cleanup path:"] + [f"  {n + 1}. {item['text']}" + (f" — {'; '.join(item['evidence'])}" if item.get("evidence") else "")
                                      + (f" → `{item['command']}`" if item.get("command") else "")
                                      for n, item in enumerate(data["path"])]
    return "\n".join(out) + "\n"


def write_board(project: Path, data: dict) -> tuple[Path, bool]:
    """Splice the rendered block into `.dk/intents/STATUS.md` between the markers; text outside them is the person's.
    A file without markers keeps its text above the block. Returns (path, changed); unchanged bytes are not rewritten."""
    from dkify import context

    path = project / BOARD
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not existing:
        existing = ("# Intents board\n\nGenerated by `dkify intent status --write` between the markers; text outside them is yours. "
                    "`dkify intent sweep` moves each intent's `status:` to what the tree proves; this file shows the result.\n\n")
    new = context.replace_block(existing, render_board(data), context.MD_START, context.MD_END)
    if path.is_file() and path.read_text(encoding="utf-8") == new:
        return path, False
    _write_through(path, new)
    return path, True


def cmd_status(args) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", "not a dkify project: run `dkify init` here first", log=False)
        return 2
    if paths.git_root(project) is None:
        emit.event("error", "intent status reads the refs, and this directory is not a git repository", log=False)
        return 2
    if not any(NUMBER.match(p.name) for p in (project / ".dk" / "intents").glob("*.md")):
        emit.event("error", "no intents: .dk/intents/ holds nothing to show", log=False)
        return 3
    try:
        data = board(project)
    except SweepError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    written = None
    if getattr(args, "write", False):
        path, changed = write_board(project, data)
        written = {"path": path.relative_to(project).as_posix(), "changed": changed}
        emit.event("intent.board", f"{written['path']} {'written' if changed else 'unchanged'}", **written)
    drift = data["drift"]
    human = (f"{len(data['intents'])} intent(s), {len(data['reserved'])} reserved, {len(data['blockers'])} blocker(s)"
             + (f"; {len(drift)} whose file status lags the evidence: run `dkify intent sweep`" if drift else "")
             + (f"\n{written['path']} {'written' if written['changed'] else 'unchanged'}" if written else ""))
    emit.result({**data, "written": written}, human)
    return 0


# ----------------------------------------------------------------------------- the cleanup path and the next intent (R3)


@dataclass
class PathItem:
    """One step of the cleanup path: the rows that would finish an in-progress intent, a hold whose condition is met
    (or not yet), or a blocker only a person can clear."""

    intent: str
    feature: str
    kind: str                  # open-rows | hold | releasable-hold | person
    id: str | None
    text: str
    evidence: list[str] = field(default_factory=list)
    remaining: int = 0
    command: str = ""

    def as_dict(self) -> dict:
        return {"intent": self.intent, "feature": self.feature, "kind": self.kind, "id": self.id, "text": self.text,
                "evidence": self.evidence, "remaining": self.remaining, "command": self.command}


@dataclass
class Recommendation:
    intent: str | None          # None: nothing is eligible; `excluded` says why, intent by intent
    reason: str
    command: str
    candidates: list[str] = field(default_factory=list)       # every eligible intent, in the rule's order
    excluded: list[tuple[str, str]] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"intent": self.intent, "reason": self.reason, "command": self.command, "candidates": self.candidates,
                "excluded": [{"intent": i, "reason": r} for i, r in self.excluded]}


def appetite_rank(text: str) -> int:
    return APPETITE_RANK.get(" ".join(str(text or "").lower().split()), len(APPETITE_RANK) + 1)


def _dependency_id(value: str) -> str | None:
    m = re.match(r"^\s*(\d{3,})", str(value))
    return m[1] if m else None


def _dependant_index(report: Report) -> dict[str, list[str]]:
    """One pass over the edges, preserving report order and counting each dependant once."""
    index: dict[str, list[str]] = {}
    for state in report.states:
        if state.derived in ("complete", "superseded"):
            continue
        for parent in {_dependency_id(d) for d in state.depends_on}:
            if parent and parent != state.id:
                index.setdefault(parent, []).append(state.id)
    return index


def dependants(report: Report, intent_id: str) -> list[str]:
    return _dependant_index(report).get(intent_id, [])


def prs_since(project: Path, e: Evidence) -> int | None:
    """The PRs that followed a landing: first-parent commits on the default branch after it — one per PR on a protected
    branch whatever the merge method (a `--merges` count over-counted branch-internal merges and saw nothing under squash
    or rebase). The base is `land.json`'s merge sha; else the folder's last commit when it sits on the first-parent line;
    else the first-parent commit that brought it in (the feature's own landing merge, which is not a PR that followed)."""
    branch = e.default_branch
    if not branch:
        return None
    base = e.landing
    if not base:
        last = e.last_commit
        if not last:
            return None
        line = paths.git(project, "rev-list", "--first-parent", branch)
        if line is None:
            return None
        full = paths.git(project, "rev-parse", "--verify", "-q", f"{last}^{{commit}}")
        last = full.strip() if full else last
        if last in set(line.split()):
            base = last
        else:
            path = (paths.git(project, "rev-list", "--first-parent", "--ancestry-path", f"{last}..{branch}") or "").split()
            if not path:
                return None
            base = path[-1]
    out = paths.git(project, "rev-list", "--first-parent", "--count", f"{base}..{branch}")
    return int(out.strip()) if out and out.strip().isdigit() else None


def releasable(project: Path, e: Evidence, reason: str, today: str) -> tuple[str, list[str]]:
    """A hold's kind and evidence: `releasable-hold` when its reason names a PR count now reached or a date now
    passed; `hold` otherwise (the reason, and how far it is)."""
    if m := NEEDS_PRS.search(reason):
        need = int(m[1])
        have = prs_since(project, e)
        if have is None:
            return "hold", [f"needs {need} PRs; the PR count after the landing is unknown (no default branch or no landing commit)"]
        text = f"{have} of {need} PRs (first-parent commits on {e.default_branch}) after the landing"
        return ("releasable-hold" if have >= need else "hold"), [text]
    if m := UNTIL.search(reason):
        day = m[1]
        passed = day < today   # "has passed": today itself has not
        return ("releasable-hold" if passed else "hold"), [f"{'past' if passed else 'until'} {day} (today {today})"]
    return "hold", ["no count or date in the reason: a person releases it"]


def cleanup_path(project: Path, report: Report, *, index: dict[str, list[str]] | None = None) -> list[PathItem]:
    """FR-007: per in-progress intent its remaining rows (ordered by how many, then appetite, then what it unblocks),
    then every hold with whether its condition is met, then the blockers only a person can clear. Proposes only."""
    from dkify import intent

    if index is None:
        index = _dependant_index(report)
    today = report.date or intent.today()
    rows: list[PathItem] = []
    holds: list[PathItem] = []
    people: list[PathItem] = []
    for s in report.states:
        waiting = index.get(s.id, [])
        for e in s.features:
            if s.derived == "in-progress" and e.open:
                remaining = sorted(set(e.open) | set(e.held), key=lambda t: int(t[1:]) if t[1:].isdigit() else 0)
                head = ", ".join(remaining[:6]) + (f" … ({len(remaining)} rows)" if len(remaining) > 6 else "")
                text = (f"{s.id}: finish {e.feature}'s {len(remaining)} remaining row(s) ({len(e.open)} open"
                        + (f", {len(set(e.held) - set(e.open))} held" if set(e.held) - set(e.open) else "") + f"): {head}")
                if e.stage_state and e.stage_state != "done":
                    text += f"; stage {e.stage_state}"
                evidence = [e.summary()]
                if waiting:
                    evidence.append(f"unblocks {', '.join(waiting)}")
                rows.append(PathItem(s.id, e.feature, "open-rows", None, text, evidence, len(remaining),
                                     f"/dk-implement {e.feature}" if e.ref is None else f"/dk-implement {e.feature} (on ref {e.ref})"))
            for tid in e.held:
                reason = e.held_reasons.get(tid, "held")
                kind, why = releasable(project, e, reason, today)
                verb = "release" if kind == "releasable-hold" else "hold"
                release = (f"drop the ⏸ on {tid} in .dk/specs/{e.feature}/tasks.md and note it: /dk-stage replan --note \"released {tid}: {why[0]}\""
                           if kind == "releasable-hold" else "")
                holds.append(PathItem(s.id, e.feature, kind, tid, f"{s.id}: {verb} {e.feature} {tid} — {_plain(reason)}", why, 1, release))
            for entry in e.blocker_entries:
                people.append(PathItem(s.id, e.feature, "person", entry["id"],
                                       f"{s.id}: {e.feature} {entry['id']} — {_plain(entry['title'])}: {_plain(entry['needs'] or 'a person decides')}",
                                       [f"active in .dk/specs/{e.feature}/memory/blockers.md"], 1, ""))
    by_id = {s.id: s for s in report.states}
    rows.sort(key=lambda p: (p.remaining, appetite_rank(by_id[p.intent].appetite), -len(index.get(p.intent, [])), p.intent))
    holds.sort(key=lambda p: (p.kind != "releasable-hold", p.intent, p.id or ""))
    people.sort(key=lambda p: (p.intent, p.id or ""))
    return rows + holds + people


def _priority(state: State, waiting: list[str]) -> tuple[tuple, str]:
    """Use exact fractions for scoring. Unreviewed work retains the appetite order."""
    cost = {"S": 1, "M": 2, "L": 3}.get(state.complexity)
    score: Fraction | int
    if cost and state.value is not None and state.impact is not None:
        total = int(state.value + state.impact)
        score = Fraction(total, cost)
        basis = f"value {state.value} + impact {state.impact} over {state.complexity} = {total}/{cost}"
    else:
        score = -appetite_rank(state.appetite)
        basis = f"incomplete score, appetite {state.appetite or 'unset'}"
    key = (not state.now, -score, -len(waiting), int(state.id), state.id)
    noun = "dependant" if len(waiting) == 1 else "dependants"
    why = f"now={str(state.now).lower()}, {basis}, {len(waiting)} {noun}, id {state.id}"
    return key, why


def recommend(project: Path, report: Report, *, index: dict[str, list[str]] | None = None) -> Recommendation:
    """Rank unambiguous ready intents with complete, unambiguous dependencies. Never start, plan or merge anything."""
    if index is None:
        index = _dependant_index(report)
    counts = Counter(s.id for s in report.states)
    by_id = {s.id: s for s in report.states if counts[s.id] == 1}
    eligible: list[State] = []
    exclusions: dict[str, str] = {}
    for s in report.states:
        if s.derived != "ready":
            continue
        if counts[s.id] > 1:
            exclusions[s.id] = f"duplicate intent ID {s.id} ({counts[s.id]} files)"
            continue
        if s.missing:
            exclusions[s.id] = ", ".join(s.missing)
            continue
        why = []
        for d in s.depends_on:
            did = _dependency_id(d)
            dep = by_id.get(did or "")
            if did and counts[did] > 1:
                why.append(f"{did} ambiguous (duplicate intent ID)")
            elif dep is None:
                why.append(f"{did or d} unknown (no intent file)")
            elif dep.derived != "complete":
                why.append(f"{did} {dep.derived}")
        if why:
            exclusions[s.id] = "depends on " + "; ".join(why)
        else:
            eligible.append(s)
    excluded = list(exclusions.items())
    if not eligible:
        ready = [s.id for s in report.states if s.derived == "ready"]
        summary = "none eligible" if len(counts) < len(report.states) else "none with every dependency complete"
        why = ("no `ready` intent" if not ready else
               f"{len(ready)} ready intent(s), {summary}: " + "; ".join(f"{i} {r}" for i, r in excluded))
        return Recommendation(None, why, "", [], excluded, exclusions)
    priorities = {s.id: _priority(s, index.get(s.id, [])) for s in eligible}
    ranked = sorted(eligible, key=lambda s: priorities[s.id][0])
    reasons = exclusions | {iid: why for iid, (_, why) in priorities.items()}
    best = ranked[0]
    waiting = index.get(best.id, [])
    reason = (f"ready with every dependency complete; {reasons[best.id]}; "
              + (f"unblocks {', '.join(waiting)}" if waiting else "unblocks nothing yet"))
    command = f"/dk-auto .dk/intents/{best.path.name}"
    return Recommendation(best.id, reason, command, [s.id for s in ranked], excluded, reasons)
