"""`dkify upgrade`: move this installation to another build by reinstalling it.

An installation is reproducible from where it came from: `install.sh` stamps `_build.json` with the commit, the ref
and the repository, and `uv tool install` builds exactly that again. So "upgrade" is a reinstall, and the reviewed
transaction this module used to carry — a plan, an apply, a resume, a rollback and a journal around them — has nothing
left to do in a hub where dkify is a pinned subtree copy. `--check` keeps the one question that still has an answer:
is the build I am running the build the pin names?

The command writes nothing itself: `uv` owns the tool environment and the newly installed binary publishes the share
(`setup --sync-all`), in the order `install.sh` runs them.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import tomllib

from dkify.scaffold import UPSTREAM  # the one trusted source; a stamp without a repository is the hub's own

COMMIT = re.compile(r"[0-9a-f]{40}\Z")
PYTHON = "3.14"  # install.sh pins the interpreter: one build, one version


class UpgradeError(Exception):
    """A precondition the command cannot meet. The message names it, and nothing has been changed."""


def installed_identity() -> dict | None:
    """What this installation says it is: the stamp `install.sh` wrote, or None for an unstamped checkout."""
    from dkify import __version__, build_receipt

    stamp = build_receipt()
    if not stamp:
        return None
    return {"version": __version__, "commit": stamp.get("sha"), "ref": stamp.get("ref"),
            "repository": stamp.get("repository") or UPSTREAM}


def describe(identity: dict | None) -> str:
    if identity is None:
        return "an unstamped checkout"
    bits = [str(identity.get("version") or "version unknown")]
    if identity.get("commit"):
        bits.append(str(identity["commit"])[:12])
    if identity.get("ref"):
        bits.append(f"at {identity['ref']}")
    return " ".join(bits)


def _run(argv: list[str], cwd: Path | None = None) -> str:
    """One child, no shell, no inherited git rewrites: the same discipline `install.sh` keeps."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    try:
        done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        raise UpgradeError(f"{argv[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise UpgradeError(f"{' '.join(argv[:3])} … did not finish within 300 s") from None
    if done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise UpgradeError(said[-1] if said else f"{' '.join(argv[:3])} … failed")
    return done.stdout


def remote_commit(repository: str, ref: str) -> str | None:
    """The commit `ref` names on `repository`, without fetching a tree; None when the ref is not there."""
    if COMMIT.fullmatch(ref):
        return ref
    listing = _run(["git", "ls-remote", repository, f"refs/tags/{ref}", f"refs/heads/{ref}"])
    found = {}
    for line in listing.splitlines():
        sha, _, name = line.partition("\t")
        if name in (f"refs/tags/{ref}", f"refs/heads/{ref}") and COMMIT.fullmatch(sha):
            found[name] = sha
    for name in (f"refs/tags/{ref}", f"refs/heads/{ref}"):  # a tag wins over a branch of the same name
        if name in found:
            return found[name]
    return None


def local_identity(directory: Path) -> dict:
    """A local tree's commit and the version its manifest declares; a plain directory has a version and no commit."""
    version = None
    try:
        version = tomllib.loads((directory / "pyproject.toml").read_text()).get("project", {}).get("version")
    except (OSError, ValueError):
        pass
    try:
        commit = _run(["git", "-C", str(directory), "rev-parse", "HEAD"]).strip() or None
    except UpgradeError:
        commit = None  # not a repository: a directory install has a version and nothing to compare by commit
    return {"kind": "path", "source": str(directory), "version": version, "commit": commit, "ref": None}


def target(source_path: str | None, ref: str | None) -> dict:
    """What to move to: `--path` when given, else the stamped repository with the stamped or the given ref."""
    if source_path:
        directory = Path(source_path).expanduser().absolute()
        if not directory.is_dir():
            raise UpgradeError(f"--path {directory} is not a directory")
        return local_identity(directory)
    installed = installed_identity()
    if installed is None:
        raise UpgradeError("no install stamp: this installation was not made by install.sh, so pass --ref or --path")
    wanted_ref = ref or installed.get("ref")
    if not wanted_ref:
        raise UpgradeError(f"the stamp records no ref; pass --ref against {installed['repository']}")
    commit = remote_commit(installed["repository"], wanted_ref)
    if commit is None:
        raise UpgradeError(f"{installed['repository']} has no tag or branch {wanted_ref!r}")
    return {"kind": "ref", "source": installed["repository"], "version": None, "commit": commit, "ref": wanted_ref}


def install_argv(wanted: dict) -> list[str]:
    """The exact reinstall command, built from the target alone so `--check` can print it without running it."""
    source = (wanted["source"] if wanted["kind"] == "path"
              else f"git+{wanted['source']}@{wanted['commit']}")
    return ["uv", "tool", "install", "--force", "--quiet", "--python", PYTHON, source]


def same(installed: dict | None, wanted: dict) -> bool:
    """Equal when the commits match, or — for a directory install, which has no commit — when the versions do."""
    if installed is None:
        return False
    if wanted.get("commit") and installed.get("commit"):
        return wanted["commit"] == installed["commit"]
    return bool(wanted.get("version")) and wanted["version"] == installed.get("version")


def tool_bin() -> Path:
    try:
        return Path(_run(["uv", "tool", "dir", "--bin"]).strip())
    except UpgradeError:
        return Path.home() / ".local" / "bin"


def run(args) -> int:
    from dkify import emit

    try:
        wanted = target(args.path, args.ref)
    except UpgradeError as exc:
        emit.event("upgrade.target", str(exc))
        return 2
    installed = installed_identity()
    emit.event("upgrade.target", f"installed {describe(installed)}; target {describe(wanted)}")
    if same(installed, wanted):
        emit.event("upgrade.result", f"already at {describe(wanted)}")
        return 0
    argv = install_argv(wanted)
    if args.check:
        emit.event("upgrade.install", f"would run: {' '.join(argv)}")
        return 1
    emit.event("upgrade.install", f"running: {' '.join(argv)}")
    try:
        _run(argv)
        binary = tool_bin() / "dkify"
        _run([str(binary), "setup", "--sync-all"])  # the new binary publishes the share; this process never does
        reported = _run([str(binary), "--version"]).strip()
    except UpgradeError as exc:
        emit.event("upgrade.result", f"{exc}; the previous installation is unchanged")
        return 2
    emit.event("upgrade.result", f"installed {reported}")
    return 0


def register(sub) -> None:
    parser = sub.add_parser("upgrade", help="reinstall dkify from the hub tree or a tag")
    parser.add_argument("--check", action="store_true",
                        help="report the difference and the command it would run; change nothing")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--ref", default=None, metavar="REF",
                        help="target branch, tag or commit on the repository the installation came from")
    source.add_argument("--path", default=None, metavar="DIR", help="target a local tree instead of the repository")
    parser.set_defaults(fn=run)
