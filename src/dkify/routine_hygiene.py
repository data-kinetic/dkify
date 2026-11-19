"""dk-routine-hygiene (dk#722): repair what is mechanical by PR, file the rest once per cause.

- **Repair.** An intent whose kind owns an appendix (`ops`, `bugfix`, `refactor`, `spike`) but lacks it (dk#554) gets
  the packaged template's empty appendix appended. The repair is made in a throwaway worktree of the default branch,
  committed on `routine/hygiene-<run_id>`, pushed, and opened as one PR (`branch.push`, `pr.open`). While a
  `routine/hygiene-*` PR is open, no second one is opened: the next run after it merges finds nothing to repair.
- **File.** Duplicate feature numbers under `.dk/specs/` (dk#555) are one finding per number; nothing is renamed,
  because renumbering moves history and branches. Every other intent shape violation is one `intent-shape` finding.
  `dkify health` findings of severity warn or error are one finding per section; `info` is advice, not a problem.

`--from DIR` reads `issues.json` and `heads.json` (open PR head branches) and records an opened PR in `opened.json`;
the branch is still pushed to the checkout's `origin`, so tests use a local bare origin. [NSHLL] [NOLOG]
"""

from __future__ import annotations

import argparse
import re
import shutil
import tempfile
from pathlib import Path

from dkify import emit, routine, routine_file

NAME = "hygiene"
BRANCH = "routine/hygiene-"
SKIP = ("README.md", "STATUS.md")
FEATURE = re.compile(r"^(\d{3,})-")
SourceDown = routine_file.SourceDown


class GitHub(routine_file.GitHub):
    def open_heads(self) -> list[str]:
        if self.dir is not None:
            return list(self.fixture("heads.json"))
        rows = self.lines("api", "--paginate", f"repos/{self.repo}/pulls?state=open&per_page=100",
                          "--jq", ".[] | {ref: .head.ref}")
        return [r["ref"] for r in rows]

    def open_pr(self, branch: str, base: str, title: str, body: str) -> str:
        if self.dir is not None:
            try:
                opened = list(self.fixture("opened.json"))
            except SourceDown:
                opened = []
            opened.append({"head": branch, "base": base, "title": title, "body": body})
            self.save_fixture("opened.json", opened)
            return branch
        return self.gh("pr", "create", "--repo", self.repo, "--head", branch, "--base", base, "--title", title,
                       "--body", body).strip() or branch


def _git(cwd: Path, *args: str, timeout: float = 120) -> int:
    from dkify import proc

    code, _out, _err, _ = proc.run(["git", *args], cwd=cwd, timeout=timeout, watchdog=False)
    return code


def appendix_text(kind: str) -> str | None:
    """The packaged template's appendix section for `kind`, heading included, or None if the kind owns none."""
    from dkify import intent

    name = intent.APPENDICES.get(kind)
    if name is None:
        return None
    lines, keep = [], False
    for line in intent.body_for(kind).splitlines():
        if line.startswith("## "):
            keep = line[3:].strip() == name
        if keep:
            lines.append(line)
    return "\n".join(lines).strip() + "\n"


def intents(root: Path) -> list[Path]:
    d = root / ".dk" / "intents"
    return sorted(p for p in d.glob("*.md") if p.name not in SKIP) if d.is_dir() else []


def survey(root: Path) -> tuple[list[Path], list[str]]:
    """(intents missing their kind's appendix, `name: violation` for every other intent that fails its check)."""
    from dkify import intent

    missing, broken = [], []
    for path in intents(root):
        try:
            doc = intent.Document(path)
        except intent.IntentError:
            broken.append(f"{path.name}: unreadable")
            continue
        if not doc.appendix_present() and appendix_text(str(doc.meta.get("kind") or "")):
            missing.append(path)
            continue
        found = intent.first_violation(doc)
        if found is not None:
            broken.append(f"{path.name}: {found.code} (line {found.line})")
    return missing, broken


def repair(paths: list[Path]) -> list[Path]:
    """Append each intent's missing appendix, temp-then-replace. Returns the files changed."""
    from dkify import intent

    changed = []
    for path in paths:
        doc = intent.Document(path)
        text = appendix_text(str(doc.meta.get("kind") or ""))
        if text is None or doc.appendix_present():
            continue
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(doc.text.rstrip("\n") + "\n\n" + text, encoding="utf-8")
        tmp.replace(path)
        changed.append(path)
    return changed


def duplicates(root: Path) -> dict[str, list[str]]:
    """Feature number -> the feature directories that share it, for every number used more than once."""
    d = root / ".dk" / "specs"
    by: dict[str, list[str]] = {}
    for p in sorted(d.iterdir()) if d.is_dir() else []:
        m = FEATURE.match(p.name)
        if p.is_dir() and m:
            by.setdefault(m.group(1), []).append(p.name)
    return {n: names for n, names in by.items() if len(names) > 1}


def health_findings(root: Path) -> list[dict]:
    from dkify import health

    data = health.report(root)
    out = []
    for section in health.SECTIONS:
        rows = [f for f in data.get(section, {}).get("findings", []) if f.get("severity") in ("warn", "error")]
        if rows:
            listing = "\n".join(f"{f['severity']}: {f['file']}: {f['rule']}" for f in rows)
            out.append(routine_file.finding(f"health-{section.replace('_', '-')}", "improve",
                                            f"`dkify health` {section}: {len(rows)} problem(s)", "health", listing))
    return out


def findings(root: Path, broken: list[str]) -> list[dict]:
    out = [routine_file.finding(f"duplicate-feature-{n}", "bug", f"feature number {n} is used {len(names)} times",
                                "specs", "\n".join(names)) for n, names in sorted(duplicates(root).items())]
    if broken:
        out.append(routine_file.finding("intent-shape", "bug", f"{len(broken)} intent(s) fail `dkify intent check`",
                                        "intents", "\n".join(broken)))
    return out + health_findings(root)


def held_paths(project: Path) -> set[str]:
    """The files every open task (`dkify task begin`, a live factory or swarm lane) declares. Hygiene leaves them."""
    from dkify import taskrun

    from dkify import proc

    roots = [project]
    code, out, _, _ = proc.run(["git", "worktree", "list", "--porcelain"], cwd=project, timeout=30, watchdog=False)
    if code == 0:  # a swarm task's pointer lives in its own worktree: read every live one
        roots += [Path(line[9:]) for line in out.decode("utf-8", "replace").splitlines()
                  if line.startswith("worktree ") and Path(line[9:]).resolve() != project.resolve()]
    held: set[str] = set()
    for root in roots:
        for task_id, pointer in taskrun.open_tasks(root).items():
            try:
                row = taskrun.load_row(root, pointer.get("feature"), task_id)[3]
            except Exception:  # noqa: BLE001 - an unreadable lane holds nothing we can name
                continue
            held |= {str(f).strip("`") for f in row.files}
    return held


def default_branch(project: Path) -> str | None:
    from dkify import routine_sweep

    return routine_sweep.default_branch(project)


def open_repair(project: Path, run: routine.Run, gh: GitHub) -> None:
    """Find missing appendices on the default branch; fix them on a branch and open one PR."""
    base = default_branch(project)
    if base is None:  # origin/HEAD unset: the repair's base is unknown, so no repair PR
        run.sources.append({"name": "origin", "status": "unavailable", "detail": "default-branch-unknown"})
        return
    if _git(project, "fetch", "--quiet", "origin", base, timeout=300) != 0:
        run.sources.append({"name": "origin", "status": "unavailable", "detail": "git-fetch-failed"})
        return
    try:
        heads = gh.open_heads()
    except SourceDown as exc:
        run.sources.append({"name": "open-prs", "status": "unavailable", "detail": str(exc)})
        return  # cannot tell whether a repair PR is already open: open none
    run.sources.append({"name": "open-prs", "status": "ok", "detail": f"{len(heads)} open"})
    branch = BRANCH + run.run_id.lower()
    scratch = Path(tempfile.mkdtemp(prefix="dk-hygiene-"))
    tree = scratch / "tree"
    try:
        if _git(project, "worktree", "add", "--quiet", "--detach", str(tree), f"refs/remotes/origin/{base}") != 0:
            run.sources.append({"name": "worktree", "status": "unavailable", "detail": "git-worktree-failed"})
            return
        missing, _ = survey(tree)
        held = held_paths(project)
        kept = [p for p in missing if str(p.relative_to(tree)) in held]
        missing = [p for p in missing if p not in kept]
        run.sources.append({"name": "appendices", "status": "ok", "detail": f"{len(missing)} missing on {base}"
                            + (f"; {len(kept)} held by a live lane, left" if kept else "")})
        if not missing:
            return
        if any(h.startswith(BRANCH) for h in heads):
            run.sources.append({"name": "open-prs", "status": "ok", "detail": "a hygiene PR is already open"})
            return
        names = ", ".join(p.name for p in missing)
        if routine.check_action(run, "branch.push") or run.dry_run:
            routine.append_action(run, "branch.push", branch, "intent-appendix")
            routine.append_action(run, "pr.open", branch, "intent-appendix")
            return
        changed = repair(missing)
        rel = [str(p.relative_to(tree)) for p in changed]
        message = f"fix(intents): add the missing kind appendix to {len(rel)} intent(s)\n\n{names}\n"
        ok = (_git(tree, "switch", "--quiet", "-c", branch) == 0 and _git(tree, "add", "--", *rel) == 0
              and _git(tree, "commit", "--quiet", "-m", message) == 0
              and _git(tree, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", timeout=300) == 0)
        routine.append_action(run, "branch.push", branch, "intent-appendix", "done" if ok else "failed",
                              "" if ok else "git-push-failed")
        if not ok:
            return
        body = (f"`dk-routine-hygiene` added the packaged template's empty kind appendix to: {names}.\n\n"
                "Each intent now passes its kind rule; fill the appendix when the work is logged.")
        try:
            gh.open_pr(branch, base, f"fix(intents): add the missing kind appendix ({len(rel)})", body)
        except SourceDown as exc:
            routine.append_action(run, "pr.open", branch, "intent-appendix", "failed", str(exc))
        else:
            routine.append_action(run, "pr.open", branch, "intent-appendix")
    finally:
        _git(project, "worktree", "remove", "--force", str(tree))
        shutil.rmtree(scratch, ignore_errors=True)
        _git(project, "worktree", "prune")


def run_hygiene(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    gh = GitHub(project, repo, source_dir)

    def work(run: routine.Run) -> None:
        if source_dir is None and routine._repo(project) != repo:
            # the repair is pushed to origin and the PR opened in `repo`: they must be one repository (as sweep)
            run.sources.append({"name": "origin", "status": "unavailable", "detail": "repo-mismatch"})
            return
        open_repair(project, run, gh)
        _, broken = survey(project)
        routine_file.file_read(run, gh, findings(project, broken))

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_hygiene(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)
