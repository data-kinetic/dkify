"""The plan — every file dkify is responsible for, and which policy governs it.

WHY THIS IS ONE LIST. The routing knowledge (which template goes where, and whether the user
owns it once it lands) was spread across two files that had to agree and had no way to check:
`init.py` steps 2–5 wrote the scaffold, `upgrade.py` steps 1–7 wrote the same scaffold again
under different rules. Adding a file meant editing both, and forgetting one is invisible —
`init` produces it, `upgrade` never backfills it, and the only symptom is that older projects
quietly lack a file nobody remembers adding.

So: one function returns the plan, and both commands consume it. `refresh.apply` decides what
may be written; this module only says what exists and who owns it.

CLASSIFYING A NEW FILE. Ask what should happen on the second run, not the first:
  * dkify should overwrite it with the current template  → "generated"
  * dkify seeds it and the project takes it from there   → "seeded"
  * dkify and the user both put keys in it               → "merge"
  * dkify has no business writing it at all              → leave it out of the plan
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import yaml

from dkify import attribution
from dkify.scaffold.refresh import Artifact

#: Memory files dkify SEEDS and then leaves alone forever. These are the project's own record —
#: its lessons, its decisions, its stack, its tags. A refresh here would overwrite exactly the
#: content the scaffold exists to accumulate. (Contrast `GENERATED_MEMORY` below: the same
#: directory holds both kinds, which is why this is a list and not a directory rule.)
SEEDED_MEMORY = ("lessons.md", "decisions.md", "stack.md", "tags.md")

#: Memory files dkify OWNS. These describe how the tooling works rather than what the project
#: decided, so an improvement upstream should reach every project. `principles.md` is the
#: judgement call: it ships as a constitution the project is invited to edit, so it is seeded.
GENERATED_MEMORY = ("attribution.md", "mesh.md", "plane.md", "issue-label-system.md")

RETIRED_GENERATED: tuple[str, ...] = (
    ".dk/debug-e2e-config.template.json",
    ".dk/debug-sweep-config.template.json",
    ".dk/dk-blk.png",
    ".dk/scripts/typesafe/README.md",
    ".dk/scripts/typesafe/test_dk_jev.py",
    ".dk/scripts/typesafe/test_dk_jev_plan.py",
    ".dk/scripts/typesafe/test_dk_jev_live.py",
    ".dk/scripts/typesafe/test_jev_gate.py",
    ".dk/scripts/typesafe/cases/01-good-counter.json",
    ".dk/scripts/typesafe/cases/02-wrong-file.json",
    ".dk/scripts/typesafe/cases/03-stub-todo.json",
    ".dk/scripts/typesafe/cases/04-hardcoded.json",
    ".dk/scripts/typesafe/cases/05-partial-no-topn.json",
    ".dk/scripts/typesafe/cases/06-scope-creep.json",
    ".dk/scripts/typesafe/cases/07-tests-good.json",
    ".dk/scripts/typesafe/cases/08-tests-hollow.json",
    ".dk/scripts/typesafe/cases/09-docs-readme.json",
    ".dk/scripts/typesafe/cases/10-review-checklist.json",
    ".dk/scripts/typesafe/cases/11-scaffold-stub-requested.json",
    ".dk/memory/mesh.md",
    ".dk/memory/plane.md",
    ".dk/scripts/bash/mesh-git-sync.sh",
    ".dk/scripts/bash/mesh-status-brief.sh",
    ".dk/scripts/bash/plane-bootstrap.sh",
    ".dk/templates/plane-lifecycle-template.yaml",
    ".dk/integrations/plane/example-populate.yaml",
)

# Exact unmanifested files from the three pinned release fixtures. Unknown bytes are
# project-owned and must survive even when --force is used.
RETIRED_UNTRACKED: dict[str, frozenset[str]] = {
    ".dk/github-ci.yml": frozenset({
        "371d12077f334ea965c27a5fda873c21ec83225743feb11247d4f3a15da46572",
        "b2153a65e9b2ea184d50b8a6bf4eb31f0573eb932a3b3d9dc4a141181baafc49",
    }),
    ".claude/dk-blk.png": frozenset({
        "4729fd1fc7bce675fd170f59a06e30f8f38940633d32ea39b28dfe28ff40a7bf",
    }),
}

#: Memory files whose bytes depend on the project's `attribution:` setting (#434), and the
#: function that renders each from its template. Init writes them through the same functions.
#: `principles.md` is not here: its §6 points at `attribution.md` in every mode.
MODE_RENDERED_MEMORY = {
    "attribution.md": attribution.render_rule_file,
}

#: Written once, then the project's: a live config whose values are the project's own.
#: `gates.yaml` moved here from SEEDED_DISTRIBUTOR_ROOT in v1.0. Its own header already
#: claimed it was "consulted by `dkd run` … and by the /dk-implement skill" — the second
#: half was never true, and it could not become true while the file only installed when
#: the distributor was switched on. `dkify implement` reads it on every project now.
#:
#: `extensions.yml` was removed in 009 (T040/FR-009). It seeded a worked example of
#: `hooks.after_<phase>` into every project and no parser for it existed anywhere, so
#: the one thing it reliably did was invite people to write config that does nothing.
#: See RETIRED_SEEDED below for what happens to the copies already on disk.
SEEDED_DK_ROOT = ("plane-bindings.yaml", "gates.yaml", "tags.yaml")

#: Seeded files dkify has STOPPED shipping, and retires from projects that still carry one.
#:
#: Seeded normally means "the project's own, never touched again", and that rule is why
#: `reconcile_dropped` skips anything not `generated`. A file nobody has edited is not
#: the project's in any sense that rule is protecting, though — and leaving it installed
#: means every existing project keeps documenting a capability that does not exist, which
#: is the defect D111 names rather than a copy of it. So: removed when it is still byte
#: for byte what dkify wrote, reported and left alone the moment somebody touched it.
RETIRED_SEEDED: tuple[str, ...] = (".dk/extensions.yml",)

#: The same, but only when the distributor is switched on. Gated rather than always-installed
#: because their presence is what `dkify check` reads as "the distributor is configured" — a
#: `distributor.yaml` sitting in a project that opted out is a config nothing honours.
SEEDED_DISTRIBUTOR_ROOT = ("distributor.yaml", "prices.yaml")

#: Seeds whose shipped defaults are worth delivering to existing projects: the model roster,
#: its prices and the agent alias map. Refreshed by `upgrade` ONLY while the file is BOTH (a)
#: still byte for byte what the manifest recorded, AND (b) one of the hashes below — a set of
#: bytes dkify is independently known to have shipped for that path. (a) alone is not proof:
#: `refresh.apply`'s SEEDED_PRESENT backfill, and `init --force` keeping an edited
#: `.dk/models.yaml` (it only ever writes that file when absent) and then recording ITS hash
#: as if dkify had written it, both make an edited file's own hash the "recorded" one — after
#: which recorded == on-disk is true and proves nothing. The allow-list is what actually
#: distinguishes dkify's bytes from the project's. See `refresh.classify` for where both
#: checks are made, and `test_upgrade_roster_seeds.py` for the regressions this closes.
#:
#: A CRLF checkout (`core.autocrlf=true`) also changes these bytes, so it counts as "edited"
#: for this purpose too — refresh is skipped, never re-normalized. That is the safe direction:
#: worst case a CRLF project keeps stale content one version longer, not a clobbered file.
#:
#: `.dk/distributor.yaml` / `.dk/prices.yaml` are copied byte for byte from
#: `templates/scaffold/{distributor,prices}.yaml` (see `_file_artifact`), so their allow-list
#: is every distinct blob that file has ever held, computed with:
#:   git log --format=%H -- templates/scaffold/distributor.yaml   # (same for prices.yaml)
#:   git show <sha>:templates/scaffold/distributor.yaml | shasum -a 256
#: run against every commit up to and including 1ecfa64 (the tip before this PR started
#: rewriting the file) — 187e1448 (v1.0 launch, first version), c6db4383 (#53), and
#: fda4fff4/1ecfa64 (#176, the 2.5.1 shape the `scaffold-2.5.1` fixtures also capture).
#:
#: `.dk/models.yaml` is rendered from `dkify.agents.models.DEFAULT_MODELS`, not copied, so its
#: allow-list is shipped-render hashes rather than blob hashes. Only the 2.5.1 fixture's hash
#: (`tests/fixtures/scaffold-2.5.1/models.yaml`) is included: `DEFAULT_MODELS` changed release
#: to release and earlier renders are not cheap to reproduce standalone (several historical
#: `models.py` versions import modules that have since moved or been removed, so loading them
#: in isolation the way the 2.5.1 fixture was captured is not reliable). Omitting them is the
#: safe gap, not an unsafe one: a pre-2.5.1 project's `models.yaml` simply never auto-refreshes
#: and instead keeps whatever it has — exactly what happens to an edited file.
#:
#: MAINTENANCE RULE: append the new hash whenever the template (or `DEFAULT_MODELS`) changes;
#: never remove old ones. A hash left out here is a hash that will never again authorize a
#: refresh for any project sitting on it — `test_the_current_shipped_seeds_are_in_the_
#: refresh_allow_list` in `tests/test_upgrade_roster_seeds.py` fails CI until the CURRENT
#: shipped bytes/render are represented, which is what makes this rule enforced rather than
#: aspirational. This PR (DK-OS `feat/dkos-openrouter-roster`, the OpenRouter-only five-alias
#: roster) added the hashes below, computed via `shasum -a 256` on the files it ships and on
#: `render_models_yaml()`'s output as of this PR's tip.
# Sparse migration also uses this registry as independent legacy seed evidence.
# Marked documents are resolved by the layered readers, never refreshed by hash.
REFRESH_UNTOUCHED_SEEDS: dict[str, frozenset[str]] = {
    ".dk/distributor.yaml": frozenset(
        {
            # 187e1448 — v1.0 phase 0, the file's first version.
            "3ac3aa0841628885447ded9521d66ca55fe4ef9086b9f231d3d8bcee842b089d",
            # c6db4383 (#53) — per-repo sqlite store.
            "83614d890f2d082abdb31fc4f7f9f2524b14876d16cd39852210f18fce875326",
            # fda4fff4 / 1ecfa64 (#176) — the 2.5.1 shape; matches
            # tests/fixtures/scaffold-2.5.1/distributor.yaml.
            "c25b55df0527e32f472b16c854dd79eba1c1d4ce14a6f25f3b9828bd86168290",
            # DK-OS PR1 (this PR) — the OpenRouter-only five-alias roster.
            "19096d310df3038deb0ebc58dbbed0887005acb5f5160d987c2c9891255c2f36",
            # DK-OS PR4 task 4 — drops the repo-wide `gates:` block; `.dk/gates.yaml` is
            # the one gate definition now.
            "042800fe68186f270cb2ee22dc27280d70205546d635853f18037737bfbffa52",
            # #414 — lanes: no `models:` block (dkd reads models.yaml's `dkd` column);
            # routes, rules and chains name fast/docs/mid/premium/judge.
            "14618b4c4b642892e411647c245fe4fe3a4257b7d33ea948ec8d316006a27ca7",
            # #434 — `commit_identity` says it is not what commits use (attribution.md is).
            "163095a4ccd88dd51a60e30a394da7d15211008682c84b7558ec5f13690dba54",
        }
    ),
    ".dk/prices.yaml": frozenset(
        {
            # 187e1448 — v1.0 phase 0, the file's first version.
            "7e6329ba1e667ff2f2bd631bd2099f76c5beb8b948b25d7c54038a1015e6ef1b",
            # c6db4383 (#53) — per-repo sqlite store.
            "a51fd8b2d1cf363397c787b7bc329b7763ea4c111c0395ea053f6d40b64c9dde",
            # fda4fff4 / 1ecfa64 (#176) — the 2.5.1 shape; matches
            # tests/fixtures/scaffold-2.5.1/prices.yaml.
            "e3dec4672eb036a9505eaf75f70e1bc1fae6b01322704ba34105be04c092c775",
            # DK-OS PR1 (this PR) — the five-row OpenRouter roster's prices.
            "f080aca1c1f1680478be77a3d9d6afaf8c9ee0c526f2a934ea24564a31e15aa7",
            # #414 — the same five rows, keyed by lane.
            "4997e8c42deb982308f57ca554d36b4c9c721d33aeb7d2a4f2613395d76bd694",
        }
    ),
    ".dk/models.yaml": frozenset(
        {
            # The 2.5.1 render; matches tests/fixtures/scaffold-2.5.1/models.yaml.
            "c7d0b19f930749f7627fc121915ac9e8a70c0bf220718d71cf428f1a90d170fc",
            # DK-OS PR1 (this PR) — render_models_yaml() for the five-alias roster.
            "d1f9ada116b4e0f7f281ea0573fed9d1f980af3c290580303187ab02b4122f09",
            # v2.6.0 — render_models_yaml() as that release shipped it (missing until
            # #414's fix round: a 2.6.0 project's models.yaml was kept, never refreshed).
            "7e0d92eb72abd49b6b220a9cb429456dff8adbcf1a84688257b6479333fb0bf2",
            # #414 — render_models_yaml() for the five lanes, `dkd` column included.
            "9bb4ee6341ce848c96f6a2f49d1ef9917b0903169117461a465064049446f756",
        }
    ),
    # Every blob `templates/scaffold/gates.yaml` has shipped (`git log --format=%h --
    # templates/scaffold/gates.yaml`, then `git show <sha>:… | shasum -a 256`), so a
    # project that never touched its gates.yaml receives the Jev gate; an edited one is
    # kept and `upgrade` prints the entry to add instead (`dkify.jev.missing_gate_hint`).
    ".dk/gates.yaml": frozenset(
        {
            "cbf646bcadbe5ead7653164ea73aa3776691af537ccc2409b18a6d97653f78fc",  # 187e144 v1.0
            "5053fa257f3b60472e240ecd78f8752a2095bd43d763117c6d189b8f915156f6",  # b3618de (#31)
            "3f29ad5354f3da714366d19db2284f634835bc2e6445c0db02538c9620cb9737",  # c1cf14d (#69)
            "f2698ca9b27b2b7bf85b1384626958dadac564a0c8452c85c7b28dc3eb119d68",  # 4556d5c
            "b38e9637c5bf2d8f032e15c850ca16ffdf0443b5dea83b31cf3e93ea7f2c79c1",  # 27380a3 2.4.0
            "605ae182626512539b219ea37dea516ff432e4a52203fcb7fe2b06d058c2d5ef",  # 1ecfa64 (#264)
            "9b1520bee9f796a4b27034a9103786efb990157ac612f8974c313e89aea37e2f",  # 6d0953b (#286)
            # DK-OS-v3 PR A (this PR) — the `jev` gate, last, through jev_gate.py.
            "01f23ac1ad57413745514b3624d5e21587b2ca6428e0dd651e6c837ce6ec9fd5",
        }
    ),
}


#: Generated files that reached projects BEFORE dkify shipped them, byte for byte as their
#: author shipped them — so a copy on disk with one of these hashes is known-pristine even
#: though no manifest recorded writing it, and `upgrade` replaces it (and records it) instead
#: of reporting an untracked conflict. Any other bytes are a user edit: kept and reported as
#: untracked, exactly like any file dkify cannot vouch for. See `refresh.classify`.
#:
#: `.dk/scripts/typesafe/` — the TypeSafe Jev gate prototype DK-OS-v3 hand-copied into its
#: own `.dk/` (and that projects copied from it) before dkify vendored it. Every distinct blob
#: of each file across all four DK-OS-v3 commits that touched the directory (d6fc985,
#: 6ecaf2d, 61012b1, 413393a), computed with
#:   git -C DK-OS-v3 show <sha>:.dk/scripts/typesafe/<file> | shasum -a 256
#: The 11 `cases/*.json` never changed and dkify ships them unmodified, so they converge by
#: equality and need no row here. MAINTENANCE: append, never remove.
KNOWN_PRISTINE_UNTRACKED: dict[str, frozenset[str]] = {
    # Pinned 2.5.1 and 2.6.0 fixture schema copies, before manifest inventory.
    ".dk/store/schema.sql": frozenset({
        "da653fb5a3c55b51c1cc155da368247596c4c14c45c718bcdbaa55f7265b9e99",
    }),

    ".dk/scripts/typesafe/dk_jev.py": frozenset(
        {
            "64198152bcfa6a63e0acacee62dd79071960a4c249e3ac6faad56c07f7d00cc5",  # d6fc985
            "bf5fbb4a89d427a4f0fc016c030b6385b17fd8635d6e2a909aa5a28ecc304119",  # 6ecaf2d
            "a0264304ffb636d3c060bf22381c8c4aa808abcc85c2fe31995d3168b287ede6",  # 61012b1
            "f7e2bb70df5f3d98e4a49d3dcbedb5a4f58c47f60211d425a485cb63b35ca1a4",  # 413393a
        }
    ),
    ".dk/scripts/typesafe/test_dk_jev.py": frozenset(
        {
            "cc093ea7a73d69a5a8f477cc7fdcb64cfb9796ab10ebf0b8824aaca77f1e8de0",  # 6ecaf2d
            "42c724024938cbfa48a10df9f5a0ac78e09c215e2a87adeea8bbacd4e66e7b26",  # 61012b1
            "1f2def56a4237efc11ba15c9d7ef3d1da2a6bf7b01b13ca1dc0936f1dbf1c3cb",  # 413393a
        }
    ),
    ".dk/scripts/typesafe/README.md": frozenset(
        {
            "8060420788f2b79720eb66843892b5e6d71e335945fed227e5a2f7d365a01699",  # 413393a
        }
    ),
}


def _source_label(src: Path, templates_dir: Path) -> str:
    """`templates/scaffold/lessons.md`, never `/Users/someone/checkout/templates/...`.

    The manifest is committed, so an absolute path here would leak the install location of
    whoever ran the generator and churn the file on every other machine — the same class of
    defect `rehome` exists to repair, introduced by the bookkeeping meant to prevent it. Caught
    by `test_no_generated_file_names_a_home_directory`.
    """
    try:
        return f"templates/{src.relative_to(templates_dir).as_posix()}"
    except ValueError:
        return src.name


def _file_artifact(
    rel: str,
    src: Path,
    kind: str,
    *,
    templates_dir: Path,
    owner: str = "core",
    executable: bool = False,
) -> Artifact:
    return Artifact(
        rel=rel,
        kind=kind,
        render=lambda: src.read_bytes(),
        source=_source_label(src, templates_dir),
        owner=owner,
        executable=executable,
    )


def script_files(templates_dir: Path) -> list[tuple[Path, str, bool]]:
    """Every helper-script file dkify ships: `(source, .dk/ destination, executable)`.

    `templates/scripts/*.sh` land in `.dk/scripts/bash/`; subdirectories are
    mirrored into `.dk/scripts/<sub>/`, except TypeSafe ships only the three
    runtime modules. Only `.sh` files are made executable.

    The one listing `init`'s copy loop, `init --force`'s overwrite announcement and the
    upgrade plan all read, so the three cannot disagree about which files exist.
    """
    scripts_src = templates_dir / "scripts"
    out: list[tuple[Path, str, bool]] = []
    if not scripts_src.is_dir():
        return out
    for script in sorted(scripts_src.glob("*.sh")):
        out.append((script, f".dk/scripts/bash/{script.name}", True))
    for sub in sorted(p for p in scripts_src.iterdir() if p.is_dir()):
        for path in sorted(sub.rglob("*")):
            rel_in_sub = path.relative_to(sub)
            if sub.name == "typesafe" and rel_in_sub.as_posix() not in {
                "jev_gate.py", "jev_run.py", "dk_jev.py",
            }:
                continue
            if (not path.is_file() or "__pycache__" in rel_in_sub.parts
                    or path.suffix == ".pyc" or path.name == ".DS_Store"):
                continue
            out.append((path, f".dk/scripts/{sub.name}/{rel_in_sub.as_posix()}",
                        path.suffix == ".sh"))
    return out


def build_core_plan(
    project_root: Path,
    config: dict,
    templates_dir: Path,
    *,
    agents: Iterable[str],
    install_distributor: bool = False,
    install_mesh: bool = False,
    install_plane: bool = False,
    projected_bodies: dict[str, str] | None = None,
) -> list[Artifact]:
    """Every managed core (non-pack) file, in write order."""
    from dkify import commands as _cmds
    from dkify.commands import strip_frontmatter
    from dkify.agents import INTEGRATIONS
    from dkify.agents.models import MODELS_REL, ensure_model_aliases
    from dkify.scaffold.owned import preview_writer
    from dkify.config import resolve_profile
    from dkify.scaffold.init import (
        SCAFFOLD_TO_MEMORY,
        SCAFFOLD_TO_TEMPLATES,
    )

    plan: list[Artifact] = []

    # The command set this project installs, per its recorded profile. A command that drops
    # out of the profile drops out of the plan — and `refresh.classify` then reports it as a
    # tracked file with no artifact, which is what lets `upgrade` remove it if it is untouched
    # and leave it alone if the user edited it. Deleting an edited file because a profile
    # changed is exactly the destruction the manifest engine exists to prevent.
    profile, overrides = resolve_profile(config)
    specs = _cmds.resolve(_cmds.load_catalog(templates_dir), profile, overrides,
                          project_root=project_root)
    scaffold = templates_dir / "scaffold"

    # 1. Helper scripts — generated. They are dkify's code; a project that edits one has
    #    forked the tool, and should hear about it when the tool moves on.
    for script, rel, executable in script_files(templates_dir):
        if not install_mesh and rel in {
            ".dk/scripts/bash/mesh-git-sync.sh",
            ".dk/scripts/bash/mesh-status-brief.sh",
        }:
            continue
        if not install_plane and rel == ".dk/scripts/bash/plane-bootstrap.sh":
            continue
        plan.append(
            _file_artifact(rel, script, "generated", templates_dir=templates_dir,
                           executable=executable)
        )

    # 2. Memory — split by ownership, not by directory. `attribution.md` follows the
    #    project's `attribution:` setting (#434), so `none` survives an upgrade.
    rule_mode = config.get("attribution")
    rule_mode = rule_mode if rule_mode in attribution.MODES else attribution.DEFAULT_MODE
    for fname in SCAFFOLD_TO_MEMORY:
        if (fname == "mesh.md" and not install_mesh) or (fname == "plane.md" and not install_plane):
            continue
        src = scaffold / fname
        if not src.exists():
            continue
        kind = "generated" if fname in GENERATED_MEMORY else "seeded"
        art = _file_artifact(f".dk/memory/{fname}", src, kind, templates_dir=templates_dir)
        if fname in MODE_RENDERED_MEMORY:
            render_fn = MODE_RENDERED_MEMORY[fname]
            art = replace(art, render=lambda src=src, fn=render_fn: fn(src.read_bytes(), rule_mode))
        plan.append(art)

    # 3. Document templates — generated. An improved spec/plan/tasks template is exactly the
    #    kind of change that should reach every project, and nothing writes into these in place.
    for fname in SCAFFOLD_TO_TEMPLATES:
        src = scaffold / fname
        if src.exists():
            plan.append(_file_artifact(f".dk/templates/{fname}", src, "generated", templates_dir=templates_dir))

    # 4. Root-level project config — seeded. These hold the project's own values.
    root_files = list(SEEDED_DK_ROOT)
    if install_distributor:
        root_files += list(SEEDED_DISTRIBUTOR_ROOT)
    from dkify.config.sparse_migrate import seed

    for fname in root_files:
        src = scaffold / fname
        if src.exists():
            art = _file_artifact(f".dk/{fname}", src, "seeded", templates_dir=templates_dir)
            if fname in ("gates.yaml", "prices.yaml"):
                art = replace(art, render=lambda name=fname[:-5]: seed(name).encode())
            if art.rel in REFRESH_UNTOUCHED_SEEDS:
                art = replace(art, refresh_untouched=True)
            plan.append(art)

    # Compatibility output now participates in the same ownership plan.
    additions = {
        ".dk/conductor-status.md": "conductor-status.md",
        ".dk/plans/README.md": "plans-README.md",
        ".dk/bugs/README.md": "bugs-README.md",
    }
    if install_distributor:
        additions[".dk/memory/distributor.md"] = "distributor-readme.md"
    if install_plane:
        additions.update({
            ".dk/templates/plane-lifecycle-template.yaml": "plane-lifecycle-template.yaml",
            ".dk/integrations/plane/example-populate.yaml": "example-populate.yaml",
        })
    for rel, name in additions.items():
        if (scaffold / name).is_file():
            plan.append(_file_artifact(rel, scaffold / name, "seeded", templates_dir=templates_dir))
    if not any(p.is_dir() for p in project_root.glob(".dk-*")):
        plan.append(Artifact(".dk/packs/.gitkeep", "seeded", lambda: b"", "dkify:packs-directory"))
    from dkify.store.db import schema_sql
    plan.append(Artifact(".dk/store/schema.sql", "generated", lambda: schema_sql().encode(), "dkify.store:schema.sql"))
    sweep = templates_dir / "debug-sweep-config.template.json"
    if sweep.is_file():
        plan.append(_file_artifact(".dk/debug-sweep-config.json", sweep, "seeded", templates_dir=templates_dir))
    from dkify.scaffold.owned import env_artifact, mcp_artifact, rule_artifact
    from dkify.scaffold.init import ensure_gitignore, ensure_gitattributes, env_example_held_values
    # `!.env.example` only while the project's `.env.example` is value-free (DKOSPLAT-98):
    # un-ignoring a template that holds values would make them stageable.
    gitignore = rule_artifact(".gitignore", ensure_gitignore,
                              unignore_env_example=not env_example_held_values(project_root))
    plan.extend([gitignore, rule_artifact(".gitattributes", ensure_gitattributes), env_artifact(project_root, config)])
    plan.extend(mcp_artifact(project_root, agent, config=config) for agent in agents if agent in INTEGRATIONS)
    # CI remains opt-in. Existing files get a non-authorizing seeded inventory row.
    from dkify.configure_steps import CI_REL
    from dkify.scaffold.stack import render_ci
    if (project_root / CI_REL).exists():
        plan.append(Artifact(CI_REL, "seeded", lambda: render_ci((scaffold / "github-ci.yml").read_text(), project_root).encode(), "templates/scaffold/github-ci.yml"))

    # 6b. The build system. `common.mk` and `suites.mk` are dkify's — the registry macro and the
    #     two guards are exactly the kind of thing that should improve for every project at
    #     once. Per-pack `<slug>.mk` is deliberately NOT here: those files invite the pack to
    #     add its own targets, so refreshing one would delete them.
    from dkify.scaffold import makefiles

    make_src = templates_dir / makefiles.SCAFFOLD_MAKE_DIR
    project_name = config.get("name", project_root.name)
    if make_src.is_dir():
        for name in makefiles.GENERATED:
            src = make_src / name
            if not src.exists():
                continue
            plan.append(
                Artifact(
                    rel=f".dk/make/{name}",
                    kind="generated",
                    render=(
                        lambda s=src, n=project_name: makefiles.render(
                            s.read_text(), project_name=n
                        ).encode()
                    ),
                    source=f"templates/{makefiles.SCAFFOLD_MAKE_DIR}/{name}",
                )
            )
        # The root Makefile is ours only when we wrote it. A project that had its own before
        # dkify arrived keeps it — and stays out of the plan entirely, so it can never become
        # a conflict the operator has to dismiss on every upgrade.
        root_makefile = project_root / "Makefile"
        src = make_src / "Makefile"
        ours = not root_makefile.exists() or makefiles.MAKEFILE_MARKER in root_makefile.read_text()
        if src.exists() and ours:
            plan.append(
                Artifact(
                    rel="Makefile",
                    kind="generated",
                    render=(
                        lambda s=src, n=project_name: makefiles.render(
                            s.read_text(), project_name=n
                        ).encode()
                    ),
                    source=f"templates/{makefiles.SCAFFOLD_MAKE_DIR}/Makefile",
                )
            )

    for slug, enabled in (("plane", install_plane),):
        if enabled:
            plan.append(Artifact(f".dk/make/{slug}.mk", "seeded", lambda slug=slug: makefiles.pack_mk(slug, f".dk/{slug}", noun="vendored tree").encode(), "dkify.scaffold.makefiles:pack_mk"))

    # 6. The declared pipeline. SEEDED: a project adds a phase or changes an on_fail and
    #    regenerating over that would silently revert its own workflow.
    pipeline_src = templates_dir / "scaffold" / "pipelines" / "auto.yaml"
    if pipeline_src.exists():
        plan.append(
            _file_artifact(
                ".dk/pipelines/auto.yaml", pipeline_src, "seeded", templates_dir=templates_dir
            )
        )

    # 6a. The model alias map. SEEDED, not generated: a project retunes which concrete
    #     model each alias points at, and regenerating over that would silently move every
    #     routing decision back to the shipped default.
    plan.append(
        Artifact(
            rel=MODELS_REL,
            kind="seeded",
            render=lambda: seed("models").encode(),
            source="dkify.agents.models:DEFAULT_MODELS",
            refresh_untouched=MODELS_REL in REFRESH_UNTOUCHED_SEEDS,
            transform=lambda current: preview_writer(MODELS_REL, ensure_model_aliases, current),
        )
    )

    # Core bodies live in the wheel; project overrides are never generated.
    for spec in specs:
        # 6c. The command's reference bundle, when it has one. ONE COPY, agent-neutral,
        #     at a path every agent's spine can name identically — claude, codex and
        #     gemini could each carry their own inside a skill directory, but goose
        #     recipes, cursor and qwen are single files, and five copies of the same
        #     reference text is five things to keep in step.
        for filename, _content in spec.reference:
            plan.append(
                Artifact(
                    rel=f".dk/commands/{_cmds.REFERENCE_DIR}/{spec.name}/{filename}",
                    kind="generated",
                    render=(
                        lambda n=spec.name, f=filename: (
                            templates_dir / "commands" / _cmds.REFERENCE_DIR / n / f
                        ).read_bytes()
                    ),
                    source=f"templates/commands/{_cmds.REFERENCE_DIR}/{spec.name}/{filename}",
                )
            )

    # 7. Per-agent command surface — the headline. These are pure renders of
    #    `templates/commands/*.md`, and they are the files that could not be improved before.
    for agent_name in agents:
        integration_cls = INTEGRATIONS.get(agent_name)
        if integration_cls is None:
            continue
        integration = integration_cls()
        for spec in specs:
            cmd_path = integration.command_path(project_root, spec.name)
            plan.append(
                Artifact(
                    rel=str(cmd_path.relative_to(project_root)),
                    kind="generated",
                    render=(
                        lambda i=integration, s=spec: i.render_installed_command(
                            s.name, s.summary, (strip_frontmatter(projected_bodies[s.name])[1]
                                                if projected_bodies is not None else
                                                _resolved_body(project_root, s.name, templates_dir))
                        ).encode()
                    ),
                    source=f"templates/commands/{spec.name}.md",
                    agent=agent_name,
                )
            )

        # dk capabilities that are not `dk.*` pipeline commands but still belong to every agent.
        # `lessons-learned` shipped as a Claude skill and nowhere else; rendered here it reaches
        # codex as a SKILL.md, goose as a recipe, gemini/qwen as .toml, opencode as flat .md.
        from dkify.agents.base import SHARED_SKILLS

        for skill_name, description, body in SHARED_SKILLS:
            skill_path = integration.command_path(project_root, skill_name)
            plan.append(
                Artifact(
                    rel=str(skill_path.relative_to(project_root)),
                    kind="generated",
                    render=(
                        lambda i=integration, n=skill_name, d=description, b=body: (
                            i.render_command(n, d, b).encode()
                        )
                    ),
                    source=f"integrations.base:SHARED_SKILLS:{skill_name}",
                    agent=agent_name,
                )
            )

        # The context file — `GEMINI.md`, `QWEN.md`, `.goosehints` (and `CLAUDE.md` only when
        # `claude.context_file` asks for it). `AGENTS.md` is planned once, below, for everyone.
        #
        # MERGE, not generated, and that is the whole point. The file is co-owned: dkify owns
        # what is between the markers, the project owns everything else, and a project's notes
        # in its own context file are exactly the kind of content an "upgrade" must never eat.
        # Before this it was written once at `init` and never again, so every project's context
        # file described whatever dk looked like on the day it was created.
        context_rel = str(integration.context_file_path(project_root).relative_to(project_root))
        # A context file that is a symlink (`CLAUDE.md -> AGENTS.md`, say) is never written
        # through: the merge would land in its target and replace that file's block.
        if context_rel != "AGENTS.md" and not (project_root / context_rel).is_symlink():
            plan.append(
                Artifact(
                    rel=context_rel,
                    kind="merge",
                    render=lambda integration=integration: _context_merge(project_root, integration, config, agents=agents)(None),
                    merge=_context_merge(project_root, integration, config, agents=agents),
                    source="dkify.scaffold.context:render_generated_block",
                    agent=agent_name,
                )
            )

        # #299: CLAUDE.md is a thin, dkify-managed POINTER — `@AGENTS.md` between the markers
        # and nothing else of dkify's. AGENTS.md is the one complete file; the pointer is for
        # the Claude Code that does not read AGENTS.md (Bedrock/Vertex/Foundry, < 2.1.277, a
        # CLAUDE.md-only `/config`). The project's notes outside the markers are kept, a full
        # 2.x block becomes the pointer, and a deleted one comes back as the pointer only.
        # Skipped for a symlinked CLAUDE.md and when `claude.context_file: CLAUDE.md` renders
        # the full block there instead (above).
        if agent_name == "claude":
            from dkify.scaffold.context import (
                CLAUDE_MD_REL,
                claude_md_is_link,
                claude_md_wanted,
                pointer_merge,
            )

            if (
                not claude_md_wanted(project_root)
                and not claude_md_is_link(project_root)
                and not (project_root / "AGENTS.md").is_symlink()
            ):
                plan.append(
                    Artifact(
                        rel=CLAUDE_MD_REL,
                        kind="merge",
                        render=lambda: pointer_merge(None),
                        merge=pointer_merge,
                        source="dkify.scaffold.context:CLAUDE_POINTER_BLOCK",
                        agent="claude",
                    )
                )

        if agent_name == "claude":
            plan.extend(_claude_artifacts(project_root, config=config))

    # `AGENTS.md`, ALWAYS, and once — the one complete context file (#299).
    #
    # claude, codex, opencode and cursor all read it, so it is planned here rather than in
    # the per-agent loop above: several agents claiming one path used to mean several
    # artifacts for it, each narrowed to its own agent. `owners` defaults to every
    # configured agent, because nobody in particular owns it: the union view is the right
    # one for a file addressed to whoever turns up.
    # Never through a symlink (the one rule, `context.link_status`): a 2.x `AGENTS.md ->
    # CLAUDE.md` would otherwise have this block and CLAUDE.md's pointer fight over one file.
    if not (project_root / "AGENTS.md").is_symlink():
        plan.append(
            Artifact(
                rel="AGENTS.md",
                kind="merge",
                render=lambda: _agents_md_merge(project_root, config, agents=agents)(None),
                merge=_agents_md_merge(project_root, config, agents=agents),
                source="dkify.scaffold.context:render_generated_block",
            )
        )

    return plan


def _agents_md_merge(project_root: Path, config: dict, *, agents: Iterable[str]):
    """`_context_merge` for the canonical file, which has no owning agent.

    Same block, same splice, same refusal on a lone marker — the only difference is that
    `owners` is not narrowed to whoever writes this path.
    """
    from dkify.scaffold.context import (
        ContextBlockError,
        render_generated_block,
        resolve_pack_manifests,
        splice,
    )

    agent_list = list(agents)
    packs = list(config.get("packs") or [])
    project_name = config.get("name", project_root.name)

    def merge(current: bytes | None) -> bytes:
        block = render_generated_block(
            project_name,
            agent_list,
            resolve_pack_manifests(project_root, packs),
            config=config,
            project_root=project_root,
        )
        existing = current.decode() if current is not None else ""
        try:
            return splice(existing, block).encode()
        except ContextBlockError:
            return current if current is not None else block.encode()

    return merge


def _context_merge(project_root: Path, integration, config: dict, *, agents: Iterable[str]):
    """Fold a freshly built generated block into whatever the context file already says.

    REFUSES RATHER THAN RAISES. `splice` raises when it finds one marker of a pair, because a
    blind write there truncates the user's file. That refusal is right — but `refresh.apply`
    calls the merge function with nothing around it, so letting the exception out would abort a
    whole `dkify upgrade` over one hand-edited marker in one file, with every artifact after it
    unwritten. So we return the file unchanged: the upgrade continues, the file is not damaged,
    and `dkify check` reports the orphan marker with the fix.
    """
    from dkify.scaffold.context import (
        ContextBlockError,
        context_owners,
        render_generated_block,
        resolve_pack_manifests,
        splice,
    )

    agent_list = list(agents)
    packs = list(config.get("packs") or [])
    project_name = config.get("name", project_root.name)

    def merge(current: bytes | None) -> bytes:
        owners = context_owners(project_root, integration, agent_list)
        block = render_generated_block(
            project_name,
            agent_list,
            resolve_pack_manifests(project_root, packs),
            config=config,
            owners=owners or None,
            project_root=project_root,
        )
        existing = current.decode() if current is not None else ""
        try:
            return splice(existing, block).encode()
        except ContextBlockError:
            return current if current is not None else block.encode()

    return merge


def _claude_artifacts(project_root: Path, *, config: dict | None = None) -> list[Artifact]:
    """Claude's extras: the plan-before-edit hook is generated; settings.json merges.

    The lessons-learned skill used to live here too. It is now in the per-agent loop above
    (`base.SHARED_SKILLS`) — it was a dk capability filed under Claude, which is why five of six
    agents could not reach it.
    """
    from dkify.agents.claude import (
        CLAUDE_HOOK_SCRIPTS,
        _build_claude_settings,
    )
    from dkify.scaffold.upgrade import _merge_settings_json
    from dkify.scaffold.refresh import MergeRefused

    def merge_settings(current: bytes | None) -> bytes:
        target = _build_claude_settings(project_root, config=config)
        if current is None:
            return (json.dumps(target, indent=2) + "\n").encode()
        try:
            existing = json.loads(current.decode())
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise MergeRefused("invalid Claude settings JSON") from exc
        if not isinstance(existing, dict):
            raise MergeRefused("Claude settings must be a JSON object")
        from dkify.agents.claude import MESH_SESSION_START_HOOK
        mesh_hook = MESH_SESSION_START_HOOK["hooks"][0]
        if not any(
            hook == mesh_hook
            for group in target.get("hooks", {}).get("SessionStart", [])
            for hook in group.get("hooks", [])
        ):
            existing_hooks = existing.get("hooks")
            groups = existing_hooks.get("SessionStart", []) if isinstance(existing_hooks, dict) else []
            if isinstance(groups, list):
                for group in groups:
                    if (
                        isinstance(group, dict)
                        and set(group) == {"matcher", "hooks"}
                        and group.get("matcher") == MESH_SESSION_START_HOOK["matcher"]
                        and isinstance(group.get("hooks"), list)
                    ):
                        group["hooks"] = [
                            hook for hook in group["hooks"]
                            if hook != mesh_hook
                        ]
        merged, _ = _merge_settings_json(existing, target)
        return (json.dumps(merged, indent=2) + "\n").encode()

    # One entry per CLAUDE_HOOK_SCRIPTS row, so a hook added there reaches an existing
    # project without anyone remembering this list exists. `body=body` binds the loop value:
    # without it every lambda closes over the last row and all five files render identically.
    return [
        Artifact(
            rel=f".claude/hooks/{name}",
            kind="generated",
            render=lambda body=body: body.encode(),
            source=f"agents.claude:{const}",
            agent="claude",
            executable=True,
        )
        for name, const, body in CLAUDE_HOOK_SCRIPTS
    ] + [
        Artifact(
            rel=".claude/settings.json",
            kind="merge",
            render=lambda: (json.dumps(_build_claude_settings(project_root, config=config), sort_keys=True) + "\n").encode(),
            merge=merge_settings,
            source="integrations.claude:CLAUDE_SETTINGS",
            agent="claude",
        ),
    ]


def build_pack_plan(
    project_root: Path,
    slug: str,
    manifest: dict,
    templates_dir: Path,
    *,
    agents: Iterable[str],
) -> list[Artifact]:
    """Every file one pack owns. `owner` is `pack:<slug>` so `pack remove` can forget its rows."""
    from dkify.agents import INTEGRATIONS
    from dkify.packs import pack_dir

    name = manifest.get("name", slug)
    src = templates_dir / "packs" / name
    dest = pack_dir(project_root, manifest.get("slug", slug))
    if not src.is_dir():
        return []
    rel_dest = dest.relative_to(project_root)
    owner = f"pack:{slug}"
    plan: list[Artifact] = []

    # Content trees, in two classes.
    #
    # GENERATED — dkify's code and prose, refreshed when the template moves.
    # SEEDED    — a starting point the project then owns. `ledgers/` is hand-curated CSV whose
    #             whole provenance story is that a human typed it; `scenarios/` ships one
    #             worked example that is meant to be replaced. Refreshing either would delete
    #             the project's actual records, which is not an upgrade.
    #
    # `data/` and `secrets/` are in neither list: run state, outputs and tokens are the
    # project's, and writing there at all would be a data loss.
    for tree in ("ledgers", "scenarios"):
        tree_src = src / tree
        if not tree_src.is_dir():
            continue
        for f in sorted(tree_src.rglob("*")):
            if not f.is_file() or _is_junk(f):
                continue
            rel = f"{rel_dest}/{tree}/{f.relative_to(tree_src).as_posix()}"
            plan.append(_file_artifact(rel, f, "seeded", templates_dir=templates_dir, owner=owner))

    for tree in ("memory", "processes", "templates", "runtime", "design", "scripts"):
        tree_src = src / tree
        if not tree_src.is_dir():
            continue
        for f in sorted(tree_src.rglob("*")):
            if not f.is_file() or _is_junk(f):
                continue
            rel = f"{rel_dest}/{tree}/{f.relative_to(tree_src).as_posix()}"
            plan.append(
                _file_artifact(
                    rel,
                    f,
                    "generated",
                    templates_dir=templates_dir,
                    owner=owner,
                    executable=f.suffix == ".sh",
                )
            )

    # Top-level files the pack ships. `bootstrap.md` is dkify's prose and is refreshed; a
    # seed `facts.json` or a pack-local `.gitignore` is a starting point the project owns.
    for f in sorted(src.glob("*")):
        if not f.is_file() or f.name == "pack.yaml" or f.name.endswith(".example.yaml"):
            continue
        kind = "generated" if f.name == "bootstrap.md" else "seeded"
        plan.append(
            _file_artifact(
                f"{rel_dest}/{f.name}", f, kind, templates_dir=templates_dir, owner=owner
            )
        )

    # The pack's live config: seeded. It holds this project's bindings and figures.
    for example in sorted(src.glob("*.example.yaml")):
        target = example.name.replace(".example.yaml", ".yaml")
        plan.append(_file_artifact(f"{rel_dest}/{target}", example, "seeded", templates_dir=templates_dir, owner=owner))

    # The installed manifest, so `check`/`doctor` can read requirements without the templates.
    def render_manifest() -> bytes:
        from dkify.packs import _dkify_version

        data = dict(manifest)
        data["installed_from"] = _dkify_version()
        return yaml.dump(data, default_flow_style=False, sort_keys=False).encode()

    plan.append(
        Artifact(
            rel=f"{rel_dest}/pack.yaml",
            kind="generated",
            render=render_manifest,
            source=f"templates/packs/{name}/pack.yaml",
            owner=owner,
        )
    )

    # Pack registrations are seeds too; refresh respects their deletion tombstones.
    from dkify.scaffold import makefiles
    runtime = src / "runtime"
    if runtime.is_dir() and (project_root / ".dk/make/common.mk").is_file():
        plan.append(Artifact(f".dk/make/{slug}.mk", "seeded",
                             lambda: makefiles.pack_mk(slug, f"{rel_dest}/runtime",
                                 (manifest.get("requires") or {}).get("services") or [],
                                 has_tests=(runtime / "tests").is_dir()).encode(),
                             "dkify.scaffold.makefiles:pack_mk", owner=owner))

    # The pack's command surface, per agent.
    cmd_dir = src / "commands"
    if cmd_dir.is_dir():
        for agent_name in agents:
            integration_cls = INTEGRATIONS.get(agent_name)
            if integration_cls is None:
                continue
            integration = integration_cls()
            for entry in manifest.get("commands") or []:
                cmd_name = entry["name"] if isinstance(entry, dict) else entry
                description = entry.get("description", "") if isinstance(entry, dict) else ""
                template_file = cmd_dir / f"{cmd_name}.md"
                if not template_file.exists():
                    continue
                cmd_path = integration.command_path(project_root, cmd_name)
                plan.append(
                    Artifact(
                        rel=str(cmd_path.relative_to(project_root)),
                        kind="generated",
                        render=(
                            lambda i=integration, n=cmd_name, d=description, t=template_file: (
                                i.render_command(n, d, t.read_text()).encode()
                            )
                        ),
                        source=f"templates/packs/{name}/commands/{cmd_name}.md",
                        owner=owner,
                        agent=agent_name,
                    )
                )

    return plan


_JUNK_PARTS = {"__pycache__", ".venv", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def _is_junk(path: Path) -> bool:
    return path.suffix == ".pyc" or any(
        p in _JUNK_PARTS or p.endswith(".egg-info") for p in path.parts
    )

# Intentional project-owned files outside generated inventory. [NOLOG]
PROJECT_OWNED_UNMANIFESTED = {".dk/config.yaml", ".dk/manifest.json"}


def _resolved_body(root: Path, name: str, templates_dir: Path) -> str:
    from dkify.command_bodies import body
    from dkify.commands import strip_frontmatter
    return strip_frontmatter(body(root, name, templates_dir=templates_dir).text)[1]
