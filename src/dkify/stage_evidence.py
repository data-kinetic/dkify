"""Stage closure judged from recorded evidence (030 Stage 2, DKOSPLAT-77b). [NOLOG]

A ✅ in `stage-status.md` is the claim; a `**Closed by**:` line is the evidence. This
module is the judge between them: it asks git whether the evidence commit exists here,
whether it is on the default branch, and whether its CI run concluded `success`, and
derives one closure per stage (FR-022). The table, first match wins (data-model.md):

    1  mark ≠ ✅                                              open
    2  ✅, no evidence                                         claimed
    3  ✅, evidence, `git cat-file -e <sha>^{commit}` fails    unverifiable (remedy: git fetch)
    4  ✅, evidence, sha off the default branch or CI ≠ success  contradicted
    5  otherwise                                              verified

The default branch is `origin/HEAD`, falling back to `main` (research R6). With no git
repository every ✅ stage with evidence is `unverifiable`, and the reason says so.

Nothing here writes: closure is computed at read time and never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dkify.pipeline import gitops
from dkify.pipeline.stage import Stage

#: The closure vocabulary, in table order — the `dk.stage-status.v2` enum is built from it.
CLOSURES = ("verified", "claimed", "unverifiable", "contradicted", "open")
#: `closure_reason` is bounded by the v2 contract.
REASON_MAX = 200
FALLBACK_BRANCH = "main"


@dataclass(frozen=True)
class Closure:
    """One stage's derived closure and why it is not `verified`.

    `reason` is None when the stage is verified, or open without evidence — the two cases
    with nothing to explain (contracts/dk.stage-status.v2.md)."""

    closure: str
    reason: str | None = None

    @property
    def verified(self) -> bool:
        return self.closure == "verified"


def _git_ok(root: Path, *args: str) -> str | None:
    """stdout of a git command that succeeded; None when it failed or git is absent."""
    try:
        proc = gitops._git(root, *args, check=False)
    except OSError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def default_branch(root: Path) -> str | None:
    """The ref ancestry is judged against: `origin/HEAD`'s target, else `main`.

    None when `root` is not inside a git repository — there is no branch to judge by."""
    if _git_ok(root, "rev-parse", "--git-dir") is None:
        return None
    return _git_ok(root, "rev-parse", "--abbrev-ref", "origin/HEAD") or FALLBACK_BRANCH


def _short(sha: str) -> str:
    return f"{sha[:12]}…"


def _bounded(reason: str) -> str:
    return reason if len(reason) <= REASON_MAX else reason[:REASON_MAX - 1] + "…"


def judge(stage: Stage, root: Path, branch: str | None) -> Closure:
    """Derive `stage`'s closure against `branch` in the repository at `root`.

    `branch` is `default_branch(root)`, resolved once by the caller for every stage; None
    means no git repository."""
    return Closure(*_derive(stage, root, branch))


def closure_reason(stage: Stage, root: Path, branch: str | None) -> str | None:
    """Why `stage` is not `verified` (FR-022); None when it is, or is open without evidence."""
    return judge(stage, root, branch).reason


def _derive(stage: Stage, root: Path, branch: str | None) -> tuple[str, str | None]:
    ev = stage.evidence
    if not stage.closed:
        if ev is None:
            return "open", None
        # Clarification Q3: evidence without the claim proves nothing is closed.
        return "open", _bounded(f"not marked ✅; evidence {_short(ev.sha)} is recorded but not claimed")
    if ev is None:
        return "claimed", "marked ✅ with no **Closed by**: evidence"
    if branch is None:
        return "unverifiable", _bounded(f"no git repository here to check sha {_short(ev.sha)}")
    if _git_ok(root, "cat-file", "-e", f"{ev.sha}^{{commit}}") is None:
        return "unverifiable", _bounded(
            f"sha {_short(ev.sha)} is not in this clone — run `git fetch` and verify again")
    if _git_ok(root, "rev-parse", "--verify", "--quiet", f"{branch}^{{commit}}") is None:
        return "unverifiable", _bounded(
            f"default branch {branch} does not resolve here — run `git fetch` and verify again")
    if not gitops.is_ancestor(root, ev.sha, rev=branch):
        return "contradicted", _bounded(f"sha {_short(ev.sha)} not on {branch}")
    if ev.ci_conclusion != "success":
        return "contradicted", _bounded(f"CI concluded {ev.ci_conclusion}, not success: {ev.ci_url}")
    return "verified", None
