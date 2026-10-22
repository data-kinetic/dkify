#!/usr/bin/env python3
"""Read-only readiness inventory; raw evidence belongs in an external private directory.

This maintainer helper establishes structural identity, never approval, legal clearance,
secret absence or permission to mutate. Hosted metadata is an inventory of candidates,
not a claim that downloadable content has been reviewed. No installation or deletion.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import stat
import tempfile
import uuid
from pathlib import Path

from dkify import config, emit, proc

FORMAT = "dk.readiness.inventory.v1"
HOSTED = {
    "repository": "", "pulls": "/pulls?state=all", "issues": "/issues?state=all",
    "comments": "/issues/comments", "reviews": "/pulls/comments",
    "releases": "/releases", "runs": "/actions/runs", "artifacts": "/actions/artifacts",
    "rulesets": "/rulesets", "hooks": "/hooks", "deployments": "/deployments",
    "environments": "/environments", "workflows": "/actions/workflows",
}


class Refusal(Exception):
    """A static reason code, safe for ordinary output."""


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def command(argv: list[str], project: Path, input: bytes | None = None) -> bytes:
    """Capture both streams; never incorporate raw diagnostics into exceptions."""
    try:
        env = None
        if argv[0] == "git":
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                       GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
        code, out, _err, timeout = proc.run(argv, cwd=project, timeout=120, env=env,
                                           watchdog=argv[0] != "git", input=input)
    except OSError:
        raise Refusal("command_unavailable") from None
    if code or timeout:
        raise Refusal("observation_unavailable")
    return out


def git(project: Path, *args: str, input: bytes | None = None) -> bytes:
    return command(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                    "-c", "protocol.allow=never", "-c", "core.hooksPath=" + os.devnull, *args], project, input=input)


def worktrees(project: Path) -> list[dict]:
    records = []
    for block in git(project, "worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = {}
        for field in block.split(b"\0"):
            if field:
                key, _, value = os.fsdecode(field).partition(" ")
                fields[key] = value
        if fields:
            records.append(fields)
    return records


def private_directory(destination: Path, project: Path) -> Path:
    """Refuse links, broad permissions and overlap with any publication worktree.

    A caller provisions the directory. Requiring it to exist avoids an attacker
    substituting an unvalidated ancestor during recursive mkdir.
    """
    destination = destination.absolute()
    for part in [destination, *destination.parents]:
        if part.is_symlink():
            raise Refusal("unsafe_destination")
        metadata = part.stat()
        if metadata.st_uid not in {0, os.getuid()} or (metadata.st_mode & 0o022 and not metadata.st_mode & stat.S_ISVTX):
            raise Refusal("unsafe_destination")
    try:
        info = destination.stat()
    except OSError:
        raise Refusal("unsafe_destination") from None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Refusal("unsafe_destination")
    resolved = destination.resolve()
    for tree in worktrees(project):
        root = Path(tree["worktree"]).resolve()
        if resolved.is_relative_to(root) or root.is_relative_to(resolved):
            raise Refusal("unsafe_destination")
    # Also refuse an external audit folder already living in another repository.
    if any((parent / ".git").exists() for parent in [resolved, *resolved.parents]):
        raise Refusal("unsafe_destination")
    return resolved


def write_private(directory: Path, name: str, value: object) -> Path:
    """Atomic, restrictive, create-only private JSON. Names are fixed by the caller."""
    if Path(name).name != name:
        raise Refusal("unsafe_destination")
    target = directory / name
    if os.path.lexists(target):
        raise Refusal("evidence_exists")
    fd, temporary = tempfile.mkstemp(prefix=".readiness-", dir=directory)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, sort_keys=True, ensure_ascii=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # Atomic no-clobber publication: hard-link, then unlink the temporary name.
        os.link(temporary, target, follow_symlinks=False)
    except FileExistsError:
        raise Refusal("evidence_exists") from None
    finally:
        os.unlink(temporary)
    return target


def read_private(path: Path) -> object:
    """Require an owned restrictive evidence file outside repository ancestry."""
    path = path.absolute()
    for part in [path, *path.parents]:
        if part.is_symlink():
            raise Refusal("unsafe_evidence")
        info = part.stat()
        if info.st_uid not in {0, os.getuid()} or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX):
            raise Refusal("unsafe_evidence")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Refusal("unsafe_evidence")
    if path.parent.stat().st_mode & 0o077 or any((p / ".git").exists() for p in path.parents):
        raise Refusal("unsafe_evidence")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        return json.load(stream)


def file_state(root: Path, relative: str) -> dict:
    path = root / relative
    # Do not traverse symlink parents (including ignored directory links).
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise Refusal("unsafe_source_path")
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_symlink():
            return {"kind": "boundary", "reason": "symlink_parent"}
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"kind": "missing"}
    result = {"mode": stat.S_IMODE(info.st_mode), "size": info.st_size}
    if stat.S_ISLNK(info.st_mode):
        result.update(kind="symlink", target=os.readlink(path))
    elif stat.S_ISREG(info.st_mode):
        h = hashlib.sha256()
        # O_NOFOLLOW closes the lstat/open symlink substitution window.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        after = path.lstat()
        if any(getattr(after, key) != getattr(info, key) for key in
               ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")):
            raise Refusal("source_drift")
        result.update(kind="file", sha256=h.hexdigest())
    elif stat.S_ISDIR(info.st_mode):
        result.update(kind="directory", boundary=True)
    else:
        result.update(kind="special", boundary=True)
    return result


def local_inventory(project: Path, consumer_objects: tuple[str, ...] = ()) -> dict:
    """Inventory all registered trees, index stages, refs and reflog object roots.

    Git enumerates paths without following links. Connection/runtime state is a
    declared boundary: list the candidate, never read through its subtree.
    """
    project = project.resolve()
    common = os.fsdecode(git(project, "rev-parse", "--git-common-dir").strip())
    result = {"repository": str(project), "common_dir": str((project / common).resolve()),
              "baseline": git(project, "rev-parse", "HEAD").decode().strip(),
              "refs": git(project, "for-each-ref", "--format=%(refname) %(objectname) %(symref)").decode().splitlines(),
              "worktrees": [], "consumer_objects": []}
    for obj in consumer_objects:
        # rev-parse with end-of-options prevents option injection, cat-file proves existence.
        resolved = git(project, "rev-parse", "--verify", "--end-of-options", obj + "^{object}").decode().strip()
        git(project, "cat-file", "-e", resolved)
        result["consumer_objects"].append(resolved)
    for tree in worktrees(project):
        root = Path(tree["worktree"])
        if not root.is_dir():
            raise Refusal("worktree_unavailable")
        entries = []
        index = git(root, "ls-files", "--stage", "-z")
        tracked = {os.fsdecode(line.split(b"\t", 1)[1]) for line in index.split(b"\0") if line}
        untracked = {os.fsdecode(p) for p in git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0") if p}
        # Ignored directory candidates are explicit boundaries, not recursive archives.
        ignored = {os.fsdecode(p).rstrip("/") for p in git(root, "ls-files", "--others", "--ignored", "--directory", "--exclude-standard", "-z").split(b"\0") if p}
        connection = config.ops_dir(root).resolve()
        for relative in sorted(tracked | untracked | ignored):
            category = "tracked" if relative in tracked else "ignored" if relative in ignored else "untracked"
            if (root / relative).absolute().is_relative_to(connection):
                state = {"kind": "boundary", "reason": "external_connection"}
            else:
                state = file_state(root, relative)
            entries.append({"id": uuid.uuid4().hex, "path": relative, "category": category, **state})
        gitdir = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir").strip()))
        index_path = gitdir / "index"
        result["worktrees"].append({
            "registration": tree, "entries": entries,
            "refs": git(root, "for-each-ref", "--format=%(refname) %(objectname) %(symref)").decode().splitlines(),
            "head": git(root, "rev-parse", "HEAD").decode().strip(),
            "index": os.fsdecode(index),
            "index_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest() if index_path.exists() else None,
            # git status/diff may execute clean filters. Raw index stages plus
            # raw file identities preserve more information without executing them.
            "status": {"basis": "raw-index-and-files", "entries": len(entries)},
            "reflogs": git(root, "reflog", "show", "--all", "--format=%H %gD").decode().splitlines(),
            "reflog_objects": git(root, "rev-list", "--reflog", "--all", "--objects").decode().splitlines(),
        })
    return result


def hosted_inventory(project: Path, repository: str, categories: tuple[str, ...]) -> dict:
    """Paginate explicit candidate surfaces. An inaccessible page invalidates its category."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise Refusal("invalid_repository")
    records, unavailable = {}, []
    for category in categories:
        if category not in HOSTED:
            raise Refusal("invalid_category")
        endpoint = f"repos/{repository}{HOSTED[category]}"
        try:
            # --slurp retains page boundaries and rejects gh failures instead of accepting partial JSON.
            pages = json.loads(command(["gh", "api", "--paginate", "--slurp", endpoint], project))
            if not isinstance(pages, list) or not pages:
                raise ValueError
            records[category] = pages
        except (Refusal, ValueError):
            unavailable.append(category)
    return {"repository": repository, "requested": list(categories), "records": records,
            "unavailable": unavailable, "coverage": "candidate-metadata-only",
            "content_reviewed": False}


def identity(value: object) -> object:
    """Opaque record IDs are random labels, not hashes of private values."""
    result = copy.deepcopy(value)
    if isinstance(result, dict):
        local = result.get("local", result)
        for tree in local.get("worktrees", []):
            for entry in tree.get("entries", []):
                entry.pop("id", None)
    return result


def make_inventory(local: dict, hosted: dict | None) -> dict:
    scope = {"local": local, "hosted": hosted}
    unavailable = hosted["unavailable"] if hosted else []
    return {"format": FORMAT, "snapshot_id": uuid.uuid4().hex, "baseline": local["baseline"],
            "scope_digest": digest(identity(scope)), "scope": scope,
            "complete": not unavailable, "unavailable": unavailable,
            "restrictions": ["structural-only", "no-authority", "no-content-clearance"]}


def projection(manifest: dict) -> dict:
    counts = {"worktrees": len(manifest["scope"]["local"]["worktrees"]),
              "refs": len(manifest["scope"]["local"]["refs"])}
    for tree in manifest["scope"]["local"]["worktrees"]:
        for entry in tree["entries"]:
            category = entry["category"]
            counts[category] = counts.get(category, 0) + 1
    return {"snapshot_id": manifest["snapshot_id"], "scope_digest": manifest["scope_digest"],
            "baseline": manifest["baseline"], "complete": manifest["complete"], "counts": counts,
            "unavailable_categories": len(manifest["unavailable"])}


def verify(manifest: dict, current: dict, dispositions: list[dict] | None = None,
           approval: dict | None = None, purpose: str | None = None) -> list[str]:
    """Fail closed on omissions/drift. Approval authenticity always needs a person."""
    failures = []
    if manifest.get("format") != FORMAT or current.get("format") != FORMAT:
        return ["unsupported_format"]
    for record in (manifest, current):
        if record.get("scope_digest") != digest(identity(record.get("scope"))):
            failures.append("invalid_scope_digest")
        if not record.get("complete") or record.get("unavailable"):
            failures.append("incomplete_coverage")
    if manifest.get("scope_digest") != current.get("scope_digest"):
        failures.append("source_drift")
    items = [entry for tree in manifest["scope"]["local"]["worktrees"] for entry in tree["entries"]]
    ids = [entry["id"] for entry in items]
    if len(ids) != len(set(ids)):
        failures.append("duplicate_item")
    if dispositions is not None:
        selected = [row.get("item_id") for row in dispositions]
        if len(selected) != len(set(selected)):
            failures.append("duplicate_disposition")
        if set(selected) != set(ids):
            failures.append("disposition_coverage")
        if any(row.get("action") not in {"retain", "move", "private-archive", "remove"} for row in dispositions):
            failures.append("invalid_disposition")
    if purpose is not None:
        if not approval or approval.get("scope_digest") != manifest["scope_digest"] or approval.get("purpose") != purpose:
            failures.append("missing_or_stale_authority")
        # No machine field can authenticate an owner instruction. Always require independent review.
        failures.append("manual_authority_required")
    return sorted(set(failures))


def write_blob(directory: Path, name: str, data: bytes) -> dict:
    """Publish an immutable private artifact without overwriting an earlier capture."""
    if Path(name).name != name or name in {"", ".", ".."}:
        raise Refusal("unsafe_destination")
    fd, temporary = tempfile.mkstemp(prefix=".readiness-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, directory / name, follow_symlinks=False)
    except FileExistsError:
        raise Refusal("evidence_exists") from None
    finally:
        os.unlink(temporary)
    return {"artifact": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def read_blob(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Refusal("invalid_backup")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read()


def checked_blob(directory: Path, record: dict) -> bytes:
    name = record["artifact"]
    if Path(name).name != name or name in {"", ".", ".."}:
        raise Refusal("invalid_backup")
    try:
        data = read_blob(directory / name)
    except OSError:
        raise Refusal("invalid_backup") from None
    if len(data) != record["size"] or hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise Refusal("invalid_backup")
    return data


def validate_snapshot(project: Path, snapshot: dict) -> dict:
    """Bind recovery to a real, complete local inventory, not self-asserted status."""
    try:
        local = snapshot["scope"]["local"]
        required = {"repository", "common_dir", "baseline", "refs", "worktrees", "consumer_objects"}
        if not required <= local.keys() or not local["worktrees"]:
            raise Refusal("invalid_snapshot")
        if snapshot["baseline"] != local["baseline"] or not snapshot["snapshot_id"]:
            raise Refusal("invalid_snapshot")
        if Path(local["repository"]).resolve() != project.resolve():
            raise Refusal("invalid_snapshot")
        ids = [e["id"] for t in local["worktrees"] for e in t["entries"]]
        if len(ids) != len(set(ids)):
            raise Refusal("invalid_snapshot")
        current = make_inventory(local_inventory(project, tuple(local["consumer_objects"])), snapshot["scope"]["hosted"])
        failures = verify(snapshot, current)
        if failures:
            raise Refusal("source_drift" if "source_drift" in failures else "invalid_snapshot")
        return local
    except (KeyError, TypeError, ValueError):
        raise Refusal("invalid_snapshot") from None


def all_objects(project: Path, local: dict) -> list[str]:
    common = Path(local["common_dir"])
    # A self-contained pack cannot prove omitted external/promised/shallow history.
    if ((common / "shallow").exists() or (common / "objects/info/alternates").exists()
            or (common / "objects/info/http-alternates").exists()
            or any((common / "objects/pack").glob("*.promisor"))):
        raise Refusal("unsupported_object_source")
    settings = git(project, "config", "--local", "--list").decode().lower().splitlines()
    if any(line.startswith("extensions.partialclone=") or
           (line.startswith("remote.") and ".promisor=" in line and not line.endswith("=false")) for line in settings):
        raise Refusal("unsupported_object_source")
    objects = git(project, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").decode().splitlines()
    if not objects or len(objects) != len(set(objects)) or any(not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", x) for x in objects):
        raise Refusal("missing_objects")
    required = set(local["consumer_objects"])
    for tree in local["worktrees"]:
        required.add(tree["head"])
        required.update(line.split(" ", 2)[1] for line in tree["refs"])
        required.update(line.split(" ", 1)[0] for line in tree["reflog_objects"])
        for line in tree["index"].split("\0"):
            if line:
                mode, oid, _ = line.split("\t", 1)[0].split(" ")
                if mode != "160000":  # gitlink objects belong to a separate repository.
                    required.add(oid)
    if not required <= set(objects):
        raise Refusal("missing_objects")
    return sorted(objects)


def safe_relative(relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(p in {"..", ".git"} for p in path.parts):
        raise Refusal("unsafe_source_path")
    return path


def safe_link(relative: str, target: str) -> None:
    # Preserve link metadata without permitting scratch links to escape its tree.
    if Path(target).is_absolute():
        raise Refusal("unsafe_source_link")
    parts = list(safe_relative(relative).parent.parts)
    for part in Path(target).parts:
        if part == "..":
            if not parts:
                raise Refusal("unsafe_source_link")
            parts.pop()
        elif part != ".":
            parts.append(part)
    if ".git" in parts:
        raise Refusal("unsafe_source_link")


def backup(project: Path, snapshot: dict, destination: Path, selection: list[str] | None = None) -> dict:
    """Capture every local object, exact indexes and explicitly bounded file state.

    Default selection preserves all concrete non-boundary entries. An explicit
    selection may omit non-Git files but never a tracked file. Ignored directories,
    connections, submodules and special files remain counted boundaries, not proof
    that their contents were preserved. No source configuration, filters or hooks run.
    """
    private = private_directory(destination, project)
    if any(private.iterdir()):
        raise Refusal("nonempty_destination")
    local = validate_snapshot(project, snapshot)
    objects = all_objects(project, local)
    selected = set(selection) if selection is not None else None
    if selected is not None and len(selected) != len(selection):
        raise Refusal("invalid_selection")
    entries = [e for t in local["worktrees"] for e in t["entries"]]
    eligible = {e["id"] for e in entries if e["kind"] in {"file", "symlink", "missing"}}
    mandatory = {e["id"] for e in entries if e["category"] == "tracked" and e["kind"] in {"file", "symlink", "missing"}}
    if selected is not None and (not selected <= eligible or not mandatory <= selected):
        raise Refusal("invalid_selection")
    selected = eligible if selected is None else selected
    saved = {"format": "dk.readiness.backup.v1", "snapshot_id": snapshot["snapshot_id"],
             "scope_digest": snapshot["scope_digest"], "objects": objects, "trees": [],
             "boundaries": len(entries) - len(eligible), "excluded_files": len(eligible - selected),
             "selection": sorted(selected),
             "object_format": git(project, "rev-parse", "--show-object-format").decode().strip()}
    pack = git(project, "pack-objects", "--stdout", "--no-reuse-delta", "--no-reuse-object",
               input=("\n".join(objects) + "\n").encode())
    saved["pack"] = write_blob(private, "objects.pack", pack)
    for number, tree in enumerate(local["worktrees"]):
        root = Path(tree["registration"]["worktree"])
        gitdir = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir").strip()))
        record = {"head": read_source(gitdir / "HEAD"), "refs": tree["refs"], "files": [], "shared_indexes": []}
        # HEAD is stored as text; index is byte-for-byte including cache extensions.
        record["head"] = record["head"].decode()
        if tree["index_sha256"] is not None:
            data = read_source(gitdir / "index")
            if hashlib.sha256(data).hexdigest() != tree["index_sha256"]:
                raise Refusal("source_drift")
            record["index"] = write_blob(private, f"index-{number:04d}", data)
            shared = os.fsdecode(git(root, "rev-parse", "--shared-index-path").strip())
            if shared:
                source = Path(shared) if Path(shared).is_absolute() else root / shared
                if not re.fullmatch(r"sharedindex\.[0-9a-f]{40,64}", source.name) or source.is_symlink():
                    raise Refusal("unsupported_index")
                record["shared_indexes"].append({"name": source.name, **write_blob(private, f"shared-{number:04d}", read_source(source))})
        else:
            record["index"] = None
        for entry in tree["entries"]:
            if entry["id"] not in selected:
                continue
            relative = entry["path"]
            safe_relative(relative)
            if file_state(root, relative) != {k: v for k, v in entry.items() if k not in {"id", "path", "category"}}:
                raise Refusal("source_drift")
            item = {"entry": entry}
            if entry["kind"] == "file":
                data = read_source(root / relative)
                if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                    raise Refusal("source_drift")
                name = "file-" + entry["sha256"]
                item.update({"artifact": name, "sha256": entry["sha256"], "size": len(data)})
                if not (private / name).exists():
                    write_blob(private, name, data)
            elif entry["kind"] == "symlink":
                safe_link(relative, entry["target"])
            record["files"].append(item)
        saved["trees"].append(record)
    validate_snapshot(project, snapshot)
    if objects != all_objects(project, local):
        raise Refusal("source_drift")
    saved["backup_digest"] = digest(saved)
    # Completion manifest is last. Partial captures cannot masquerade as complete.
    write_private(private, "backup.json", saved)
    return saved


def read_source(path: Path) -> bytes:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read()


def backup_projection(saved: dict) -> dict:
    return {"snapshot_id": saved["snapshot_id"], "scope_digest": saved["scope_digest"],
            "backup_digest": saved["backup_digest"], "objects": len(saved["objects"]),
            "worktrees": len(saved["trees"]), "files": sum(len(t["files"]) for t in saved["trees"]),
            "uncaptured_boundaries": saved["boundaries"], "excluded_files": saved["excluded_files"]}


def restore_proof(project: Path, snapshot: dict, source: Path, destination: Path) -> dict:
    """Restore into empty private scratch and compare against independent frozen state."""
    private = private_directory(source, project)
    scratch = private_directory(destination, project)
    if private == scratch or private.is_relative_to(scratch) or scratch.is_relative_to(private):
        raise Refusal("unsafe_destination")
    if any(scratch.iterdir()):
        raise Refusal("nonempty_destination")
    local = validate_snapshot(project, snapshot)
    saved = read_private(private / "backup.json")
    try:
        unsigned = {k: v for k, v in saved.items() if k != "backup_digest"}
        if (saved["format"] != "dk.readiness.backup.v1" or digest(unsigned) != saved["backup_digest"]
                or saved["snapshot_id"] != snapshot["snapshot_id"] or saved["scope_digest"] != snapshot["scope_digest"]
                or len(saved["trees"]) != len(local["worktrees"])
                or saved["objects"] != all_objects(project, local)):
            raise Refusal("invalid_backup")
        eligible = {e["id"] for t in local["worktrees"] for e in t["entries"] if e["kind"] in {"file", "symlink", "missing"}}
        selected = saved["selection"]
        if (len(selected) != len(set(selected)) or not set(selected) <= eligible
                or saved["excluded_files"] != len(eligible - set(selected))):
            raise Refusal("invalid_backup")
        pack = checked_blob(private, saved["pack"])
        for number, (record, tree) in enumerate(zip(saved["trees"], local["worktrees"])):
            root = scratch / f"tree-{number:04d}"
            root.mkdir(mode=0o700)
            git(root, "init", "-q", "--template=", "--object-format=" + saved["object_format"])
            gitdir = root / ".git"
            if number == 0:
                git(root, "index-pack", "--strict", "--stdin", input=pack)
                restored = sorted(git(root, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").decode().splitlines())
                if restored != saved["objects"]:
                    raise Refusal("invalid_backup")
                # Full fsck checks all objects, including detached/unreachable trees.
                git(root, "fsck", "--full", "--strict", "--no-reflogs", "--no-dangling")
            else:
                for item in (scratch / "tree-0000/.git/objects/pack").iterdir():
                    os.link(item, gitdir / "objects/pack" / item.name)
            # Recreate shared and per-worktree refs separately, never source refs.
            if record["refs"] != tree["refs"]:
                raise Refusal("invalid_backup")
            for line in record["refs"]:
                ref, oid, symbolic = line.split(" ", 2)
                git(root, "update-ref", ref, oid)
                if symbolic:
                    git(root, "symbolic-ref", ref, symbolic)
            expected_head = tree["registration"].get("branch", tree["head"])
            head = ("ref: " + expected_head + "\n") if expected_head.startswith("refs/") else expected_head + "\n"
            if record["head"] != head:
                raise Refusal("invalid_backup")
            (gitdir / "HEAD").write_text(head)
            for item in record["shared_indexes"]:
                if not re.fullmatch(r"sharedindex\.[0-9a-f]{40,64}", item["name"]):
                    raise Refusal("invalid_backup")
                write_blob(gitdir, item["name"], checked_blob(private, item))
            if record["index"]:
                data = checked_blob(private, record["index"])
                algorithm = hashlib.sha1 if saved["object_format"] == "sha1" else hashlib.sha256
                length = algorithm().digest_size
                if hashlib.sha256(data).hexdigest() != tree["index_sha256"] or algorithm(data[:-length]).digest() != data[-length:]:
                    raise Refusal("invalid_backup")
                write_blob(gitdir, "index", data)
            if os.fsdecode(git(root, "ls-files", "--stage", "-z")) != tree["index"]:
                raise Refusal("invalid_backup")
            git(root, "fsck", "--full", "--strict", "--no-reflogs", "--no-dangling")
            expected = {e["id"]: e for e in tree["entries"]}
            seen = set()
            for item in record["files"]:
                entry = item["entry"]
                if entry["id"] in seen or expected.get(entry["id"]) != entry:
                    raise Refusal("invalid_backup")
                seen.add(entry["id"])
                relative = safe_relative(entry["path"])
                path = root / relative
                for parent in path.parents:
                    if parent == root:
                        break
                    if parent.is_symlink():
                        raise Refusal("invalid_backup")
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if entry["kind"] == "file":
                    data = checked_blob(private, item)
                    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                        raise Refusal("invalid_backup")
                    write_blob(path.parent, path.name, data)
                    path.chmod(entry["mode"])
                elif entry["kind"] == "symlink":
                    safe_link(entry["path"], entry["target"])
                    path.symlink_to(entry["target"])
                elif entry["kind"] != "missing":
                    raise Refusal("invalid_backup")
                if file_state(root, entry["path"]) != {k: v for k, v in entry.items() if k not in {"id", "path", "category"}}:
                    raise Refusal("invalid_backup")
            mandatory = {e["id"] for e in tree["entries"] if e["category"] == "tracked" and e["kind"] in {"file", "symlink", "missing"}}
            expected_selection = {e["id"] for e in tree["entries"]} & set(selected)
            if (seen != expected_selection or not mandatory <= seen
                    or git(root, "rev-parse", "HEAD").decode().strip() != tree["head"]):
                raise Refusal("invalid_backup")
        validate_snapshot(project, snapshot)
        proof = {**backup_projection(saved), "complete": True}
        write_private(private, "restore-proof-" + uuid.uuid4().hex + ".json", proof)
        return proof
    except (OSError, ValueError, KeyError, TypeError, Refusal):
        raise Refusal("invalid_backup") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit public-safe NDJSON")
    sub = parser.add_subparsers(dest="operation", required=True)
    inventory = sub.add_parser("inventory", help="Capture private local and optional hosted metadata")
    inventory.add_argument("--project", type=Path, required=True, help="Explicit repository checkout")
    inventory.add_argument("--private-dir", type=Path, required=True, help="Existing owned 0700 external directory")
    inventory.add_argument("--repository", help="Explicit GitHub owner/repository for hosted observations")
    inventory.add_argument("--hosted", nargs="+", choices=sorted(HOSTED), default=[], help="Hosted candidate categories")
    inventory.add_argument("--consumer-object", action="append", default=[], help="Additional supported consumer object/ref")
    check = sub.add_parser("verify", help="Compare frozen manifests and optional dispositions")
    check.add_argument("--manifest", type=Path, required=True, help="Frozen private inventory JSON")
    check.add_argument("--current", type=Path, required=True, help="Fresh private inventory JSON")
    check.add_argument("--dispositions", type=Path, help="Private exact item dispositions JSON")
    for operation in ("backup", "restore-proof"):
        action = sub.add_parser(operation, help="Capture private recovery state" if operation == "backup" else "Prove recovery in empty private scratch")
        action.add_argument("--project", type=Path, required=True, help="Explicit unchanged source checkout")
        action.add_argument("--manifest", type=Path, required=True, help="Frozen private inventory JSON")
        action.add_argument("--private-dir", type=Path, required=True, help="Owned 0700 external backup directory")
        if operation == "backup":
            action.add_argument("--selection", type=Path, help="Private JSON array of exact item IDs; all tracked files required")
        else:
            action.add_argument("--scratch-dir", type=Path, required=True, help="Empty owned 0700 external restore destination")
    args = parser.parse_args(argv)
    emit.configure(json_mode=args.json, project=None)
    try:
        if args.operation == "inventory":
            if bool(args.hosted) != bool(args.repository):
                raise Refusal("hosted_scope_required")
            private = private_directory(args.private_dir, args.project)
            local = local_inventory(args.project, tuple(args.consumer_object))
            hosted = hosted_inventory(args.project, args.repository, tuple(args.hosted)) if args.hosted else None
            if digest(identity(local)) != digest(identity(local_inventory(args.project, tuple(args.consumer_object)))):
                raise Refusal("source_drift")
            manifest = make_inventory(local, hosted)
            write_private(private, "inventory-" + manifest["snapshot_id"] + ".json", manifest)
            emit.event("inventory_captured", "Private inventory captured", **projection(manifest))
            payload = projection(manifest)
            code = 0 if manifest["complete"] else 1
        elif args.operation in {"backup", "restore-proof"}:
            snapshot = read_private(args.manifest)
            if args.operation == "backup":
                selected = read_private(args.selection) if args.selection else None
                saved = backup(args.project, snapshot, args.private_dir, selected)
                payload = {**backup_projection(saved), "complete": True, "restoration_proven": False}
            else:
                payload = restore_proof(args.project, snapshot, args.private_dir, args.scratch_dir)
            emit.event("recovery_captured" if args.operation == "backup" else "recovery_proven", "Private recovery evidence retained", **payload)
            code = 0
        else:
            records = [read_private(path) for path in (args.manifest, args.current)]
            rows = read_private(args.dispositions) if args.dispositions else None
            failures = verify(*records, dispositions=rows)
            payload = {"complete": not failures, "failures": failures}
            code = int(bool(failures))
        emit.result({"operation": args.operation, **payload}, "Readiness check complete" if not code else "Readiness check incomplete")
        return code
    except Refusal as exc:
        emit.result({"operation": args.operation, "complete": False, "reason": str(exc)}, "Readiness precondition failed")
        return 2
    except (OSError, ValueError, KeyError, TypeError):
        emit.result({"operation": args.operation, "complete": False, "reason": "invalid_or_unavailable_evidence"}, "Readiness evidence unavailable")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
