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

The branch evidence is judged against is, first match wins: `--branch` (the caller's
`override`), `stage_evidence.branch` in `.dk/config.yaml`, `origin/HEAD`, then `main`
(research R6). The override exists because 3.x stages merge into `release/3.0` once `main`
is the 3.5 rebuild; judged against `origin/HEAD` they would all read `contradicted`. With
no git repository every ✅ stage with evidence is `unverifiable`, and the reason says so.

Nothing here writes: closure is computed at read time and never stored. `collect` is the
other half — it gathers the evidence `write_evidence` records, from `gh`, the Actions
environment or the operator (research R6), and raises `EvidenceUnavailable` (exit 2, with
the remedy) rather than guess.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from dkify.pipeline import gitops
from dkify.pipeline.stage import Stage, StageEvidence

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


def _git_ok(root: Path, *args: str) -> str | None:
    """stdout of a git command that succeeded; None when it failed or git is absent."""
    try:
        proc = gitops._git(root, *args, check=False)
    except OSError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def configured_branch(root: Path) -> str | None:
    """`stage_evidence.branch` from the project's `.dk/config.yaml`, or None.

    Read from the git toplevel holding `root` (the project root), so a caller in a
    subdirectory sees the same setting."""
    from dkify.config import read_config

    top = _git_ok(root, "rev-parse", "--show-toplevel")
    block = read_config(Path(top) if top else Path(root)).get("stage_evidence")
    branch = block.get("branch") if isinstance(block, dict) else None
    return branch.strip() if isinstance(branch, str) and branch.strip() else None


def default_branch(root: Path, override: str | None = None) -> str | None:
    """The ref ancestry is judged against. First match wins: `override` (`--branch`),
    `stage_evidence.branch` in `.dk/config.yaml`, `origin/HEAD`'s target, then `main`.

    A named branch is used as given, even when it does not resolve: the judge then reports
    `unverifiable` naming it, rather than silently judging against something else. None
    when `root` is not inside a git repository — there is no branch to judge by."""
    if _git_ok(root, "rev-parse", "--git-dir") is None:
        return None
    named = (override or "").strip() or configured_branch(root)
    if named:
        # CI and fresh clones carry `origin/<name>` but no local `<name>`, and git does not
        # map one to the other: judge against the remote-tracking ref then.
        if (_git_ok(root, "rev-parse", "--verify", "--quiet", f"{named}^{{commit}}") is None
                and _git_ok(root, "rev-parse", "--verify", "--quiet",
                            f"origin/{named}^{{commit}}") is not None):
            return f"origin/{named}"
        return named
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


def _branch_refs(root: Path, branch: str) -> list[str]:
    """The refs that stand for `branch` here and resolve: `branch` itself and, for a local
    name, its `origin/<branch>` too. A local branch left behind its upstream must not turn a
    merged stage `contradicted` after `git fetch` — the remedy this tool prints — which
    updates only `origin/*`. A SHA on either ref is on the branch."""
    candidates = [branch]
    if not branch.startswith("origin/"):
        candidates.append(f"origin/{branch}")
    return [ref for ref in candidates
            if _git_ok(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is not None]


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
    refs = _branch_refs(root, branch)
    if not refs:
        return "unverifiable", _bounded(
            f"default branch {branch} does not resolve here — run `git fetch` and verify again")
    if not any(gitops.is_ancestor(root, ev.sha, rev=ref) for ref in refs):
        return "contradicted", _bounded(f"sha {_short(ev.sha)} not on {' or '.join(refs)}")
    if ev.ci_conclusion != "success":
        return "contradicted", _bounded(f"CI concluded {ev.ci_conclusion}, not success: {ev.ci_url}")
    return "verified", None


# ── Evidence sources (research R6, contracts/feature-cli.md) ─────────────────────────────

#: Every subprocess a source runs — `git rev-parse`, `gh pr view`, `gh run list` — is bounded.
SOURCE_TIMEOUT_S = 30
#: GitHub's conclusion vocabulary, passed through verbatim (data-model.md StageEvidence).
CI_CONCLUSIONS = ("success", "failure", "cancelled", "timed_out", "skipped", "neutral",
                  "action_required", "stale")
_FAILED = ("failure", "cancelled", "timed_out")
_PASSED = ("success", "skipped")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_MANUAL_REMEDY = "or record it by hand with --sha S --ci-url U --ci-conclusion C"


class EvidenceUnavailable(Exception):
    """No evidence could be gathered. The message names the remedy; nothing is written."""

    exit_code = 2


def _run(root: Path, argv: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, cwd=str(root), capture_output=True, text=True,
                              check=False, timeout=SOURCE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise EvidenceUnavailable(
            f"`{' '.join(argv[:3])}` timed out after {SOURCE_TIMEOUT_S}s — retry, "
            f"{_MANUAL_REMEDY}") from None
    except OSError as exc:
        raise EvidenceUnavailable(f"could not run {argv[0]}: {exc}") from None


def resolve_sha(root: Path, rev: str) -> str:
    """`rev` (`HEAD`, a short SHA, a ref) as the 40-hex commit it names here."""
    proc = _run(root, ["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"])
    sha = proc.stdout.strip()
    if proc.returncode != 0 or not _SHA40.match(sha):
        raise EvidenceUnavailable(
            f"{rev!r} does not resolve to a commit here — `git fetch`, or pass the full SHA")
    return sha


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conclusion(value: str) -> str:
    if value not in CI_CONCLUSIONS:
        raise EvidenceUnavailable(
            f"--ci-conclusion {value!r} is not a GitHub conclusion: {', '.join(CI_CONCLUSIONS)}")
    return value


def _gh(root: Path, *args: str) -> object:
    """Parsed JSON from `gh <args>`; exit 2 naming the remedy when gh cannot answer."""
    if shutil.which("gh") is None:
        raise EvidenceUnavailable(f"gh is not on PATH — install gh and `gh auth login`, "
                                  f"{_MANUAL_REMEDY}")
    proc = _run(root, ["gh", *args])
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise EvidenceUnavailable(
            f"`gh {' '.join(args[:2])}` failed{': ' + detail[0] if detail else ''} — "
            f"`gh auth login`, {_MANUAL_REMEDY}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise EvidenceUnavailable(f"`gh {' '.join(args[:2])}` did not return JSON") from None


def _merge_commit(root: Path, pr: int) -> str:
    view = _gh(root, "pr", "view", str(pr), "--json", "mergeCommit,url,state")
    if not isinstance(view, dict) or view.get("state") != "MERGED":
        state = view.get("state") if isinstance(view, dict) else None
        raise EvidenceUnavailable(
            f"PR #{pr} is not merged (state {state or 'unknown'}) — merge it, then record "
            "the evidence")
    sha = (view.get("mergeCommit") or {}).get("oid", "")
    if not _SHA40.match(sha):
        raise EvidenceUnavailable(f"PR #{pr} reports no merge commit — pass --sha S instead")
    return sha


def _ci_run(root: Path, sha: str, workflow: str | None) -> tuple[str, str]:
    """`(url, conclusion)` of the CI that judged `sha` (A-003).

    `gh` lists newest first; a workflow that ran more than once for the commit counts by its
    newest run. `--workflow W` takes W's run. Otherwise the runs aggregate: any failed run
    gives `failure` (its URL); all passed with at least one real `success` gives `success`;
    all skipped is not success and passes through as `skipped`; anything else passes through."""
    runs = _gh(root, "run", "list", "--commit", sha, "--json",
               "url,conclusion,workflowName,status")
    latest: dict[str, dict] = {}
    for run in runs if isinstance(runs, list) else []:
        latest.setdefault(run.get("workflowName", ""), run)
    if workflow is not None:
        if workflow not in latest:
            ran = ", ".join(sorted(latest)) or "none"
            raise EvidenceUnavailable(
                f"no CI run of workflow {workflow!r} for {_short(sha)} (ran: {ran})")
        latest = {workflow: latest[workflow]}
    if not latest:
        raise EvidenceUnavailable(
            f"no CI run for {sha} — push it and let CI run, {_MANUAL_REMEDY}")
    chosen = list(latest.values())
    if any(run.get("status") != "completed" for run in chosen):
        raise EvidenceUnavailable(f"CI still running for {_short(sha)} — record it once it ends")
    # Every run's conclusion is checked first, so no ordering (e.g. a skipped run listed
    # before an unknown one) can record a conclusion GitHub does not document.
    for run in chosen:
        if run.get("conclusion") not in CI_CONCLUSIONS:
            raise EvidenceUnavailable(
                f"gh reported conclusion {run.get('conclusion')!r} for {run.get('url')}, "
                f"which is not one GitHub documents — {_MANUAL_REMEDY}")
    for run in chosen:
        if run.get("conclusion") in _FAILED:
            return run["url"], "failure"
    if not any(run.get("conclusion") == "success" for run in chosen):
        # Every run skipped (or neutral): nothing actually judged this commit.
        return chosen[0]["url"], chosen[0].get("conclusion") or "skipped"
    for run in chosen:
        if run.get("conclusion") not in _PASSED:
            return run["url"], run["conclusion"]
    return chosen[0]["url"], "success"


def collect(root: Path, *, pr: int | None = None, sha: str | None = None,
            ci_url: str | None = None, ci_conclusion: str | None = None,
            workflow: str | None = None,
            env: Mapping[str, str] | None = None) -> StageEvidence:
    """The evidence for one stage, from the first source the inputs select (R6):

    - `--sha S --ci-url U --ci-conclusion C`           → `manual`
    - `--sha S --ci-conclusion C` inside Actions        → `actions` (this run's URL)
    - `--pr N`, or `--sha S` alone                      → `gh`

    Raises `EvidenceUnavailable` (exit 2) with the remedy when no source can answer."""
    env = os.environ if env is None else env
    if (pr is None) == (sha is None):
        raise EvidenceUnavailable("pass exactly one of --pr N or --sha S")
    if pr is not None and (ci_url or ci_conclusion):
        raise EvidenceUnavailable("--ci-url/--ci-conclusion go with --sha S, not --pr N")
    if ci_url is not None and ci_conclusion is None:
        raise EvidenceUnavailable("--ci-url needs --ci-conclusion")

    if pr is not None:
        commit = _merge_commit(root, pr)
        url, conclusion = _ci_run(root, commit, workflow)
        return StageEvidence(sha=commit, ci_url=url, ci_conclusion=conclusion,
                             recorded_at=_now(), source="gh")

    commit = resolve_sha(root, sha)
    if ci_conclusion is None:
        url, conclusion = _ci_run(root, commit, workflow)
        return StageEvidence(sha=commit, ci_url=url, ci_conclusion=conclusion,
                             recorded_at=_now(), source="gh")

    conclusion = _conclusion(ci_conclusion)
    if ci_url is not None:
        if not ci_url.startswith("https://") or any(c.isspace() for c in ci_url):
            raise EvidenceUnavailable(f"--ci-url must be an https:// URL, got {ci_url!r}")
        return StageEvidence(sha=commit, ci_url=ci_url, ci_conclusion=conclusion,
                             recorded_at=_now(), source="manual")

    needed = ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
    missing = [name for name in needed if not env.get(name)]
    if missing:
        raise EvidenceUnavailable(
            f"--ci-conclusion without --ci-url needs the Actions environment "
            f"({', '.join(missing)} unset) — pass --ci-url U too")
    url = f"{env['GITHUB_SERVER_URL'].rstrip('/')}/{env['GITHUB_REPOSITORY']}" \
          f"/actions/runs/{env['GITHUB_RUN_ID']}"
    return StageEvidence(sha=commit, ci_url=url, ci_conclusion=conclusion,
                         recorded_at=_now(), source="actions")
