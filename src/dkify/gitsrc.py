"""Marketplace sources: the ONE module that spawns git for them, the content hash, and the
content-addressed entry cache. Ported from 3.x PR #504 after its security review.

Source strings (`marketplace.sources` in config):

    owner/repo               -> https://github.com/<owner>/<repo>.git
    https://…  ssh://…       -> unchanged           (http:// and git:// refused)
    file://…  /abs  ./rel    -> local git repos     (relative ones start with ./ or ../)
    [user@]host:path         -> scp-style ssh

Refused as well: `ext::`/`fd::` transports, a leading `-`, a password in userinfo, any
query or fragment (`?access_token=`), anything credential-shaped. A refused location is
named by POSITION only (`marketplace.sources[1]`): it may be a pasted credential.

Every git invocation:
- runs with the caller's environment minus the repo-local GIT_* variables (an inherited
  GIT_DIR once sent a fetch into the caller's own repo), GIT_CONFIG_* and askpass helpers,
  plus GIT_TERMINAL_PROMPT=0;
- carries `protocol.ext.allow=never`, hooks off, `fetch.fsckObjects`, low-speed limits;
- puts `--end-of-options` before any URL or ref; needs git >= 2.24;
- takes only grammar-checked SHAs, names and refs;
- runs in its own session, and a timeout kills the whole process group;
- has its stderr classified, never echoed (a credential helper can print a token);
- raises `from None`, outside any except block, so no traceback carries argv or output.

Credentials are the user's: their own helpers first, then (github.com, `gh` on PATH)
`gh auth git-credential`, retried once with `gh` alone. Never a token in argv.

Objects are read from a bare repo (`ls-tree` + `cat-file --batch`), never a checkout, so
autocrlf, checkout hooks and materialised symlinks cannot touch what is hashed. [NOLOG]
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from dkify import paths
from dkify.validate import SEMVER, SHA, is_secret, name_problem

TIMEOUT = 300
MIN_VERSION = (2, 24)
LOCAL_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
    "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE",
    "GIT_INDEX_FILE", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE", "GIT_PREFIX", "GIT_SHALLOW_FILE",
    "GIT_COMMON_DIR",
)
# LOCAL_ENV without the config injections: the variables that say WHICH repository git works in. A child that is
# not meant to work in the caller's repository (a gate, a test) must not inherit them.
LOCATING_ENV = tuple(k for k in LOCAL_ENV if not k.startswith("GIT_CONFIG"))
_ASKPASS = ("GIT_ASKPASS", "SSH_ASKPASS")
_CONFIG_PAIRS = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
CONFIG = (
    "-c", "protocol.ext.allow=never",
    "-c", "core.hooksPath=/dev/null",
    "-c", "fetch.fsckObjects=true",
    "-c", "http.lowSpeedLimit=1000",
    "-c", "http.lowSpeedTime=30",
    "-c", "gc.auto=0",
    "-c", "maintenance.auto=false",
)
AUTH_PATTERNS = (
    "authentication failed", "could not read username", "could not read password",
    "terminal prompts disabled", "repository not found", "permission denied",
    "could not read from remote repository", "access denied",
    "the requested url returned error: 401", "the requested url returned error: 403", "http 401", "http 403",
)
MISSING_PATTERNS = ("not our ref", "couldn't find remote ref", "no such remote ref", "unadvertised object")
INTEGRITY_PATTERNS = ("fsck error", "index-pack failed", "object check failed", "invalid object", "bad tree")
_FILE_MODES = {"100644": False, "100755": True}
GH_HELPER = "!gh auth git-credential"
_HELPER_KEY = "credential.https://github.com.helper"
CONFIG_KEY = "marketplace.sources"

GITHUB = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$(?!\n)")
SCP = re.compile(r"^(?:([A-Za-z0-9._-]+)@)?([A-Za-z0-9][A-Za-z0-9.-]*):(?!//)([^\s?#]+)$(?!\n)")


class SourceError(RuntimeError):
    """A source could not be read. Names the source and operation, never git's output."""


class SourceAccessError(SourceError):
    def __init__(self, label: str, *, local: bool = False):
        self.repo = label
        super().__init__(f"cannot read {label}: not a git repository; check `{CONFIG_KEY}`" if local
                         else f"needs read access to {label}; run `gh auth login`")


class IntegrityError(SourceError):
    """Fetched content is not what was pinned: tag moved, content changed, fsck refused, or
    a symlink, submodule or .git path inside an entry."""


class SourceConfigError(ValueError):
    """`marketplace.sources` cannot be used as written; the message names positions only."""


# ----------------------------------------------------------------------------- sources


@dataclass(frozen=True)
class Source:
    location: str   # as configured; the identity recorded in the lock
    url: str        # what git fetches

    @property
    def label(self) -> str:
        return self.location  # only well-formed (credential-free) locations become a Source


def _url_problem(location: str) -> str | None:
    from urllib.parse import urlsplit  # parsing only; no network

    scheme = location.split("://", 1)[0].lower()
    if scheme in ("http", "git"):
        return "must use https or ssh; http and git:// are unauthenticated transports"
    if scheme not in ("https", "ssh", "file"):
        return "must use https, ssh or file"
    try:
        parts = urlsplit(location)
    except ValueError:
        return "is not a valid URL"
    if parts.query or parts.fragment or "?" in location or "#" in location:
        return "must not carry a query or fragment; git reads credentials from your own login"
    userinfo = parts.netloc.rpartition("@")[0] if "@" in parts.netloc else None
    if userinfo is not None and (scheme != "ssh" or ":" in userinfo or not userinfo):
        return "must not embed credentials; git reads credentials from your own login"
    if scheme == "file":
        return None if parts.path else "must name a path"
    if not parts.hostname or not parts.path.strip("/"):
        return "must name a host and a repository"
    return None


def location_problem(location: object) -> str | None:
    """Why `location` cannot be a source, or None. Never quotes the location."""
    if not isinstance(location, str) or not location.strip():
        return "must be owner/repo, a git URL or a local path"
    if location != location.strip() or any(ord(c) < 32 or ord(c) == 127 for c in location):
        return "must not have surrounding whitespace or control characters"
    if location.startswith("-"):
        return "must not start with '-'"
    if is_secret(location):
        return "must not embed a credential; git reads credentials from your own login"
    if location.startswith("dir:"):  # a marketplace working tree, for developing entries (#545)
        return None if location[4:].strip() else "dir: needs the marketplace's path"
    if location.startswith(("/", "./", "../")):
        return None
    if GITHUB.match(location):
        return "must be owner/repo without .git" if location.lower().endswith(".git") else None
    if "://" in location:
        return _url_problem(location)
    if "::" in location:
        return "must use https, ssh or file"
    if SCP.match(location):
        return None
    if "@" in location or "?" in location or "#" in location:
        return "must not embed credentials; git reads credentials from your own login"
    return "must be owner/repo, a git URL, or a local path starting with /, ./ or ../"


def fetch_url(location: str, project: Path | None = None) -> str:
    if location.startswith("dir:"):
        path = Path(os.path.expanduser(location[4:]))
        return "dir:" + str((path if path.is_absolute() else (project or Path.cwd()) / path).resolve())
    if location.startswith(("./", "../")):
        return str(((project or Path.cwd()) / location).resolve())
    if GITHUB.match(location):
        return f"https://github.com/{location}.git"
    return location


def identity(url: str) -> str:
    """What two locations share when they name the same repository."""
    from urllib.parse import urlsplit

    if url.startswith("dir:"):
        return url
    if "://" in url:
        parts = urlsplit(url)
        if parts.scheme == "file":
            return "file:" + str(Path(parts.path).resolve())
        host, path = parts.hostname or "", parts.path
    elif (m := SCP.match(url)) is not None and not url.startswith("/"):
        host, path = m.group(2), m.group(3)
    else:
        return "file:" + str(Path(url).resolve())
    host, path = host.lower(), path.strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4]
    return f"{host}/{path.lower() if host == 'github.com' else path}"


def sources(locations: object, project: Path | None = None) -> list[Source]:
    """`Source`s for the configured list; any malformed or duplicate one refuses them all."""
    if locations is None:
        locations = []
    if not isinstance(locations, list):
        raise SourceConfigError(f"{CONFIG_KEY}: must be a list of locations")
    problems, first, out = [], {}, []
    for i, loc in enumerate(locations):
        at = f"{CONFIG_KEY}[{i}]"
        if why := location_problem(loc):
            problems.append(f"{at}: {why}")
            continue
        url = fetch_url(loc, project)
        key = identity(url)
        if key in first:
            problems.append(f"{at}: duplicates {CONFIG_KEY}[{first[key]}]")
            continue
        first[key] = i
        out.append(Source(loc, url))
    if problems:
        raise SourceConfigError("; ".join(problems))
    return out


def configured(project: Path) -> list[Source]:
    from dkify import config

    cfg, _ = config.load(project)
    return sources(config.get(cfg, CONFIG_KEY, []), project)


# ----------------------------------------------------------------------------- grammar


def check_sha(sha: object) -> str:
    if not (isinstance(sha, str) and SHA.match(sha)):
        raise ValueError("not a full lowercase commit ID")  # never the value
    return sha


def check_name(name: object) -> str:
    if name_problem(name) is not None:
        raise ValueError("not a valid entry name")
    return name  # type: ignore[return-value]


def release_tag(name: str, version: str) -> str:
    return f"{name}--v{version}"


def check_ref(ref: object) -> str:
    name, sep, version = ref.partition("--v") if isinstance(ref, str) else ("", "", "")
    if not sep or name_problem(name) is not None or not SEMVER.match(version):
        raise ValueError("not a release tag <name>--v<version>")
    return ref  # type: ignore[return-value]


# ----------------------------------------------------------------------------- process boundary


def environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k not in LOCAL_ENV and k not in _ASKPASS and not k.startswith(_CONFIG_PAIRS)}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def credential_args(url: str, *, reset: bool = False) -> list[str]:
    if url.startswith("https://github.com/") and shutil.which("gh"):
        return (["-c", f"{_HELPER_KEY}="] if reset else []) + ["-c", f"{_HELPER_KEY}={GH_HELPER}"]
    return []


def credential_env(env: dict[str, str]) -> dict[str, str]:
    """The same gh helper for a git dkify does not start itself (uv fetching a plugin runtime's
    git dependencies, e.g. dk-core from private dk-os): set through GIT_CONFIG_*, after any pairs
    the user set, so their own helpers still run first. Never a token in a URL or argv."""
    if not shutil.which("gh"):
        return {}
    count = env.get("GIT_CONFIG_COUNT", "0")
    n = int(count) if count.isdigit() else 0
    return {"GIT_CONFIG_COUNT": str(n + 1), f"GIT_CONFIG_KEY_{n}": _HELPER_KEY,
            f"GIT_CONFIG_VALUE_{n}": GH_HELPER, "GIT_TERMINAL_PROMPT": "0"}


def _spawn(argv: list[str], *, cwd: Path | None, input: bytes | None, timeout: float) -> subprocess.CompletedProcess:
    """The one place a git process starts. Tests wrap it to record argv. git leads its own session
    (`dkify.proc`): a timeout or a signal to dkify ends it and all it started. No watchdog: git is short."""
    from dkify import proc

    code, out, err, late = proc.run(argv, cwd=str(cwd) if cwd else None, env=environment(), input=input,
                                    timeout=timeout, watchdog=False)
    if late:
        raise subprocess.TimeoutExpired(argv, timeout, out, err)
    return subprocess.CompletedProcess(argv, code, out, err)


@functools.cache
def _version(exe: str) -> tuple[int, int] | None:
    try:
        proc = _spawn([exe, "version"], cwd=None, input=None, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(rb"(\d+)\.(\d+)", proc.stdout or b"")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _run(args: list[str], *, what: str, op: str, source: Source | None = None, cwd: Path | None = None,
         input: bytes | None = None, reset: bool = False) -> subprocess.CompletedProcess:
    exe = shutil.which("git")
    if exe is None:
        raise SourceError("git is required to read marketplace sources; install git") from None
    version = _version(exe)
    if version is None or version < MIN_VERSION:
        raise SourceError("git 2.24 or later is required to read marketplace sources; upgrade git") from None
    creds = credential_args(source.url, reset=reset) if source is not None else []
    argv = [exe, *CONFIG, *creds, *args]
    failure = None
    try:
        proc = _spawn(argv, cwd=cwd, input=input, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        failure = f"timed out after {TIMEOUT}s"
    except OSError:
        failure = "could not start"
    if failure is not None:
        raise SourceError(f"{what}: git {op} {failure}") from None
    return proc


def _local_path(source: Source) -> Path | None:
    if source.url.startswith("file://"):
        return Path(source.url[len("file://"):])
    if source.url.startswith("/"):
        return Path(source.url)
    return None


def _classify(source: Source, err: str, code: int, op: str) -> SourceError:
    """stderr is read here and dropped. [NOLOG]"""
    if any(p in err for p in INTEGRITY_PATTERNS):
        return IntegrityError(f"{source.label}: the fetched objects failed git's integrity checks; refused")
    if _local_path(source) is not None:
        return SourceAccessError(source.label, local=True)
    if any(p in err for p in AUTH_PATTERNS):
        return SourceAccessError(source.label)
    return SourceError(f"could not read {source.label}: git {op} failed (exit {code}); "
                       f"check your network and `{CONFIG_KEY}`")


def _remote(source: Source, args: list[str], op: str, *, missing_ok: bool = False) -> subprocess.CompletedProcess | None:
    local = _local_path(source)
    if local is not None and not local.exists():
        raise SourceAccessError(source.label, local=True) from None
    can_retry = bool(credential_args(source.url))
    error: SourceError | None = None
    for reset in (False, True):
        proc = _run(args, what=source.label, op=op, source=source, reset=reset)
        if proc.returncode == 0:
            return proc
        err = (proc.stderr or b"").decode("utf-8", "replace").lower()
        if missing_ok and any(p in err for p in MISSING_PATTERNS):
            return None
        error = _classify(source, err, proc.returncode, op)
        if not (isinstance(error, SourceAccessError) and can_retry and not reset):
            break
    raise error from None  # type: ignore[misc]


def _parse_ls_remote(source: Source, out: bytes) -> dict[str, str]:
    refs: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for line in out.decode("utf-8", "replace").splitlines():
        sha, _, ref = line.partition("\t")
        if not ref or not SHA.match(sha):
            raise IntegrityError(f"{source.label} returned a malformed ref listing") from None
        (peeled if ref.endswith("^{}") else refs)[ref[:-3] if ref.endswith("^{}") else ref] = sha
    return {ref: peeled.get(ref, sha) for ref, sha in refs.items()}


def ls_remote_tags(source: Source, name: str | None = None) -> dict[str, str]:
    """`{tag: commit}` for the source's release tags (only `<name>--v*` with a name)."""
    pattern = f"refs/tags/{check_name(name)}--v*" if name is not None else "refs/tags/*"
    proc = _remote(source, ["ls-remote", "--tags", "--end-of-options", source.url, pattern], "ls-remote")
    return {ref[len("refs/tags/"):]: sha for ref, sha in _parse_ls_remote(source, proc.stdout).items()}  # type: ignore[union-attr]


def head(source: Source) -> str:
    proc = _remote(source, ["ls-remote", "--end-of-options", source.url, "HEAD"], "ls-remote")
    sha = _parse_ls_remote(source, proc.stdout).get("HEAD")  # type: ignore[union-attr]
    if not sha:
        raise SourceError(f"{source.label} has no default branch to read") from None
    return sha


def _local(repo: Path, args: list[str], op: str, *, input: bytes | None = None,
           ok: tuple[int, ...] = (0,), what: str = "marketplace cache") -> subprocess.CompletedProcess:
    proc = _run(["-C", str(repo), *args], what=what, op=op, input=input)
    if proc.returncode not in ok:
        raise SourceError(f"{what}: git {op} failed (exit {proc.returncode})") from None
    return proc


def fetch_commit(source: Source, sha: str, dest: Path, *, ref: str | None = None) -> Path:
    """Fetch commit `sha` (depth 1) into a new bare repo at `dest`. A server that will not
    serve a bare commit ID is asked for `refs/tags/<ref>`. The commit must then exist."""
    check_sha(sha)
    if ref is not None:
        check_ref(ref)
    local = _local_path(source)
    if local is not None and not local.exists():
        raise SourceAccessError(source.label, local=True) from None
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = _run(["init", "-q", "--bare", str(dest)], what="marketplace cache", op="init")
    if proc.returncode != 0:
        raise SourceError(f"marketplace cache: git init failed (exit {proc.returncode})") from None
    missing = False
    for want in [sha] + ([f"refs/tags/{ref}"] if ref else []):
        fetched = _remote(source, ["-C", str(dest), "fetch", "-q", "--depth", "1", "--no-tags",
                                   "--no-recurse-submodules", "--end-of-options", source.url, want],
                          "fetch", missing_ok=True)
        if fetched is not None:
            break
        missing = True
    present = _local(dest, ["cat-file", "-e", f"{sha}^{{commit}}"], "cat-file", ok=(0, 1, 128))
    if present.returncode != 0:
        what = f"{ref} in {source.label}" if ref else source.label
        raise IntegrityError(f"{what} {'does not have' if missing else 'did not serve'} "
                             f"the pinned commit {sha[:12]}") from None
    return dest


def read_blob(repo: Path, sha: str, path: str) -> bytes | None:
    check_sha(sha)
    proc = _local(repo, ["cat-file", "blob", f"{sha}:{path}"], "cat-file", ok=(0, 1, 128))
    return proc.stdout if proc.returncode == 0 else None


@dataclass(frozen=True)
class TreeFile:
    relpath: str
    data: bytes
    executable: bool = False


def read_tree(repo: Path, sha: str, path: str, *, what: str = "entry") -> list[TreeFile]:
    """Every file under `path` at `sha`, relative to `path`. A symlink, submodule or `.git`
    segment (any case) is an IntegrityError. Messages never quote a fetched path."""
    check_sha(sha)
    prefix = path.strip("/")
    listing = _local(repo, ["ls-tree", "-r", "-z", "--full-tree", sha, "--", prefix], "ls-tree")
    items: list[tuple[str, str, bool]] = []
    for record in listing.stdout.split(b"\x00"):
        if not record:
            continue
        meta, _, name = record.partition(b"\t")
        mode, _type, oid = meta.decode("ascii").split(" ")
        full = name.decode("utf-8", "surrogateescape")
        if not full.startswith(prefix + "/"):
            continue
        if mode not in _FILE_MODES:
            raise IntegrityError(f"{what} contains a symlink or submodule; refused") from None
        relpath = full[len(prefix) + 1:]
        if any(part.lower() == ".git" for part in relpath.split("/")):
            raise IntegrityError(f"{what} contains a .git path; refused") from None
        items.append((relpath, oid, _FILE_MODES[mode]))
    if not items:
        return []
    batch = _local(repo, ["cat-file", "--batch"], "cat-file",
                   input=b"".join(oid.encode("ascii") + b"\n" for _, oid, _ in items))
    out, pos, files = batch.stdout, 0, []
    for relpath, _oid, executable in items:
        header_end = out.index(b"\n", pos)
        _found, _kind, size = out[pos:header_end].decode("ascii").split(" ")
        start = header_end + 1
        files.append(TreeFile(relpath, out[start:start + int(size)], executable))
        pos = start + int(size) + 1
    return files


def repo_git(repo: Path, args: list[str], op: str, *, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """git in a local repo the user pointed dkify at (a marketplace checkout): tags, commit,
    status. Same hardening; the caller validates every ref it passes."""
    return _local(repo, args, op, ok=ok, what=f"marketplace repo {repo.name}")


# ----------------------------------------------------------------------------- content hash


def content_hash(files) -> str:
    """sha256 over sorted `relpath \\0 u64be(len) bytes`. Paths must be canonical."""
    seen: dict[str, bytes] = {}
    for relpath, data in files:
        if (not isinstance(relpath, str) or not relpath or "\x00" in relpath or "\\" in relpath
                or relpath.startswith("/") or any(p in ("", ".", "..") for p in relpath.split("/"))):
            raise ValueError("non-canonical path in content hash")
        if relpath in seen:
            raise ValueError("duplicate path in content hash")
        seen[relpath] = data
    digest = hashlib.sha256()
    for relpath in sorted(seen):
        data = seen[relpath]
        digest.update(relpath.encode("utf-8") + b"\x00" + len(data).to_bytes(8, "big") + data)
    return "sha256:" + digest.hexdigest()


def dir_files(root: Path, *, what: str = "entry") -> list[tuple[str, bytes]]:
    """Every regular file under `root` as (relpath, bytes). A symlink or `.git` segment
    anywhere is an IntegrityError (a submodule shows up as a `.git` file)."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        for d in list(dirnames):
            if (base / d).is_symlink():
                raise IntegrityError(f"{what} contains a symlink; refused") from None
            if d.lower() == ".git":
                raise IntegrityError(f"{what} contains a .git path; refused") from None
        dirnames.sort()
        for f in sorted(filenames):
            path = base / f
            if path.is_symlink():
                raise IntegrityError(f"{what} contains a symlink; refused") from None
            if f.lower() == ".git":
                raise IntegrityError(f"{what} contains a .git path (a submodule?); refused") from None
            out.append((path.relative_to(root).as_posix(), path.read_bytes()))
    return out


# ----------------------------------------------------------------------------- cache


def cache_root() -> Path:
    return paths.dk_home() / "share" / "entries"


def cache_dir(name: str, sha: str) -> Path:
    return cache_root() / check_name(name) / check_sha(sha)


def cached(name: str, sha: str, expected: str) -> Path | None:
    """The cached tree for (name, sha), re-hashed now; None when absent. A mismatch is an
    IntegrityError: a commit's content never changes, so the copy is what is wrong."""
    target = cache_dir(name, sha)
    if target.is_symlink() or not target.is_dir():
        return None
    try:
        actual = content_hash(dir_files(target))
    except OSError:
        raise SourceError(f"cached {name} cannot be read") from None
    if actual != expected:
        raise IntegrityError(f"cached {name} at {sha[:12]} does not match its content hash; "
                             f"delete {target} and run the command again") from None
    return target


def hydrate(project: Path, name: str, row: dict) -> Path:
    """The cached tree for a lock row, fetched at exactly its ref and sha when this machine's cache lacks
    it (a cold DKIFY_HOME, #725). SourceError naming the entry when it cannot be had or is not what the
    lock pinned: sync, `plugin exec`, eject and harness check all fail closed on it."""
    if (target := cached(name, row["sha"], row["content_hash"])) is not None:
        return target
    pin = f"{row['ref']} @ {row['sha'][:12]}"
    try:
        src = sources([row["source"]], project)[0]
        if is_dir(src):  # no tag to fetch: the folder's tracked files, accepted only as the content the lock pinned
            from dkify.validate import index_entry

            index = _dir_index(src)
            if (entry := index_entry(index, name)) is None:
                raise ResolveError(f"{src.label} no longer lists {name}")
            rel = _dir_release(src, name, entry, index, row["kind"])
        else:
            rel = fetch_release(src, name, row["ref"], row["sha"], kind=row["kind"])
        if content_hash((f.relpath, f.data) for f in rel.files) != row["content_hash"]:
            raise IntegrityError(f"{pin} does not match the lock's content hash"
                                 + (" (the folder changed since the lock: `dkify plugin update` it)" if is_dir(src) else ""))
        return store(name, rel.sha, list(rel.files), {
            "visibility": rel.visibility, "scope": rel.scope, "source": rel.source.location,
            "ref": rel.ref, "kind": rel.kind})[0]
    except (SourceError, ResolveError, SourceConfigError) as exc:
        raise SourceError(f"{name} is not in this machine's cache and cannot be fetched at {pin}: {exc}") from None


def cache_meta(name: str, sha: str) -> dict:
    try:
        return json.loads((cache_root() / name / f"{sha}.json").read_text())
    except (OSError, ValueError):
        return {}


def store(name: str, sha: str, files: list[TreeFile], meta: dict) -> tuple[Path, str]:
    """Write `files` to the cache (tmp sibling + os.replace) and return (dir, content_hash).
    The build is re-hashed from disk, catching case-fold/normalisation merges."""
    expected = content_hash((f.relpath, f.data) for f in files)
    target = cache_dir(name, sha)
    target.parent.mkdir(parents=True, exist_ok=True)
    meta_path = target.parent / f"{sha}.json"
    meta_text = json.dumps({**meta, "content_hash": expected}, indent=2, sort_keys=True) + "\n"
    if target.is_dir() and not target.is_symlink():
        with suppress(IntegrityError):
            if cached(name, sha, expected):
                _atomic_text(meta_path, meta_text)
                return target, expected
        shutil.rmtree(target, ignore_errors=True)
    tmp = target.parent / f".{sha}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    try:
        for f in files:
            path = tmp / f.relpath
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f.data)
            if f.executable:
                path.chmod(0o755)
        tmp.mkdir(parents=True, exist_ok=True)
        if content_hash(dir_files(tmp)) != expected:
            raise IntegrityError(f"{name} does not survive this filesystem intact "
                                 "(case-folding or Unicode normalisation); refused") from None
        try:
            os.replace(tmp, target)
        except OSError:
            # Another process won the race; content addressing makes its copy equally good.
            if cached(name, sha, expected) is None:
                raise SourceError(f"could not write the cache for {name}") from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _atomic_text(meta_path, meta_text)
    return target, expected


def _atomic_text(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


@contextmanager
def scratch(prefix: str):
    """A private temp directory for bare fetches; removed afterwards."""
    root = Path(tempfile.mkdtemp(prefix=f"dkify-{prefix}-"))
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ----------------------------------------------------------------------------- resolve


class ResolveError(ValueError):
    """The request cannot be resolved to one pinned entry; the message is the stem."""


@dataclass(frozen=True)
class Release:
    name: str
    kind: str
    version: str
    source: Source
    ref: str
    sha: str
    path: str
    visibility: str
    scope: str | None
    files: tuple[TreeFile, ...]


def parse_request(text: str) -> tuple[str, str | None]:
    name, sep, version = text.partition("@")
    if why := name_problem(name):
        raise ResolveError(f"the requested name {why}")
    if sep and not SEMVER.match(version):
        raise ResolveError(f"the version for {name} must be semver MAJOR.MINOR.PATCH[-pre]")
    return name, (version if sep else None)


def read_index(source: Source, sha: str, *, ref: str | None = None, at: str = "its default branch") -> tuple[dict, Path | None]:
    from dkify.validate import INDEX_FILE, Invalid, parse_index

    with scratch("index") as tmp:
        repo = fetch_commit(source, sha, tmp / "git", ref=ref)
        text = read_blob(repo, sha, INDEX_FILE)
    if text is None:
        raise ResolveError(f"{source.label} has no {INDEX_FILE} at {at}")
    problem = None
    try:
        return parse_index(text.decode("utf-8"), f"{source.label}:{INDEX_FILE}"), None
    except UnicodeDecodeError:
        problem = f"{source.label}: {INDEX_FILE} at {at} is not UTF-8"
    except Invalid as exc:
        problem = f"{source.label}: {INDEX_FILE} at {at} is invalid: {exc}"
    raise ResolveError(problem)


def resolve(request: str, srcs: list[Source], *, kind: str, choose: str | None = None,
            project: Path | None = None) -> Release:
    """`name[@version]` across the configured sources -> one pinned release with its files.

    A source that cannot be read raises even when a later one would match (never skipped).
    Found in none -> not found; in two or more -> choose one with --source (no precedence).
    The index AT THE TAG's commit is authoritative for path, kind and version."""
    name, version = parse_request(request)
    if not srcs:
        raise ResolveError(f"no marketplace sources configured; set `{CONFIG_KEY}`, "
                           "e.g. dkify config set marketplace.sources '[\"data-kinetic/dkify-plugins\"]'")
    candidates = srcs
    if choose is not None:
        key = identity(fetch_url(choose, project)) if location_problem(choose) is None else None
        candidates = [s for s in srcs if choose == s.location or key == identity(s.url)]
        if not candidates:
            raise ResolveError("--source is not a configured source (configured: "
                               + ", ".join(s.label for s in srcs) + ")")
    found = []
    for src in candidates:
        from dkify.validate import index_entry

        if is_dir(src):  # the working tree's index; no tags, no network
            if (entry := index_entry(_dir_index(src), name)) is not None:
                found.append((src, entry, None))
            continue
        index, _ = read_index(src, head(src))
        entry = index_entry(index, name)
        tags = None
        if entry is None and version is not None:
            tags = ls_remote_tags(src, name)
            if release_tag(name, version) not in tags:
                continue
        elif entry is None:
            continue
        found.append((src, entry, tags))
    if not found:
        raise ResolveError(f"{name} not found in any configured source (searched: "
                           + ", ".join(s.label for s in candidates) + ")")
    if len(found) > 1:
        raise ResolveError(f"{name} found in more than one source: "
                           + ", ".join(s.label for s, _, _ in found) + "; choose one with --source")
    src, head_entry, tags = found[0]
    if head_entry is not None and head_entry["kind"] != kind:
        raise ResolveError(_wrong_kind(name, head_entry["kind"]))
    if is_dir(src):
        if version is not None and version != head_entry["version"]:
            raise ResolveError(f"{src.label} has {name} at {head_entry['version']}, not {version} (a dir: source has one)")
        return _dir_release(src, name, head_entry, _dir_index(src), kind)
    wanted = version or head_entry["version"]  # type: ignore[index]
    ref = release_tag(name, wanted)
    tags = tags if tags is not None else ls_remote_tags(src, name)
    sha = tags.get(ref)
    if sha is None:
        raise ResolveError(f"no tag {ref} in {src.label}")
    return fetch_release(src, name, ref, sha, kind=kind)


def is_dir(source: Source) -> bool:
    return source.url.startswith("dir:")


def _dir_index(src: Source) -> dict:
    from dkify.validate import INDEX_FILE, Invalid, parse_index

    root = Path(src.url[4:])
    try:
        return parse_index((root / INDEX_FILE).read_text(), f"{src.label}:{INDEX_FILE}")
    except OSError:
        raise ResolveError(f"{src.label} has no {INDEX_FILE}") from None
    except (UnicodeDecodeError, Invalid) as exc:
        raise ResolveError(f"{src.label}: {INDEX_FILE} is invalid: {exc}") from None


def tracked_files(root: Path, rel: str, *, what: str) -> list[TreeFile] | None:
    """The git-tracked files under `root/rel` with their working-tree content: what a tag would hold, never an
    ignored __pycache__ or .venv (#517). None when git fails. A tracked file deleted on disk is left out."""
    rel = rel.strip("/")
    proc = _spawn(["git", "-C", str(root), "ls-files", "-z", "--", rel], cwd=None, input=None, timeout=60)
    if proc.returncode:
        return None
    files = []
    for path in filter(None, proc.stdout.decode().split("\0")):
        full = root / path
        if full.is_symlink():
            raise IntegrityError(f"{what} contains a symlink; refused")
        if full.is_file():
            files.append(TreeFile(path[len(rel) + 1:], full.read_bytes(), os.access(full, os.X_OK)))
    return files


def _dir_release(src: Source, name: str, entry: dict, index: dict, kind: str) -> Release:
    """A `dir:` source's entry, read from its working tree: only git-tracked paths (so a .venv or a
    stray file never ships; #517), with their current content. Pinned like a release, by the
    content's hash: the lock keeps <name>--v<version> as ref and `dir:…` as the source."""
    root, rel = Path(src.url[4:]), entry["path"].strip("/")
    files = tracked_files(root, rel, what=name)
    if files is None:
        raise SourceAccessError(src.label, local=True)
    if not files:
        raise ResolveError(f"{src.label} has no tracked files at {rel}")
    sha = hashlib.sha1(content_hash((f.relpath, f.data) for f in files).encode()).hexdigest()
    return Release(name, kind, entry["version"], src, release_tag(name, entry["version"]), sha, entry["path"],
                   index["visibility"], index.get("scope"), tuple(files))


def dir_source_drift(name: str, row: dict) -> str | None:
    """Why a `dir:` source no longer matches its lock pin: "changed", "is missing", "has no …", or None.
    `sync` renders the pinned content by design; this is what `sync --check` and `dkify check` report (#961)."""
    source = str(row.get("source") or "")
    if not source.startswith("dir:"):
        return None
    from dkify.validate import INDEX_FILE, Invalid, index_entry, parse_index

    root = Path(source[4:])
    if not root.is_dir():
        return "is missing"
    try:
        index = parse_index((root / INDEX_FILE).read_text(), f"{source}:{INDEX_FILE}")
    except OSError:
        return f"has no {INDEX_FILE}"
    except (UnicodeDecodeError, Invalid) as exc:
        return f"has an invalid {INDEX_FILE}: {exc}"
    entry = index_entry(index, name)
    if entry is None:
        return f"no longer lists {name}"
    try:
        files = tracked_files(root, entry["path"], what=name)
    except (SourceError, IntegrityError) as exc:
        return str(exc)
    if files is None:
        return "is not a git working tree"
    live = content_hash((f.relpath, f.data) for f in files)
    return None if live == row.get("content_hash") else "changed"


def _wrong_kind(name: str, actual: str) -> str:
    return f"{name} is a {actual}; install it with `dkify {actual} add {name}`"


def fetch_release(src: Source, name: str, ref: str, sha: str, *, kind: str) -> Release:
    """Fetch a pinned release: the index at the tag's commit, then the entry's files."""
    from dkify.validate import INDEX_FILE, Invalid, index_entry, parse_index

    check_ref(ref)
    version = ref.partition("--v")[2]
    with scratch("entry") as tmp:
        repo = fetch_commit(src, sha, tmp / "git", ref=ref)
        text = read_blob(repo, sha, INDEX_FILE)
        if text is None:
            raise ResolveError(f"{ref} in {src.label} has no {INDEX_FILE}")
        problem = None
        try:
            index = parse_index(text.decode("utf-8"), f"{src.label}:{INDEX_FILE}")
        except (UnicodeDecodeError, Invalid) as exc:
            problem = f"{src.label}: {INDEX_FILE} at {ref} is invalid: {exc}"
        if problem:
            raise ResolveError(problem)
        entry = index_entry(index, name)
        if entry is None:
            raise ResolveError(f"{ref} in {src.label} does not list {name} in its {INDEX_FILE}")
        if entry["kind"] != kind:
            raise ResolveError(_wrong_kind(name, entry["kind"]))
        if entry["version"] != version:
            raise ResolveError(f"{ref} in {src.label} lists {name} at version {entry['version']}, not {version}")
        files = read_tree(repo, sha, entry["path"], what=name)
    if not files:
        raise ResolveError(f"{ref} in {src.label} has no files at the entry's path")
    return Release(name, kind, version, src, ref, sha, entry["path"], index["visibility"], index.get("scope"),
                   tuple(files))

