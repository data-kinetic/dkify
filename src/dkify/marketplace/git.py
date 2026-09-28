"""The only module in `dkify.marketplace` that spawns git (research R1, R2, R8).

Four reads, nothing else:

- `ls_remote_tags` / `head`: `git ls-remote` for a source's release tags or its default
  branch, with each tag peeled to its commit.
- `fetch_commit`: a shallow fetch of one commit into a bare repo the caller owns.
- `read_blob` / `read_tree`: bytes from that fetch, straight from the object store, so
  `core.autocrlf` and a working tree never touch what is hashed (data-model §10).

Credentials are the user's own and never pass through dkify (FR-011, R2). For a
github.com URL with `gh` on `PATH`, `gh auth git-credential` is appended after the user's own
credential helpers, so a fetch behaves like their `git clone`; if that is refused, the call
is retried once with the helper list reset to `gh` alone (a stale keychain token). `gh`
reads `GH_TOKEN` itself. No token is ever in `argv`, a message or a file.

git's environment is the caller's with everything that could redirect or reconfigure it
removed: the repository-local variables `git rev-parse --local-env-vars` lists (a
`GIT_DIR` would otherwise send a fetch into the caller's repo), `GIT_CONFIG_PARAMETERS` and
the `GIT_CONFIG_COUNT`/`KEY_*`/`VALUE_*` set, and `GIT_ASKPASS`/`SSH_ASKPASS`; then
`GIT_TERMINAL_PROMPT=0`, so a missing credential fails at once instead of prompting. The
user's transport settings (`GIT_SSH`, `GIT_SSH_COMMAND`, proxies, `GIT_CONFIG_GLOBAL`)
are kept. Every invocation also refuses the `ext::` transport, disables hooks, checks
fetched objects with fsck (which rejects `.git`, `..` and duplicate tree entries) and
abandons a transfer slower than 1000 B/s for 30 s; each call has a 300 s wall clock, after
which git's whole process group is killed. git 2.24 or later is required, for
`--end-of-options`, which keeps a URL or ref from ever being read as an option.

Every commit ID, entry name and ref is checked against its grammar before it reaches argv.

git's stderr is classified and discarded, never echoed: a credential helper can print a URL
with a token in it. Failures are `SourceAccessError` (the FR-012 message), `IntegrityError`
(fetched content is not what was pinned) or `SourceError` (anything else, named by source
and operation only). All are raised `from None` and outside any `except` block, so neither
`__cause__` nor `__context__` holds a subprocess error carrying argv or output. [NOLOG]
"""
from __future__ import annotations

import functools
import os
import re
import shutil
import signal
import subprocess
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from dkify.marketplace.index import SEMVER, name_problem
from dkify.marketplace.lock import SHA
from dkify.marketplace.sources import LOCAL_HINT, Source

#: Seconds before one git invocation is abandoned: a wall-clock backstop behind the
#: low-speed limit below.
TIMEOUT = 300
#: The oldest git with `--end-of-options`.
MIN_VERSION = (2, 24)
#: `git rev-parse --local-env-vars` (git 2.52), hard-coded so nothing runs at import.
LOCAL_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT", "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE", "GIT_INDEX_FILE", "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE", "GIT_PREFIX", "GIT_SHALLOW_FILE", "GIT_COMMON_DIR",
)
#: Removed as well: either could open a prompt or run a program dkify did not choose.
_ASKPASS = ("GIT_ASKPASS", "SSH_ASKPASS")
_CONFIG_PAIRS = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
#: Config for every invocation (see the module docstring).
CONFIG = (
    "-c", "protocol.ext.allow=never",
    "-c", "core.hooksPath=/dev/null",
    "-c", "fetch.fsckObjects=true",
    "-c", "http.lowSpeedLimit=1000",
    "-c", "http.lowSpeedTime=30",
    "-c", "gc.auto=0",
    "-c", "maintenance.auto=false",
)
#: stderr fragments (lowercased) that mean "you may not read this", not "it is broken".
AUTH_PATTERNS = (
    "authentication failed",
    "could not read username",
    "could not read password",
    "terminal prompts disabled",
    "repository not found",
    "permission denied",
    "could not read from remote repository",
    "access denied",
    "the requested url returned error: 401",
    "the requested url returned error: 403",
    "http 401",
    "http 403",
)
#: stderr fragments that mean the server does not have (or will not serve) the object.
MISSING_PATTERNS = ("not our ref", "couldn't find remote ref", "no such remote ref",
                    "unadvertised object")
#: stderr fragments from fsck rejecting fetched objects.
INTEGRITY_PATTERNS = ("fsck error", "index-pack failed", "object check failed",
                      "invalid object", "bad tree")
#: Regular files. Symlinks (120000) and submodules (160000) are refused (data-model §10).
_FILE_MODES = {"100644": False, "100755": True}
GH_HELPER = "!gh auth git-credential"
_HELPER_KEY = "credential.https://github.com.helper"


class SourceError(RuntimeError):
    """A marketplace source could not be read. The message names the source and the
    operation, never git's output."""


class SourceAccessError(SourceError):
    """The user's credentials cannot read the source (FR-012), or a local path is not a
    git repository."""

    def __init__(self, label: str, *, local: bool = False, hint: str | None = None):
        self.repo = label
        if local:
            message = f"cannot read {label}: not a git repository; check `marketplace.sources`"
        else:
            message = f"needs read access to {label}; run `gh auth login`"
        super().__init__(message + (f" ({hint})" if hint else ""))


class IntegrityError(SourceError):
    """Fetched content is not what was asked for: a moved tag, a missing commit, a hash
    mismatch, objects fsck rejects, or a symlink, submodule or `.git` inside an entry."""


@dataclass(frozen=True)
class TreeFile:
    relpath: str
    data: bytes
    executable: bool = False


# ---------- argument grammar: nothing unchecked reaches argv ----------

def check_sha(sha: object) -> str:
    if not (isinstance(sha, str) and SHA.match(sha)):
        raise ValueError("not a full lowercase commit ID")  # never the value [NOLOG]
    return sha


def check_name(name: object) -> str:
    if name_problem(name) is not None:
        raise ValueError("not a valid entry name")
    assert isinstance(name, str)
    return name


def check_ref(ref: object) -> str:
    """A release tag, `<name>--v<semver>`."""
    name, sep, version = ref.partition("--v") if isinstance(ref, str) else ("", "", "")
    if not sep or name_problem(name) is not None or not SEMVER.match(version):
        raise ValueError("not a release tag <name>--v<version>")
    assert isinstance(ref, str)
    return ref


# ---------- the process boundary ----------

def environment() -> dict[str, str]:
    """git's environment (see the module docstring)."""
    env = {k: v for k, v in os.environ.items()
           if k not in LOCAL_ENV and k not in _ASKPASS and not k.startswith(_CONFIG_PAIRS)}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def credential_args(url: str, *, reset: bool = False) -> list[str]:
    """Per-invocation config lending `gh`'s login to a github.com fetch (research R2).

    By default `gh` is appended after the user's own helpers. `reset=True` first empties
    the list, so `gh` alone answers. Without `gh` on PATH, git's configured helpers apply
    unchanged. Neither form carries a token.
    """
    if url.startswith("https://github.com/") and shutil.which("gh"):
        return (["-c", f"{_HELPER_KEY}="] if reset else []) + ["-c", f"{_HELPER_KEY}={GH_HELPER}"]
    return []


def _kill_group(proc: subprocess.Popen) -> None:
    if os.name == "posix":
        with suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with suppress(OSError):
        proc.kill()


def _spawn(argv: list[str], *, cwd: Path | None, input: bytes | None,
           timeout: float) -> subprocess.CompletedProcess:
    """The one place a process starts. Tests wrap it to record argv.

    git runs in its own session, so a timeout kills the whole group: a transport helper
    (`ssh`, `git-remote-https`) is never left running after dkify gives up.
    """
    proc = subprocess.Popen(argv, cwd=str(cwd) if cwd else None,
                            stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment(),
                            start_new_session=(os.name == "posix"))
    try:
        out, err = proc.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        with suppress(subprocess.TimeoutExpired):
            proc.communicate(timeout=5)
        raise
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


@functools.cache
def _version(exe: str) -> tuple[int, int] | None:
    """git's `(major, minor)`, or None if it cannot be read. Checked once per process."""
    try:
        proc = _spawn([exe, "version"], cwd=None, input=None, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(rb"(\d+)\.(\d+)", proc.stdout or b"")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _run(args: list[str], *, what: str, op: str, source: Source | None = None,
         cwd: Path | None = None, input: bytes | None = None,
         reset: bool = False) -> subprocess.CompletedProcess:
    """Run git. A process that could not start or timed out is a `SourceError`; the exit
    status is the caller's to classify."""
    exe = shutil.which("git")
    if exe is None:
        raise SourceError("git is required to read marketplace sources; install git") from None
    version = _version(exe)
    if version is None or version < MIN_VERSION:
        raise SourceError("git 2.24 or later is required to read marketplace sources; "
                          "upgrade git") from None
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
        # Raised here, after the handler has exited: the TimeoutExpired carried argv and
        # partial output, and must not ride along as __context__. [NOLOG]
        raise SourceError(f"{what}: git {op} {failure}") from None
    return proc


def _local_path(source: Source) -> Path | None:
    if source.url.startswith("file://"):
        return Path(source.url[len("file://"):])
    if source.url.startswith("/"):
        return Path(source.url)
    return None


def _preflight(source: Source) -> None:
    path = _local_path(source)
    if path is not None and not path.exists():
        raise SourceAccessError(source.label, local=True) from None


def _stderr(proc: subprocess.CompletedProcess) -> str:
    return (proc.stderr or b"").decode("utf-8", "replace").lower()


def _classify(source: Source, err: str, code: int, op: str) -> SourceError:
    """Map a failed remote git to a named error. stderr is read here and dropped. [NOLOG]"""
    hint = LOCAL_HINT if source.maybe_local else None
    if any(p in err for p in INTEGRITY_PATTERNS):
        return IntegrityError(f"{source.label}: the fetched objects failed git's integrity "
                              "checks; refused")
    if _local_path(source) is not None:
        return SourceAccessError(source.label, local=True)
    if any(p in err for p in AUTH_PATTERNS):
        return SourceAccessError(source.label, hint=hint)
    return SourceError(f"could not read {source.label}: git {op} failed (exit {code}); "
                       "check your network and `marketplace.sources`"
                       + (f" ({hint})" if hint else ""))


def _remote(source: Source, args: list[str], op: str, *,
            missing_ok: bool = False) -> subprocess.CompletedProcess | None:
    """Run a git that talks to the source. With `gh` lending a github.com login, an access
    failure is retried once with the helper list reset to `gh` alone (R2). With
    `missing_ok`, a server that lacks the wanted object returns None."""
    _preflight(source)
    can_retry = bool(credential_args(source.url))
    for reset in (False, True):
        proc = _run(args, what=source.label, op=op, source=source, reset=reset)
        if proc.returncode == 0:
            return proc
        err = _stderr(proc)
        if missing_ok and any(p in err for p in MISSING_PATTERNS):
            return None
        error = _classify(source, err, proc.returncode, op)
        if isinstance(error, SourceAccessError) and can_retry and not reset:
            continue
        raise error from None
    raise AssertionError("unreachable")


def _parse_ls_remote(source: Source, out: bytes) -> dict[str, str]:
    """`<sha>\\t<ref>` lines to {ref: commit}, a peeled `<ref>^{}` line winning over the
    tag object it peels (an annotated tag's own ID is not a commit). Every ID must be a
    full commit ID, or the listing is refused."""
    refs: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for line in out.decode("utf-8", "replace").splitlines():
        sha, _, ref = line.partition("\t")
        if not ref or not SHA.match(sha):
            raise IntegrityError(f"{source.label} returned a malformed ref listing") from None
        if ref.endswith("^{}"):
            peeled[ref[:-3]] = sha
        else:
            refs[ref] = sha
    return {ref: peeled.get(ref, sha) for ref, sha in refs.items()}


def ls_remote_tags(source: Source, name: str | None = None) -> dict[str, str]:
    """Release tags at the source, `{tag: commit sha}`; only `<name>--v*` when `name` is
    given (research R1)."""
    pattern = f"refs/tags/{check_name(name)}--v*" if name is not None else "refs/tags/*"
    proc = _remote(source, ["ls-remote", "--tags", "--end-of-options", source.url, pattern],
                   "ls-remote")
    assert proc is not None
    return {ref[len("refs/tags/"):]: sha
            for ref, sha in _parse_ls_remote(source, proc.stdout).items()}


def head(source: Source) -> str:
    """The commit the source's default branch points at."""
    proc = _remote(source, ["ls-remote", "--end-of-options", source.url, "HEAD"], "ls-remote")
    assert proc is not None
    sha = _parse_ls_remote(source, proc.stdout).get("HEAD")
    if not sha:
        raise SourceError(f"{source.label} has no default branch to read") from None
    return sha


def _local(repo: Path, args: list[str], op: str, *, input: bytes | None = None,
           ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """git on a repo dkify made itself (the fetch directory)."""
    proc = _run(["-C", str(repo), *args], what="marketplace cache", op=op, input=input)
    if proc.returncode not in ok:
        raise SourceError(f"marketplace cache: git {op} failed (exit {proc.returncode})") from None
    return proc


def fetch_commit(source: Source, sha: str, dest: Path, *, ref: str | None = None) -> Path:
    """Fetch commit `sha` (depth 1) into a new bare repo at `dest`, and return `dest`.

    A server that will not serve a bare commit ID is asked for `refs/tags/<ref>` instead.
    Either way the commit must then exist locally, or the pin no longer holds:
    `IntegrityError`, whose message names `ref` (a validated tag) and the short SHA.
    """
    check_sha(sha)
    if ref is not None:
        check_ref(ref)
    _preflight(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = _run(["init", "-q", "--bare", str(dest)], what="marketplace cache", op="init")
    if proc.returncode != 0:
        raise SourceError(f"marketplace cache: git init failed (exit {proc.returncode})") from None
    wanted = [sha] + ([f"refs/tags/{ref}"] if ref else [])
    missing = False
    for want in wanted:
        fetched = _remote(source, ["-C", str(dest), "fetch", "-q", "--depth", "1", "--no-tags",
                                   "--no-recurse-submodules", "--end-of-options", source.url, want],
                          "fetch", missing_ok=True)
        if fetched is not None:
            break
        missing = True
    present = _local(dest, ["cat-file", "-e", f"{sha}^{{commit}}"], "cat-file", ok=(0, 1, 128))
    if present.returncode != 0:
        what = f"{ref} in {source.label}" if ref else f"{source.label}"
        verb = "does not have" if missing else "did not serve"
        raise IntegrityError(f"{what} {verb} the pinned commit {sha[:12]}") from None
    return dest


def read_blob(repo: Path, sha: str, path: str) -> bytes | None:
    """The bytes of `path` at `sha`, or None when there is no such file."""
    check_sha(sha)
    proc = _local(repo, ["cat-file", "blob", f"{sha}:{path}"], "cat-file", ok=(0, 1, 128))
    return proc.stdout if proc.returncode == 0 else None


def read_tree(repo: Path, sha: str, path: str, *, what: str = "entry") -> list[TreeFile]:
    """Every file under `path` at `sha`, relative to `path`; empty when `path` is absent.

    A symlink, submodule or `.git` segment (any case) anywhere under `path` is an
    `IntegrityError`: each could point outside the entry or be taken for a repository
    (data-model §10). The message never quotes a path from the fetched tree. [NOLOG]
    """
    check_sha(sha)
    prefix = path.strip("/")
    listing = _local(repo, ["ls-tree", "-r", "-z", "--full-tree", sha, "--", prefix], "ls-tree")
    items: list[tuple[str, str, bool]] = []
    for record in listing.stdout.split(b"\x00"):
        if not record:
            continue
        meta, _, name = record.partition(b"\t")
        mode, _type, oid = meta.decode("ascii").split(" ")
        if mode not in _FILE_MODES:
            raise IntegrityError(f"{what} contains a symlink or submodule; refused") from None
        full = name.decode("utf-8", "surrogateescape")
        if not full.startswith(prefix + "/"):
            continue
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
        data = out[start:start + int(size)]
        pos = start + int(size) + 1
        files.append(TreeFile(relpath, data, executable))
    return files
