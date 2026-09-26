"""`dkify doctor` — will this checkout actually work *here*?

DOCTOR VS CHECK. They answer different questions and both are worth asking.

    dkify check    "was this scaffolded correctly?"  — structural. Are the directories, the
                   scripts, the command files there? Fast, no hashing, no Docker, no network.
    dkify doctor   "will it run on this machine, from this clone?" — operational. Is the
                   manifest in sync, are the paths still pointing here, is there an
                   interpreter, is the database provisioned, is a suite going unrun?

`doctor` is the redeploy question. It exists because everything that goes wrong when a project
lands on a second machine goes wrong *quietly*: goose says "recipe not found" rather than
"wrong root"; a pack whose database was never provisioned fails at the first command with a
connection error; a `tests/` directory with no registered runner reports as tested by saying
nothing at all.

`check` is deliberately NOT aliased to this. Its non-zero condition today is "files are
missing"; widening that to "drift exists" would break anyone calling it in CI for a cosmetic
win. `doctor` calls the same helpers and adds the rest.

EVERY FINDING CARRIES A COMMAND. A diagnostic that tells you something is wrong without telling
you what to run is a diagnostic that generates a support question.

WHAT `doctor` REPORTS ON A PROJECT THAT WAS SCAFFOLDED FIVE SECONDS AGO. Warnings, and that is
correct. `init` writes configuration; it does not provision. A pack with a runtime and no
interpreter (DK010), a required key nobody has filled in yet (DK014), a database that was never
created (DK015) — all of those are true of a brand-new project and all of them are exactly what
someone needs told before they wonder why the first command failed. The distributor block below
(DK033/DK034) follows that settled precedent rather than inventing a quieter rule for itself:
`--distributor on` is the default, so every project carries a dispatcher that cannot dispatch
until a venv exists and three keys are set. Exit code stays 0 — these are "to look at", not
"to fix".

WHAT DOCTOR DOES NOT CHECK. `.dk/models.yaml` used to carry a header claiming this
command "reports an alias its agent no longer recognises". It never did — the only
alias-aware code here is `configured_aliases`, which reads the distributor pool and is a
different thing. Verifying an agent-native id means invoking that CLI, which doctor does
not do. `dkify distributor drift` verifies the OpenRouter-backed ids against the live
catalogue instead; the header now says so.

CODE RANGES. DK001–DK005 portability and manifest · DK006 typed config fields that do
not resolve, generated from the registry · DK007 a configured agent's model alias
naming a provider whose credential is absent · DK010–DK017 packs and their suites ·
DK020–DK028 agents, their context files, the session brief, runtimes and MCP ·
DK030–DK035 the distributor ·
DK040–DK044 the mesh ·
DK045 telemetry state (beside DK027) ·
DK046 local sqlite store · DK047 launcher ownership · DK048 shared venv behind the project's declared dependencies ·
DK049 a machine-local file (`.goose/slash-commands.yaml`) tracked by git ·
DK050–DK053 the agent session roster: the namespace registry, names it does not recognise,
two sessions in one working tree, and sessions past their declared exit criteria.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import typer
import yaml
from rich.console import Console
from dkify.config import read_config

console = Console()

Level = Literal["error", "warn", "info"]


@dataclass(frozen=True)
class Finding:
    level: Level
    code: str
    title: str
    detail: str
    remedy: str


#: DK048. Run inside `.dk/.venv` with the project's declared distribution names on argv,
#: to find out which of them that interpreter cannot see.
#:
#: Distribution names, not module names. `pyproject.toml` declares what to install, and
#: the install name and the import name differ often enough (`SQLAlchemy`/`sqlalchemy`,
#: `psycopg2-binary`/`psycopg2`) that guessing the second from the first is how a check
#: like this starts lying. `importlib.metadata` answers the question actually asked:
#: is this distribution installed here.
#:
#: Names only on stdout, never a traceback or a path.
_DEPENDENCY_PROBE = """
import sys
from importlib.metadata import distribution, PackageNotFoundError
missing = []
for name in sys.argv[1:]:
    try:
        distribution(name)
    except PackageNotFoundError:
        missing.append(name)
print(", ".join(missing))
"""


#: The GitHub org owners dkify's telemetry backend serves (DK045). A repo whose origin
#: resolves to one of these is in-org; anything else gets a WARN when telemetry is enabled.
#: Kept deliberately tight — the known set is Data Kinetic's own orgs, not every fork.
_KNOWN_REMOTE_ORGS = frozenset({"data-kinetic", "data-kinetic-projects"})


def _declared_distributions(pyproject: Path) -> list[str]:
    """Distribution names from `project.dependencies` — required ones only.

    Requirement strings, reduced to their name: `rfc8785>=0.1.4,<0.2` -> `rfc8785`.
    Anything with an environment marker or a URL is skipped — those are conditional by
    construction, and a check that reports a correctly-absent conditional dependency is
    a check people learn to ignore. Returns [] on anything unparsable; DK048 is a
    convenience, never a gate.
    """
    import re as _re
    import tomllib

    try:
        data = tomllib.loads(pyproject.read_text())
    except (OSError, ValueError):
        return []
    project = data.get("project")
    if not isinstance(project, dict):
        return []
    # Required only. An extra is opt-in by construction — dkify's own `runtime` extra
    # carries pandas and psycopg2-binary for pack runtimes, and a developer who has not
    # installed it has nothing wrong with their machine. Reporting that is how a check
    # earns a reputation for crying wolf, and the symptom this exists for (#172) was a
    # missing REQUIRED dependency.
    raw: list[str] = list(project.get("dependencies") or [])

    names = []
    for requirement in raw:
        if not isinstance(requirement, str) or ";" in requirement or "@" in requirement:
            continue
        match = _re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
        if match:
            names.append(match.group(1))
    return sorted(set(names))


def _remote_owner(url: str) -> str | None:
    """Best-effort owner of a git remote URL — the first path segment after the host.

    Git writes origins in two shapes and a couple of host spellings:

        https://github.com/data-kinetic/dkify.git      → data-kinetic
        git@github.com:data-kinetic/dkify.git          → data-kinetic

    A remote with no owner segment (a bare `file://` path, a host-only URL) yields
    `None`, and `doctor` treats that as "not provably outside", so it never warns on a
    remote it cannot read. The URL is a local diagnostic input only — it never leaves the
    machine and never appears in a payload (`[PRIVY]`).
    """
    if not url:
        return None
    # SCP-style `user@host:owner/repo.git` → `host/owner/repo.git`
    if "@" in url and ":" in url:
        url = url.split("@", 1)[1].replace(":", "/", 1)
    if "://" in url:
        url = url.split("://", 1)[1]
    parts = [p for p in url.strip("/").split("/") if p]
    if len(parts) < 2:
        return None
    return parts[1].lower()


@contextmanager
def _no_bytecode():
    """Import without leaving `__pycache__/` behind in the project being diagnosed.

    DK031 answers "does the dkd runtime accept this project's config?" the only way that cannot
    drift from the real answer: by importing the project's own vendored loader and calling it.
    Importing Python from a directory writes `.pyc` files next to it — so the diagnostic that
    promises to write nothing was, on its first run, creating seven files inside
    `.dk/distributor/src/dkd/__pycache__/`. `doctor` writes nothing without `--fix`; that is
    pinned by a test, and it is what makes the command safe to point at a deployment.
    """
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        yield
    finally:
        sys.dont_write_bytecode = previous


def _pack_manifest(pack_path: Path) -> dict | None:
    p = pack_path / "pack.yaml"
    if not p.exists():
        return None
    try:
        return yaml.safe_load(p.read_text()) or None
    except yaml.YAMLError:
        return None


def _typed_config_findings(project_root: Path) -> list[Finding]:
    """DK006 — every typed field in every installed config file resolves (FR-007).

    THE CHECK 009 EXISTS FOR. On 2026-09-19 a command rename left a project's
    `.dk/pipelines/auto.yaml` naming `dk.specify`; the pipeline ran, every phase
    reported success, the brief was silently dropped, and this command printed
    `0 to fix`. It had no way to know: nothing declared what a value in that file
    was supposed to mean, so nothing could check one.

    GENERATED, NOT ENUMERATED. This walks the registry rather than naming files,
    so a config file typed in a later phase is checked the day its schema lands
    and nobody has to remember to add a case here. That is the difference between
    a check that stays true and a list that rots.

    TWO OUTCOMES, DELIBERATELY DIFFERENT (US-1, FR-006):

      * a value that does not resolve — `dk-speciffy` — is an **error** with the
        closest match, and takes `doctor` to a non-zero exit;
      * a value that resolves but is written in a retired spelling — `dk.specify`
        — is a **warn** naming the file and the new spelling. It still works, so
        failing the audit would be wrong; saying nothing is how it stayed broken
        for a day.

    PROJECT SCOPE ONLY. Machine-scoped entries have their own checks
    (DK050-DK053 cover the namespace registry), and auditing a user's `~/.dk`
    during a project audit would report findings about files this checkout does
    not own.

    [NOLOG]. For an entry in `SECRET_RELS` the offending *value* is never
    echoed, only the key path and the rule it broke. `secrets.yaml` holds
    declarations rather than credentials, so this costs nothing today and is the
    posture that has to already be in place the first time it does.
    """
    from dkify.config import ConfigError, FieldError, SECRET_RELS, entries
    from dkify.config import load as config_load

    out: list[Finding] = []
    for entry in entries(scope="project", typed=True):
        if not entry.path(project_root).is_file():
            continue
        redact = entry.rel in SECRET_RELS
        try:
            document = config_load(entry, project_root)
        except FieldError as exc:
            where = exc.where
            at = f"{entry.rel}:{where.line}" if where.line else entry.rel
            detail = (f"{at}: {where.key}: is not valid" if redact
                      else f"{at}: {where.key}: {exc.message}")
            if exc.suggestion and not redact:
                detail += f" — did you mean {exc.suggestion!r}?"
            out.append(Finding(
                "error", "DK006",
                f"{entry.rel} has a value that does not resolve",
                detail,
                f"fix {where.key} in {entry.rel}; "
                f"`dkify config validate {entry.rel}` checks every typed field",
            ))
            continue
        except ConfigError as exc:
            out.append(Finding(
                "error", "DK006", f"{entry.rel} could not be read",
                entry.rel if redact else str(exc),
                f"`dkify config validate {entry.rel}`",
            ))
            continue

        for note in document.deprecations:
            at = (f"{entry.rel}:{note.where.line}" if note.where.line else entry.rel)
            out.append(Finding(
                "warn", "DK006",
                f"{entry.rel} uses a retired spelling",
                f"{at}: {note.where.key}: {note.old!r} is the old name for {note.new!r}",
                f"write {note.new!r} in {entry.rel}; `dkify upgrade` rewrites these",
            ))
    return out


def _agent_credential_findings(project_root: Path, agents: list[str],
                               env_local: dict) -> list[Finding]:
    """DK007 — a configured agent's model alias names a provider with no credential.

    THE GAP THIS CLOSES. `DK033` checks provider keys for the *distributor*, and
    only when the distributor is switched on. Nothing checked the **agent** path
    at all: `agents/goose.py` resolves an alias to a `provider`/`model` pair and
    never asks whether that provider's credential exists.

    That was survivable while the shipped goose default was `anthropic`, which
    authenticates through the agent's own CLI. It stopped being survivable when
    the default moved to `openrouter`: every shipped alias now names a provider
    that needs `OPENROUTER_API_KEY`, in a project where the distributor may be
    off and DK033 therefore silent. The failure arrives at the first dispatch,
    as an authentication error from a subprocess, which is the furthest possible
    point from the missing variable.

    SCOPED TO CONFIGURED AGENTS. `models.yaml` carries a row for seven agents;
    reporting goose's credential to a claude-only project would be noise, and a
    check people learn to ignore is a check that has stopped working.

    Resolved against `.env.local` as well as the process environment, for the
    reason DK033 gives: that is where the keys live, and `doctor` and `check`
    disagreeing about whether a variable is set is a bug report about the tools.
    """
    from dkify.agents.models import load_models
    from dkify.distributor import PROVIDER_ENV_VARS
    from dkify.scaffold.env import env_set

    needed: dict[str, set[str]] = {}
    for alias, row in (load_models(project_root) or {}).items():
        if not isinstance(row, dict):
            continue
        for agent in agents:
            mapping = row.get(agent)
            provider = mapping.get("provider") if isinstance(mapping, dict) else None
            var = PROVIDER_ENV_VARS.get(provider) if provider else None
            if var:
                needed.setdefault(var, set()).add(f"{alias}[{agent}]")

    out: list[Finding] = []
    for var in sorted(needed):
        if env_set(var, env_local):
            continue
        users = ", ".join(sorted(needed[var])[:4])
        more = len(needed[var]) - 4
        out.append(Finding(
            "warn", "DK007",
            f"{var} is unset and {len(needed[var])} configured model alias(es) need it",
            f"{users}{f' and {more} more' if more > 0 else ''} resolve to a provider "
            f"that authenticates with {var}, which is set in neither this shell nor "
            ".env.local. Nothing fails until a task is dispatched; then it fails as an "
            "authentication error from the agent, a long way from the missing variable.",
            f"export {var}=…   # or add it to .env.local",
        ))
    return out


def collect(project_root: Path) -> list[Finding]:
    """Every problem this checkout has, in the order someone should fix them."""
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.artifacts import build_core_plan, build_pack_plan
    from dkify.scaffold.env import env_set, read_env_local
    from dkify.scaffold.init import _find_templates_dir
    from dkify.packs import (
        available_packs,
        divergence_message,
        pack_dir,
        runtime_base_orphans,
    )
    from dkify.scaffold.refresh import Mode, Status, apply
    from dkify.scaffold.rehome import scan as scan_stale
    from dkify.services import read_state

    findings: list[Finding] = []
    # T027. Lenient on purpose, and now deliberately so: this used to let a
    # malformed `.dk/config.yaml` raise straight out of `collect()`, so the one
    # command whose job is to diagnose a broken checkout died on the file it was
    # asked to diagnose. It now proceeds with `{}`; reporting the bad file is
    # the registry-generated check's job (T032, DK006).
    config_path = project_root / ".dk" / "config.yaml"   # still probed at :276 and :319
    config = read_config(project_root)
    project_name = config.get("name", project_root.name)
    agents = config.get("ai") or ["claude"]
    if isinstance(agents, str):
        agents = [agents]
    installed_packs = list(config.get("packs") or [])

    # Console-script names are insufficient: dk-cli historically installed an
    # entrypoint *named dkify*. uv receipts are the durable ownership record.
    import shutil as _launcher_shutil
    from dkify.launcher_ownership import claims_for
    dkify_launcher = _launcher_shutil.which("dkify")
    launcher_claims = claims_for(Path(dkify_launcher)) if dkify_launcher else []
    owners = sorted({claim.distribution for claim in launcher_claims})
    if any(owner != "dkify" for owner in owners):
        findings.append(Finding(
            "error", "DK047", "the dkify launcher has conflicting uv ownership",
            f"launcher={dkify_launcher}; claimants={', '.join(owners)}. The retired tool "
            "must be removed before restoring the supported launcher.",
            "uv tool uninstall dk-cli && uv tool install --force dkify",
        ))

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

    # ---- DK002-004 manifest ------------------------------------------------
    m = mf.load(project_root)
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
                templates_dir = _find_templates_dir()
                plan = build_core_plan(
                    project_root,
                    config,
                    templates_dir,
                    agents=agents,
                    install_distributor=(config.get("distributor") or {}).get("mode") == "on",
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
                        subplan, m, project_root, mode=Mode.CHECK, dkify_version=__version__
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
                            str(INTEGRATIONS[a]().command_dir(project_root).relative_to(project_root))
                            for a in agents if a in INTEGRATIONS
                        }
                        surfaces = [
                            o for o in untracked
                            if any(o.artifact.rel.startswith(p + "/") for p in surface_prefixes)
                        ]
                        findings.append(
                            Finding(
                                "warn" if surfaces else "info",
                                "DK002",
                                f"{len(untracked)} {label} file(s) have no recorded history",
                                (
                                    f"{len(surfaces)} look(s) like rendered agent command "
                                    f"surfaces dkify cannot verify. "
                                    if surfaces else ""
                                ) + "dkify cannot tell whether these are its output or your edits.",
                                "dkify upgrade" if surfaces else "dkify upgrade --adopt",
                            )
                        )
            except Exception as e:  # pragma: no cover — diagnosis must not itself fail
                findings.append(
                    Finding("info", "DK003", "could not compare against the templates", str(e), "")
                )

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

    # ---- DK006 typed config fields ----------------------------------------
    findings.extend(_typed_config_findings(project_root))

    # ---- DK007 agent model-alias credentials ------------------------------
    findings.extend(
        _agent_credential_findings(project_root, agents, read_env_local(project_root))
    )

    # ---- DK010-016 packs ---------------------------------------------------
    env_local = read_env_local(project_root)
    svc_state = read_state()
    provisioned = svc_state.get("provisioned") or {}
    shared_venv = project_root / ".dk" / ".venv"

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
            result = subprocess.run(
                [str(probe), "-c", _DEPENDENCY_PROBE, *declared],
                capture_output=True, text=True,
            )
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

        missing_env = [v for v in (requires.get("env") or []) if not env_set(v, env_local)]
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
    on_disk = {p.name for p in packs_root.iterdir() if p.is_dir()} if packs_root.is_dir() else set()
    on_disk |= {p.name[len(".dk-"):] for p in project_root.glob(".dk-*") if p.is_dir()}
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

    # ---- DK027 the MCP server ----------------------------------------------
    #
    # `dkify mcp serve` answers the questions the command bodies otherwise ask the model
    # to answer by running a shell script and parsing its output — including
    # `check-prerequisites.sh`, whose fallback silently targets the most recently touched
    # spec directory. Registration is merge-aware and idempotent, so the only way an agent
    # ends up without it is a project that predates the server, or somebody removing it.
    # Reported as info: the bash scripts are still there, so nothing is broken, it is just
    # doing it the way that goes wrong more often.
    from dkify.agents import INTEGRATIONS as _MCP_AGENTS
    from dkify.mcp import CORE_MCP_SERVERS as _CORE_MCP

    _unregistered = []
    for _agent in config.get("ai") or []:
        _integration = _MCP_AGENTS.get(_agent)
        if _integration is None:
            continue
        _adapter = _integration()
        _cfg = _adapter.mcp_config_path(project_root)
        if _cfg is None:
            continue                          # this agent has no MCP surface at all
        if not _cfg.is_file() or "dkify" not in _cfg.read_text():
            _unregistered.append(f"{_agent} ({_cfg.relative_to(project_root)})")
    if _unregistered:
        findings.append(
            Finding(
                "info",
                "DK027",
                f"{len(_unregistered)} agent(s) cannot reach dkify's MCP server",
                ", ".join(_unregistered)
                + f" — the server ({next(iter(_CORE_MCP))}) is not in their config, so "
                "these agents answer 'which feature is this?' by running "
                "`check-prerequisites.sh` and trusting its `ls -td | head -1` fallback.",
                "dkify upgrade   # registration is merge-aware; your own servers are kept",
            )
        )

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

    # ---- DK046 local sqlite store -------------------------------------------
    from dkify.store.db import SCHEMA_VERSION, current_version, db_path, open_store

    _store_path = db_path(project_root, config)
    if not _store_path.exists():
        findings.append(
            Finding(
                "info",
                "DK046",
                "the local sqlite store has not been created",
                "Telemetry remaining-work, errors, mesh on-sqlite, and the model scorecard "
                "read `.dk/dkify.sqlite`. It is created by init/upgrade, and is gitignored.",
                "dkify store init",
            )
        )
    else:
        try:
            with open_store(project_root, config) as _con:
                _ver = current_version(_con)
            if _ver is None or _ver < SCHEMA_VERSION:
                findings.append(
                    Finding(
                        "warn",
                        "DK046",
                        "the local sqlite schema is behind this dkify",
                        f"store is at version {_ver}; this dkify expects {SCHEMA_VERSION}.",
                        "dkify store migrate",
                    )
                )
        except Exception as _exc:  # noqa: BLE001
            findings.append(
                Finding(
                    "warn",
                    "DK046",
                    "the local sqlite store could not be opened",
                    str(_exc),
                    "dkify store init",
                )
            )

    # ---- DK024/DK025 agent runtimes ---------------------------------------
    #
    # `check` answers "was this scaffolded correctly?". This answers the question
    # `dk-swarm` and `dk-auto` have to settle before they bet a budget on an agent:
    # can it be driven headlessly HERE, and will the constraints actually hold?
    import shutil as _shutil

    from dkify.agents import INTEGRATIONS as _AGENTS

    drivable = []
    for _agent in config.get("ai") or []:
        _cls = _AGENTS.get(_agent)
        if _cls is None:
            continue
        _it = _cls()
        _caps = _it.capabilities
        if not _caps.headless:
            continue
        if _shutil.which(_it.cli_binary) is None:
            findings.append(
                Finding(
                    "note",
                    "DK024",
                    f"{_agent} can be driven headlessly but {_it.cli_binary} is not on PATH",
                    "commands still render; `dkify auto`/`dk-swarm` cannot use this agent here",
                    f"install {_it.cli_binary}, or drop {_agent} from .dk/config.yaml:ai",
                )
            )
        else:
            drivable.append((_agent, _caps))

    # Budget is the one constraint that cannot be delegated: only claude has a dollar
    # flag. Saying so is the whole point — `dk-swarm` currently writes `--max-budget-usd`
    # into a goose recipe, and a user who reads that believes in a cap that is not there.
    _advisory = [a for a, c in drivable if not c.budget_flag]
    if _advisory:
        # A turn cap is the weaker in-process guard some of them do have (#453).
        _turn_capped = sorted(a for a, c in drivable if not c.budget_flag and c.turn_cap)
        findings.append(
            Finding(
                "note",
                "DK025",
                f"budget is advisory for {', '.join(sorted(_advisory))}",
                "these CLIs have no dollar ceiling of their own; dkify enforces one around "
                "the run and a timeout is the hard stop"
                + (f"; a turn cap still stops {', '.join(_turn_capped)} in-process "
                   "(execution.goose)" if _turn_capped else ""),
                "no action needed — this is a property of those agents",
            )
        )

    # ---- DK018/DK019 pack manifests ---------------------------------------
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

    # ---- DK020 agents ------------------------------------------------------
    from dkify import commands as _cmds
    from dkify.agents import INTEGRATIONS
    from dkify.config import resolve_profile
    from dkify.scaffold.init import _find_templates_dir

    _profile, _overrides = resolve_profile(config)
    try:
        expected_commands = [
            s.name
            for s in _cmds.resolve(
                _cmds.load_catalog(_find_templates_dir()), _profile, _overrides
            )
        ]
    except Exception:
        expected_commands = []

    for agent in agents:
        integration_cls = INTEGRATIONS.get(agent)
        if integration_cls is None:
            findings.append(
                Finding(
                    "warn",
                    "DK020",
                    f"config names an unknown agent '{agent}'",
                    f"Known: {', '.join(INTEGRATIONS)}",
                    "edit .dk/config.yaml:ai",
                )
            )
            continue
        integration = integration_cls()
        missing = [
            name
            for name in expected_commands
            if not integration.command_path(project_root, name).exists()
        ]
        if missing:
            findings.append(
                Finding(
                    "warn",
                    "DK020",
                    f"{agent}: {len(missing)} command file(s) missing",
                    ", ".join(missing[:8]) + (" …" if len(missing) > 8 else ""),
                    "dkify upgrade",
                )
            )

    # ---- DK021 orphan context marker ---------------------------------------
    #
    # A context file carrying ONE marker of the `dk:generated:begin`/`end` pair can never be
    # regenerated again: `context.splice` refuses, because replacing from the opening marker
    # would truncate every byte below it — and the file in question is somebody's hand-written
    # CLAUDE.md. That refusal is silent from `upgrade`'s side; it leaves the file alone and
    # carries on. So the observable symptom is that this one agent's context file quietly stops
    # tracking the project: new commands never appear in it, the installed packs are never
    # named, and nothing anywhere says why. An error, not a warning — every future
    # `init`/`upgrade`/`pack add` is a no-op against this path until a human fixes it.
    #
    # Reported once per PATH: `codex` and `opencode` share `AGENTS.md`, and the same finding
    # twice reads as two problems.
    from dkify.scaffold.context import ContextBlockError, splice

    seen_context: set[Path] = set()
    for agent in agents:
        integration_cls = INTEGRATIONS.get(agent)
        if integration_cls is None:
            continue
        ctx_path = integration_cls().context_file_path(project_root)
        if ctx_path in seen_context or not ctx_path.is_file():
            continue
        seen_context.add(ctx_path)
        try:
            splice(ctx_path.read_text(), "")
        except ContextBlockError as e:
            rel = ctx_path.relative_to(project_root)
            findings.append(
                Finding(
                    "error",
                    "DK021",
                    f"{rel} has half a `dk:generated` marker pair",
                    f"{e} Until it is repaired, every `dkify upgrade`, `pack add` and "
                    f"`pack remove` silently leaves {rel} alone — so the commands and packs it "
                    "lists are frozen at whatever they were when the marker broke.",
                    f"$EDITOR {rel}   # restore the missing marker (or delete the stray one), "
                    "then: dkify upgrade",
                )
            )

    # ---- DK028 CLAUDE.md is not the `@AGENTS.md` pointer (#299) --------------
    #
    # AGENTS.md is the one complete context file; CLAUDE.md is a dkify-managed pointer to it,
    # for the Claude Code that reads only CLAUDE.md (Bedrock/Vertex/Foundry, < 2.1.277, a
    # CLAUDE.md-only `/config`). A CLAUDE.md still carrying the full 2.x block is a stale
    # duplicate Claude reads instead; notes with no dkify block never reach AGENTS.md; a
    # missing one leaves those Claude Codes with no context. A symlinked CLAUDE.md is the
    # project's choice and is not reported.
    from dkify.scaffold.context import claude_md_status

    claude_md = claude_md_status(project_root, agents)
    if claude_md == "stale":
        findings.append(Finding(
            "warn", "DK028", "CLAUDE.md still carries the full old dkify block",
            "It is a copy of AGENTS.md that nothing refreshes any more, and Claude Code reads "
            "it instead of AGENTS.md.",
            "dkify upgrade   # the block becomes the `@AGENTS.md` pointer; notes outside it stay",
        ))
    elif claude_md == "unlinked":
        findings.append(Finding(
            "warn", "DK028", "CLAUDE.md does not import AGENTS.md",
            "It holds your notes only, so Claude Code never sees the command catalog, the tags "
            "or the attribution rule in AGENTS.md.",
            "dkify upgrade   # adds the `@AGENTS.md` pointer block; your notes stay",
        ))
    elif claude_md == "missing":
        findings.append(Finding(
            "info", "DK028", "CLAUDE.md is missing",
            "A Claude Code that reads only CLAUDE.md (Bedrock/Vertex/Foundry, < 2.1.277) sees no "
            "project context. `dkify upgrade` recreates the one-line pointer to AGENTS.md; "
            "`claude.context_file: CLAUDE.md` renders the full block there instead.",
            "dkify upgrade",
        ))

    # ---- DK028, the symlink half: a managed context file dkify will not write through -----
    #
    # One rule for all of them (`context.link_status`): never write through a link. A link to
    # the real AGENTS.md is a fine layout and says nothing. Everything else is reported here,
    # because a link dkify skips is a block nobody refreshes.
    from dkify.scaffold.context import (
        agents_link_repairable,
        claude_md_wanted,
        link_status,
        managed_context_rels,
    )

    for rel in managed_context_rels(project_root, agents):
        kind = link_status(project_root, rel)
        if kind in (None, "to-agents"):
            continue
        if kind == "agents-to-claude":
            if agents_link_repairable(project_root, agents):
                findings.append(Finding(
                    "warn", "DK028", "AGENTS.md is a symlink to CLAUDE.md",
                    "CLAUDE.md holds only dkify's block, so nothing is lost by making AGENTS.md "
                    "a real file with the block and CLAUDE.md the `@AGENTS.md` pointer.",
                    "dkify upgrade",
                ))
            elif "claude" not in agents:
                # Not repairable because claude is not configured — NOT because of notes: dkify
                # manages no CLAUDE.md here, so it will not turn one into a pointer.
                findings.append(Finding(
                    "warn", "DK028", "AGENTS.md is a symlink to CLAUDE.md, and claude is not configured",
                    "dkify will not write through the link, so AGENTS.md — the context file the "
                    "configured agents read — is never refreshed. With claude not configured "
                    "dkify does not manage CLAUDE.md, so it will not rewrite it into a pointer.",
                    "rm AGENTS.md && dkify upgrade   # AGENTS.md becomes a real file with the "
                    "block; CLAUDE.md is left exactly as it is",
                ))
            elif claude_md_wanted(project_root):
                findings.append(Finding(
                    "warn", "DK028",
                    "AGENTS.md is a symlink to CLAUDE.md, which `claude.context_file` keeps full",
                    "`claude.context_file: CLAUDE.md` renders Claude's own copy of the block into "
                    "CLAUDE.md, so through the link AGENTS.md shows Claude's copy rather than "
                    "the one written for every configured agent.",
                    "rm AGENTS.md && dkify upgrade   # AGENTS.md becomes a real file with the "
                    "block; CLAUDE.md keeps its full copy",
                ))
            else:
                findings.append(Finding(
                    "warn", "DK028", "AGENTS.md is a symlink to CLAUDE.md, which holds your notes",
                    "dkify will not write through the link, so the block in CLAUDE.md is no "
                    "longer refreshed. Replacing the link would hide your notes from every agent "
                    "that reads AGENTS.md, so dkify leaves the choice to you.",
                    "move your notes out of CLAUDE.md's dkify block if any are inside it, then: "
                    "rm AGENTS.md && dkify upgrade   # AGENTS.md gets the block, CLAUDE.md keeps "
                    "your notes plus the pointer; copy notes into AGENTS.md if other agents need them",
                ))
            continue
        what = {"loop": "is a symlink loop", "dangling": "is a dangling symlink",
                "other": "is a symlink"}[kind]
        findings.append(Finding(
            "warn", "DK028", f"{rel} {what}",
            f"dkify never writes through a symlinked context file, so {rel}'s dkify block is "
            "not refreshed.",
            f"rm {rel} && dkify upgrade   # a real file; or point it at AGENTS.md",
        ))

    # ---- DK023 who actually receives the session brief ---------------------
    #
    # `mesh.session_start_hook` / `distributor.session_start_hook` are FLAGS, and a flag is not a
    # delivery. Both do one thing: inject a script into `.claude/settings.json`. On a
    # `--ai goose,codex` project the flag was true, the tooling said "configured", and no agent
    # ever received a line of either brief. Name the agents, never the flag — `check` was
    # corrected the same way and the two must not disagree.
    dist_cfg = config.get("distributor") or {}
    mesh_cfg_raw = config.get("mesh") or {}
    if mesh_cfg_raw.get("session_start_hook") or dist_cfg.get("session_start_hook"):
        no_surface: list[str] = []
        for agent in agents:
            if agent not in INTEGRATIONS:
                continue
            if agent == "claude":
                if not (project_root / ".claude" / "settings.json").is_file():
                    findings.append(
                        Finding(
                            "warn",
                            "DK023",
                            "claude: the session brief is enabled but nothing delivers it",
                            "The brief is injected as a SessionStart hook in "
                            ".claude/settings.json, and that file is not here — so the hook is "
                            "configured in .dk/config.yaml and runs nowhere.",
                            "dkify upgrade",
                        )
                    )
            elif agent == "goose":
                recipe = INTEGRATIONS["goose"]().command_path(project_root, "dk-status")
                if not recipe.is_file():
                    findings.append(
                        Finding(
                            "warn",
                            "DK023",
                            "goose: the session brief is enabled but the recipe is missing",
                            f"goose receives the brief as {recipe.relative_to(project_root)} "
                            "(`/dk-status`); without it goose has no way to be handed the "
                            "digest Claude gets automatically.",
                            "dkify upgrade",
                        )
                    )
            else:
                no_surface.append(agent)
        if no_surface:
            reached = [a for a in agents if a in INTEGRATIONS and a not in no_surface]
            findings.append(
                Finding(
                    "info",
                    "DK023",
                    f"the session brief is pushed to {len(reached)} of "
                    f"{len(reached) + len(no_surface)} configured agent(s)",
                    f"{', '.join(no_surface)} {'has' if len(no_surface) == 1 else 'have'} no "
                    "session-hook surface, so nothing hands them the mesh/distributor digest. "
                    "Their generated context block tells them to run `dkify mesh status --brief` "
                    "and `dkify distributor status --brief` themselves — which only works if "
                    "that block is current.",
                    "dkify upgrade   # refreshes the generated context block",
                )
            )

    # ---- DK030-035 distributor ---------------------------------------------
    #
    # `check` has warned about these since the distributor shipped; `doctor` had none of them,
    # which is backwards. The venv and the API keys are precisely what a fresh clone lacks, and
    # `doctor` is the command someone runs after a fresh clone.
    if dist_cfg.get("mode") == "on":
        from dkify.distributor import (
            configured_aliases,
            configured_providers,
            distributor_config,
            missing_env_vars,
            prices_staleness_note,
        )

        block = distributor_config(project_root)
        dist_yaml = project_root / block["config_path"]
        vendored_src = project_root / ".dk" / "distributor" / "src"
        venv = project_root / block["venv_path"]

        if not dist_yaml.exists():
            findings.append(
                Finding(
                    "error",
                    "DK030",
                    f"distributor.mode is 'on' but {block['config_path']} is missing",
                    "The registry, the routes and the gates all live in that file, so "
                    "`dkify distributor route/run/allocate` have nothing to resolve against. "
                    "Mode 'on' with no config is not 'disabled' — it is a dispatcher that "
                    "fails at the first command.",
                    "dkify upgrade --distributor on",
                )
            )
        else:
            if not (vendored_src / "dkd" / "router.py").is_file():
                findings.append(
                    Finding(
                        "warn",
                        "DK030",
                        "distributor.mode is 'on' but the vendored dkd runtime is not installed",
                        "Expected .dk/distributor/src/dkd/. Without it there is nothing to "
                        "bootstrap the venv from, and `dkify distributor run --estimate` — "
                        "which reads the source tree directly so a cost answer does not "
                        "require a two-minute install — cannot run at all.",
                        "dkify upgrade --distributor on",
                    )
                )

            providers: list[str] = []
            aliases: list[str] = []
            try:
                providers = configured_providers(project_root)
                aliases = configured_aliases(project_root)
            except yaml.YAMLError as e:
                findings.append(
                    Finding(
                        "error",
                        "DK031",
                        f"{block['config_path']} is not valid YAML",
                        str(e),
                        f"$EDITOR {block['config_path']}   # or: "
                        f"mv {block['config_path']} {block['config_path']}.bak && "
                        "dkify upgrade --distributor on",
                    )
                )
            else:
                if not providers or not aliases:
                    absent = " and ".join(
                        [x for x in ("no providers" if not providers else "",
                                     "no models" if not aliases else "") if x]
                    )
                    findings.append(
                        Finding(
                            "warn",
                            "DK032",
                            f"{block['config_path']}: {absent} configured",
                            "Every route resolves through the model registry, so an empty one "
                            "makes every task unroutable. The shipped template declares three "
                            "providers and a full alias pool; a config with neither has been "
                            "emptied or half-written.",
                            f"mv {block['config_path']} {block['config_path']}.bak && "
                            "dkify upgrade --distributor on   # re-seeds the shipped template",
                        )
                    )
                elif (vendored_src / "dkd" / "router.py").is_file():
                    # DK031 — THE SEED THAT WAS BORN INVALID.
                    #
                    # `templates/scaffold/distributor.yaml` shipped in a state where
                    # `DistributorConfig.load()` raised `RegistryError` on every fresh project,
                    # so `route`, `run` and `allocate` were dead on arrival and nothing said so:
                    # the file exists, it parses as YAML, `check` reports providers and models,
                    # and the failure only appears the first time somebody dispatches a task.
                    # The template is fixed, but `distributor.yaml` is SEEDED — written once,
                    # never refreshed — so every project generated before the fix still carries
                    # the broken copy and no upgrade will replace it.
                    #
                    # Which is why this loads the project's own config through the project's own
                    # vendored loader rather than re-validating it here: a second implementation
                    # of the registry rules would drift from the one that actually decides.
                    #
                    # Imported defensively. A diagnostic must never crash on the thing it is
                    # diagnosing, and every failure mode here — a half-vendored tree, a newer
                    # Python's syntax, an import that pulls a dependency the venv was meant to
                    # provide — is a property of the tree being examined, not of dkify.
                    try:
                        with _no_bytecode():
                            from dkify.distributor import _vendored_dkd

                            dkd = _vendored_dkd(project_root)
                            dkd.config.DistributorConfig.load(dist_yaml)
                    except Exception as e:  # noqa: BLE001 — see above
                        findings.append(
                            Finding(
                                "error",
                                "DK031",
                                f"{block['config_path']} is rejected by the dkd runtime",
                                f"{type(e).__name__}: {e}. The file parses and lists "
                                f"{len(aliases)} alias(es), so `check` and `status` look "
                                "healthy — but `route`, `run` and `allocate` all call this "
                                "loader first and will fail on the first task. Projects "
                                "scaffolded before the template was corrected carry a seed that "
                                "fails exactly here; `distributor.yaml` is written once and "
                                "never refreshed, so no upgrade has replaced it.",
                                f"mv {block['config_path']} {block['config_path']}.bak && "
                                "dkify upgrade --distributor on   # re-seeds the fixed template",
                            )
                        )

                # DK033 — `missing_env_vars` already resolves against `.env.local` as well as
                # the process environment, in dkd's own precedence (`_dkd_sees`): the process
                # environment always wins, even when it holds an EMPTY value. Do not additionally
                # filter with `env_set` here — `env_set` is OR-semantics (process env OR
                # .env.local) and so silently cleared exactly the case dkd cannot see: a key
                # exported empty in this shell but set in `.env.local`. `check` warns on that
                # case (it calls `missing_env_vars` directly); `doctor` used to say nothing,
                # which is a bug report about the tools, not about the project.
                unset = missing_env_vars(project_root)
                if unset:
                    findings.append(
                        Finding(
                            "warn",
                            "DK033",
                            f"distributor: {len(unset)} provider key(s) unset",
                            f"{', '.join(unset)} — not visible to dkd: unset, or exported empty "
                            "in this shell. Routing and estimates work without them; the moment "
                            "a task is dispatched to that provider it fails on authentication.",
                            "cp .env.example .env.local   # then fill in the provider keys",
                        )
                    )

        if not venv.exists():
            # Name a command that EXISTS, and prefer the script when the project carries it:
            # `--bootstrap` on a passthrough builds the venv and then runs that subcommand,
            # which is the right offer mid-workflow but a strange thing to recommend to someone
            # who only wants the environment.
            script = project_root / ".dk" / "scripts" / "bash" / "distributor-bootstrap.sh"
            remedy = (
                f"bash {script.relative_to(project_root)}"
                if script.is_file()
                else "dkify distributor report --bootstrap"
            )
            findings.append(
                Finding(
                    "warn",
                    "DK034",
                    "distributor: the dkd venv is not bootstrapped",
                    f"Nothing at {block['venv_path']}, so `route`, `run`, `allocate`, `report` "
                    "and `sync-models` all stop at 'dkd binary not found'. This is the single "
                    "most common state of a fresh clone: the venv is machine-local and never "
                    "travels with the repository. Any distributor command also takes "
                    "`--bootstrap` to build it in passing.",
                    remedy,
                )
            )

        # DK035 — info, not warn. Stale prices do not stop anything running; they make every
        # cost figure quietly wrong, which is a different and quieter kind of harm.
        note = prices_staleness_note(project_root)
        if note:
            findings.append(
                Finding(
                    "info",
                    "DK035",
                    "distributor: the price table is stale",
                    f"{note}. Nothing fails — a quote off year-old rates renders exactly as "
                    "confidently as a correct one, which is the problem.",
                    "dkify distributor sync-models",
                )
            )

    # ---- DK040-044 mesh -----------------------------------------------------
    #
    # THE MESH DOES NOT TRAVEL WITH THE CLONE. It lives at ~/.dk-mesh (override DK_MESH_DIR),
    # outside the repository, which is the point — it is shared across every dkified project on
    # the machine. The consequence is that `mesh.mode` is committed and the mesh itself is not,
    # so a second machine has the mode set to `on-local` and no mesh at all. Nothing fails
    # loudly: `dk-mesh` reads an empty tree and reports nothing to coordinate, which is
    # indistinguishable from a quiet week. This is precisely the class of thing `doctor` exists
    # for and it was the one coordination primitive it said nothing about.
    if mesh_cfg_raw.get("mode", "off") != "off":
        # ONE READER, THE BACKEND. This block used to call the 0.6.x module-level helpers,
        # which pre-date `MeshBackend` and only ever understood a filesystem mesh — so on
        # `on-http` they read an empty `~/.dk-mesh` and reported a healthy hosted mesh as
        # completely unenrolled. Worse, `list_projects` aged a status by its FILE MTIME, and
        # `on-git` clones the mesh: git stamps every file at checkout, so DK042 fired for
        # every peer at once on a fresh machine and stopped meaning anything.
        from dkify.mesh import mesh_config, mesh_root
        from dkify.mesh.backends import MeshError, resolve_backend
        from dkify.mesh.records import age_days as mesh_age_days
        from dkify.mesh.records import is_stale as mesh_is_stale
        from dkify.mesh.records import utc_now as mesh_now

        m = mesh_config(project_root)  # defaults every key, including the ones added later
        root = mesh_root()
        tag = m["tag"]

        try:
            backend = resolve_backend(
                config, mesh_root=root, project=project_name, project_root=project_root
            )
            health = backend.health()
        except MeshError as exc:
            backend, health = None, str(exc)

        if backend is None or health != "ok":
            # `on-http` has nothing to initialise — its unreachability is a credential or
            # a network, so pointing at `mesh init` would send the user to the wrong place.
            if m["mode"] == "on-http":
                fix = "dkify auth login   # then: dkify mesh check"
            else:
                fix = f"dkify mesh init --mode {m['mode']}"
                if m["mode"] == "on-gh-custom" and m["remote"]:
                    fix += f" --remote {m['remote']}"
                fix += " && dkify mesh enroll"
            findings.append(
                Finding(
                    "error",
                    "DK040",
                    f"mesh.mode is '{m['mode']}' but the mesh is not reachable — {health}",
                    "The mesh lives outside the repository, so it does not arrive with a clone. "
                    "Every mesh read returns nothing and every write has nowhere to go — "
                    "`/dk-mesh` reports no peers, no handoffs and no decisions, which reads as "
                    "'nothing is happening' rather than 'you are not connected to anything'. "
                    "On an on-gh-* mode this also means the coordinator has never been cloned "
                    "here.",
                    fix,
                )
            )
        else:
            now = mesh_now()
            try:
                enrolled_projects = backend.list_projects(tag)
                statuses = {p.name: backend.get_status(p.name, tag) for p in enrolled_projects}
                open_handoffs = backend.list_handoffs(tag, state="open", project=project_name)
            except MeshError as exc:
                enrolled_projects, statuses, open_handoffs = [], {}, []
                findings.append(
                    Finding(
                        "warn",
                        "DK040",
                        f"the mesh at tag '{tag}' could not be read",
                        str(exc),
                        "dkify mesh check",
                    )
                )
            enrolled = {p.name: p for p in enrolled_projects}
            ours = enrolled.get(project_name)
            our_status = statuses.get(project_name)

            def _stale(p) -> bool:
                return mesh_is_stale(p, statuses.get(p.name), m["stale_days"], now)

            def _age(p) -> int:
                st = statuses.get(p.name)
                last = (st.updated_at if st else None) or p.last_seen_at or p.enrolled_at
                return mesh_age_days(last, now)

            # Both of the next two are suppressed under read_only: a project that deliberately
            # participates without publishing is not failing to publish. See `_require_writable`
            # in mesh/backends/local.py for why read-only is a flag orthogonal to mode.
            if not m["read_only"] and (ours is None or our_status is None):
                missing_bits = []
                if ours is None:
                    missing_bits.append(f"not registered in the mesh under tag '{tag}'")
                if our_status is None:
                    missing_bits.append("has never published a status")
                findings.append(
                    Finding(
                        "warn",
                        "DK041",
                        f"this project is not visible in the mesh (tag '{tag}')",
                        f"{'; '.join(missing_bits)}. It reads peer state perfectly well, so "
                        "nothing looks broken from here — but no peer can see this project's "
                        "stage, and a handoff addressed to it lands in a mesh where nobody is "
                        "listening under that name.",
                        "dkify mesh enroll && dkify mesh publish",
                    )
                )
            elif not m["read_only"] and ours is not None and _stale(ours):
                findings.append(
                    Finding(
                        "warn",
                        "DK042",
                        f"this project's mesh status is {_age(ours)} days old",
                        f"mesh.stale_days is {m['stale_days']}. Peers reading this project's "
                        "status are being told about a branch and a stage that may have moved "
                        "on — a stale status is worse than none, because it is still believed.",
                        "dkify mesh publish",
                    )
                )

            stale_peers = [
                p for p in enrolled_projects if p.name != project_name and _stale(p)
            ]
            if stale_peers:
                findings.append(
                    Finding(
                        "info",
                        "DK042",
                        f"{len(stale_peers)} peer status(es) in tag '{tag}' are stale",
                        ", ".join(f"{p.name} ({_age(p)}d)" for p in stale_peers[:8])
                        + (" …" if len(stale_peers) > 8 else "")
                        + f" — older than mesh.stale_days={m['stale_days']}. Not this "
                        "checkout's problem to fix, but it is the reason the mesh looks quiet.",
                        f"dkify mesh status --tag {tag}",
                    )
                )

            # DK043 — EXPIRED handoffs, which is the whole distinction. An open handoff nobody
            # answered six weeks ago still blocks whoever filed it, and it is indistinguishable
            # in `open/` from the one filed this morning. Expiry is derived at read time and
            # nothing is ever stamped or moved (see records.MeshHandoff.is_expired): the request stays
            # exactly where it is, it is only reported differently.
            expired = [
                h for h in open_handoffs
                if h.is_expired(m["handoff_expiry_days"], now)
            ]
            if expired:
                first = expired[0].id
                findings.append(
                    Finding(
                        "warn",
                        "DK043",
                        f"{len(expired)} open handoff(s) involving this project have expired",
                        "; ".join(h.label(now) for h in expired[:4])
                        + (" …" if len(expired) > 4 else ""),
                        f'dkify mesh close {first} --reason "…"   '
                        "# or: dkify mesh respond <handoff-id> -m \"…\"",
                    )
                )

        if m["read_only"]:
            # Information, not a problem. Read-only is a deliberate way station — land on a new
            # machine, read the mesh to orient, enroll when ready — and reporting a chosen state
            # as a fault is how people learn to ignore a diagnostic.
            findings.append(
                Finding(
                    "info",
                    "DK044",
                    "this project participates in the mesh read-only",
                    "mesh.read_only is set: peer status, handoffs and decisions are readable, "
                    "and every write (publish, handoff, respond, close, decision, the push half "
                    "of sync) is refused. Intended, if you meant it — nothing this project does "
                    "is visible to anyone else until it enrolls.",
                    "dkify mesh enroll   # when you are ready to publish",
                )
            )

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


#: DK050–DK053 look at the machine's live agent roster, not at this checkout.
#:
#: THEY ARE DELIBERATELY NOT PART OF `collect()`. That function's contract is "every problem
#: THIS CHECKOUT has", and it is called by tests and by other commands that need the same
#: answer twice. Roster findings depend on whatever sessions happen to be running, so folding
#: them in made `collect()` return different findings on the same checkout minute to minute —
#: which immediately broke two tests asserting a freshly scaffolded project is clean. They
#: were right to break: a project is not unhealthy because of a session in another repo.
#:
#: `doctor_command` calls both, because the plan asks `dkify doctor` to report these and that
#: is the surface people read. A session spans repos even when a project does not — which is
#: why the registry is user-level — so scoping these per-project would hide the one failure
#: they exist to catch: a name claiming one repo while the session touches three.
#:
#: All four degrade to silence rather than to noise. No registry, no `claude` binary, or an
#: unreadable roster produces no findings at all, because a machine that has not opted into
#: the naming scheme is not a broken machine.
def session_findings(
    registry=None,
    fleet: list | None = None,
    closed: set[str] | None = None,
) -> list[Finding]:
    """The agent-roster checks. Arguments are injection points for tests, not for callers."""
    from dkify.namespace import Registry as NamespaceRegistry
    from dkify.namespace import registry_path
    from dkify import sessions as sessions_mod

    findings: list[Finding] = []

    # ---- DK050 the registry itself -----------------------------------------
    try:
        reg = registry if registry is not None else NamespaceRegistry.load()
    except RuntimeError as e:
        return [
            Finding(
                "warn",
                "DK050",
                "the namespace registry cannot be read",
                str(e),
                f"fix or remove {registry_path()}",
            )
        ]

    live = fleet if fleet is not None else sessions_mod.live_sessions()
    if not live:
        # Nothing to reconcile. Say nothing — an absent registry only matters once there are
        # sessions to name, and reporting it on every machine would train people to skip it.
        return findings

    if not reg.exists:
        findings.append(
            Finding(
                "info",
                "DK050",
                f"{len(live)} agent session(s) running with no namespace registry",
                "Session names cannot be reconciled against anything, so a name is only as "
                "good as the attention of whoever typed it. The registry is the closed "
                "vocabulary that holds a project token steady across its repos.",
                f"create {registry_path()} — see .dk/plans/"
                "2026-09-19-agent-naming-and-namespace-registry.md section 4.2",
            )
        )
        return findings

    # ---- DK051 names the registry does not recognise ------------------------
    # Rule 8: address by name, reconcile by ref. The ref is what identifies the session in
    # the finding, because the name is the thing under suspicion.
    unregistered: list[str] = []
    for session in live:
        parsed = session.parsed
        if parsed is None:
            unregistered.append(f"[{session.ref}] {session.name!r} — not <org>/[<program>/]"
                                "<project>/<focus>")
            continue
        problems = parsed.violations()
        if problems:
            unregistered.append(f"[{session.ref}] {session.name} — {problems[0]}")
        elif not reg.knows(parsed.coordinates):
            unregistered.append(
                f"[{session.ref}] {session.name} — {parsed.coordinates.prefix} is not a "
                "registered project"
            )
    if unregistered:
        findings.append(
            Finding(
                "warn",
                "DK051",
                f"{len(unregistered)} live session name(s) the registry does not recognise",
                "; ".join(unregistered),
                "rename the session to a registered org/project, or add the project to "
                f"{registry_path()}",
            )
        )

    # ---- DK052 one session per working tree ---------------------------------
    # Plan 6.4's cap is per TREE, not per project: two sessions on `carbon-stack` were fine
    # once they held separate worktrees; one tree with two sessions was not. On 2026-09-19
    # that pair collided twice before negotiating worktrees between themselves.
    by_tree: dict[Path, list] = {}
    for session in live:
        tree = session.working_tree
        if tree is not None:
            by_tree.setdefault(tree, []).append(session)
    for tree, sharing in sorted(by_tree.items()):
        if len(sharing) > 1:
            who = ", ".join(f"[{s.ref}] {s.name}" for s in sharing)
            findings.append(
                Finding(
                    "warn",
                    "DK052",
                    f"{len(sharing)} live sessions share the working tree {tree}",
                    f"{who}. Two agents editing one tree collide over HEAD, the index and "
                    "the stash. The cap is one session per working tree, not per project — "
                    "several sessions on one project are fine once each holds its own tree.",
                    f"git -C {tree} worktree add ../{tree.name}-<agent> -b <branch> origin/main",
                )
            )

    # ---- DK053 finished sessions still holding a roster slot ----------------
    # Plan 6.8, as amended: a background session stops itself, but an interactive one cannot
    # — the human owns the terminal — so it lingers.
    #
    # Keyed on `done` WITHOUT a following `close`. Those are two events precisely so this
    # check can exist: `done` is the session's own report that its criteria are met (6.8
    # tells it to report), and `close` is the SessionEnd hook observing that it really ended.
    # Keying on `close` instead would make this dead code — the lingering case is a human who
    # walked away, so SessionEnd never runs.
    #
    # Not a criticism of the session. It may simply mean the human widened the mandate after
    # the report, in which case the answer is a fresh `done` later, not a close now.
    done = closed if closed is not None else sessions_mod.finished_refs()
    lingering = [s for s in live if s.ref in done]
    if lingering:
        who = ", ".join(
            f"[{s.ref}] {s.name}" + (" (interactive)" if s.interactive else "") for s in lingering
        )
        findings.append(
            Finding(
                "warn",
                "DK053",
                f"{len(lingering)} session(s) reported done but are still on the roster",
                f"{who}. Each recorded `done` in the lineage ledger and has not ended. A "
                "finished session that stays alive is what makes a roster unreadable, and "
                "unrelated work arriving at one is a spawn, always. If the mandate genuinely "
                "widened, that is a widened focus and a later `done`, not a close.",
                "claude stop <id>   # or attach and close it if it still holds a worktree",
            )
        )

    return findings


_LEVEL_STYLE = {"error": "red", "warn": "yellow", "info": "dim"}
_LEVEL_LABEL = {"error": "FAIL", "warn": "WARN", "info": "note"}


def doctor_command(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show the detail for every finding."),
    fix: bool = typer.Option(
        False, "--fix", help="Repair what can be repaired safely (currently: stale absolute paths)."
    ),
):
    """Audit this checkout: is it wired up, current, and runnable on this machine?"""
    project_root = Path.cwd()
    if not (project_root / ".dk").is_dir():
        console.print("[red]No .dk/ directory found. Run `dkify init <name>` first.[/red]")
        raise typer.Exit(1)

    if fix:
        from dkify.scaffold.rehome import rehome

        repaired = rehome(project_root)
        for rel in repaired:
            console.print(f"  [green]fixed[/green] {rel} [dim](rehomed)[/dim]")
        if repaired:
            console.print()

    findings = collect(project_root) + session_findings()
    if not findings:
        console.print("[green]All good.[/green] Nothing to fix in this checkout.")
        return

    for level in ("error", "warn", "info"):
        group = [f for f in findings if f.level == level]
        if not group:
            continue
        for f in group:
            style = _LEVEL_STYLE[level]
            console.print(f"[{style}]{_LEVEL_LABEL[level]}[/{style}]  [bold]{f.title}[/bold] [dim]({f.code})[/dim]")
            if verbose or level == "error":
                # markup=False: a finding's detail is DATA, not markup. DK051/DK053 quote
                # session refs in the roster's own `[4498c6]` notation, and Rich reads a
                # bracketed token as a style tag and deletes it — which silently removed the
                # one identifier the naming scheme says to reconcile by (plan rule 8:
                # address by name, reconcile by ref). Any finding embedding a bracketed
                # value had the same latent bug.
                console.print("      " + f.detail, style="dim", markup=False)
            if f.remedy:
                console.print(f"      [cyan]{f.remedy}[/cyan]")
        console.print()

    errors = [f for f in findings if f.level == "error"]
    warns = [f for f in findings if f.level == "warn"]
    console.print(
        f"[bold]{len(errors)} to fix[/bold], {len(warns)} to look at"
        + ("" if verbose else "   [dim](-v for detail)[/dim]")
    )
    if errors:
        raise typer.Exit(1)
