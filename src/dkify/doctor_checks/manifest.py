"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx

from pathlib import Path


from dkify.doctor import (
    Finding,
    _typed_config_findings,
)


def launcher(ctx: "DoctorCtx") -> list[Finding]:

    findings: list[Finding] = []
    # Console-script names are insufficient: dk-cli historically installed an
    # entrypoint *named dkify*. uv receipts are the durable ownership record.
    import shutil as _launcher_shutil
    from dkify.launcher_ownership import claims_for

    dkify_launcher = _launcher_shutil.which("dkify")
    launcher_claims = claims_for(Path(dkify_launcher)) if dkify_launcher else []
    owners = sorted({claim.distribution for claim in launcher_claims})
    if any(owner != "dkify" for owner in owners):
        findings.append(
            Finding(
                "error",
                "DK047",
                "the dkify launcher has conflicting uv ownership",
                f"launcher={dkify_launcher}; claimants={', '.join(owners)}. The retired tool "
                "must be removed before restoring the supported launcher.",
                "uv tool uninstall dk-cli && uv tool install --force dkify",
            )
        )

    return findings


def portability(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.scaffold.rehome import scan as scan_stale

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK001 portability -------------------------------------------------
    stale = scan_stale(project_root)
    if stale:
        files = sorted({s.rel for s in stale})
        findings.append(
            Finding(
                "error",
                "DK001",
                f"{len(stale)} absolute path(s) point at a different checkout",
                "These were written when the project lived elsewhere. goose reports "
                "'recipe not found', which reads as a missing recipe rather than a wrong root. "
                f"Files: {', '.join(files)}",
                "dkify upgrade",
            )
        )

    return findings


def manifest(ctx: "DoctorCtx") -> list[Finding]:
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.artifacts import build_core_plan, build_pack_plan
    from dkify.scaffold.init import _find_templates_dir
    from dkify.packs import available_packs
    from dkify.scaffold.refresh import Mode, Status, apply
    from dkify.agents import INTEGRATIONS

    project_root = ctx.project_root
    config = ctx.config
    config_path = project_root / ".dk" / "config.yaml"
    agents = ctx.agents
    installed_packs = ctx.installed_packs
    findings: list[Finding] = []
    from dkify.command_bodies import MIGRATION
    if MIGRATION not in ctx.manifest.migrations:
        legacy = sorted((project_root / '.dk/commands').glob('*.md'))
        if legacy:
            findings.append(Finding('info', 'DK009', 'legacy .dk/commands/ bodies present; run dkify upgrade',
                                    ', '.join(str(p.relative_to(project_root)) for p in legacy),
                                    'dkify upgrade'))
    # ---- DK002-004 manifest ------------------------------------------------
    m = ctx.manifest
    if m.state == "future":
        findings.append(
            Finding(
                "error",
                "DK004",
                "the manifest was written by a newer dkify",
                f"schema {m.schema}; this build understands {mf.SCHEMA_VERSION}. Refusing to "
                "interpret it rather than rewriting it down and discarding what it recorded.",
                "pip install -U dkify",
            )
        )
    elif m.state == "invalid":
        findings.append(
            Finding(
                "error",
                "DK004",
                "the manifest has a sources row this dkify cannot trust",
                f"{m.problem}. Refusing to interpret or rewrite it: rebuilding it would drop "
                "the plugin's rendered-from record.",
                "fix or remove that row in .dk/manifest.json",
            )
        )
    else:
        if m.state == "absent":
            if config_path.exists():
                # FR-003: config.yaml present, manifest absent — a project scaffolded before
                # the manifest existed (or a clone of one). Adopt applies cleanly: it records
                # a baseline and writes no other files.
                findings.append(
                    Finding(
                        "warn",
                        "DK004",
                        "no .dk/manifest.json",
                        "Pre-manifest dkify project: .dk/config.yaml is here but predates "
                        "the manifest, so dkify cannot tell its own output from your edits "
                        "and will refuse to refresh anything.",
                        "dkify upgrade --adopt   # writes no files; then commit .dk/manifest.json",
                    )
                )
            else:
                # FR-003: no config.yaml AND no manifest. Nothing proves dkify scaffolded
                # this `.dk/`, so adopt has no configuration to adopt — suggesting it would
                # send the operator down a dead end (the manifest-based upgrade cannot tell
                # "ours" from "yours" without a config to seed from).
                findings.append(
                    Finding(
                        "warn",
                        "DK004",
                        "`.dk/` is not a dkify project",
                        "No .dk/config.yaml and no .dk/manifest.json: dkify cannot confirm "
                        "it scaffolded this directory, so there is nothing to upgrade or "
                        "adopt.",
                        "dkify init <name> --force   # fresh scaffold; files under .dk/ are backed up first",
                    )
                )
        elif m.state == "corrupt":
            findings.append(
                Finding(
                    "warn",
                    "DK004",
                    ".dk/manifest.json is unreadable",
                    "Treated as absent: nothing will be overwritten, but nothing can be "
                    "refreshed either.",
                    "dkify upgrade --adopt",
                )
            )

        if config_path.exists():
            try:
                templates_dir = ctx.templates_dir = _find_templates_dir()
                plan = ctx.plan = build_core_plan(
                    project_root,
                    config,
                    templates_dir,
                    agents=agents,
                    install_distributor=(config.get("distributor") or {}).get("mode")
                    == "on",
                    install_mesh=(config.get("mesh") or {}).get("mode", "off") != "off",
                    install_plane=bool((config.get("plane") or {}).get("enabled")),
                )
                registry = available_packs(templates_dir)
                pack_plan = []
                for slug in installed_packs:
                    entry = registry.get(slug) or next(
                        (x for x in registry.values() if x.get("slug") == slug), None
                    )
                    if entry is not None:
                        pack_plan.extend(
                            build_pack_plan(
                                project_root, slug, entry, templates_dir, agents=agents
                            )
                        )

                known = {a.rel for a in [*plan, *pack_plan]}
                if "goose" in agents:
                    known.update({".goose/env.sh", ".goose/slash-commands.yaml", ".goose/recipes/dk-status.yaml"})
                gaps = sorted(rel for rel in known
                              if (project_root / rel).is_file() and rel not in m.entries)
                if gaps:
                    findings.append(Finding("warn", "DK008", "a dkify-owned file is not in the manifest",
                                            ", ".join(gaps), "dkify upgrade"))

                # Reported SEPARATELY, because they are fixed by different commands. A single
                # "106 files are behind — run `dkify upgrade`" is worse than no finding: plain
                # `upgrade` does not touch pack files, so the operator runs it, sees nothing
                # change, and concludes the diagnostic is broken.
                for label, subplan, remedy in (
                    ("core", plan, "dkify upgrade"),
                    ("pack", pack_plan, "dkify pack refresh --all"),
                ):
                    if not subplan:
                        continue
                    report = apply(
                        subplan,
                        m,
                        project_root,
                        mode=Mode.CHECK,
                        dkify_version=__version__,
                    )
                    missing = report.of(Status.ADD)
                    behind = report.of(Status.UPDATE)
                    conflicts = report.of(Status.CONFLICT)
                    untracked = report.of(Status.UNTRACKED)
                    if missing:
                        findings.append(
                            Finding(
                                "warn",
                                "DK003",
                                f"{len(missing)} {label} file(s) the templates carry are not here",
                                ", ".join(o.artifact.rel for o in missing[:8])
                                + (" …" if len(missing) > 8 else ""),
                                remedy,
                            )
                        )
                    if behind:
                        findings.append(
                            Finding(
                                "warn",
                                "DK003",
                                f"{len(behind)} {label} file(s) are behind the current templates",
                                ", ".join(o.artifact.rel for o in behind[:8])
                                + (" …" if len(behind) > 8 else ""),
                                remedy,
                            )
                        )
                    if conflicts:
                        findings.append(
                            Finding(
                                "warn",
                                "DK002",
                                f"{len(conflicts)} {label} file(s) changed both here and upstream",
                                ", ".join(o.artifact.rel for o in conflicts[:8])
                                + (" …" if len(conflicts) > 8 else ""),
                                f"{remedy} --check --diff   # then --force to take the template's",
                            )
                        )
                    if untracked:
                        # #43: "cannot tell whether this is ours or your edit" is
                        # informational for a config file but load-bearing for a command
                        # body an agent will execute. The projects that classify their
                        # rendered surfaces as UNTRACKED are exactly the old ones — the
                        # ones most likely to be stale — so command surfaces get warn,
                        # and the remedy is `dkify upgrade`, NOT `--adopt` (which would
                        # bless the stale bytes as canonical).
                        from dkify.agents import INTEGRATIONS

                        surface_prefixes = {
                            str(
                                INTEGRATIONS[a]()
                                .command_dir(project_root)
                                .relative_to(project_root)
                            )
                            for a in agents
                            if a in INTEGRATIONS
                        }
                        surfaces = [
                            o
                            for o in untracked
                            if any(
                                o.artifact.rel.startswith(p + "/")
                                for p in surface_prefixes
                            )
                        ]
                        findings.append(
                            Finding(
                                "warn" if surfaces else "info",
                                "DK002",
                                f"{len(untracked)} {label} file(s) have no recorded history",
                                (
                                    f"{len(surfaces)} look(s) like rendered agent command "
                                    f"surfaces dkify cannot verify. "
                                    if surfaces
                                    else ""
                                )
                                + "dkify cannot tell whether these are its output or your edits.",
                                "dkify upgrade"
                                if surfaces
                                else "dkify upgrade --adopt",
                            )
                        )
            except Exception as e:  # pragma: no cover — diagnosis must not itself fail
                findings.append(
                    Finding(
                        "info",
                        "DK003",
                        "could not compare against the templates",
                        str(e),
                        "",
                    )
                )

    return findings


def typed_config(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK006 typed config fields ----------------------------------------
    findings.extend(_typed_config_findings(project_root))

    return findings


def version_pin(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.pin import evaluate

    verdict = evaluate(ctx.project_root)
    if verdict.kind not in {"warn", "refuse"}:
        return []
    return [Finding("warn" if verdict.kind == "warn" else "error", "DK054",
                    "project version pin differs or is invalid", verdict.message,
                    "dkify upgrade" if verdict.pinned else "dkify doctor")]
