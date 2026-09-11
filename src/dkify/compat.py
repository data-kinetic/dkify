"""Supported `dk` compatibility surface; retired platform verbs remain explicit. [NOLOG]"""
from __future__ import annotations

import sys

ALIASES = {"login": ("auth", "login"), "logout": ("auth", "logout"), "whoami": ("auth", "status")}
SUPPORTED = {"auth", "doctor", "mesh", "fleet", "feature", "telemetry", "store", "graph", "conductor", "check", "--version", "-v"}
DEFERRED = {"init", "create", "adopt", "onboard", "promote", "preview", "data", "llm", "labels", "status", "list", "review", "provision", "plugin", "commands", "self-update"}


def translate(arguments: list[str]) -> list[str]:
    if not arguments or arguments[0] in ("--help", "-h"):
        return []
    command, *rest = arguments
    if command in ALIASES:
        return [*ALIASES[command], *rest]
    if command in SUPPORTED:
        return arguments
    if command in DEFERRED:
        extra = " Use dkify init for local project scaffolding." if command in ("init", "create") else ""
        raise ValueError(f"The retired platform command 'dk {command}' is deferred in this baseline.{extra} See contracts/cli-migration.md.")
    raise ValueError(f"Unsupported dk command '{command}'. Use dk --help or the explicit dkify command.")


def main() -> None:
    try:
        arguments = translate(sys.argv[1:])
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
    if not arguments:
        print("dk compatibility: login, logout, whoami; auth, doctor, mesh, fleet, feature, telemetry, store, graph, conductor, check.")
        print("Platform provisioning and promotion verbs are deferred. dkify --help lists the complete current CLI.")
        return
    from dkify.cli import app
    app(args=arguments, prog_name="dk")
