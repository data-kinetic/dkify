"""Project doctor checks. [NOLOG]"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import DoctorCtx


from dkify.doctor import (
    Finding,
    _pack_manifest,
)


def pack_environment(ctx: "DoctorCtx") -> list[Finding]:
    project_root = ctx.project_root
    shared_venv = project_root / ".dk" / ".venv"
    findings: list[Finding] = []
    # ---- DK016 shared gate environment -----------------------------------
    # ---- #63 (S4b): gates that resolve their tools through .dk/.venv ---------
    # The shared venv used to be checked only INSIDE the packs loop, so a project with
    # `packs: []` — whose shipped gates still resolve `${DK_VENV:-.dk/.venv}/bin/pytest`
    # — was checked by nothing, and every task exited 127 and rolled the work back.
    # Key the check on "do THIS project's gates reference the venv?", not on whether
    # packs are installed; the preflight (`gates.preflight`) is the implement-time half,
    # this is the operator-time half (issue #63).
    from dkify.pipeline.gates import load_gates

    gates_reference_venv = any(
        "DK_VENV" in g.command or ".dk/.venv" in g.command
        for g in load_gates(project_root)
    )
    if gates_reference_venv and not shared_venv.exists():
        findings.append(
            Finding(
                "warn",
                "DK016",
                "gates resolve their tools through .dk/.venv, which does not exist",
                "Every task's gates will exit 127 ('command not found'); dkify implement "
                "refuses to dispatch until this is fixed.",
                "bash .dk/scripts/bash/setup-runtime.sh",
            )
        )

    return findings


def packs(ctx: "DoctorCtx") -> list[Finding]:
    from dkify.scaffold.env import env_set, read_env_local
    from dkify.packs import pack_dir
    from dkify.services import read_state

    project_root = ctx.project_root
    project_name = ctx.project_name
    installed_packs = ctx.installed_packs
    env_local = read_env_local(project_root)
    shared_venv = project_root / ".dk" / ".venv"
    findings: list[Finding] = []
    provisioned = read_state().get("provisioned") or {}
    # ---- DK010-DK015 installed packs -------------------------------------
    for slug in installed_packs:
        try:
            path = pack_dir(project_root, slug)
        except RuntimeError as e:
            findings.append(
                Finding(
                    "error",
                    "DK013",
                    f"pack '{slug}' exists in both layouts",
                    str(e),
                    f"delete whichever of .dk/packs/{slug}/ or .dk-{slug}/ is stale",
                )
            )
            continue
        if not path.is_dir():
            findings.append(
                Finding(
                    "error",
                    "DK011",
                    f"pack '{slug}' is in config.yaml but not on disk",
                    f"expected {path.relative_to(project_root)}/",
                    f"dkify pack add {slug}",
                )
            )
            continue

        manifest = _pack_manifest(path) or {}
        requires = manifest.get("requires") or {}

        missing_env = [
            v for v in (requires.get("env") or []) if not env_set(v, env_local)
        ]
        if missing_env:
            findings.append(
                Finding(
                    "warn",
                    "DK014",
                    f"pack '{slug}': {len(missing_env)} required env var(s) unset",
                    ", ".join(missing_env),
                    "cp .env.example .env.local   # then fill them in",
                )
            )

        if "postgres" in (requires.get("services") or []):
            if f"{project_name}/{slug}" not in provisioned:
                findings.append(
                    Finding(
                        "warn",
                        "DK015",
                        f"pack '{slug}': its database has never been provisioned",
                        "The pack's runtime will fall back to SQLite, so figures will be "
                        "computed from an empty store rather than the shared one.",
                        f"dkify services provision {project_name} {slug}",
                    )
                )

        # A runtime with a pyproject and no interpreter anywhere is a pack that cannot run.
        if (path / "runtime" / "pyproject.toml").exists():
            if not shared_venv.exists() and not (path / "runtime" / ".venv").exists():
                # Name a command that EXISTS. Pointing at a setup script this project does not
                # carry is worse than saying nothing — the operator runs it, gets "no such
                # file", and stops believing the next finding too.
                candidates = [
                    project_root / ".dk" / "scripts" / "bash" / "setup-runtime.sh",
                    path / "scripts" / "bash" / "setup-runtime.sh",
                    path / "scripts" / "setup-runtime.sh",
                ]
                script = next((c for c in candidates if c.exists()), None)
                remedy = (
                    f"bash {script.relative_to(project_root)}"
                    if script is not None
                    else f"python -m venv .dk/.venv && .dk/.venv/bin/pip install -e "
                    f".dk/runtime-base -e {(path / 'runtime').relative_to(project_root)}"
                )
                package = (manifest.get("runtime") or {}).get("package", slug)
                findings.append(
                    Finding(
                        "warn",
                        "DK010",
                        f"pack '{slug}': no Python environment",
                        f"Neither the shared .dk/.venv nor a pack-local runtime/.venv exists, "
                        f"so `python -m {package}` will not import.",
                        remedy,
                    )
                )

        for dep in requires.get("consumes") or []:
            if dep not in installed_packs:
                findings.append(
                    Finding(
                        "warn",
                        "DK012",
                        f"pack '{slug}' reads '{dep}', which is not installed",
                        f"{slug}'s commands will refuse for want of {dep}'s ledger.",
                        f"dkify pack add {dep}",
                    )
                )

    # A pack directory nobody registered — the reverse of DK011.
    packs_root = project_root / ".dk" / "packs"
    on_disk = (
        {p.name for p in packs_root.iterdir() if p.is_dir()}
        if packs_root.is_dir()
        else set()
    )
    on_disk |= {p.name[len(".dk-") :] for p in project_root.glob(".dk-*") if p.is_dir()}
    for slug in sorted(on_disk - set(installed_packs)):
        findings.append(
            Finding(
                "warn",
                "DK012",
                f"pack '{slug}' is on disk but not in config.yaml",
                "Nothing will validate it, and `dkify upgrade --packs` will skip it.",
                f"dkify pack add {slug}",
            )
        )

    return findings


def test_suites(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    findings: list[Finding] = []
    # ---- DK017 unregistered test suites ------------------------------------
    # Gated on the make system existing: it is not something every project has, and a finding
    # nobody can act on is how a diagnostic gets switched off.
    make_common = project_root / ".dk" / "make" / "common.mk"
    if make_common.exists():
        registered = ""
        for mk in sorted((project_root / ".dk" / "make").glob("*.mk")):
            registered += mk.read_text()
        for tests_dir in sorted(project_root.glob(".dk/packs/*/runtime/tests")):
            slug = tests_dir.parents[1].name
            if f"dk-pack,{slug}," not in registered.replace(" ", ""):
                findings.append(
                    Finding(
                        "warn",
                        "DK017",
                        f"pack '{slug}' has tests that nothing runs",
                        "`make test` covers the registry, not the disk, so this suite reports "
                        "as passing by never running.",
                        f"add .dk/make/{slug}.mk with $(call dk-pack,{slug},.dk/packs/{slug}/runtime)",
                    )
                )

    return findings


def pack_manifests(ctx: "DoctorCtx") -> list[Finding]:

    project_root = ctx.project_root
    config = ctx.config
    findings: list[Finding] = []
    # ---- DK018 pack manifests ---------------------------------------------
    #
    # An installed manifest is reported, never raised on: it may have been written by a
    # dkify that had no schema, and a typo somebody inherited should not make the project
    # unusable. But it must be VISIBLE — the whole defect this replaces was a `require:`
    # that installed cleanly and dropped every requirement it declared.
    from dkify.packs import installed_manifest_errors

    for slug in config.get("packs") or []:
        errs = installed_manifest_errors(project_root, slug)
        if errs:
            findings.append(
                Finding(
                    "warn",
                    "DK018",
                    f"pack '{slug}' has a malformed manifest ({len(errs)} problem(s))",
                    "; ".join(str(e) for e in errs[:3]),
                    f"edit .dk/packs/{slug}/pack.yaml — declared requirements are being ignored",
                )
            )

    return findings
