"""The filesystem mesh — still readable, now parseable and safe to write concurrently.

THREE THINGS FIXED, ALL OF THEM PRESENT IN THE ORIGINAL.

  Atomic writes. It used `path.write_text`, which truncates then writes. A crash
  mid-write left a half-record, and the reader had no way to tell.

  Locking. There was none — not a lockfile, not an flock, nothing. Two `enroll`s on one
  machine were a read-modify-write race on `mesh.yaml` and one of them simply lost. The
  module docstring called this "single-writer-per-path, readers are lock-free", which is
  true of the record files and was never true of the registry.

  YAML front matter instead of four regexes. Parsing becomes total rather than
  best-effort, and the files stay readable — which is the entire point of a markdown
  mesh. Legacy bold-key files are still READ; they are only rewritten in the new shape.
"""

from __future__ import annotations

import fcntl
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import yaml

from dkify import attribution
from dkify.mesh.backends.base import (
    MeshConflict,
    MeshNotFound,
    MeshReadOnly,
    SyncReport,
)
from dkify.mesh.records import (
    DEFAULT_HANDOFF_EXPIRY_DAYS,
    DEFAULT_STALE_DAYS,
    DEFAULT_TAG,
    MeshDecision,
    MeshDigest,
    MeshHandoff,
    MeshProject,
    MeshResponse,
    MeshStatus,
    decision_slug,
    is_stale,
    slugify,
    utc_now,
)

#: The PACKAGED default, deliberately, not the project's override. A mesh record is a
#: CROSS-PROJECT artifact: the directory is shared, other projects read it, and
#: `_split` strips this trailer by text when a record round-trips. A per-project
#: override would leak one project's attribution into a shared directory and would
#: stop older records round-tripping. It carries the tool's identity, not a
#: project's — and it is still the single source (011 D303), just the stable end.
TRAILER = attribution.DEFAULT_TRAILER

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\s*\n", re.S)
#: The legacy shape. Read, never written.
_LEGACY_FROM = re.compile(r"^\*\*From\*\*:\s*(.+?)\s*$", re.M)
_LEGACY_TO = re.compile(r"^\*\*To\*\*:\s*(.+?)\s*$", re.M)
_LEGACY_OPENED = re.compile(r"^\*\*Opened\*\*:\s*(\S+)", re.M)
_LEGACY_RESPONSE = re.compile(r"^###\s+(\S+)\s+—\s+(.+?)\s*$", re.M)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf-8", suffix=".tmp"
    ) as fh:
        tmp = Path(fh.name)
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


@contextmanager
def _locked(path: Path):
    """An exclusive lock on a sidecar, held for the whole read-modify-write.

    On the registry rather than on each record: records are single-writer by
    convention, the registry is not.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".lock")
    with lock.open("a+") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _document(data: dict, body: str = "") -> str:
    """A record: YAML front matter, then whatever prose it carries, then the trailer."""
    front = yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)
    parts = ["---", front.rstrip("\n"), "---", ""]
    if body.strip():
        parts += [body.rstrip("\n"), ""]
    parts += ["---", "", TRAILER, ""]
    return "\n".join(parts)


def _split(text: str) -> tuple[dict, str]:
    m = _FRONT_MATTER.match(text)
    if not m:
        return {}, text
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return {}, text
    body = text[m.end():]
    # Drop the attribution trailer so it never round-trips into a record's body.
    if TRAILER.splitlines()[0] in body:
        body = body.split("---\n\n" + TRAILER.splitlines()[0])[0]
    return (data if isinstance(data, dict) else {}), body.strip()


class LocalBackend:
    """`~/.dk-mesh/` — the default, and the offline story."""

    kind = "local"

    def __init__(self, root: Path, *, writable: bool = True):
        self.root = Path(root)
        self.writable = writable

    # ---------- paths ----------

    def _projects_dir(self, tag: str) -> Path:
        return self.root / "projects" / tag

    def _handoffs_dir(self, tag: str, state: str = "open") -> Path:
        return self.root / "handoffs" / tag / state

    def _decisions_dir(self, tag: str) -> Path:
        return self.root / "decisions" / tag

    @property
    def _registry(self) -> Path:
        return self.root / "mesh.yaml"

    def _require_writable(self) -> None:
        if not self.writable:
            raise MeshReadOnly("this mesh is configured read-only; `dkify mesh enroll` to write")

    # ---------- lifecycle ----------

    def ensure(self, tag: str = DEFAULT_TAG) -> None:
        for d in (
            self._projects_dir(tag),
            self._handoffs_dir(tag, "open"),
            self._handoffs_dir(tag, "closed"),
            self._decisions_dir(tag),
        ):
            d.mkdir(parents=True, exist_ok=True)
        if not self._registry.exists():
            _atomic_write(self._registry, yaml.dump({"version": 1, "tags": {}}))
        # Lock sidecars and half-written temp files are per-machine and transient. A git
        # mesh that tracked them would sync one machine's lock to every other, and a
        # `.lock` arriving from a peer is meaningless.
        ignore = self.root / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*.lock\n*.tmp\n")

    def health(self) -> str:
        return "ok" if self.root.is_dir() else f"missing: {self.root}"

    def sync(self) -> SyncReport:
        return SyncReport(message="no sync for a local mesh")

    # ---------- projects ----------

    def enroll(self, project: MeshProject) -> MeshProject:
        self._require_writable()
        self.ensure(project.tag)
        # Locked: this is a read-modify-write on a file every project shares, and it
        # was previously racy.
        with _locked(self._registry):
            data = yaml.safe_load(self._registry.read_text()) if self._registry.exists() else None
            data = data if isinstance(data, dict) else {"version": 1, "tags": {}}
            tags = data.setdefault("tags", {})
            entry = tags.setdefault(project.tag, {}).setdefault("projects", {})
            record = project.to_dict()
            record["last_seen_at"] = utc_now().isoformat()
            # ENROLMENT IS A PUT, WITH ONE EXCEPTION. Re-enrolling replaces the record —
            # that is what makes `mesh enroll` the way to correct a stale remote or a
            # changed agent list. `enrolled_at` is carried over because it is a fact about
            # history rather than a field the client owns, and because `records.is_stale`
            # falls back to it: a project that re-enrolled would otherwise reset its own
            # staleness clock without publishing anything.
            existing = entry.get(project.name) or {}
            if existing.get("enrolled_at"):
                record["enrolled_at"] = existing["enrolled_at"]
            entry[project.name] = record
            _atomic_write(
                self._registry,
                yaml.dump(data, default_flow_style=False, sort_keys=False),
            )
        return MeshProject.from_dict(record)

    def list_projects(self, tag: str = DEFAULT_TAG) -> list[MeshProject]:
        if not self._registry.exists():
            return []
        try:
            data = yaml.safe_load(self._registry.read_text()) or {}
        except yaml.YAMLError:
            return []
        entries = ((data.get("tags") or {}).get(tag) or {}).get("projects") or {}
        out = []
        for name, record in sorted(entries.items()):
            record = dict(record or {})
            record.setdefault("name", name)
            record.setdefault("tag", tag)
            out.append(MeshProject.from_dict(record))
        return out

    def remove_project(self, name: str, tag: str = DEFAULT_TAG) -> None:
        self._require_writable()
        with _locked(self._registry):
            data = yaml.safe_load(self._registry.read_text()) if self._registry.exists() else None
            data = data if isinstance(data, dict) else {}
            entries = ((data.get("tags") or {}).get(tag) or {}).get("projects") or {}
            if name not in entries:
                raise MeshNotFound(f"{name} is not enrolled in tag {tag}")
            del entries[name]
            _atomic_write(self._registry, yaml.dump(data, default_flow_style=False, sort_keys=False))
        path = self._projects_dir(tag) / f"{name}.md"
        path.unlink(missing_ok=True)

    # ---------- status ----------

    def get_status(self, name: str, tag: str = DEFAULT_TAG) -> MeshStatus | None:
        path = self._projects_dir(tag) / f"{name}.md"
        if not path.exists():
            return None
        data, body = _split(path.read_text())
        if not data:
            return self._legacy_status(name, tag, path.read_text())
        data.setdefault("project", name)
        data.setdefault("tag", tag)
        status = MeshStatus.from_dict(data)
        return status if status.notes or not body else MeshStatus.from_dict({**data, "notes": body})

    def _legacy_status(self, name: str, tag: str, text: str) -> MeshStatus:
        """A pre-front-matter record. Read so an existing mesh keeps working."""
        def grab(label: str) -> str | None:
            m = re.search(rf"^\*\*{label}\*\*:\s*(.+?)\s*$", text, re.M)
            value = m.group(1).strip() if m else None
            return None if value in (None, "none", "_none_") else value

        notes = ""
        if "## Notes" in text:
            notes = text.split("## Notes", 1)[1].split("\n---", 1)[0].strip()
        return MeshStatus(
            project=name,
            tag=tag,
            branch=grab("Branch"),
            active_spec=grab("Active spec"),
            stage=grab("Stage"),
            notes=notes,
            updated_at=MeshStatus.from_dict({"updated_at": grab("Updated")}).updated_at,
        )

    def put_status(self, status: MeshStatus, *, if_match: int | None = None) -> MeshStatus:
        self._require_writable()
        self.ensure(status.tag)
        path = self._projects_dir(status.tag) / f"{status.project}.md"
        current = self.get_status(status.project, status.tag)
        if current and if_match is not None and current.revision != if_match:
            raise MeshConflict(
                f"status for {status.project} is at revision {current.revision}, not {if_match}",
                current.revision,
            )
        updated = MeshStatus(
            project=status.project,
            tag=status.tag,
            branch=status.branch,
            active_spec=status.active_spec,
            stage=status.stage,
            blocking_on=status.blocking_on,
            blocked_by_us=status.blocked_by_us,
            notes=status.notes,
            updated_at=utc_now(),
            updated_by=status.updated_by,
            revision=(current.revision if current else 0) + 1,
        )
        data = updated.to_dict()
        notes = data.pop("notes", "")
        _atomic_write(path, _document(data, f"## Notes\n\n{notes}" if notes else ""))
        return updated

    # ---------- handoffs ----------

    def _handoff_path(self, handoff_id: str, tag: str) -> Path | None:
        for state in ("open", "closed"):
            path = self._handoffs_dir(tag, state) / f"{handoff_id}.md"
            if path.exists():
                return path
        return None

    def open_handoff(self, handoff: MeshHandoff) -> MeshHandoff:
        self._require_writable()
        self.ensure(handoff.tag)
        stamp = handoff.opened_at.strftime("%Y-%m-%d")
        handoff_id = handoff.id or f"{stamp}-{slugify(handoff.frm, limit=24)}-to-" \
                                   f"{slugify(handoff.to, limit=24)}-{slugify(handoff.topic, limit=40)}"
        created = MeshHandoff(
            id=handoff_id, frm=handoff.frm, to=handoff.to, topic=handoff.topic,
            tag=handoff.tag, body=handoff.body, state="open",
            opened_at=handoff.opened_at, opened_by=handoff.opened_by, revision=1,
        )
        self._write_handoff(created)
        return created

    def _write_handoff(self, handoff: MeshHandoff) -> Path:
        data = handoff.to_dict()
        body = data.pop("body", "")
        responses = data.pop("responses", [])
        prose = [body.strip()] if body.strip() else []
        if responses:
            prose.append("## Responses (append-only)")
            for r in responses:
                prose.append(f"### {r['at']} — {r['author']}\n\n{r['message']}")
        state_dir = self._handoffs_dir(handoff.tag, handoff.state)
        path = state_dir / f"{handoff.id}.md"
        _atomic_write(path, _document({**data, "responses": responses}, "\n\n".join(prose)))
        # A close moves the record; leaving the open copy behind would double-count it.
        other = self._handoffs_dir(handoff.tag, "open" if handoff.state == "closed" else "closed")
        (other / f"{handoff.id}.md").unlink(missing_ok=True)
        return path

    def get_handoff(self, handoff_id: str, tag: str = DEFAULT_TAG) -> MeshHandoff:
        path = self._handoff_path(handoff_id, tag)
        if path is None:
            raise MeshNotFound(f"no handoff {handoff_id}")
        data, body = _split(path.read_text())
        if not data:
            return self._legacy_handoff(handoff_id, tag, path)
        data.setdefault("id", handoff_id)
        data.setdefault("tag", tag)
        data.setdefault("state", "closed" if path.parent.name == "closed" else "open")
        if not data.get("body"):
            data["body"] = body.split("## Responses")[0].strip()
        return MeshHandoff.from_dict(data)

    def _legacy_handoff(self, handoff_id: str, tag: str, path: Path) -> MeshHandoff:
        text = path.read_text()
        frm = _LEGACY_FROM.search(text)
        to = _LEGACY_TO.search(text)
        opened = _LEGACY_OPENED.search(text)
        responses = tuple(
            MeshResponse.from_dict({"at": at, "author": author, "message": ""})
            for at, author in _LEGACY_RESPONSE.findall(text)
        )
        return MeshHandoff(
            id=handoff_id,
            frm=frm.group(1) if frm else "",
            to=to.group(1) if to else "",
            topic=handoff_id,
            tag=tag,
            state="closed" if path.parent.name == "closed" else "open",
            opened_at=MeshHandoff.from_dict({"opened_at": opened.group(1) if opened else None}).opened_at,
            responses=responses,
        )

    def list_handoffs(
        self,
        tag: str = DEFAULT_TAG,
        *,
        state: str | None = None,
        project: str | None = None,
        role: str | None = None,
    ) -> list[MeshHandoff]:
        states = [state] if state in ("open", "closed") else ["open", "closed"]
        out: list[MeshHandoff] = []
        for st in states:
            for path in sorted(self._handoffs_dir(tag, st).glob("*.md")):
                out.append(self.get_handoff(path.stem, tag))
        if project:
            # Against the parsed FIELDS. The predecessor scanned each file's raw text for
            # the literal `**From**: <name>`, which matched a mention in a body too.
            if role == "from":
                out = [h for h in out if h.frm == project]
            elif role == "to":
                out = [h for h in out if h.to == project]
            else:
                out = [h for h in out if project in (h.frm, h.to)]
        return sorted(out, key=lambda h: h.opened_at, reverse=True)

    def respond(self, handoff_id: str, author: str, message: str,
                tag: str = DEFAULT_TAG) -> MeshHandoff:
        self._require_writable()
        handoff = self.get_handoff(handoff_id, tag)
        updated = handoff.with_response(MeshResponse(at=utc_now(), author=author, message=message))
        self._write_handoff(updated)
        return updated

    def close_handoff(self, handoff_id: str, closed_by: str, reason: str = "",
                      tag: str = DEFAULT_TAG, *, if_match: int | None = None) -> MeshHandoff:
        self._require_writable()
        handoff = self.get_handoff(handoff_id, tag)
        if if_match is not None and handoff.revision != if_match:
            raise MeshConflict(
                f"handoff is at revision {handoff.revision}, not {if_match}", handoff.revision
            )
        if handoff.state == "closed":
            return handoff
        from dataclasses import replace

        closed = replace(
            handoff, state="closed", closed_at=utc_now(), closed_by=closed_by,
            close_reason=reason or None, revision=handoff.revision + 1,
        )
        self._write_handoff(closed)
        return closed

    # ---------- decisions ----------

    def create_decision(self, decision: MeshDecision) -> tuple[MeshDecision, bool]:
        if not decision.title.strip():
            raise ValueError("Decision title must not be blank")
        self._require_writable()
        self.ensure(decision.tag)
        slug = decision.slug or decision_slug(decision.decided_on, decision.title)
        path = self._decisions_dir(decision.tag) / f"{slug}.md"
        if path.exists():
            # Create-only, and a repeat is NOT an error. The predecessor raised
            # FileExistsError, which made a client handle an exception for a retry that
            # changed nothing.
            return self.list_decision(slug, decision.tag), False
        from dataclasses import replace

        created = replace(decision, slug=slug)
        data = created.to_dict()
        body = data.pop("body", "")
        _atomic_write(path, _document(data, body))
        return created, True

    def list_decision(self, slug: str, tag: str = DEFAULT_TAG) -> MeshDecision:
        path = self._decisions_dir(tag) / f"{slug}.md"
        if not path.exists():
            raise MeshNotFound(f"no decision {slug}")
        data, body = _split(path.read_text())
        data.setdefault("slug", slug)
        data.setdefault("tag", tag)
        if not data.get("body"):
            data["body"] = body
        return MeshDecision.from_dict(data)

    def list_decisions(self, tag: str = DEFAULT_TAG, *,
                       since: date | None = None) -> list[MeshDecision]:
        out = []
        for path in sorted(self._decisions_dir(tag).glob("*.md"), reverse=True):
            try:
                decision = self.list_decision(path.stem, tag)
            except MeshNotFound:
                continue
            if since and decision.decided_on < since:
                continue
            out.append(decision)
        return out

    # ---------- digest ----------

    def digest(
        self,
        tag: str = DEFAULT_TAG,
        *,
        project: str | None = None,
        stale_days: int = DEFAULT_STALE_DAYS,
        expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    ) -> MeshDigest:
        now = utc_now()
        projects = self.list_projects(tag)
        handoffs = self.list_handoffs(tag, state="open")
        decisions = self.list_decisions(tag)[:5]
        return MeshDigest(
            tag=tag,
            projects=len(projects),
            stale_projects=tuple(
                p.name for p in projects
                if is_stale(p, self.get_status(p.name, tag), stale_days, now)
            ),
            open_handoffs=len(handoffs),
            expired_handoffs=sum(1 for h in handoffs if h.is_expired(expiry_days, now)),
            handoffs_to_me=sum(1 for h in handoffs if project and h.to == project),
            recent_decisions=tuple((d.slug, d.title) for d in decisions),
        )
