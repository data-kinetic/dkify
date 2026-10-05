"""What a config value *is* — the field types the registry declares against.

THE PROBLEM THIS SOLVES. `.dk` holds sixteen configuration files and, before
this module, nothing declared the type of a single value in any of them. So
nothing could check one. On 2026-09-19 a command rename left a project's
`.dk/pipelines/auto.yaml` saying `dk.specify`; `load_pipeline` stored that
string verbatim, every downstream comparison against `"dk-specify"` was False,
and the brief the user wrote was replaced with an empty string. The pipeline ran
to completion. `dkify check` printed `120/120` and `dkify doctor` printed
`0 to fix`. A value that means something must be *declared* to mean it, or the
first typo is silent (D101, D102).

HAND-ROLLED, AND THAT IS THE POINT (FR-008, D105). There is no `jsonschema`
here and there will not be one: `jsonschema` is a dev dependency used by
`tests/test_schemas.py`, and `packs/validate.py` already declined to promote it
to a runtime dependency. The types below are small because the vocabulary is
small — seven leaf types and two containers cover all sixteen files.

WHAT A TYPE OWES ITS CALLER. Three things, and the third is the one that was
missing:

  1. a coerced value, or
  2. a `FieldError` that names the file, the key, the line and — where the type
     knows the vocabulary — the closest thing that *would* have worked, and
  3. a way to accept a value that is merely *old* rather than wrong, recording
     a deprecation instead of failing. `command-id` is the reason: refusing
     every pre-2.5.1 `auto.yaml` outright would turn a silent break into a
     loud one without giving anybody an upgrade path (FR-006).

`additionalProperties: false` is the default on every `Mapping` (D104,
FR-003), matching the posture `.dk/manifest.json` already takes. A typo must be
louder than silence. The third obligation applies to keys as well: a key dkify
itself once wrote and has stopped reading is declared `Retired`, not left unknown.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence as _Sequence


class ConfigError(ValueError):
    """Anything wrong with a declared config file."""


@dataclass(frozen=True)
class Where:
    """Enough to find the offending value by hand, which is the whole job.

    `key` is the dotted path *including* list indices — `phases[0].command` —
    because "your pipeline is wrong" and "line 10 of this file is wrong" are
    different amounts of help.
    """

    rel: str
    key: str
    path: Path | None = None
    line: int | None = None

    def __str__(self) -> str:
        where = str(self.path) if self.path else self.rel
        return f"{where}:{self.line}" if self.line else where

    def with_key(self, key: str) -> Where:
        return Where(self.rel, key, self.path, self.line)

    def at_line(self, line: int | None) -> Where:
        return Where(self.rel, self.key, self.path, line)


class FieldError(ConfigError):
    """One value that does not satisfy its declared type."""

    def __init__(self, where: Where, message: str, *, suggestion: str | None = None):
        self.where = where
        self.message = message
        self.suggestion = suggestion
        text = f"{where}: {where.key}: {message}"
        if suggestion:
            text += f" (did you mean {suggestion!r}?)"
        super().__init__(text)


@dataclass(frozen=True)
class Deprecation:
    """A value that was accepted, normalized, and should be rewritten.

    Carried rather than raised: `dkify upgrade` turns these into the migration
    the 2.5.1 rename omitted (Phase 6, T070), and `doctor` reports them.

    `new` is None for a RETIRED KEY (`Retired`): there is nothing to write
    instead, and the fix is to delete it.
    """

    where: Where
    old: str
    new: str | None
    message: str


@dataclass(frozen=True)
class Retired:
    """A key dkify itself once wrote and nothing reads any more: old, not wrong.

    D104 makes an undeclared key an error, and that is right for a typo. It is wrong
    for a line dkify scaffolded into a project and later dropped from its templates:
    refusing it turns dkify's own output into an error the project cannot run past.
    `reviewer.prompt_template` is the case that needed this (DKOSPLAT-92). Every
    `dkify implement` on a project enrolled before 4556d5c1 refused over a key that
    no version of dkify ever read.

    The version chain (`versioning.gate`) cannot carry it. These files have never
    had a version key, and an absent one reads as current on purpose, so a declared
    `Migration` would never run for any of them. A retired key is the key-level
    counterpart of the `command-id` rule: accept the old shape, record a
    `Deprecation`, let `doctor` report it and `dkify upgrade` delete it
    (`config/migrate.py:remove_retired_keys`).

    `comment` holds comment lines dkify wrote directly above the key. Upgrade deletes
    them with the key, but only when they match these lines exactly.
    """

    change: str
    why: str
    comment: tuple[str, ...] = ()

    def message(self, where: Where) -> str:
        return (f"{where}: {where.key} is ignored. dkify removed it from the scaffold in "
                f"{self.change}; {self.why}. It is safe to delete, and `dkify upgrade` "
                "removes it.")


def _closest(value: str, known: _Sequence[str]) -> str | None:
    matches = difflib.get_close_matches(value, list(known), n=1, cutoff=0.6)
    return matches[0] if matches else None


@dataclass
class Context:
    """The vocabularies a type resolves against, and where deprecations pile up.

    Every vocabulary is overridable so a test can state the catalog it means
    instead of depending on whatever the machine has installed. Left as `None`
    they are resolved lazily — and cached per context, because a `Context` is
    built per load and a catalog read is 21 files.

    NOT FROZEN, deliberately: `deprecations` accumulates across a whole file's
    worth of fields, and threading a second return value through every
    `coerce()` to avoid one mutable list would make the common case worse to
    read for no benefit the caller can use.
    """

    project_root: Path | None = None
    commands: tuple[str, ...] | None = None
    agents: tuple[str, ...] | None = None
    model_aliases: tuple[str, ...] | None = None
    deprecations: list[Deprecation] = field(default_factory=list)
    _registry: Any = field(default=None, repr=False, compare=False)

    def known_commands(self) -> tuple[str, ...]:
        """Every command this dkify ships, NOT the project's installed subset.

        The distinction is load-bearing. A project on the `dev` profile installs
        a subset, but `.dk/pipelines/auto.yaml` legitimately names `dk-graph`
        and `dk-analyze` whether or not that profile carries them — the pipeline
        declares what it runs, the profile declares what is rendered into the
        agent's command surface. Resolving against the profile would reject
        correct pipelines. "Is this a real dk command?" is the question this
        type exists to answer; "is it in your profile?" is a different check and
        belongs to `doctor` (T032).
        """
        if self.commands is None:
            self.commands = _installed_commands()
        return self.commands

    def app_owner(self, value: str) -> str | None:
        """`app:<name>` when the project's command registry owns `value` as an app
        command (spec 015 FR-031), else None. Without a project there are no apps."""
        if self.project_root is None:
            return None
        if self._registry is None:
            from dkify.command_registry import reader_registry

            self._registry = reader_registry(self.project_root)
        owner = self._registry.resolve(value).owner
        return str(owner) if owner is not None and owner.kind == "app" else None

    def known_agents(self) -> tuple[str, ...]:
        if self.agents is None:
            from dkify.agents import INTEGRATIONS

            self.agents = tuple(sorted(INTEGRATIONS))
        return self.agents

    def known_model_aliases(self) -> tuple[str, ...]:
        if self.model_aliases is None:
            from dkify.agents.models import load_models

            self.model_aliases = tuple(sorted(load_models(self.project_root)))
        return self.model_aliases

    def deprecate(self, where: Where, old: str, new: str, message: str) -> None:
        self.deprecations.append(Deprecation(where, old, new, message))


def _installed_commands() -> tuple[str, ...]:
    """The shipped catalog, or `()` when it cannot be found.

    An empty tuple means "this checkout cannot tell you", and every type that
    resolves against a vocabulary treats an empty one as *skip the membership
    check* rather than *reject everything*. A wheel installed without its
    templates is a broken install, and a config validator that turns that into
    "your pipeline names six unknown commands" reports the wrong problem in six
    places.
    """
    try:
        from dkify.commands import load_catalog
        from dkify.scaffold.init import _find_templates_dir

        return tuple(sorted(spec.name for spec in load_catalog(_find_templates_dir())))
    except Exception:
        return ()


# ---------- leaf types ----------


#: What `validate()` returns in place of a value it could not build at all, as
#: distinct from a value that is legitimately `None`. A sentinel rather than `None`
#: because a declared field may hold `None` on purpose — `mesh.remote: null` is the
#: standing example — and a collector that confused the two would silently drop it.
UNUSABLE = object()


class FieldType:
    """Coerce a raw YAML/JSON value into the value the owner module wants."""

    name = "value"

    def validate(self, value: Any, where: Where, ctx: Context) -> tuple[Any, list[FieldError]]:
        """Collecting counterpart to `coerce`: every problem, not just the first.

        WHY BOTH EXIST. `coerce` is fail-fast and right for a file that must be
        correct before anything runs — `auto.yaml` with one bad command should stop,
        not proceed with five of six phases. `validate` is right for a file whose
        loader ALREADY degrades: `tags.yaml` drops a malformed tag and honours the
        rest because "a broken tag should not make the CLI unusable", and
        `models.yaml` must not discard a project's whole alias map over one typo.

        Those are different contracts, not different amounts of rigour, and Phase 2
        recorded that it could not type the lenient files without this. A scalar has
        nothing to collect — the first problem is the only problem — so the default
        is `coerce` with the exception caught. Containers override it.
        """
        try:
            return self.coerce(value, where, ctx), []
        except FieldError as exc:
            return UNUSABLE, [exc]

    def coerce(self, value: Any, where: Where, ctx: Context) -> Any:
        raise NotImplementedError

    def __repr__(self) -> str:  # pragma: no cover - debugging affordance
        return f"<{self.name}>"


class Str(FieldType):
    name = "str"

    def coerce(self, value, where, ctx):
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise FieldError(where, f"expected a string, got {type(value).__name__}")
        return str(value)


class ShellCommands(FieldType):
    """One shell command, or a list of them, run in order. Always read back as a list.

    `execution.worktree_setup` (#424) is the first instance: `pnpm install && pnpm -r
    build` on one line, or the same as two entries."""

    name = "shell-commands"

    def coerce(self, value, where, ctx):
        items = [value] if isinstance(value, str) else value
        if not isinstance(items, list) or not all(isinstance(c, str) for c in items):
            raise FieldError(where, "expected a shell command or a list of them, got "
                                    f"{type(value).__name__}")
        if not any(c.strip() for c in items):
            raise FieldError(where, "names no command; remove the key to run no setup")
        return [c for c in items if c.strip()]


class Int(FieldType):
    """An integer, optionally bounded.

    The bounds are part of the declaration rather than a check the owner module
    runs afterwards, because a bound that lives in the reader is a bound
    `dkify config validate` and `doctor` cannot see — which is the split this
    feature exists to close. `reviewer.timeout_s` is the worked example: its
    1..1800 range was enforced in `pipeline/reviewer.py` and nowhere else.
    """

    name = "int"

    def __init__(self, minimum: int | None = None, maximum: int | None = None):
        self.minimum = minimum
        self.maximum = maximum

    def coerce(self, value, where, ctx):
        # `bool` is an `int` in Python and almost never what a config meant.
        if isinstance(value, bool) or not isinstance(value, int):
            raise FieldError(where, f"expected an integer, got {type(value).__name__}")
        if self.minimum is not None and value < self.minimum:
            raise FieldError(where, f"must be at least {self.minimum}, got {value}")
        if self.maximum is not None and value > self.maximum:
            raise FieldError(where, f"must be at most {self.maximum}, got {value}")
        return value


class Number(FieldType):
    """An int or a float, optionally required to be strictly positive.

    `distributor.yaml`'s `policy.budget_usd_per_run` is the first instance: a dollar
    amount written `15.00` or `20`, where `0` would stop every run before it starts.
    """

    name = "number"

    def __init__(self, positive: bool = False):
        self.positive = positive

    def coerce(self, value, where, ctx):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FieldError(where, f"expected a number, got {type(value).__name__}")
        if self.positive and not value > 0:
            raise FieldError(where, f"must be greater than 0, got {value}")
        return value


class Bool(FieldType):
    name = "bool"

    def coerce(self, value, where, ctx):
        if not isinstance(value, bool):
            raise FieldError(where, f"expected true or false, got {value!r}")
        return value


class Enum(FieldType):
    name = "enum"

    def __init__(self, members: _Sequence[str], *, false_means: str | None = None,
                 true_means: str | None = None):
        self.members = tuple(members)
        #: The member a YAML boolean False stands for. PyYAML (YAML 1.1) reads a hand-typed
        #: bare `off`/`no`/`false` as False, so for an enum whose "no" is spelled `off` that
        #: value can only mean one member. Opt-in per field.
        self.false_means = false_means
        #: The same for True (a bare `on`/`yes`), and only for an enum that is exactly an
        #: on/off switch — a multi-mode enum has no single member True could mean, so it
        #: never opts in and True stays an error there.
        self.true_means = true_means

    def coerce(self, value, where, ctx):
        if value is False and self.false_means is not None:
            return self.false_means
        if value is True and self.true_means is not None:
            return self.true_means
        text = value if isinstance(value, str) else None
        if text not in self.members:
            raise FieldError(
                where,
                f"{value!r} is not one of {', '.join(self.members)}",
                suggestion=_closest(str(value), self.members),
            )
        return text


_DURATION = re.compile(r"^\s*(?P<n>\d+)\s*(?P<unit>[smhd]?)\s*$")
_UNIT_SECONDS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}


class Duration(FieldType):
    """Seconds. Accepts a bare integer or `30s` / `5m` / `2h` / `1d`."""

    name = "duration"

    def coerce(self, value, where, ctx):
        if isinstance(value, bool):
            raise FieldError(where, f"expected a duration, got {value!r}")
        if isinstance(value, int):
            if value < 0:
                raise FieldError(where, f"a duration cannot be negative: {value}")
            return value
        if isinstance(value, str):
            m = _DURATION.match(value)
            if m:
                return int(m.group("n")) * _UNIT_SECONDS[m.group("unit")]
        raise FieldError(
            where,
            f"expected a duration such as 30, '30s', '5m', '2h' or '1d', got {value!r}",
        )


class PathField(FieldType):
    """A path, interpreted relative to the project root.

    Returned as the declared *string*, not a resolved `Path`: these values are
    written back to `.dk/config.yaml` by `upgrade`, and a loader that silently
    absolutised them would rewrite every project-relative path into a
    machine-specific one the first time anything touched the file.
    """

    name = "path"

    def __init__(self, must_exist: bool = False):
        self.must_exist = must_exist

    def coerce(self, value, where, ctx):
        if not isinstance(value, str) or not value.strip():
            raise FieldError(where, f"expected a path, got {value!r}")
        if self.must_exist:
            root = ctx.project_root or Path.cwd()
            candidate = Path(value)
            target = candidate if candidate.is_absolute() else root / candidate
            if not target.exists():
                raise FieldError(where, f"{value!r} does not exist (looked in {target})")
        return value


class CommandId(FieldType):
    """The type this feature exists for (D102, FR-002, FR-006).

        value -> normalize_command(value)
              -> if the input was dotted: record a deprecation (file, line, old, new)
              -> if the result is not in the catalog: error with the closest match

    Both halves matter and they are not the same half. A *dotted* value is
    correct-but-old: it names a real command in the spelling 2.4 used, so it is
    normalized and reported, because refusing it would strand every project
    scaffolded before the rename. An *unresolvable* value names nothing at all,
    and accepting it is how a phase gets dispatched to an agent that has no such
    command — which is what happened, silently, on 2026-09-19.
    """

    name = "command-id"

    def coerce(self, value, where, ctx):
        from dkify.command_names import normalize_command

        if not isinstance(value, str) or not value.strip():
            raise FieldError(where, f"expected a dk command id, got {value!r}")
        raw = value.strip()
        # A registered app command ID is accepted verbatim, before `normalize_command`
        # could turn `dataset-onboard` into `dk-dataset-onboard` (spec 015 FR-009). A
        # `dk` spelling never needs the registry, so it never pays for building one.
        if not raw.lstrip("/").startswith(("dk-", "dk.")) and ctx.app_owner(raw):
            return raw.lstrip("/")
        try:
            canonical = normalize_command(raw)
        except ValueError as exc:
            known = ctx.known_commands()
            raise FieldError(where, str(exc), suggestion=_closest(raw, known)) from exc

        if raw.lstrip("/").startswith("dk."):
            ctx.deprecate(
                where,
                raw,
                canonical,
                f"{where}: {where.key}: {raw!r} is the pre-2.5.1 spelling; "
                f"write {canonical!r}",
            )

        known = ctx.known_commands()
        if known and canonical not in known:
            raise FieldError(
                where,
                f"{canonical!r} is not a dk command",
                suggestion=_closest(canonical, known),
            )
        return canonical


class AgentId(FieldType):
    name = "agent-id"

    def coerce(self, value, where, ctx):
        if not isinstance(value, str):
            raise FieldError(where, f"expected an agent id, got {value!r}")
        known = ctx.known_agents()
        if known and value not in known:
            raise FieldError(
                where,
                f"{value!r} is not an agent dkify integrates; known: {', '.join(known)}",
                suggestion=_closest(value, known),
            )
        return value


class ModelAlias(FieldType):
    name = "model-alias"

    def coerce(self, value, where, ctx):
        if not isinstance(value, str):
            raise FieldError(where, f"expected a model alias, got {value!r}")
        known = ctx.known_model_aliases()
        if known and value not in known:
            # A pre-3.0 alias (`impl-mid`) whose lane (`mid`) the models file maps is a
            # rename, not an error (#414): reported, and read as the lane.
            from dkify.agents.models import canonical, lane_key

            lane = canonical(value)
            if lane != value and lane_key({k: None for k in known}, lane) is not None:
                ctx.deprecate(where, value, lane,
                              f"model alias {value!r} is the {lane!r} lane since 3.0; "
                              "`dkify upgrade` renames it")
                return lane
            raise FieldError(
                where,
                f"{value!r} is not a lane or alias in .dk/models.yaml",
                suggestion=_closest(value, known),
            )
        return value


class Opaque(FieldType):
    """Explicitly untyped: the value is passed through unexamined.

    Reserved for a value whose shape is genuinely free-form — a provider block
    keyed by agent name, a user-authored command string. It is a *declaration*
    that no check applies, so that "untyped" never means "nobody got round to
    it": the registry's untyped debt is the `schema=None` entries, and a test
    pins that list (T011).
    """

    name = "any"

    def coerce(self, value, where, ctx):
        return value


# ---------- containers ----------

_MISSING = object()


@dataclass(frozen=True)
class Field:
    """One key in a mapping: its type, whether it must be present, its default."""

    type: FieldType
    required: bool = False
    default: Any = _MISSING
    doc: str = ""

    @property
    def has_default(self) -> bool:
        return self.default is not _MISSING


class Mapping(FieldType):
    """A dict with declared keys. Unknown keys are an error (D104, FR-003).

    `additional=True` exists for exactly one shape — a mapping whose *keys* are
    the data, such as `models:` keyed by alias — and every use of it is
    justified at the declaration site.

    `retired` names keys dkify once wrote here and no longer reads (`Retired`).
    Such a key is dropped from the result and recorded as a deprecation instead of
    failing. Only the names listed are forgiven: anything else undeclared still
    raises, including a near-miss of a retired name.
    """

    name = "mapping"

    def __init__(
        self,
        fields: dict[str, Field],
        *,
        additional: bool = False,
        values: FieldType | None = None,
        identity: str | None = None,
        retired: dict[str, Retired] | None = None,
    ):
        self.fields = dict(fields)
        self.additional = additional or values is not None
        self.values = values
        self.retired = dict(retired or {})
        both = sorted(set(self.fields) & set(self.retired))
        if both:
            raise ValueError(f"{', '.join(both)}: both declared and retired")
        #: The field that IDENTIFIES this mapping among its siblings, for collecting
        #: mode. It does two things a plain `required` cannot. An entry whose identity
        #: is missing or unreadable is dropped rather than repaired, because everything
        #: downstream keys on it and a tag with no id is not a damaged tag, it is not a
        #: tag. And a `Sequence` labels each element by its identity VALUE, so a problem
        #: reads `tags[NOLOG]` instead of `tags[3]` — the difference between a message
        #: you can act on and one you have to go counting list entries to use.
        self.identity = identity

    def coerce(self, value, where, ctx):
        if value is None:
            value = {}
        if not isinstance(value, dict):
            raise FieldError(where, f"expected a mapping, got {type(value).__name__}")

        out: dict[str, Any] = {}
        for name, spec in self.fields.items():
            key = f"{where.key}.{name}" if where.key else name
            at = where.with_key(key)
            if name in value:
                if value[name] is None and not spec.required:
                    # AN EXPLICIT NULL MEANS "NOT SET", and takes the declared
                    # default. `.dk/config.yaml` writes nulls deliberately —
                    # `mesh.remote: null` means "whatever this dkify ships", and
                    # `scaffold/init.py` says so in as many words: pinning the
                    # string there would freeze every new project to today's URL.
                    # Without this a freshly-initialised project fails its own
                    # audit, which is how DK006 found this gap on its first run.
                    out[name] = spec.default if spec.has_default else None
                else:
                    out[name] = spec.type.coerce(value[name], at, ctx)
            elif spec.required:
                raise FieldError(at, "is required and absent")
            elif spec.has_default:
                out[name] = spec.default

        self._retire(value, where, ctx)
        unknown = [k for k in value if k not in self.fields and k not in self.retired]
        if unknown and not self.additional:
            known = tuple(self.fields)
            first = str(unknown[0])
            raise FieldError(
                where.with_key(f"{where.key}.{first}" if where.key else first),
                "is not a declared key" + (f"; declared: {', '.join(known)}" if known else ""),
                suggestion=_closest(first, known),
            )
        for name in unknown:
            key = f"{where.key}.{name}" if where.key else str(name)
            at = where.with_key(key)
            out[name] = self.values.coerce(value[name], at, ctx) if self.values else value[name]
        return out


    def validate(self, value, where, ctx):
        """Collect, repair what is repairable, and drop only what has no identity.

        THE THREE OUTCOMES, which are the whole design and are taken from what
        `tags/model.py` already did by hand:

          * a bad OPTIONAL field falls back to its declared default and reports.
            A tag whose `severity` says `warnn` is still a tag; refusing it would
            lose a working check over a typo in its label.
          * a missing or bad IDENTITY field makes the whole mapping unusable, so it
            is dropped and reported. Nothing downstream can key on it.
          * an unknown key reports and is otherwise ignored. In fail-fast mode D104
            makes this an error; here the file is already being read leniently, and
            discarding a whole entry over a key we do not recognise would be the
            `models.yaml` failure — a typo taking the good rows with it.
        """
        problems: list[FieldError] = []
        if value is None:
            value = {}
        if not isinstance(value, dict):
            return UNUSABLE, [FieldError(where, f"expected a mapping, got {type(value).__name__}")]

        out: dict[str, Any] = {}
        for name, spec in self.fields.items():
            key = f"{where.key}.{name}" if where.key else name
            at = where.with_key(key)
            if name in value:
                if value[name] is None and not spec.required:
                    out[name] = spec.default if spec.has_default else None
                    continue
                got, errs = spec.type.validate(value[name], at, ctx)
                problems += errs
                # KEYED ON UNUSABLE, NOT ON `errs`. A scalar that fails produces
                # nothing and takes its default. A CONTAINER that reports problems
                # has still built everything it could — `models:` with one bad row
                # returns the good ones — and substituting the default there would
                # throw away the whole point of collecting: one typo would cost the
                # project its entire alias map, which is the exact failure this mode
                # exists to prevent. Caught by a test, having written it the other way.
                if got is not UNUSABLE:
                    out[name] = got
                elif name == self.identity:
                    return UNUSABLE, problems
                elif spec.has_default:
                    out[name] = spec.default
            elif spec.required:
                problems.append(FieldError(at, "is required and absent"))
                if name == self.identity:
                    return UNUSABLE, problems
                if spec.has_default:
                    out[name] = spec.default
            elif spec.has_default:
                out[name] = spec.default

        self._retire(value, where, ctx)
        for name in [k for k in value if k not in self.fields and k not in self.retired]:
            key = f"{where.key}.{name}" if where.key else str(name)
            at = where.with_key(key)
            if not self.additional:
                known = tuple(self.fields)
                problems.append(FieldError(
                    at,
                    "is not a declared key" + (f"; declared: {', '.join(known)}" if known else ""),
                    suggestion=_closest(str(name), known),
                ))
                continue
            got, errs = (self.values.validate(value[name], at, ctx) if self.values
                         else (value[name], []))
            problems += errs
            if not errs:
                out[name] = got
        return out, problems

    def _retire(self, value: dict, where: Where, ctx: Context) -> None:
        """Record each retired key `value` carries. Its value is never examined: nothing
        reads it, so no value of it can be wrong."""
        for name, retired in self.retired.items():
            if name in value:
                at = where.with_key(f"{where.key}.{name}" if where.key else name)
                ctx.deprecate(at, at.key, None, retired.message(at))

    def identify(self, value: Any) -> str | None:
        """This mapping's identity VALUE, for labelling a problem path. Best effort."""
        if self.identity and isinstance(value, dict):
            found = value.get(self.identity)
            if isinstance(found, str) and found.strip():
                return found.strip().strip("[] ")
        return None


class Sequence(FieldType):
    name = "sequence"

    def __init__(self, item: FieldType, *, min_length: int = 0):
        self.item = item
        self.min_length = min_length

    def coerce(self, value, where, ctx):
        if value is None:
            value = []
        if not isinstance(value, list):
            raise FieldError(where, f"expected a list, got {type(value).__name__}")
        if len(value) < self.min_length:
            raise FieldError(
                where, f"needs at least {self.min_length} entr{'y' if self.min_length == 1 else 'ies'}"
            )
        return [
            self.item.coerce(entry, where.with_key(f"{where.key}[{i}]"), ctx)
            for i, entry in enumerate(value)
        ]

    def validate(self, value, where, ctx):
        """Every element that reads, plus every problem — a bad row drops alone.

        This is the behaviour `load_tags(strict=False)` promises in as many words
        ("a broken tag should not make the CLI unusable") and the one `coerce` cannot
        offer: there, the first bad row raises and the rest of the file is never seen.
        """
        problems: list[FieldError] = []
        if value is None:
            value = []
        if not isinstance(value, list):
            return UNUSABLE, [FieldError(where, f"expected a list, got {type(value).__name__}")]

        out: list[Any] = []
        for i, entry in enumerate(value):
            # Labelled by identity where the item type has one, so a problem reads
            # `tags[NOLOG]` rather than `tags[3]`. Falls back to the index, which is
            # all there is to say about a row too broken to name itself.
            label = self.item.identify(entry) if isinstance(self.item, Mapping) else None
            at = where.with_key(f"{where.key}[{label if label else i}]")
            got, errs = self.item.validate(entry, at, ctx)
            problems += errs
            if got is UNUSABLE:
                continue
            out.append(got)

        if len(out) < self.min_length:
            problems.append(FieldError(
                where,
                f"needs at least {self.min_length} entr{'y' if self.min_length == 1 else 'ies'}",
            ))
        return out, problems


#: The declared vocabulary of FR-002, by the name the registry and `dkify config
#: explain` use. Kept as data so a test can assert the spec's list is complete
#: rather than trusting that somebody remembered to add one.
TYPES: dict[str, Callable[..., FieldType]] = {
    "str": Str,
    "shell-commands": ShellCommands,
    "int": Int,
    "bool": Bool,
    "enum": Enum,
    "duration": Duration,
    "path": PathField,
    "command-id": CommandId,
    "agent-id": AgentId,
    "model-alias": ModelAlias,
    "any": Opaque,
}
