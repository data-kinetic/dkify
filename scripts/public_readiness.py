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


def command(argv: list[str], project: Path) -> bytes:
    """Capture both streams; never incorporate raw diagnostics into exceptions."""
    try:
        env = None
        if argv[0] == "git":
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                       GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
        code, out, _err, timeout = proc.run(argv, cwd=project, timeout=120, env=env,
                                           watchdog=argv[0] != "git")
    except OSError:
        raise Refusal("command_unavailable") from None
    if code or timeout:
        raise Refusal("observation_unavailable")
    return out


def git(project: Path, *args: str) -> bytes:
    return command(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                    "-c", "protocol.allow=never", "-c", "core.hooksPath=" + os.devnull, *args], project)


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
