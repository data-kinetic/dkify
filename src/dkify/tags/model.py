"""`dk-tags.v1` — the shape of an executable tag."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dkify.config import ConfigError, read_raw

SCHEMA = "dk-tags.v1"
TAGS_REL = ".dk/tags.yaml"

Severity = Literal["error", "warn", "info"]

CheckKind = Literal[
    "grep",         # a regex over in-scope files; `must` says absent or present
    "command",      # a shell command; `must_exit` says what counts as passing
    "pytest",       # a pytest selector
    "file_exists",  # a path that has to be there (or not)
    "manual",       # migration debt: reported as SKIP, never as PASS
]

#: Declared with TAGS_SCHEMA, which needs them to build its enums. Imported rather
#: than restated for the reason TIER_ORDER moved: the first schema that restated a
#: vocabulary drifted from it immediately, and DK006 caught it on a fresh project.
from dkify.config.registry import VALID_KINDS, VALID_SEVERITY  # noqa: E402


class TagValidationError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Enforcement:
    kind: CheckKind
    #: grep
    pattern: str = ""
    must: Literal["absent", "present"] = "absent"
    #: command / pytest
    run: str = ""
    selector: str = ""
    must_exit: int = 0
    #: file_exists
    path: str = ""
    #: manual
    note: str = ""
    message: str = ""

    @property
    def runnable(self) -> bool:
        """`manual` is a placeholder for a check nobody has written yet.

        Reported as SKIP rather than PASS, so migration debt is visible instead of
        looking like a green tag.
        """
        return self.kind != "manual"


@lru_cache(maxsize=512)
def _glob_re(pattern: str) -> re.Pattern:
    """Translate a path glob, with `**` spanning directory boundaries.

    NOT `fnmatch`. `fnmatch` treats `**` as a single `*` and lets `*` cross `/`, so
    `src/**/*.py` requires a directory under `src/` and does NOT match `src/a.py` — while
    `src/*.py` DOES match `src/deep/nested/a.py`. Both are the opposite of what the idiom
    means everywhere else a developer meets it.

    That matters more here than it would elsewhere: a scope that silently matches nothing
    produces a tag whose checks never run and which therefore always passes, which is the
    exact failure this whole module exists to end.

      **/     zero or more directories
      **      anything, including separators
      *       anything except a separator
      ?       one character except a separator
    """
    out = ["(?s:"]
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")      # zero or more directories
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    out.append(")\\Z")
    return re.compile("".join(out))


@dataclass(frozen=True)
class Scope:
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()

    def matches(self, rel_path: str) -> bool:
        if self.include and not any(_glob_re(p).match(rel_path) for p in self.include):
            return False
        return not any(_glob_re(p).match(rel_path) for p in self.exclude)


def _command_matches(command: str, applies_to: tuple[str, ...], registry=None) -> bool:
    """`dk.implement`, `/dk-implement` and `dk-implement` are the same command.

    Resolved on both sides through the command registry, because `applies_to` is written
    by hand in `tags.yaml` and the caller's command id comes from a run record — two
    sources that have no reason to agree on spelling. An app ID is matched as written,
    never as `dk-<id>`; a legacy dotted pack ID in `applies_to` (`cap.setup`, a free
    string that is never rewritten) matches the dashed ID through the registry alias
    (spec 015 FR-009, FR-034). A name that will not resolve is compared as written rather
    than raising: a typo in a budget's scope should narrow that budget, never break the
    run it was supposed to be measuring.
    """
    from dkify.command_names import same_command
    from dkify.command_registry import reader_registry

    registry = registry or reader_registry()
    return any(same_command(command.strip().lstrip("/"), c.strip().lstrip("/"), registry)
               for c in applies_to)


@dataclass(frozen=True)
class Tag:
    id: str
    title: str
    severity: Severity = "error"
    active: bool = False
    category: str = ""
    scope: Scope = field(default_factory=Scope)
    enforce: tuple[Enforcement, ...] = ()
    guidance: str = ""

    @property
    def enforceable(self) -> bool:
        return any(e.runnable for e in self.enforce)


@dataclass(frozen=True)
class Budget:
    """A constraint on what the HARNESS spends, not on what the code looks like.

    `enforcement` is stated per budget and is deliberately honest:
      hard    refused at the point of spending
      scored  measured after the fact, from the agent's own record of its tool calls
              (`budgets.score_run`); "unmeasured", never 0, where there is none
    """

    id: str
    title: str
    enforcement: Literal["hard", "scored"] = "scored"
    applies_to: tuple[str, ...] = ()
    limits: dict = field(default_factory=dict)
    routing: dict = field(default_factory=dict)
    on_exceed: Literal["warn", "offload", "halt"] = "warn"
    active: bool = True


@dataclass
class TagFile:
    schema: str = SCHEMA
    version: int = 1
    tags: list[Tag] = field(default_factory=list)
    budgets: list[Budget] = field(default_factory=list)
    #: The project these tags were read from; `applies_to` resolves command IDs through
    #: its command registry (installed packs and harnesses). None means core alone.
    project_root: Path | None = field(default=None, repr=False, compare=False)

    def active_tags(self) -> list[Tag]:
        return [t for t in self.tags if t.active]

    def tag(self, tag_id: str) -> Tag | None:
        return next((t for t in self.tags if t.id == tag_id.strip("[]")), None)

    def budget(self, budget_id: str, *, command: str | None = None) -> Budget | None:
        """The budget, unless `applies_to` says it does not govern `command` (FR-010).

        ENFORCING `applies_to` HERE rather than at each consumer is what makes it real
        for budgets nobody has written a consumer for yet. Every caller already reads a
        `None` as "no such budget, carry on", so the scoping arrives at all five lookup
        sites at once and a sixth cannot forget it.

        `command=None` means the caller does not KNOW which dk command is running, not
        that none is — and a budget silently skipped on a maybe would be the worse
        failure of the two. Every live consumer passes one.
        """
        found = next((b for b in self.budgets if b.id == budget_id.strip("[]")), None)
        if found is None or not found.applies_to or command is None:
            return found
        from dkify.command_registry import reader_registry
        return found if _command_matches(command, found.applies_to,
                                         reader_registry(self.project_root)) else None


def _enforcement_from(raw: dict, where: str, problems: list[str]) -> Enforcement | None:
    kind = str(raw.get("kind", "")).strip()
    if kind not in VALID_KINDS:
        problems.append(f"{where}: kind {kind!r} is not one of {', '.join(VALID_KINDS)}")
        return None
    if kind == "grep" and not raw.get("pattern"):
        problems.append(f"{where}: a grep check needs a pattern")
        return None
    if kind == "command" and not raw.get("run"):
        problems.append(f"{where}: a command check needs `run`")
        return None
    if kind == "file_exists" and not raw.get("path"):
        problems.append(f"{where}: a file_exists check needs a path")
        return None
    must = str(raw.get("must", "absent"))
    if must not in ("absent", "present"):
        problems.append(f"{where}: must is {must!r}; valid: absent, present")
        return None
    return Enforcement(
        kind=kind,  # type: ignore[arg-type]
        pattern=str(raw.get("pattern", "")),
        must=must,  # type: ignore[arg-type]
        run=str(raw.get("run", "")),
        selector=str(raw.get("selector", "")),
        must_exit=int(raw.get("must_exit", 0)),
        path=str(raw.get("path", "")),
        note=str(raw.get("note", "")),
        message=str(raw.get("message", "")),
    )


def validate(data: dict) -> tuple[TagFile, list[str]]:
    """Parse and check. Returns everything it could read plus every problem it found.

    THE STRUCTURE IS THE SCHEMA'S NOW (009). `TAGS_SCHEMA.validate` does the field
    types, the defaults, the unknown-key reports and the drop-or-repair decision,
    which is what this function used to do by hand across seventy lines. It reads
    collecting, not fail-fast, because that is what this file has always promised:
    a broken tag is dropped and the rest are honoured.

    WHAT STAYS HERE, because none of it is a per-field fact — the same split Phase 2
    made for gate-name uniqueness and the `secrets.yaml` rules:

      * an enforcement row is a discriminated union on `kind` (`_enforcement_from`).
      * a tag must declare at least one enforcement. That is a rule about the whole
        tag, and `tags.md` has always said it in prose: "if you can't write a test
        for it, it's not a tag — it's a guideline".
      * an id may not be declared twice. A property of the list, not of a row in it.
    """
    from dkify.config.registry import TAGS_SCHEMA
    from dkify.config.types import UNUSABLE, Context, Where

    problems: list[str] = []
    if not isinstance(data, dict):
        return TagFile(), [f"<root>: must be a mapping, got {type(data).__name__}"]

    shaped, errors = TAGS_SCHEMA.validate(data, Where(TAGS_REL, ""), Context())
    problems += [f"{e.where.key or '<root>'}: {e.message}" for e in errors]
    if shaped is UNUSABLE:
        return TagFile(), problems

    out = TagFile(version=int(shaped.get("version") or 1))

    for raw in shaped.get("tags") or []:
        tag_id = str(raw["id"]).strip("[] ")
        where = f"tags[{tag_id}]"
        if not raw.get("title"):
            problems.append(f"{where}: has no title")

        checks: list[Enforcement] = []
        for j, rawcheck in enumerate(raw.get("enforce") or []):
            if not isinstance(rawcheck, dict):
                problems.append(f"{where}.enforce[{j}]: must be a mapping")
                continue
            check = _enforcement_from(rawcheck, f"{where}.enforce[{j}]", problems)
            if check:
                checks.append(check)

        if not checks:
            # THE RULE, ENFORCED. `tags.md` has always said "if you can't write a test
            # for it, it's not a tag — it's a guideline". This is where that stops being
            # a sentence in a header.
            problems.append(
                f"{where}: declares no enforcement. A tag with no runnable check is a "
                f"guideline — put it in the constitution, not here."
            )

        raw_scope = raw.get("scope") or {}
        out.tags.append(Tag(
            id=tag_id,
            title=str(raw.get("title") or ""),
            severity=raw.get("severity") or "error",
            active=bool(raw.get("active", False)),
            category=str(raw.get("category") or ""),
            scope=Scope(
                include=tuple(str(p) for p in (raw_scope.get("include") or ())),
                exclude=tuple(str(p) for p in (raw_scope.get("exclude") or ())),
            ),
            enforce=tuple(checks),
            guidance=str(raw.get("guidance") or ""),
        ))

    seen: set[str] = set()
    for tag in out.tags:
        if tag.id in seen:
            problems.append(f"tags[{tag.id}]: declared more than once")
        seen.add(tag.id)

    for raw in shaped.get("budgets") or []:
        out.budgets.append(Budget(
            id=str(raw["id"]).strip("[] "),
            title=str(raw.get("title") or ""),
            enforcement=raw.get("enforcement") or "scored",
            applies_to=tuple(str(c) for c in (raw.get("applies_to") or ())),
            limits=raw.get("limits") or {},
            routing=raw.get("routing") or {},
            on_exceed=raw.get("on_exceed") or "warn",
            active=bool(raw.get("active", True)),
        ))

    return out, problems


def load_tags(project_root: Path, *, strict: bool = False) -> TagFile:
    """The project's tags, or an empty file when it has none.

    `strict` raises on any problem; otherwise a malformed entry is dropped and the rest is
    returned — `doctor` reports, and a broken tag should not make the CLI unusable.

    READ RAW, VALIDATED COLLECTING. `read_raw` rather than `load` is deliberate and is
    the only correct order now that this file has a schema: `load` COERCES, and a
    fail-fast coerce is precisely the contract this loader must not have — one
    mistyped budget would take every tag in the project with it. `validate()` below
    applies TAGS_SCHEMA in collecting mode instead, so the file is still read through
    the registry (which is what the Phase 2 gate asks, and what gets a parse failure
    reported with its path) and validated exactly once, by the function that owns the
    rules a per-field schema cannot state.
    """
    path = Path(project_root) / TAGS_REL
    if not path.exists():
        return TagFile()
    try:
        data = read_raw(TAGS_REL, project_root)
    except ConfigError as exc:
        if strict:
            raise TagValidationError([str(exc)]) from exc
        return TagFile()
    tagfile, problems = validate(data)
    if problems and strict:
        raise TagValidationError(problems)
    tagfile.project_root = Path(project_root)
    return tagfile
