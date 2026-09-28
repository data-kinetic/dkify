"""`dk.fleet.v1` — what every active project is doing, and what is worth fixing.

Two questions that look alike and are not:

    stability   is it up RIGHT NOW?          a verdict, an exit code
    watch       what did we learn?           findings, remembered across runs

`stability` is a gate. `watch` is a notebook. Conflating them produces a check that
either fails on things nobody can act on, or stays quiet about things everybody should.

The shape here exists because the shell version taught it. Detectors are PURE functions
over a `FleetState`; a separate `gather()` does every subprocess call. That split is not
architecture for its own sake — the bash D9 shipped with `-maxdepth 2` against a path
three levels deep, found nothing, and read as a clean bill of health for two commits.
Nothing could unit-test it, because the search and the judgement were the same line.
Here the judgement is a function that takes a list and returns findings, and a test can
hand it a list.

A finding's `slug` is its identity across runs. Same slug, same finding — reported once,
dated from when it first appeared. That matters because the loudest finding this thing
has ever produced was "60 auto-filed alert issues have buried the real work", and a
watcher that re-filed its own findings every run would be building the same pile.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence

SCHEMA = "dk.fleet.v1"

#: Ordered worst-first, which is the order findings are reported in.
SEVERITIES: tuple[str, ...] = ("high", "medium", "low", "info")

#: The tag the fleet coordinates under. A project enrolled under any other tag is
#: invisible to its peers while reporting perfect health — see `detect_mesh_drift`.
FLEET_TAG = "dk"

#: Modes that write somewhere the fleet actually reads.
HOSTED_MODES = frozenset({"on-http"})

USER_AGENT = "dkify-fleet/1"


class FleetError(RuntimeError):
    """Raised for a condition the caller can fix, with a sentence saying how."""


# --------------------------------------------------------------------------- findings


@dataclass(frozen=True, order=True)
class Finding:
    """One thing worth fixing.

    `slug` is the identity, not the title: titles carry counts ("60 open alert issues")
    and would mint a new finding every time the count moved.
    """

    severity: str
    repo: str
    slug: str
    title: str
    evidence: str

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise FleetError(
                f"unknown severity {self.severity!r}; expected one of {', '.join(SEVERITIES)}"
            )
        if not self.slug:
            raise FleetError("a finding without a slug cannot be deduped across runs")

    @property
    def rank(self) -> int:
        return SEVERITIES.index(self.severity)


# ----------------------------------------------------------------------------- state


@dataclass
class RepoState:
    """One repository, as measured. Every field is a fact, never a judgement."""

    name: str
    path: Path
    slug: str = ""  # github owner/repo, when there is one
    branch: str = ""
    dirty: tuple[str, ...] = ()
    behind_main: int | None = 0
    merged_branches: tuple[str, ...] = ()
    mesh_mode: str | None = None
    mesh_tag: str | None = None
    mesh_read_only: bool = False
    open_alert_issues: int | None = 0
    exists: bool = True
    observed_at: str = ""
    errors: tuple[str, ...] = ()


@dataclass
class FleetState:
    """Everything the detectors are allowed to look at.

    Anything not on here cannot influence a finding, which is what makes the detectors
    testable: a test builds one of these by hand.
    """

    repos: list[RepoState] = field(default_factory=list)
    enrolled: frozenset[str] = frozenset()
    queue_depth: int = 0
    queue_dir: Path | None = None
    dkify_checkout_behind: int = 0
    dkify_install_drift: int | None = 0  # None = could not be compared
    dkify_repo: Path | None = None
    hosted_probe: dict[str, int | str] = field(default_factory=dict)  # path -> status
    #: Why the hosted probe did not run for want of a DK-OS org slug (#372); "" when it ran.
    hosted_probe_skipped: str = ""
    credential_has_expiry: bool | None = None
    #: Every writable checkout claiming each mesh project name.
    project_claims: dict[str, tuple[str, ...]] = field(default_factory=dict)
    baseline_check: dict | None = None


# ------------------------------------------------------------------------- detectors
#
# Each takes a FleetState and yields Findings. No I/O. No subprocess. That is the
# whole contract, and it is what makes the negative cases testable — a detector that
# cannot be shown to fire is indistinguishable from one that is broken.


def detect_merged_branches(state: FleetState) -> Iterator[Finding]:
    for repo in state.repos:
        for branch in repo.merged_branches:
            yield Finding(
                "low",
                repo.name,
                f"stale-branch-{repo.name}-{branch.replace('/', '-')}",
                f"Local branch {branch!r} is fully merged into main and can be deleted",
                f"git cherry origin/main {branch} -> 0 unmerged commits",
            )


def detect_uncommitted(state: FleetState) -> Iterator[Finding]:
    for repo in state.repos:
        if repo.dirty:
            yield Finding(
                "info",
                repo.name,
                f"dirty-tree-{repo.name}",
                f"Working tree has {len(repo.dirty)} uncommitted change(s)",
                " ".join(repo.dirty[:5]),
            )


def detect_mesh_drift(state: FleetState) -> Iterator[Finding]:
    """A repo that publishes somewhere the fleet does not read.

    Three shapes, all of which report perfect health from inside the repo:

    * a filesystem backend after the cutover — every publish succeeds, into an archive;
    * the wrong `tag` — dk-mcp enrolled under `default`, was the only project there, and
      `mesh check` said `health ok` while it could see none of its ten peers;
    * `off` on a project still enrolled hosted — peers keep seeing a row this checkout
      will never update again. The status does not vanish, it rots, which is worse,
      because a stale row still looks like an answer.
    """
    for repo in state.repos:
        mode = repo.mesh_mode
        if mode is None:
            continue
        if mode == "off":
            if repo.name in state.enrolled:
                yield Finding(
                    "high",
                    repo.name,
                    f"mesh-off-but-enrolled-{repo.name}",
                    f"Mesh is 'off' locally but {repo.name!r} is enrolled in the hosted mesh",
                    "Peers see a row this checkout can no longer update. Its status will silently rot.",
                )
            continue
        if mode not in HOSTED_MODES:
            yield Finding(
                "high",
                repo.name,
                f"mesh-mode-drift-{repo.name}",
                f"Mesh mode is {mode!r}, not 'on-http' — publishes go to the archive, not the fleet",
                "The fleet cut over to the hosted mesh; this repo still writes to a filesystem backend.",
            )
            continue
        if repo.mesh_tag and repo.mesh_tag != FLEET_TAG:
            yield Finding(
                "high",
                repo.name,
                f"mesh-tag-drift-{repo.name}",
                f"Mesh tag is {repo.mesh_tag!r}, not {FLEET_TAG!r} — this repo is isolated from every peer",
                "Enrolled under a different tag; mesh status will look healthy and show nobody.",
            )


def detect_mesh_queue(state: FleetState) -> Iterator[Finding]:
    """Depth is the only signal that cross-project coordination has stopped.

    A queued handoff looks like success to the sender and never arrives for the
    recipient — carbon's handoff route 500'd on an Idempotency-Key for a day, dkify read
    the 5xx as "offline, queue and retry", and 63 writes sat here while everyone was
    told they had succeeded.
    """
    if state.queue_depth > 0:
        where = str(state.queue_dir) if state.queue_dir else "the mesh queue"
        yield Finding(
            "high",
            "mesh",
            "mesh-queue-pending",
            f"{state.queue_depth} mesh write(s) stuck in the offline queue — senders think they succeeded",
            f"{where} holds {state.queue_depth} record(s). `dkify mesh sync` drains it; "
            "if it drains 0, the endpoint is rejecting.",
        )


def detect_name_collision(state: FleetState) -> Iterator[Finding]:
    for project, paths in sorted(state.project_claims.items()):
        if len(paths) > 1:
            yield Finding(
                "medium",
                "mesh",
                f"mesh-name-collision-{project}",
                f"Two writable checkouts both publish as {project!r} — last write wins",
                " · ".join(paths) + " — set one to read-only with `dkify mesh init --read-only`.",
            )


def detect_dkify_currency(state: FleetState) -> Iterator[Finding]:
    """Is the binary every repo actually runs current with GitHub?

    Not answerable from `dkify --version`: that reads pyproject, which moves on a
    release and not a commit. The installed build reported v2.0.1 while missing the
    User-Agent pin, `secrets.py`, and `mesh migrate` entirely.
    """
    if state.dkify_checkout_behind > 0:
        yield Finding(
            "medium",
            "dkify",
            "dkify-checkout-behind",
            f"The dkify checkout is {state.dkify_checkout_behind} commit(s) behind origin/main",
            f"{state.dkify_repo} — everything installed from it is that far behind GitHub. "
            "Source diagnostic only; compare `dkify fleet baseline` before changing the installation.",
        )
    if state.dkify_install_drift:
        yield Finding(
            "high",
            "dkify",
            "dkify-install-stale",
            "The active dkify package differs from the source checkout",
            f"{state.dkify_install_drift} shipped package file(s) differ. Source diagnostic only; compare `dkify fleet baseline` before changing the installation.",
        )


def detect_release_baseline(state: FleetState) -> Iterator[Finding]:
    report = state.baseline_check
    if report is None or report.get("status") == "matched":
        return
    yield Finding("high" if report.get("accepted") else "medium", "dkify", "release-baseline-mismatch",
                  "Installed dkify does not match a certified shared release baseline",
                  report.get("reason") or f"Baseline {report.get('baseline_id')}; run dkify fleet baseline for exact source/version comparison")


def detect_hosted_mesh(state: FleetState) -> Iterator[Finding]:
    """Probe endpoint by endpoint.

    The hosted mesh refused every call for a day on a banned User-Agent while the
    credential was perfectly valid. A check that hit one path would have called that
    healthy — fail-closed and broken are the same shape from outside.
    """
    if state.hosted_probe_skipped:
        yield Finding(
            "medium",
            "dkify",
            "hosted-mesh-org-slug",
            "Hosted mesh was not probed: no single DK-OS org slug for the credential's org",
            state.hosted_probe_skipped,
        )
    for path, status in sorted(state.hosted_probe.items()):
        if status == 200:
            continue
        severity = "high" if path.startswith("projects") else "low"
        yield Finding(
            severity,
            "carbon",
            f"hosted-mesh-{path.split('?')[0]}",
            f"Hosted mesh GET mesh/{path.split('?')[0]} returns {status}, expected 200",
            f"/v1/mesh/{path} (X-DKOS-Org) -> {status}",
        )


def detect_credential_expiry(state: FleetState) -> Iterator[Finding]:
    if state.credential_has_expiry is False:
        yield Finding(
            "medium",
            "dkify",
            "credential-no-expiry",
            "Stored credential records no expires_at — expiry cannot be checked before use",
            "~/.dk/credentials.json profiles.default.expires_at is null; `auth login` never populates it.",
        )


def detect_alert_noise(state: FleetState, threshold: int = 5) -> Iterator[Finding]:
    for repo in state.repos:
        if repo.open_alert_issues is not None and repo.open_alert_issues >= threshold:
            yield Finding(
                "medium",
                repo.name,
                f"alert-noise-{repo.name}",
                f"{repo.open_alert_issues} open auto-filed alert issues — real work is buried",
                f"{repo.open_alert_issues} open issue titles match ^[WARNING|CRITICAL]. "
                "Suggest dedupe-on-fingerprint before filing.",
            )


def detect_probe_failures(state: FleetState) -> Iterator[Finding]:
    for repo in state.repos:
        if repo.errors:
            yield Finding("medium", repo.name, f"probe-failed-{repo.name}",
                          "Repository state is unconfirmed", "; ".join(repo.errors))


#: Registry. `--only` selects by key, and a test can call one in isolation.
DETECTORS = {
    "probe_failures": detect_probe_failures,
    "merged_branches": detect_merged_branches,
    "uncommitted": detect_uncommitted,
    "mesh_drift": detect_mesh_drift,
    "mesh_queue": detect_mesh_queue,
    "name_collision": detect_name_collision,
    "dkify_currency": detect_dkify_currency,
    "release_baseline": detect_release_baseline,
    "hosted_mesh": detect_hosted_mesh,
    "credential_expiry": detect_credential_expiry,
    "alert_noise": detect_alert_noise,
}


def run_detectors(state: FleetState, only: Sequence[str] | None = None) -> list[Finding]:
    """Every finding, worst first. Unknown names in `only` are refused, not ignored —
    a typo that silently disables a detector is the failure this module exists to catch."""
    names = list(only) if only else list(DETECTORS)
    unknown = [n for n in names if n not in DETECTORS]
    if unknown:
        raise FleetError(
            f"unknown detector(s): {', '.join(sorted(unknown))}. "
            f"Known: {', '.join(sorted(DETECTORS))}"
        )
    found: list[Finding] = []
    for name in names:
        found.extend(DETECTORS[name](state))
    return sorted(found, key=lambda f: (f.rank, f.repo, f.slug))


# ------------------------------------------------------------------------- the ledger


class Ledger:
    """Remembers a finding so it is reported once, dated from when it first appeared.

    Tab-separated, one row per first sighting, append-only. The format is the shell
    version's, so an existing ledger keeps working: a slug already recorded there is
    still recognised here.
    """

    COLUMNS = ("first_seen", "slug", "severity", "repo", "title", "evidence")

    def __init__(self, path: Path) -> None:
        self.path = path
        self._seen: dict[str, str] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and parts[1] not in self._seen:
                    self._seen[parts[1]] = parts[0]

    def first_seen(self, slug: str) -> str | None:
        return self._seen.get(slug)

    def record(self, finding: Finding, when: str) -> None:
        """Record a first sighting. Recording a slug twice is a no-op, not an error —
        two runs racing must not produce two rows for one finding."""
        if finding.slug in self._seen:
            return
        self._seen[finding.slug] = when
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row = "\t".join(
            _clean(v)
            for v in (when, finding.slug, finding.severity, finding.repo, finding.title, finding.evidence)
        )
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(row + "\n")

    def observe(self, findings: Sequence[Finding], when: str, *, scope: Sequence[str]) -> set[str]:
        """Return new/changed/recurring findings; reconcile only the selected detectors."""
        import hashlib
        state_path = self.path.with_suffix(self.path.suffix + ".active.json")
        try:
            previous = json.loads(state_path.read_text())
        except (OSError, ValueError):
            previous = {}
        scope_key = ",".join(sorted(scope))
        active = previous.get(scope_key, {})
        current = {f.slug: hashlib.sha256((f.severity + "\n" + f.title + "\n" + f.evidence).encode()).hexdigest() for f in findings}
        new = {slug for slug, digest in current.items() if active.get(slug) != digest}
        previous[scope_key] = current
        state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = state_path.with_suffix(state_path.suffix + ".tmp")
        temporary.write_text(json.dumps(previous, sort_keys=True))
        temporary.replace(state_path)
        for finding in findings:
            self.record(finding, when)
        return new


def _clean(value: str) -> str:
    """A tab or newline inside a field would silently shift every column after it."""
    return value.replace("\t", " ").replace("\n", " ").strip()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- gather
#
# Everything below shells out. Nothing below decides anything.


def _git_raw(repo: Path, *args: str, timeout: int = 60) -> str:
    """Output with LEADING whitespace intact.

    `git status --porcelain` encodes state in columns 1 and 2, so ` M path` and `M  path`
    mean different things and the leading space is data. Stripping it shifts every path
    left by one — which is how `src/dkify/cli.py` was first recorded as `rc/dkify/cli.py`.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
        return done.stdout.rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        return ""


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    """Output stripped, for the scalar answers (`rev-parse`, `rev-list --count`).

    Never use this for `--porcelain`: see `_git_raw`.
    """
    return _git_raw(repo, *args, timeout=timeout).strip()


def porcelain_paths(output: str, ignore_prefixes: Sequence[str] = ("?? .cursor/",)) -> tuple[str, ...]:
    """Paths out of `git status --porcelain`, without losing a character to the columns."""
    paths = []
    for line in output.splitlines():
        if not line or any(line.startswith(p) for p in ignore_prefixes):
            continue
        paths.append(line[3:])
    return tuple(paths)


def read_mesh_config(repo: Path) -> tuple[str | None, str | None, bool]:
    """(mode, tag, read_only) from `.dk/config.yaml`, or (None, None, False).

    `mode: off` unquoted is a YAML boolean, so `False` is normalised back to the string
    every other reader expects. That bit us writing vertex-explore's exclusion.
    """
    config = repo / ".dk" / "config.yaml"
    if not config.is_file():
        return None, None, False
    from dkify.config import read_config

    loaded = read_config(repo)
    mesh = loaded.get("mesh") or {}
    mode = mesh.get("mode")
    if mode is False:
        mode = "off"
    elif mode is True:
        mode = "on"
    elif mode is not None:
        mode = str(mode)
    tag = mesh.get("tag")
    return mode, (str(tag) if tag is not None else None), bool(mesh.get("read_only"))


def project_name(repo: Path) -> str | None:
    config = repo / ".dk" / "config.yaml"
    if not config.is_file():
        return None
    from dkify.config import read_config

    loaded = read_config(repo)
    project = loaded.get("project") or {}
    name = project.get("name") or loaded.get("name")
    return str(name) if name else None


@dataclass(frozen=True)
class Probe:
    stdout: str
    ok: bool
    observed_at: str
    error: str = ""


def git_probe(repo: Path, *args: str, timeout: int = 15) -> Probe:
    """Retain failure as data; never reinterpret an empty failed query as healthy."""
    now = utc_now()
    try:
        result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout, check=False)
        return Probe(result.stdout.rstrip("\n"), result.returncode == 0, now,
                     "" if result.returncode == 0 else f"git {args[0]} failed (exit {result.returncode})")
    except (OSError, subprocess.SubprocessError):
        return Probe("", False, now, f"git {args[0]} unavailable or timed out")


def branch_is_merged(path: Path, upstream: str, candidate: str) -> bool:
    """Is `candidate` fully contained in `upstream`, INCLUDING by squash?

    `git cherry upstream candidate` alone cannot answer this, and that is what this
    function exists to correct. `cherry` compares per-commit patch-ids; a squash
    merge replaces N commits with one whose patch-id matches none of them, so every
    commit comes back `+` and a fully-merged branch reads as unmerged. This repo
    squash-merges, so the stale-branch finding was effectively dead here — it could
    only ever fire for branches merged some other way.

    A FALSE NEGATIVE IS A STALE BRANCH NOBODY IS TOLD ABOUT. A false POSITIVE is
    advice to delete unmerged work, so both checks below are exact rather than
    heuristic — no "looks close enough" on a question whose wrong answer loses code.

    Two paths:

    * `merge-base --is-ancestor` settles a fast-forward or a true merge outright,
      and costs nothing. Its exit code 1 means "no", not "failed", which is why it
      goes through `git_probe` rather than the caller's `probe` — the latter records
      every non-zero exit as a repo error, and an unmerged branch is not an error.
    * otherwise, rebuild what the squash WOULD have been: a synthetic commit holding
      the branch's tree on top of the merge base. Its patch-id is the branch's whole
      diff as one commit, which is exactly what a squash produces — so `cherry` can
      match it against upstream and answer `-` for merged.

    `commit-tree` writes one unreferenced object per unmerged branch examined. That
    is the cost of an exact answer; the objects are dangling and `git gc` collects
    them. Nothing referenced changes, and no branch, index or worktree is touched.
    """
    if git_probe(path, "merge-base", "--is-ancestor", candidate, upstream).ok:
        return True

    base = git_probe(path, "merge-base", upstream, candidate)
    tree = git_probe(path, "rev-parse", f"{candidate}^{{tree}}")
    if not (base.ok and tree.ok):
        return False

    synthetic = git_probe(path, "commit-tree", tree.stdout.strip(),
                          "-p", base.stdout.strip(), "-m", "squash-probe")
    if not synthetic.ok:
        return False

    cherry = git_probe(path, "cherry", upstream, synthetic.stdout.strip())
    lines = [line for line in cherry.stdout.splitlines() if line.strip()]
    # AT LEAST ONE LINE, all of them `-`. The original read "no line starts with +",
    # which is also true of empty output — so a `cherry` that returned nothing at all
    # counted as merged. An answer nobody gave is not a yes.
    return cherry.ok and bool(lines) and not any(line.startswith("+") for line in lines)


def gather_repo(name: str, path: Path, slug: str = "", *, fetch: bool = True) -> RepoState:
    errors = []
    def probe(*args):
        result = git_probe(path, *args)
        if not result.ok:
            errors.append(result.error)
        return result
    if not path.is_dir():
        return RepoState(name=name, path=path, slug=slug, exists=False, observed_at=utc_now(), errors=("checkout missing",))
    identity = probe("rev-parse", "--git-dir")
    if not identity.ok:
        return RepoState(name=name, path=path, slug=slug, exists=False, observed_at=identity.observed_at, errors=tuple(errors))
    if fetch:
        probe("fetch", "-q", "origin")
    branch = probe("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    dirty = porcelain_paths(probe("status", "--porcelain").stdout)
    default = git_probe(path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    upstream = default.stdout.strip() if default.ok else "origin/main"
    behind_result = probe("rev-list", "--count", f"HEAD..{upstream}")
    behind = int(behind_result.stdout) if behind_result.ok and behind_result.stdout.isdigit() else None
    merged = []
    branches = probe("branch", "--format=%(refname:short)")
    tip = probe("rev-parse", upstream)
    if tip.ok:
        for candidate in branches.stdout.splitlines():
            candidate = candidate.strip()
            if not candidate or candidate == upstream.removeprefix("origin/"):
                continue
            if probe("rev-parse", candidate).stdout == tip.stdout:
                continue
            if branch_is_merged(path, upstream, candidate):
                merged.append(candidate)
    mode, tag, read_only = read_mesh_config(path)
    return RepoState(name=name, path=path, slug=slug, branch=branch, dirty=dirty,
                     behind_main=behind, merged_branches=tuple(merged), mesh_mode=mode,
                     mesh_tag=tag, mesh_read_only=read_only, observed_at=utc_now(), errors=tuple(dict.fromkeys(errors)))


def count_alert_issues(slug: str) -> int | None:
    if not slug:
        return 0
    try:
        done = subprocess.run(
            ["gh", "issue", "list", "-R", slug, "--state", "open", "--limit", "200",
             "--json", "title",
             "--jq", '[.[].title | select(test("^\\\\[(WARNING|CRITICAL)\\\\]"))] | length'],
            capture_output=True, text=True, timeout=15, check=False,
        )
        return int(done.stdout.strip()) if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def find_project_claims(search_root: Path, depth: int = 3) -> dict[str, tuple[str, ...]]:
    """Every WRITABLE checkout claiming each mesh project name.

    `depth` is 3 because `<root>/<repo>/.dk/config.yaml` is three levels down. The shell
    version used 2, matched nothing, and reported a clean bill of health.
    """
    claims: dict[str, list[str]] = {}
    if not search_root.is_dir():
        return {}
    for config in search_root.glob("/".join(["*"] * (depth - 2)) + "/.dk/config.yaml"):
        repo = config.parent.parent
        name = project_name(repo)
        mode, _tag, read_only = read_mesh_config(repo)
        if not name or mode in (None, "off") or read_only:
            continue
        claims.setdefault(name, []).append(str(config))
    return {k: tuple(sorted(v)) for k, v in claims.items()}


def installed_package_drift(repo: Path) -> int | None:
    """Compare all shipped source, template and schema bytes with this executable."""
    import dkify
    src = repo / "src/dkify"
    installed = Path(dkify.__file__).resolve().parent
    if not src.is_dir():
        return None
    if src.resolve() == installed:
        return 0
    def tree(root, prefix=""):
        return {prefix + str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
                and p.name != "_build.json"}
    expected = tree(src)
    expected.update(tree(repo / "templates", "templates/"))
    expected.update(tree(repo / "schemas", "schemas/exported/"))
    actual = tree(installed)
    return sum(expected.get(p) != actual.get(p) for p in expected.keys() | actual.keys())


def fleet_org_slug(repos: Iterable[Path], org_id: str) -> tuple[str, str]:
    """`(slug, why_not)` for the fleet's hosted probe (#372).

    `DK_ORG_SLUG`, else the one slug the roster's projects stored for the credential's org
    (`mesh.org_id`). None, or several that disagree, is `("", reason)`: the probe is
    skipped — and reported — rather than aimed at an org chosen at random.
    """
    from dkify.config import read_config
    from dkify.dkos import SLUG_ENV

    if os.environ.get(SLUG_ENV):
        return os.environ[SLUG_ENV], ""
    slugs = set()
    for repo in repos:
        if (repo / ".dk" / "config.yaml").is_file():
            mesh = read_config(repo).get("mesh") or {}
            if mesh.get("org_slug") and mesh.get("org_id") == org_id:
                slugs.add(str(mesh["org_slug"]))
    if len(slugs) == 1:
        return slugs.pop(), ""
    remedy = f"set {SLUG_ENV}, or run `dkify mesh init --mode on-http` in a hosted project"
    if slugs:
        return "", f"roster projects store different slugs for {org_id} ({', '.join(sorted(slugs))}) — {remedy}"
    return "", f"no roster project stores a DK-OS org slug for {org_id or 'the credential'} — {remedy}"


def probe_hosted_mesh(
    api_base: str, org_slug: str, token: str, paths: Iterable[str] = ()
) -> dict[str, int | str]:
    """HTTP status or an explicit malformed-response/network finding per endpoint."""
    from dkify.dkos import ORG_HEADER, url as dkos_url

    results: dict[str, int | str] = {}
    for path in paths or ("projects?tag=dk", "handoffs?tag=dk", "decisions?tag=dk", "digest?tag=dk"):
        request = urllib.request.Request(dkos_url(api_base, f"mesh/{path}"))
        request.add_unredirected_header("Authorization", f"Bearer {token}")
        request.add_header(ORG_HEADER, org_slug)
        request.add_header("User-Agent", USER_AGENT)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status = int(response.status)
                if status == 200:
                    raw = response.read(2_000_001)
                    try:
                        body = json.loads(raw) if len(raw) <= 2_000_000 else None
                    except ValueError:
                        body = None
                    if path.split("?", 1)[0] == "digest":
                        valid = (isinstance(body, dict) and isinstance(body.get("tag"), str)
                                 and all(type(body.get(key)) is int and body[key] >= 0
                                         for key in ("projects", "openHandoffs", "expiredHandoffs", "handoffsToMe")))
                    else:
                        valid = isinstance(body, list)
                    results[path] = status if valid else "invalid response (HTTP 200)"
                else:
                    results[path] = status
        except urllib.error.HTTPError as exc:
            results[path] = int(exc.code)
        except Exception:
            results[path] = "network request failed"
    return results


def load_profile() -> dict | None:
    """The active credential, as the flat dict the callers here already expect.

    This used to read `~/.dk/credentials.json` by hand, which meant it saw neither the
    environment override nor — once refresh existed — a renewal, and would have gone on
    using an expired token forever while reporting the fleet healthy. Delegating to
    `auth.active_credential()` is what puts it on the same footing as every other
    consumer; the dict shape is unchanged so `fleet_cli` needs no edit.

    Still tolerant of everything: the watcher must report on a machine that has never
    logged in, so any failure here is "no profile", never an exception.
    """
    try:
        from dkify import auth

        credential = auth.active_credential()
    except Exception:  # noqa: BLE001 — a watcher must not die on a credential problem
        return None
    if credential is None:
        return None
    return {
        "org_id": credential.org_id,
        "token": credential.token,
        "api_base": credential.api_base,
        "subject": credential.subject,
        "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
    }


def fetch_enrolled(profile: dict, tag: str = FLEET_TAG) -> frozenset[str]:
    """The project names enrolled in the hosted mesh under `tag`.

    An empty set on failure, deliberately: `detect_mesh_drift` uses this only to
    ESCALATE (an `off` repo that peers can still see). Failing open here turns a network
    blip into silence, never into a false accusation that someone's config is wrong.
    """
    from dkify.dkos import ORG_HEADER, url as dkos_url

    if not profile.get("org_slug"):
        return frozenset()
    request = urllib.request.Request(dkos_url(profile.get("api_base", ""), f"mesh/projects?tag={tag}"))
    request.add_unredirected_header("Authorization", f"Bearer {profile.get('token', '')}")
    request.add_header(ORG_HEADER, profile["org_slug"])
    request.add_header("User-Agent", USER_AGENT)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return frozenset(
                str(row.get("name", "")) for row in json.loads(response.read().decode()) if row.get("name")
            )
    except Exception:
        return frozenset()


def queue_depth(org_id: str) -> tuple[int, Path]:
    directory = Path(os.environ.get("DK_MESH_QUEUE", Path.home() / ".dk" / "mesh-queue")) / org_id
    if not directory.is_dir():
        return 0, directory
    return len(list(directory.glob("*.json"))), directory
