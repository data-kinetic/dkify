"""Plan app renders, find collisions, and name ignored overrides (spec 015 R3, R13). [NOHRN]

App renders are ordinary `refresh.Artifact`s with owner `app:<name>`, rendered by each
agent integration's existing `render_command` — the call `artifacts.build_pack_plan`
makes. Planning reads each SKILL.md once and never runs or imports app code (FR-015).
"""
from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from dkify.app_harness.model import AppHarness, HarnessError

if TYPE_CHECKING:
    from dkify.command_registry import Registry
    from dkify.scaffold.manifest import Manifest
    from dkify.scaffold.refresh import Artifact

OVERRIDES = ".dk/overrides/commands"


def build_app_plan(project_root: Path, harnesses: Iterable[AppHarness],
                   agents: Iterable[str]) -> list[Artifact]:
    """One artifact per skill per agent, sorted by harness, verb, then agent."""
    from dkify.agents import INTEGRATIONS
    from dkify.command_bodies import app_body
    from dkify.scaffold.refresh import Artifact

    root = Path(project_root)
    agent_names = sorted(a for a in set(agents) if a in INTEGRATIONS)
    plan: list[Artifact] = []
    for harness in sorted(harnesses, key=lambda h: h.name):
        for skill in sorted(harness.skills, key=lambda s: s.verb):
            resolved = app_body(root, skill)
            # The whole SKILL.md goes to `render_command`, whose `command_body()` strips
            # the frontmatter exactly once: every key but `description` (already on the
            # skill) is dropped. Stripping here too would strip a second time and delete,
            # or choke on, a `---` block that opens the body itself (FR-011).
            body = resolved.text
            for agent in agent_names:
                integration = INTEGRATIONS[agent]()
                # goose templates the recipe; an app body is not dkify's text (D032).
                options = {"escape_body_braces": True} if agent == "goose" else {}
                plan.append(Artifact(
                    rel=integration.command_path(root, skill.command_id).relative_to(root).as_posix(),
                    kind="generated",
                    render=(lambda i=integration, c=skill.command_id, d=skill.description, b=body,
                            o=options: i.render_command(c, d, b, **o).encode()),
                    source=skill.source_rel,
                    owner=harness.owner,
                    agent=agent,
                    source_sha256=resolved.sha256,
                ))
    return plan


def collisions(app_plan: Iterable[Artifact], manifest: Manifest, registry: Registry,
               other_plan_paths: Mapping[str, str], *,
               harnesses: Iterable[AppHarness] = ()) -> list[HarnessError]:
    """Every FR-008 / FR-032 collision, each naming both owners.

    - a render path recorded in the manifest, or planned in this run (`other_plan_paths`:
      rel -> owner, for core and packs), by another owner, or planned by another harness;
    - with `harnesses`: every refusal the registry itself makes. Each harness is
      trial-registered on a copy of `registry` through `discover.register`, so this
      reports exactly what registration refuses (an ID coincidence, a name equal to a pack
      slug or a core verb, an ID equal to a core bare alias, an ID or namespace another
      owner holds, a namespace overlap) and can never pass a harness the registry drops.

    A file at a render path that no owner records is not a collision; the refresh table
    classifies it `untracked` (clarification Q2).
    """
    from dkify.app_harness.discover import register

    found: set[HarnessError] = set()

    def name_of(owner: str) -> str:
        return owner.split(":", 1)[1] if ":" in owner else owner

    planned: dict[str, str] = {}
    for art in app_plan:
        holders = []
        entry = manifest.entries.get(art.rel)
        if entry is not None and entry.owner != art.owner:
            holders.append(f"{entry.owner} (manifest)")
        other = other_plan_paths.get(art.rel)
        if other is not None and other != art.owner:
            holders.append(f"{other} (planned)")
        mine = planned.setdefault(art.rel, art.owner)
        if mine != art.owner:
            holders.append(f"{mine} (planned)")
        for holder in holders:
            found.add(HarnessError(name_of(art.owner), "collision",
                                   f"{art.rel} of {art.owner} is already owned by {holder}"))

    found.update(register(registry.copy(), harnesses))
    return sorted(found, key=lambda e: (e.harness, e.message))


def override_warnings(project_root: Path, harnesses: Iterable[AppHarness]) -> list[str]:
    """Override files named for app commands. They are ignored (FR-012); callers warn."""
    root = Path(project_root)
    found = []
    for harness in harnesses:
        for skill in harness.skills:
            rel = f"{OVERRIDES}/{skill.command_id}.md"
            if (root / rel).is_file():
                found.append(rel)
    return sorted(found)


def core_command_paths(project_root: Path, templates_dir: Path, agents: Iterable[str]) -> dict[str, str]:
    """Every core command render path (catalog x agents, plus shared skills) -> `core`.

    A pure function of the catalog and the agents, so the pre-write step and verify can
    check app paths against core without building the core plan (research R3).
    """
    from dkify.agents import INTEGRATIONS
    from dkify.agents.base import SHARED_SKILLS
    from dkify.commands import load_catalog

    root = Path(project_root)
    names = [s.name for s in load_catalog(templates_dir)] + [n for n, _, _ in SHARED_SKILLS]
    paths: dict[str, str] = {}
    for agent in agents:
        if agent not in INTEGRATIONS:
            continue
        integration = INTEGRATIONS[agent]()
        for name in names:
            rel = integration.command_path(root, name).relative_to(root)
            paths[rel.as_posix()] = "core"
    return paths


@dataclass
class Assessment:
    """Every harness in a project, checked and planned; nothing written.

    `init`, `upgrade` (through `app_harness_gate`) and `dkify harness verify` all read
    this one assessment, so they cannot disagree about what is invalid or who collides.
    """

    harnesses: list[AppHarness]
    plan: list
    registry: Registry | None
    #: `app:` owners in the manifest whose `harness.yaml` is gone.
    vanished: frozenset[str]
    #: FR-003-FR-008 findings of every harness, as `discover` collected them.
    invalid: list[HarnessError] = field(default_factory=list)
    #: `requires.dkify` against the running dkify, one per valid harness that fails it.
    requires: list[HarnessError] = field(default_factory=list)
    #: Refusals of the packs `extra_packs` named (init's selection), already worded.
    packs: list[str] = field(default_factory=list)
    #: An edited render of a vanished owner at a path a harness now renders.
    leftovers: list[HarnessError] = field(default_factory=list)
    #: FR-008 / FR-032 collisions, each naming both owners.
    collisions: list[HarnessError] = field(default_factory=list)
    #: Whether any refusal is the registry's own (a namespace overlap, amendment A003).
    namespace: bool = False
    #: rel -> the successor's artifact, for a pristine row of a vanished owner.
    handover: dict = field(default_factory=dict)

    def errors(self) -> list[str]:
        """Every error, in the order the pre-write step prints them."""
        return ([str(e) for e in self.invalid] + [str(e) for e in self.requires]
                + self.packs + [str(e) for e in self.leftovers]
                + [str(e) for e in self.collisions])


def assess(project_root: Path, templates_dir: Path, agents: Iterable[str], manifest: Manifest,
           *, extra_packs: Mapping[str, dict] | None = None,
           other_paths: Mapping[str, str] | None = None) -> Assessment:
    """Discover, validate, check `requires`, plan and check collisions. Only reads.

    - `extra_packs` are packs init is about to install, not in `.dk/config.yaml` yet.
    - `other_paths` (rel -> owner) are further planned paths, such as the pack plan.
    - A manifest row of a vanished `app:` owner at a path this plan renders is that
      owner's leftover, about to be pruned: a pristine one is handed over to the new
      owner (`handover`), and an edited one is an error naming the fix.
    """
    from dkify.app_harness.discover import discover, register, vanished_owners
    from dkify.app_harness.validate import requires_error
    from dkify.command_registry import Owner, Registry, RegistryConflict, pack_command_ids
    from dkify.scaffold import manifest as mf

    root = Path(project_root)
    agents = list(agents)
    vanished = vanished_owners(manifest, root)
    if not (root / "harness").is_dir() and not vanished:
        return Assessment([], [], None, frozenset())

    registry = Registry.build(root, templates_dir)
    harnesses, invalid = discover(root, core_verbs=registry.core_verbs)
    out = Assessment(harnesses, [], registry, vanished, invalid=list(invalid))
    out.requires = [e for h in harnesses
                    if (e := requires_error(h.name, h.requires_dkify)) is not None]
    for slug, pack in sorted((extra_packs or {}).items()):
        ids, aliases = pack_command_ids(slug, pack)
        try:
            registry.register(Owner("pack", slug), ids, aliases)
        except RegistryConflict as exc:
            out.namespace = True
            out.packs += [f"pack {slug}: {p}" for p in exc.problems]
    out.plan = build_app_plan(root, harnesses, agents)

    # A vanished owner's rows at the paths this plan renders are not another owner's
    # files: that owner is gone and its pristine rows are pruned this run.
    leftovers: set[str] = set()
    for art in out.plan:
        entry = manifest.entries.get(art.rel)
        if entry is None or entry.owner not in vanished:
            continue
        leftovers.add(art.rel)
        path = root / art.rel
        if not path.exists() or (entry.sha256 is not None
                                 and mf.sha256_file(path) == entry.sha256):
            out.handover[art.rel] = art
        else:
            out.leftovers.append(HarnessError(
                art.owner[4:], art.rel,
                f"is an edited render of removed {entry.owner}, where {art.owner} now "
                "renders; delete or rename the edited file, then rerun"))
    view = copy.copy(manifest)
    view.entries = {rel: e for rel, e in manifest.entries.items() if rel not in leftovers}

    paths = {**core_command_paths(root, templates_dir, agents), **(other_paths or {})}
    out.collisions = collisions(out.plan, view, registry, paths, harnesses=harnesses)
    # The subset of those the registry itself refuses: a namespace overlap (A003).
    out.namespace = out.namespace or bool(register(registry.copy(), harnesses))
    return out
