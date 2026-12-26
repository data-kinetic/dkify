"""setup, init and sync: the only commands that write agent surfaces.

- `setup` mirrors the packaged share into ~/.dk/share (install.sh runs it).
- `init` creates the thin project layer, then syncs. It is atomic: any failure puts the
  tree back exactly as it was.
- `sync` re-resolves every shared source and re-renders what changed. It never
  overwrites a file it did not write, or one edited since it wrote it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from dkify import __version__, build_receipt, build_sha, config, context, emit, paths, render, stack

UPSTREAM = "https://github.com/data-kinetic/dkify"
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


class DiscoveryError(ValueError):
    """Unavailable or contradictory evidence; messages contain no upstream credentials."""

    def __init__(self, message, code='upgrade.source-unavailable'):
        super().__init__(message)
        self.code = code


def _trusted(url: str) -> bool:
    return url in (UPSTREAM, UPSTREAM + ".git")


def _content_digest(root: Path, *, exclude: tuple[str, ...] = (), bytecode: bool = False,
                    allow_hardlinks: bool = False, overlay: dict | None = None) -> str:
    """One digest over a tree's names, modes and file bytes: what a share receipt and its before-image are compared by."""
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
    return _content_digest(root, exclude=(paths.SHARE_RECEIPT, "entries"), bytecode=True, allow_hardlinks=packaged)


def legacy_share_receipt(root: Path, packaged: Path, installed: dict) -> dict | None:
    """Prove VERSION-only legacy ownership from the still-installed package; never adopt or write it."""
    source = installed["source"]
    if (installed["method"] != "uv-tool" or not _trusted(source.get("repository"))
            or not COMMIT.fullmatch(source.get("commit") or "")
            or not packaged.resolve().is_relative_to(Path(installed["environment"]).resolve())
            or (root / paths.SHARE_RECEIPT).exists() or (root / paths.SHARE_RECEIPT).is_symlink()):
        return None
    try:
        excluded = (paths.SHARE_RECEIPT, "entries", "VERSION")
        if ((root / "VERSION").read_text().strip() == source["version"]
                and _content_digest(packaged.parent, bytecode=True, allow_hardlinks=True) == installed["artifact_digest"]
                and _content_digest(root, exclude=excluded, bytecode=True) == _content_digest(packaged, exclude=excluded, bytecode=True, allow_hardlinks=True)):
            return {"schema": "dk.share.v1", "version": source["version"], "commit": source["commit"],
                    "repository": source["repository"], "content_digest": share_digest(root)}
    except (OSError, DiscoveryError):
        pass
    return None


SYNC_RECORD = ".dk/.sync.json"
CI_WORKFLOW = ".github/workflows/dk.yml"
CI_PIN = ".github/dkify.pin"  # the data-kinetic/dkify commit CI_WORKFLOW installs (written with the commit dk.yml names)
UNION_MERGE = (".dk/memory/decisions.md merge=union", ".dk/memory/lessons.md merge=union",  # .gitattributes (#706)
               # #936: two tasks verified in parallel each tick their own row; a union merge keeps both ticks instead of
               # a conflict on the whole file. The same row twice is still a duplicate, and `dkify tasks` shows it.
               ".dk/specs/*/tasks.md merge=union")
PROJECT_CONFIG = """\
# dkify project config. `dkify config` shows every value and which layer set it;
# `dkify config explain <key>` says what a key does. Local-only values go in
# .dk/config.local.toml (gitignored).
agents = {agents}
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Transaction:
    """Records every write so a failure can restore the tree exactly."""

    def __init__(self, root: Path, dry_run: bool = False):
        self.root = root
        self.dry_run = dry_run
        self.originals: dict[Path, tuple[bytes, int] | None] = {}  # bytes and mode: rollback keeps an exec bit
        self.made_dirs: list[Path] = []
        self.changes: list[tuple[str, str]] = []  # (action, rel)
        self.step = ""  # what the writer is doing: a failure (and its feedback record) names it

    def _remember(self, path: Path) -> None:
        if path not in self.originals:
            self.originals[path] = (path.read_bytes(), path.stat().st_mode & 0o7777) if path.exists() else None

    def _mkdirs(self, path: Path) -> None:
        missing = []
        parent = path.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for d in reversed(missing):
            d.mkdir()
            self.made_dirs.append(d)

    def _note(self, action: str, rel: str) -> None:
        """One entry per path, its net effect: written twice is one write, deleted and written again is a
        write, created and deleted again is nothing (the retired adopt reported AGENTS.md twice, a replaced skill as
        both deleted and created)."""
        done = next((i for i, (_, r) in enumerate(self.changes) if r == rel), None)
        if done is None:
            self.changes.append((action, rel))
        elif self.changes[done][0] != "create":
            self.changes[done] = ("delete" if action == "delete" else "write", rel)
        elif action == "delete":
            del self.changes[done]

    def write(self, rel: str, content: str | bytes, action: str = "write") -> None:
        data = content.encode() if isinstance(content, str) else content
        path = self.root / rel
        if path.is_file() and path.read_bytes() == data:
            return
        self._note(action if path.exists() else "create", rel)
        if self.dry_run:
            return
        self._remember(path)
        self._mkdirs(path)
        tmp = path.with_name(f".{path.name}.dkify-tmp")
        tmp.write_bytes(data)
        if path.exists():
            tmp.chmod(path.stat().st_mode & 0o7777)
        os.replace(tmp, path)

    def delete(self, rel: str) -> None:
        path = self.root / rel
        if not path.exists():
            return
        self._note("delete", rel)
        if self.dry_run:
            return
        self._remember(path)
        path.unlink()
        for parent in path.parents:
            if parent == self.root or not parent.is_dir() or any(parent.iterdir()):
                break
            parent.rmdir()

    def mkdir(self, rel: str) -> None:
        path = self.root / rel
        if path.is_dir() or self.dry_run:
            return
        self._mkdirs(path / "x")

    def rollback(self) -> None:
        for path, kept in self.originals.items():
            if kept is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(kept[0])
                path.chmod(kept[1])
        for d in reversed(self.made_dirs):
            try:
                d.rmdir()
            except OSError:
                pass


# --------------------------------------------------------------------------- setup


def prepare_share(source: Path, staging: Path, *, version: str, build: dict | None) -> dict:
    """Prepare a private, complete publication; callers own its lifetime and recovery journal."""
    if not staging.is_dir() or staging.is_symlink() or any(staging.iterdir()):
        raise ValueError("Share staging must be an empty private directory")
    share_digest(source, packaged=True)  # reject linked/special source files before copying
    if build == {}:
        raise ValueError("Cannot publish a malformed build stamp")
    def ignored(directory, names):
        reserved = {"entries", paths.SHARE_RECEIPT} if Path(directory) == source else set()
        return [name for name in names if name in reserved or name == "__pycache__" or name.endswith(".pyc")]
    shutil.copytree(source, staging, dirs_exist_ok=True, ignore=ignored)
    Transaction(staging).write("VERSION", version + "\n")
    receipt = {"schema": "dk.share.v1", "version": version, "commit": (build or {}).get("sha"),
               "repository": (build or {}).get("repository"), "content_digest": share_digest(staging)}
    Transaction(staging).write(paths.SHARE_RECEIPT, json.dumps(receipt, sort_keys=True) + "\n")
    return receipt


def publish_share(staging: Path, target: Path, backup: Path, *, expected_digest: str | None,
                  require_owned: bool = True, legacy: tuple[Path, dict] | None = None) -> None:
    """Publish a prepared share, retaining the before-image at backup. Caller holds the machine lock.

    Upgrade must supply the reviewed digest and retain backup through journal completion. Normal setup
    explicitly opts into its historical overwrite policy. Neither path purges or syncs projects here.
    """
    if len({p.absolute() for p in (staging, target, backup)}) != 3 or len({p.parent.resolve() for p in (staging, target, backup)}) != 1:
        raise ValueError("Share publication requires distinct sibling paths")
    if any(p.resolve() != p.absolute() for p in (staging, target, backup)) or backup.exists():
        raise ValueError("Share publication paths are linked or backup already exists")
    if (staging / "entries").exists() or (staging / "entries").is_symlink():
        raise ValueError("Prepared share contains a reserved entry cache")
    prepared = paths.share_receipt(staging)
    if not prepared or prepared["content_digest"] != share_digest(staging):
        raise ValueError("Prepared share changed")
    if target.exists():
        owned = paths.share_receipt(target)
        if owned is None and legacy is not None:
            owned = legacy_share_receipt(target, *legacy)
        if require_owned and (not owned or owned["content_digest"] != expected_digest
                              or share_digest(target) != expected_digest):
            raise ValueError("Central share ownership conflict; manual review required")
        if (target / "entries").is_symlink():
            raise ValueError("Share entry cache cannot be replaced or followed")
        if (target / "entries").exists():
            shutil.copytree(target / "entries", staging / "entries", symlinks=True)
        os.replace(target, backup)
    elif expected_digest is not None:
        raise ValueError("Central share disappeared since review")
    try:
        os.replace(staging, target)
    except BaseException:
        if backup.exists():
            os.replace(backup, target)
        raise
    paths._CENTRAL_OK.pop(target, None)
    emit.event("setup.share", f"central share: {target} ({prepared['version']})",
               path=str(target), version=prepared["version"])


def setup(sync_all: bool = False, strict: bool = False) -> int:
    from dkify import build_receipt

    build = build_receipt()
    if build == {}:  # a stamp that exists but is not the JSON object dkify writes (#1002)
        stamp = paths.PACKAGE_SHARE / "_build.json"
        print(f"setup: Cannot publish a malformed build stamp at {stamp}: it is not the JSON object dkify "
              "writes. Delete it or reinstall dkify", file=sys.stderr, flush=True)
        return 2
    home = paths.dk_home().resolve()
    home.mkdir(parents=True, exist_ok=True)
    target = home / "share"
    paths._CENTRAL_OK.pop(paths.central_share(), None)
    staging = Path(tempfile.mkdtemp(prefix=".share-", dir=home))
    old = home / f".share-old-{os.getpid()}"
    try:
        prepare_share(paths.PACKAGE_SHARE, staging, version=__version__, build=build)
        publish_share(staging, target, old, expected_digest=None, require_owned=False)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    shim = write_shim(home)
    emit.event("setup.shim", f"hook shim: {shim} (hooks call this dkify, whatever else is on PATH)", path=str(shim))
    machine = home / "config.toml"
    if not machine.exists():
        machine.write_text("# Machine layer: applies to every project on this machine.\n")
        emit.event("setup.config", f"machine config: {machine}", path=str(machine))
    if not (own := home / "constitution.md").exists():  # installed once; an edited copy is the machine's to keep
        shutil.copyfile(paths.PACKAGE_SHARE / "templates" / "constitution.md", own)
        emit.event("setup.constitution", f"constitution: {own}", path=str(own))
    purge_legacy(home)
    if sync_all:
        return sync_registered(strict=strict)
    return 0


# dkify 3.0's machine state in the home 3.6+ shares (mesh, the namespace registry, the DK-OS token store):
# nothing since 3.5 reads it, so `setup` and `dkify clean --legacy` delete it outright (owner, 2026-10-18; FR-004)
LEGACY_HOME = ("mesh-cache", "mesh-queue", "namespace.yaml*", "services", "sessions.jsonl", "dkify-install.json",
               "upgrade.log", "credentials.json")


def purge_legacy(home: Path, dry_run: bool = False) -> list[str]:
    """Delete (or with `dry_run` only name) the 3.0 leftovers in `home`; nothing else there is touched."""
    found = sorted({p for pattern in LEGACY_HOME for p in home.glob(pattern)})
    for p in [] if dry_run else found:
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    if found:
        emit.event("clean.legacy", f"{'would remove' if dry_run else 'removed'} dkify 3.0 leftovers from {home}: "
                   + ", ".join(p.name for p in found), home=str(home), paths=[p.name for p in found], dry_run=dry_run)
    return [p.name for p in found]


def write_shim(home: Path) -> Path:
    """~/.dk/bin/dkify: a two-line launcher for THIS installation. Agent hooks call it, so an
    older dkify earlier on PATH can never answer (or block) a hook."""
    import sys

    shim = home / "bin" / "dkify"
    shim.parent.mkdir(parents=True, exist_ok=True)
    tmp = shim.with_name(".dkify.tmp")
    tmp.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m dkify "$@"\n')
    tmp.chmod(0o755)
    os.replace(tmp, shim)
    return shim


def registered_projects() -> list[Path]:
    registry = paths.dk_home() / "projects.txt"
    if not registry.is_file():
        return []
    return [Path(line) for line in dict.fromkeys(registry.read_text().split("\n")) if line.strip()]


def _scratch(project: Path) -> bool:
    """A test's or a throwaway's tree (under the temp dir, or pytest's): never a project to re-render (#608).
    DKIFY_REGISTER_TEMP=1 registers one anyway (UPGRADING.md). A swarm or heal worktree under a project's .dk/runs/
    never is: `setup --sync-all` would re-render under a live worker, and the next run deletes it anyway."""
    if "/.dk/runs/" in f"{project.as_posix()}/":
        return True
    return os.environ.get("DKIFY_REGISTER_TEMP") != "1" and (
        "pytest-of-" in "/".join(project.parts) or project.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()))


@contextlib.contextmanager
def _registry():
    """~/.dk/projects.txt, held under an exclusive lock on its sibling projects.txt.lock: two inits, or an init
    and a prune, never lose each other's entry."""
    import fcntl

    registry = paths.dk_home() / "projects.txt"
    registry.parent.mkdir(parents=True, exist_ok=True)
    with open(registry.with_name("projects.txt.lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield registry


def register(project: Path, quiet: bool = False) -> None:
    if _scratch(project):
        if not quiet:
            emit.event("register.skipped", f"not registered for `dkify setup --sync-all`: {project} is a temp "
                       "directory (DKIFY_REGISTER_TEMP=1 registers it)", project=str(project), log=False)
        return
    with _registry() as registry:
        if project not in registered_projects():
            with registry.open("a") as fh:
                fh.write(f"{project}\n")


def sync_registered(strict: bool = False) -> int:
    """Re-render every registered project, and say what each outcome was (#920). A project that refuses keeps its last
    renders and does not fail the run: `strict` makes it the exit code. An entry is dropped only when it is certainly no project: its directory
    is there without a .dk/, or it is a temp directory. One that cannot be reached (an unmounted volume, a share)
    or whose config.toml is missing for now is kept, said, and skipped. `dkify sync` there registers it again. A 3.x
    install is kept and named but not synced, and it does not fail the run."""
    worst, live, dropped, held, legacy = 0, [], [], [], []
    with _registry() as registry:
        known = registered_projects()
        for p in known:
            if _scratch(p) or (p.is_dir() and not (p / ".dk").exists()):
                dropped.append(p)
            elif paths.live_3x(p):  # a 3.x install is the owner's to migrate; it must not fail every install (#853)
                legacy.append(p)
            elif (p / ".dk" / "config.toml").is_file():
                live.append(p)
            else:
                held.append(p)
        if dropped:
            tmp = registry.with_name(f".projects.{os.getpid()}.tmp")
            tmp.write_text("".join(f"{p}\n" for p in known if p not in dropped))
            os.replace(tmp, registry)
    if dropped:
        emit.event("registry.pruned", f"dropped {len(dropped)} registered project(s) that are no longer dkify projects "
                   f"(no .dk/, or a temp directory):" + "".join(f"\n  {p}" for p in dropped),
                   dropped=[str(p) for p in dropped])
    if held:
        emit.event("registry.unreachable", f"{len(held)} registered project(s) unreachable or without .dk/config.toml "
                   "right now, kept:" + "".join(f"\n  {p}" for p in held), kept=[str(p) for p in held])
    if legacy:
        emit.event("registry.legacy", f"{len(legacy)} registered project(s) still on dkify 3.x, not synced (see "
                   "UPGRADING.md to migrate):" + "".join(f"\n  {p}" for p in legacy), legacy=[str(p) for p in legacy])
    refused: list[tuple[Path, int]] = []
    for project in live:
        open_tasks = sorted(p.stem for p in (project / ".dk" / "runs" / "current").glob("*.json"))
        if open_tasks:  # never re-render under an agent mid-task: its verify would see the change
            emit.event("sync.deferred", f"skip {project}: task {', '.join(open_tasks)} is open; "
                       "run `dkify sync` there when it is verified", project=str(project), tasks=open_tasks)
            continue
        emit.say(f"— {project}")
        code = sync(project)
        if code:
            refused.append((project, code))
        worst = max(worst, code)
    if refused:  # a peer's state is its own: one bad project never turns a good install into "setup failed" (#920)
        emit.warn(f"{len(refused)} registered project(s) did not sync and keep their last renders: "
                  + "; ".join(f"{p} (exit {c})" for p, c in refused)
                  + ". `dkify sync` in each names the fix; `dkify setup --sync-all --strict` fails on them")
    emit.result({"synced": len(live) - len(refused), "refused": [str(p) for p, _ in refused], "held": len(held),
                 "legacy": len(legacy), "dropped": len(dropped), "strict": strict},
                f"setup: {len(live) - len(refused)} project(s) synced, {len(refused)} need attention"
                + (f"; {len(held)} unreachable, {len(legacy)} on dkify 3.x" if held or legacy else ""))
    return worst if strict else 0


# --------------------------------------------------------------------------- init


NEXT_NAMES = {"codex": "Codex", "agy": "Antigravity"}


def next_steps(chosen: list[str]) -> str:
    """How each configured agent starts: `/dk-<name>` for a slash command, `$dk-<name>` for a skill run by name
    (render.BY_NAME). At most one slash line: OMP reads Claude's skills and needs none of its own."""
    guides = (["claude"] if set(chosen) - set(render.BY_NAME) else []) + [a for a in render.BY_NAME if a in chosen]
    guides = guides or ["claude"]

    def say(a: str) -> str:
        return f"{render.invocation('dk-constitution', a)}, then {render.invocation('dk-specify', a)} <brief>"
    return say(guides[0]) + "".join(f"; in {NEXT_NAMES[a]}: {say(a)}" for a in guides[1:])


def _permission_hint(exc: BaseException) -> str:
    """#520: an agent's sandbox often protects .agents/, .codex/, .omp/ or .claude/ even when the project
    itself is writable; say which directory, and that the fix is outside dkify."""
    if not isinstance(exc, PermissionError):
        return ""
    where = Path(exc.filename or "").name or "a directory"
    return (f"\n  {where} is not writable from here (an agent sandbox often protects .agents/, .codex/, .omp/ "
            "and .claude/). Re-run it from your own terminal, or approve that directory in the agent's sandbox.")


def seed_ci(root: Path, tx: Transaction, ci: bool = False) -> None:
    """CI is the backstop for what hooks cannot see. Seeded once, then the project's own: sync
    never rewrites it. Written with --ci, `ci = true`, or when the repo already has .github/.
    The template's commit is replaced by this dkify's own build commit (the packaged one when unstamped),
    in dk.yml and CI_PIN: a branch would change CI under the project."""
    wants = ci or config.get(config.load(root)[0], "ci") is True or (root / ".github").is_dir()
    if wants and not (root / CI_WORKFLOW).exists():
        text = paths.resolve("templates/github-ci.yml", root)[1].read_text()
        packaged = re.search(r"DKIFY_COMMIT:\s*([0-9a-f]{40})", text)[1]
        stamped = build_sha()
        receipt = build_receipt() or {}
        repo_origin = receipt.get("repository")
        ref_origin = receipt.get("ref")
        local_or_foreign = bool((repo_origin and repo_origin != "data-kinetic/dkify") or ref_origin == "local")
        if stamped and local_or_foreign:
            emit.warn(
                f"this dkify was built from {repo_origin or ref_origin} ({stamped[:12]}), not data-kinetic/dkify; "
                f"pinning {CI_WORKFLOW} to the packaged data-kinetic/dkify commit {packaged[:12]} instead"
            )
            sha = packaged
        else:
            sha = stamped or packaged
        tx.write(CI_WORKFLOW, text.replace(packaged, sha))
        old = re.search(r"^[0-9a-f]{40}$", (root / CI_PIN).read_text() if (root / CI_PIN).exists() else "", re.M)
        if not (root / CI_PIN).exists():
            tx.write(CI_PIN, f"# The data-kinetic/dkify commit {CI_WORKFLOW} installs; bump it to upgrade.\n{sha}\n")
        elif not old or old[0] != sha:
            emit.warn(f"{CI_PIN} names {old[0][:12] if old else 'no commit'}, {CI_WORKFLOW} installs {sha[:12]}: the job fails until they agree")
        if not stamped:
            emit.warn(f"this dkify has no build commit (install.sh stamps one), so {CI_WORKFLOW} installs {sha[:12]}, the packaged template's commit")
        emit.warn(f"{CI_WORKFLOW} checks out data-kinetic/dkify. A public repository needs no token; for a private "
                  "mirror or fork, set a repository or organisation secret DKIFY_TOKEN, which the job exports as "
                  "GH_TOKEN (a fine-grained token with Contents: read on that repository); without it the first run "
                  "fails and names the secret")


def init(root: Path, agents: list[str] | None, force: bool = False, ci: bool = False, docs: bool = False) -> int:
    root = root.resolve()
    if not root.is_dir():
        emit.event("init.error", f"not a directory: {root}", path=str(root))
        return 2
    if why := paths.legacy_3x(root):  # init beside 3.x's hooks and skills makes the hybrid that crashed in #608
        emit.event("init.refused", why, path=str(root))
        return 2
    if (root / ".dk" / "config.toml").exists() and not force:
        emit.event("init.exists", f"{root} is already a dkify project; run `dkify sync`", path=str(root))
        return 2
    chosen = agents or config.get(config.load(None)[0], "agents", ["omp", "claude", "codex"])
    unknown = [a for a in chosen if a not in render.AGENTS]
    if unknown:
        emit.event("init.error", f"unknown agent(s): {', '.join(unknown)}; choose from {', '.join(render.AGENTS)}")
        return 2
    if paths.git_root(root) is None:
        emit.warn(f"{root} is not a git repository; task verify and swarm need git")
    config.load(root)  # `--force` on a project whose config cannot be read: a ConfigError naming it, before any write
    started = time.monotonic()
    tx = Transaction(root)
    try:
        project_config = root / ".dk" / "config.toml"
        if not project_config.exists():
            text = PROJECT_CONFIG.format(agents=json.dumps(chosen))
            if docs:
                text += "docs = true\n"
            tx.write(".dk/config.toml", text)
        elif agents or docs:  # `init --force --agents …` changes the agent list, not only the renders
            text = project_config.read_text()
            if agents:
                text = config.edit_text(text, "agents", chosen)
            if docs:
                text = config.edit_text(text, "docs", True)
            tx.write(".dk/config.toml", text)
        for filename, (_, path) in paths.list_shared("memory", root, ".md").items():
            if not (root / ".dk" / "memory" / filename).exists():
                tx.write(f".dk/memory/{filename}", path.read_bytes())
        if config.get(config.load(None)[0], "attribution") == "dkify" \
                and not (root / ".dk" / "memory" / "attribution.md").exists():
            seed = paths.resolve("templates/attribution.md", root)
            if seed:
                tx.write(".dk/memory/attribution.md", seed[1].read_bytes())
        tx.mkdir(".dk/specs")
        intents_readme = paths.resolve("templates/intents-readme.md", root)
        if intents_readme and not (root / ".dk" / "intents" / "README.md").exists():
            tx.write(".dk/intents/README.md", intents_readme[1].read_bytes())
        seed_ci(root, tx, ci)
        code = sync(root, tx=tx, quiet=True)
        if code:
            raise RuntimeError("sync refused during init")
    except BaseException as exc:
        tx.rollback()
        emit.event("init.failed", f"init failed, tree restored: {exc}{_permission_hint(exc)}", error=str(exc))
        return 2 if isinstance(exc, config.ConfigError) else 1
    register(root)
    elapsed = time.monotonic() - started
    created = sum(1 for action, _ in tx.changes if action == "create")
    emit.result(
        {"project": str(root), "agents": chosen, "files_created": created, "elapsed_s": round(elapsed, 3)},
        f"dkify {__version__}: {root.name} ready for {', '.join(chosen)} — {created} files, {elapsed:.2f}s.\n"
        "Next: " + next_steps(chosen) + "."
        + ("\nCodex: open this repo in codex once, trust the project and approve dkify's hooks in /hooks;"
           " until then only CI guards Codex edits." if "codex" in chosen else ""),
    )
    return 0


# --------------------------------------------------------------------------- sync


def _unwire(root: Path, tx: Transaction, *rels: str) -> None:
    """Strip dkify's hook entries from an agent's settings; delete the file if nothing else is left."""
    for rel in rels:
        path = root / rel
        if not path.is_file() or not context.OWN_HOOK.search(path.read_text()):
            continue
        left = context.merge_hooks(path.read_text(), "none")
        if json.loads(left):
            tx.write(rel, left)
        else:
            tx.delete(rel)


def commit_msg_hook(root: Path) -> str | None:
    """share/hooks/commit-msg.sh, the attribution finalizer, as git's commit-msg hook (outside the
    tree, never tracked); never over a hook manager's or the user's own hook. Returns why it is not ours."""
    hook = paths.git(root, "rev-parse", "--git-path", "hooks/commit-msg")
    owner = (paths.git(root, "config", "--get", "core.hooksPath") or "").strip() or next(
        (m for m in (".husky", "lefthook.yml", ".lefthook.yml") if (root / m).exists()), None)
    path, body = hook and root / hook.strip(), (paths.PACKAGE_SHARE / "hooks/commit-msg.sh").read_text()
    if path and not owner and (not path.exists() or "dkify commit-msg" in path.read_text(errors="replace")):
        if not path.is_file() or path.read_text() != body:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
            path.chmod(0o755)
        return None
    why = f"{owner or 'another commit-msg hook'} owns it" if path else "not a git repository"
    emit.warn(f"commit-msg hook not installed ({why}): have it run `sh \"$(dkify path hooks/commit-msg.sh)\" \"$1\"`")
    return why


def _load_record(root: Path) -> dict:
    try:
        record = json.loads((root / SYNC_RECORD).read_text())
    except (OSError, ValueError):
        return {"files": {}}
    if not isinstance(record, dict) or any(not isinstance(record.get(key, {}), dict) for key in ("files", "blocks", "owners")) \
            or any(not isinstance(value, dict) for key in ("files", "owners") for value in record.get(key, {}).values()):
        raise config.ConfigError(f"{SYNC_RECORD}: invalid ownership record; restore a valid record before syncing")
    return record


def source_drift(root: Path) -> list[str]:
    """`dir:` marketplace entries whose live content no longer matches the lock. The lock stays authoritative:
    `sync` renders the pinned content, and this names the command that re-pins (#961)."""
    from dkify import gitsrc, lock

    try:
        rows = lock.load(root)
    except lock.LockError:
        return []
    out = []
    for name, row in sorted(rows.items()):
        why = gitsrc.dir_source_drift(name, row)
        if why:
            out.append(f"{row['kind']} {name}: dir: source {why} since it was pinned; "
                       f"run `dkify {row['kind']} update {name}`")
    return out


def sync(root: Path, *, check: bool = False, force: bool = False, tx: Transaction | None = None,
         quiet: bool = False, lock_entries: dict | None = None, listed: bool = True, hydrate: bool = True, preview: dict | None = None) -> int:
    """Re-render. With check=True nothing is written; the exit code says whether anything would change.
    A standalone sync is atomic like init: any failure restores every file it touched.
    `lock_entries` renders a pending lock (plugin/harness install writes the lock last). `quiet` drops the
    result line; `listed=False` drops the line per change too, for a caller that lists the transaction itself."""
    if preview is not None and (not check or force or hydrate or not callable(getattr(tx, "validate", None))):
        raise config.ConfigError("preview requires check=True, force=False, hydrate=False and a validating capture transaction")
    if tx is not None:  # inside init or an install: the caller owns the rollback
        return _sync(root, check=check, force=force, tx=tx, quiet=quiet, lock_entries=lock_entries, listed=listed, hydrate=hydrate, preview=preview)
    own = Transaction(root, dry_run=check)
    try:
        return _sync(root, check=check, force=force, tx=own, quiet=quiet, lock_entries=lock_entries, listed=listed, hydrate=hydrate, preview=preview)
    except Exception as exc:
        own.rollback()
        mine = isinstance(exc, config.ConfigError)  # the project's own file or value: said plainly, a usage error
        fp = None
        if not mine and not isinstance(exc, (PermissionError, BrokenPipeError)):  # a dkify bug: traceback and step kept (#608)
            from dkify import feedback

            fp = feedback.record("exception", "sync", exc=exc, project=root, step=own.step)
        emit.event("sync.failed", f"sync failed{f' ({own.step})' if own.step else ''}, tree restored: "
                   f"{exc if mine else repr(exc)}{_permission_hint(exc)}"
                   + (f"\n  recorded as {fp} (`dkify feedback show {fp}`)" if fp else ""),
                   error=repr(exc), step=own.step, incident=fp)
        return 2 if mine else 1


def _sync(root: Path, *, check: bool, force: bool, tx: Transaction, quiet: bool,
          lock_entries: dict | None = None, listed: bool = True, hydrate: bool = True, preview: dict | None = None) -> int:
    if paths.live_3x(root):  # 3.5 rendered beside 3.x's hooks and skills is a half-migration (an app's own manifest.json is no 3.x)
        emit.event("sync.refused", f"nothing written: {root} still has a dkify 3.x install (.dk/manifest.json). Migrate it "
                   "first: see UPGRADING.md (`python3 scripts/archive/adopt_3x.py` in a dkify checkout)", log=False)
        return 1
    cfg, _ = config.load(root)
    for key in ("agents", "stack", "attribution"):  # a misspelt one is a ConfigError: nothing is rendered from a guess
        config.choice(cfg, key, None)
    config.refuse(cfg, "commit_renders", "ci")  # "false" is not false: nothing is un-ignored or seeded on a guess
    project_stack = stack.effective(root, cfg.get("stack"))
    own = tx
    own.step = "rendering"
    record = _load_record(root)
    known: dict[str, dict] = record.get("files", {})
    owners: dict[str, dict] = {}  # per-owner rendered-from record (harnesses, plugins)
    try:
        desired = render.render_all(root, cfg, lock_entries=lock_entries, owners=owners, hydrate=hydrate)
    except render.BlockedError as exc:
        if preview is not None:
            preview["blocked"] = list(exc.problems)
            preview["missing"] = exc.missing
        for problem in exc.problems:
            emit.event("sync.blocked", f"  blocked: {problem}", problem=problem, log=False)
        emit.event("sync.refused", "nothing written: fix the harness/plugin problems above", log=False)
        return 1
    if preview is not None:
        for rel in desired:
            tx.validate(rel)
    new_record: dict[str, dict] = {}
    refused: list[str] = []
    backup = root / ".dk" / "runs" / "backup" / time.strftime("%Y%m%d-%H%M%S")

    own.step = "writing rendered files"
    for rel, (content, label) in sorted(desired.items()):
        path = root / rel
        data = content.encode()
        entry = {**known.get(rel, {}), "sha256": sha256(data), "source": label}
        if path.exists():
            current = sha256(path.read_bytes())
            mine = known.get(rel)
            if mine is None and current == entry["sha256"] and getattr(tx, "strict_upgrade", False):
                continue  # Identical foreign bytes are not historical ownership evidence.
            if mine is None or current != mine.get("sha256"):
                if current == entry["sha256"] and (not getattr(tx, "strict_upgrade", False) or getattr(tx, "proven", {}).get(rel) == current):
                    new_record[rel] = entry  # identical content: adopt the record, nothing to write
                    continue
                if not force:
                    why = "was not written by dkify" if mine is None else "was edited since dkify wrote it"
                    refused.append(rel)
                    emit.warn(f"{rel} {why}; kept. Put your version in .dk/overrides/ to make it the source, "
                              "or rerun with --force (backs it up first)", path=rel)
                    if mine is not None:
                        new_record[rel] = mine
                    continue
                if not check:
                    backup.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, backup / rel.replace("/", "__"))
        own.write(rel, data)
        new_record[rel] = entry

    for rel, mine in known.items():
        if rel in desired:
            continue
        path = root / rel
        if path.exists() and sha256(path.read_bytes()) != mine.get("sha256") and not force:
            if preview is not None:
                refused.append(rel)
            emit.warn(f"{rel} is no longer rendered but was edited; kept", path=rel)
            new_record[rel] = mine
            continue
        own.delete(rel)

    if cfg.get("attribution") == "dkify" and not check:
        commit_msg_hook(root)
    # merged files: dkify owns only its block or its own entries
    def merged(rel: str, content: str) -> None:  # never replace a symlinked context file, never write through it (#430)
        if (root / rel).is_symlink():
            refused.append(rel)
            emit.warn(f"{rel} is a symlink to {os.readlink(root / rel)}; dkify neither replaces nor writes through it", path=rel)
        else:
            own.write(rel, content)

    def set_aside(rel: str, why: str) -> None:  # nothing proves the block about to be replaced was never edited
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, backup / rel)
        emit.warn(f"{rel}: {why}; backed up to {backup / rel}", path=rel)

    def context_file(rel: str, place: bool = False) -> str:
        """Its text without dkify 3.x blocks (context.without_3x), the file as it was backed up first.
        A symlink is read as it is: sync never writes through one, so nothing is replaced there."""
        path = root / rel
        before = path.read_text() if path.is_file() else ""
        text = before if path.is_symlink() else context.without_3x(before, place)
        if text != before and not check:
            set_aside(rel, "its dkify 3.x block (`<!-- dk:generated:begin …`) gives way to 3.5's render")
        return text

    agents, own.step = cfg.get("agents", []), "context files and agent hooks"
    original = (root / "AGENTS.md").read_bytes().decode() if (root / "AGENTS.md").is_file() else ""
    before = context_file("AGENTS.md", place=True)
    wanted = context.replace_block(before, context.agents_block(root, cfg, project_stack, owners=owners),
                                   context.MD_START, context.MD_END)
    block = lambda t: (t.split(context.MD_START, 1)[1].split(context.MD_END, 1)[0].encode()  # noqa: E731
                       if context.MD_START in t and context.MD_END in t else b"")
    blocks, recorded = {**record.get("blocks", {}), "AGENTS.md": sha256(block(wanted))}, record.get("blocks", {}).get("AGENTS.md")
    strict_block = (getattr(tx, "strict_upgrade", False) and (root / "AGENTS.md").is_file() and recorded
                    and sha256(block(before)) != recorded and getattr(tx, "proven", {}).get("AGENTS.md") != sha256(original.encode()))
    if strict_block or block(before) and sha256(block(before)) not in (recorded, blocks["AGENTS.md"]):
        if recorded and not force:  # edited by hand inside the markers (#430's 3.5 twin: it was overwritten silently)
            refused.append("AGENTS.md")
            blocks["AGENTS.md"], wanted = recorded, before
            emit.warn("AGENTS.md: the dkify block was edited by hand; kept. Put your version in "
                      ".dk/overrides/templates/agents-block.md, or rerun with --force (backs it up first)", path="AGENTS.md")
        elif check and preview is not None:
            refused.append("AGENTS.md")
            wanted = before
            blocks["AGENTS.md"] = sha256(block(before))
        elif not check:  # --force, or a record from before block hashes: nothing proves the block unedited
            set_aside("AGENTS.md", "the dkify block differs from the last render")
    if getattr(tx, "strict_upgrade", False) and (before != original or
            (original.count(context.MD_START), original.count(context.MD_END)) not in ((0, 0), (1, 1))):
        if "AGENTS.md" not in refused:
            refused.append("AGENTS.md")
    if getattr(tx, "strict_upgrade", False) and ("AGENTS.md" in refused or block(before) and not recorded):
        wanted = original
        blocks = record.get("blocks", {}).copy()
        if "AGENTS.md" not in refused:
            refused.append("AGENTS.md")
    merged("AGENTS.md", wanted)
    if "claude" in agents:
        merged("CLAUDE.md", context.claude_md(context_file("CLAUDE.md")))
        settings = ".claude/settings.json" if cfg.get("commit_renders") else ".claude/settings.local.json"
        other = ".claude/settings.local.json" if cfg.get("commit_renders") else ".claude/settings.json"
        existing = root / settings
        own.write(settings, context.merge_hooks(existing.read_text() if existing.exists() else "", "claude",
                                                shared=bool(cfg.get("commit_renders"))))
        _unwire(root, own, other)
    else:  # claude dropped: unwire dkify's hooks, keep the user's
        _unwire(root, own, ".claude/settings.json", ".claude/settings.local.json")
    if "codex" in agents:
        hooks = root / ".codex" / "hooks.json"
        before = hooks.read_text() if hooks.exists() else ""
        after = context.merge_hooks(before, "codex", shared=True)  # never gitignored: Codex has no local file
        own.write(".codex/hooks.json", after)
        if before.strip() and after != before and not check:  # Codex trusts each hook by its exact hash
            emit.warn("Codex: dkify's hooks changed, and Codex skips changed hooks until you approve them again: "
                      "open this repo in Codex and run /hooks. Until then only CI guards Codex edits.")
    else:
        _unwire(root, own, ".codex/hooks.json")
    env, own.step = root / ".env.example", ".env.example and .gitignore"
    env_text = env.read_text() if env.exists() else ""
    own.write(".env.example", context.env_example(env_text, owners))
    # personal and secret files, always ignored
    ignore = [".dk/runs/", ".dk/config.local.toml", ".claude/settings.local.json", ".env", ".env.local"]
    if not cfg.get("commit_renders"):
        ignore = [p for p in render.owned_globs(cfg) + render.entry_globs(desired) if p not in ignore] + ignore
    gi = root / ".gitignore"
    rules = gi.read_text() if gi.exists() else ""
    lines = {line.strip() for line in rules.splitlines()}
    if context.ENV_3X in lines:  # 3.x's rule hides the template 3.5 commits: un-ignore it, unless that exposes values
        held = [] if context.ENV_KEEP in lines else context.env_values(env_text)  # already un-ignored: nothing to refuse
        if held:
            if preview is not None:
                refused.append(".env.example")
            emit.warn(f".env.example holds values ({', '.join(held)}), so dkify left it gitignored: un-ignored, "
                      "`git add -A` would commit them. Move each value to .env.local, leave `NAME=` here, and run "
                      "`dkify sync` again; it then adds `!.env.example` to .gitignore.", path=".env.example")
        else:
            ignore.append(context.ENV_KEEP)
    own.write(".gitignore", context.gitignore(rules, sorted(set(ignore))))
    # #706: parallel branches' appends to the memory logs merge without a conflict; missing lines only, the rest is yours
    attrs = (root / ".gitattributes").read_text() if (root / ".gitattributes").is_file() else ""
    if add := [a for a in UNION_MERGE if a not in {line.strip() for line in attrs.splitlines()}]:
        merged(".gitattributes", attrs + ("\n" if attrs and not attrs.endswith("\n") else "") + "\n".join(add) + "\n")

    if os.environ.get("DKIFY_FAULT") == "sync":  # test seam: prove a failure mid-sync restores the tree
        raise RuntimeError("injected fault (DKIFY_FAULT=sync)")
    owner_fields = {"kind", "version", "ref", "sha", "content_hash", "source", "visibility", "scope",
                    "requires_env", "requires_mcp_servers", "commands", "rules"}
    owners = {name: {**{k: v for k, v in record.get("owners", {}).get(name, {}).items() if k not in owner_fields}, **entry}
              for name, entry in owners.items()}
    changed = [c for c in own.changes if c[1] != SYNC_RECORD]
    if check and owners != record.get("owners", {}):
        changed.append(("rerender", "harness/plugin rendered-from record"))
    updated_record = {**record, "version": __version__, "stack": project_stack,
                      "files": new_record, "owners": owners, "blocks": blocks}
    if preview is not None:
        preview.update(refused=refused, record=updated_record)
    if not check:
        own.step = "the sync record"
        own.write(SYNC_RECORD, json.dumps(updated_record, indent=2, sort_keys=True) + "\n")
    for action, rel in changed if listed else ():
        emit.event(f"sync.{action}", f"  {action:<7} {rel}", path=rel, check=check)
    verb = "would change" if check else "changed"
    (emit.result if not quiet else (lambda payload, human=None: None))(
        {"project": str(root), "stack": project_stack, "changed": len(changed), "refused": refused, "check": check},
        f"{'up to date' if not changed else f'{len(changed)} file(s) {verb}'}"
        + (f"; {len(refused)} kept (see warnings)" if refused else ""),
    )
    if check:  # fail closed (#731): a kept edited render is drift `dkify sync` will not cure; a symlinked context file is the user's own choice (doctor says so)
        kept = [r for r in refused if not (root / r).is_symlink()]
        for rel in kept:
            emit.event("sync.refused", f"  refused {rel}: hand-edited or foreign, kept; restore it, or `dkify sync --force`", path=rel, check=True)
        return 1 if changed or kept else 0
    return 0
