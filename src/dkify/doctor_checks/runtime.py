"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx

import shutil
import subprocess


from dkify.doctor import (
    Finding,
    _DEPENDENCY_PROBE,
    _KNOWN_REMOTE_ORGS,
    _declared_distributions,
    _remote_owner,
)


def runtime_base(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.packs import divergence_message, runtime_base_orphans

    project_root = ctx.project_root
    installed_packs = ctx.installed_packs
    findings: list[Finding] = []
    # ---- DK005 runtime base ------------------------------------------------
    if installed_packs:
        try:
            orphans = runtime_base_orphans(project_root)
            if orphans:
                findings.append(
                    Finding(
                        "warn",
                        "DK005",
                        f"{len(orphans)} file(s) in .dk/runtime-base/ are not in the template",
                        divergence_message(project_root, orphans),
                        "upstream them into templates/scaffold-runtime-base/, or "
                        "`dkify upgrade --force` having read that list",
                    )
                )
        except Exception:  # pragma: no cover
            pass

    return findings


def declared_dependencies(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    shared_venv = project_root / ".dk" / ".venv"
    findings: list[Finding] = []
    # ---- DK048: a venv that exists but is behind the project's own declaration ------
    # DK016 above asks whether the venv is THERE. This asks whether it is still CURRENT.
    # A venv merely behind `pyproject.toml` has every directory and every binary in
    # place, so DK016 passes, and it fails only at import time — which for a test suite
    # means COLLECTION errors rather than failures. Observed after a pull that added a
    # dependency: 62 modules failed to collect on one missing package while doctor
    # reported 0 to fix and check reported 120/120. See issue #172.
    #
    # Scoped to projects that declare dependencies of their own. A scaffolded project
    # has no `pyproject.toml` and its `.dk/.venv` is a runtime for packs and gate tools,
    # not a place dkify is installed — probing for dkify there would be a false positive
    # on nearly every real project, which is worse than the gap being closed.
    project_pyproject = project_root / "pyproject.toml"
    if shared_venv.exists() and project_pyproject.is_file():
        probe = shared_venv / "bin" / "python"
        declared = _declared_distributions(project_pyproject)
        if probe.is_file() and declared:
            try:
                result = subprocess.run(
                    [str(probe), "-c", _DEPENDENCY_PROBE, *declared],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                result = None
                reason = f"{type(exc).__name__}: {exc}"
            else:
                reason = (result.stderr.strip().splitlines() or ["no output"])[-1]
            # A probe that did not RUN is not a probe that found nothing. The venv's own
            # interpreter failing to start is the same failure class DK048 exists for —
            # every path resolves, nothing imports — so its silence must not read as a
            # pass. Seen on macOS: a copied uv-managed CPython launcher dies in dyld
            # before printing a byte, and the earlier stdout-only read called that healthy.
            if result is None or result.returncode != 0:
                findings.append(
                    Finding(
                        "warn",
                        "DK048",
                        ".dk/.venv's interpreter does not run",
                        f"{probe} exited without answering the dependency probe "
                        f"({reason}). The venv exists and its binaries resolve, so "
                        "DK016 passes — but nothing in it can import. Usually the venv "
                        "was copied or its base interpreter moved; rebuild it.",
                        'rm -rf .dk/.venv && uv venv .dk/.venv && '
                        'VIRTUAL_ENV=.dk/.venv uv pip install -e ".[dev]"',
                    )
                )
                return findings
            absent = result.stdout.strip()
            if absent:
                findings.append(
                    Finding(
                        "warn",
                        "DK048",
                        ".dk/.venv is behind this project's declared dependencies",
                        f"Not installed in {shared_venv}: {absent}. The venv exists and "
                        "its binaries resolve, so DK016 passes — this fails at import "
                        "time, which surfaces as test COLLECTION errors rather than "
                        "failures. Usually means the venv predates a dependency added "
                        "since it was built.",
                        'VIRTUAL_ENV=.dk/.venv uv pip install -e ".[dev]"',
                    )
                )

    return findings


def graph(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK026 the dependency graph ----------------------------------------
    #
    # A stale graph is worse than no graph: `dk-swarm` executes its wave plan, and a plan
    # computed from a tasks.md that has since changed is confidently wrong. The graph is
    # committed and deterministic, so this is a content comparison, not a guess.
    from dkify.graph import load_graph, staleness as _graph_staleness

    _graph = load_graph(project_root)
    if _graph is not None:
        _stale = _graph_staleness(project_root, _graph)
        if _stale:
            findings.append(
                Finding(
                    "warn",
                    "DK026",
                    f"the dependency graph is stale ({len(_stale)} input(s) changed)",
                    ", ".join(_stale[:3]) + (" …" if len(_stale) > 3 else ""),
                    "dkify graph build",
                )
            )
        else:
            _errors = [d for d in _graph.diagnostics if d.level == "error"]
            if _errors:
                findings.append(
                    Finding(
                        "warn",
                        "DK026",
                        f"the dependency graph has {len(_errors)} error(s)",
                        "; ".join(d.message for d in _errors[:2]),
                        "dkify graph cycles   # then fix the tasks.md rows it names",
                    )
                )

    return findings


def telemetry(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK045 telemetry state (beside DK027) ------------------------------
    #
    # `doctor` is where "no silent or unexplained state" (FR-013) is enforced. The
    # telemetry block ships dormant, so a project that never opted in gets no finding at
    # all — the default is the explanation. But the moment telemetry is enabled, two
    # things deserve a plain sentence:
    #
    #   1. WHY `otlp.enabled` is still false. OTLP is the only internet-facing ingest
    #      path, and its tenant partition (data-kinetic/dk-alchemy#1597) is still open, so
    #      there is no tenant-safe place to send OTLP-shaped spans yet. `enable` and the
    #      consent gate keep the sink off until that lands; a user who enabled telemetry
    #      and sees OTLP silent must be told it is deliberate, not broken.
    #   2. An out-of-org remote, WARNED (not refused). Telemetry egress is governed by the
    #      whitelist projection (what leaves), not by which repo sends, so an enabled repo
    #      whose origin is outside the known Data Kinetic orgs is a thing to look at, not a
    #      hard block — refusal would make telemetry unusable for legitimate out-of-org
    #      repos (plan §7.3, D005; flip to refuse is a one-line change if product says so).
    #
    # Both read through `dkify.telemetry.consent` and `dkify.telemetry.remote` — the same
    # code the exporter consults — so `doctor` can never disagree with the gate about what
    # "enabled" means, and the remote URL stays a local diagnostic input (never a payload
    # field, `[PRIVY]`).
    from dkify.telemetry.consent import enabled as _telem_enabled
    from dkify.telemetry.consent import telemetry_config as _telemetry_config
    from dkify.telemetry.remote import repo_remote as _repo_remote

    _telem_block = _telemetry_config(project_root)
    if _telem_block.get("enabled"):
        _otlp = _telem_block.get("otlp") or {}
        if not (isinstance(_otlp, dict) and _otlp.get("enabled")):
            findings.append(
                Finding(
                    "info",
                    "DK045",
                    "telemetry.otlp.enabled is false — OTLP egress is off by design",
                    "Telemetry is enabled but the OTLP sink is deliberately off: the OTLP "
                    "tenancy partition (data-kinetic/dk-alchemy#1597) is still open, so there "
                    "is no tenant-safe ingest path for OTLP-shaped spans. This is expected, "
                    "not broken — nothing OTLP-shaped leaves this machine until that lands, "
                    "and any other enabled sink (events) still exports via the outbox.",
                    "no action — tracked as data-kinetic/dk-alchemy#1597; dkify flips "
                    "otlp.enabled to true when it lands",
                )
            )

        # Telemetry counts as effectively on only when the three-key gate passes AND at
        # least one sink is live (consent.enabled). Only then is an out-of-org origin worth
        # a sentence — with every sink off, nothing egresses and the remote is moot.
        if _telem_enabled(project_root):
            _url = _repo_remote(project_root)
            _owner = _remote_owner(_url) if _url else None
            if _owner is not None and _owner not in _KNOWN_REMOTE_ORGS:
                findings.append(
                    Finding(
                        "warn",
                        "DK045",
                        f"telemetry is enabled for a repo outside the known orgs ({_owner})",
                        f"This checkout's origin resolves to '{_owner}', which is not one of "
                        "the Data Kinetic orgs dkify's telemetry backend serves "
                        f"({', '.join(sorted(_KNOWN_REMOTE_ORGS))}). With telemetry on, "
                        "scrubbed payloads are attributed to this org_id and sent to the "
                        "Data Kinetic ingest path. Warned, not refused: egress is gated by "
                        "the whitelist projection, and refusing would block legitimate "
                        "out-of-org repos — but confirm this repo is meant to send.",
                        "if this repo should send telemetry, leave it on; otherwise set "
                        "telemetry.enabled: false in .dk/config.yaml",
                    )
                )

    return findings


def credentials(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK022 credentials -------------------------------------------------
    if (project_root / ".env.local").exists() and shutil.which("git"):
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", ".env.local"],
            cwd=project_root,
            capture_output=True,
        )
        if tracked.returncode == 0:
            findings.append(
                Finding(
                    "error",
                    "DK022",
                    ".env.local is tracked by git",
                    "It holds real credentials and the committed template is .env.example.",
                    "git rm --cached .env.local   # then rotate anything it contained",
                )
            )

    return findings


def machine_local(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK049 machine-local files tracked by git (#452) -------------------
    # `.gitignore` names them, but a rule cannot untrack a file committed before it existed,
    # so every machine rewrites the tracked copy with its own absolute paths: a dirty tree
    # here, DK001 on the next checkout that pulls it.
    from dkify.scaffold.init import tracked_machine_local

    for rel in tracked_machine_local(project_root):
        findings.append(
            Finding(
                "warn",
                "DK049",
                f"{rel} is machine-local but tracked by git",
                "Every machine writes its own copy (absolute paths), and `.gitignore` has no "
                "effect on a tracked file. Rehome rewrites it here and the tree goes dirty; "
                "commit that and the next checkout reports DK001.",
                f"git rm --cached {rel}   # or `dkify upgrade`; the file stays on disk. "
                "Then commit",
            )
        )

    return findings
