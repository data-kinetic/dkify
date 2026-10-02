"""One project-version verdict for CLI, MCP, and execution boundaries. [NOLOG]"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shlex
from typing import Literal

import typer
from packaging.version import InvalidVersion, Version
from typer.core import TyperGroup
from dkify.config.resolve import read_raw

from dkify.release_baseline import installed_identity

EXEMPT = {(word,) for word in (
    "--version", "init", "upgrade", "migrate", "doctor", "fleet", "upgrades", "auth", "namespace",
)}


@dataclass(frozen=True)
class Verdict:
    kind: Literal["none", "ok", "warn", "refuse"]
    pinned: str | None
    installed: str
    provenance: str
    sha: str | None
    message: str


class PinRefusal(ValueError):
    """Safe operator-facing message; never contains request or credential arguments."""


def project_config(root: Path) -> Path | None:
    root = Path(root).resolve()
    for parent in (root, *root.parents):
        path = parent / ".dk/config.yaml"
        if path.exists() or path.is_symlink():
            return path
    return None


def _read_pin(path: Path) -> str | None:
    if not path.is_file():
        raise PinRefusal("Invalid .dk/config.yaml; repair it and run dkify doctor.")
    try:
        data = read_raw(".dk/config.yaml", path.parent.parent, reject_empty=True)
    except (OSError, UnicodeError, ValueError):
        raise PinRefusal("Invalid .dk/config.yaml; repair it and run dkify doctor.") from None
    if not isinstance(data, dict):
        raise PinRefusal("Invalid .dk/config.yaml: expected a mapping; repair it and run dkify doctor.")
    if "version" not in data:
        return None  # Historical projects did not declare a pin.
    value = data["version"]
    if not isinstance(value, str) or not value.strip():
        raise PinRefusal("Invalid .dk/config.yaml:version; set a PEP 440 version and run dkify doctor.")
    try:
        Version(value)
    except InvalidVersion:
        raise PinRefusal("Invalid .dk/config.yaml:version; set a PEP 440 version and run dkify doctor.") from None
    return value.strip()


def evaluate(project_root: Path, identity: dict | None = None) -> Verdict:
    identity = installed_identity() if identity is None else identity
    installed = identity.get("version", "")
    provenance = identity.get("provenance", "unknown")
    sha = identity.get("sha")
    pinned = None
    def verdict(kind, message=""):
        return Verdict(kind, pinned, installed, provenance, sha, message)
    path = project_config(project_root)
    if path is None:
        return verdict("none")
    try:
        pinned = _read_pin(path)
        if pinned is None:
            return verdict("none")
        try:
            current = Version(installed)
        except (InvalidVersion, TypeError):
            # Do not echo an invalid marker or raw config into shell remedies.
            installed = "unknown"
            raise PinRefusal("Invalid installed dkify version; reinstall dkify and run dkify doctor.") from None
    except PinRefusal as exc:
        return verdict("refuse", str(exc))
    if Version(pinned) == current:
        return verdict("ok")
    if provenance == "editable-source":
        return verdict("warn", f"running dkify {sha or 'unknown'} from source; project pins {pinned}")
    return verdict("refuse", (
        f"This project pins dkify {pinned}; installed is {installed}.\n"
        f"  run: uvx dkify@{Version(pinned)}\n"
        f"  or:  dkify upgrade   (moves the pin to {installed})"
    ))


def require(project_root: Path) -> Verdict:
    """Programmatic launch guard; its exception can use the caller's existing result contract."""
    result = evaluate(project_root)
    if result.kind == "refuse":
        raise PinRefusal(result.message)
    if result.kind == "warn":
        typer.echo(result.message, err=True)
    return result


def upgrade_version(project_root: Path) -> str:
    """Validate before ANY migration writes, even for editable installs and --adopt."""
    identity = installed_identity()
    try:
        installed = identity["version"]
        current = Version(installed)
    except (KeyError, TypeError, InvalidVersion):
        raise PinRefusal("Invalid installed dkify version; reinstall dkify and run dkify doctor.") from None
    path = project_config(project_root)
    pinned = _read_pin(path) if path is not None else None
    if pinned is not None and Version(pinned) > current:
        raise PinRefusal("project pins a newer dkify; install it")
    return installed


class PinGroup(TyperGroup):
    def parse_args(self, ctx, args):
        # Refresh uses raw argv for its side-effect exemptions. Pin discovery uses
        # the parsed tail, so root options cannot hide a recovery command or help.
        ctx.meta["pin_argv"] = tuple(args)
        remaining = super().parse_args(ctx, args)
        ctx.meta["pin_command_args"] = tuple(remaining)
        return remaining

    def invoke(self, ctx):
        # A manifest no writer may act on (`future`, or an untrusted `sources` row) can
        # surface from any of the load-then-save paths. Every command ends the same way:
        # the reason on stderr and exit 1, never a traceback and never a write.
        from dkify.scaffold.manifest import ManifestRefused

        try:
            return super().invoke(ctx)
        except ManifestRefused as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from None


def enforce(ctx) -> None:
    argv = ((ctx.invoked_subcommand, *ctx.meta.get("pin_command_args", ()))
            if ctx.invoked_subcommand else ())
    if (ctx.resilient_parsing or not argv
            or any(tuple(argv[:len(prefix)]) == prefix for prefix in EXEMPT)):
        return
    command = ctx.command
    command_path = []
    for word in argv:
        if word == "--help":
            return
        if not isinstance(command, TyperGroup):
            break
        child = command.get_command(ctx, word)
        if child is None:
            break
        command_path.append(word)
        command = child
    if ctx.invoked_subcommand == "mcp":
        # Transport must start. Each tool is guarded using its explicit project root.
        return
    result = evaluate(Path.cwd())
    if result.kind not in {"warn", "refuse"}:
        return
    message = result.message
    if result.kind == "refuse" and "  run: uvx " in message:
        # Replay only catalog command words: arbitrary args can contain secrets even
        # without names such as --token. The operator can re-add their private args.
        if command_path:
            message = message.replace(f"dkify@{Version(result.pinned)}\n",
                                      f"dkify@{Version(result.pinned)} {shlex.join(command_path)}\n")
    typer.echo(message, err=True)
    if result.kind == "refuse":
        raise typer.Exit(3)
