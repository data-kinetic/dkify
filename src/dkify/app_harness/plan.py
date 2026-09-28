"""Plan app renders, find collisions, and name ignored overrides (spec 015 R3, R13). [NOHRN]

App renders are ordinary `refresh.Artifact`s with owner `app:<name>`, rendered by each
agent integration's existing `render_command` — the call `artifacts.build_pack_plan`
makes. Planning reads each SKILL.md once and never runs or imports app code (FR-015).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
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
    """Every FR-008 collision, each naming both owners (FR-032).

    - a render path recorded in the manifest, or planned in this run (`other_plan_paths`:
      rel -> owner, for core and packs), by another owner, or planned by another harness;
    - with `harnesses`: an ID coincidence between harnesses (`data` + `set-onboard`
      against `data-set` + `onboard`), a harness name equal to an installed pack's slug or a
      core verb, an ID equal to a core bare alias, and an ID another owner registered.

    A file at a render path that no owner records is not a collision; the refresh table
    classifies it `untracked` (clarification Q2).
    """
    from dkify.command_registry import CORE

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

    harnesses = sorted(harnesses, key=lambda h: h.name)
    id_owner: dict[str, str] = {}
    for harness in harnesses:
        owner = harness.owner
        namespace = next((o for o in registry.owners() if o.name == harness.name), None)
        if namespace is not None and str(namespace) != owner:
            found.add(HarnessError(harness.name, "collision",
                                   f"name {harness.name!r} of {owner} is the namespace of {namespace}"))
        if harness.name in registry.core_verbs:
            found.add(HarnessError(harness.name, "collision",
                                   f"name {harness.name!r} of {owner} is a core verb, owned by "
                                   f"{CORE} as the bare alias of dk-{harness.name}"))
        for skill in harness.skills:
            cid = skill.command_id
            if cid in registry.core_verbs:
                found.add(HarnessError(harness.name, "collision",
                                       f"{cid!r} of {owner} is a core bare alias, owned by "
                                       f"{CORE} (dk-{cid})"))
            first = id_owner.setdefault(cid, owner)
            if first != owner:
                found.add(HarnessError(harness.name, "collision",
                                       f"{cid!r} of {owner} is already the ID of {first}"))
            held = None if cid in registry.core_verbs else registry.resolve(cid).owner
            if held is not None and str(held) not in (owner, first):
                found.add(HarnessError(harness.name, "collision",
                                       f"{cid!r} of {owner} is already owned by {held}"))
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
