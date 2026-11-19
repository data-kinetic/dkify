"""dk-routine-sweep (dk#722): delete the remote branches the default branch provably contains, and nothing else.

The rule (dk-home's `scripts/sweep/sweep.py`): a branch goes only when `git merge-base --is-ancestor` proves the
default branch contains it **and** no open PR or worktree holds it. `gh-readonly-queue/*` and the default branch are
never touched. If the open-PR source does not answer, no remote branch is deleted at all: a held branch cannot be
told from a free one. Dead worktree entries are pruned. Local branches belong to whoever made them and are left.

A squash-merged branch is not an ancestor of anything, so it is never deleted: safe by design. Deletion is
`git push origin --delete <branch>` (an argv list through `proc.run`), so it works the same against GitHub and a
local bare origin in tests. `--from DIR` reads the open PRs' head branches from `heads.json`. [NSHLL]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from dkify import emit, routine, routine_file

NAME = "sweep"
SPARED = ("gh-readonly-queue/",)
SourceDown = routine_file.SourceDown


def _git(project: Path, *args: str, timeout: float = 120, stderr: bool = False) -> tuple[int, str]:
    from dkify import proc

    code, out, err, _ = proc.run(["git", *args], cwd=project, timeout=timeout, watchdog=False)
    return code, (out + err if stderr else out).decode("utf-8", "replace")


def default_branch(project: Path) -> str:
    code, out = _git(project, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return out.strip().removeprefix("origin/") if code == 0 and out.strip() else "main"


def remote_branches(project: Path) -> list[str]:
    code, out = _git(project, "for-each-ref", "--format=%(refname:strip=3)", "refs/remotes/origin")
    return sorted(b for b in out.split() if b and b != "HEAD") if code == 0 else []


def worktree_branches(project: Path) -> set[str]:
    code, out = _git(project, "worktree", "list", "--porcelain")
    return {line.removeprefix("branch refs/heads/") for line in out.splitlines() if line.startswith("branch ")} \
        if code == 0 else set()


def contained(project: Path, branch: str, default: str) -> bool:
    code, _ = _git(project, "merge-base", "--is-ancestor", f"refs/remotes/origin/{branch}",
                   f"refs/remotes/origin/{default}")
    return code == 0


def candidates(project: Path, default: str, open_heads: set[str]) -> tuple[list[str], dict[str, str]]:
    """(branches to delete, why each other branch is kept)."""
    held = worktree_branches(project)
    delete, kept = [], {}
    for branch in remote_branches(project):
        if branch == default:
            kept[branch] = "default"
        elif branch.startswith(SPARED):
            kept[branch] = "merge-queue"
        elif branch in open_heads:
            kept[branch] = "open-pr"
        elif branch in held:
            kept[branch] = "worktree"
        elif not contained(project, branch, default):
            kept[branch] = "not-contained"
        else:
            delete.append(branch)
    return delete, kept


def open_heads(project: Path, repo: str, source_dir: Path | None) -> set[str]:
    gh = routine_file.GitHub(project, repo, source_dir)
    if source_dir is not None:
        return set(gh.fixture("heads.json"))
    rows = gh.lines("api", "--paginate", f"repos/{repo}/pulls?state=open&per_page=100", "--jq", ".[] | {ref: .head.ref}")
    return {r["ref"] for r in rows}


def run_sweep(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    def work(run: routine.Run) -> None:
        code, _ = _git(project, "fetch", "--quiet", "--prune", "origin", timeout=300)
        run.sources.append({"name": "origin", "status": "ok" if code == 0 else "unavailable",
                            "detail": "fetched" if code == 0 else "git-fetch-failed"})
        try:
            heads = open_heads(project, repo, source_dir)
        except SourceDown as exc:
            run.sources.append({"name": "open-prs", "status": "unavailable", "detail": str(exc)})
            routine.append_finding(run, "source-unavailable-open-prs", "unknown",
                                   "dk-routine-sweep could not read the open PRs; it deleted nothing", "open-prs",
                                   f"source: open-prs\nerror: {exc}")
            return  # fail closed: a held branch cannot be told from a free one
        run.sources.append({"name": "open-prs", "status": "ok", "detail": f"{len(heads)} open"})
        default = default_branch(project)
        delete, kept = candidates(project, default, heads)
        run.sources.append({"name": "branches", "status": "ok",
                            "detail": f"{len(delete)} contained, {len(kept)} kept"})
        for branch in delete:
            if routine.check_action(run, "ref.delete") or run.dry_run:
                routine.append_action(run, "ref.delete", branch, "contained")
                continue
            code, _ = _git(project, "push", "--quiet", "origin", "--delete", branch, timeout=300)
            routine.append_action(run, "ref.delete", branch, "contained", "done" if code == 0 else "failed",
                                  "" if code == 0 else "git-push-delete-failed")
        code, out = _git(project, "worktree", "prune", "--dry-run", "--verbose", stderr=True)
        if code == 0 and out.strip():
            if run.dry_run:
                routine.append_action(run, "worktree.prune", "dead worktrees", "dead-worktree")
            else:
                code, _ = _git(project, "worktree", "prune")
                routine.append_action(run, "worktree.prune", "dead worktrees", "dead-worktree",
                                      "done" if code == 0 else "failed")

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_sweep(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    return routine_file.exit_code(run)

