"""`.dk/manifest.json` — a record of what dkify wrote, so it can tell its work from yours.

WHY THIS EXISTS. `dkify upgrade` was add-only: every generated file was installed if absent and
skipped if present. That is a safe rule and a useless one. An improved `templates/commands/
dk-plan.md` reached no existing project, ever — the fleet stayed frozen at whatever version
each project was born at, and the only way to pick up a fix was `init --force`, which
overwrites everything including the parts you wrote.

The missing fact was never "did the template change?" — that is easy. It was "did the USER
change this file?", and nothing on disk could answer it. A file is just bytes; without a record
of what dkify put there, an unmodified generated file and a carefully hand-edited one look
identical. So the tool had to assume the worst about every file, and assuming the worst about
everything is the same as doing nothing.

This module records the hash of what dkify wrote, at the moment it wrote it. That single fact
turns one impossible question into three answerable ones:

    disk == recorded  and  template moved   → refresh it, silently. Nobody's work is at stake.
    disk != recorded  and  template moved   → conflict. Say so; write nothing.
    disk != recorded  and  template same    → the user's file. Leave it alone.

COMMITTED, NOT IGNORED. The manifest belongs in git. Ignoring it would make every clone re-run
the adoption migration and every teammate see phantom conflicts. Which means it must not churn
per machine — hence `volatile` entries, below.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Literal

#: The newest schema this build reads. A manifest is WRITTEN as 1 unless it carries a
#: `sources` record, and as 2 only then (spec 016 research R10, D037): a project with no
#: plugins stays byte-identical and readable by a dkify that knows only 1, and a project
#: with plugins is refused by that dkify (`state="future"`) rather than rewritten without
#: the record it does not understand.
SCHEMA_VERSION = 2
BASE_SCHEMA = 1
MANIFEST_REL = ".dk/manifest.json"

#: What dkify may do to a file on a later run. Declared as data, and consulted in one place, so
#: that adding a scaffold file is a question about which list it joins rather than an invitation
#: to invent a fourth policy inline.
#:
#:   generated  dkify owns the bytes. Refreshed when the template moves and the user did not
#:              edit; a conflict when both moved.
#:   seeded     dkify writes it once and then it is the user's. Never diffed, never a
#:              conflict, and never refreshed except for the few seeds in
#:              `artifacts.REFRESH_UNTOUCHED_SEEDS`, and only while the file still hashes to
#:              what dkify recorded. `.dk/memory/lessons.md` is the archetype: we ship a
#:              template with a heading, and everything after that belongs to the project.
#:   merge      Co-owned. dkify contributes keys and the user contributes keys, and neither may
#:              drop the other's. `.claude/settings.json` is the archetype — hashing the whole
#:              file would put every project with one custom hook into permanent conflict, and
#:              a permanent conflict is a thing people resolve with `--force`, which is how you
#:              lose the custom hook. The recorded hash is of dkify's CONTRIBUTION, not the file.
#:   user       dkify never writes it and never records it. Absent from every plan. Listed here
#:              only so the vocabulary is complete; no entry ever carries this class.
Klass = Literal["generated", "seeded", "merge", "user"]


@dataclass
class Entry:
    """One recorded write.

    `sha256` is what DKIFY WROTE, not what the template holds. The distinction is the whole
    mechanism: comparing disk against the template tells you the file differs from current;
    comparing disk against this tells you *who made it differ*.
    """

    sha256: str | None
    cls: Klass
    source: str
    #: Hash of the template this was rendered from, when there is a single such file. Lets a
    #: later run answer "did the template move?" without re-rendering.
    source_sha256: str | None = None
    #: "core", or "pack:<slug>" — so `pack remove` can forget exactly its own rows.
    owner: str = "core"
    #: Which agent's surface this belongs to, for per-agent renders.
    agent: str | None = None
    #: The dkify version that wrote it.
    version: str = ""
    #: Content is a function of the absolute checkout path, so it differs per machine BY
    #: DESIGN and must never be hash-compared. `.goose/slash-commands.yaml` is the case:
    #: goose requires absolute recipe paths. Without this flag a committed manifest would
    #: report a conflict on every fresh clone, on a file nobody edited.
    volatile: bool = False
    #: A vendored directory recorded as one merkle hash rather than N rows. Per-file entries
    #: for `.dk/plane/` + `.dk/distributor/` + `.dk/runtime-base/` would add ~2000 rows of
    #: churn and duplicate a guard that already works better whole-tree: RuntimeBaseDivergence
    #: catches DELETIONS, which per-file hashing does not.
    tree: bool = False


@dataclass
class RenderedFrom:
    """What one marketplace owner's rows were rendered from, once per owner (spec 016 §7).

    The lock (`.dk/dkify.lock`) is what the project asked for; this is what is on disk.
    When the two differ a re-render is required. `visibility` and `scope` come from the
    source's index at `sha` and let the leak rule decide provenance offline; the two name
    lists come from `plugin.yaml` at `sha` so `check` and `doctor` work on a cold cache.
    Names only, never values. [NOLOG]
    """

    ref: str
    sha: str
    content_hash: str
    source: str
    visibility: Literal["private", "public"]
    scope: str | None = None
    requires_env: list[str] = field(default_factory=list)
    requires_mcp_servers: list[str] = field(default_factory=list)


_RENDERED_FROM_REQUIRED = ("ref", "sha", "content_hash", "source", "visibility")
_RENDERED_FROM_KEYS = frozenset(_RENDERED_FROM_REQUIRED) | {"scope", "requires_env",
                                                            "requires_mcp_servers"}


def _rendered_from_problem(owner: object, data: object, index: int) -> str | None:
    """Why one `sources` row cannot be trusted, or None. The message names the row and the
    key and never a value; an owner or key that fails validation is shown by position only,
    since it could be anything, a credential included. [NOLOG]"""
    # Imported here: the formats live in dkify.marketplace, which must stay importable
    # without the scaffold, and the scaffold must not import it at module load.
    from dkify.marketplace.hashing import CONTENT_HASH
    from dkify.marketplace.index import SCOPE, SEMVER, name_problem
    from dkify.marketplace.lock import SHA
    from dkify.marketplace.plugin import ENV_NAME, MCP_SERVER

    name = owner[len("plugin:"):] if isinstance(owner, str) and owner.startswith("plugin:") else None
    if name is None or name_problem(name):
        return f"sources.<owner #{index}>: the owner must be plugin:<name>"
    at = f"sources.{owner}"
    if not isinstance(data, dict):
        return f"{at}: must be an object"
    for j, key in enumerate(data):
        if key not in _RENDERED_FROM_KEYS:
            return f"{at}.<key #{j}>: is not a known key"
    for key in _RENDERED_FROM_REQUIRED:
        if not (isinstance(data.get(key), str) and data[key].strip()):
            return f"{at}.{key}: is required and must be a non-empty string"
    ref = data["ref"]
    if not (ref.startswith(f"{name}--v") and SEMVER.match(ref[len(name) + 3:])):
        return f"{at}.ref: must be {name}--v<version>"
    if not SHA.match(data["sha"]):
        return f"{at}.sha: must be a full lowercase commit ID"
    if not CONTENT_HASH.match(data["content_hash"]):
        return f"{at}.content_hash: must be sha256:<64 hex>"
    if data["visibility"] not in ("private", "public"):
        return f"{at}.visibility: must be private or public"
    scope = data.get("scope")
    if scope is not None and not (isinstance(scope, str) and SCOPE.match(scope)):
        return f"{at}.scope: must be null or customer:<slug>"
    if scope is not None and data["visibility"] != "private":
        return f"{at}.scope: is allowed only on a private source"
    for key, grammar in (("requires_env", ENV_NAME), ("requires_mcp_servers", MCP_SERVER)):
        names = data.get(key, [])
        if not (isinstance(names, list) and all(isinstance(n, str) and grammar.match(n) for n in names)):
            return f"{at}.{key}: must be a list of names"
    return None


def _rendered_from(data: dict) -> RenderedFrom:
    """Build a row `_rendered_from_problem` has already accepted."""
    return RenderedFrom(**{k: data[k] for k in _RENDERED_FROM_REQUIRED}, scope=data.get("scope"),
                        requires_env=list(data.get("requires_env", [])),
                        requires_mcp_servers=list(data.get("requires_mcp_servers", [])))


@dataclass
class Manifest:
    schema: int = BASE_SCHEMA
    dkify_version: str = ""
    entries: dict[str, Entry] = field(default_factory=dict)
    #: Seed tombstones (issue #32). A `.dk/` seed a project DELIBERATELY deleted stays
    #: deleted: `classify` honours a tombstone before the "absent → restore" rule, so the
    #: next `init`/`upgrade`/`context refresh` does not resurrect it. A tombstone is cleared
    #: when the seed is written again (presence wins), so re-seeding is a decision, not a trap.
    tombstones: list[str] = field(default_factory=list)
    migrations: list[str] = field(default_factory=list)
    #: Per-owner rendered-from records, keyed by owner (`plugin:<name>`). Empty for every
    #: project without a marketplace plugin, and then not written at all.
    sources: dict[str, RenderedFrom] = field(default_factory=dict)
    #: How `load` fared. Callers branch on this rather than on exceptions, because every
    #: failure mode here has a sane conservative answer and none of them should stop an upgrade.
    #:   ok       read and understood
    #:   absent   no manifest — a project predating this feature, or a fresh one
    #:   corrupt  unreadable; treated as absent, but the operator is told
    #:   future   written by a newer dkify; refuse to interpret rather than rewrite it down
    #:   invalid  a `sources` row this build cannot trust; refused like `future`, never
    #:            treated as absent, because rewriting it would drop the plugin's record
    state: Literal["ok", "absent", "corrupt", "future", "invalid"] = "absent"
    #: For `invalid`: which row and key, and what is wrong. Never a value. [NOLOG]
    problem: str = ""

    def entries_digest(self) -> dict[str, str | None]:
        """Stable recorded file hashes for upgrade characterization."""
        return {rel: entry.sha256 for rel, entry in sorted(self.entries.items())}


# ---------- hashing ----------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str | None:
    """Hash a file's bytes, or None when it is absent. Never raises for a missing file."""
    try:
        return sha256_bytes(path.read_bytes())
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError as exc:
        # A symlink loop (`AGENTS.md <-> CLAUDE.md`) has no bytes to hash; it is DK028's to
        # report, not a reason for a scaffold or an upgrade to die.
        import errno

        if exc.errno == errno.ELOOP:
            return None
        raise


#: Never part of a tree's identity — regenerated by any run, so including them would change the
#: hash every time anyone imported the code. Mirrors `pack._VENDOR_IGNORE`, which excludes the
#: same names from the divergence check; the two must agree or a tree could be "unchanged" to
#: one and "diverged" to the other.
TREE_IGNORE = ("__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv")


def tree_hash(root: Path, ignore: tuple[str, ...] = TREE_IGNORE) -> str | None:
    """A merkle hash over a directory: sorted (relative path, content hash) pairs.

    Path-sensitive on purpose. Hashing contents alone would call two trees identical when a
    file had been renamed, and a rename is exactly the kind of change a vendored tree has to
    propagate.
    """
    if not root.is_dir():
        return None
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.endswith(".pyc"):
            continue
        rel = path.relative_to(root)
        if any(part in ignore or part.endswith(".egg-info") for part in rel.parts):
            continue
        h.update(rel.as_posix().encode())
        h.update(b"\0")
        h.update(sha256_bytes(path.read_bytes()).encode())
        h.update(b"\0")
    return "merkle:" + h.hexdigest()


def contribution_hash(shaped: object) -> str:
    """Hash dkify's CONTRIBUTION to a co-owned file, not the file.

    For a MERGE artifact the file is a shared surface: `.claude/settings.json` holds our hook
    entries and the user's. What we can meaningfully version is the set of keys we put there,
    so that is what gets hashed — canonicalised JSON, sorted keys, so a reformat by an editor
    does not read as a change.
    """
    return "contrib:" + sha256_bytes(
        json.dumps(shaped, sort_keys=True, separators=(",", ":"), default=str).encode()
    )


# ---------- persistence ----------


def manifest_path(project_root: Path) -> Path:
    return project_root / MANIFEST_REL


def load(project_root: Path) -> Manifest:
    """Read the manifest. Never raises — every failure has a conservative answer.

    A tool that dies because its bookkeeping file is malformed is worse than one that shrugs
    and treats every file as user-owned: the second refuses to overwrite anything, which is
    the correct behaviour when you have lost track of what you wrote.
    """
    path = manifest_path(project_root)
    if not path.exists():
        return Manifest(state="absent")
    try:
        raw = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return Manifest(state="corrupt")
    if not isinstance(raw, dict):
        return Manifest(state="corrupt")

    schema = raw.get("schema")
    if not isinstance(schema, int):
        return Manifest(state="corrupt")
    if schema > SCHEMA_VERSION:
        # Refuse to interpret, and — critically — refuse to rewrite. Downgrading the file to a
        # schema we understand would silently discard whatever the newer version recorded.
        return Manifest(schema=schema, state="future")

    if not isinstance(raw.get("entries", {}), dict):
        return Manifest(state="corrupt")
    entries: dict[str, Entry] = {}
    for rel, data in (raw.get("entries") or {}).items():
        if not isinstance(data, dict):
            continue
        entries[rel] = Entry(
            sha256=data.get("sha256"),
            cls=data.get("class", "generated"),
            source=data.get("source", ""),
            source_sha256=data.get("source_sha256"),
            owner=data.get("owner", "core"),
            agent=data.get("agent"),
            version=data.get("version", ""),
            volatile=bool(data.get("volatile", False)),
            tree=bool(data.get("tree", False)),
        )
    tombstones = raw.get("tombstones")
    if not isinstance(tombstones, list):
        tombstones = []
    tombstones = [t for t in tombstones if isinstance(t, str)]

    # A `sources` row says where a plugin's files came from, and the leak rule decides
    # provenance from it. A row this build cannot trust is REFUSED, like a future schema:
    # `corrupt` would let a writer rebuild the manifest without it, which drops the plugin's
    # record and reads as "no plugin here".
    raw_sources = raw.get("sources", {})
    if not isinstance(raw_sources, dict):
        return Manifest(schema=schema, state="invalid",
                        problem="sources: must be an object keyed by plugin:<name>")
    sources: dict[str, RenderedFrom] = {}
    for i, (owner, data) in enumerate(raw_sources.items()):
        problem = _rendered_from_problem(owner, data, i)
        if problem:
            return Manifest(schema=schema, state="invalid", problem=problem)
        sources[owner] = _rendered_from(data)

    return Manifest(
        schema=schema,
        dkify_version=raw.get("dkify_version", ""),
        entries=entries,
        tombstones=tombstones,
        migrations=[v for v in raw.get("migrations", []) if isinstance(v, str)]
        if isinstance(raw.get("migrations", []), list) else [],
        sources=sources,
        state="ok",
    )


def tombstone(m: Manifest, rel: str) -> bool:
    """Record a deliberate seed deletion. Returns whether it changed.

    The one surface for making a deletion stick BEFORE the next upgrade would resurrect it.
    `apply` also auto-records when it finds an installed seed missing — this is the explicit
    half, for when the file is about to be deleted or already is and the operator wants the
    record to exist now. Presence wins: re-seeding clears the tombstone elsewhere.
    """
    if rel in m.tombstones:
        return False
    m.tombstones.append(rel)
    return True


def untombstone(m: Manifest, rel: str) -> bool:
    """Clear a seed tombstone — the file is back, however it got here. Returns whether it changed."""
    if rel not in m.tombstones:
        return False
    m.tombstones.remove(rel)
    return True


def _serialize(m: Manifest, dkify_version: str) -> str:
    payload = {
        "schema": SCHEMA_VERSION if m.sources else BASE_SCHEMA,
        "dkify_version": dkify_version or m.dkify_version,
        "tombstones": sorted(set(m.tombstones)),
        "migrations": sorted(set(m.migrations)),
        "entries": {
            rel: {
                # `class` in the file, `cls` on the dataclass — `class` is a keyword.
                **{k: v for k, v in asdict(e).items() if k != "cls" and v not in (None, False, "")},
                "class": e.cls,
            }
            for rel, e in sorted(m.entries.items())
        },
    }
    # Only when non-empty: a manifest with no plugin stays byte-identical to what a
    # schema-1 dkify writes (R10).
    if m.sources:
        payload["sources"] = {owner: asdict(row) for owner, row in sorted(m.sources.items())}
    # Sorted keys and a trailing newline: this file is committed, so its diffs are read by
    # people. An unstable serialisation would make every upgrade look like it touched
    # everything. No timestamp, for the same reason — a `generated_at` field would guarantee
    # a diff on every run even when nothing moved.
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


#: States no writer may act on: the file holds something this build must not rewrite.
REFUSED_STATES = ("future", "invalid")


class ManifestRefused(Exception):
    """A manifest this build must neither interpret nor rewrite.

    `dkify.pin.PinGroup.invoke` turns it into the message on stderr and exit 1 for every
    command, whichever of the many load-then-save paths it came through. A direct
    `Exception` subclass, so an `except ValueError` or `except RuntimeError` meant for
    something else does not catch it; a bare `except Exception` still does, and the
    guard in `save` is what keeps such a caller from writing.
    """


def refusal(m: Manifest) -> str | None:
    """Why `m` must not be interpreted or rewritten, or None when it may be."""
    if m.state == "future":
        return (f".dk/manifest.json was written by a newer dkify (schema {m.schema}; this build "
                f"understands {SCHEMA_VERSION}). Refusing to interpret or rewrite it; upgrade dkify.")
    if m.state == "invalid":
        return (f".dk/manifest.json has a sources row this dkify cannot trust: {m.problem}. "
                "Fix or remove that row; nothing reads or rewrites the manifest until then.")
    return None


def require_writable(m: Manifest) -> None:
    """Raise `ManifestRefused` for a manifest no writer may act on. Call it right after
    `load`, before writing any file the manifest would record."""
    if message := refusal(m):
        raise ManifestRefused(message)


def save(project_root: Path, m: Manifest, *, dkify_version: str = "") -> bool:
    """Write the manifest if its content changed. Returns whether it wrote.

    The no-op return matters: `upgrade` reports what it did, and rewriting an identical file
    every run would make "already up to date" untrue in its own summary.

    Refuses (`ManifestRefused`) when `m` was loaded from a manifest no writer may act on, or
    when the file on disk is one: a caller that never checked `state` must not rewrite a
    newer schema, or an untrusted `sources` row, down to what it understands. That exact
    clobber is what a pre-guard dkify does to a schema-2 manifest through `pack add`.
    """
    require_writable(m)
    require_writable(load(project_root))
    path = manifest_path(project_root)
    text = _serialize(m, dkify_version)
    if path.exists() and path.read_text() == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


# ---------- the small query surface other modules use ----------


def is_unmodified(m: Manifest, project_root: Path, rel: str) -> bool:
    """Does this file still hold exactly the bytes dkify wrote?

    False when there is no record — the conservative answer. An unrecorded file might be the
    user's, and treating an unknown as ours is the one mistake this whole module exists to
    prevent.
    """
    entry = m.entries.get(rel)
    if entry is None or entry.sha256 is None or entry.cls == "merge":
        return False
    if entry.tree:
        return tree_hash(project_root / rel.rstrip("/")) == entry.sha256
    return sha256_file(project_root / rel) == entry.sha256


def record(m: Manifest, rel: str, entry: Entry) -> None:
    m.entries[rel] = entry


def record_many(m: Manifest, entries: Iterable[tuple[str, Entry]]) -> None:
    for rel, entry in entries:
        m.entries[rel] = entry


def forget(m: Manifest, rel: str) -> None:
    m.entries.pop(rel, None)


def forget_owner(m: Manifest, owner: str) -> list[str]:
    """Drop every row belonging to one owner (e.g. `pack:cf`). Returns what was dropped."""
    dropped = [rel for rel, e in m.entries.items() if e.owner == owner]
    for rel in dropped:
        del m.entries[rel]
    return dropped
