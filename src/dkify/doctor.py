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

CODE RANGES. DK008 known scaffold inventory absent from the manifest · DK009 legacy command bodies pending migration · DK001–DK005 portability and manifest · DK006 typed config fields that do
not resolve, generated from the registry · DK007 a configured agent's model alias
naming a provider whose credential is absent · DK010–DK018 packs and their suites ·
DK020–DK028 agents, their context files, the session brief, runtimes and MCP ·
DK030–DK037 the distributor ·
DK040–DK044 the mesh ·
DK045 telemetry state (beside DK027) ·
DK046 local sqlite store · DK047 launcher ownership · DK048 shared venv behind the project's declared dependencies ·
DK049 a machine-local file (`.goose/slash-commands.yaml`) tracked by git ·
DK054 project version pin mismatch or invalid pin ·
DK055 a project check that raised unexpectedly ·
DK056 a checkout enrolled with Carbon, before DK-OS (#372) ·
DK057 task worktrees and task branches no run accounts for (DKOSPLAT-103) ·
DK050–DK053 the agent session roster: the namespace registry, names it does not recognise,
two sessions in one working tree, and sessions past their declared exit criteria.
"""

from __future__ import annotations

import shutil  # noqa: F401 — retained for callers patching doctor.shutil
import subprocess  # noqa: F401 — retained for callers patching doctor.subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import typer
import yaml
from rich.markup import escape
from dkify.config import read_config

from dkify.output import console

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


def __getattr__(name: str):
    """Expose the historic registry names without a cold-import cycle."""
    if name in {"CHECKS", "SESSION_CHECKS", "Check", "DoctorCtx"}:
        from dkify import doctor_checks
        return getattr(doctor_checks, name)
    raise AttributeError(name)

def collect(project_root: Path) -> list[Finding]:
    """Every problem this checkout has, in the order someone should fix them."""
    from dkify.scaffold import manifest as mf

    config = read_config(project_root)
    ctx = __getattr__("DoctorCtx")(project_root, config, mf.load(project_root), None, None)
    findings: list[Finding] = []
    checks = globals().get("CHECKS")
    if checks is None:
        checks = __getattr__("CHECKS")
    for check in checks:
        try:
            findings.extend(check.run(ctx))
        except Exception:
            label = ", ".join(check.codes) or check.run.__name__
            findings.append(Finding(
                "error", "DK055", f"doctor check {label} failed",
                "The check could not complete; other checks continued. "
                "No exception detail is shown because diagnostic inputs can contain credentials.",
                "inspect the named check or report the failure; doctor hides the exception to protect credentials",
            ))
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
    from dkify.doctor_checks.sessions import session_findings as _session_findings

    return _session_findings(registry, fleet, closed)


_LEVEL_STYLE = {"error": "red", "warn": "yellow", "info": "dim"}
_LEVEL_LABEL = {"error": "FAIL", "warn": "WARN", "info": "note"}


def doctor_command(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show the detail for every finding."),
    fix: bool = typer.Option(
        False, "--fix", help="Repair what can be repaired safely: stale absolute paths, and task "
                             "worktrees and branches no run accounts for (as `dkify clean` does)."
    ),
    deprecations: bool = typer.Option(False, "--deprecations", help="List compatibility paths and removal versions."),
):
    """Audit this checkout: is it wired up, current, and runnable on this machine?"""
    if deprecations:
        from dkify.deprecations import REGISTER

        for entry in REGISTER:
            console.print(f"[bold]{entry.name}[/bold]  remove in {entry.remove_in}")
            console.print(f"    {entry.where}: {entry.note}", markup=False)
        return
    project_root = Path.cwd()
    if not (project_root / ".dk").is_dir():
        console.print("[red]No .dk/ directory found. Run `dkify init <name>` first.[/red]")
        raise typer.Exit(1)

    if fix:
        from dkify.scaffold.rehome import rehome

        repaired = rehome(project_root)
        for rel in repaired:
            console.print(f"  [green]fixed[/green] {rel} [dim](rehomed)[/dim]")
        from dkify.pipeline.task_cleanup import remove_orphans, task_orphans

        orphans = [o for o in task_orphans(project_root) if o.remove]
        failed = dict((id(o), why) for o, why in remove_orphans(project_root, orphans))
        for orphan in orphans:
            line = (f"could not remove {orphan.what}: {failed[id(orphan)]}" if id(orphan) in failed
                    else f"fixed {orphan.what} (removed: no run accounts for it)")
            console.print(f"  {line}", markup=False, highlight=False, soft_wrap=True)
        if repaired or orphans:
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
            console.print(f"[{style}]{_LEVEL_LABEL[level]}[/{style}]  [bold]{escape(f.title)}[/bold] [dim]({escape(f.code)})[/dim]")
            if verbose or level == "error":
                # markup=False: a finding's detail is DATA, not markup. DK051/DK053 quote
                # session refs in the roster's own `[4498c6]` notation, and Rich reads a
                # bracketed token as a style tag and deletes it — which silently removed the
                # one identifier the naming scheme says to reconcile by (plan rule 8:
                # address by name, reconcile by ref). Any finding embedding a bracketed
                # value had the same latent bug.
                console.print("      " + f.detail, style="dim", markup=False)
            if f.remedy:
                console.print("      " + f.remedy, style="cyan", markup=False)
        console.print()

    errors = [f for f in findings if f.level == "error"]
    warns = [f for f in findings if f.level == "warn"]
    console.print(
        f"[bold]{len(errors)} to fix[/bold], {len(warns)} to look at"
        + ("" if verbose else "   [dim](-v for detail)[/dim]")
    )
    if errors:
        raise typer.Exit(1)
