"""The only module in `dkify.marketplace` that spawns git (research R1, R2, R8).

Four reads, nothing else:

- `ls_remote_tags` / `head`: `git ls-remote` for a source's release tags or its default
  branch, with each tag peeled to its commit.
- `fetch_commit`: a shallow fetch of one commit into a bare repo the caller owns.
- `read_blob` / `read_tree`: bytes from that fetch, straight from the object store, so
  `core.autocrlf` and a working tree never touch what is hashed (data-model §10).

Credentials are the user's own and never pass through dkify (FR-011, R2). Every git runs
with `os.environ` minus `GIT_ASKPASS`/`SSH_ASKPASS`, plus `GIT_TERMINAL_PROMPT=0`, so a
missing credential fails at once instead of prompting (the `mesh/backends/git.py` precedent).
For a github.com URL with `gh` on `PATH`, one `-c credential…helper=!gh auth git-credential`
lends `gh`'s login to that invocation; `gh` reads `GH_TOKEN` itself. No token is ever in
`argv`, a message or a file.

git's stderr is classified and discarded, never echoed: a credential helper can print a URL
with a token in it. Failures are `SourceAccessError` (the FR-012 message), `IntegrityError`
(fetched content is not what was pinned) or `SourceError` (anything else, named by source
and operation only). All are raised `from None` and outside any `except` block, so neither
`__cause__` nor `__context__` holds a subprocess error carrying argv or output. [NOLOG]
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from dkify.marketplace.sources import Source

#: Seconds before one git invocation is abandoned. A fetch of one entry is small.
TIMEOUT = 300
#: Removed from git's environment: either could open a prompt or run a program dkify did
#: not choose. `GIT_TERMINAL_PROMPT=0` is added.
_DROPPED_ENV = ("GIT_ASKPASS", "SSH_ASKPASS")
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
#: Regular files. Symlinks (120000) and submodules (160000) are refused (data-model §10).
_FILE_MODES = {"100644": False, "100755": True}
GH_HELPER = "!gh auth git-credential"


class SourceError(RuntimeError):
    """A marketplace source could not be read. The message names the source and the
    operation, never git's output."""


class SourceAccessError(SourceError):
    """The user's credentials cannot read the source (FR-012), or a local path is not a
    git repository."""

    def __init__(self, label: str, *, local: bool = False):
        self.repo = label
        if local:
            message = f"cannot read {label}: not a git repository; check `marketplace.sources`"
        else:
            message = f"needs read access to {label}; run `gh auth login`"
        super().__init__(message)


class IntegrityError(SourceError):
    """Fetched content is not what was asked for: a moved tag, a missing commit, a hash
    mismatch, or a symlink or submodule inside an entry."""


@dataclass(frozen=True)
class TreeFile:
    relpath: str
    data: bytes
    executable: bool = False


def environment() -> dict[str, str]:
    """git's environment: the caller's, minus the askpass programs, never prompting."""
    env = {k: v for k, v in os.environ.items() if k not in _DROPPED_ENV}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def credential_args(url: str) -> list[str]:
    """Per-invocation config lending `gh`'s login to a github.com fetch (research R2).

    The empty value resets the helper list for github.com, so exactly `gh` answers. Without
    `gh` on PATH, git's own configured helpers apply unchanged. Neither form carries a token.
    """
    if url.startswith("https://github.com/") and shutil.which("gh"):
        key = "credential.https://github.com.helper"
        return ["-c", f"{key}=", "-c", f"{key}={GH_HELPER}"]
    return []


def _spawn(argv: list[str], *, cwd: Path | None, input: bytes | None,
           timeout: float) -> subprocess.CompletedProcess:
    """The one place a process starts. Tests wrap it to record argv."""
    return subprocess.run(argv, cwd=str(cwd) if cwd else None, input=input,
                          stdin=None if input is not None else subprocess.DEVNULL,
                          capture_output=True, env=environment(), timeout=timeout, check=False)


def _run(args: list[str], *, what: str, op: str, source: Source | None = None,
         cwd: Path | None = None, input: bytes | None = None) -> subprocess.CompletedProcess:
    """Run git. A process that could not start or timed out is a `SourceError`; the exit
    status is the caller's to classify."""
    exe = shutil.which("git")
    if exe is None:
        raise SourceError("git is required to read marketplace sources; install git") from None
    argv = [exe, *(credential_args(source.url) if source is not None else []), *args]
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


def _classify(source: Source, proc: subprocess.CompletedProcess, op: str) -> SourceError:
    """Map a failed remote git to a named error. stderr is read here and dropped. [NOLOG]"""
    err = (proc.stderr or b"").decode("utf-8", "replace").lower()
    if _local_path(source) is not None:
        return SourceAccessError(source.label, local=True)
    if any(p in err for p in AUTH_PATTERNS):
        return SourceAccessError(source.label)
    return SourceError(f"could not read {source.label}: git {op} failed (exit {proc.returncode}); "
                       "check your network and `marketplace.sources`")


def _remote(source: Source, args: list[str], op: str) -> subprocess.CompletedProcess:
    _preflight(source)
    proc = _run(args, what=source.label, op=op, source=source)
    if proc.returncode != 0:
        raise _classify(source, proc, op) from None
    return proc


def _parse_ls_remote(out: bytes) -> dict[str, str]:
    """`<sha>\\t<ref>` lines to {ref: commit}, a peeled `<ref>^{}` line winning over the
    tag object it peels (an annotated tag's own ID is not a commit)."""
    refs: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for line in out.decode("utf-8", "replace").splitlines():
        sha, _, ref = line.partition("\t")
        if not ref:
            continue
        if ref.endswith("^{}"):
            peeled[ref[:-3]] = sha
        else:
            refs[ref] = sha
    return {ref: peeled.get(ref, sha) for ref, sha in refs.items()}


def ls_remote_tags(source: Source, name: str | None = None) -> dict[str, str]:
    """Release tags at the source, `{tag: commit sha}`; only `<name>--v*` when `name` is
    given (research R1)."""
    pattern = f"refs/tags/{name}--v*" if name else "refs/tags/*"
    proc = _remote(source, ["ls-remote", "--tags", source.url, pattern], "ls-remote")
    return {ref[len("refs/tags/"):]: sha for ref, sha in _parse_ls_remote(proc.stdout).items()}


def head(source: Source) -> str:
    """The commit the source's default branch points at."""
    proc = _remote(source, ["ls-remote", source.url, "HEAD"], "ls-remote")
    sha = _parse_ls_remote(proc.stdout).get("HEAD")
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
    _preflight(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = _run(["init", "-q", "--bare", str(dest)], what="marketplace cache", op="init")
    if proc.returncode != 0:
        raise SourceError(f"marketplace cache: git init failed (exit {proc.returncode})") from None
    wanted = [sha] + ([f"refs/tags/{ref}"] if ref else [])
    missing = False
    for want in wanted:
        proc = _run(["-C", str(dest), "fetch", "-q", "--depth", "1", "--no-tags", source.url, want],
                    what=source.label, op="fetch", source=source)
        if proc.returncode == 0:
            break
        err = (proc.stderr or b"").decode("utf-8", "replace").lower()
        if not any(p in err for p in MISSING_PATTERNS):
            raise _classify(source, proc, "fetch") from None
        missing = True
    present = _local(dest, ["cat-file", "-e", f"{sha}^{{commit}}"], "cat-file", ok=(0, 1, 128))
    if present.returncode != 0:
        what = f"{ref} in {source.label}" if ref else f"{source.label}"
        verb = "does not have" if missing else "did not serve"
        raise IntegrityError(f"{what} {verb} the pinned commit {sha[:12]}") from None
    return dest


def read_blob(repo: Path, sha: str, path: str) -> bytes | None:
    """The bytes of `path` at `sha`, or None when there is no such file."""
    proc = _local(repo, ["cat-file", "blob", f"{sha}:{path}"], "cat-file", ok=(0, 1, 128))
    return proc.stdout if proc.returncode == 0 else None


def read_tree(repo: Path, sha: str, path: str, *, what: str = "entry") -> list[TreeFile]:
    """Every file under `path` at `sha`, relative to `path`; empty when `path` is absent.

    A symlink or submodule anywhere under `path` is an `IntegrityError`: a symlink in a
    fetched entry could point outside it (data-model §10). The message never quotes a path
    from the fetched tree. [NOLOG]
    """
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
        items.append((full[len(prefix) + 1:], oid, _FILE_MODES[mode]))
    if not items:
        return []
    batch = _local(repo, ["cat-file", "--batch"], "cat-file",
                   input=b"".join(oid.encode("ascii") + b"\n" for _, oid, _ in items))
    out, pos, files = batch.stdout, 0, []
    for relpath, oid, executable in items:
        header_end = out.index(b"\n", pos)
        _oid, _kind, size = out[pos:header_end].decode("ascii").split(" ")
        start = header_end + 1
        data = out[start:start + int(size)]
        pos = start + int(size) + 1
        files.append(TreeFile(relpath, data, executable))
    return files
