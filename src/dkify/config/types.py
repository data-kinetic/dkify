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
louder than silence.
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
    """

    where: Where
    old: str
    new: str
    message: str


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


class FieldType:
    """Coerce a raw YAML/JSON value into the value the owner module wants."""

    name = "value"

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


class Bool(FieldType):
    name = "bool"

    def coerce(self, value, where, ctx):
        if not isinstance(value, bool):
            raise FieldError(where, f"expected true or false, got {value!r}")
        return value


class Enum(FieldType):
    name = "enum"

    def __init__(self, members: _Sequence[str]):
        self.members = tuple(members)

    def coerce(self, value, where, ctx):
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
            raise FieldError(
                where,
                f"{value!r} is not an alias in .dk/models.yaml",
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
    """

    name = "mapping"

    def __init__(
        self,
        fields: dict[str, Field],
        *,
        additional: bool = False,
        values: FieldType | None = None,
    ):
        self.fields = dict(fields)
        self.additional = additional or values is not None
        self.values = values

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

        unknown = [k for k in value if k not in self.fields]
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


#: The declared vocabulary of FR-002, by the name the registry and `dkify config
#: explain` use. Kept as data so a test can assert the spec's list is complete
#: rather than trusting that somebody remembered to add one.
TYPES: dict[str, Callable[..., FieldType]] = {
    "str": Str,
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
