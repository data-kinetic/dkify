"""Who owns a command ID: one read-only registry (spec 015 FR-009, FR-031, FR-032; D028).

A dashed command ID carries no ownership in its shape. `dataset-onboard` looks exactly
like a bare core alias (`normalize_command` would happily turn it into
`dk-dataset-onboard`), and harness `data` + verb `set-onboard` spells the same ID as
harness `data-set` + verb `onboard`. So ownership is looked up, never guessed: every owner
registers its namespace and its IDs here, and `register` refuses anything that would make
a lookup ambiguous.

Owner kinds are an open set. 3.1 registers `core`, `pack` and `app`; spec 016 adds
`plugin` (and 3.4 `harness`) with one more `register` call and no change to `resolve`.

Building a registry only reads files. [NOLOG]
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dkify.command_names import normalize_command

#: The named refusal that keeps app runs on this machine (spec 015 FR-029, amendment A002).
#: Sync, telemetry export, hosted dispatch and inbound execution all refuse by this name.
APP_COMMAND_LOCAL_ONLY = "app-command-local-only"
APP_COMMAND_LOCAL_ONLY_MESSAGE = "app commands run locally; the DK-OS handoff is deferred until after spec 016"
#: The fail-closed refusal: a run whose command no core or pack owner resolves, and which is
#: not a `dk` spelling, is never sent. A harness deleted, invalid or refused since the run
#: was recorded leaves its runs here rather than letting them reach a wire as `dk-<id>`.
UNOWNED_COMMAND_LOCAL_ONLY = "unowned-command-local-only"
UNOWNED_COMMAND_LOCAL_ONLY_MESSAGE = ("no core or pack owner resolves this command, so its runs stay local")
#: The key in `Run.result` where `runtime.invoke` stamps the owner it resolved the command
#: to (`app:dataset`, `core`). The stamp is authoritative for the wire: it holds even when
#: the registry can no longer resolve the command.
OWNER_STAMP = "command_owner"


@dataclass(frozen=True)
class LocalOnly:
    """A named refusal: why a command's runs never go on a wire."""

    name: str
    message: str

    def __str__(self) -> str:
        return f"{self.name}: {self.message}"


#: Owner kinds whose runs stay local, each with its named refusal. Every refusal site reads
#: this table through `local_only`, so spec 016's `plugin` kind
#: (`PLUGIN_COMMAND_LOCAL_ONLY`) is one entry here and no change at any call site.
LOCAL_ONLY: dict[str, "LocalOnly"] = {}


@dataclass(frozen=True)
class Owner:
    """One namespace's owner. `str(owner)` is the manifest spelling: `core`, `pack:cap`."""

    kind: str
    name: str

    def __str__(self) -> str:
        return "core" if self.kind == "core" else f"{self.kind}:{self.name}"


CORE = Owner("core", "dk")


@dataclass(frozen=True)
class Resolution:
    #: The resolved command ID, or the value verbatim when `owner` is None.
    id: str
    owner: Owner | None
    via: Literal["core", "exact", "alias", "unknown"]

    @property
    def known(self) -> bool:
        return self.owner is not None


@dataclass(frozen=True)
class Refusal:
    """An owner `build` could not register, and why (the message names both owners)."""

    owner: str
    message: str


class RegistryConflict(ValueError):
    """A registration would make a namespace or command ID ambiguous. Names both owners.

    `problems` holds one message per conflict, each naming both owners.
    """

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


class Registry:
    def __init__(self) -> None:
        self._namespaces: dict[str, Owner] = {}
        self._ids: dict[str, Owner] = {}
        self._aliases: dict[str, str] = {}
        self._core_verbs: frozenset[str] = frozenset()
        #: Packs and harnesses `core_and_packs`/`build` could not register. Building never
        #: raises over an installed owner, because ledger readers build a registry and must
        #: not fail: a refused owner stays unregistered and its IDs read back verbatim.
        #: Anything that writes renders refuses on its own check (`app_harness.collisions`).
        self.refusals: tuple[Refusal, ...] = ()

    def copy(self) -> "Registry":
        """An independent registry with the same registrations (for trial registration)."""
        other = type(self)()
        other._namespaces = dict(self._namespaces)
        other._ids = dict(self._ids)
        other._aliases = dict(self._aliases)
        other._core_verbs = self._core_verbs
        other.refusals = self.refusals
        return other

    # ---------- registration ----------

    @property
    def core_verbs(self) -> frozenset[str]:
        """Bare aliases of core commands: `plan` for `dk-plan`."""
        return self._core_verbs

    def owners(self) -> frozenset[Owner]:
        return frozenset(self._namespaces.values())

    def ids(self, owner: Owner) -> frozenset[str]:
        return frozenset(i for i, o in self._ids.items() if o == owner)

    def register(self, owner: Owner, ids: Iterable[str],
                 aliases: Mapping[str, str] | Iterable[tuple[str, str]] = ()) -> None:
        """Add one owner's IDs (and legacy aliases), or raise `RegistryConflict`.

        Nothing is recorded unless the whole registration is valid.
        """
        ids = frozenset(ids)
        aliases = dict(aliases.items() if isinstance(aliases, Mapping) else aliases)
        problems = self._conflicts(owner, ids, aliases)
        if problems:
            raise RegistryConflict(problems)
        self._namespaces[owner.name] = owner
        self._ids.update(dict.fromkeys(ids, owner))
        self._aliases.update(aliases)
        if owner == CORE:
            self._core_verbs = self._core_verbs | {i[3:] for i in ids}

    def _holder(self, value: str) -> Owner | None:
        """The owner that already claims `value` as a namespace, ID, alias or core verb."""
        if value in self._ids:
            return self._ids[value]
        if value in self._aliases:
            return self._ids[self._aliases[value]]
        if value in self.core_verbs:
            return CORE
        return self._namespaces.get(value)

    def _conflicts(self, owner: Owner, ids: frozenset[str], aliases: dict[str, str]) -> list[str]:
        problems: list[str] = []
        held = self._namespaces.get(owner.name)
        if held is not None and held != owner:
            problems.append(f"namespace {owner.name!r} of {owner} is already owned by {held}")
        if owner == CORE:
            prefix = "dk-"
            # A core verb is also a bare alias, so it may not be anybody's namespace or ID.
            for verb in sorted(i[3:] for i in ids if i.startswith(prefix)):
                other = self._namespaces.get(verb) or self._ids.get(verb)
                if other is not None and other != CORE:
                    problems.append(f"core alias {verb!r} is already owned by {other}")
        else:
            prefix = f"{owner.name}-"
            if owner.name == "dk" or owner.name.startswith("dk-"):
                problems.append(f"namespace {owner.name!r} of {owner} is reserved for core")
            elif owner.name in self.core_verbs:
                problems.append(f"namespace {owner.name!r} of {owner} is a core verb "
                                f"(the bare alias of dk-{owner.name}), owned by core")
            # The namespace against IDs already registered, so refusal does not depend on
            # the order owners arrive in: pack `data` owning `data-set` refuses a later app
            # `data-set` exactly as app `data-set` refuses a later pack `data-set` ID.
            for cid, other in sorted(self._ids.items()):
                if other != owner and (cid == owner.name or cid.startswith(prefix)):
                    problems.append(f"namespace {owner.name!r} of {owner} overlaps {cid!r} "
                                    f"of {other}")
        for cid in sorted(ids):
            if not cid.startswith(prefix):
                problems.append(f"{cid!r} is outside {owner}'s namespace {prefix!r}")
                continue
            other = self._holder(cid)
            if other is not None and other != owner:
                if other == CORE and cid in self.core_verbs:
                    problems.append(f"{cid!r} of {owner} is a core bare alias (dk-{cid}), "
                                    f"owned by core")
                else:
                    problems.append(f"{cid!r} of {owner} is already owned by {other}")
            elif owner != CORE:
                # And each new ID against namespaces already registered (the same overlap,
                # seen from the other side).
                for ns, other in sorted(self._namespaces.items()):
                    if other != owner and other != CORE and cid.startswith(f"{ns}-"):
                        problems.append(f"{cid!r} of {owner} lies in namespace {ns!r} of {other}")
        for alias, target in sorted(aliases.items()):
            if target not in ids:
                problems.append(f"alias {alias!r} of {owner} targets {target!r}, not one of its IDs")
                continue
            other = self._holder(alias)
            if other is not None and other != owner:
                problems.append(f"alias {alias!r} of {owner} is already owned by {other}")
        return problems

    # ---------- resolution ----------

    def resolve(self, value: str) -> Resolution:
        """Resolve in the FR-031 order: core, exact non-core ID, pack alias, unknown."""
        candidate = value.strip().lstrip("/")
        if candidate.startswith(("dk-", "dk.")) or candidate in self.core_verbs:
            try:
                cid = normalize_command(candidate)
            except ValueError:
                return Resolution(value, None, "unknown")
            if self._ids.get(cid) == CORE:
                return Resolution(cid, CORE, "core")
            return Resolution(value, None, "unknown")
        if candidate in self._ids:
            return Resolution(candidate, self._ids[candidate], "exact")
        if candidate in self._aliases:
            cid = self._aliases[candidate]
            return Resolution(cid, self._ids[cid], "alias")
        return Resolution(value, None, "unknown")

    def aliases_of(self, cid: str) -> frozenset[str]:
        """Every legacy spelling the registry maps to `cid` (for alias-aware queries)."""
        return frozenset(a for a, t in self._aliases.items() if t == cid)

    # ---------- construction ----------

    @classmethod
    def core(cls, templates_dir: Path | None = None) -> "Registry":
        """The core catalog alone (namespace `dk`), for a caller with no project.

        It resolves every core spelling exactly as a project's registry does, because no
        pack or harness may claim the `dk` namespace or a core verb (FR-032).
        """
        from dkify.commands import load_catalog
        from dkify.scaffold.init import _find_templates_dir

        registry = cls()
        registry.register(CORE, (s.name for s in load_catalog(templates_dir or _find_templates_dir())))
        return registry

    @classmethod
    def core_and_packs(cls, project_root: Path, templates_dir: Path | None = None) -> "Registry":
        """The core catalog (namespace `dk`) plus every installed pack, each command with
        its legacy dotted alias (`cap.setup` -> `cap-setup`).

        A pack the registry refuses (a core-verb slug, an overlap with another pack) is
        left unregistered and recorded in `refusals`; this never raises over it.
        """
        from dkify.commands import load_catalog
        from dkify.scaffold.init import _find_templates_dir

        templates_dir = templates_dir or _find_templates_dir()
        registry = cls()
        registry.register(CORE, (s.name for s in load_catalog(templates_dir)))
        for slug, manifest in sorted(_installed_packs(Path(project_root), templates_dir).items()):
            ids, aliases = pack_command_ids(slug, manifest)
            owner = Owner("pack", slug)
            try:
                registry.register(owner, ids, aliases)
            except RegistryConflict as exc:
                registry.refusals += tuple(Refusal(str(owner), p) for p in exc.problems)
        return registry

    @classmethod
    def build(cls, project_root: Path, templates_dir: Path | None = None) -> "Registry":
        """Core and packs, plus every valid harness under `harness/` as `app:<name>`.

        An invalid harness is not registered (its errors are `discover`'s to report). A
        valid harness the registry refuses is not registered either, and its refusals are
        kept on `registry.refusals` rather than discarded.
        """
        from dkify.app_harness import discover, register

        registry = cls.core_and_packs(project_root, templates_dir)
        harnesses, _errors = discover(Path(project_root), core_verbs=registry.core_verbs)
        registry.refusals += tuple(Refusal(f"app:{e.harness}", e.message)
                                   for e in register(registry, harnesses))
        return registry


LOCAL_ONLY["app"] = LocalOnly(APP_COMMAND_LOCAL_ONLY, APP_COMMAND_LOCAL_ONLY_MESSAGE)


def local_only(command: str, registry: Registry) -> LocalOnly | None:
    """The named refusal that keeps `command`'s runs local, or None when they may be sent.

    Ownership comes from the registry: a registered app ID is refused, and a core ID, a
    pack ID or an ID nobody owns is not this function's to refuse.
    """
    owner = registry.resolve(command).owner if isinstance(command, str) else None
    return LOCAL_ONLY.get(owner.kind) if owner is not None else None


UNOWNED = LocalOnly(UNOWNED_COMMAND_LOCAL_ONLY, UNOWNED_COMMAND_LOCAL_ONLY_MESSAGE)


def wire_refusal(command: object, registry: Registry, owner: object = None) -> LocalOnly | None:
    """Whether a run may go on a wire (run sync, telemetry, hosted dispatch). Fails closed.

    - the owner `runtime.invoke` stamped on the run wins: an `app:` stamp is withheld
      whatever the registry now says;
    - a command the registry owns as a local-only kind is withheld by that kind's name;
    - a core or pack command may be sent, and so may an unowned `dk-*`/`dk.*` spelling
      (the dk namespace is core's alone, so it can never be an app's);
    - anything else, or a command that is not a string, is withheld as unowned.

    `registry` may be an empty registry after a failed build: every non-`dk` command is
    then withheld, never sent.
    """
    kind = owner.split(":", 1)[0] if isinstance(owner, str) else None
    if kind in LOCAL_ONLY:
        return LOCAL_ONLY[kind]
    if not isinstance(command, str) or not command.strip():
        return UNOWNED
    resolved = registry.resolve(command).owner
    if resolved is not None:
        return LOCAL_ONLY.get(resolved.kind)
    return None if command.strip().lstrip("/").startswith(("dk-", "dk.")) else UNOWNED


def reader_registry(project_root: Path | None = None) -> Registry:
    """A registry for a reader, which must never raise (spec 015 FR-028).

    The project's full registry, or the core catalog alone without a project. If even the
    catalog cannot be read, an empty registry: every stored ID then reads back verbatim, or
    through `normalize_command`'s legacy rewrite for the `dk` namespace (see
    `command_names.recorded_command_id`), which is what readers did before the registry.
    """
    try:
        return Registry.build(Path(project_root)) if project_root is not None else Registry.core()
    except Exception:  # noqa: BLE001 — a ledger reader must not fail over the catalog
        return Registry()


def pack_command_ids(slug: str, manifest: dict) -> tuple[frozenset[str], dict[str, str]]:
    """A pack's dashed IDs and their legacy dotted aliases.

    Accepts both spellings in `pack.yaml` (dotted before the FR-033 rename, dashed after).
    A name outside the pack's namespace is not the pack's command, and is skipped.
    """
    ids: set[str] = set()
    aliases: dict[str, str] = {}
    for entry in manifest.get("commands") or []:
        name = entry.get("name") if isinstance(entry, dict) else entry
        if not isinstance(name, str):
            continue
        for sep in (".", "-"):
            if name.startswith(slug + sep) and len(name) > len(slug) + 1:
                cmd = name[len(slug) + 1:].replace(".", "-")
                cid = f"{slug}-{cmd}"
                ids.add(cid)
                aliases[f"{slug}.{cmd}"] = cid
                break
    return frozenset(ids), aliases


def _installed_packs(project_root: Path, templates_dir: Path) -> dict[str, dict]:
    """`.dk/config.yaml`'s `packs`, each with the manifest the wheel ships for it, or the
    installed `pack.yaml` when this wheel ships none."""
    import yaml

    from dkify.config import read_config
    from dkify.packs import available_packs, pack_dir

    slugs = [s for s in read_config(project_root).get("packs") or [] if isinstance(s, str)]
    if not slugs:
        return {}
    shipped = available_packs(templates_dir)
    out: dict[str, dict] = {}
    for slug in slugs:
        manifest = shipped.get(slug)
        if manifest is None:
            try:
                manifest = yaml.safe_load((pack_dir(project_root, slug) / "pack.yaml").read_text())
            except (OSError, RuntimeError, yaml.YAMLError):
                manifest = None
        if isinstance(manifest, dict):
            out[slug] = manifest
    return out
