"""The command catalog — what commands exist, and which install profile each belongs to.

WHY THIS MODULE EXISTS

Until v1.0 the answer to "what commands are there?" was a hardcoded list of
`(name, description)` tuples in `scaffold/init.py`, and the only copy of a command's
*body* was the file already rendered into some agent's directory. Three defects came
out of that one arrangement:

  * `dk-auto` could not delegate to `dk-plan`, because there was nothing agent-neutral
    to point at — so it inlined a copy of five other command bodies, and a fix to
    `dk-plan.md` never reached it.
  * Headless invocation had to guess whether `/dk-plan` resolves in an agent's print
    mode. For codex, gemini, qwen, cursor and opencode it does not; only the body does.
  * A description lived in Python while the text it described lived in markdown, so the
    two could drift with nothing to notice.

So the frontmatter *is* the declaration now. `templates/commands/<name>.md` carries its
own name, summary, and profile membership, and this module reads them. Adding a command
is adding a file; it needs no edit here and no edit in `init.py`.

Bodies ship in the wheel; command_bodies resolves project overrides and legacy sources.
Agent surfaces and headless execution consume that same resolver.

PROFILES

A profile filters this catalog; it does not own files. `minimal` is the SDD spine,
`dev` is the developer surface, `full` adds the commands that are inert without an
external system to talk to (a Plane workspace, a mesh coordinator, a Grafana stack).
Membership is declared per command, in the command, so a new command decides its own
profiles rather than being added to a list somewhere else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from dkify.command_names import normalize_command, to_v1_command

#: Ordered widest-last. `minimal ⊂ dev ⊂ full` is a convention the templates keep, not
#: something enforced here — a command is in a profile iff it says so.
PROFILES: tuple[str, ...] = ("minimal", "dev", "full")

DEFAULT_PROFILE = "dev"


def canonical_name(name: str) -> str:
    """Translate a 2.3 dotted command id without changing non-command schemas."""
    return normalize_command(name)


def legacy_name(name: str) -> str:
    return to_v1_command(name)

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\s*\n", re.S)


class CatalogError(RuntimeError):
    """A command template is missing, malformed, or contradicts its own filename."""


@dataclass(frozen=True)
class CommandSpec:
    """One command, as declared by its own template."""

    name: str
    summary: str
    body: str
    #: Profiles this command is installed under. Never empty — a command in no profile
    #: is unreachable, which is a template bug rather than a valid state.
    profiles: tuple[str, ...]
    #: Pipeline position, where the command has one (`specify`, `plan`, …). Phase 4's
    #: orchestrator walks these; a command without one is not a pipeline phase.
    stage: str | None = None
    #: Artifacts the command is expected to produce, relative to the feature dir. Used by
    #: phase 2's result protocol as the last-resort check that a headless run did
    #: something, when neither a result file nor a parsable envelope came back.
    writes: tuple[str, ...] = field(default_factory=tuple)
    reads: tuple[str, ...] = field(default_factory=tuple)
    #: `(filename, content)` for the command's reference bundle — the detail its spine
    #: points at instead of carrying. See `REFERENCE_DIR`.
    reference: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    #: May this command run with no human at the keyboard? DEFAULT FALSE, and the
    #: default is the whole point: a command earns headless execution by declaring it,
    #: rather than by nobody having thought about it. `dk-debug` drives a browser and
    #: files issues; `dk-mesh` writes to a shared directory other projects read. Those
    #: are not headless-capable by omission, and an allow-list generated from the bare
    #: catalog would have said they were.
    headless: bool = False

    def in_profile(self, profile: str) -> bool:
        return profile in self.profiles


def strip_frontmatter(text: str) -> tuple[dict, str]:
    """Split a canonical body into its declaration and its prose.

    Returns `({}, text)` when there is no frontmatter, so this is safe on a pack command
    or a hand-written body that has not been migrated yet.
    """
    m = _FRONTMATTER.match(text)
    if not m:
        return {}, text
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise CatalogError(f"unparsable frontmatter: {exc}") from exc
    if not isinstance(data, dict):
        raise CatalogError("frontmatter must be a mapping")
    return data, text[m.end():]


#: Where a command's reference bundle lives, relative to the commands directory:
#: `templates/commands/reference/<name>/*.md`, installed to
#: `.dk/commands/reference/<name>/*.md`.
#:
#: PROGRESSIVE DISCLOSURE, AND WHY IT IS ONE COPY RATHER THAN A PER-AGENT BUNDLE.
#: `dk-debug` was 18KB, `dk-stage` 15KB — loaded in full on every invocation, most of it
#: procedure that matters for one branch of one mode. The spine says when to use the
#: command, what it promises, and the steps; the bundle carries the detail, read when a
#: step needs it.
#:
#: claude, codex and gemini use `<name>/SKILL.md` DIRECTORIES, so each could carry its own
#: bundle — but goose recipes, cursor and qwen are single files and could not, and five
#: copies of the same reference text is five things to keep in step. One copy under
#: `.dk/commands/` is agent-neutral, always present, and the path a spine can name for
#: every agent identically.
REFERENCE_DIR = "reference"


def load_reference(commands_dir: Path, name: str) -> tuple[tuple[str, str], ...]:
    """`(filename, content)` for one command's bundle, in filename order."""
    d = Path(commands_dir) / REFERENCE_DIR / name
    if not d.is_dir():
        return ()
    return tuple((p.name, p.read_text()) for p in sorted(d.glob("*.md")))


def _spec_from(path: Path) -> CommandSpec:
    data, body = strip_frontmatter(path.read_text())
    stem = path.stem

    if not data:
        raise CatalogError(
            f"{path}: no frontmatter. Every command template declares its own "
            f"name, summary, and profiles — see templates/commands/dk-plan.md."
        )

    name = str(data.get("name") or stem)
    if name != stem:
        # A mismatch means the rendered file and the catalog entry disagree about what
        # this command is called, and the agent-facing name would silently be the one
        # nobody edited.
        raise CatalogError(f"{path}: frontmatter name {name!r} does not match filename {stem!r}")

    summary = str(data.get("summary") or "").strip()
    if not summary:
        raise CatalogError(f"{path}: frontmatter has no summary")

    raw_profiles = data.get("profiles")
    if not raw_profiles:
        raise CatalogError(
            f"{path}: frontmatter declares no profiles. A command in no profile is "
            f"never installed; if that is intended, delete the template."
        )
    profiles = tuple(str(p) for p in raw_profiles)
    unknown = [p for p in profiles if p not in PROFILES]
    if unknown:
        raise CatalogError(
            f"{path}: unknown profile(s) {unknown}; valid profiles are {list(PROFILES)}"
        )

    return CommandSpec(
        name=name,
        summary=summary,
        body=body.lstrip("\n"),
        profiles=profiles,
        stage=(str(data["stage"]) if data.get("stage") else None),
        writes=tuple(str(w) for w in data.get("writes") or ()),
        reads=tuple(str(r) for r in data.get("reads") or ()),
        reference=load_reference(path.parent, stem),
        headless=_headless(path, data),
    )


def _headless(path: Path, data: dict) -> bool:
    """Read `headless:` strictly. Absent is False; anything but a real bool is an error.

    NO TRUTHINESS. `headless: "false"` is a non-empty string, and under a `bool(...)`
    it would read as True — the one misreading that hands a sandbox a command whose
    author wrote the word "false". A declaration that governs unattended execution
    fails loudly when it is malformed rather than guessing which way the author meant.
    """
    if "headless" not in data:
        return False
    value = data["headless"]
    if not isinstance(value, bool):
        raise CatalogError(
            f"{path}: headless must be true or false, not {value!r}. "
            f"Omit the key for a command that cannot run unattended."
        )
    return value


def load_catalog(templates_dir: Path) -> tuple[CommandSpec, ...]:
    """Every command declared under `templates_dir/commands`, in filename order.

    DELIBERATELY NOT CACHED. The obvious optimisation here is an `lru_cache` keyed on
    `templates_dir` — 21 files re-read on every call looks wasteful. It is also wrong:
    `upgrade`'s entire job is noticing that a template CHANGED, and the suite tests that
    by editing a template in place and re-running. A cache keyed on the path returns the
    pre-edit parse, so the improved template reaches nothing and the test that exists to
    catch exactly that failure passes. Twenty-one small reads cost under a millisecond;
    a silently stale catalog costs a fleet-wide freeze.
    """
    d = Path(templates_dir) / "commands"
    if not d.is_dir():
        raise CatalogError(f"no commands directory under {templates_dir}")
    specs = [_spec_from(p) for p in sorted(d.glob("*.md"))]
    if not specs:
        raise CatalogError(f"no command templates found in {d}")
    return tuple(specs)


def resolve(
    specs: tuple[CommandSpec, ...],
    profile: str = DEFAULT_PROFILE,
    overrides: dict | None = None,
    *,
    project_root: Path | None = None,
) -> tuple[CommandSpec, ...]:
    """The command set a project actually installs.

    `overrides` is the escape hatch that stops a profile becoming a straitjacket:
    `{"add": ["dk-mesh"], "remove": ["dk-debug"]}`. It is recorded in `.dk/config.yaml`
    so `upgrade` respects it rather than reverting to the bare profile every run.

    `remove` is applied after `add`, so listing a name in both removes it — a stated
    order beats an arbitrary one.
    """
    if profile not in PROFILES:
        raise CatalogError(f"unknown profile {profile!r}; valid profiles are {list(PROFILES)}")

    overrides = overrides or {}
    known = {s.name for s in specs}
    add = _core_overrides(overrides.get("add") or (), known, project_root)
    remove = _core_overrides(overrides.get("remove") or (), known, project_root)

    for name in sorted(add | remove):
        if name not in known:
            raise CatalogError(
                f"profile_overrides names {name!r}, which is not a command. "
                f"Run `dkify profile show` for the catalog."
            )

    chosen = {s.name for s in specs if s.in_profile(profile)} | add
    chosen -= remove
    return tuple(s for s in specs if s.name in chosen)


#: `(project, name)` pairs already reported as skipped, so a name is reported once per
#: process however many callers resolve the profile (an upgrade resolves it twice).
_REPORTED_APP_OVERRIDES: set[tuple[str, str]] = set()


def _core_overrides(names, known: set[str], project_root: Path | None) -> set[str]:
    """`profile_overrides` names as core IDs, skipping the project's app commands.

    A profile governs core commands only. App commands are always rendered from their
    `harness.yaml` (spec 015 FR-009), so a name the PROJECT's command registry owns as
    `app:<name>` is skipped, and reported once on stderr, rather than passed to
    `canonical_name`, which would turn `dataset-onboard` into `dk-dataset-onboard`. Any
    other name goes through the catalog check below exactly as before, so a typo such as
    `speciffy` still fails with the catalog hint.
    """
    import sys

    from dkify.command_registry import CORE, Registry, reader_registry

    core = Registry()
    core.register(CORE, {n for n in known if n.startswith("dk-")})
    registry = None
    out = set()
    for raw in names:
        name = str(raw).strip().lstrip("/")
        if project_root is not None and not name.startswith(("dk-", "dk.")) \
                and core.resolve(name).owner != CORE:
            registry = registry or reader_registry(project_root)
            owner = registry.resolve(name).owner
            if owner is not None and owner.kind == "app":
                key = (str(Path(project_root).resolve()), name)
                if key not in _REPORTED_APP_OVERRIDES:
                    _REPORTED_APP_OVERRIDES.add(key)
                    sys.stderr.write(f"profile_overrides: {name!r} is an app command ({owner}); "
                                     f"ignored — app commands are rendered from harness.yaml, "
                                     f"never from a profile\n")
                continue
        out.add(canonical_name(name))
    return out


def catalog_for(project_root: Path, templates_dir: Path, config: dict | None = None):
    """`resolve()` against a project's recorded profile. The common entry point."""
    from dkify.config import read_config, resolve_profile

    cfg = config if config is not None else read_config(project_root)
    profile, overrides = resolve_profile(cfg)
    return resolve(load_catalog(templates_dir), profile, overrides, project_root=project_root)


def available(*, headless_only: bool = False) -> frozenset[str]:
    """Every command this dkify build ships, by canonical dashed name.

    `headless_only` narrows to those that declare `headless: true`. That is the set an
    executor may admit; the full set is what an error message names, so a caller asking
    "why was my command rejected" can tell "no such command" from "not unattended".

    THE CATALOG, NOT A PROFILE. `resolve()` answers "what does this project install";
    this answers "what does this dkify know how to run", which is the question an
    executor's allow-list is asking — it validates a request before any project is
    checked out, so there is no profile to consult yet. Narrowing a request to the
    project's own installed set is a separate check with a separate error message
    (FR-107), and it needs the project.

    Deliberately not cached, for the reason `load_catalog` states: `upgrade`'s tests
    edit templates in place, and a cache keyed on the templates dir hands back the
    pre-edit parse.

    IT COSTS ~11ms, not the "under a millisecond" `load_catalog`'s docstring claims —
    measured, because the first version of this docstring repeated that figure without
    checking and was wrong by an order of magnitude. Most of it is `load_reference`
    globbing a directory per command, not the 23 reads. That is still nothing against
    admitting a job that will start a container, so it stays uncached; callers on the
    validation path read it once and pass it down rather than paying it per check.
    """
    from dkify.scaffold.init import _find_templates_dir

    return frozenset(
        spec.name
        for spec in load_catalog(_find_templates_dir())
        if spec.headless or not headless_only
    )
