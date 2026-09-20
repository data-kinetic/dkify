"""`dk.secrets.v1` — which credentials a project uses, where they live, and who reads them.

THE DEFECT THIS EXISTS FOR

Deploying one service took a dozen hand-piped credential moves: a generated secret typed
into a browser form, a downloaded CSV split with `awk`, `pbpaste` into `doppler secrets
set`, `doppler secrets download | ssh 'cat >'`. Every one was correct and not one was
repeatable, reviewable or checkable. Meanwhile the only declaration a credential had
anywhere was its bare name in a pack manifest's `requires.env` list, which `check` tests
with `bool(os.environ.get(v) or env_local.get(v))` — presence, nothing else. A revoked key
passes that. So does `changeme`.

The concrete symptom, measured in `dk-mcp` on 2026-09-09: **21 of the 35 credentials bound
in `.env.local` were declared nowhere in the repository** — every `PLANE_*`, every
`CLERK_*`, `COOLIFY_*`, `QBO_*` and `GH_TOKEN`. Nothing was wrong with any of them. Nothing
could have told you if something had been.

WHAT THIS ADDS, AND WHAT IT DELIBERATELY DOES NOT

Three facts per credential that `requires.env` cannot hold: whether it is a secret (which
decides whether a value may ever be rendered), which packs consume it, and **where the
bound value actually came from**. That last one is the reason this module exists rather
than a longer list: `scaffold/env.py::env_set` answers "is it set" with a bool and throws
away which of two sources won, so nothing can distinguish a value exported for one command
from a value living in `.env.local` from a value nobody has yet fetched from the store.

It does not hold values, does not cache them, and is not a secret manager. The store stays
the store. This is the manifest that says which store, which project inside it, and what is
supposed to be there — so that "the credential is missing" and "the credential is missing
*from the place it is supposed to be*" stop being the same sentence.

WHY THE VALIDATOR IS HAND-ROLLED

Same trade `packs/validate.py` states and for the same reason: `additionalProperties: false`
with a did-you-mean hint is the entire value of validating a file this small, and a
generic "Additional properties are not allowed ('secrets' was unexpected)" is exactly the
message that tells you what is wrong and not what to write instead. A `jsonschema` runtime
dependency for one pass is not worth it here either.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


from dkify.config import ConfigError, load as config_load
from dkify.scaffold.env import read_env_local

SCHEMA = "dk.secrets.v1"
SECRETS_REL = ".dk/secrets.yaml"



#: `data-kinetic`. `~/Code/doppler-clean-up/DK_MASTER_RECOMMENDATIONS.md` designates it the
#: legacy workspace, to be frozen and renamed `zzz-archived-*`; `DK-Master`
#: (`f7d2d9a43d9511c24623`) is the consolidation target. A binding here is not an error —
#: several are live in production — but it is a debt, and `check` says so rather than
#: leaving it to be remembered.
LEGACY_WORKSPACE = "e1f9a4d5d5e4011fa6b3"

_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

#: Where a credential is supposed to be bound. `local` is a developer machine's
#: `.env.local`; `deploy` is the env file a deployment reads. Most rows are both. The
#: distinction is not bookkeeping: `DATABASE_URL` for the deployed worker names a compose
#: service (`postgresql://…@gladys-db:5432/…`) that does not resolve anywhere else, so
#: syncing it onto a laptop points the local surface at a host that is not there. A row
#: with `targets: [deploy]` is rendered for a deploy target and skipped for `.env.local`.
LOCAL = "local"
DEPLOY = "deploy"

# Provenance, in the order `_raw` consults the sources. `store` means the value is in the
# backing store but is not bound in this process — sync would place it.
PROCESS_ENV = "process-env"
ENV_LOCAL = "env-local"
STORE = "store"
MISSING = "missing"


class SecretsError(RuntimeError):
    """The manifest is absent, unreadable, or says something that cannot be true."""


@dataclass(frozen=True)
class Store:
    """Which backing store, and which drawer of it.

    `workspace` is not decoration. `DK_MASTER_RECOMMENDATIONS.md` finding F2 records that
    `dk-alchemy` exists as a project name in *both* Doppler workspaces, so an unqualified
    project name is ambiguous for precisely the project the consolidation is named after.
    A manifest that names only `project: gladys` cannot be acted on safely.
    """

    provider: str = "doppler"
    workspace: str = ""
    project: str = ""
    config: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.provider and self.project and self.config)

    @property
    def legacy(self) -> bool:
        return self.workspace == LEGACY_WORKSPACE


@dataclass(frozen=True)
class Binding:
    """One declared credential. Names and reasons only — never a value."""

    name: str
    secret: bool = True
    why: str = ""
    consumers: tuple[str, ...] = ()
    required: bool = True
    targets: tuple[str, ...] = (LOCAL, DEPLOY)

    def wanted_for(self, target: str) -> bool:
        return target in self.targets


@dataclass(frozen=True)
class Resolution:
    """Where a declared credential's value actually came from.

    The shape is `distributor.PricesStamp`'s: the answer and how we know it, together,
    because either alone is misleading. "Set" without a source cannot distinguish a shell
    export that dies with the terminal from a line in `.env.local`, and that difference is
    the whole content of "it works on my machine".
    """

    name: str
    source: str
    in_store: bool = False

    @property
    def bound(self) -> bool:
        return self.source in (PROCESS_ENV, ENV_LOCAL)


@dataclass(frozen=True)
class Manifest:
    path: Path
    store: Store
    bindings: tuple[Binding, ...] = ()
    #: Names bound in `.env.local` that no row declares. Not an error — this is how every
    #: project starts — but it is the drift the manifest exists to make visible.
    undeclared: tuple[str, ...] = field(default=())

    def by_name(self, name: str) -> Binding | None:
        return next((b for b in self.bindings if b.name == name), None)


def secrets_path(project_root: Path) -> Path:
    return project_root / SECRETS_REL


def exists(project_root: Path) -> bool:
    return secrets_path(project_root).is_file()


# -- reading -----------------------------------------------------------------------------


def load(project_root: Path) -> Manifest:
    """Parse and validate `.dk/secrets.yaml`. Raises `SecretsError` with a usable message.

    T026: the shape, the unknown-key rejection and the per-field types are
    `SECRETS_SCHEMA`'s now. The module docstring's "WHY THE VALIDATOR IS
    HAND-ROLLED" argument still holds and is now met centrally — `Mapping`
    rejects an unknown key *and names the nearest valid one*, which was the
    whole point of not taking `jsonschema`.

    Three rules stay here because they are not per-field facts:

      * `schema` must equal `SCHEMA` exactly. A version marker compared against
        one id is not an enum over a closed set — an older id has to read as
        "wrong version", with that message, not as "not one of".
      * a name must be UPPER_SNAKE. A regex constraint on one field in one file
        does not yet justify a `pattern` on the `str` type; when a second file
        needs one, that is when it earns its place (Constitution: no
        speculative layer).
      * `targets` may not be empty. The schema declares the members; only a
        hand-written message can say what to do about an empty list.
      * a name may not be declared twice. Two rows for one name means two
        answers to "is this a secret" and to "who reads it", which is a property
        of the list rather than of any row in it.

    WHAT CHANGED FOR A CALLER: nothing a correct file would notice. This loader
    already rejected unknown keys, already required `schema` and `secrets`, and
    already defaulted every optional field the same way. What it gains is the
    key path and line in the message, and `store.provider` being checked against
    its declared set by the same machinery as everything else.
    """
    path = secrets_path(project_root)
    if not path.is_file():
        raise SecretsError(
            f"no {SECRETS_REL} in {project_root}. `dkify secrets init` writes one from the "
            f"packs' declared env vars and whatever is already bound in .env.local."
        )
    try:
        data = config_load(SECRETS_REL, project_root).data
    except ConfigError as exc:
        raise SecretsError(str(exc)) from exc

    if data["schema"] != SCHEMA:
        raise SecretsError(
            f"{SECRETS_REL}: schema is {data['schema']!r}, expected {SCHEMA!r}"
        )

    store = _store(data["store"] or {})
    bindings = _bindings(data["secrets"])
    declared = {b.name for b in bindings}
    bound = read_env_local(project_root)
    undeclared = tuple(sorted(n for n, v in bound.items() if v and n not in declared))
    return Manifest(path=path, store=store, bindings=bindings, undeclared=undeclared)


def _store(raw: dict) -> Store:
    """Shape and provider are `SECRETS_SCHEMA`'s; this is the projection."""
    return Store(
        provider=raw.get("provider") or "doppler",
        workspace=raw.get("workspace") or "",
        project=raw.get("project") or "",
        config=raw.get("config") or "",
    )


def _bindings(raw: list) -> tuple[Binding, ...]:
    """Project schema-validated rows, enforcing the two list-level rules."""
    out: list[Binding] = []
    seen: set[str] = set()
    for i, row in enumerate(raw):
        where = f"{SECRETS_REL}: secrets[{i}]"
        name = row["name"]
        if not _NAME_RE.match(name):
            raise SecretsError(
                f"{where}: name {name!r} must be an UPPER_SNAKE environment variable name"
            )
        if name in seen:
            # Two rows for one name means two answers to "is this a secret" and to "who
            # reads it". Refusing is cheaper than picking one.
            raise SecretsError(f"{where}: {name} is declared twice")
        seen.add(name)
        if not row["targets"]:
            raise SecretsError(
                f"{where}: targets is empty — a credential bound nowhere is a row that "
                f"cannot be acted on. Delete it, or name where it belongs."
            )
        out.append(
            Binding(
                name=name,
                secret=row["secret"],
                why=row["why"],
                consumers=tuple(row["consumers"]),
                required=row["required"],
                targets=tuple(sorted(row["targets"])),
            )
        )
    return tuple(out)


def resolve(
    manifest: Manifest, project_root: Path, *, store_names: frozenset[str] | None = None
) -> tuple[Resolution, ...]:
    """Where each declared credential's value is coming from, if anywhere.

    Mirrors the precedence every reader in this codebase uses — process environment first,
    then `.env.local` — and, unlike `env_set`, says which one answered. `store_names` is
    the store's inventory when it was asked; `None` means it was not asked, which is a
    different fact from "the store is empty" and is reported as such.
    """
    env_local = read_env_local(project_root)
    out: list[Resolution] = []
    for binding in manifest.bindings:
        if os.environ.get(binding.name):
            source = PROCESS_ENV
        elif env_local.get(binding.name):
            source = ENV_LOCAL
        elif store_names is not None and binding.name in store_names:
            source = STORE
        else:
            source = MISSING
        out.append(
            Resolution(
                name=binding.name,
                source=source,
                in_store=bool(store_names and binding.name in store_names),
            )
        )
    return tuple(out)


# -- the store ---------------------------------------------------------------------------


class StoreUnavailable(SecretsError):
    """The store's CLI is absent, unauthenticated, or refused. Never a missing secret."""


def _doppler_args(store: Store) -> list[str]:
    args = ["--project", store.project, "--config", store.config]
    return args


def store_names(store: Store) -> frozenset[str]:
    """The names the store holds. **Names only** — this never asks for a value.

    `status` is the common case and it has no business fetching secrets to answer "is it
    there". The value path is `render`, which exists to be piped and nothing else.
    """
    if not store.configured:
        raise StoreUnavailable("no store configured in .dk/secrets.yaml")
    if shutil.which("doppler") is None:
        raise StoreUnavailable("the `doppler` CLI is not on PATH")
    proc = subprocess.run(  # noqa: S603 — fixed argv, no shell
        ["doppler", "secrets", *_doppler_args(store), "--only-names", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise StoreUnavailable(_store_error(proc.stderr))
    try:
        import json

        parsed = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise StoreUnavailable(f"doppler returned output that is not JSON: {exc}") from exc
    return frozenset(str(k) for k in parsed)


def render(store: Store, names: frozenset[str]) -> dict[str, str]:
    """Fetch the named values. The one function here that handles a secret value.

    Returns a mapping rather than writing anywhere, so the caller decides where it lands
    and nothing is written by a function whose name does not say so. Callers must not log,
    print or echo the result.
    """
    if not store.configured:
        raise StoreUnavailable("no store configured in .dk/secrets.yaml")
    if shutil.which("doppler") is None:
        raise StoreUnavailable("the `doppler` CLI is not on PATH")
    proc = subprocess.run(  # noqa: S603 — fixed argv, no shell
        [
            "doppler", "secrets", "download",
            *_doppler_args(store),
            "--no-file", "--format", "json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise StoreUnavailable(_store_error(proc.stderr))
    import json

    try:
        parsed = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise StoreUnavailable(f"doppler returned output that is not JSON: {exc}") from exc
    return {k: str(v) for k, v in parsed.items() if k in names and v not in (None, "")}


def _store_error(stderr: str) -> str:
    """The store's own message, trimmed, never a guess at what it meant."""
    line = next((ln.strip() for ln in (stderr or "").splitlines() if ln.strip()), "")
    return line or "the store refused, with no message"


# -- writing `.env.local` -----------------------------------------------------------------


def write_env_local(project_root: Path, values: dict[str, str]) -> tuple[int, int]:
    """Update the named lines in `.env.local`, leaving every other line alone.

    Returns `(added, updated)`. Three properties, each of which has a wrong obvious
    implementation:

    **It merges, it does not render.** A project's `.env.local` holds credentials for packs
    this manifest may not cover yet; rewriting the file from the store would delete them.

    **Values are quoted.** Coolify tokens are `id|token`, and an unquoted `|` makes
    `. ./.env.local` execute the second half of the secret as a command. That happened on
    2026-09-09 and put a fragment of a live token into a terminal. Every value written here
    is double-quoted with `"`, `\\` and `$` escaped, so sourcing the file is safe whatever
    the store holds.

    **It never widens the file's permissions**, and creates it 0600 if it is absent.
    """
    import stat

    path = project_root / ".env.local"
    existing = path.read_text().splitlines() if path.is_file() else []
    seen: set[str] = set()
    out: list[str] = []
    updated = 0

    for line in existing:
        stripped = line.strip()
        bare = stripped[len("export "):] if stripped.startswith("export ") else stripped
        if not bare or bare.startswith("#") or "=" not in bare:
            out.append(line)
            continue
        key = bare.split("=", 1)[0].strip()
        if key in values:
            if key not in seen:
                out.append(f"{key}={_quote(values[key])}")
                seen.add(key)
                updated += 1
            # A duplicate line for a managed name is dropped: two values for one key is
            # exactly the ambiguity this file is being brought under management to end.
            continue
        out.append(line)

    added = [k for k in values if k not in seen]
    if added:
        if out and out[-1].strip():
            out.append("")
        out.append("# --- managed by `dkify secrets sync` — values from the declared store")
        out.extend(f"{k}={_quote(values[k])}" for k in added)

    path.write_text("\n".join(out).rstrip("\n") + "\n")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return len(added), updated


def _quote(value: str) -> str:
    """Wrap in single quotes. No escaping, because no reader of this file unescapes.

    Every consumer strips **one matched pair of quotes and takes the rest verbatim**:
    `scaffold/env.py::read_env_local`, `gladys.config._strip_quoting`, and Docker Compose's
    `env_file`. A shell-escaped `\\$` therefore round-trips as the literal two characters
    `\\$` through all three — which is how a "safe" quoting scheme silently corrupts a
    credential. POSIX single quotes need no escaping at all: everything between them is
    literal, which is exactly what those parsers already do.

    A value containing a single quote cannot be represented unambiguously in a format whose
    readers strip one pair and unescape nothing, so it is refused rather than mangled. No
    token shape in use here contains one — base64, hex, JWT, `id|token` — and a loud
    refusal beats a value that is wrong by one character in production.
    """
    if "'" in value:
        raise SecretsError(
            "a value containing a single quote cannot be written to .env.local: its "
            "readers strip one quote pair and unescape nothing, so any encoding would "
            "round-trip wrong. Store this credential another way."
        )
    return f"'{value}'"


def as_env(values: dict[str, str]) -> str:
    """The values as a `KEY="value"` document, for piping to a deploy target.

    Quoted for the same reason `write_env_local` quotes: the file this produces is sourced
    or read by `env_file:`, and an unquoted shell metacharacter in a token is a live defect
    rather than a hypothetical one.
    """
    return "".join(f"{k}={_quote(v)}\n" for k, v in sorted(values.items()))
