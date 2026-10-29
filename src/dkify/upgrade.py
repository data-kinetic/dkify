"""Reviewed upgrades; receipts describe evidence, never activation permission."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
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

    def __init__(self, message, code='upgrade.source-unavailable'):
        super().__init__(message)
        self.code = code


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


def _content_digest(root: Path, *, exclude: tuple[str, ...] = (), bytecode: bool = False,
                    allow_hardlinks: bool = False, overlay: dict | None = None) -> str:
    if root.is_symlink() or not root.is_dir():
        raise DiscoveryError("Content root is not a regular directory")
    digest = hashlib.sha256(str(root.stat().st_mode & 0o7777).encode() + b"\0")
    overlay = {path: value for path, value in (overlay or {}).items() if path.is_relative_to(root)}
    for item in sorted(set(root.rglob("*")) | overlay.keys()):
        rel = item.relative_to(root)
        if item in overlay:
            value = overlay[item]
            if value is not None:
                digest.update(b"f" + str(rel).encode() + b"\0" + str(value[1]).encode() + b"\0")
                digest.update(hashlib.sha256(value[0]).digest())
            continue
        if rel.parts[0] in exclude or bytecode and ("__pycache__" in rel.parts or item.suffix == ".pyc"):
            continue
        if item.is_symlink():
            raise DiscoveryError("Candidate contains a symlink; manual source review is required")
        if not item.is_dir() and not item.is_file():
            raise DiscoveryError("Candidate contains an unsupported file")
        digest.update(("d" if item.is_dir() else "f").encode() + str(rel).encode()
                      + b"\0" + str(item.stat().st_mode & 0o7777).encode() + b"\0")
        if item.is_file():
            if item.stat().st_nlink != 1 and not allow_hardlinks:
                raise DiscoveryError("Candidate contains a linked file")
            digest.update(hashlib.sha256(item.read_bytes()).digest())
    return "sha256:" + digest.hexdigest()


def share_digest(root: Path, *, packaged: bool = False) -> str:
    """Stable share bytes/modes, excluding its receipt and reserved mutable entry cache."""
    from dkify.paths import SHARE_RECEIPT

    return _content_digest(root, exclude=(SHARE_RECEIPT, "entries"), bytecode=True, allow_hardlinks=packaged)


def legacy_share_receipt(root: Path, packaged: Path, installed: dict) -> dict | None:
    """Prove VERSION-only legacy ownership from the still-installed package; never adopt or write it."""
    from dkify.paths import SHARE_RECEIPT

    source = installed["source"]
    if (installed["method"] != "uv-tool" or not _trusted(source.get("repository"))
            or not COMMIT.fullmatch(source.get("commit") or "")
            or not packaged.resolve().is_relative_to(Path(installed["environment"]).resolve())
            or (root / SHARE_RECEIPT).exists() or (root / SHARE_RECEIPT).is_symlink()):
        return None
    try:
        excluded = (SHARE_RECEIPT, "entries", "VERSION")
        if ((root / "VERSION").read_text().strip() == source["version"]
                and _content_digest(packaged.parent, bytecode=True, allow_hardlinks=True) == installed["artifact_digest"]
                and _content_digest(root, exclude=excluded, bytecode=True) == _content_digest(packaged, exclude=excluded, bytecode=True, allow_hardlinks=True)):
            return {"schema": "dk.share.v1", "version": source["version"], "commit": source["commit"],
                    "repository": source["repository"], "content_digest": share_digest(root)}
    except (OSError, DiscoveryError):
        pass
    return None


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
    import importlib.metadata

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
        from dkify import build_receipt, paths

        stamp = build_receipt(package)
        if stamp == {}:
            raise DiscoveryError("Build stamp is malformed")
        stamp = stamp or {}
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
        elif "path" in req:
            from dkify.upgrade_bootstrap import retained_source, read_private

            wheel = Path(req['path'])
            evidence = wheel.parent.parent / 'evidence.json'
            retained = retained_source(evidence, package.parent, req, direct)
            journal = Journal(evidence.parent.parent)
            if (evidence != journal.directory / 'recovery/evidence.json' or
                    retained['source'] not in (journal.plan['current']['source'], journal.plan['target']['source'])):
                raise DiscoveryError('Retained source is not bound to its reviewed journal')
            commit, ref = retained['source']['commit'], retained['source']['requested_ref']
        elif stamp.get("repository") and _trusted(stamp["repository"]):
            commit, ref = stamp.get("sha"), stamp.get("ref")
            location = urlsplit(direct.get("url", ""))
            if (location.scheme != "file" or location.netloc or vcs
                    or not Path(req.get("directory", "")).is_absolute()
                    or req.get("directory") != unquote(location.path)
                    or str(Path(req["directory"]).resolve()) != req["directory"]):
                raise DiscoveryError("Package and uv directory provenance disagree")
        if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
            raise DiscoveryError("Installed immutable source provenance is unavailable")
        if stamp and (stamp.get("sha") != commit or stamp.get("repository", UPSTREAM) not in (UPSTREAM, UPSTREAM + ".git")):
            raise DiscoveryError("Build stamp contradicts installed provenance")
        result["artifact_digest"] = _content_digest(package, bytecode=True, allow_hardlinks=True)
        share = paths.share_receipt(paths.central_share())
        try:
            owned_share = share and share["content_digest"] == share_digest(paths.central_share())
        except (DiscoveryError, OSError):
            owned_share = False
        if owned_share:
            result["share"] = {key: share[key] for key in result["share"]}
        else:
            result["reconstruction"]["evidence"].append("Central share ownership is unavailable or modified; manual review required")
        result["method"] = "uv-tool"
        result["source"].update(repository=UPSTREAM, requested_ref=ref, commit=commit)
        cfg = dict(line.split(" = ", 1) for line in (environment / "pyvenv.cfg").read_text().splitlines() if " = " in line)
        result["python_version"] = cfg.get("version_info", cfg.get("version"))
        result["uv_version"] = cfg.get("uv")
        result["reconstruction"]["interpreter"] = str((environment / "bin/python").resolve())
        try:
            result['reconstruction']['evidence'].append('runtime-inputs:' + _json(runtime_inputs(result)))
        except (OSError, ValueError, TypeError):
            result['reconstruction']['evidence'].append('Runtime dependency/executable inputs unavailable; activation requires review')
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


# Versioned, data-only pure preview. CLI selection/consent and mutations are separate callers.
PREVIEW_PROTOCOL = "dk.upgrade.preview.v1"


def _finding(code, root, what, *, key=None, path=None, severity="warning") -> dict:
    from dkify.doctor import Finding

    return Finding(code, severity, what, "Review this finding before activation; rerun assessment after resolving it",
                   root=str(root) if root else None, scope="project" if root else "machine", key=key, path=path).as_dict()


def _safe(path: Path, *, tree=False) -> None:
    """Validate ancestors before opening any input, including broken links and hard links."""
    for item in (*reversed(path.parents), path):
        try:
            mode = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode.st_mode) or not (stat.S_ISDIR(mode.st_mode) or stat.S_ISREG(mode.st_mode)):
            raise DiscoveryError("Linked or special preview input requires manual review")
        if stat.S_ISREG(mode.st_mode) and mode.st_mode & 0o7000:
            raise DiscoveryError("Special file modes require manual review")
        if stat.S_ISREG(mode.st_mode) and mode.st_nlink != 1:
            raise DiscoveryError("Hard-linked preview input requires manual review")
    if tree and path.is_dir():
        for child in path.iterdir():
            _safe(child, tree=True)


def _relative(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or any(c in rel for c in "\\:\x00") or any(p in ("", ".", "..") for p in rel.split("/")):
        raise DiscoveryError("Invalid relative ownership path")
    path = root / rel
    _safe(path)
    return path


def fingerprint(path: Path, value: tuple[bytes, int] | None = None, *, proposed=False) -> dict:
    _safe(path)
    if not proposed and path.is_dir():
        _safe(path, tree=True)
        return {"identity": str(path), "state": "directory", "digest": _content_digest(path),
                "mode": f"0{path.stat().st_mode & 0o777:03o}"}
    if not proposed:
        value = (path.read_bytes(), path.stat().st_mode & 0o777) if path.is_file() else None
    return {"identity": str(path), "state": "file" if value is not None else "absent",
            "digest": "sha256:" + hashlib.sha256(value[0]).hexdigest() if value is not None else None,
            "mode": f"0{value[1]:03o}" if value is not None else None}


def _git_metadata(root: Path) -> Path:
    if not root.is_absolute():
        raise DiscoveryError("Project root must be absolute")
    _safe(root)
    dot = root / ".git"
    _safe(dot)
    gitdir = dot
    if dot.is_file():
        pointer = dot.read_text().strip()
        if not pointer.startswith("gitdir: "):
            raise DiscoveryError("Malformed Git pointer")
        gitdir = (root / pointer[8:]).absolute()
    _safe(gitdir, tree=True)
    common = gitdir / "commondir"
    common = (gitdir / common.read_text().strip()).absolute() if common.is_file() else gitdir
    _safe(common, tree=True)
    return common.resolve()


def _read_git(root: Path, *args: str) -> str:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_CONFIG_SYSTEM=os.devnull)
    code, out, _, timed = proc.run(["git", "-c", "core.fsmonitor=false", "-c", "protocol.allow=never", "-c", "core.hooksPath=" + os.devnull, *args],
                                  cwd=root, env=env, timeout=30, watchdog=False)
    if code or timed:
        raise DiscoveryError("Repository metadata could not be assessed")
    return out.decode("utf-8")


def _activity(root: Path) -> bool:
    runs = root / ".dk/runs"
    _safe(runs)
    current = runs / "current"
    _safe(current, tree=True)
    # Every extant task pointer means active work; corrupt evidence is equally blocking.
    if current.exists() and not current.is_dir():
        return True
    if current.is_dir():
        for item in current.iterdir():
            if not re.fullmatch(r"T\d+(?:[A-Za-z]\w*)?\.reported", item.name) or not item.is_file():
                return True
            try:
                report = json.loads(item.read_text())
            except ValueError:
                return True
            if (not isinstance(report, dict) or report.get("schema") != "dk.task-attempt.v1"
                    or report.get("task") != item.stem or not report.get("feature") or not report.get("run_id")
                    or report.get("outcome") not in ("done", "merged", "abandoned")):
                return True
    if runs.is_dir():
        for directory in runs.iterdir():
            _safe(directory)
            if not directory.is_dir():
                continue
            manifest = directory / "swarm.json"
            _safe(manifest)
            if manifest.exists() and not manifest.is_file():
                return True
            if manifest.is_file():
                try:
                    row = json.loads(manifest.read_text())
                except ValueError:
                    return True
                if not isinstance(row, dict) or row.get("schema") != "dk.swarm-run.v1" or row.get("status") not in ("merged", "aborted"):
                    return True
    return False


def inventory() -> list[dict]:
    """Registry-only roots plus Git-known worktrees; retain offline entries and canonical aliases."""
    from dkify import paths, scaffold

    _safe(paths.dk_home() / "projects.txt")
    roots = {}
    for spelling in scaffold.registered_projects():
        if not spelling.is_absolute():
            raise DiscoveryError("Registry contains a relative project path")
        root = str(spelling.resolve())
        roots.setdefault(root, []).append(str(spelling))
    result, pending = [], list(roots)
    for name in pending:
        root = Path(name)
        row = {"root": name, "registry_spellings": sorted(roots.get(name, [])), "registered": name in roots,
               "common_dir": None, "worktree": None, "reachable": root.is_dir(), "format": "unknown",
               "active_work": False, "ownership_valid": False, "configured_agents": [], "available_agents": [],
               "dirty_paths": [], "settings": [], "findings": []}
        try:
            _safe(root)
            if not root.is_dir():
                raise OSError("unreachable")
            dot = root / ".git"
            common = str(_git_metadata(root))
            row["common_dir"] = common
            row["worktree"] = "scratch" if scaffold._scratch(root) else "linked" if dot.is_file() else "main"
            for field in _read_git(root, "worktree", "list", "--porcelain", "-z").split("\0"):
                if field.startswith("worktree "):
                    child = str(Path(field[9:]).resolve())
                    if child not in pending:
                        pending.append(child)
            row["active_work"] = _activity(root)
        except (DiscoveryError, OSError, ValueError):
            row["active_work"] = row["reachable"]  # malformed local evidence blocks; offline roots require acknowledgement
            row["findings"].append(_finding("upgrade.unreachable-project", root, "Registration or activity evidence is unavailable"))
        if row["active_work"]:
            row["findings"].append(_finding("upgrade.active-work", root, "Active or unknown work blocks shared activation", severity="error"))
        result.append(row)
    return sorted(result, key=lambda row: row["root"])


def dirty_paths(root: Path) -> list[str]:
    """Compare raw index/tree blobs without status, clean filters, index refresh or external diff."""
    _git_metadata(root)
    index, tree, dirty = {}, {}, set()
    for field in _read_git(root, "ls-files", "--stage", "-z").split("\0"):
        if not field:
            continue
        meta, rel = field.split("\t", 1)
        mode, digest, stage = meta.split()
        _relative(root, rel)
        index[rel] = (mode, digest)
        if stage != "0":
            dirty.add(rel)
    for field in _read_git(root, "ls-tree", "-rz", "HEAD").split("\0"):
        if field:
            meta, rel = field.split("\t", 1)
            mode, _, digest = meta.split()
            _relative(root, rel)
            tree[rel] = (mode, digest)
    for rel in index.keys() | tree.keys():
        path = _relative(root, rel)
        if index.get(rel) != tree.get(rel) or not path.is_file():
            dirty.add(rel)
            continue
        data = path.read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        if index[rel] != (mode, digest):
            dirty.add(rel)
    return sorted(dirty)


def _inputs(root: Path | None) -> list[Path]:
    from dkify import config, gitsrc, lock, paths, scaffold

    if root is not None:
        _git_metadata(root)
    inputs = [path for _, path in config.layer_files(root)]
    inputs += [paths.dk_home() / "overrides"]
    if root is not None:
        inputs += [root / rel for rel in (".dk/config.toml", ".dk/config.local.toml", ".dk/.sync.json", ".dk/dkify.lock",
                   ".dk/manifest.json", ".dk/overrides", "harness", "harnesses", ".agents", ".claude", ".codex", ".omp",
                   "AGENTS.md", "CLAUDE.md", ".env.example", ".gitignore", ".gitattributes", "pyproject.toml")]
        inputs.append(config.ops_dir(root) / "locks.json")
    for path in inputs:
        _safe(path, tree=True)
    if root is not None:
        locks = config.ops_dir(root) / "locks.json"
        if locks.is_file():
            doc = json.loads(locks.read_text())
            keys = doc.get("keys") if isinstance(doc, dict) else doc
            if not isinstance(keys, list) or any(not isinstance(key, str) for key in keys):
                raise DiscoveryError("Malformed server locks")
        for name, row in lock.load(root).items():
            inputs += [gitsrc.cache_dir(name, row["sha"]), gitsrc.cache_dir(name, row["sha"]).parent / (row["sha"] + ".json")]
        record = root / scaffold.SYNC_RECORD
        if record.exists():
            doc = json.loads(record.read_text())
            if not isinstance(doc, dict) or not isinstance(doc.get("files"), dict) or not isinstance(doc.get("blocks", {}), dict):
                raise DiscoveryError("Malformed ownership record")
            for rel, value in doc["files"].items():
                inputs.append(_relative(root, rel))
                if not isinstance(value, dict) or not re.fullmatch("[0-9a-f]{64}", str(value.get("sha256", ""))):
                    raise DiscoveryError("Malformed ownership hash")
            for rel, value in doc.get("blocks", {}).items():
                _relative(root, rel)
                if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
                    raise DiscoveryError("Malformed block hash")
    for path in inputs:
        _safe(path, tree=True)
    return sorted(set(inputs))


def preview_v1(request: dict) -> dict:
    """Target-owned API, run in a fresh process; no gates, provider execution, cache fetch or writes."""
    import contextlib
    import io
    from dkify import config, emit, paths, scaffold

    root = Path(request["root"]) if request.get("root") else None
    result = {"protocol": PREVIEW_PROTOCOL, "supported": True, "settings": [], "layer_settings": [], "values": {}, "choices": {},
              "actions": [], "images": {}, "input_fingerprints": [], "findings": [], "ownership_valid": False,
              "configured_agents": [], "available_agents": [], "format": "unknown", "dirty_paths": []}
    result["findings"].append(_finding("upgrade.validation-failed", root,
        "Executable doctor checks, CI/model checks and configured gates were omitted; validation remains required", severity="info"))
    state, central = (emit.JSON, emit._project), paths._CENTRAL_OK.copy()
    emit.JSON, emit._project = True, None
    paths._CENTRAL_OK[paths.central_share()] = False  # a same-version old share is not the candidate's source
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            inputs = _inputs(root)
            result["input_fingerprints"] = [fingerprint(path) for path in inputs]
            review = config.review(root, request.get("previous"))
            for key in ("settings", "layer_settings", "values", "choices"):
                result[key] = review[key]
            for key in review["invalid"]:
                result["findings"].append(_finding("doctor.config-invalid", root, "Unsupported setting value", key=key, severity="error"))
            for key in review["rejected"]:
                result["findings"].append(_finding("doctor.config-locked", root, "Server lock overrides an explicit setting", key=key))
            for key in sorted({row["key"] for row in review["settings"] + review["layer_settings"]
                               if row["classification"] in ("unknown-review", "deprecated-review")} |
                              {key for key, value in review["values"].items() if not value["known"]}):
                result["findings"].append(_finding("doctor.config-unknown", root, "Setting needs target compatibility review", key=key))
            if review["invalid"]:
                return result
            agents = config.load(root)[0].get("agents", [])
            result["configured_agents"] = agents
            result["available_agents"] = [agent for agent in config.CHOICES["agents"] if shutil.which(agent)]
            for agent in agents:
                if agent not in result["available_agents"]:
                    result["findings"].append(_finding("doctor.agent-missing", root, f"Configured {agent} binary is unavailable"))
            if root is not None and "codex" in agents:
                result["findings"].append(_finding("doctor.hook-trust-required", root, "Codex hook trust requires user verification", path=".codex/hooks.json"))
            if root is None:
                return result
            if paths.live_3x(root) or not (root / ".dk/config.toml").is_file():
                result["format"] = "legacy-yaml" if paths.live_3x(root) else "unknown"
                result["findings"].append(_finding("upgrade.unsupported-format", root, "Unsupported format; follow UPGRADING.md and the archived 3.x bridge, or migrate manually"))
                return result
            result["format"] = "modern-toml"
            result["dirty_paths"] = dirty_paths(root)
            git_state = [_read_git(root, *args) for args in (("ls-files", "--stage", "-z"), ("ls-tree", "-rz", "HEAD"), ("rev-parse", "HEAD"))]
            result["input_fingerprints"].append({"identity": str(root) + "#git-state", "state": "runtime",
                "digest": "sha256:" + hashlib.sha256(_json(git_state).encode()).hexdigest(), "mode": None})
            capture, report = _Capture(root), {}
            capture.strict_upgrade = True
            capture.manual = set(result['dirty_paths'])
            capture.proven = request.get('proven', {})
            scaffold._sync(root, check=True, force=False, tx=capture, quiet=True, listed=False, hydrate=False, preview=report)
            for rel in report.get("refused", []):
                result["findings"].append(_finding("upgrade.ownership-conflict", root, "Edited or foreign managed content is preserved", path=rel))
            if report.get("blocked"):
                result["findings"].append(_finding("doctor.sync-unchecked", root, "Pinned render inputs are missing or invalid: " + (", ".join(report.get("missing", [])) or "review harness/plugin caches")))
                return result
            old_record = scaffold._load_record(root)
            old_files = old_record.get("files", {})
            capture.generated = set(old_files) | set(report["record"]["files"])
            for action in capture.actions():
                if action['kind'] == 'manual' and action['path'] in old_files:
                    report['record']['files'][action['path']] = old_files[action['path']]
                if action['kind'] == 'manual' and action['path'] == 'AGENTS.md':
                    report['record']['blocks'] = old_record.get('blocks', {}).copy()
            capture.write(scaffold.SYNC_RECORD, json.dumps(report["record"], indent=2, sort_keys=True) + "\n")
            result["ownership_valid"] = not report.get("refused")
            capture.generated.add(scaffold.SYNC_RECORD)
            result["actions"] = capture.actions()
            result["images"] = {rel: [value[0].hex(), value[1]] if value is not None else None
                                for rel, value in capture.final.items()}
    except (DiscoveryError, config.ConfigError, OSError, ValueError, KeyError, TypeError):
        result["findings"].append(_finding("upgrade.ownership-conflict", root, "Preview inputs are malformed, linked or inaccessible; manual review required"))
        result["actions"] = []
    finally:
        emit.JSON, emit._project = state
        paths._CENTRAL_OK.clear()
        paths._CENTRAL_OK.update(central)
    return result


from dkify.scaffold import Transaction


class _Capture(Transaction):
    """Virtual final images collapse delete/write cycles without touching the filesystem."""

    def __init__(self, root):
        super().__init__(root, dry_run=True)
        self.final = {}
        self.generated = set()
        mask = os.umask(0o077)
        os.umask(mask)
        self.new_mode = 0o666 & ~mask

    def validate(self, rel):
        _relative(self.root, rel)

    def write(self, rel, content, action="write"):
        path = _relative(self.root, rel)
        data = content.encode() if isinstance(content, str) else content
        mode = path.stat().st_mode & 0o777 if path.exists() else self.new_mode
        self.final[rel] = (data, mode)
        self._note(action if path.exists() else "create", rel)

    def delete(self, rel):
        _relative(self.root, rel)
        self.final[rel] = None
        self._note("delete", rel)

    def actions(self):
        result = []
        for rel, value in sorted(self.final.items()):
            path = _relative(self.root, rel)
            before, after = fingerprint(path), fingerprint(path, value, proposed=True)
            if before == after:
                continue
            owned = rel in self.generated and (rel == ".dk/.sync.json" or rel.split("/")[0] in (".agents", ".claude", ".codex", ".omp", ".cursor"))
            owned |= rel == "AGENTS.md"
            manual = getattr(self, "strict_upgrade", False) and (not owned or rel in getattr(self, "manual", set()))
            result.append({"id": hashlib.sha256((str(self.root) + "\0" + rel).encode()).hexdigest(),
                           "scope": "project", "root": str(self.root), "surface": "project-file", "path": rel,
                           "destination": None, "kind": "manual" if manual else "write" if value is not None else "quarantine",
                           "ownership": "generated-hash" if rel in self.generated else "managed-block-hash" if rel == "AGENTS.md" else "user-owned-review",
                           "before": before, "after": after, "migration_id": "sync.preview.v1",
                           "reason": "Preserve for manual ownership review" if manual else "Modern TOML owned output; reversible target sync",
                           "backup_required": before["state"] == "file", "validation_ids": ["sync", "doctor"], "depends_on": []})
        if getattr(self, "strict_upgrade", False):
            files = [a['id'] for a in result if a['kind'] != 'manual' and a['path'] != '.dk/.sync.json']
            for action in result:
                if action['kind'] != 'manual':
                    action['depends_on'] = ['shared-runtime', 'machine-share', 'machine-shim'] + (files if action['path'] == '.dk/.sync.json' else [])
        return result


def target_preview(target: dict, root: Path | None, previous: dict | None = None, *, proven=None) -> dict:
    """Execute only the immutable candidate's v1 protocol; absent protocol is unsupported."""
    source = Path(target["environment"])
    _safe(source)
    identity = target.get("source", {})
    if not _trusted(identity.get("repository")) or not COMMIT.fullmatch(identity.get("commit") or ""):
        raise DiscoveryError("Target preview requires trusted immutable provenance")
    if not target.get("artifact_digest") or _content_digest(source) != target["artifact_digest"]:
        raise DiscoveryError("Candidate content changed before preview")
    request = json.dumps({"root": str(root) if root else None, "previous": previous, "proven": proven or {}})
    bootstrap = """import sys, json, importlib
sys.path.insert(0, sys.argv[1])
sys.path.insert(1, sys.argv[3])
module = importlib.import_module('dkify.upgrade')
preview = getattr(module, 'preview_v1', None)
result = preview(json.loads(sys.argv[2])) if preview else {'supported': False}
print(json.dumps(result))
"""
    env = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "DKIFY_", "GIT_"))}
    from dkify import paths

    env.update(DKIFY_HOME=str(paths.dk_home()), DKIFY_NO_EVENTS="1")
    code, out, _, timed = proc.run([sys.executable, "-I", "-B", "-c", bootstrap, str(source / "src"), request, str(Path(__file__).parent.parent)],
                                  cwd=source, env=env, timeout=120)
    if code or timed:
        return {"supported": False, "findings": [_finding("upgrade.unsupported-format", root, "Target pure preview API unavailable or failed")]}
    try:
        result = json.loads(out)
    except ValueError as exc:
        raise DiscoveryError("Target preview returned invalid protocol data") from exc
    if result.get("protocol") != PREVIEW_PROTOCOL:
        return {"supported": False, "findings": [_finding("upgrade.unsupported-format", root, "Target does not support pure preview v1")]}
    if _content_digest(source) != target["artifact_digest"]:
        raise DiscoveryError("Candidate content changed during preview")
    return result


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def canonical_payload(plan: dict) -> str:
    """The v1 review identity: all arrays are sets; duplicates are invalid."""
    def normalize(value):
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            items = sorted((_json(normalize(item)) for item in value))
            if len(items) != len(set(items)):
                raise DiscoveryError("Duplicate plan array entry")
            return [json.loads(item) for item in items]
        return value

    payload = json.loads(_json(plan))
    for key in ('plan_id', 'created_at', 'planner_version', 'action_digest'):
        payload.pop(key, None)
    for key in ('current', 'target'):
        payload[key].pop('created_at', None)
    return _json(normalize(payload))


def action_digest(plan: dict) -> str:
    return 'sha256:' + hashlib.sha256(canonical_payload(plan).encode()).hexdigest()


def _private_parent(path: Path) -> None:
    _safe(path)
    for parent in path.parents:
        if parent.exists():
            mode = parent.stat()
            if mode.st_uid not in (0, os.getuid()) or (mode.st_mode & 0o022 and not mode.st_mode & stat.S_ISVTX):
                raise DiscoveryError("Artifact ancestry is not trusted")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.stat().st_uid != os.getuid() or path.parent.stat().st_mode & 0o077:
        raise DiscoveryError("Artifact directory must be private (0700)")


def _write_private(path: Path, document: dict) -> None:
    """Publish a complete new private artifact; never overwrite an existing handle."""
    _private_parent(path)
    if path.exists():
        raise DiscoveryError("Artifact already exists; choose a new path")
    with tempfile.TemporaryDirectory(prefix='.upgrade-', dir=path.parent) as directory:
        staging = Path(directory)
        Transaction(staging).write('artifact.json', _json(document) + '\n')
        complete = staging / 'artifact.json'
        complete.chmod(0o600)
        with complete.open('rb') as stream:
            os.fsync(stream.fileno())
        _safe(path)
        # Atomic no-clobber publication; the complete inode is private before exposure.
        os.link(complete, path)


def discover(ref: str) -> tuple[dict, dict]:
    """Resolve once, then reuse only a content-verified immutable source cache."""
    from dkify import paths

    target = resolve_target(ref)
    cache = paths.dk_home() / 'cache/upgrade'
    index = cache / (target['source']['commit'] + '.json')
    _private_parent(index)
    if index.exists():
        _safe(index)
        if index.stat().st_uid != os.getuid() or index.stat().st_mode & 0o077:
            raise DiscoveryError("Cached receipt must be private")
        saved = json.loads(index.read_text())
        if (set(saved) != set(receipt()) or saved['schema'] != 'dk.upgrade.install.v1'
                or saved['source']['repository'] != UPSTREAM
                or saved['source']['commit'] != target['source']['commit']):
            raise DiscoveryError("Cached source receipt is invalid")
        target.update(environment=saved['environment'], artifact_digest=saved['artifact_digest'])
        target, _ = stage_target(target, cache)
    else:
        target, _ = stage_target(target, cache)
        _write_private(index, target)
    return installed_receipt(), target


def build_plan(current: dict, target: dict, selectors: list[str], select_all: bool = False, *, proven=None) -> dict:
    """Assess with target code, binding full reviewed scope without authorizing writes."""
    from dkify import __version__, paths

    rows = inventory()
    registered = {row['root'] for row in rows if row['registered']}
    selected = [str(Path(name).resolve()) for name in selectors]
    if len(set(selected)) != len(selected) or not set(selected) <= registered:
        raise DiscoveryError("Project selectors must be unique registered canonical roots")
    findings, actions, inputs, choices, layers = [], [], {}, {}, {}
    def assess(root):
        baseline = preview_v1({'root': str(root) if root else None})
        assessment = target_preview(target, root, baseline.get('values'), proven=(proven or {}).get(str(root), {}))
        if not assessment.get('supported'):
            raise DiscoveryError("Target pure preview protocol is unavailable; manual upgrade required")
        if not isinstance(assessment.get('layer_settings'), list):
            assessment['findings'].append(_finding('doctor.config-unknown', root, 'Target cannot review every explicit settings layer; manual review required'))
        for item in assessment['input_fingerprints']:
            if item['identity'] in inputs and inputs[item['identity']] != item:
                raise DiscoveryError("Preview inputs changed during assessment")
            inputs[item['identity']] = item
        return assessment

    machine = assess(None)
    findings.extend(machine['findings'])
    if not current['source']['commit']:
        findings.append(_finding('upgrade.provenance-unknown', None, 'Installed immutable provenance is unavailable; manual upgrade required'))
    findings.append(_finding('upgrade.recovery-unproven', None, 'Activation is unavailable until old-runtime reconstruction and preparation are verified', severity='error'))
    for row in rows:
        if row['reachable'] and row['common_dir']:
            result = assess(Path(row['root']))
            choices[row['root']] = result['choices']
            layers[row['root']] = result.get('layer_settings')
            for key in ('settings', 'ownership_valid', 'configured_agents', 'available_agents', 'format', 'dirty_paths'):
                row[key] = result[key]
            row['findings'].extend(result['findings'])
            eligible = row['registered'] and row['format'] == 'modern-toml' and row['worktree'] != 'scratch'
            if select_all and eligible:
                selected.append(row['root'])
            if row['root'] in selected:
                if not eligible:
                    raise DiscoveryError("Selected project is not eligible for modern migration")
                if not isinstance(result.get('images'), dict):
                    raise DiscoveryError('Target has no modern migration image capability; select no projects or upgrade manually', 'upgrade.unsupported-format')
                for action in result['actions']:
                    if action['kind'] != 'manual':
                        try:
                            image = result['images'][action['path']]
                            value = (bytes.fromhex(image[0]), image[1]) if image is not None else None
                            valid = fingerprint(Path(action['after']['identity']), value, proposed=True) == action['after']
                        except (KeyError, IndexError, TypeError, ValueError):
                            valid = False
                        if not valid:
                            raise DiscoveryError('Target migration image differs from proposed action', 'upgrade.unsupported-format')
                actions.extend(result['actions'])
        elif row['root'] in selected:
            raise DiscoveryError("Selected project is unreachable or cannot be assessed")
        findings.extend(row['findings'])
    excluded = [{'root': row['root'], 'reason': 'Not selected; shared-runtime compatibility remains unverified'}
                for row in rows if row['root'] not in selected]
    for row in excluded:
        findings.append(_finding('upgrade.unreachable-project', row['root'], row['reason']))
    for root, review in [(None, machine)]:
        identity = 'machine-settings'
        image = {'identity': identity, 'state': 'runtime', 'mode': None, 'digest': None}
        actions.append({'id': identity, 'scope': 'machine', 'root': root, 'surface': 'manual-review',
            'path': None, 'destination': None, 'kind': 'manual', 'ownership': 'user-owned-review',
            'before': image, 'after': image, 'migration_id': 'settings.review.v1',
            'reason': _json({'settings': review['settings'], 'layer_settings': review.get('layer_settings'),
                             'choices': review['choices'], 'project_choices': choices, 'project_layers': layers}),
            'backup_required': False, 'validation_ids': ['config-load'], 'depends_on': []})
    def runtime_image(value):
        return {'identity': value['source']['commit'] or 'unknown-installed-runtime', 'state': 'runtime',
                'digest': value['artifact_digest'], 'mode': None}
    actions.append({'id': 'shared-runtime', 'scope': 'runtime', 'root': None, 'surface': 'tool-install',
        'path': None, 'destination': None, 'kind': 'install', 'ownership': 'installed-receipt',
        'before': runtime_image(current), 'after': runtime_image(target), 'migration_id': 'runtime.review.v1',
        'reason': 'Descriptive only; activation requires separate consent and verified recovery',
        'backup_required': True, 'validation_ids': ['doctor'], 'depends_on': []})
    for path in (paths.dk_home() / 'projects.txt', paths.central_share(), paths.dk_home() / 'bin/dkify'):
        image = fingerprint(path)
        inputs[image['identity']] = image
    actions.extend(machine_actions(current, target))
    consents = ['shared-activation', 'unverified-consumers', 'validation-commands']
    if selected:
        consents.append('selected-mutations')
    plan = {'schema': 'dk.upgrade.plan.v1', 'plan_id': target['source']['commit'],
            'created_at': datetime.now(timezone.utc).isoformat(), 'planner_version': __version__,
            'current': current, 'target': target, 'projects': rows, 'selected_roots': sorted(selected),
            'excluded_roots': excluded, 'shared_impact': {'affected_roots': [row['root'] for row in rows],
                'unknown_consumers': True, 'acknowledgement_required': True},
            'actions': actions, 'findings': list({_json(item): item for item in findings}.values()),
            'required_consents': consents, 'input_fingerprints': list(inputs.values())}
    plan['action_digest'] = action_digest(plan)
    return plan


def run(args) -> int:
    from dkify import emit

    # CLI also suppresses project logging before dispatch; preserve this for API callers.
    previous, emit._project = emit._project, None
    try:
        with proc.interruptible():
            return _run(args)
    finally:
        emit._project = previous


def _run(args) -> int:
    from dkify import emit

    try:
        if not args.plan and (args.project or args.all):
            raise DiscoveryError("Project selection requires --plan PATH")
        if args.apply or args.resume or args.rollback:
            if args.ref is not None or args.project or args.all:
                raise DiscoveryError('Mutation modes do not accept target or project selectors')
            return mutate(args)
        if args.status or args.auto:  # #916: the policy over the same reviewed mutation, not a second updater
            from dkify import forward

            if args.auto and (args.project or args.all):
                raise DiscoveryError('Auto-forward covers every registered project; it takes no selector')
            return forward.run(args.ref) if args.auto else forward.status()
        if args.yes:
            raise DiscoveryError('--yes requires a mutation mode')
        current, target = discover(args.ref or 'main')
        if not args.check and not args.plan and not emit.JSON and sys.stdin.isatty() and sys.stdout.isatty():
            from dkify import paths, upgrade_ui, upgrade_bootstrap as b
            from uuid import uuid4

            plan = upgrade_ui.review(current, target)
            if plan is None:
                emit.result({'status': 'cancelled', 'changed': False, 'cancelled': True}, 'Upgrade cancelled before mutation')
                return 0
            directory = paths.dk_home() / 'upgrades'
            b.private_directory(directory)
            args.apply = str(directory / ('review-' + uuid4().hex + '.json'))
            _write_private(Path(args.apply), plan)
            return mutate(args)  # curses has restored the terminal before consent or execve.
        available = update_available(current, target)
        if not args.plan:
            status = 'unavailable' if available is None else 'update-available' if available else 'current'
            emit.result({'mode': 'check', 'status': status, 'current': current, 'target': target,
                         'changed': False, 'update_available': available}, f"upgrade: {status} ({target['source']['version']}@{target['source']['commit']})")
            return 2 if available is None else int(available)
        plan = build_plan(current, target, args.project, args.all)
        destination = Path(args.plan).absolute()
        _write_private(destination, plan)
        unresolved = [item for item in plan['findings'] if item['severity'] != 'info']
        emit.event('upgrade.planned', f"upgrade: reviewed {len(plan['selected_roots'])} selected project(s), {len(plan['actions'])} actions; {len(unresolved)} unresolved; {plan['action_digest']}",
                   log=False, path=str(destination), action_digest=plan['action_digest'])
        for action in plan['actions']:
            emit.say(f"  {action['kind']}: {action['root'] or action['scope']} / {action['path'] or action['surface']}")
        for finding in unresolved:
            emit.say(f"  {finding['code']}: {finding['root'] or finding['scope']}: {finding['what']} — {finding['fix']}")
        code = 2 if available is None else int(bool(unresolved))
        emit.result({'mode': 'plan', 'path': str(destination), 'action_digest': plan['action_digest'],
                     'selected_roots': plan['selected_roots'], 'excluded_roots': plan['excluded_roots'],
                     'findings': plan['findings'], 'changed': False,
                     'next_actions': ['Review the private plan and resolve findings', 'Optional: dk-memory-audit']},
                    f"Private plan: {destination}; review findings before activation. Optional: dk-memory-audit")
        return code
    except (DiscoveryError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        emit.result({'status': 'unavailable', 'changed': False, 'code': getattr(exc, 'code', 'upgrade.source-unavailable'), 'reason': str(exc)},
                    'upgrade: ' + str(exc) + '; source, preview or private artifact evidence unavailable; check source access, selectors and artifact permissions')
        return 2


def register(sub) -> None:
    parser = sub.add_parser('upgrade', help='check trusted upstream or write a private nonmutating upgrade plan')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check', action='store_true', help='compare installed and trusted target identities; default on pipes/JSON, terminal defaults to review')
    modes.add_argument('--plan', metavar='PATH', help='write a new private reviewed plan; no installation or project changes')
    for mode in ('apply', 'resume', 'rollback'):
        modes.add_argument('--' + mode, metavar='PATH' if mode == 'apply' else 'RUN_ID', help=mode + ' the exact reviewed upgrade; consent required')
    modes.add_argument('--status', action='store_true', help='print the auto-forward policy: on or off, the opt-outs, '
                       'the next check, the last applied and rolled-back build; changes nothing')
    modes.add_argument('--auto', action='store_true', help='run the once-a-day auto-forward check: apply the newest '
                       'build unless opted out, a row is open, or a check already ran today')
    parser.add_argument('--yes', action='store_true', help='consent to the exact reviewed plan, including shared impact; never waive checks')
    parser.add_argument('--ref', default=None, help='trusted branch, tag or full commit (default: main)')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--project', action='append', default=[], metavar='PATH', help='select a registered project; repeat for more roots')
    selection.add_argument('--all', action='store_true', help='select eligible registered modern projects; grants no consent')
    parser.set_defaults(fn=run)


def validate_document(document: dict, kind: str) -> None:
    """Validate the packaged closed contract without importing metadata on CLI startup."""
    from dkify import paths, usage

    resolved = paths.resolve(f'data/dk.upgrade.{kind}.v1.json', None)
    if resolved is None or usage.problems(document, json.loads(resolved[1].read_text())):
        raise DiscoveryError(f'Invalid upgrade {kind} document')


def validate_plan(plan: dict) -> list[dict]:
    """Data validation only; fresh candidate assessment and consent remain caller obligations."""
    validate_document(plan, 'plan')
    if plan['action_digest'] != action_digest(plan):
        raise DiscoveryError('Changed action digest')
    projects = {row['root']: row for row in plan['projects']}
    selected = set(plan['selected_roots'])
    excluded = {row['root'] for row in plan['excluded_roots']}
    if (len(projects) != len(plan['projects']) or len(excluded) != len(plan['excluded_roots']) or
            len({image['identity'] for image in plan['input_fingerprints']}) != len(plan['input_fingerprints']) or selected & excluded or
            selected | excluded != projects.keys()):
        raise DiscoveryError('Invalid project selection')
    for root in selected:
        path = Path(root)
        _safe(path)
        if not path.is_absolute() or str(path.resolve()) != root or not projects[root]['registered']:
            raise DiscoveryError('Selected root is not canonical and registered')
    actions = {action['id']: action for action in plan['actions']}
    if len(actions) != len(plan['actions']):
        raise DiscoveryError('Duplicate action ID')
    for action in actions.values():
        migration = action['migration_id']
        expected = {'runtime.review.v1': ('runtime', 'tool-install', {'install'}),
                    'settings.review.v1': ('machine', 'manual-review', {'manual'}),
                    'share.publish.v1': ('machine', 'machine-share', {'write', 'manual'}),
                    'shim.publish.v1': ('machine', 'hook-shim', {'write', 'manual'}),
                    'sync.preview.v1': ('project', 'project-file', {'write', 'quarantine', 'manual'})}.get(migration)
        if (expected is None or (action['scope'], action['surface']) != expected[:2] or
                action['kind'] not in expected[2] or action['destination'] is not None or
                set(action['validation_ids']) - {'sync', 'doctor', 'config-load'}):
            raise DiscoveryError('Unknown upgrade action or validation')
        if action['scope'] == 'project':
            if action['root'] not in selected:
                raise DiscoveryError('Action root is not selected')
            path = _relative(Path(action['root']), action['path'])
            if (action['path'].startswith('.dk/runs/ops/') or action['path'] == '.dk/runs/ops' or
                    any(image['identity'] != str(path) for image in (action['before'], action['after']))):
                raise DiscoveryError('Action path identity is unsafe')
        elif action['root'] is not None or action['path'] is not None:
            raise DiscoveryError('Shared action must use a fixed surface')
    ordered, pending = [], dict(actions)
    while pending:
        ready = [action for action in pending.values() if set(action['depends_on']) <= {a['id'] for a in ordered}]
        if not ready:
            raise DiscoveryError('Unknown or cyclic action dependency')
        for action in ready:
            ordered.append(pending.pop(action['id']))
    return ordered


class Journal:
    """Write-ahead file primitive, not an installer or an authorization source.

    Callers hold upgrade_locks and bind fresh candidate actions, consent and activity.
    Runtime/directory publication is a separate externally verified operation.
    """
    def __init__(self, directory: Path):
        from dkify.upgrade_bootstrap import private_directory, read_private

        private_directory(directory)
        self.proven_dependencies = set()
        self.directory = directory
        self.plan = json.loads(read_private(directory / 'plan.json'))
        self.ordered = validate_plan(self.plan)
        self.run = json.loads(read_private(directory / 'run.json'))
        validate_document(self.run, 'run')
        if (self.run['action_digest'] != self.plan['action_digest'] or
                self.run['plan_id'] != self.plan['plan_id'] or self.run['run_id'] != directory.name):
            raise DiscoveryError('Journal plan identity mismatch')
        roots = [row['root'] for row in self.run['projects']]
        if len(set(roots)) != len(roots) or set(roots) != set(self.plan['selected_roots']):
            raise DiscoveryError('Journal project outcomes do not match selection')
        records = self.run['actions']
        if len({row['action_id'] for row in records}) != len(records):
            raise DiscoveryError('Duplicate journal action')
        for record in records:
            action = next((a for a in self.ordered if a['id'] == record['action_id']), None)
            if action is None or any(record[key] != action[key] for key in ('before', 'after')):
                raise DiscoveryError('Journal action mismatch')
            if record['backup_path'] is not None:
                expected = 'backups/' + hashlib.sha256(action['id'].encode()).hexdigest()
                if record['backup_path'] != expected or record['backup_digest'] != action['before']['digest']:
                    raise DiscoveryError('Journal backup identity mismatch')

    @classmethod
    def create(cls, home: Path, run_id: str, plan: dict, *, reserve_bytes=0):
        from dkify.upgrade_bootstrap import durable_json, fsync_directory, private_directory, require_space

        validate_plan(plan)
        if not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
            raise DiscoveryError('Invalid upgrade run ID')
        parent = home / 'upgrades'
        private_directory(parent)
        backup_bytes = sum(Path(a['before']['identity']).stat().st_size for a in plan['actions']
                           if a['scope'] == 'project' and a['before']['state'] == 'file')
        require_space(parent, reserve_bytes + backup_bytes + len(_json(plan).encode()) * 2)
        directory = parent / run_id
        directory.mkdir(mode=0o700)  # Exclusive reservation; never reuse an incomplete run.
        fsync_directory(parent)
        durable_json(directory / 'plan.json', plan)
        now = datetime.now(timezone.utc).isoformat()
        run = {'schema': 'dk.upgrade.run.v1', 'run_id': run_id, 'plan_id': plan['plan_id'],
               'action_digest': plan['action_digest'], 'created_at': now, 'updated_at': now,
               'state': 'planned', 'consent': None, 'runtime_status': 'unchanged',
               'preparation': {key: False for key in ('disk_space_checked', 'locks_available', 'candidate_verified',
                   'reconstruction_verified', 'before_images_verified', 'plan_revalidated')},
               'recovery': {'available': False, 'verified': False, 'receipt_path': None, 'artifacts': [],
                            'limitations': ['Runtime reconstruction has not been proven']},
               'actions': [], 'projects': [{'root': root, 'status': 'deferred', 'completed_actions': [],
                   'findings': [], 'validations': []} for root in plan['selected_roots']], 'findings': [], 'next_actions': []}
        run['preparation']['disk_space_checked'] = True
        durable_json(directory / 'run.json', run)
        return cls(directory)

    def save(self):
        from dkify.upgrade_bootstrap import durable_json

        self.run['updated_at'] = datetime.now(timezone.utc).isoformat()
        validate_document(self.run, 'run')
        durable_json(self.directory / 'run.json', self.run)

    def _file(self, approved: dict):
        action = next((a for a in self.ordered if a == approved), None)
        if (action is None or action['scope'] != 'project' or action['surface'] != 'project-file' or
                action['kind'] not in ('write', 'quarantine') or
                action['ownership'] not in ('generated-hash', 'managed-block-hash') or
                any(action[key]['state'] not in ('file', 'absent') for key in ('before', 'after')) or
                (action['before']['state'] == 'file' and not action['backup_required'])):
            raise DiscoveryError('File primitive requires an exact approved owned file action')
        return action, _relative(Path(action['root']), action['path'])

    def _record(self, action):
        return next((row for row in self.run['actions'] if row['action_id'] == action['id']), None)

    def _outcome(self, record, state):
        record['state'] = state
        record['updated_at'] = datetime.now(timezone.utc).isoformat()
        if state == 'conflict':
            self.run['state'] = 'conflict'
        self.save()
        return state

    def _backup(self, action, record):
        from dkify.upgrade_bootstrap import read_private

        if action['before']['state'] == 'absent':
            return None
        if not record['backup_path']:
            raise DiscoveryError('Missing recovery backup')
        backup = _relative(self.directory, record['backup_path'])
        if not backup.exists():
            raise DiscoveryError('Missing recovery backup')
        value = (read_private(backup), int(action['before']['mode'], 8))
        if fingerprint(Path(action['before']['identity']), value, proposed=True) != action['before']:
            raise DiscoveryError('Corrupt recovery backup')
        return value

    def _replace(self, path, expected, value):
        from dkify.upgrade_bootstrap import durable_write, fsync_directory

        def compare():
            if fingerprint(path) != expected:
                raise DiscoveryError('File changed before publication')
        compare()
        if value is None:
            if path.exists():
                path.unlink()
                fsync_directory(path.parent)
        else:
            durable_write(path, value[0], value[1], before_replace=compare)

    def apply_file(self, approved: dict, value: tuple[bytes, int] | None):
        """Caller supplies freshly trusted action and candidate bytes; no plan commands execute."""
        from dkify.upgrade_bootstrap import durable_write, private_directory

        action, path = self._file(approved)
        if fingerprint(path, value, proposed=True) != action['after']:
            raise DiscoveryError('Candidate bytes differ from reviewed postimage')
        record = self._record(action)
        current = fingerprint(path)
        if record:
            self._backup(action, record)
            if current == action['after'] and record['state'] in ('intent', 'applied', 'verified'):
                return self._outcome(record, 'verified' if record['state'] == 'verified' else 'applied')
            if current != action['before'] or record['state'] in ('applied', 'verified', 'restored', 'conflict'):
                return self._outcome(record, 'conflict')
        elif current != action['before']:
            raise DiscoveryError('Stale file preimage')
        if any(a['id'] not in self.proven_dependencies and (not self._record(a) or self._record(a)['state'] not in ('applied', 'verified'))
               for a in self.ordered if a['id'] in action['depends_on']):
            raise DiscoveryError('File dependencies are not applied')
        if record is None:
            record = {'action_id': action['id'], 'state': 'intent', 'before': action['before'], 'after': action['after'],
                      'backup_path': None, 'backup_digest': None, 'updated_at': datetime.now(timezone.utc).isoformat(),
                      'validations': []}
            if current['state'] == 'file':
                private_directory(self.directory / 'backups')
                record['backup_path'] = 'backups/' + hashlib.sha256(action['id'].encode()).hexdigest()
                record['backup_digest'] = current['digest']
                durable_write(self.directory / record['backup_path'], path.read_bytes())
                self._backup(action, record)
            self.run['actions'].append(record)
        self.save()  # Write-ahead intent, including retries after an unsuccessful journal write.
        if value is not None:
            self.parents(path)
        self._replace(path, action['before'], value)
        if fingerprint(path) != action['after']:
            return self._outcome(record, 'conflict')
        return self._outcome(record, 'applied')

    def restore_file(self, approved: dict):
        action, path = self._file(approved)
        record = self._record(action)
        if record is None:
            raise DiscoveryError('No recorded file intent')
        value = self._backup(action, record)
        if any(self._record(a) and self._record(a)['state'] != 'restored'
               for a in self.ordered if action['id'] in a['depends_on']):
            raise DiscoveryError('Restore dependent actions first')
        current = fingerprint(path)
        if current == action['before']:
            return self._outcome(record, 'restored')
        if current != action['after'] or record['state'] == 'restored':
            return self._outcome(record, 'conflict')
        self.run['state'] = 'rolling-back'
        self.save()
        self._replace(path, action['after'], value)
        return self._outcome(record, 'restored' if fingerprint(path) == action['before'] else 'conflict')

    def parents(self, path=None, *, cleanup=False):
        """Durable directory intents; ambiguous creation gaps require manual recovery."""
        from dkify.upgrade_bootstrap import durable_json, fsync_directory, read_private

        location = self.directory / 'parents.json'
        recorded = json.loads(read_private(location)) if location.exists() else {}
        allowed = {parent for a in self.ordered if a['scope'] == 'project' and a['kind'] != 'manual'
                   for parent in Path(a['before']['identity']).parents if parent.is_relative_to(a['root']) and str(parent) != a['root']}
        if any(Path(name) not in allowed for name in recorded):
            raise DiscoveryError('Invalid created-directory identity')
        for parent in sorted(allowed if path is None else set(path.parents) & allowed, key=lambda p: len(p.parts), reverse=cleanup):
            _safe(parent)
            name = str(parent)
            if name in recorded and parent.exists():
                info = parent.stat()
                if recorded[name] != [info.st_dev, info.st_ino, info.st_mode]:
                    raise DiscoveryError('Created directory changed or has unresolved intent')
            if cleanup:
                if name in recorded and parent.exists():
                    parent.rmdir()  # Never remove a directory containing foreign or pending files.
                    fsync_directory(parent.parent)
                if name in recorded:
                    del recorded[name]
                    durable_json(location, recorded)
            elif path is not None and not parent.exists():
                recorded[name] = None
                durable_json(location, recorded)
                parent.mkdir(mode=0o755)
                fsync_directory(parent.parent)
                info = parent.stat()
                recorded[name] = [info.st_dev, info.st_ino, info.st_mode]
                durable_json(location, recorded)
        return {Path(name): None for name in recorded}

    def transitions(self):
        """Verify journal state, backup and current postimage before granting preview exceptions."""
        changed = []
        for action in self.ordered:
            record = self._record(action)
            if action['scope'] != 'project' or not record:
                continue
            self._file(action)
            value = self._backup(action, record)
            current = fingerprint(Path(action['before']['identity']))
            if record['state'] in ('conflict', 'restored') or (current != action['after'] and
                    (current != action['before'] or record['state'] != 'intent')):
                raise DiscoveryError('Project journal postimage changed', 'upgrade.stale-plan')
            if current == action['after']:
                changed.append((action, value))
        return changed

    def proven_images(self):
        result = {}
        for action, _ in self.transitions():
            if action['after']['state'] == 'file':
                result.setdefault(action['root'], {})[action['path']] = action['after']['digest'].removeprefix('sha256:')
        return result

    def reconcile(self, fresh):
        """Undo only proven journal transitions in the comparison, never in the user's tree."""
        changed, overlay = {}, self.parents()
        for action, value in self.transitions():
            changed[action['id']] = action
            current = action['after']
            overlay[Path(current['identity'])] = value
            if action['path'] == '.dk/.sync.json' and value:
                removed = json.loads(value[0]).get('files', {}).keys() - json.loads(Path(current['identity']).read_bytes()).get('files', {}).keys()
                for rel in removed:
                    path = _relative(Path(action['root']), rel)
                    if not path.exists():
                        overlay.setdefault(path, None)  # An already-absent stale record entry has no file action.
        fresh_actions = {a['id']: a for a in fresh['actions']}
        for action in self.ordered:
            if action['scope'] != 'project':
                continue
            candidate = fresh_actions.get(action['id'])
            if action['id'] in changed:
                if candidate and candidate['after'] != action['after']:
                    raise DiscoveryError('Applied target output changed', 'upgrade.stale-plan')
                fresh_actions[action['id']] = action
            elif candidate and action['path'] == '.dk/.sync.json':
                if set(action['depends_on']) - set(candidate['depends_on']) <= changed.keys():
                    candidate['depends_on'] = action['depends_on']
        fresh['actions'] = list(fresh_actions.values())
        originals = {image['identity']: image for image in self.plan['input_fingerprints']}
        images = {image['identity']: image for image in fresh['input_fingerprints']}
        for path, value in overlay.items():
            if path.is_dir():
                continue
            name = str(path)
            if name in originals:
                images[name] = originals[name]
            else:
                images.pop(name, None)
        for name, original in originals.items():
            path = Path(name)
            if path.is_dir() and any(p.is_relative_to(path) for p in overlay):
                if original['state'] == 'directory':
                    images[name] = dict(fingerprint(path), digest=_content_digest(path, overlay=overlay))
                elif original['state'] == 'absent' and path in overlay and all(p in overlay and overlay[p] is None for p in path.rglob('*')):
                    images[name] = original
        fresh['input_fingerprints'] = list(images.values())
        for row in fresh['projects']:
            original = next(p for p in self.plan['projects'] if p['root'] == row['root'])
            paths = {a['path'] for a in changed.values() if a['root'] == row['root']}
            row['dirty_paths'] = sorted((set(row['dirty_paths']) - paths) | (set(original['dirty_paths']) & paths))


def migrate_projects(journal):
    """Consume target-owned images only after fresh-plan and runtime/publication proof."""
    changed = False
    for root in journal.plan['selected_roots']:
        preview = target_preview(journal.plan['target'], Path(root), proven=journal.proven_images().get(root, {}))
        if preview.get('format') != 'modern-toml' or 'images' not in preview:
            raise DiscoveryError('Target migration images unavailable')
        for action in journal.ordered:
            if action['root'] != root or action['kind'] == 'manual':
                continue
            path = Path(action['before']['identity'])
            prior = fingerprint(path)
            record = journal._record(action)
            if record and prior == action['after'] and record['state'] in ('intent', 'applied', 'verified'):
                journal._backup(action, record)
                if record['state'] == 'intent':
                    journal._outcome(record, 'applied')
                continue
            if action['path'] not in preview['images']:
                raise DiscoveryError('Target omitted reviewed migration image')
            image = preview['images'][action['path']]
            value = (bytes.fromhex(image[0]), image[1]) if image is not None else None
            if journal.apply_file(action, value) == 'conflict':
                raise DiscoveryError('Project migration conflict')
            changed |= prior != fingerprint(path)
            mutation_event(journal, 'upgrade.project-applied', action=action['id'], root=root)
        outcome = next(p for p in journal.run['projects'] if p['root'] == root)
        outcome.update(status='deferred', completed_actions=[a['id'] for a in journal.ordered
            if a['root'] == root and journal._record(a) and journal._record(a)['state'] in ('applied', 'verified')])
        journal.save()  # Execution is proven; doctor/trust validation remains a distinct task.
    return changed


def validation_v1(root: str, proven=None) -> dict:
    """Fixed installed-target proof; redact free text before it leaves the child process."""
    from dkify import doctor

    project = Path(root)
    findings = [item.as_dict() for item in doctor.collect(project, include_sync=False)]
    preview = preview_v1({'root': root, 'proven': proven or {}})
    sync = (preview.get('supported') and preview.get('format') == 'modern-toml'
            and preview.get('ownership_valid') and not preview.get('actions')
            and not any(f['code'] in ('doctor.sync-unchecked', 'upgrade.ownership-conflict',
                'doctor.config-invalid', 'upgrade.unsupported-format') for f in preview['findings']))
    if sync:
        findings = [f for f in findings if f['code'] != 'doctor.sync-unchecked']
    findings.extend(f for f in preview['findings'] if f['code'] not in
                    ('upgrade.validation-failed', 'doctor.hook-trust-required'))
    if not sync:
        findings.append(_finding('doctor.sync-drift', project, 'Pure target rendering did not prove a clean postimage'))
    for item in findings:
        digest = 'sha256:' + hashlib.sha256(_json(item).encode()).hexdigest()
        item.update(what=item['code'] + ': diagnostic retained as private digest',
                    fix='Review this diagnostic locally with dkify doctor; resolve before retrying', evidence=[digest])
    return {'findings': findings, 'validations': [
        {'id': 'doctor', 'status': 'passed', 'evidence': ['Installed target collected fixed doctor diagnostics; no configured gates ran'], 'findings': findings},
        {'id': 'sync', 'status': 'passed' if sync else 'not-run',
         'evidence': ['Installed target pure preview: zero actions and valid ownership' if sync else
                      'Agent surface freshness remains unproven'], 'findings': []}]}


def installed_validation(journal, root: str) -> dict:
    """Bind child imports and interpreter to the activated, snapshot-verified installation."""
    from dkify import paths, upgrade_bootstrap as b

    evidence = b.load_evidence(journal.directory / 'recovery/evidence.json')
    material = evidence['candidate']
    environment = Path(journal.plan['current']['environment'])
    site = installed_site(journal.plan['current'])
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'DKIFY_', 'GIT_'))}
    env.update(DKIFY_HOME=str(paths.dk_home()), DKIFY_NO_EVENTS='1')
    bootstrap = """import sys,json,contextlib,io,dkify.upgrade as u
from pathlib import Path
try:
    assert Path(u.__file__).resolve() == Path(sys.argv[1]).resolve() / 'dkify/upgrade.py'
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        result = u.validation_v1(sys.argv[2], json.loads(sys.argv[3]))
except Exception:
    raise SystemExit(1) from None
print(json.dumps(result))
"""
    def verify():
        if b.environment_image(environment, Path(journal.plan['current']['executable']).parent) != material['environment_image']:
            raise DiscoveryError('Installed validation runtime identity differs')
        b.verify_snapshot(site, material['artifacts'])
        b.probe_runtime(environment, dict(evidence, artifacts=material['artifacts']), env)
    verify()
    code, out, _, timed = proc.run([str(environment / 'bin/python'), '-I', '-B', '-c', bootstrap, str(site), root, _json(journal.proven_images().get(root, {}))],
                                   cwd=journal.directory, env=env, timeout=120)
    verify()
    if code or timed:
        raise DiscoveryError('Installed target validation did not return required proof')
    return json.loads(out)


def validate_projects(journal):
    """Keep each selected outcome explicit; missing proof never becomes verified."""
    advisory = {'doctor.ci-missing', 'doctor.ci-pin-mismatch', 'doctor.model-unpinned', 'doctor.model-escalation-flat',
        'doctor.agents-block-size', 'doctor.agents-doc-size', 'doctor.attempt-refs', 'doctor.attempt-refs-excess',
        'doctor.verify-timeout', 'doctor.verify-slow', 'doctor.nudge-budget', 'doctor.incident-fixed'}
    prerequisites = {'doctor.config-invalid', 'doctor.config-unknown', 'doctor.config-locked', 'doctor.agent-missing',
        'doctor.git-missing', 'doctor.shim-missing', 'doctor.git-project-missing', 'doctor.sync-unchecked',
        'doctor.sync-drift', 'upgrade.ownership-conflict', 'upgrade.unsupported-format', 'upgrade.validation-failed'}
    for row in journal.run['projects']:
        root = row['root']
        try:
            result = installed_validation(journal, root)
            findings, validations = result['findings'], result['validations']
            actions = [a for a in journal.ordered if a['root'] == root]
            manual = any(a['kind'] == 'manual' and not settings_preserved(journal.plan, a) for a in actions)
            postimages = all(a['kind'] == 'manual' or journal._record(a) and
                journal._record(a)['state'] in ('applied', 'verified') and
                fingerprint(Path(a['after']['identity'])) == a['after'] for a in actions)
            trust = any(f['code'] == 'doctor.hook-trust-required' for f in findings)
            blocking = [f for f in findings if f['severity'] != 'info' and f['code'] not in advisory | {'doctor.hook-trust-required'}]
            missing = not postimages or {v['id'] for v in validations if v['status'] == 'passed'} != {'doctor', 'sync'}
            failed = any(v['status'] == 'failed' for v in validations) or any(
                f['code'] not in prerequisites for f in blocking)
            status = 'failed' if failed else 'blocked' if missing or blocking else 'deferred' if manual else 'awaiting-trust' if trust else 'verified'
            for validation in validations:
                if validation['id'] == 'doctor':
                    validation['status'] = 'failed' if failed else 'not-run' if blocking else 'awaiting-trust' if trust else 'passed'
            row.update(status=status, findings=findings, validations=validations)
            if status == 'verified':
                for action in actions:
                    if (record := journal._record(action)) and record['state'] == 'applied':
                        record.update(state='verified', validations=validations)
        except (DiscoveryError, OSError, ValueError, KeyError, TypeError, RuntimeError):
            finding = _finding('upgrade.validation-failed', Path(root), 'Installed target proof unavailable; resolve inputs and resume')
            row.update(status='blocked', findings=[finding], validations=[
                {'id': name, 'status': 'not-run', 'evidence': [], 'findings': [finding]} for name in ('doctor', 'sync')])
        journal.save()


def invalidate_project_proof(journal, finding, *, restored=False):
    """Current proof cannot survive restoration or loss of shared runtime identity."""
    mutation_event(journal, 'upgrade.proof-invalidated', projects=journal.run.get('projects', []))
    for row in journal.run.get('projects', []):
        row.update(status='deferred' if restored else 'failed', findings=[*row['findings'], finding])
        for validation in row['validations']:
            validation.update(status='not-run', evidence=['Target proof invalidated; fresh installed validation required'])
    project_ids = {a['id'] for a in journal.ordered if a['scope'] == 'project'}
    for record in journal.run.get('actions', []):
        if record['action_id'] in project_ids:
            if record['state'] == 'verified':
                record['state'] = 'applied'
            for validation in record['validations']:
                validation.update(status='not-run', evidence=['Target proof invalidated; fresh installed validation required'])


def runtime_inputs(current: dict) -> dict:
    """Bind stable dependency/metadata bytes and executable identities before review."""
    from dkify import upgrade_bootstrap as b

    python = Path(current['reconstruction']['interpreter'])
    uv = Path(shutil.which('uv') or '').resolve()
    return {'environment': b.digest(_json(b.environment_image(Path(current['environment']),
                Path(current['executable']).parent)).encode()),
            'python': [str(python), b.digest(b.installed_bytes(python))],
            'uv': [str(uv), b.digest(b.installed_bytes(uv))]}


def installed_site(current: dict) -> Path:
    sites = list(Path(current['environment']).glob('lib/python*/site-packages'))
    if len(sites) != 1:
        raise DiscoveryError('Installed dependency location is ambiguous')
    return sites[0]


def staged_share(current: dict, target: dict, staging: Path) -> None:
    from dkify import paths, scaffold

    scaffold.prepare_share(Path(target['environment']) / 'src/dkify/share', staging,
        version=target['source']['version'], build={'sha': target['source']['commit'],
        'repository': target['source']['repository']})
    entries = paths.central_share() / 'entries'
    if entries.exists():
        _safe(entries, tree=True)
        shutil.copytree(entries, staging / 'entries')


def shim_value(current: dict) -> tuple[bytes, int]:
    import shlex

    python = str(Path(current['environment']) / 'bin/python')
    return (f'#!/bin/sh\nexec {shlex.quote(python)} -m dkify "$@"\n'.encode(), 0o755)


def machine_actions(current: dict, target: dict) -> list[dict]:
    from dkify import paths

    if current['method'] != 'uv-tool' or not current['artifact_digest'] or not current['environment']:
        return []  # Discovery remains useful for unsupported installations.
    share, shim = paths.central_share(), paths.dk_home() / 'bin/dkify'
    before = fingerprint(share)
    owned = not share.exists() or current['share']['content_digest'] == share_digest(share)
    if not owned:
        owned = bool(legacy_share_receipt(share, installed_site(current) / 'dkify/share', current))
    with tempfile.TemporaryDirectory(dir=Path(target['environment']).parent) as temporary:
        staging = Path(temporary) / 'share'
        staging.mkdir(mode=0o700)
        staged_share(current, target, staging)
        after = dict(fingerprint(staging), identity=str(share))
    python = Path(current['environment']) / 'bin/python'
    legacy_shim = (f'#!/bin/sh\nexec "{python}" -m dkify "$@"\n'.encode(), 0o755)
    shim_before = fingerprint(shim)
    shim_after = fingerprint(shim, shim_value(current), proposed=True)
    known_shim = shim_before == shim_after or not any(c in str(python) for c in '\\$`"') and shim_before == fingerprint(shim, legacy_shim, proposed=True)
    result = []
    for name, surface, pre, post, allowed in [('share', 'machine-share', before, after, owned),
            ('shim', 'hook-shim', shim_before, shim_after, shim_before['state'] == 'absent' or known_shim)]:
        result.append({'id': 'machine-' + name, 'scope': 'machine', 'root': None, 'surface': surface,
            'path': None, 'destination': None, 'kind': 'write' if allowed else 'manual',
            'ownership': 'installed-receipt' if allowed else 'user-owned-review', 'before': pre,
            'after': post if allowed else pre, 'migration_id': name + '.publish.v1',
            'reason': 'Publish reviewed shared surface' if allowed else 'Preserve modified shared surface; manual alignment required',
            'backup_required': allowed and pre['state'] != 'absent', 'validation_ids': ['doctor'],
            'depends_on': ['shared-runtime']})
    return result


def mutation_event(journal, kind, **data):
    """Private durable history, including when the CLI has no current project."""
    from dkify import emit, upgrade_bootstrap as b

    path = journal.directory / 'events.jsonl'
    previous = b.read_private(path) if path.exists() else b''
    b.durable_write(path, previous + (_json({'event': kind, **data}) + '\n').encode())
    emit.event(kind, 'upgrade: ' + kind.removeprefix('upgrade.'), log=False, **data)


def fresh_plan(plan: dict, journal=None) -> None:
    """Regenerate trusted actions; only recorded, proven postimages may replace preimages."""
    from dkify import paths, upgrade_bootstrap as b

    validate_plan(plan)
    saved = json.loads(b.read_private(paths.dk_home() / 'cache/upgrade' / (plan['target']['source']['commit'] + '.json')))
    if any(saved[key] != plan['target'][key] for key in ('environment', 'artifact_digest')) or any(
            saved['source'][key] != plan['target']['source'][key] for key in ('repository', 'commit', 'version')):
        raise DiscoveryError('Target differs from trusted discovery cache', 'upgrade.stale-plan')
    target, _ = stage_target(plan['target'], Path(plan['target']['environment']).parent)
    changed = {}
    if journal:
        publication = journal.directory / 'publication.json'
        states = json.loads(b.read_private(publication)) if publication.exists() else {}
        for action in journal.ordered:
            state = states.get(action['id'])
            if state:
                current = fingerprint(Path(action['before']['identity']))
                backup, staging = [journal.directory / (action['id'] + suffix) for suffix in ('-old', '-new')]
                interrupted = (state['state'] == 'intent' and current['state'] == 'absent'
                    and dict(fingerprint(backup), identity=current['identity']) == action['before']
                    and dict(fingerprint(staging), identity=current['identity']) == action['after'])
                if current == action['after'] or interrupted:
                    changed[current['identity']] = action['before']
                elif current != action['before'] or state['state'] != 'intent':
                    raise DiscoveryError('Published surface changed; recovery conflict')
    rows = inventory()
    if any(row['active_work'] for row in rows):
        raise DiscoveryError('Known active work blocks shared activation, including excluded worktrees', 'upgrade.active-work')
    fresh = build_plan(plan['current'], target, plan['selected_roots'], proven=journal.proven_images() if journal else None)
    if journal:
        journal.reconcile(fresh)
    # Regenerated shared actions may see our publication. All other fields/actions must agree.
    for action in fresh['actions']:
        if action['before']['identity'] in changed:
            original = next(a for a in plan['actions'] if a['id'] == action['id'])
            action.update(original)
    fresh['input_fingerprints'] = [changed.get(row['identity'], row) for row in fresh['input_fingerprints']]
    if action_digest(fresh) != plan['action_digest']:
        raise DiscoveryError('Plan inputs, actions, activity or selection changed; review a new plan', 'upgrade.stale-plan')
    expected = next((v.removeprefix('runtime-inputs:') for v in plan['current']['reconstruction']['evidence']
                     if v.startswith('runtime-inputs:')), None)
    if expected is None:
        raise DiscoveryError('Reviewed runtime dependency/executable inputs are missing')
    if not journal or journal.run['runtime_status'] == 'unchanged':
        if _json(runtime_inputs(plan['current'])) != expected:
            raise DiscoveryError('Reviewed runtime inputs changed', 'upgrade.stale-plan')
    else:
        evidence = b.load_evidence(journal.directory / 'recovery/evidence.json')
        b.check_environment(evidence)
        for key in ('python', 'uv'):
            if [evidence[key]['path'], evidence[key]['digest']] != json.loads(expected)[key]:
                raise DiscoveryError('Retained executable differs from reviewed input')


def settings_preserved(plan: dict, action: dict) -> bool:
    """A classified informational review requires no configuration write or provider decision."""
    if action.get('migration_id') != 'settings.review.v1':
        return False
    try:
        review = json.loads(action['reason'])
        if not isinstance(review, dict) or not isinstance(review.get('layer_settings'), list):
            return False
        rows = review['settings'] + review['layer_settings']
        return bool(rows) and all(row['classification'] in ('unchanged', 'inherited-change', 'locked')
            and not row['explicit_change'] for row in rows) and not any(
                item['root'] is None and (item['code'].startswith('doctor.config-') or item['code'] in
                ('upgrade.ownership-conflict', 'doctor.agent-missing', 'doctor.hook-trust-required'))
                for item in plan['findings'])
    except (ValueError, KeyError, TypeError):
        return False


def record_settings_review(journal):
    """Record preserved settings after fresh-plan checks; this is validation, never a file mutation."""
    for action in journal.ordered:
        if settings_preserved(journal.plan, action) and not journal._record(action):
            journal.run['actions'].append({'action_id': action['id'], 'state': 'verified',
                'before': action['before'], 'after': action['after'], 'backup_path': None, 'backup_digest': None,
                'updated_at': datetime.now(timezone.utc).isoformat(), 'validations': [{'id': 'config-load',
                    'status': 'passed', 'evidence': ['Target classified settings; explicit values and inheritance preserved'],
                    'findings': []}]})
            journal.save()


def operation_review(plan: dict, operation: str, journal=None) -> dict:
    """Read-only restoration/remaining-scope review shared by terminal and automation."""
    from dkify import upgrade_bootstrap as b

    rollback = operation == 'rollback'
    review = {'operation': operation, 'digest': plan['action_digest'],
        'target': plan['current' if rollback else 'target']['source'],
        'selected': plan['selected_roots'], 'excluded': plan['excluded_roots'],
        'shared_impact': plan['shared_impact'], 'consents': plan['required_consents'],
        'runtime_status': journal.run['runtime_status'] if journal else 'unchanged',
        'recovery': journal.run['recovery'] if journal else None, 'actions': []}
    publication = journal.directory / 'publication.json' if journal else None
    states = json.loads(b.read_private(publication)) if publication and publication.exists() else {}
    actions = journal.ordered if journal else plan['actions']
    for action in reversed(actions) if rollback else actions:
        record = journal._record(action) if journal else None
        state = states.get(action['id'], record)
        row = dict(action, outcome='remaining', current=None, backup=None, conflict=None)
        if rollback:
            row.update(before=action['after'], after=action['before'], kind='restore',
                       reason='Restore the recorded prior image; preserve subsequent edits')
        if action['scope'] == 'runtime':
            status = review['runtime_status']
            row['outcome'] = 'completed' if status == ('restored' if rollback else 'verified') else 'remaining'
            row['backup'] = dict(review['recovery'] or {}, valid=False)
            if journal and review['recovery']['available']:
                try:
                    evidence = b.load_evidence(journal.directory / 'recovery/evidence.json')
                    row['backup']['valid'] = True
                    b.check_environment(evidence)
                    if row['outcome'] == 'completed':
                        material = evidence if rollback else evidence['candidate']
                        images = evidence['environment_images'] if rollback else [material['environment_image']]
                        if b.environment_image(Path(plan['current']['environment']), Path(plan['current']['executable']).parent) not in images:
                            raise DiscoveryError('Recorded runtime is incomplete; reconstruction remains')
                except (OSError, ValueError) as exc:
                    row.update(outcome='conflict', conflict=str(exc))
        elif action['kind'] == 'manual' or rollback and not state:
            row['outcome'] = 'untouched' if rollback else 'preserved' if settings_preserved(plan, action) else 'deferred'
            if rollback:
                row.update(kind='preserve', reason='No recorded mutation; preserve this surface')
        else:
            path = Path(action['before']['identity'])
            try:
                current = row['current'] = fingerprint(path)
                interrupted = False
                if state and action['scope'] != 'project':
                    backup = journal.directory / (action['id'] + '-old')
                    row['backup'] = {'path': str(backup), 'valid': action['before']['state'] == 'absent' or
                        dict(fingerprint(backup), identity=str(path)) == action['before']}
                    interrupted = current['state'] == 'absent' and row['backup']['valid']
                elif record:
                    row['backup'] = {'path': record['backup_path'], 'valid': False}
                    journal._backup(action, record)
                    row['backup']['valid'] = True
                expected = action['before' if rollback else 'after']
                if state and current == expected:
                    row['outcome'] = 'completed'
                elif current != action['after' if rollback else 'before'] and not interrupted:
                    raise DiscoveryError('Current surface differs from the recorded image')
                if row['outcome'] != 'completed' and row['backup'] and not row['backup']['valid']:
                    raise DiscoveryError('Recovery backup is missing or changed')
            except (OSError, ValueError) as exc:
                row.update(outcome='conflict', conflict=str(exc))
        review['actions'].append(row)
    if rollback and journal and plan['selected_roots']:
        try:
            parents = journal.parents()
            owned = set(parents) | {Path(a['after']['identity']) for a in actions if journal._record(a)}
            review['directories'] = [{'path': str(p), 'outcome': 'conflict' if p.exists() and any(
                child not in owned for child in p.iterdir()) else 'remove-if-empty'} for p in parents]
        except (OSError, ValueError) as exc:
            review['directories'] = [{'outcome': 'conflict', 'reason': str(exc)}]
    return review


def consent(review: dict, yes: bool) -> bool:
    from dkify import emit

    emit.event('upgrade.review', _json(review), log=False, review=review)
    if yes:
        return True
    if emit.JSON or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise DiscoveryError('Review this operation scope then pass --yes; noninteractive mutation never prompts')
    from dkify.upgrade_ui import read_line

    try:
        return read_line(review['operation'].capitalize() + ' this exact shared-machine scope? Type yes: ').strip() == 'yes'
    except EOFError:
        return False


def controller_command(journal, operation: str) -> list[str]:
    """Verify the full retained module/native dependency closure before importing it."""
    from dkify import upgrade_bootstrap as b

    evidence = b.load_evidence(journal.directory / 'recovery/evidence.json')
    root = journal.directory / 'controller'
    b.verify_snapshot(root, evidence['artifacts'])
    manifest_digest = b.digest(b.read_private(journal.directory / 'controller.json'))
    retained = next((row for row in journal.run['recovery']['artifacts'] if row['path'] == 'controller.json'), None)
    if retained is None or retained['digest'] != manifest_digest:
        raise DiscoveryError('Controller manifest differs from retained journal')
    manifest_digest = manifest_digest.split(':')[1]
    code = """import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv.pop(1)); manifest=(root.parent/'controller.json').read_bytes()
if hashlib.sha256(manifest).hexdigest()!=sys.argv.pop(1): raise ValueError('Changed controller manifest')
if any(p.is_symlink() for p in (root,*root.parents)): raise ValueError('Linked controller')
expected=json.loads(manifest); actual={}
for path in sorted(root.rglob('*')):
 if path.is_symlink() or not (path.is_file() or path.is_dir()): raise ValueError('Unsafe controller')
 actual[str(path.relative_to(root))]=[path.stat().st_mode&4095,hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None]
if actual!=expected: raise ValueError('Changed retained controller')
sys.path.insert(0,str(root))
from dkify.upgrade import controller_main
raise SystemExit(controller_main(*sys.argv[1:]))
"""
    return [evidence['python']['path'], '-I', '-B', '-c', code, str(root), manifest_digest,
            str(journal.directory), operation]


def retain_controller(journal, site: Path) -> None:
    from dkify import upgrade_bootstrap as b

    root = journal.directory / 'controller'
    shutil.copytree(site, root, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    b.verify_snapshot(root, b.load_evidence(journal.directory / 'recovery/evidence.json')['artifacts'])
    manifest = {str(path.relative_to(root)): [path.stat().st_mode & 0o7777,
        hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None] for path in sorted(root.rglob('*'))}
    for path in root.rglob('*'):
        if path.is_file():
            with path.open('rb') as stream:
                os.fsync(stream.fileno())
    for directory in [*(p for p in root.rglob('*') if p.is_dir()), root]:
        b.fsync_directory(directory)
    b.durable_json(journal.directory / 'controller.json', manifest)
    journal.run['recovery']['artifacts'] = [row for row in journal.run['recovery']['artifacts'] if row['path'] != 'controller.json'] + [
        {'path': 'controller.json', 'digest': b.digest(b.read_private(journal.directory / 'controller.json')), 'role': 'source'}]
    journal.save()


def restored_retry(journal, operation: str) -> bool:
    from dkify import emit

    if journal and operation != 'rollback' and (journal.run['state'] == 'restored' or journal.run['runtime_status'] == 'restored'):
        emit.result(dict(journal.run, status='blocked', changed=False, code='upgrade.stale-plan',
            reason='Restored runs require a new reviewed plan before activation'),
            'Upgrade stopped: restored runs require a new reviewed plan before activation')
        return True
    return False


def mutate(args) -> int:
    from dkify import emit, paths, upgrade_bootstrap as b

    home = paths.dk_home()
    operation = 'rollback' if args.rollback else 'resume' if args.resume else 'apply'
    if operation == 'apply':
        plan = json.loads(b.read_private(Path(args.apply).absolute()))
        validate_plan(plan)
        run_id = 'upgrade-' + plan['action_digest'].split(':')[1][:24]
    else:
        run_id = args.rollback or args.resume
        if not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
            raise DiscoveryError('Invalid upgrade run ID')
        plan = Journal(home / 'upgrades' / run_id).plan
    directory = home / 'upgrades' / run_id
    existing = Journal(directory) if directory.exists() else None
    if restored_retry(existing, operation):
        return 2
    review = operation_review(plan, operation if not existing or operation == 'rollback' else 'resume', existing)
    if not consent(review, args.yes):
        emit.result({'status': 'cancelled', 'changed': False, 'cancelled': True}, 'Upgrade cancelled before mutation')
        return 0
    with b.upgrade_locks(home, plan['selected_roots']):
        directory = home / 'upgrades' / run_id
        journal = Journal(directory) if directory.exists() else None
        if restored_retry(journal, operation):
            return 2
        preparing = journal is not None and journal.run['state'] == 'planned' and journal.run['runtime_status'] == 'unchanged'
        if journal is None or preparing:
            fresh_plan(plan)
            if plan['current']['method'] != 'uv-tool' or not plan['current']['source']['commit']:
                raise DiscoveryError('Automatic replacement requires verified uv provenance')
            current = installed_receipt()
            compare = dict(plan, current=current)
            if action_digest(compare) != plan['action_digest']:
                raise DiscoveryError('Installed provenance changed since review', 'upgrade.stale-plan')
            if preparing:
                for name in ('recovery', 'controller'):
                    location = directory / name
                    if location.exists():
                        b.safe_path(location)
                        shutil.rmtree(location)
            else:
                journal = Journal.create(home, run_id, plan)
            journal.run['consent'] = {'action_digest': plan['action_digest'], 'granted': plan['required_consents'],
                                      'recorded_at': datetime.now(timezone.utc).isoformat()}
            journal.save()
            mutation_event(journal, 'upgrade.preparing')
            site = installed_site(current)
            evidence = b.prepare_recovery(directory / 'recovery', current, site,
                Path(current['reconstruction']['interpreter']), Path(shutil.which('uv')))
            support = b.activation_support(b.load_evidence(evidence))
            if not support['supported']:
                raise DiscoveryError(support['reason'])
            b.prepare_candidate(evidence, plan['target'])
            retain_controller(journal, site)
            b.recovery_request(evidence, home)
            b.recovery_request(evidence, home, activate=True)
            fresh_plan(plan)
            journal.run['preparation'] = dict.fromkeys(journal.run['preparation'], True)
            journal.run['recovery'].update(available=True, verified=True, receipt_path='recovery/evidence.json',
                limitations=['Bounded platform support; concurrent edits are preserved as conflicts'])
            journal.run['state'] = 'prepared'
            journal.save()
        else:
            journal = Journal(directory)
            if journal.plan['action_digest'] != plan['action_digest']:
                raise DiscoveryError('Existing run has another reviewed plan')
        journal.run['consent'] = {'action_digest': plan['action_digest'], 'granted': plan['required_consents'],
                                  'recorded_at': datetime.now(timezone.utc).isoformat()}
        journal.run['next_actions'] = [
            {'kind': 'resume', 'reference': run_id, 'reason': 'Recheck and continue the reviewed plan'},
            {'kind': 'rollback', 'reference': run_id, 'reason': 'Restore compatible owned surfaces before the old runtime'}]
        journal.save()
        command = controller_command(journal, operation)
        import shlex

        recovery = controller_command(journal, 'rollback')
        recovery_command = 'DKIFY_HOME=' + shlex.quote(str(home)) + ' ' + shlex.join(recovery)
        b.durable_write(directory / 'recovery-command.txt', (recovery_command + '\n').encode())
        mutation_event(journal, 'upgrade.controller-ready', recovery_command=recovery_command)
    # Controller takes its own locks and repeats all checks; parent never imports after replacement.
    env = dict(os.environ, DKIFY_NO_EVENTS='1', DKIFY_UPGRADE_JSON='1' if emit.JSON else '0')
    os.execve(command[0], command, env)


def publish_machine(journal, *, rollback=False) -> bool:
    """Fixed reviewed share/shim operations with durable intent and compare-before-rename."""
    from dkify import paths, upgrade_bootstrap as b

    changed = False
    state_path = journal.directory / 'publication.json'
    states = json.loads(b.read_private(state_path)) if state_path.exists() else {}
    actions = [a for a in journal.ordered if a['migration_id'] in ('share.publish.v1', 'shim.publish.v1')
               and a['kind'] == 'write']
    for action in reversed(actions) if rollback else actions:
        name = action['id']
        path = paths.central_share() if action['surface'] == 'machine-share' else paths.dk_home() / 'bin/dkify'
        if action['before']['identity'] != str(path):
            raise DiscoveryError('Shared surface path changed')
        staging, backup = journal.directory / (name + '-new'), journal.directory / (name + '-old')
        state = states.get(name)
        if rollback and not state:
            continue
        expected = action['before'] if rollback else action['after']
        current = fingerprint(path)
        if state and current == expected and state['state'] in ('intent', 'applied', 'restoring', 'restored'):
            state['state'] = 'restored' if rollback else 'applied'
            b.durable_json(state_path, states)
            continue
        if state and state['state'] == 'restored' and not rollback:
            raise DiscoveryError('Restored plans require a new review')
        if not state:
            if current != action['before']:
                raise DiscoveryError('Shared preimage changed')
            if action['surface'] == 'machine-share':
                staging.mkdir(mode=0o700)
                staged_share(journal.plan['current'], journal.plan['target'], staging)
            else:
                data, mode = shim_value(journal.plan['current'])
                b.durable_write(staging, data, mode)
            if dict(fingerprint(staging), identity=str(path)) != action['after']:
                raise DiscoveryError('Prepared shared postimage changed')
            for file in staging.rglob('*') if staging.is_dir() else [staging]:
                if file.is_file():
                    with file.open('rb') as stream:
                        os.fsync(stream.fileno())
            if staging.is_dir():
                for directory in [*(p for p in staging.rglob('*') if p.is_dir()), staging]:
                    b.fsync_directory(directory)
            states[name] = state = {'state': 'intent'}
            b.durable_json(state_path, states)
        if rollback:
            if current != action['after'] and not (current['state'] == 'absent' and backup.exists()):
                raise DiscoveryError('Shared recovery conflict; preserve subsequent edits')
            if action['before']['state'] != 'absent' and dict(fingerprint(backup), identity=str(path)) != action['before']:
                raise DiscoveryError('Shared recovery backup changed')
            state['state'] = 'restoring'
            b.durable_json(state_path, states)
            if fingerprint(path) != current:
                raise DiscoveryError('Shared path changed before restoration')
            if path.exists():
                if staging.exists():
                    raise DiscoveryError('Ambiguous publication recovery staging')
                os.replace(path, staging)
                b.fsync_directory(path.parent)
                b.fsync_directory(journal.directory)
            if backup.exists():
                if fingerprint(path)['state'] != 'absent' or dict(fingerprint(backup), identity=str(path)) != action['before']:
                    raise DiscoveryError('Shared backup or destination changed before restoration')
                os.replace(backup, path)
        else:
            if fingerprint(path) != current:
                raise DiscoveryError('Shared path changed before publication')
            if current == action['before'] and path.exists():
                if backup.exists():
                    raise DiscoveryError('Ambiguous shared backup')
                os.replace(path, backup)
                b.fsync_directory(path.parent)
                b.fsync_directory(journal.directory)
            elif current['state'] != 'absent' or action['before']['state'] != 'absent' and not backup.exists():
                raise DiscoveryError('Shared publication conflict')
            if backup.exists() and dict(fingerprint(backup), identity=str(path)) != action['before']:
                raise DiscoveryError('Shared backup changed')
            if dict(fingerprint(staging), identity=str(path)) != action['after']:
                raise DiscoveryError('Shared staging changed')
            if not path.parent.exists():
                path.parent.mkdir(mode=0o700)
            if fingerprint(path)['state'] != 'absent':
                raise DiscoveryError('Shared destination changed before publication')
            os.replace(staging, path)
        changed = True
        b.fsync_directory(path.parent)
        b.fsync_directory(journal.directory)
        if fingerprint(path) != expected:
            raise DiscoveryError('Shared publication postimage differs')
        state['state'] = 'restored' if rollback else 'applied'
        b.durable_json(state_path, states)
        mutation_event(journal, 'upgrade.surface', surface=name, state=state['state'])
    return changed


def mutation_images(journal) -> dict:
    """Observe affected bytes, including partial writes that never returned successfully."""
    from dkify import upgrade_bootstrap as b

    current = journal.plan['current']
    probes = {'runtime': lambda: b.environment_image(Path(current['environment']), Path(current['executable']).parent)}
    probes.update({a['id']: lambda a=a: fingerprint(Path(a['before']['identity']))
                   for a in journal.ordered if a['kind'] != 'manual' and a['scope'] != 'runtime'})
    parents = {p for a in journal.ordered if a['scope'] == 'project' and a['kind'] != 'manual'
               for p in Path(a['before']['identity']).parents if p.is_relative_to(a['root']) and str(p) != a['root']}
    probes.update({'parent:' + str(p): lambda p=p: [p.stat().st_dev, p.stat().st_ino, p.stat().st_mode] if p.exists() else None for p in parents})
    result = {}
    for key, probe in probes.items():
        try:
            result[key] = probe()
        except (OSError, ValueError) as exc:
            result[key] = {'unavailable': str(exc)}
    return result


def controller_main(directory: str, operation: str) -> int:
    from dkify import emit, paths, upgrade_bootstrap as b

    emit.JSON = os.environ.get('DKIFY_UPGRADE_JSON') == '1'
    journal = Journal(Path(directory))
    changed = False
    before = None
    try:
        if operation not in ('apply', 'resume', 'rollback') or journal.directory.parent != paths.dk_home() / 'upgrades':
            raise DiscoveryError('Invalid controller request')
        with proc.interruptible(), b.upgrade_locks(paths.dk_home(), journal.plan['selected_roots']) as descriptor:
            journal = Journal(Path(directory))
            if restored_retry(journal, operation):
                return 2
            grant = journal.run['consent']
            if not grant or grant['action_digest'] != journal.plan['action_digest'] or set(grant['granted']) != set(journal.plan['required_consents']):
                raise DiscoveryError('Exact-plan consent is missing')
            if any(row['active_work'] for row in inventory()):
                raise DiscoveryError('Known active work blocks runtime mutation', 'upgrade.active-work')
            evidence_path = journal.directory / 'recovery/evidence.json'
            evidence = b.load_evidence(evidence_path)
            if (action_digest(dict(journal.plan, current=evidence['installed'])) != journal.plan['action_digest']
                    or evidence['candidate']['target'] != journal.plan['target']):
                raise DiscoveryError('Recovery evidence differs from reviewed source')
            if operation == 'rollback':
                before = mutation_images(journal)
                for action in reversed(journal.ordered):
                    if action['scope'] == 'project' and journal._record(action):
                        prior = fingerprint(Path(action['before']['identity']))
                        if journal.restore_file(action) == 'conflict':
                            raise DiscoveryError('Project recovery conflict blocks old-runtime restoration')
                        changed |= prior != fingerprint(Path(action['before']['identity']))
                if journal.plan['selected_roots']:
                    journal.parents(cleanup=True)
                changed |= publish_machine(journal, rollback=True)
                request = evidence_path.parent / 'recover.json'
                mode = 'recover'
            else:
                fresh_plan(journal.plan, journal)
                request = evidence_path.parent / 'activate.json'
                mode = 'activate'
            material = evidence['candidate'] if mode == 'activate' else evidence
            # A repeat complete/partial application is a no-op only after fresh runtime proof.
            verified = journal.run['runtime_status'] == ('verified' if mode == 'activate' else 'restored')
            if verified:
                actual = b.environment_image(Path(journal.plan['current']['environment']),
                                             Path(journal.plan['current']['executable']).parent)
                expected_images = [material['environment_image']] if mode == 'activate' else evidence['environment_images']
                if actual not in expected_images:
                    raise DiscoveryError('Verified runtime postimage changed')
                b.verify_snapshot(installed_site(journal.plan['current']), material['artifacts'])
                b.probe_runtime(Path(journal.plan['current']['environment']), dict(evidence, artifacts=material['artifacts']),
                                json.loads(b.read_private(request))['environment'])
            else:
                if before is None:
                    before = mutation_images(journal)
                journal.run.update(state='activating' if mode == 'activate' else 'rolling-back', runtime_status='recovery-required')
                journal.save()
                mutation_event(journal, 'upgrade.runtime-intent', operation=mode)
                b.checked(b.helper_command(evidence_path, mode, request), cwd=request.parent,
                          env=json.loads(b.read_private(request))['environment'], stdin=descriptor)
                changed = True
                journal.run['runtime_status'] = 'verified' if mode == 'activate' else 'restored'
                journal.save()
                mutation_event(journal, 'upgrade.runtime-verified', operation=mode)
            if mode == 'activate':
                if before is None:
                    before = mutation_images(journal)
                changed |= publish_machine(journal)
                journal.proven_dependencies = {a['id'] for a in journal.ordered if a['scope'] == 'runtime' or
                    a['scope'] == 'machine' and a['kind'] != 'manual' and fingerprint(Path(a['after']['identity'])) == a['after']}
                if journal.plan['selected_roots']:
                    fresh_plan(journal.plan, journal)
                changed |= migrate_projects(journal)
                record_settings_review(journal)
                validate_projects(journal)
                deferred = any(row['status'] != 'verified' for row in journal.run['projects']) or any(
                    a['kind'] == 'manual' and not settings_preserved(journal.plan, a)
                               for a in journal.ordered)
                journal.run['state'] = 'partial' if deferred else 'complete'
                journal.run['findings'] = [item for item in journal.plan['findings']
                    if item['code'] != 'upgrade.recovery-unproven' and item['root'] not in journal.plan['selected_roots']]
                journal.run['findings'].extend(f for row in journal.run['projects'] for f in row['findings'])
            else:
                journal.run['state'] = 'restored'
                invalidate_project_proof(journal, _finding('upgrade.validation-failed', None,
                    'Upgrade rolled back; target validation no longer applies'), restored=True)
            journal.run['next_actions'] = [
                {'kind': 'alignment-skill', 'reference': 'dk-upgrade', 'reason': 'Review deferred settings, projects and trust'},
                {'kind': 'memory-audit-skill', 'reference': 'dk-memory-audit', 'reason': 'Optional recommendation-only audit'}]
            journal.run['next_actions'].extend({'kind': 'manual', 'reference': row['root'],
                'reason': row['status'] + ': review findings with dkify doctor and dk-upgrade; trust current hooks if requested'}
                for row in journal.run['projects'] if row['status'] != 'verified')
            journal.save()
            mutation_event(journal, 'upgrade.finished', state=journal.run['state'])
            emit.result(dict(journal.run, changed=changed, excluded_roots=journal.plan['excluded_roots'],
                deferred_actions=[a['id'] for a in journal.ordered if a['kind'] == 'manual' and not settings_preserved(journal.plan, a)]), 'Upgrade ' + journal.run['state'] + '; optional: dk-memory-audit')
            return 1 if journal.run['state'] == 'partial' else 0
    except KeyboardInterrupt as exc:
        changed |= before is not None and mutation_images(journal) != before
        invalidate_project_proof(journal, _finding('upgrade.validation-failed', None,
            'Upgrade interrupted; current target proof invalidated'))
        journal.run['state'] = 'recovery-required'
        journal.save()
        status = getattr(exc, 'status', 130)
        mutation_event(journal, 'upgrade.interrupted', status=status)
        emit.result(dict(journal.run, changed=changed, excluded_roots=journal.plan['excluded_roots']), 'Upgrade interrupted; resume or use the retained recovery command')
        return status
    except (DiscoveryError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        changed |= before is not None and mutation_images(journal) != before
        code = getattr(exc, 'code', 'upgrade.recovery-conflict')
        precondition = code in ('upgrade.stale-plan', 'upgrade.active-work') and not changed
        finding = _finding(code, None, str(exc))
        if not precondition:
            invalidate_project_proof(journal, finding)
            journal.run['state'] = 'recovery-required'
            if finding not in journal.run['findings']:
                journal.run['findings'].append(finding)
            journal.save()
            mutation_event(journal, 'upgrade.failed', reason=str(exc), code=code)
        result = dict(journal.run, changed=changed, code=code, reason=str(exc), excluded_roots=journal.plan['excluded_roots'])
        if precondition:
            result.update(status='blocked', findings=[*journal.run['findings'], finding])
        emit.result(result, 'Upgrade stopped: ' + str(exc) +
                    ('; resolve the precondition and review again' if precondition else '; use the retained recovery command'))
        return 2 if precondition else 1
