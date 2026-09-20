"""`~/.dk/namespace.yaml` — the closed vocabulary behind agent session names.

WHY A REGISTRY AND NOT A CONVENTION. Prose in a context file will not hold `carbon-stack`
steady against `carbon`, `carbon-dev` and `carbon-clerk`. On 2026-09-19 a five-session roster
was reviewed and every name failed, each on a different axis — named for the working
directory, for the current task, for a topic that had gone stale, or for a generated token
carrying no signal. The common fault was that each name was chosen on a *volatile* axis. A
closed vocabulary makes the stable part a lookup rather than a choice.

THE GRAMMAR (plan 3.1):

    <org>/[<program>/]<project>/<focus>[+<role>][#<n>]

PARSING IS END-ANCHORED (plan 3.2), which is what keeps `program` genuinely optional rather
than forcing an empty segment into every name: **the first segment is always `org`, the last
is always `focus`, and everything between is the path to the project, most-general first.**
That parses 3, 4 and 5 segment names uniformly, so `programs` is a tuple here even though
today's schema nests exactly one level — a name is parsed on its own shape, and the registry
then decides whether that shape is one it knows.

WHAT THIS MODULE DOES NOT DO. It does not set a session's name. Nothing in dkify can: the
name lives in the agent harness, and on Claude Code the only writable surface is the job's
own state file. This module resolves and validates; the caller proposes.

USER-LEVEL, NOT PER-REPO. `~/.dk/namespace.yaml` sits beside `~/.dk/credentials.json`
because a *session* spans repos even when a project does not. A per-repo registry would be
copied into each repo and drift — which is the failure it exists to prevent.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from dkify.config.versioning import Migration, VersionError, gate

#: Schema version written into the file. A reader that finds a higher number refuses rather
#: than guessing, because a half-understood registry resolves a *wrong* project, and a wrong
#: project is worse than no answer — it is the `Dkify upgrade` failure with extra confidence.
#:
#: A *lower* number is migrated forward through `MIGRATIONS` instead. That asymmetry is the
#: whole rule, and it is enforced by `dkify.config.versioning.gate` rather than restated
#: here — `Registry.load` used to implement it as `version != VERSION`, which refused both
#: directions and left an older file with no way forward at all.
VERSION = 1

#: Declared, in-memory, one step each. Empty while VERSION is 1: there is no v0, so there
#: is nothing to migrate from. The chain is checked on load, and a gap in it reports itself
#: as a dkify defect rather than silently skipping a step — which is the failure mode that
#: makes an undeclared migration worse than a refusal.
MIGRATIONS: tuple[Migration, ...] = ()

NAMESPACE_REL = ".dk/namespace.yaml"

#: Plan rule 4: lowercase kebab-case, ASCII, no spaces. `"Dkify upgrade"` required shell
#: quoting merely to address it as a `SendMessage` target.
_SEGMENT_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

#: Plan 3.6. Names are typed as addresses, so length is a real cost and the roster is the
#: lookup table. These are budgets, not hard limits on what will parse — `parse()` accepts an
#: over-long name and `violations()` reports it, because refusing to parse a name you can see
#: in the roster would make the drift undiagnosable.
MAX_NAME_LENGTH = 64

#: THE PER-SEGMENT BUDGET APPLIES TO THE REGISTRY-CONTROLLED SEGMENTS, NOT TO `focus`.
#:
#: Plan 3.6 says "each segment <= 20", but the plan's own worked examples break that rule
#: everywhere it matters, and always on `focus`: `deploy-app-to-spoke-alchemy` is 27,
#: `contract-v2-with-dkify-cli` is 26, `update-contract-v2-with-dkify-cli` is 33. Plan 3.4
#: then *mandates* the `-with-<partner>` suffix, which lengthens `focus` by construction and
#: forbids abbreviating it — the suffix must match the partner's `project` token verbatim or
#: grep-based reconciliation fails on exactly the case it exists for.
#:
#: 3.6 also presents `dk/dkos/carbon-stack/contract-v2-with-dkify-cli` (47 characters) as
#: within budget, which only holds if the binding constraint there is the 64-character total.
#: So the reading that makes the plan self-consistent is: `org`, `program`, `project` and
#: `role` are short by nature and registry-controlled, and take the 20; `focus` is prose-ish
#: by nature and takes the total. Enforcing 20 on `focus` would fail nearly every name the
#: plan itself proposes, including the one in section 7's migration table.
MAX_SEGMENT_LENGTH = 20


class NamespaceError(RuntimeError):
    """Base for everything this module raises."""


class RegistryError(NamespaceError):
    """The registry file exists but cannot be trusted — unreadable, wrong version, wrong shape."""


class UnknownRepo(NamespaceError):
    """A path resolved to no registered project.

    Carries the path so the caller can offer to add it. Plan 4.4 step 3 is explicit that this
    is where a machine stops and a human answers: **do not guess.**
    """

    def __init__(self, path: Path):
        self.path = path
        super().__init__(f"{path} is not in any project's repos list in the namespace registry")


def registry_path() -> Path:
    """`~/.dk/namespace.yaml`. `DK_NAMESPACE` overrides it, for tests and for a machine that
    keeps this somewhere specific."""
    override = os.environ.get("DK_NAMESPACE")
    return Path(override) if override else Path.home() / NAMESPACE_REL


def _expand(raw: str | os.PathLike) -> Path:
    """`~/Code/carbon` as written in the registry -> an absolute path.

    `~` goes through `Path.home()`, which is also what `entry_snippet` writes a path back
    with. One notion of home, in one place: when the two disagreed, `entry_snippet` produced
    a tilde path that `load()` then resolved somewhere else entirely, so a snippet offered to
    a human could not be pasted back and made to resolve.

    Deliberately NOT `.resolve()`: on macOS `/tmp` is a symlink to `/private/tmp`, and
    resolving one side of a comparison but not the other is how a registry that is plainly
    correct reports every repo as unregistered. Both sides go through this one function.
    """
    text = str(raw)
    if text == "~":
        return Path.home()
    if text.startswith("~" + os.sep) or text.startswith("~/"):
        return (Path.home() / text[2:]).absolute()
    # `~otheruser` is left to the stdlib; it has no relationship to this process's home.
    return Path(os.path.expanduser(text)).absolute()


@dataclass(frozen=True)
class Coordinates:
    """The stable part of a session name: everything except `focus`.

    This is the half a machine can know. `focus` is the half it cannot, which is the whole
    shape of plan 5.1 — derive three segments, ask the human for one.
    """

    org: str
    project: str
    programs: tuple[str, ...] = ()

    @property
    def program(self) -> str | None:
        """The single program segment, or None. Convenience for today's one-level schema."""
        return self.programs[0] if len(self.programs) == 1 else None

    @property
    def segments(self) -> tuple[str, ...]:
        return (self.org, *self.programs, self.project)

    @property
    def prefix(self) -> str:
        """`dk/dkos/dkify-cli` — what a sorted roster clusters on."""
        return "/".join(self.segments)

    def __str__(self) -> str:
        return self.prefix


@dataclass(frozen=True)
class SessionName:
    """A parsed session name. Immutable, like the segments it mostly carries.

    Plan rule 5: `org`, `program` and `project` are immutable for the life of a session, and
    `focus` may only widen. A genuine change of project is a new session, not a rename — so
    there is deliberately no mutator here.
    """

    org: str
    project: str
    focus: str
    programs: tuple[str, ...] = ()
    role: str | None = None
    instance: int | None = None

    @property
    def coordinates(self) -> Coordinates:
        return Coordinates(org=self.org, project=self.project, programs=self.programs)

    @property
    def program(self) -> str | None:
        return self.coordinates.program

    def __str__(self) -> str:
        name = f"{self.coordinates.prefix}/{self.focus}"
        if self.role:
            name += f"+{self.role}"
        if self.instance is not None:
            name += f"#{self.instance}"
        return name

    @classmethod
    def parse(cls, raw: str) -> SessionName:
        """Parse by anchoring the ends (plan 3.2).

        Raises `ValueError` only on a shape that carries no information — fewer than three
        segments, or an empty one. Everything else that is merely *wrong* (uppercase, too
        long, an unregistered project) parses fine and is reported by `violations()`, because
        a name you can see in the roster has to be diagnosable.
        """
        text = raw.strip()
        if not text:
            raise ValueError("session name is empty")

        segments = text.split("/")
        if len(segments) < 3:
            raise ValueError(
                f"{raw!r} has {len(segments)} segment(s); the grammar needs at least "
                "<org>/<project>/<focus>"
            )
        if any(not s for s in segments):
            raise ValueError(f"{raw!r} has an empty segment; do not pad an absent program")

        org, *middle, tail = segments
        # middle is the path to the project, most-general first. The last of it is the
        # project; anything before is program nesting.
        *programs, project = middle

        focus, role, instance = _split_focus(tail)
        return cls(
            org=org,
            project=project,
            focus=focus,
            programs=tuple(programs),
            role=role,
            instance=instance,
        )

    def violations(self) -> list[str]:
        """Every way this name breaks the grammar or the length budget, in reading order.

        A list rather than a bool: a name is usually wrong in one specific way, and telling
        someone *which* is the difference between a check that gets fixed and a check that
        gets ignored.
        """
        problems: list[str] = []
        # `focus` is checked for shape but not for length — see MAX_SEGMENT_LENGTH.
        budgeted = [
            ("org", self.org),
            *(("program", p) for p in self.programs),
            ("project", self.project),
        ]
        if self.role:
            budgeted.append(("role", self.role))

        for label, value in [*budgeted, ("focus", self.focus)]:
            if not _SEGMENT_RE.match(value):
                problems.append(f"{label} {value!r} is not lowercase kebab-case ASCII")

        for label, value in budgeted:
            if _SEGMENT_RE.match(value) and len(value) > MAX_SEGMENT_LENGTH:
                problems.append(
                    f"{label} {value!r} is {len(value)} characters; the budget is "
                    f"{MAX_SEGMENT_LENGTH}"
                )

        rendered = str(self)
        if len(rendered) > MAX_NAME_LENGTH:
            problems.append(
                f"the whole name is {len(rendered)} characters; the budget is {MAX_NAME_LENGTH}"
            )
        return problems


def _split_focus(tail: str) -> tuple[str, str | None, int | None]:
    """`deploy-app+advisor#2` -> `('deploy-app', 'advisor', 2)`.

    Order matters and follows the grammar: `<focus>[+<role>][#<n>]`. The instance comes off
    first so that a `#` inside nothing else can be mistaken for part of a role.
    """
    instance: int | None = None
    if "#" in tail:
        tail, _, raw_instance = tail.rpartition("#")
        try:
            instance = int(raw_instance)
        except ValueError:
            # Keep it in the focus rather than dropping it — a bad tie-breaker should show
            # up as a grammar violation, not vanish silently.
            tail = f"{tail}#{raw_instance}"

    role: str | None = None
    if "+" in tail:
        tail, _, role = tail.partition("+")

    return tail, role or None, instance


@dataclass(frozen=True)
class Registry:
    """The loaded `namespace.yaml`, indexed for lookup rather than for round-tripping."""

    #: Absolute repo path -> the project that owns it. A *list* of repos per project is the
    #: entire point of the schema (plan 4.3): `~/Code/carbon` and its `~/Code/carbon-clerk`
    #: worktree are one project. Membership stops being inferred from the working directory
    #: and becomes a lookup, which is what kills the `Dkify upgrade` failure mode — one name
    #: claiming one repo while the session touched three.
    repos: dict[Path, Coordinates] = field(default_factory=dict)
    path: Path | None = None
    exists: bool = False

    @classmethod
    def load(cls, path: Path | None = None) -> Registry:
        """Read the registry. An absent file is not an error — it is an unconfigured machine.

        `doctor` reports that; raising here would make every other check unreachable on a
        machine that has simply not opted in yet.
        """
        target = path or registry_path()
        if not target.is_file():
            return cls(path=target, exists=False)

        try:
            raw = yaml.safe_load(target.read_text()) or {}
        except (OSError, yaml.YAMLError) as e:
            raise RegistryError(f"{target} could not be read: {e}") from e
        if not isinstance(raw, dict):
            raise RegistryError(f"{target} is not a mapping")

        # ONE DIRECTION, NOT TWO. This used to be `if version != VERSION`, an exact
        # inequality that refused a *lower* version as well as a higher one — so a v1
        # file failed closed against a v2 dkify with no migration path in existence,
        # and the error told the user to upgrade the tool they had just upgraded. The
        # rule the comment on VERSION always stated is the right one, and it now lives
        # in `dkify.config.versioning` so every versioned registry entry gets it rather
        # than restating it: migrate a lower version forward through its declared chain,
        # refuse a higher one. See that module for why those are not the same mistake.
        try:
            raw = gate(
                raw,
                current=VERSION,
                migrations=MIGRATIONS,
                what=str(target),
            )
        except VersionError as e:
            raise RegistryError(str(e)) from e

        repos: dict[Path, Coordinates] = {}
        for org, org_body in _mapping(raw.get("orgs"), target, "orgs").items():
            org_body = _mapping(org_body, target, f"orgs.{org}")
            # A project may sit directly under an org (blai) or under a program (dk/dkos).
            # The program layer is present only where a multi-repo product line genuinely
            # exists; it is not padded in for symmetry (plan 4.3).
            for project, body in _mapping(
                org_body.get("projects"), target, f"orgs.{org}.projects"
            ).items():
                _index(repos, Coordinates(org, project), body, target)
            for program, program_body in _mapping(
                org_body.get("programs"), target, f"orgs.{org}.programs"
            ).items():
                program_body = _mapping(program_body, target, f"orgs.{org}.programs.{program}")
                for project, body in _mapping(
                    program_body.get("projects"),
                    target,
                    f"orgs.{org}.programs.{program}.projects",
                ).items():
                    _index(repos, Coordinates(org, project, (program,)), body, target)

        return cls(repos=repos, path=target, exists=True)

    def resolve(self, repo: Path) -> Coordinates | None:
        """Which project owns this path? Longest registered ancestor wins, or None.

        Longest-match rather than exact-match so that a path *inside* a repo resolves, and so
        that a repo nested inside another registered repo belongs to the inner one.
        """
        candidate = _expand(repo)
        best: tuple[int, Coordinates] | None = None
        for registered, coords in self.repos.items():
            if candidate == registered or registered in candidate.parents:
                depth = len(registered.parts)
                if best is None or depth > best[0]:
                    best = (depth, coords)
        return best[1] if best else None

    def knows(self, coords: Coordinates) -> bool:
        """Is this org/programs/project a registered project, regardless of any repo path?

        The check behind 'is the live roster's name one we recognise'.
        """
        return coords in set(self.repos.values())

    def projects(self) -> list[Coordinates]:
        """Every registered project, sorted the way a roster sorts."""
        return sorted(set(self.repos.values()), key=lambda c: c.prefix)

    def repos_for(self, coords: Coordinates) -> list[Path]:
        """Every path this project owns. The allowlist a cross-repo edit is checked against."""
        return sorted(p for p, c in self.repos.items() if c == coords)


def _mapping(value, target: Path, where: str) -> dict:
    """A mapping, an absent key, or a clear error. Never a silent skip."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise RegistryError(f"{target}: {where} should be a mapping, found {type(value).__name__}")
    return value


def _index(repos: dict[Path, Coordinates], coords: Coordinates, body, target: Path) -> None:
    body = _mapping(body, target, f"{coords.prefix}")
    listed = body.get("repos") or []
    if isinstance(listed, str):
        raise RegistryError(
            f"{target}: {coords.prefix}.repos is a string; it must be a list, because a "
            "project owning several repos is the point of the schema"
        )
    for entry in listed:
        path = _expand(entry)
        previous = repos.get(path)
        if previous is not None and previous != coords:
            raise RegistryError(
                f"{target}: {path} is claimed by both {previous.prefix} and {coords.prefix}. "
                "A repo belongs to exactly one project."
            )
        repos[path] = coords


def landing_repo(start: Path | None = None) -> Path:
    """The repo a change lands in — plan 4.4 step 1.

    The git toplevel of `start`, which for a worktree is the *worktree*, not the main
    checkout. That is deliberate and is why `repos` is a list: `~/Code/carbon` and
    `~/Code/carbon-clerk` are separate paths and one project.

    Falls back to the absolute path when `start` is not a git repository at all — `hydrogen`
    is not one, and the plan names it.
    """
    base = _expand(start or Path.cwd())
    try:
        result = subprocess.run(
            ["git", "-C", str(base), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return base
    if result.returncode != 0 or not result.stdout.strip():
        return base
    return _expand(result.stdout.strip())


def derive(start: Path | None = None, registry: Registry | None = None) -> Coordinates:
    """Steps 1–3 of plan 4.4: landing repo -> org/program?/project.

    Raises `UnknownRepo` rather than inventing a project. Step 3 is the load-bearing one:
    **do not guess.** A guessed project is the `Dkify upgrade` failure — a name that claimed
    one repo while the session touched three — restated with more confidence.

    `focus` is not derived. It is step 4, and it is the one segment a machine cannot know.
    """
    reg = registry if registry is not None else Registry.load()
    repo = landing_repo(start)
    coords = reg.resolve(repo)
    if coords is None:
        raise UnknownRepo(repo)
    return coords


def compose(
    coords: Coordinates,
    focus: str,
    role: str | None = None,
    instance: int | None = None,
) -> SessionName:
    """Step 5 of plan 4.4: put the derived segments and the human's `focus` together.

    Composition does not validate — `SessionName.violations()` does, separately, so that the
    caller can show a proposed name *and* what is wrong with it rather than refusing to show
    anything.
    """
    return SessionName(
        org=coords.org,
        project=coords.project,
        focus=focus.strip(),
        programs=coords.programs,
        role=role,
        instance=instance,
    )


def entry_snippet(coords: Coordinates, repo: Path) -> str:
    """The YAML a human can paste to register a repo — plan 4.4 step 3's 'offer to add it'.

    A snippet rather than an automatic write. The registry is the authority the whole scheme
    rests on; a tool that edits it silently on a cache miss would let a typo become a project.
    """
    expanded = _expand(repo)
    try:
        shown = "~/" + str(expanded.relative_to(Path.home()))
    except ValueError:
        shown = str(expanded)

    lines = ["orgs:", f"  {coords.org}:"]
    indent = "    "
    if coords.programs:
        lines.append(f"{indent}programs:")
        for program in coords.programs:
            lines.append(f"{indent}  {program}:")
            indent += "    "
    lines.append(f"{indent}projects:")
    lines.append(f"{indent}  {coords.project}: {{ repos: [{shown}] }}")
    return "\n".join(lines) + "\n"
