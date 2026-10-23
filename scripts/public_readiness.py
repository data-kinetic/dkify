#!/usr/bin/env python3
"""Read-only readiness observations; evidence and approved scanner stay private.

This maintainer helper establishes structural identity, never approval, legal clearance,
secret absence or permission to mutate. Hosted metadata is an inventory of candidates,
not a claim that downloadable content has been reviewed. Scanner acquisition is
limited to the approved private asset; no global installation or deletion.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import gzip
import hashlib
import io
import json
import os
import platform
import re
import stat
import sys
import tarfile
import tempfile
import time
import tomllib
import unicodedata
import urllib.request
import uuid
import zipfile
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
    return {"format": FORMAT, "snapshot_id": uuid.uuid4().hex,
            "observed_at": datetime.datetime.now(datetime.UTC).isoformat().replace("+00:00", "Z"),
            "baseline": local["baseline"],
            "scope_digest": digest(identity(scope)), "scope": scope,
            "complete": not unavailable, "unavailable": unavailable,
            "restrictions": ["structural-only", "no-authority", "no-content-clearance"]}


def matches(value: object, pattern: str) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def integer(value: object, maximum: int | None = None) -> bool:
    return type(value) is int and value >= 0 and (maximum is None or value <= maximum)


def string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_inventory(record: object) -> list[str]:
    """Validate both frozen and current evidence before trusting any identity field.

    No filesystem access or private input is included in failure reasons. Empty
    trees and ref-less detached repositories are legitimate; missing evidence is not.
    """
    def require(condition):
        if not condition:
            raise ValueError
    failures = []
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        return ["unsupported_format"]
    if (matches(record.get("scope_digest"), r"[0-9a-f]{64}")
            and isinstance(record.get("scope"), dict)):
        try:
            if digest(identity(record["scope"])) != record["scope_digest"]:
                failures.append("invalid_scope_digest")
        except (TypeError, ValueError, AttributeError, RecursionError):
            failures.append("invalid_inventory")
    try:
        scope = record["scope"]
        local, hosted = scope["local"], scope["hosted"]
        oid = r"[0-9a-f]{40}|[0-9a-f]{64}"
        require(matches(record["snapshot_id"], r"[0-9a-f]{32}"))
        require(matches(record["observed_at"], r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z"))
        datetime.datetime.fromisoformat(record["observed_at"])
        require(matches(record["baseline"], oid))
        require(matches(record["scope_digest"], r"[0-9a-f]{64}"))
        require(type(record["complete"]) is bool)
        require(string_list(record["unavailable"]))
        require(record["restrictions"] == ["structural-only", "no-authority", "no-content-clearance"])
        require(isinstance(local, dict))
        require(all(isinstance(local[k], str) and Path(local[k]).is_absolute()
                   and "\0" not in local[k] for k in ("repository", "common_dir")))
        require(local["baseline"] == record["baseline"])
        require(string_list(local["consumer_objects"]) and all(matches(x, oid) for x in local["consumer_objects"]))
        trees = local["worktrees"]
        require(isinstance(trees, list) and trees)
        ids, roots = [], []
        def refs(value):
            require(string_list(value))
            names = []
            for line in value:
                name, object_id, symbolic = line.split(" ", 2)
                for ref in (name, symbolic) if symbolic else (name,):
                    require(ref.startswith("refs/") and not ref.endswith(("/", ".", ".lock")))
                    require(not any(c in ref for c in ("..", "@{", "//", "\\")))
                    require(not re.search(r"[\x00-\x20\x7f~^:?*\[]", ref))
                require(matches(object_id, oid))
                names.append(name)
            require(len(names) == len(set(names)))
        refs(local["refs"])
        for tree in trees:
            require(isinstance(tree, dict))
            registration = tree["registration"]
            require(isinstance(registration, dict) and all(isinstance(v, str) for v in registration.values()))
            root = registration["worktree"]
            require(Path(root).is_absolute() and "\0" not in root)
            roots.append(os.path.normpath(root))
            require(matches(tree["head"], oid) and registration["HEAD"] == tree["head"])
            require(("branch" in registration) != ("detached" in registration))
            if "branch" in registration:
                refs([registration["branch"] + " " + tree["head"] + " "])
            refs(tree["refs"])
            if "branch" in registration:
                require(any(line.split(" ", 2)[:2] == [registration["branch"], tree["head"]] for line in tree["refs"]))
            require(string_list(tree["reflogs"]) and string_list(tree["reflog_objects"]))
            for line in tree["reflogs"] + tree["reflog_objects"]:
                require(matches(line.split(" ", 1)[0], oid) and "\0" not in line)
            require(tree["index_sha256"] is None or matches(tree["index_sha256"], r"[0-9a-f]{64}"))
            index = tree["index"]
            require(isinstance(index, str) and (not index or index.endswith("\0")))
            tracked, stages = set(), set()
            for line in index.split("\0"):
                if line:
                    metadata, path = line.split("\t", 1)
                    mode, object_id, stage = metadata.split(" ")
                    require(mode in {"100644", "100755", "120000", "160000"})
                    require(matches(object_id, oid) and stage in {"0", "1", "2", "3"})
                    safe_relative(path)
                    require((path, stage) not in stages)
                    stages.add((path, stage))
                    tracked.add(path)
            require(tree["index_sha256"] is not None or not index)
            entries = tree["entries"]
            require(isinstance(entries, list))
            paths, tracked_entries = [], set()
            for entry in entries:
                require(isinstance(entry, dict) and matches(entry["id"], r"[0-9a-f]{32}"))
                ids.append(entry["id"])
                path = entry["path"]
                safe_relative(path)
                paths.append(path)
                require(entry["category"] in {"tracked", "untracked", "ignored"})
                if entry["category"] == "tracked":
                    tracked_entries.add(path)
                kind = entry["kind"]
                require(kind in {"file", "symlink", "missing", "directory", "special", "boundary"})
                if kind in {"file", "symlink", "directory", "special"}:
                    require(integer(entry["mode"], 0o7777) and integer(entry["size"]))
                if kind == "file":
                    require(matches(entry["sha256"], r"[0-9a-f]{64}"))
                if kind == "symlink":
                    require(isinstance(entry["target"], str) and entry["target"] and "\0" not in entry["target"])
                if kind in {"directory", "special"}:
                    require(entry["boundary"] is True)
                if kind == "boundary":
                    require(entry["reason"] in {"symlink_parent", "external_connection"})
            require(len(paths) == len(set(paths)) and tracked == tracked_entries)
            require(tree["status"]["basis"] == "raw-index-and-files")
            require(integer(tree["status"]["entries"]) and tree["status"]["entries"] == len(entries))
        if len(ids) != len(set(ids)):
            failures.append("duplicate_item")
        require(len(roots) == len(set(roots)) and os.path.normpath(local["repository"]) in roots)
        require(any(t["head"] == local["baseline"] and os.path.normpath(t["registration"]["worktree"]) == os.path.normpath(local["repository"]) for t in trees))
        source_tree = next(t for t in trees if os.path.normpath(t["registration"]["worktree"]) == os.path.normpath(local["repository"]))
        require(source_tree["refs"] == local["refs"])
        if hosted is None:
            require(record["unavailable"] == [] and record["complete"] is True)
        else:
            require(isinstance(hosted, dict) and matches(hosted["repository"], r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"))
            requested, unavailable, records = hosted["requested"], hosted["unavailable"], hosted["records"]
            require(string_list(requested) and requested and len(requested) == len(set(requested)))
            require(set(requested) <= HOSTED.keys() and string_list(unavailable))
            require(len(unavailable) == len(set(unavailable)) and isinstance(records, dict))
            require(not set(records) & set(unavailable) and set(records) | set(unavailable) == set(requested))
            require(all(isinstance(pages, list) and pages and all(isinstance(page, (dict, list)) for page in pages) for pages in records.values()))
            require(hosted["coverage"] == "candidate-metadata-only" and hosted["content_reviewed"] is False)
            require(record["unavailable"] == unavailable and record["complete"] == (not unavailable))
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError, Refusal):
        failures.append("invalid_inventory")
    if record.get("complete") is not True or record.get("unavailable"):
        failures.append("incomplete_coverage")
    return sorted(set(failures))


def projection(manifest: dict) -> dict:
    if set(validate_inventory(manifest)) - {"incomplete_coverage"}:
        raise Refusal("invalid_inventory")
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
    failures = validate_inventory(manifest) + validate_inventory(current)
    if not isinstance(manifest, dict) or not isinstance(current, dict):
        return sorted(set(failures))
    # Comparing a well-formed digest is safe even when other evidence is absent.
    if (matches(manifest.get("scope_digest"), r"[0-9a-f]{64}")
            and matches(current.get("scope_digest"), r"[0-9a-f]{64}")
            and manifest["scope_digest"] != current["scope_digest"]):
        failures.append("source_drift")
    if failures:
        return sorted(set(failures))
    items = [entry for tree in manifest["scope"]["local"]["worktrees"] for entry in tree["entries"]]
    ids = [entry["id"] for entry in items]
    if dispositions is not None:
        if (not isinstance(dispositions, list) or any(not isinstance(row, dict)
                or not isinstance(row.get("item_id"), str) for row in dispositions)):
            return ["invalid_disposition"]
        selected = [row.get("item_id") for row in dispositions]
        if len(selected) != len(set(selected)):
            failures.append("duplicate_disposition")
        if set(selected) != set(ids):
            failures.append("disposition_coverage")
        if any(not isinstance(row.get("action"), str) or row["action"] not in
               {"retain", "move", "private-archive", "remove"} for row in dispositions):
            failures.append("invalid_disposition")
    if purpose is not None:
        if not isinstance(approval, dict) or approval.get("scope_digest") != manifest["scope_digest"] or approval.get("purpose") != purpose:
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
    if (not isinstance(name, str) or not integer(record["size"])
            or not matches(record["sha256"], r"[0-9a-f]{64}")
            or Path(name).name != name or name in {"", ".", ".."}):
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
        if validate_inventory(snapshot):
            raise Refusal("invalid_snapshot")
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
    if not isinstance(relative, str) or "\0" in relative:
        raise Refusal("unsafe_source_path")
    path = Path(relative)
    if (path.is_absolute() or not path.parts or str(path) != relative
            or any(p == ".." or p.lower().rstrip(" .") == ".git" for p in path.parts)):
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


def validate_links(entries: list[dict]) -> None:
    """Resolve the complete selected namespace in memory, never external targets.

    Resolve links before processing the following '..': lexical normalization alone
    loses the semantics of a link pointing at an ancestor. Explicit leaf/ancestor
    collisions cannot be materialized safely, regardless of restoration order.
    """
    namespace = {tuple(safe_relative(e["path"]).parts): e for e in entries}
    if len(namespace) != len(entries):
        raise Refusal("unsafe_source_link")
    for parts in namespace:
        if any(parts[:n] in namespace for n in range(1, len(parts))):
            raise Refusal("unsafe_source_link")
    remaining = 10000
    def resolve(parts, active):
        nonlocal remaining
        resolved = []
        for part in parts:
            remaining -= 1
            if remaining < 0:
                raise Refusal("unsafe_source_link")
            if part in {"", "."}:
                continue
            if part == "..":
                if not resolved:
                    raise Refusal("unsafe_source_link")
                resolved.pop()
                continue
            if part.lower().rstrip(" .") == ".git":
                raise Refusal("unsafe_source_link")
            resolved.append(part)
            key = tuple(resolved)
            entry = namespace.get(key)
            if entry and entry["kind"] == "symlink":
                target = entry["target"]
                if (key in active or len(active) >= 128 or not isinstance(target, str)
                        or not target or "\0" in target or Path(target).is_absolute()):
                    raise Refusal("unsafe_source_link")
                resolved = resolve([*resolved[:-1], *target.split("/")], active | {key})
        return resolved
    for key, entry in namespace.items():
        if entry["kind"] == "symlink":
            resolve(list(key), set())


def selected_ids(selection: object) -> set[str]:
    if not isinstance(selection, list) or any(not matches(x, r"[0-9a-f]{32}") for x in selection):
        raise Refusal("invalid_selection")
    result = set(selection)
    if len(result) != len(selection):
        raise Refusal("invalid_selection")
    return result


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
    selected = selected_ids(selection) if selection is not None else None
    entries = [e for t in local["worktrees"] for e in t["entries"]]
    eligible = {e["id"] for e in entries if e["kind"] in {"file", "symlink", "missing"}}
    mandatory = {e["id"] for e in entries if e["category"] == "tracked" and e["kind"] in {"file", "symlink", "missing"}}
    if selected is not None and (not selected <= eligible or not mandatory <= selected):
        raise Refusal("invalid_selection")
    selected = eligible if selected is None else selected
    for tree in local["worktrees"]:
        validate_links([e for e in tree["entries"] if e["id"] in selected])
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
    # Project only validated identifiers and actual integer counts, never free text.
    if (not isinstance(saved, dict) or not matches(saved.get("snapshot_id"), r"[0-9a-f]{32}")
            or any(not matches(saved.get(k), r"[0-9a-f]{64}") for k in ("scope_digest", "backup_digest"))
            or any(not integer(saved.get(k)) for k in ("boundaries", "excluded_files"))
            or not isinstance(saved.get("objects"), list) or not isinstance(saved.get("trees"), list)
            or any(not isinstance(t, dict) or not isinstance(t.get("files"), list) for t in saved["trees"])):
        raise Refusal("invalid_backup")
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
        if not isinstance(saved, dict):
            raise Refusal("invalid_backup")
        unsigned = {k: v for k, v in saved.items() if k != "backup_digest"}
        if (saved["format"] != "dk.readiness.backup.v1" or digest(unsigned) != saved["backup_digest"]
                or saved["snapshot_id"] != snapshot["snapshot_id"] or saved["scope_digest"] != snapshot["scope_digest"]
                or len(saved["trees"]) != len(local["worktrees"])
                or saved["objects"] != all_objects(project, local)):
            raise Refusal("invalid_backup")
        entries = [e for t in local["worktrees"] for e in t["entries"]]
        eligible = {e["id"] for e in entries if e["kind"] in {"file", "symlink", "missing"}}
        mandatory = {e["id"] for e in entries if e["category"] == "tracked" and e["id"] in eligible}
        selected = selected_ids(saved["selection"])
        if (not selected <= eligible or not mandatory <= selected
                or not integer(saved["boundaries"]) or saved["boundaries"] != len(entries) - len(eligible)
                or not integer(saved["excluded_files"]) or saved["excluded_files"] != len(eligible - selected)
                or saved["object_format"] != git(project, "rev-parse", "--show-object-format").decode().strip()):
            raise Refusal("invalid_backup")
        backup_projection(saved)
        for tree in local["worktrees"]:
            validate_links([e for e in tree["entries"] if e["id"] in selected])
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
            index = record["index"]
            if ((tree["index_sha256"] is None and index is not None)
                    or (tree["index_sha256"] is not None and not isinstance(index, dict))):
                raise Refusal("invalid_backup")
            if index is not None:
                data = checked_blob(private, index)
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



# Upstream v8.30.1 corpus with every allowlist removed; matching fields retained.
# Configuration bytes and the full rule-ID closure are pinned independently.
# Pattern coverage never substitutes for manual content/rights review.
SCANNER_VERSION = "8.30.1"
SCANNER_ASSET_SHA = "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5"
SCANNER_URL = "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_darwin_arm64.tar.gz"
SCANNER_CONFIG_SHA = "85accba77738bb48f5849b030add990bbff2758c74dd647e9a04a14ff14e563d"
SCANNER_CORPUS_SHA = "4c8c6a90ea46cfbb1732c3883968f389c3857ea569ec230f1adfe94a3c404865"
SCANNER_SOURCE_SHA = "e163e53b9e7e8a8511e77271e2b323ed057759542a6d988258afe3a1fa329caf"
SCANNER_SOURCE_COMMIT = "83d9cd684c87d95d656c1458ef04895a7f1cbd8e"
SCANNER_LICENSE_SHA = "e3884b252b3bfc045e55be43a34d1e80da070bc6f804ac95bf4660e97d62ebc6"
SCANNER_RULES = ('1password-secret-key', '1password-service-account-token', 'adafruit-api-key', 'adobe-client-id', 'adobe-client-secret', 'age-secret-key', 'airtable-api-key', 'airtable-personnal-access-token', 'algolia-api-key', 'alibaba-access-key-id', 'alibaba-secret-key', 'anthropic-admin-api-key', 'anthropic-api-key', 'artifactory-api-key', 'artifactory-reference-token', 'asana-client-id', 'asana-client-secret', 'atlassian-api-token', 'authress-service-client-access-key', 'aws-access-token', 'aws-amazon-bedrock-api-key-long-lived', 'aws-amazon-bedrock-api-key-short-lived', 'azure-ad-client-secret', 'beamer-api-token', 'bitbucket-client-id', 'bitbucket-client-secret', 'bittrex-access-key', 'bittrex-secret-key', 'cisco-meraki-api-key', 'clickhouse-cloud-api-secret-key', 'clojars-api-token', 'cloudflare-api-key', 'cloudflare-global-api-key', 'cloudflare-origin-ca-key', 'codecov-access-token', 'cohere-api-token', 'coinbase-access-token', 'confluent-access-token', 'confluent-secret-key', 'contentful-delivery-api-token', 'curl-auth-header', 'curl-auth-user', 'databricks-api-token', 'datadog-access-token', 'defined-networking-api-token', 'digitalocean-access-token', 'digitalocean-pat', 'digitalocean-refresh-token', 'discord-api-token', 'discord-client-id', 'discord-client-secret', 'doppler-api-token', 'droneci-access-token', 'dropbox-api-token', 'dropbox-long-lived-api-token', 'dropbox-short-lived-api-token', 'duffel-api-token', 'dynatrace-api-token', 'easypost-api-token', 'easypost-test-api-token', 'etsy-access-token', 'facebook-access-token', 'facebook-page-access-token', 'facebook-secret', 'fastly-api-token', 'finicity-api-token', 'finicity-client-secret', 'finnhub-access-token', 'flickr-access-token', 'flutterwave-encryption-key', 'flutterwave-public-key', 'flutterwave-secret-key', 'flyio-access-token', 'frameio-api-token', 'freemius-secret-key', 'freshbooks-access-token', 'gcp-api-key', 'generic-api-key', 'github-app-token', 'github-fine-grained-pat', 'github-oauth', 'github-pat', 'github-refresh-token', 'gitlab-cicd-job-token', 'gitlab-deploy-token', 'gitlab-feature-flag-client-token', 'gitlab-feed-token', 'gitlab-incoming-mail-token', 'gitlab-kubernetes-agent-token', 'gitlab-oauth-app-secret', 'gitlab-pat', 'gitlab-pat-routable', 'gitlab-ptt', 'gitlab-rrt', 'gitlab-runner-authentication-token', 'gitlab-runner-authentication-token-routable', 'gitlab-scim-token', 'gitlab-session-cookie', 'gitter-access-token', 'gocardless-api-token', 'grafana-api-key', 'grafana-cloud-api-token', 'grafana-service-account-token', 'harness-api-key', 'hashicorp-tf-api-token', 'hashicorp-tf-password', 'heroku-api-key', 'heroku-api-key-v2', 'hubspot-api-key', 'huggingface-access-token', 'huggingface-organization-api-token', 'infracost-api-token', 'intercom-api-key', 'intra42-client-secret', 'jfrog-api-key', 'jfrog-identity-token', 'jwt', 'jwt-base64', 'kraken-access-token', 'kubernetes-secret-yaml', 'kucoin-access-token', 'kucoin-secret-key', 'launchdarkly-access-token', 'linear-api-key', 'linear-client-secret', 'linkedin-client-id', 'linkedin-client-secret', 'lob-api-key', 'lob-pub-api-key', 'looker-client-id', 'looker-client-secret', 'mailchimp-api-key', 'mailgun-private-api-token', 'mailgun-pub-key', 'mailgun-signing-key', 'mapbox-api-token', 'mattermost-access-token', 'maxmind-license-key', 'messagebird-api-token', 'messagebird-client-id', 'microsoft-teams-webhook', 'netlify-access-token', 'new-relic-browser-api-token', 'new-relic-insert-key', 'new-relic-user-api-id', 'new-relic-user-api-key', 'notion-api-token', 'npm-access-token', 'nuget-config-password', 'nytimes-access-token', 'octopus-deploy-api-key', 'okta-access-token', 'openai-api-key', 'openshift-user-token', 'perplexity-api-key', 'pkcs12-file', 'plaid-api-token', 'plaid-client-id', 'plaid-secret-key', 'planetscale-api-token', 'planetscale-oauth-token', 'planetscale-password', 'postman-api-token', 'prefect-api-token', 'private-key', 'privateai-api-token', 'pulumi-api-token', 'pypi-upload-token', 'rapidapi-access-token', 'readme-api-token', 'rubygems-api-token', 'scalingo-api-token', 'sendbird-access-id', 'sendbird-access-token', 'sendgrid-api-token', 'sendinblue-api-token', 'sentry-access-token', 'sentry-org-token', 'sentry-user-token', 'settlemint-application-access-token', 'settlemint-personal-access-token', 'settlemint-service-access-token', 'shippo-api-token', 'shopify-access-token', 'shopify-custom-access-token', 'shopify-private-app-access-token', 'shopify-shared-secret', 'sidekiq-secret', 'sidekiq-sensitive-url', 'slack-app-token', 'slack-bot-token', 'slack-config-access-token', 'slack-config-refresh-token', 'slack-legacy-bot-token', 'slack-legacy-token', 'slack-legacy-workspace-token', 'slack-user-token', 'slack-webhook-url', 'snyk-api-token', 'sonar-api-token', 'sourcegraph-access-token', 'square-access-token', 'squarespace-access-token', 'stripe-access-token', 'sumologic-access-id', 'sumologic-access-token', 'telegram-bot-api-token', 'travisci-access-token', 'twilio-api-key', 'twitch-api-token', 'twitter-access-secret', 'twitter-access-token', 'twitter-api-key', 'twitter-api-secret', 'twitter-bearer-token', 'typeform-api-token', 'vault-batch-token', 'vault-service-token', 'yandex-access-token', 'yandex-api-key', 'yandex-aws-access-token', 'zendesk-secret-key')
SCANNER_LIMITS = {"compressed_bytes": 32 * 1024 * 1024, "tar_bytes": 96 * 1024 * 1024,
                  "member_bytes": 64 * 1024 * 1024, "expanded_bytes": 96 * 1024 * 1024,
                  "members": 4096, "path_depth": 16, "archive_depth": 3,
                  "input_bytes": 8 * 1024 * 1024, "input_total_bytes": 64 * 1024 * 1024,
                  "report_bytes": 8 * 1024 * 1024, "report_findings": 10000,
                  "decode_depth": 5, "timeout_seconds": 120}
SCANNER_BLOCKERS = frozenset({"execution_failed", "timed_out", "report_missing", "report_invalid",
                            "report_oversize", "unknown_rule", "exit_report_mismatch", "input_missing",
                            "input_unreadable", "input_oversize", "input_binary", "input_drift",
                            "archive_invalid", "archive_limit", "archive_unsupported", "coverage_missing",
                            "git_unsafe", "objects_missing", "refs_missing", "object_path_context", "findings_present"})
SCANNER_FORMAT = "dk.readiness.scanner.v1"


def bounded_read(path: Path, maximum: int) -> bytes:
    """Read only regular owned private files, bounded before allocating/parser use."""
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or info.st_size > maximum):
        raise Refusal("bounded_input_refused")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        data = stream.read(maximum + 1)
    after = path.lstat()
    if (len(data) > maximum or any(getattr(info, k) != getattr(after, k)
            for k in ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns"))):
        raise Refusal("bounded_input_refused")
    return data


def private_child(parent: Path, prefix: str) -> Path:
    child = parent / (prefix + uuid.uuid4().hex)
    child.mkdir(mode=0o700)
    child.chmod(0o700)
    return child


def archive_name(name: str) -> str:
    """Portable namespace, rejecting aliases before any extraction."""
    if (not isinstance(name, str) or not name or len(name) > 1024 or "\\" in name
            or ":" in name or "\x00" in name or name.startswith("/")
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise Refusal("archive_invalid")
    name = name.removesuffix("/")
    parts = name.split("/")
    if (len(parts) > SCANNER_LIMITS["path_depth"] or any(p in {"", ".", ".."}
            or p != p.rstrip(" .") or p.casefold() == ".git" for p in parts)
            or unicodedata.normalize("NFC", name) != name):
        raise Refusal("archive_invalid")
    return name


def archive_payloads(data: bytes, kind: str) -> list[tuple[str, bytes]]:
    """Fully preflight a bounded archive; never call extract/extractall.

    Gzip is expanded with a hard limit BEFORE tarfile sees any header, including
    PAX/GNU metadata. ZIP uses declared AND observed bounds. Sparse/link/special
    members and ambiguous namespaces fail closed.
    """
    if len(data) > SCANNER_LIMITS["compressed_bytes"]:
        raise Refusal("archive_limit")
    payloads, namespace, total = [], {}, 0

    def reserve(name, size, directory):
        nonlocal total
        name = archive_name(name)
        key = unicodedata.normalize("NFC", name).casefold()
        if (key in namespace or len(namespace) >= SCANNER_LIMITS["members"]
                or not integer(size, SCANNER_LIMITS["member_bytes"])):
            raise Refusal("archive_invalid")
        parts = key.split("/")
        if any(namespace.get("/".join(parts[:n])) is False for n in range(1, len(parts))):
            raise Refusal("archive_invalid")
        if not directory and any(k.startswith(key + "/") for k in namespace):
            raise Refusal("archive_invalid")
        namespace[key] = directory
        total += size
        if total > SCANNER_LIMITS["expanded_bytes"]:
            raise Refusal("archive_limit")
        return name

    try:
        if kind in {"tar", "tar.gz"}:
            if kind == "tar.gz":
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                    unpacked = stream.read(SCANNER_LIMITS["tar_bytes"] + 1)
            else:
                unpacked = data
            if len(unpacked) > SCANNER_LIMITS["tar_bytes"]:
                raise Refusal("archive_limit")
            with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as archive:
                for member in archive:
                    if (not (member.isreg() or member.isdir()) or member.sparse is not None
                            or any(k.startswith("GNU.sparse") for k in member.pax_headers)):
                        raise Refusal("archive_invalid")
                    name = reserve(member.name, member.size, member.isdir())
                    if member.isdir():
                        if member.size:
                            raise Refusal("archive_invalid")
                        continue
                    with archive.extractfile(member) as stream:
                        content = stream.read(SCANNER_LIMITS["member_bytes"] + 1)
                    if len(content) != member.size:
                        raise Refusal("archive_invalid")
                    payloads.append((name, content))
        elif kind == "zip":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for member in archive.infolist():
                    mode = member.external_attr >> 16
                    if (member.flag_bits & 1 or stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR}
                            or member.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}):
                        raise Refusal("archive_invalid")
                    name = reserve(member.filename, member.file_size, member.is_dir())
                    if member.is_dir():
                        if member.file_size:
                            raise Refusal("archive_invalid")
                        continue
                    with archive.open(member) as stream:
                        content = stream.read(SCANNER_LIMITS["member_bytes"] + 1)
                    if len(content) != member.file_size:
                        raise Refusal("archive_invalid")
                    payloads.append((name, content))
        else:
            raise Refusal("archive_unsupported")
    except (OSError, ValueError, EOFError, tarfile.TarError, zipfile.BadZipFile, RuntimeError):
        raise Refusal("archive_invalid") from None
    return payloads


def scanner_environment(home: Path) -> dict:
    # Gitleaks spawns Git itself: the sanitized environment must reach that child.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITLEAKS_"))}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_CONFIG_COUNT="4", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_CONFIG_KEY_1="core.fsmonitor", GIT_CONFIG_VALUE_1="false",
               GIT_CONFIG_KEY_2="protocol.allow", GIT_CONFIG_VALUE_2="never",
               GIT_CONFIG_KEY_3="diff.external", GIT_CONFIG_VALUE_3="",
               GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    return env


# Exec in the same proc.run-owned process group. Limits affect only this child,
# never the agent/test process or its inherited umask. Both supported hosts are POSIX.
_SCANNER_EXEC = ("import os,resource,sys; "
                 "resource.setrlimit(resource.RLIMIT_FSIZE,(int(sys.argv[1]),int(sys.argv[1]))); "
                 "os.execv(sys.argv[2],sys.argv[2:])")


def scanner_process(argv: list[str], journal: Path, *, timeout: float = 120) -> tuple[int, bool]:
    """Retain actual invocation/results privately; no raw data in return/exception."""
    started = time.monotonic()
    write_private(journal, "invocation.json", {"argv": argv, "timeout": timeout,
                  "started_at": datetime.datetime.now(datetime.UTC).isoformat()})
    streams = []
    try:
        for name in ("stdout", "stderr"):
            fd = os.open(journal / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.fchmod(fd, 0o600)
            streams.append(os.fdopen(fd, "wb"))
        rc, _out, _err, timed = proc.run(
            [sys.executable, "-I", "-B", "-c", _SCANNER_EXEC,
             str(SCANNER_LIMITS["report_bytes"]), *argv], cwd=journal,
            env=scanner_environment(journal), timeout=timeout, stdout=streams[0], stderr=streams[1])
    except OSError:
        rc, timed = 1, False
    finally:
        for stream in streams:
            stream.close()
    # A scanner-created report inherits the ordinary child mask, but the parent
    # is private and we tighten its mode before reading or retaining it.
    report = journal / "report.json"
    if report.exists() and not report.is_symlink() and report.is_file():
        report.chmod(0o600)
    write_private(journal, "execution.json", {"exit_code": rc, "timed_out": timed,
                  "finished_at": datetime.datetime.now(datetime.UTC).isoformat(),
                  "duration_seconds": time.monotonic() - started})
    return rc, timed


def scanner_config(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 32768:
        raise Refusal("scanner_config_mismatch")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        data = stream.read(32769)
    if hashlib.sha256(data).hexdigest() != SCANNER_CONFIG_SHA:
        raise Refusal("scanner_config_mismatch")
    if tomllib.loads(data.decode()).get("extend") != {"path": "upstream-unsuppressed.toml"}:
        raise Refusal("scanner_config_mismatch")
    return data


def scanner_corpus(original: bytes) -> bytes:
    """Remove suppression sections from the immutable upstream corpus only."""
    if hashlib.sha256(original).hexdigest() != SCANNER_SOURCE_SHA:
        raise Refusal("scanner_corpus_mismatch")
    lines, suppressed = [], False
    for line in original.decode().splitlines(keepends=True):
        if re.match(r"^\s*\[", line):
            header = line.strip().strip("[]").split(".")
            suppressed = any(part in {"allowlist", "allowlists"} for part in header)
        if not suppressed:
            lines.append(line)
    corpus = "".join(lines).encode()
    before, after = tomllib.loads(original.decode()), tomllib.loads(corpus.decode())
    if (hashlib.sha256(corpus).hexdigest() != SCANNER_CORPUS_SHA
            or tuple(sorted(r["id"] for r in after["rules"])) != SCANNER_RULES
            or len(before["rules"]) != len(after["rules"])
            or any({k: v for k, v in left.items() if k not in {"allowlist", "allowlists"}} != right
                   for left, right in zip(before["rules"], after["rules"]))
            or "allowlist" in after or "allowlists" in after):
        raise Refusal("scanner_corpus_mismatch")
    return corpus


def acquire_scanner_corpus(target: Path) -> None:
    for remote, local, expected in (("config/gitleaks.toml", "upstream-config.toml", SCANNER_SOURCE_SHA),
                                    ("LICENSE", "upstream-license.txt", SCANNER_LICENSE_SHA)):
        try:
            url = "https://raw.githubusercontent.com/gitleaks/gitleaks/" + SCANNER_SOURCE_COMMIT + "/" + remote
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read(2 * 1024 * 1024 + 1)
        except (OSError, ValueError):
            raise Refusal("scanner_corpus_unavailable") from None
        if hashlib.sha256(data).hexdigest() != expected:
            raise Refusal("scanner_corpus_mismatch")
        write_blob(target, local, data)
    write_blob(target, "upstream-unsuppressed.toml", scanner_corpus(bounded_read(target / "upstream-config.toml", 2 * 1024 * 1024)))


def acquire_scanner(project: Path, destination: Path) -> dict:
    """Acquire exactly the owner-approved host asset; no global installation."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise Refusal("unapproved_scanner_host")
    private = private_directory(destination, project)
    target = private_child(private, "scanner-")
    try:
        with urllib.request.urlopen(SCANNER_URL, timeout=30) as response:
            data = response.read(SCANNER_LIMITS["compressed_bytes"] + 1)
    except (OSError, ValueError):
        raise Refusal("scanner_acquisition_failed") from None
    identity = install_scanner_archive(data, target)
    acquire_scanner_corpus(target)
    return identity


def install_scanner_archive(data: bytes, target: Path) -> dict:
    """Digest verification precedes even archive header interpretation."""
    if (len(data) > SCANNER_LIMITS["compressed_bytes"]
            or hashlib.sha256(data).hexdigest() != SCANNER_ASSET_SHA):
        raise Refusal("scanner_archive_mismatch")
    write_blob(target, "approved-asset.tar.gz", data)
    payloads = archive_payloads(data, "tar.gz")
    names = [name for name, _ in payloads]
    if names.count("gitleaks") != 1 or set(names) - {"gitleaks", "LICENSE", "README.md"}:
        raise Refusal("scanner_archive_invalid")
    for name, body in payloads:
        write_blob(target, name, body)
    binary = target / "gitleaks"
    binary.chmod(0o700)
    version_journal = private_child(target, "version-")
    rc, timed = scanner_process([str(binary), "version"], version_journal)
    version = bounded_read(version_journal / "stdout", 1024).strip()
    if rc or timed or version != SCANNER_VERSION.encode():
        raise Refusal("scanner_version_mismatch")
    identity = {"format": "dk.readiness.scanner-tool.v1", "version": SCANNER_VERSION,
                "asset_sha256": SCANNER_ASSET_SHA,
                "binary_sha256": hashlib.sha256(bounded_read(binary, SCANNER_LIMITS["member_bytes"])).hexdigest(),
                "binary_mode": 0o700}
    write_private(target, "tool.json", identity)
    return identity


def validate_scanner(tool: Path) -> dict:
    record = read_private(tool / "tool.json")
    binary = bounded_read(tool / "gitleaks", SCANNER_LIMITS["member_bytes"])
    # Recheck the pinned archive as the trust root, not a self-asserted receipt.
    asset = bounded_read(tool / "approved-asset.tar.gz", SCANNER_LIMITS["compressed_bytes"])
    if hashlib.sha256(asset).hexdigest() != SCANNER_ASSET_SHA:
        raise Refusal("scanner_identity_mismatch")
    originals = dict(archive_payloads(asset, "tar.gz"))
    if (not isinstance(record, dict) or record.get("version") != SCANNER_VERSION
            or record.get("asset_sha256") != SCANNER_ASSET_SHA or originals.get("gitleaks") != binary
            or record.get("binary_sha256") != hashlib.sha256(binary).hexdigest()
            or stat.S_IMODE((tool / "gitleaks").stat().st_mode) != 0o700):
        raise Refusal("scanner_identity_mismatch")
    original = bounded_read(tool / "upstream-config.toml", 2 * 1024 * 1024)
    if (scanner_corpus(original) != bounded_read(tool / "upstream-unsuppressed.toml", 2 * 1024 * 1024)
            or hashlib.sha256(bounded_read(tool / "upstream-license.txt", 32768)).hexdigest() != SCANNER_LICENSE_SHA):
        raise Refusal("scanner_corpus_mismatch")
    return record


def scanner_report(path: Path, rc: int, timed: bool) -> tuple[list[dict], list[str], bool]:
    blockers = ["timed_out"] if timed else []
    if rc not in {0, 7}:
        blockers.append("execution_failed")
    try:
        if path.lstat().st_size > SCANNER_LIMITS["report_bytes"]:
            return [], sorted(set(blockers + ["report_oversize"])), False
        raw = bounded_read(path, SCANNER_LIMITS["report_bytes"])
        report = json.loads(raw)
    except FileNotFoundError:
        return [], sorted(set(blockers + ["report_missing"])), False
    except (OSError, ValueError, Refusal, RecursionError):
        return [], sorted(set(blockers + ["report_invalid"])), False
    if not isinstance(report, list) or len(report) > SCANNER_LIMITS["report_findings"]:
        return [], sorted(set(blockers + ["report_invalid"])), False
    normalized = []
    for finding in report:
        if not isinstance(finding, dict):
            return [], sorted(set(blockers + ["report_invalid"])), False
        rule = finding.get("RuleID")
        if not isinstance(rule, str) or rule not in SCANNER_RULES:
            return [], sorted(set(blockers + ["unknown_rule"])), False
        # Required fields establish the actual Gitleaks JSON shape. Values remain
        # private; arbitrary additional fields/keys are never projected.
        if (any(not isinstance(finding.get(k), str) for k in ("File", "Secret", "Match"))
                or not integer(finding.get("StartLine")) or not integer(finding.get("EndLine"))
                or finding["EndLine"] < finding["StartLine"]):
            return [], sorted(set(blockers + ["report_invalid"])), False
        normalized.append({"finding_id": uuid.uuid4().hex, "rule_id": rule})
    if (rc == 0 and normalized) or (rc == 7 and not normalized):
        blockers.append("exit_report_mismatch")
    return normalized, sorted(set(blockers)), True


def archive_kind(data: bytes) -> str | None:
    if data.startswith(b"PK\x03\x04") or data.startswith(b"PK\x05\x06"):
        return "zip"
    if data.startswith(b"\x1f\x8b"):
        return "tar.gz"
    if len(data) > 262 and data[257:262] == b"ustar":
        return "tar"
    return None


def materialize_scanner_inputs(entries: list[dict], destination: Path) -> tuple[list[dict], list[str]]:
    """Scan every explicit input in isolated namespaces, including ignore/config files.

    Sources must already be private regular files. Archive expansion is shared
    across every nested input; explicit policy prevents ignore suppression while
    validated basenames preserve upstream filename-aware rules.
    Originals and the mapping remain private and unchanged.
    """
    mapping, blockers, expanded = [], [], 0
    if not isinstance(entries, list) or not entries or len(entries) > SCANNER_LIMITS["members"]:
        raise Refusal("invalid_scanner_inputs")
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict) or not {"input_id", "path", "sha256", "surface"} <= set(entry)
                or set(entry) - {"input_id", "path", "sha256", "surface", "logical_name"}
                or not matches(entry["input_id"], r"[0-9a-f]{32}") or entry["input_id"] in seen
                or not matches(entry["sha256"], r"[0-9a-f]{64}") or not isinstance(entry["path"], str)
                or entry["surface"] not in {"history", "hosted", "object"}):
            raise Refusal("invalid_scanner_inputs")
        seen.add(entry["input_id"])

    def add(data, entry, depth, member):
        nonlocal expanded
        expanded += len(data)
        if expanded > SCANNER_LIMITS["input_total_bytes"] or len(mapping) >= SCANNER_LIMITS["members"]:
            raise Refusal("archive_limit")
        kind = archive_kind(data)
        if kind:
            if depth >= SCANNER_LIMITS["archive_depth"]:
                raise Refusal("archive_limit")
            for name, content in archive_payloads(data, kind):
                add(content, entry, depth + 1, member + [name])
            return
        if len(data) > SCANNER_LIMITS["input_bytes"]:
            raise Refusal("input_oversize")
        # Gitleaks silently skips binary/unsupported encodings. Make that gap explicit.
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise Refusal("input_binary") from None
        if b"\0" in data:
            raise Refusal("input_binary")
        # Keep the original basename for the five upstream filename-aware rules.
        # An opaque parent isolates each namespace: an original .gitleaksignore
        # can never occupy the scan root, and the explicit empty-ignore FILE wins.
        name = archive_name(Path(member[-1] if member else entry.get("logical_name", entry["path"])).name)
        parent = private_child(destination, "")
        saved = write_blob(parent, name, data)
        saved["artifact"] = parent.name + "/" + name
        mapping.append({"input_id": entry["input_id"], "surface": entry["surface"],
                        "original_path": entry["path"], "members": member, **saved})

    for entry in entries:
        try:
            path = Path(entry["path"])
            # Restrictive ancestry, no links/external traversal, no repository input.
            for part in [path, *path.parents]:
                if part.is_symlink():
                    raise Refusal("input_unreadable")
                info = part.stat()
                if (info.st_uid not in {0, os.getuid()}
                        or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
                    raise Refusal("input_unreadable")
            if any((p / ".git").exists() for p in path.parents):
                raise Refusal("input_unreadable")
            if path.parent.stat().st_mode & 0o077:
                raise Refusal("input_unreadable")
            if path.lstat().st_size > SCANNER_LIMITS["input_bytes"]:
                raise Refusal("input_oversize")
            data = bounded_read(path, SCANNER_LIMITS["input_bytes"])
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise Refusal("input_drift")
            add(data, entry, 0, [])
        except FileNotFoundError:
            blockers.append("input_missing")
        except (OSError, Refusal) as exc:
            code = str(exc) if isinstance(exc, Refusal) and str(exc) in SCANNER_BLOCKERS else "input_unreadable"
            blockers.append(code)
    return mapping, sorted(set(blockers))


def scanner_git_identity(source: Path) -> dict:
    """Accept only self-contained bare mirrors with inert, known configuration."""
    try:
        for root, directories, files in os.walk(source, followlinks=False):
            if len(directories) + len(files) > SCANNER_LIMITS["members"] * 8:
                raise Refusal("git_unsafe")
            if any((Path(root) / name).is_symlink() for name in directories + files):
                raise Refusal("git_unsafe")
        if any((source / name).exists() for name in
               ("shallow", "objects/info/alternates", "objects/info/http-alternates", ".gitleaksignore")):
            raise Refusal("git_unsafe")
        if any((source / "objects/pack").glob("*.promisor")):
            raise Refusal("git_unsafe")
        allowed = {"core.repositoryformatversion=0", "core.repositoryformatversion=1", "core.filemode=true",
                   "core.filemode=false", "core.bare=true", "core.ignorecase=true", "core.precomposeunicode=true",
                   "extensions.objectformat=sha256"}
        # Inspect without expanding include directives before running any command
        # that consumes repository-local configuration.
        settings = git(source, "config", "--no-includes", "--file", str(source / "config"), "--list").decode().splitlines()
        if not set(settings) <= allowed:
            raise Refusal("git_unsafe")
        if git(source, "rev-parse", "--is-bare-repository").strip() != b"true":
            raise Refusal("git_unsafe")
        if git(source, "rev-parse", "--absolute-git-dir").strip() != os.fsencode(source.resolve()):
            raise Refusal("git_unsafe")
        refs = git(source, "for-each-ref", "--format=%(refname) %(objectname)").decode().splitlines()
        if not refs or any(line.startswith("refs/replace/") for line in refs):
            raise Refusal("refs_missing")
        objects = git(source, "cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype) %(objectsize)").decode().splitlines()
        if not objects or len(objects) > SCANNER_LIMITS["members"]:
            raise Refusal("objects_missing")
        git(source, "fsck", "--full", "--strict", "--no-reflogs", "--no-dangling")
        return {"refs": refs, "objects": objects}
    except (OSError, ValueError, Refusal) as exc:
        if isinstance(exc, Refusal) and str(exc) in {"git_unsafe", "objects_missing", "refs_missing"}:
            raise
        raise Refusal("git_unsafe") from None


def scanner_git_entries(source: Path, expected: dict, destination: Path) -> list[dict]:
    actual = scanner_git_identity(source)
    if actual != expected:
        raise Refusal("input_drift")
    entries, object_mapping, total, names = [], [], 0, {}
    # Every stored tree supplies blob basenames, including unreachable trees.
    # Do not assume one rev-list display name covers every historical alias.
    name_count = 0
    for line in actual["objects"]:
        oid, kind, _size = line.split(" ")
        if kind == "tree":
            for row in git(source, "ls-tree", "-z", oid).split(b"\0"):
                if row:
                    header, name = row.split(b"\t", 1)
                    _mode, member_kind, member_oid = header.decode().split(" ")
                    if member_kind == "blob":
                        names.setdefault(member_oid, set()).add(os.fsdecode(name))
                        name_count += 1
                        if name_count > SCANNER_LIMITS["members"]:
                            raise Refusal("input_oversize")
    for line in actual["objects"]:
        oid, kind, size_text = line.split(" ")
        if not matches(oid, r"[0-9a-f]{40}|[0-9a-f]{64}") or kind not in {"blob", "tree", "commit", "tag"}:
            raise Refusal("objects_missing")
        size = int(size_text)
        total += size
        if size > SCANNER_LIMITS["input_bytes"] or total > SCANNER_LIMITS["input_total_bytes"]:
            raise Refusal("input_oversize")
        # Tree names are scanned in Git's printable representation, never checked out.
        data = git(source, "cat-file", "-p", oid)
        name = uuid.uuid4().hex
        saved = write_blob(destination, name, data)
        for logical_name in sorted(names.get(oid, {name})):
            entries.append({"input_id": uuid.uuid4().hex, "path": str(destination / name),
                            "sha256": saved["sha256"], "surface": "object", "logical_name": logical_name})
            object_mapping.append({"input_id": entries[-1]["input_id"], "oid": oid, "type": kind,
                                   "path_context_known": kind != "blob" or oid in names, **saved})
    write_private(destination, "object-mapping.json", object_mapping)
    return entries


def run_scanner(project: Path, tool: Path, config_path: Path, destination: Path,
                entries: list[dict], *, expected_inputs: int, unavailable_inputs: int = 0,
                bare: Path | None = None, expected_git: dict | None = None) -> dict:
    """Invoke only the verified tool, on explicit private inputs; return safe metadata."""
    private_directory(tool, project)
    private = private_directory(destination, project)
    tool_identity = validate_scanner(tool)
    configuration = scanner_config(config_path)
    if (not integer(expected_inputs, SCANNER_LIMITS["members"]) or not integer(unavailable_inputs)
            or not isinstance(entries, list)):
        raise Refusal("invalid_scanner_inputs")
    run = private_child(private, "scan-")
    write_private(run, "inputs.json", {"entries": entries, "expected_inputs": expected_inputs,
                                       "unavailable_inputs": unavailable_inputs, "git": expected_git})
    write_blob(run, "rules.toml", configuration)
    write_blob(run, "empty.ignore", b"")
    materialized = private_child(run, "materialized-")
    blockers = []
    if len(entries) != expected_inputs or unavailable_inputs:
        blockers.append("coverage_missing")
    requested_entries = list(entries)
    git_ok = False
    if bare is not None:
        try:
            private_directory(bare, project)
            objects = private_child(run, "objects-")
            requested_entries += scanner_git_entries(bare, expected_git, objects)
            if any(not row["path_context_known"] for row in read_private(objects / "object-mapping.json")):
                blockers.append("object_path_context")
            git_ok = True
        except (OSError, ValueError, Refusal) as exc:
            blockers.append(str(exc) if isinstance(exc, Refusal) and str(exc) in SCANNER_BLOCKERS else "git_unsafe")
    if requested_entries:
        mapping, errors = materialize_scanner_inputs(requested_entries, materialized)
        blockers.extend(errors)
    else:
        mapping = []
        blockers.append("coverage_missing")
    write_private(run, "mapping.json", mapping)
    findings, reports, executions = [], [], []
    for mode, source in ([("git", bare)] if git_ok else []) + ([("dir", materialized)] if mapping else []):
        journal = private_child(run, "invocation-")
        # Both config-relative and cwd-relative extension resolution select the
        # same verified corpus. No absolute private path enters tracked policy.
        write_blob(journal, "rules.toml", configuration)
        write_blob(journal, "upstream-unsuppressed.toml", bounded_read(tool / "upstream-unsuppressed.toml", 2 * 1024 * 1024))
        argv = [str(tool / "gitleaks"), mode, str(source), "--config", str(journal / "rules.toml"),
                "--gitleaks-ignore-path", str(run / "empty.ignore"), "--ignore-gitleaks-allow",
                "--redact=100", "--no-banner", "--no-color", "--log-level=error", "--exit-code=7",
                "--report-format=json", "--report-path", str(journal / "report.json"),
                "--max-decode-depth=" + str(SCANNER_LIMITS["decode_depth"]), "--max-archive-depth=0",
                "--max-target-megabytes=8", "--timeout=120"]
        if mode == "git":
            argv.append("--log-opts=--all --full-history --no-ext-diff --no-textconv")
        rc, timed = scanner_process(argv, journal, timeout=SCANNER_LIMITS["timeout_seconds"])
        rows, errors, valid = scanner_report(journal / "report.json", rc, timed)
        findings.extend({**row, "surface": "history" if mode == "git" else "materialized"} for row in rows)
        blockers.extend(errors)
        executions.append(rc in {0, 7} and not timed)
        reports.append(valid)
    if git_ok:
        try:
            if scanner_git_identity(bare) != expected_git:
                blockers.append("input_drift")
        except Refusal:
            blockers.append("input_drift")
    for entry in entries:
        try:
            if hashlib.sha256(bounded_read(Path(entry["path"]), SCANNER_LIMITS["input_bytes"])).hexdigest() != entry["sha256"]:
                blockers.append("input_drift")
        except (OSError, Refusal):
            blockers.append("input_drift")
    if findings:
        blockers.append("findings_present")
    blockers = sorted(set(blockers))
    result = {"format": SCANNER_FORMAT, "run_id": uuid.uuid4().hex, "version": SCANNER_VERSION,
              "asset_sha256": SCANNER_ASSET_SHA, "binary_sha256": tool_identity["binary_sha256"],
              "config_sha256": SCANNER_CONFIG_SHA, "rules_sha256": digest(SCANNER_RULES),
              "corpus_source_sha256": SCANNER_SOURCE_SHA, "corpus_sha256": SCANNER_CORPUS_SHA,
              "input_digest": digest({"entries": entries, "git": expected_git}),
              "requested_inputs": expected_inputs, "materialized_inputs": len(mapping),
              "unavailable_inputs": unavailable_inputs, "invocations": len(executions),
              "execution_ok": bool(executions) and all(executions),
              "reports_valid": bool(reports) and all(reports),
              "coverage_complete": bool(executions) and not (set(blockers) - {"findings_present"}),
              "findings_count": len(findings), "findings": findings, "blockers": blockers,
              "clearance": False,
              "limits": dict(SCANNER_LIMITS),
              "manual_review_required": True}
    write_private(run, "normalized.json", result)
    return result


def main(argv: list[str] | None = None) -> int:
    class SafeParser(argparse.ArgumentParser):
        def error(self, message):
            # argparse's default error repeats raw arguments and private routes.
            self.exit(2, "Invalid readiness arguments\n")
    parser = SafeParser(description=__doc__)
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
    acquire = sub.add_parser("scanner-acquire", help="Acquire only the approved pinned host scanner privately")
    acquire.add_argument("--project", type=Path, required=True, help="Explicit repository checkout")
    acquire.add_argument("--private-dir", type=Path, required=True, help="Owned 0700 external private directory")
    scan = sub.add_parser("scanner-run", help="Scan frozen explicit private inputs; never establish clearance")
    scan.add_argument("--project", type=Path, required=True, help="Explicit repository checkout")
    scan.add_argument("--private-dir", type=Path, required=True, help="Owned 0700 external evidence directory")
    scan.add_argument("--tool-dir", type=Path, required=True, help="Private verified approved scanner directory")
    scan.add_argument("--config", type=Path, required=True, help="Pinned audit configuration")
    scan.add_argument("--inputs", type=Path, required=True, help="Frozen private input manifest")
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
        if args.operation == "scanner-acquire":
            payload = acquire_scanner(args.project, args.private_dir)
            emit.event("scanner_acquired", "Verified scanner retained privately", **payload)
            code = 0
        elif args.operation == "scanner-run":
            record = read_private(args.inputs)
            payload = run_scanner(args.project, args.tool_dir, args.config, args.private_dir,
                                  record["entries"], expected_inputs=record["expected_inputs"],
                                  unavailable_inputs=record["unavailable_inputs"],
                                  bare=Path(record["bare"]) if record.get("bare") else None,
                                  expected_git=record.get("git"))
            code = int(bool(payload["blockers"]))
            emit.event("scanner_finished", "Private scan evidence retained", **payload)
        elif args.operation == "inventory":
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
                if args.selection:
                    selected_ids(selected)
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
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        emit.result({"operation": args.operation, "complete": False, "reason": "invalid_or_unavailable_evidence"}, "Readiness evidence unavailable")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
