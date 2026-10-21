"""Read-only upgrade discovery; receipts describe evidence, never activation permission."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import tomllib
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlsplit

from dkify import proc

UPSTREAM = "https://github.com/data-kinetic/dkify"
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


class DiscoveryError(ValueError):
    """Unavailable or contradictory evidence; messages contain no upstream credentials."""


def receipt(method="unknown") -> dict:
    return {"schema": "dk.upgrade.install.v1", "created_at": datetime.now(timezone.utc).isoformat(),
            "method": method, "source": dict.fromkeys(("repository", "requested_ref", "commit", "version")),
            "python_version": None, "uv_version": None, "executable": None, "environment": None,
            "artifact_digest": None, "share": dict.fromkeys(("version", "commit", "content_digest")),
            "reconstruction": {"artifacts": [], "interpreter": None, "verified": False, "evidence": []}}


def _trusted(url: str) -> bool:
    return url in (UPSTREAM, UPSTREAM + ".git")


def _git(*args: str, cwd: Path | None = None) -> str:
    # Do not inherit app-repository overrides or URL rewrites. gh credentials are noninteractive.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GCM_INTERACTIVE="never")
    command = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false",
               "-c", "credential.interactive=false", "-c", "credential.helper="]
    if shutil.which("gh"):
        command += ["-c", "credential.https://github.com.helper=!gh auth git-credential"]
    try:
        # A missing cwd must never mean the caller's app repository. Prevent discovery
        # from walking into a parent repository even if TMPDIR lives inside one.
        with tempfile.TemporaryDirectory(prefix="dkify-discovery-") if cwd is None else nullcontext(cwd) as directory:
            env["GIT_CEILING_DIRECTORIES"] = str(Path(directory).resolve().parent)
            code, out, _err, timed_out = proc.run(command + list(args), cwd=directory, env=env,
                                                 timeout=120, watchdog=False)
    except OSError as exc:
        raise DiscoveryError("Git discovery could not start") from exc
    if code or timed_out:
        raise DiscoveryError("Trusted source unavailable; check GitHub access and the requested ref")
    return out.decode("utf-8").strip()


def resolve_target(ref: str = "main") -> dict:
    """Resolve the trusted repository once. Exact SHA existence is proved by stage_target."""
    result = receipt("checkout")
    if COMMIT.fullmatch(ref):
        commit = ref
    else:
        if not ref or ref.startswith("-") or any(c in ref for c in "\x00\r\n*?["):
            raise DiscoveryError("Invalid upstream ref")
        names = [ref] if ref.startswith("refs/") else ["refs/heads/" + ref, "refs/tags/" + ref]
        if any(not name.startswith(("refs/heads/", "refs/tags/")) for name in names):
            raise DiscoveryError("Only branch, tag or full commit references are supported")
        _git("check-ref-format", names[0])
        lines = _git("ls-remote", "--exit-code", UPSTREAM, *names, *(name + "^{}" for name in names))
        try:
            rows = [line.split() for line in lines.splitlines()]
            refs = {name: sha for sha, name in rows}
            if len(refs) != len(rows):
                raise ValueError("duplicate refs")
        except ValueError as exc:
            raise DiscoveryError("Upstream returned malformed ref evidence") from exc
        matches = [name for name in names if name in refs]
        if len(matches) != 1:
            raise DiscoveryError("Upstream ref is absent or ambiguous; use a full refs/heads or refs/tags name")
        commit = refs.get(matches[0] + "^{}", refs[matches[0]])
    if not COMMIT.fullmatch(commit):
        raise DiscoveryError("Upstream did not return a full commit identity")
    result["source"].update(repository=UPSTREAM, requested_ref=ref, commit=commit)
    return result


def _content_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root)
        if item.is_symlink():
            raise DiscoveryError("Candidate contains a symlink; manual source review is required")
        if not item.is_dir() and not item.is_file():
            raise DiscoveryError("Candidate contains an unsupported file")
        if item.is_file():
            if item.stat().st_nlink != 1:
                raise DiscoveryError("Candidate contains a linked file")
            digest.update(str(rel).encode() + b"\0" + str(item.stat().st_mode & 0o777).encode() + b"\0")
            digest.update(hashlib.sha256(item.read_bytes()).digest())
    return "sha256:" + digest.hexdigest()


def stage_target(target: dict, cache: Path) -> tuple[dict, Path]:
    """Return a new receipt and private exact-source checkout; never install or execute it.

    A receipt's environment is its staged path. Reuse requires its recorded content digest,
    including Git metadata; reuse never invokes Git against mutable cache configuration.
    Fresh discovery always stages a fresh directory, avoiding mutable cache indexes.
    Call again with the returned receipt before consuming an existing candidate.
    """
    result = json.loads(json.dumps(target))
    source = result["source"]
    commit = source.get("commit")
    if not _trusted(source.get("repository")) or not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        raise DiscoveryError("Candidate requires a trusted immutable source")
    cache = cache.absolute()
    if cache.is_symlink() or cache.resolve() != cache:
        raise DiscoveryError("Candidate cache must be a canonical directory")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.stat().st_uid != os.getuid() or cache.stat().st_mode & 0o077:
        raise DiscoveryError("Candidate cache must be private and owned by the current user")
    existing = result.get("environment")
    root = Path(existing) if existing else Path(tempfile.mkdtemp(prefix=commit + "-", dir=cache))
    if root.parent != cache or root.is_symlink() or root.resolve() != root:
        raise DiscoveryError("Candidate path escaped its private cache")
    if existing:
        if not result.get("artifact_digest") or _content_digest(root) != result["artifact_digest"]:
            raise DiscoveryError("Candidate content changed since discovery")
    else:
        try:
            _git("init", "--quiet", "--template=", str(root), cwd=cache)
            _git("fetch", "--quiet", "--depth=1", UPSTREAM, commit, cwd=root)
            _git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=root)
        except BaseException:
            shutil.rmtree(root)
            raise
    if (root / ".git").is_symlink() or not (root / ".git").is_dir():
        raise DiscoveryError("Candidate Git metadata is invalid")
    try:
        head = root / ".git/HEAD"
        if not stat.S_ISREG(head.lstat().st_mode) or head.stat().st_nlink != 1 or head.read_bytes() != (commit + "\n").encode():
            raise DiscoveryError("Candidate commit changed since discovery")
    except OSError as exc:
        raise DiscoveryError("Candidate Git metadata is invalid") from exc
    if not existing:
        if _git("rev-parse", "HEAD", cwd=root) != commit:
            raise DiscoveryError("Candidate commit changed since discovery")
        if _git("status", "--porcelain", "--untracked-files=all", "--ignored", cwd=root):
            raise DiscoveryError("Candidate checkout contains unreviewed changes")
    try:
        project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
        if project["name"] != "dkify" or not isinstance(project["version"], str) or not project["version"]:
            raise ValueError("wrong project")
    except (OSError, ValueError, KeyError) as exc:
        raise DiscoveryError("Candidate dkify metadata is unavailable") from exc
    result["source"]["version"] = project["version"]
    result["environment"], result["artifact_digest"] = str(root), _content_digest(root)
    return result, root


def _uv_source(requirement: dict) -> tuple[str, str | None]:
    url = requirement.get("git", "")
    if url.startswith("git+"):
        url = url[4:]
    parts = urlsplit(url)
    if not _trusted(parts._replace(query="", fragment="").geturl()):
        raise DiscoveryError("uv requirement does not identify trusted dkify source")
    query = parse_qs(parts.query)
    commits = [value for value in [parts.fragment, *query.get("rev", [])] if COMMIT.fullmatch(value)]
    if len(set(commits)) != 1:
        raise DiscoveryError("uv requirement lacks one immutable source commit")
    ref = next(iter(query.get("branch", query.get("tag", query.get("rev", [])))), None)
    return commits[0], ref


def installed_receipt(environment: Path | None = None, executable: Path | None = None,
                      distribution=None) -> dict:
    """Inspect this process's installation, or explicit test/installer metadata. No child execution.

    Unknown/contradictory evidence remains null with a redacted explanation. Even proven uv
    provenance does not prove that the old tool can be reconstructed; preparation must do that.
    """
    result = receipt()
    environment = (environment or Path(sys.prefix)).resolve()
    executable = executable or (Path(found) if (found := shutil.which("dkify")) else None)
    result.update(environment=str(environment), executable=str(executable.absolute()) if executable else None)
    try:
        dist = distribution or importlib.metadata.distribution("dkify")
        result["source"]["version"] = dist.version
        package = Path(dist.locate_file("dkify"))
        if not package.resolve().is_relative_to(environment):
            result["method"] = "checkout"
            raise DiscoveryError("Running package is outside the installed tool environment")
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
        if direct.get("dir_info", {}).get("editable"):
            result["method"] = "editable"
            raise DiscoveryError("Editable installations require manual upgrade")
        stamp = json.loads((package / "_build.json").read_text()) if (package / "_build.json").exists() else {}
        uv_path = environment / "uv-receipt.toml"
        if not uv_path.is_file():
            result["method"] = "pip"
            raise DiscoveryError("No uv tool receipt; automatic replacement is unsupported")
        uv = tomllib.loads(uv_path.read_text())["tool"]
        if not (environment / "pyvenv.cfg").is_file() or not (environment / "bin/python").exists():
            raise DiscoveryError("uv tool environment is incomplete")
        launcher = environment / "bin/dkify"
        if (not executable or not launcher.is_file() or not launcher.resolve().is_relative_to(environment)
                or executable.resolve() != launcher.resolve()):
            raise DiscoveryError("PATH entrypoint does not belong to the inspected uv tool")
        entries = [entry for entry in uv.get("entrypoints", []) if entry.get("name") == "dkify"]
        if len(entries) != 1 or Path(entries[0]["install-path"]).absolute() != executable.absolute():
            raise DiscoveryError("uv entrypoint receipt disagrees with the active launcher")
        requirements = [req for req in uv.get("requirements", []) if req.get("name") == "dkify"]
        if len(requirements) != 1:
            raise DiscoveryError("uv receipt lacks one dkify requirement")
        req = requirements[0]
        vcs = direct.get("vcs_info", {})
        commit, ref = None, None
        if "git" in req:
            commit, ref = _uv_source(req)
            if (not _trusted(direct.get("url")) or vcs.get("vcs") != "git"
                    or vcs.get("commit_id") != commit):
                raise DiscoveryError("Package and uv Git provenance disagree")
        elif stamp.get("repository") and _trusted(stamp["repository"]):
            commit, ref = stamp.get("sha"), stamp.get("ref")
            location = urlsplit(direct.get("url", ""))
            if (location.scheme != "file" or location.netloc or vcs
                    or not Path(req.get("directory", "")).is_absolute()
                    or req.get("directory") != unquote(location.path)):
                raise DiscoveryError("Package and uv directory provenance disagree")
        if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
            raise DiscoveryError("Installed immutable source provenance is unavailable")
        if stamp and (stamp.get("sha") != commit or stamp.get("repository", UPSTREAM) not in (UPSTREAM, UPSTREAM + ".git")):
            raise DiscoveryError("Build stamp contradicts installed provenance")
        result["method"] = "uv-tool"
        result["source"].update(repository=UPSTREAM, requested_ref=ref, commit=commit)
        cfg = dict(line.split(" = ", 1) for line in (environment / "pyvenv.cfg").read_text().splitlines() if " = " in line)
        result["python_version"] = cfg.get("version_info", cfg.get("version"))
        result["uv_version"] = cfg.get("uv")
        result["reconstruction"]["interpreter"] = str((environment / "bin/python").resolve())
    except (DiscoveryError, OSError, ValueError, KeyError, TypeError, AttributeError, importlib.metadata.PackageNotFoundError) as exc:
        message = str(exc) if isinstance(exc, DiscoveryError) else "Installation metadata is missing or malformed"
        result["source"].update(repository=None, requested_ref=None, commit=None)
        result["reconstruction"]["evidence"].append(message)
    return result


def update_available(current: dict, target: dict) -> bool | None:
    """Unknown is not current; same semantic version with a different SHA is an update."""
    old, new = current["source"], target["source"]
    if not old.get("commit") or not new.get("commit") or old.get("repository") != new.get("repository"):
        return None
    return old["commit"] != new["commit"]
