"""`dkify upgrade`: move this installation to another build by reinstalling it.

An installation is reproducible from where it came from: `install.sh` stamps `_build.json` with the commit, the ref
and the repository, and `uv tool install` builds exactly that again. So "upgrade" is a reinstall, and the reviewed
transaction this module used to carry — a plan, an apply, a resume, a rollback and a journal around them — has nothing
left to do in a hub where dkify is a pinned subtree copy. `--check` keeps the one question that still has an answer:
is the build I am running the build the pin names?

The command writes nothing into this installation: it builds a stamped checkout in a temporary directory the way
`install.sh` does (a build with no stamp cannot say what it is), hands it to `uv tool install`, and lets the newly
installed binary publish the share with `setup --sync-all`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

from dkify.scaffold import UPSTREAM  # the one trusted source; a stamp without a repository is the hub's own

COMMIT = re.compile(r"[0-9a-f]{40}\Z")
PYTHON = "3.14"  # install.sh pins the interpreter: one build, one version


class UpgradeError(Exception):
    """A precondition the command cannot meet. The message names it, and nothing has been changed."""


def installed_identity() -> dict | None:
    """What this installation says it is: the stamp `install.sh` wrote, `None` for an unstamped checkout.

    An unreadable stamp is neither: it is the trace of an interrupted install, and refusing it is the only honest
    answer, because reinstalling over it is the fix.
    """
    from dkify import __version__, build_receipt

    stamp = build_receipt()
    if stamp is None:
        return None
    if not stamp:
        raise UpgradeError("the install stamp is unreadable (an interrupted install): reinstall with install.sh")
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
        done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        raise UpgradeError(f"{argv[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise UpgradeError(f"{' '.join(argv[:3])} … did not finish within 600 s") from None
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


def _commit_of(tree: Path) -> str | None:
    try:
        return _run(["git", "-C", str(tree), "rev-parse", "HEAD"]).strip() or None
    except UpgradeError:
        return None


def local_identity(directory: Path) -> dict:
    """A local tree's commit and the version its manifest declares; a plain directory has a version and no commit."""
    version = None
    try:
        version = tomllib.loads((directory / "pyproject.toml").read_text()).get("project", {}).get("version")
    except (OSError, ValueError):
        pass
    return {"kind": "path", "source": str(directory), "version": version, "commit": _commit_of(directory), "ref": None}


def target(source_path: str | None, ref: str | None) -> dict:
    """What to move to: `--path` when given, else the stamped repository with the stamped or the given ref."""
    if source_path:
        directory = Path(source_path).expanduser().absolute()
        if not directory.is_dir():
            raise UpgradeError(f"--path {directory} is not a directory")
        return local_identity(directory)
    installed = installed_identity()
    if installed is None:
        raise UpgradeError("no install stamp: this installation was not made by install.sh, so pass --path "
                           "(or reinstall with install.sh, which stamps what it installs)")
    if not ref and installed.get("ref") == "local" and installed.get("commit"):
        return {"kind": "path", "source": installed.get("source") or installed["repository"],
                "version": installed.get("version"), "commit": installed["commit"], "ref": None}
    wanted_ref = ref or installed.get("ref")
    if not wanted_ref:
        raise UpgradeError(f"the stamp records no ref; pass --ref against {installed['repository']}")
    commit = remote_commit(installed["repository"], wanted_ref)
    if commit is None:
        raise UpgradeError(f"{installed['repository']} has no tag or branch {wanted_ref!r}")
    return {"kind": "ref", "source": installed["repository"], "version": None, "commit": commit, "ref": wanted_ref}


def same(installed: dict | None, wanted: dict) -> bool:
    """Equal only when both sides name the same commit.

    A version string is not evidence that the content matches — a directory export of another tree carries the same
    version — so a target whose commit cannot be read compares unequal and is reinstalled.
    """
    if installed is None:
        return False
    return bool(wanted.get("commit")) and wanted["commit"] == installed.get("commit")


def checkout(wanted: dict, work: Path) -> Path:
    """Build the target the way `install.sh` does: a checkout stamped with what it is, so the install can say so."""
    tree = work / "checkout"
    if wanted["kind"] == "path":
        shutil.copytree(wanted["source"], tree, symlinks=True)
        commit = wanted.get("commit")  # the copy has no .git; the source's own commit is what was asked for
        try:  # a package inside a repository: the stamp names the repository, so `--check` can read it back
            top = _run(["git", "-C", str(wanted["source"]), "rev-parse", "--show-toplevel"]).strip()
        except UpgradeError:
            top = ""
        repository = (Path(top) if top else Path(wanted["source"])).resolve().as_uri()
    else:
        _run(["git", "clone", "--quiet", wanted["source"], str(tree)])
        _run(["git", "-C", str(tree), "checkout", "--quiet", wanted["commit"]])
        repository = wanted["source"]
        commit = _commit_of(tree)
    if wanted.get("commit") and commit != wanted["commit"]:
        raise UpgradeError(f"the checkout is at {commit or 'no commit'}, not {wanted['commit']}")
    if commit is None:
        return tree  # a plain directory: it installs unstamped, and `--check` will keep saying so
    package = tree / "src/dkify"
    if not package.is_dir():
        raise UpgradeError(f"{wanted['source']} is not a dkify source tree: no src/dkify")
    (package / "_build.json").write_text(json.dumps({"sha": commit, "ref": wanted.get("ref") or "local", "repository": repository,
                        "source": str(wanted["source"])})
                                        + "\n")
    return tree


def install_argv(tree: Path) -> list[str]:
    return ["uv", "tool", "install", "--force", "--quiet", "--python", PYTHON, str(tree)]


def tool_bin() -> Path:
    try:
        return Path(_run(["uv", "tool", "dir", "--bin"]).strip())
    except UpgradeError:
        return Path.home() / ".local" / "bin"


def run(args) -> int:
    from dkify import emit

    try:
        wanted = target(args.path, args.ref)
        installed = installed_identity()
    except UpgradeError as exc:
        emit.event("upgrade.target", str(exc))
        return 2
    emit.event("upgrade.target", f"installed {describe(installed)}; target {describe(wanted)}")
    if same(installed, wanted):
        emit.event("upgrade.result", f"already at {describe(wanted)}")
        return 0
    if args.check:
        emit.event("upgrade.install", f"would run: uv tool install --force --quiet --python {PYTHON} "
                                      f"<stamped checkout of {wanted['source']}>")
        return 1
    with tempfile.TemporaryDirectory(prefix="dkify-upgrade-") as work:
        try:
            tree = checkout(wanted, Path(work))
        except UpgradeError as exc:
            emit.event("upgrade.result", f"{exc}; nothing was installed")
            return 2
        emit.event("upgrade.install", f"running: {' '.join(install_argv(tree))}")
        try:
            _run(install_argv(tree))
        except UpgradeError as exc:
            emit.event("upgrade.result", f"{exc}; the previous installation is unchanged")
            return 2
    binary = tool_bin() / "dkify"
    try:
        _run([str(binary), "setup", "--sync-all"])  # the new binary publishes the share; this process never does
        reported = _run([str(binary), "--version"]).strip()
    except UpgradeError as exc:
        emit.event("upgrade.result", f"the tool was installed but its share refresh failed: {exc}")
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
