"""`dk-tags.v1` — the shape of an executable tag."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dkify.config import ConfigError, load as config_load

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

VALID_SEVERITY = ("error", "warn", "info")
VALID_KINDS = ("grep", "command", "pytest", "file_exists", "manual")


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


def _command_matches(command: str, applies_to: tuple[str, ...]) -> bool:
    """`dk.implement`, `/dk-implement` and `dk-implement` are the same command.

    Normalized on both sides because `applies_to` is written by hand in `tags.yaml` and
    the caller's command id comes from a run record — two sources that have no reason to
    agree on spelling. A name that will not normalize is compared as written rather than
    raising: a typo in a budget's scope should narrow that budget, never break the run it
    was supposed to be measuring.
    """
    from dkify.command_names import normalize_command

    def norm(value: str) -> str:
        try:
            return normalize_command(value)
        except ValueError:
            return value.strip().lstrip("/")

    return norm(command) in {norm(c) for c in applies_to}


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
      scored  measured after the fact, from the transcript the ledger already keeps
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
        return found if _command_matches(command, found.applies_to) else None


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
    """Parse and check. Returns everything it could read plus every problem it found."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return TagFile(), [f"<root>: must be a mapping, got {type(data).__name__}"]

    out = TagFile(version=int(data.get("version", 1)))

    for i, raw in enumerate(data.get("tags") or []):
        where = f"tags[{i}]"
        if not isinstance(raw, dict):
            problems.append(f"{where}: must be a mapping")
            continue
        tag_id = str(raw.get("id", "")).strip("[] ")
        if not tag_id:
            problems.append(f"{where}: has no id")
            continue
        where = f"tags[{tag_id}]"
        if not raw.get("title"):
            problems.append(f"{where}: has no title")
        severity = str(raw.get("severity", "error"))
        if severity not in VALID_SEVERITY:
            problems.append(f"{where}: severity {severity!r}; valid: {', '.join(VALID_SEVERITY)}")
            severity = "error"

        checks: list[Enforcement] = []
        for j, rawcheck in enumerate(raw.get("enforce") or []):
            if not isinstance(rawcheck, dict):
                problems.append(f"{where}.enforce[{j}]: must be a mapping")
                continue
            check = _enforcement_from(rawcheck, f"{where}.enforce[{j}]", problems)
            if check:
                checks.append(check)

        if not checks:
            # THE RULE, ENFORCED. `tags.md` has always said "if you can't write a test for
            # it, it's not a tag — it's a guideline". This is where that stops being a
            # sentence in a header.
            problems.append(
                f"{where}: declares no enforcement. A tag with no runnable check is a "
                f"guideline — put it in the constitution, not here."
            )

        raw_scope = raw.get("scope") or {}
        out.tags.append(Tag(
            id=tag_id,
            title=str(raw.get("title", "")),
            severity=severity,  # type: ignore[arg-type]
            active=bool(raw.get("active", False)),
            category=str(raw.get("category", "")),
            scope=Scope(
                include=tuple(str(p) for p in (raw_scope.get("include") or ())),
                exclude=tuple(str(p) for p in (raw_scope.get("exclude") or ())),
            ),
            enforce=tuple(checks),
            guidance=str(raw.get("guidance", "")),
        ))

    seen: set[str] = set()
    for tag in out.tags:
        if tag.id in seen:
            problems.append(f"tags[{tag.id}]: declared more than once")
        seen.add(tag.id)

    for i, raw in enumerate(data.get("budgets") or []):
        where = f"budgets[{i}]"
        if not isinstance(raw, dict) or not raw.get("id"):
            problems.append(f"{where}: needs an id")
            continue
        enforcement = str(raw.get("enforcement", "scored"))
        if enforcement not in ("hard", "scored"):
            problems.append(f"budgets[{raw['id']}]: enforcement {enforcement!r}; valid: hard, scored")
            enforcement = "scored"
        on_exceed = str(raw.get("on_exceed", "warn"))
        if on_exceed not in ("warn", "offload", "halt"):
            problems.append(f"budgets[{raw['id']}]: on_exceed {on_exceed!r}; valid: warn, offload, halt")
            on_exceed = "warn"
        out.budgets.append(Budget(
            id=str(raw["id"]).strip("[] "),
            title=str(raw.get("title", "")),
            enforcement=enforcement,  # type: ignore[arg-type]
            applies_to=tuple(str(c) for c in (raw.get("applies_to") or ())),
            limits=raw.get("limits") or {},
            routing=raw.get("routing") or {},
            on_exceed=on_exceed,  # type: ignore[arg-type]
            active=bool(raw.get("active", True)),
        ))

    return out, problems


def load_tags(project_root: Path, *, strict: bool = False) -> TagFile:
    """The project's tags, or an empty file when it has none.

    `strict` raises on any problem; otherwise a malformed entry is dropped and the rest is
    returned — `doctor` reports, and a broken tag should not make the CLI unusable.

    T024 MIGRATES THE READ AND NOT THE TYPING, WHICH IS THE WHOLE FINDING.

    The registry's `coerce()` is fail-fast: the first bad field raises and the
    rest of the file is never seen. `validate()` below is error-*collecting* —
    "everything it could read plus every problem it found" — because this file
    is allowed to be partly wrong. Those are different contracts, not different
    amounts of rigour, and putting `tags.yaml` behind a schema would quietly
    replace the second with the first: one mistyped budget and every tag in the
    project disappears instead of one.

    So the file is read through the registry (which is what the Phase 2 gate
    asks for, and what gets a parse failure reported with its path) and stays
    `schema=None` in the registry with this as the reason. Typing it needs a
    collecting mode on the resolver, which is a design decision rather than a
    migration — and Phase 4 (T041) already owns a `tags.yaml` question
    (`applies_to`: enforce or delete), so that is where both belong.
    """
    path = Path(project_root) / TAGS_REL
    if not path.exists():
        return TagFile()
    try:
        data = config_load(TAGS_REL, project_root).data
    except ConfigError as exc:
        if strict:
            raise TagValidationError([str(exc)]) from exc
        return TagFile()
    tagfile, problems = validate(data)
    if problems and strict:
        raise TagValidationError(problems)
    return tagfile
