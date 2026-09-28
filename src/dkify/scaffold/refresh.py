"""The refresh engine — deciding, per file, whether dkify may write it.

This is the machinery that turns `dkify upgrade` from add-only into an actual upgrade. The
whole design is one table (`classify`, below); everything else is plumbing around it.

THE RULE IT ENCODES. Three facts decide every file: what dkify recorded writing, what is on
disk now, and what dkify would write today. Their agreement pattern names the situation
exactly, with no judgement call left over:

    on disk          vs recorded   vs would-write     →  what that means
    absent           —             —                     never installed        → ADD
    matches record   same          —                     nothing moved          → UP-TO-DATE
    matches record   —             differs               template moved, file untouched → UPDATE
    differs          —             same as record        the user's edit        → LOCAL, leave it
    differs          —             equals would-write     they made our edit already → CONVERGED
    differs          —             differs               both moved             → CONFLICT

CONVERGED is the row that stops this being annoying. Someone who hand-applied the fix that
later shipped upstream would otherwise be told they have a conflict forever, on a file that
already says the right thing. We re-record the hash and go quiet.

THE RESTORE CONTRACT (FR-004). `dkify upgrade` is the documented restore for generated and
merge files, and the absence rows above are what keep that honest: a file that is not there
is either ADD-ed (created) or, for the merge class, re-spun through its merge function —
never an error that aborts the rest of the plan. `apply` therefore cannot fail the sequence
because one listed file is absent; the only per-file refusal left is a merge file with a
lone `dk:generated` marker, which the merge functions in `artifacts.py` convert into
"return the file unchanged" (REFUSES RATHER THAN RAISES) so `upgrade` still completes and
the damaged file is reported, not truncated.

UNTRACKED is the migration row: a project that predates the manifest has no record at all, so
every file looks unknown. Unknown is treated as the user's (the conservative answer), which
would mean an existing project could never be upgraded — hence `--adopt`, which records the
hash dkify WOULD write, not the hash on disk. Recording the on-disk bytes would relabel the
user's edits as dkify's content and let the next template change eat them silently, which is
the precise failure this module exists to prevent.
"""

from __future__ import annotations

import difflib
import stat
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal

from dkify.scaffold import manifest as mf


class Status(str, Enum):
    ADD = "add"
    UPDATE = "update"
    UPTODATE = "uptodate"
    LOCAL = "local"
    CONVERGED = "converged"
    CONFLICT = "conflict"
    UNTRACKED = "untracked"
    SEEDED_PRESENT = "seeded-present"
    #: A seed the project DELIBERATELY deleted (recorded in manifest.tombstones). Presence
    #: of the tombstone, not absence of the file, is what stops the restore (issue #32).
    SEEDED_DELETED = "seeded-deleted"
    MERGED = "merged"
    BLOCKED = "blocked"
    RECORDED = "recorded"


#: Statuses that mean a byte hit the disk. Used for the summary counts and for deciding
#: whether "already up to date" is an honest thing to print.
WROTE = {Status.ADD, Status.UPDATE, Status.MERGED}
#: Statuses that should make `--check` exit non-zero: work is pending or attention is needed.
#: MERGED is a write (settings.json hooks, MCP servers). Leaving it out of DRIFT is how
#: `upgrade --check` printed `+ .claude/settings.json` then "Up to date." and exited 0.
DRIFT = {Status.ADD, Status.UPDATE, Status.MERGED, Status.CONFLICT, Status.UNTRACKED, Status.BLOCKED, Status.RECORDED}


class MergeRefused(ValueError):
    """A co-owned document cannot be merged without losing user data."""


class IncompleteSetupError(ValueError):
    """Required setup refused shared output; successful writes remain recorded."""

    def __init__(self, paths: Iterable[str], *, retry: str):
        self.paths = tuple(sorted(set(paths)))
        super().__init__(
            "Setup incomplete: blocked " + ", ".join(self.paths) + ". "
            "Blocked files were preserved; successful writes were retained and recorded. "
            "Repair the named files (including any symlink or custom server conflict), "
            "then rerun " + retry + "."
        )


class Mode(str, Enum):
    #: Init writes managed files, while preserving the few write-if-absent seeds.
    INIT = "init"
    #: The real decision table.
    UPGRADE = "upgrade"
    #: Decide, report, write nothing at all — not the files, not the manifest.
    CHECK = "check"


@dataclass(frozen=True)
class Artifact:
    """One file dkify is responsible for, and how it is allowed to treat it."""

    rel: str
    kind: str  # "generated" | "seeded" | "merge" — see manifest.Klass
    #: Lazy on purpose: rendering reads a template off disk, and a plan names far more files
    #: than any single run will write.
    render: Callable[[], bytes]
    source: str
    owner: str = "core"
    agent: str | None = None
    executable: bool = False
    #: Content derives from the absolute checkout path, so it differs per machine by design.
    #: Always rewritten, never hash-compared, never a conflict.
    volatile: bool = False
    #: `render` returns dkify's contribution for a co-owned file; `merge` folds it into what
    #: is already there. Only meaningful when kind == "merge".
    merge: Callable[[bytes | None], bytes] | None = None
    #: SEEDED only. When the file on disk is still byte for byte what dkify recorded writing,
    #: nobody has adopted it, so a newer template may replace it. An edited copy is never
    #: touched. See `artifacts.REFRESH_UNTOUCHED_SEEDS` for which seeds opt in.
    refresh_untouched: bool = False
    # An explicitly declared additive transform for a PRESENT seed only.
    transform: Callable[[bytes], bytes] | None = None
    #: Hash of the single source file this render came from, recorded as the manifest row's
    #: `source_sha256`. Only app renders set it (spec 015 FR-013); core and pack artifacts
    #: leave it None, so their manifest bytes are unchanged.
    source_sha256: str | None = None


@dataclass
class Outcome:
    artifact: Artifact
    status: Status
    diff: str | None = None
    note: str = ""


@dataclass
class Report:
    outcomes: list[Outcome] = field(default_factory=list)
    #: Refusals that are not about a single file — a diverged vendored tree, say.
    blocked: list[str] = field(default_factory=list)

    def of(self, *statuses: Status) -> list[Outcome]:
        s = set(statuses)
        return [o for o in self.outcomes if o.status in s]

    @property
    def wrote_anything(self) -> bool:
        return any(o.status in WROTE for o in self.outcomes)

    @property
    def has_drift(self) -> bool:
        return bool(self.blocked) or any(o.status in DRIFT for o in self.outcomes)


def _unified(rel: str, current: bytes, proposed: bytes, dkify_version: str) -> str:
    """A diff a human can act on, or a plain statement when the bytes are not text."""
    try:
        a = current.decode().splitlines(keepends=True)
        b = proposed.decode().splitlines(keepends=True)
    except UnicodeDecodeError:
        return f"{rel}: binary, {len(current)} bytes on disk vs {len(proposed)} from dkify\n"
    return "".join(
        difflib.unified_diff(
            a, b, fromfile=f"{rel} (yours)", tofile=f"{rel} (dkify {dkify_version})"
        )
    )


def classify(
    art: Artifact,
    m: mf.Manifest,
    project_root: Path,
) -> tuple[Status, bytes | None]:
    """Decide what may happen to one artifact. Returns the status and the bytes to write.

    Pure apart from reading the file and rendering the template — no writes, so `--check` and
    the real run share one implementation and cannot disagree about what would happen.
    """
    path = project_root / art.rel
    entry = m.entries.get(art.rel)

    cursor = project_root
    for part in Path(art.rel).parts:
        cursor /= part
        if cursor.is_symlink():
            return Status.BLOCKED, None

    # MERGE files are co-owned; the merge function is add-only by construction, so it is
    # always safe to run and there is no conflict state to be in.
    if art.kind == "merge":
        assert art.merge is not None, f"{art.rel} declared merge with no merge function"
        try:
            current = path.read_bytes() if path.exists() else None
        except OSError:
            return Status.BLOCKED, None
        try:
            merged = art.merge(current)
        except MergeRefused:
            return Status.BLOCKED, None
        if current == merged:
            return Status.UPTODATE, None
        return Status.MERGED, merged

    # SEEDED files are the user's once written. A seed the project deleted must not grow
    # back on the next run — that is the whole point of a tombstone: a project can decline a
    # seed. Two signals count as "deliberately deleted", and both keep the file away:
    #
    #   * an explicit tombstone in the manifest (`tombstones`), and
    #   * a recorded seed entry (we installed it) whose file is now gone — the only actor
    #     who can remove a file dkify seeded is the project, so absence after installation
    #     IS the decline. A seed that was never installed (no entry) still installs.
    if art.kind == "seeded" and not path.exists():
        entry = m.entries.get(art.rel)
        if art.rel in m.tombstones or (entry is not None and entry.cls == "seeded"):
            return Status.SEEDED_DELETED, None
        return Status.ADD, art.render()

    if not path.exists():
        return Status.ADD, art.render()

    # SEEDED: written once, then the user's. Present means done, forever — unless the seed
    # opted into refresh, the bytes on disk are still exactly what the manifest recorded, AND
    # those bytes are independently known to be dkify's — not merely a hash some earlier run
    # backfilled from whatever happened to be on disk at the time (a missing/corrupt manifest,
    # or `init --force` keeping an edited `.dk/models.yaml` and recording its hash as if dkify
    # had written it). "recorded == on-disk" alone proves nothing in either of those cases, so
    # a third, independent check gates the refresh: see `artifacts.REFRESH_UNTOUCHED_SEEDS`.
    if art.kind == "seeded":
        if art.refresh_untouched and entry is not None and entry.sha256 is not None:
            on_disk = path.read_bytes()
            on_disk_hash = mf.sha256_bytes(on_disk)
            if on_disk_hash == entry.sha256:
                from dkify.scaffold.artifacts import REFRESH_UNTOUCHED_SEEDS

                if on_disk_hash in REFRESH_UNTOUCHED_SEEDS.get(art.rel, frozenset()):
                    proposed = art.render()
                    if proposed != on_disk:
                        return Status.UPDATE, proposed
        if art.transform is not None:
            current = path.read_bytes()
            proposed = art.transform(current)
            if proposed != current:
                return Status.MERGED, proposed
        return Status.SEEDED_PRESENT, None

    # Volatile: the bytes are a function of where the repo happens to live, so "did it change?"
    # is not a meaningful question. Rewrite, and never call it a conflict.
    if art.volatile:
        proposed = art.render()
        if path.read_bytes() == proposed:
            return Status.UPTODATE, None
        return Status.UPDATE, proposed

    proposed = art.render()
    on_disk = path.read_bytes()
    disk_hash = mf.sha256_bytes(on_disk)

    if entry is None or entry.sha256 is None:
        # No history — a project that predates the manifest. If the file already equals what we
        # would write, nothing is at stake: record it and move on rather than making the
        # operator adjudicate a non-difference. This row is what makes the migration bearable,
        # since most files in a recently-upgraded project are byte-identical to current.
        if on_disk == proposed:
            return Status.CONVERGED, None
        # Bytes independently known to be a pristine earlier release of this file, shipped
        # before dkify tracked it (`artifacts.KNOWN_PRISTINE_UNTRACKED`): nobody edited them,
        # so nothing is at stake in replacing them. Anything else stays UNTRACKED.
        from dkify.scaffold.artifacts import KNOWN_PRISTINE_UNTRACKED

        if disk_hash in KNOWN_PRISTINE_UNTRACKED.get(art.rel, frozenset()):
            return Status.UPDATE, proposed
        return Status.UNTRACKED, proposed

    unmodified = disk_hash == entry.sha256
    template_moved = mf.sha256_bytes(proposed) != entry.sha256

    if unmodified and not template_moved:
        return Status.UPTODATE, None
    if unmodified and template_moved:
        return Status.UPDATE, proposed
    if not unmodified and not template_moved:
        return Status.LOCAL, None
    if on_disk == proposed:
        # They made the same edit we later shipped. Re-record so this goes quiet.
        return Status.CONVERGED, None
    return Status.CONFLICT, proposed


def apply(
    plan: Sequence[Artifact],
    m: mf.Manifest,
    project_root: Path,
    *,
    mode: Mode = Mode.UPGRADE,
    force: bool = False,
    adopt: bool = False,
    want_diff: bool = False,
    dkify_version: str = "",
    backup_dir: Path | None = None,
    never_adopt: frozenset[str] = frozenset(),
) -> Report:
    """Run the plan. Writes only what its status permits, and records every write.

    `never_adopt` names paths where an untracked file cannot be dkify's, so `--adopt` does
    not record it: the dashed successor of a pack render whose dotted row is still in the
    manifest (spec 015 FR-034). App renders are never adopted either (spec 015 Q2).

    `backup_dir`, when given, receives a copy of anything `--force` is about to overwrite. It
    is the one irreversible action in the tool, aimed straight at the failure mode where a
    project loses work it never upstreamed — and a copy costs nothing.
    """
    report = Report()

    for art in plan:
        path = project_root / art.rel
        linked = any((project_root / Path(*Path(art.rel).parts[:i])).is_symlink()
                     for i in range(1, len(Path(art.rel).parts) + 1))
        if linked:
            status, payload = Status.BLOCKED, None
        elif art.kind == "seeded" and not path.exists():
            status, payload = classify(art, m, project_root)
        elif mode is Mode.INIT and art.kind != "merge":
            # Init intentionally replaces its generated surface and its ordinary seeds,
            # including on --force. Three live seeds have always been write-if-absent.
            # The force backup is taken before this plan runs (init.write_config).
            keep_present = art.rel in {
                ".dk/models.yaml",
                ".dk/pipelines/auto.yaml",
                ".dk/conductor-status.md", ".dk/plans/README.md", ".dk/bugs/README.md",
                ".dk/memory/distributor.md", ".dk/templates/plane-lifecycle-template.yaml",
                ".dk/integrations/plane/example-populate.yaml", ".dk/debug-sweep-config.json",
                ".dk/packs/.gitkeep", ".github/workflows/ci.yml",
            } or art.rel.startswith(".dk/make/")
            if path.exists() and keep_present:
                status, payload = Status.SEEDED_PRESENT, None
            else:
                status = Status.UPDATE if path.exists() else Status.ADD
                payload = art.render()
        else:
            status, payload = classify(art, m, project_root)
        diff = None

        if status is Status.SEEDED_DELETED:
            # Persist the decision: the file WAS seeded (or explicitly tombstoned) and is
            # gone, so record the tombstone so the next run agrees without re-deriving it.
            # (CHECK mode reports only — tombstones are bookkeeping, written with everything
            # else, never by a dry run.)
            if mode is not Mode.CHECK and art.rel not in m.tombstones:
                m.tombstones.append(art.rel)
        elif mode is not Mode.CHECK and status is Status.SEEDED_PRESENT and art.rel in m.tombstones:
            # Presence wins: the seed is back (however it got there), so it is no longer
            # deliberately deleted.
            m.tombstones.remove(art.rel)

        if status is Status.CONFLICT and want_diff and payload is not None:
            diff = _unified(art.rel, path.read_bytes(), payload, dkify_version)

        bookkeeping = status in (Status.UPTODATE, Status.SEEDED_PRESENT, Status.CONVERGED) and (
            art.rel not in m.entries or (
                art.kind == "merge" and m.entries[art.rel].sha256 != mf.contribution_hash(art.render().decode())
            )
        )
        if bookkeeping:
            status = Status.RECORDED

        if mode is Mode.CHECK:
            report.outcomes.append(Outcome(art, status, diff))
            continue

        if status is Status.BLOCKED and art.kind == "merge":
            # A former descriptor is not proof that the refused contribution is present.
            # CHECK exits above without changing even this in-memory provenance.
            _record(m, art, None, dkify_version, merge_verified=False)

        # An untracked file at an app render path is not a pre-manifest dkify file: app
        # renders did not exist before the manifest recorded them. Nor is one at the
        # dashed path of a pack render whose dotted row the manifest still holds: dkify has
        # not written that render yet. Adopting either would label hand-made bytes as
        # dkify's render, so it stays untracked (spec 015 Q2, FR-034).
        if adopt and status is Status.UNTRACKED and (art.owner.startswith("app:")
                                                      or art.rel in never_adopt):
            report.outcomes.append(Outcome(art, status, diff, note="not adopted"))
            continue
        # --adopt records what dkify WOULD write, then leaves the file alone. See the module
        # docstring for why it must not be the on-disk hash.
        if adopt and status in (Status.UNTRACKED, Status.CONFLICT, Status.LOCAL):
            rendered = payload if payload is not None else art.render()
            _record(m, art, mf.sha256_bytes(rendered), dkify_version)
            report.outcomes.append(Outcome(art, Status.LOCAL, note="adopted"))
            continue

        write = status in (Status.ADD, Status.UPDATE, Status.MERGED)
        if adopt and write:
            # --adopt writes the manifest and nothing else (#287): an add, an update or a
            # merge is reported as pending and left to the next `dkify upgrade`, which is
            # the two-step flow the flag's help and `--check`'s advice both promise.
            report.outcomes.append(Outcome(art, status, diff, note="pending"))
            continue
        if status in (Status.CONFLICT, Status.UNTRACKED) and force:
            write = True
            if backup_dir is not None and path.exists():
                dest = backup_dir / art.rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())

        if write and payload is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            if art.executable:
                path.chmod(path.stat().st_mode | stat.S_IEXEC)
            if art.kind == "seeded" and status is Status.MERGED:
                record_existing(m, art, project_root, dkify_version)
            else:
                _record(m, art, mf.sha256_bytes(payload), dkify_version)
            # Presence wins: writing the seed clears any tombstone recording a deletion.
            if art.rel in m.tombstones:
                m.tombstones.remove(art.rel)
        elif status is Status.CONVERGED:
            _record(m, art, mf.sha256_file(path), dkify_version)
        elif status is Status.RECORDED:
            record_existing(m, art, project_root, dkify_version)

        # Keep the original classification for review/backup reporting, but record
        # successful forced publication separately from an unresolved conflict.
        forced = force and write and payload is not None and status in (Status.CONFLICT, Status.UNTRACKED)
        report.outcomes.append(Outcome(art, status, diff, note="forced" if forced else ""))

    return report


def record_existing(m: mf.Manifest, art: Artifact, root: Path, version: str) -> None:
    """Inventory existing output without adopting unknown user bytes. [NOLOG]"""
    path = root / art.rel
    if not path.is_file() or any((root / Path(*Path(art.rel).parts[:i])).is_symlink()
                                 for i in range(1, len(Path(art.rel).parts) + 1)):
        return
    if art.kind == "merge":
        try:
            verified = art.merge is not None and art.merge(path.read_bytes()) == path.read_bytes()
        except MergeRefused:
            verified = False
        _record(m, art, None, version, merge_verified=verified)
        return
    old = m.entries.get(art.rel)
    sha = mf.sha256_file(path)
    if art.kind == "seeded":
        if old is not None and old.cls == "seeded":
            sha = old.sha256
        elif path.read_bytes() != art.render():
            sha = None
    elif art.kind == "generated" and old is not None:
        # A snapshot is not a write receipt. Retain its previous baseline.
        sha = old.sha256
    elif art.kind == "generated" and path.read_bytes() != art.render():
        sha = None
    _record(m, art, sha, version)


def _record(m: mf.Manifest, art: Artifact, sha: str | None, version: str, *, merge_verified: bool = True) -> None:
    m.entries[art.rel] = mf.Entry(
        sha256=None if art.volatile else ((mf.contribution_hash(art.render().decode()) if merge_verified else None) if art.kind == "merge" else sha),
        cls=art.kind,  # type: ignore[arg-type]
        source=art.source,
        source_sha256=art.source_sha256,
        owner=art.owner,
        agent=art.agent,
        version=version,
        volatile=art.volatile,
    )


# ---------- profile reconciliation ----------
#
# The decision table above answers "what should this file become?" for every artifact in the
# plan. It has no opinion about a file that used to be in the plan and no longer is, because
# until profiles existed that could not happen: the plan was the whole surface, always.
#
# A profile change makes it happen on purpose. `dkify profile set minimal` drops eleven
# commands, and leaving their rendered files behind means an agent keeps a `/dk-swarm` that
# the project no longer claims to have — while deleting them unconditionally would throw away
# a file somebody edited, which is the one thing this module exists to prevent.
#
# So: same rule as everywhere else. Delete it only if it still is what dkify wrote.


@dataclass
class Orphan:
    """A file dkify wrote that has dropped out of the plan."""

    rel: str
    #: "removed"  — matched the manifest, so deleting it loses nothing
    #: "kept"     — edited since dkify wrote it; reported, never deleted
    action: Literal["removed", "kept"]


#: Marks a manifest entry as written by an integration's `scaffold_extras` rather
#: than rendered from the plan. `upgrade` sets `source` to `"<agent>:scaffold_extras"`.
EXTRAS_SOURCE_SUFFIX = ":scaffold_extras"


def reconcile_dropped(
    plan: Iterable[Artifact],
    m: mf.Manifest,
    project_root: Path,
    *,
    prefixes: tuple[str, ...],
    retired: tuple[str, ...] = (),
    mode: Mode = Mode.UPGRADE,
    reconcile_owners: frozenset[str] = frozenset(),
    keep: frozenset[str] = frozenset(),
) -> list[Orphan]:
    """Remove files under `prefixes` that dkify wrote and the plan no longer contains.

    `prefixes` scopes this deliberately narrowly — the per-agent command directories and
    `.dk/commands/`. A general "anything tracked but unplanned" sweep would also catch a
    file that dropped out because a pack was uninstalled or a template was renamed, and
    those have their own handling. Widening this is a decision, not a default.

    `retired` names SEEDED files dkify has stopped shipping (`RETIRED_SEEDED`), by exact
    rel rather than by prefix. They are the one documented exception to the `generated`
    rule above: a seeded file is normally the project's to keep, but one that is still
    byte for byte what dkify wrote has not been adopted by anybody, and leaving it
    installed keeps a project documenting a capability that was deleted. The hash check
    below is what makes that safe — an edited copy reports as `kept`, like any other.

    `reconcile_owners` names owners to reconcile although the plan has none of their
    files: planned-with-no-files. It is the one exception to "an omitted plan is not a
    removal plan" (spec 015 FR-019), and callers pass only `app:` owners whose
    `harness.yaml` is gone (a zero-skill harness is invalid and blocks the run instead,
    amendment A004). Anything but an `app:` owner raises `ValueError`, so a pack owner
    cannot enter by accident: the pack rule is held by structure, not by convention.

    `keep` names rows to leave alone this run although they dropped out of the plan: a
    dotted pack render whose dashed successor could not be written (spec 015 FR-034).

    `Mode.CHECK` reports and writes nothing, so `upgrade --check` stays CI-usable.
    """
    stray = sorted(o for o in reconcile_owners if not (o.startswith("app:") and len(o) > 4))
    if stray:
        raise ValueError(f"reconcile_owners takes app: owners only, not {stray}")
    plan = list(plan)
    planned = {a.rel for a in plan}
    # Only reconcile owners whose plans were included. A core-only upgrade does
    # not describe the installed packs, including packs unavailable in this wheel.
    planned_owners = {a.owner for a in plan} | set(reconcile_owners)
    orphans: list[Orphan] = []

    from dkify.scaffold.artifacts import KNOWN_PRISTINE_UNTRACKED, RETIRED_UNTRACKED, RETIRED_GENERATED
    from dkify.scaffold.retired_scaffold_hashes import RETIRED_RELEASE_HASHES

    # Released files may predate the manifest (or have a damaged one). Exact
    # path-and-byte provenance still lets us retire those copies safely.
    candidates = set(m.entries) | set(retired) | set(RETIRED_UNTRACKED)
    for rel in sorted(candidates):
        entry = m.entries.get(rel)
        is_retired = rel in retired
        is_untracked_retired = rel in RETIRED_UNTRACKED
        if rel in planned or rel in keep or (entry is not None
                                             and entry.owner not in planned_owners):
            continue
        # A `scaffold_extras` output is regenerated every upgrade by a different
        # mechanism and is NEVER in the plan, so a plan-driven orphan sweep would
        # delete it and watch it reappear on the same run — churn that also reports
        # it as `added` forever. Prunable orphans are plan artifacts: a recipe left
        # behind when its COMMAND leaves the profile still has a template source and
        # is still reconciled here.
        if entry is not None and entry.source.endswith(EXTRAS_SOURCE_SUFFIX) and not (is_retired or is_untracked_retired):
            continue
        if entry is None and not (is_retired or is_untracked_retired):
            continue
        if entry is not None and entry.cls != "generated" and not (is_retired or is_untracked_retired):
            continue
        # A retired file is named outright, so it does not have to sit under one of the
        # command prefixes to be reconciled — that scoping exists to stop a general
        # sweep, and an explicit list is not a sweep.
        if not (is_retired or is_untracked_retired) and not rel.startswith(prefixes):
            continue

        path = project_root / rel
        if is_retired or is_untracked_retired:
            # A symlink at the file or any ancestor could lead outside the project.
            cursor = project_root
            if any(part in {".", ".."} for part in Path(rel).parts):
                continue
            linked = False
            for part in Path(rel).parts:
                cursor /= part
                if cursor.is_symlink():
                    linked = True
                    break
            if linked:
                orphans.append(Orphan(rel, "kept"))
                continue
        on_disk = mf.sha256_file(path)
        if on_disk is None:
            # Already gone. Drop the record so the manifest stops describing a file that
            # is not there; nothing to report to the user about it.
            if mode is not Mode.CHECK:
                if entry is not None and entry.cls == "seeded" and rel not in m.tombstones:
                    m.tombstones.append(rel)
                m.entries.pop(rel, None)
            continue

        pristine = (
            (entry is not None and (entry.cls == "generated" or (entry.cls == "seeded" and rel not in RETIRED_GENERATED)) and not is_untracked_retired and on_disk == entry.sha256)
            or (is_retired and on_disk in RETIRED_RELEASE_HASHES.get(rel, frozenset()))
            or (is_retired and on_disk in KNOWN_PRISTINE_UNTRACKED.get(rel, frozenset()))
            or (is_untracked_retired and on_disk in RETIRED_UNTRACKED[rel])
        )
        if pristine:
            orphans.append(Orphan(rel, "removed"))
            if mode is not Mode.CHECK:
                path.unlink()
                m.entries.pop(rel, None)
                # Claude and Codex put each command in its own directory; leaving an empty
                # one behind reads as a command that failed to render.
                parent = path.parent
                if parent != project_root and parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
        else:
            orphans.append(Orphan(rel, "kept"))
            if (is_retired or is_untracked_retired) and mode is not Mode.CHECK:
                m.entries.pop(rel, None)

    return orphans
