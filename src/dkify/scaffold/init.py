"""dkify init — Initialize a DK project."""

import os
import shutil
import stat
import subprocess
from importlib import resources
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.table import Table

from dkify import commands
from dkify.agents import INTEGRATIONS
# The telemetry consent block's defaults are stated once, in `dkify.config`, and
# consumed by `consent.py`, `init` and `upgrade` alike — a scaffolded block and
# the gate's in-memory defaults can never drift (see `default_telemetry_block`).
from dkify.config import default_store_block, default_telemetry_block, init_execution_block
# One list of mesh modes, declared with the schema that validates `mesh.mode`.
from dkify.config.registry import MESH_MODES as VALID_MESH_MODES
from dkify.jev import default_jev_block
# Shipped mesh defaults live in `dkify.mesh` and are imported, never restated. `mesh_config()`
# defaults every key it reads, so a config that omits them behaves identically — but the whole
# point of writing them into the scaffolded `mesh:` block is discoverability, and a block that
# advertised a *different* default from the one the code applies would be worse than silence.
# `dkify.mesh` imports nothing from `dkify`, so this cannot cycle.
from dkify.mesh import DEFAULT_GH_REMOTE, DEFAULT_HANDOFF_EXPIRY_DAYS

console = Console()

# Command template metadata: (name, description)

VALID_DISTRIBUTOR_MODES = ("off", "on")

# Scaffold files routed into .dk/ root (alongside config.yaml). These ride
# along with init/upgrade and are skipped if absent in the templates dir.
#: Copied to `.dk/` only when the distributor is switched on — their presence is what
#: `dkify check` reads as "the distributor is configured".
#:
#: `gates.yaml` is NOT here any more. It gates `dkify implement` on every project, not
#: only on one with a model dispatcher configured, and its own header always claimed as
#: much. It is copied unconditionally below.
SCAFFOLD_TO_DK_ROOT = {
    "distributor.yaml",
    "prices.yaml",
}

#: Copied to `.dk/` always.
SCAFFOLD_TO_DK_ROOT_ALWAYS = {
    "gates.yaml",
    "tags.yaml",
}

# distributor.md memory file routed into .dk/memory/distributor.md.
DISTRIBUTOR_MEMORY_FILE = "distributor-readme.md"

# Source directory (relative to templates_dir) that holds the vendored dkd
# Python sub-package. Copied verbatim to <project>/.dk/distributor/ when
# distributor mode is on.
SCAFFOLD_DISTRIBUTOR_DIR = "scaffold-distributor"

# Source directory (relative to templates_dir) that holds the vendored dkplane
# Python package (Plane REST client + sync engine). Copied verbatim to
# <project>/.dk/plane/ when the Plane orchestrator is enabled.
SCAFFOLD_ORCHESTRATE_DIR = "scaffold-orchestrate"

# Plane scaffold assets that live in templates/scaffold/ but are routed to
# Plane-specific subdirs (and only when plane is enabled). Skipped by the generic
# scaffold copy loop so they never land in non-Plane projects or the .dk/ root.
PLANE_SCAFFOLD_ASSETS = {
    "plane-lifecycle-template.yaml",  # -> .dk/templates/
    "example-populate.yaml",          # -> .dk/integrations/plane/
}

# Scaffold file routing. Shared with `dkify upgrade`.
SCAFFOLD_TO_TEMPLATES = {
    "spec-template.md",
    "plan-template.md",
    "tasks-template.md",
    "constitution-template.md",
    "checklist-template.md",
    "agent-file-template.md",
    "contract-api-template.md",
    "contract-webhook-template.md",
    "contract-schema-template.md",
    "bug-report-template.md",
    "spec-context-template.md",
    "stage-status-template.md",
    "example-stage-status.md",
    "gate-vocabulary.md",
}
SCAFFOLD_TO_MEMORY = {
    "tags.md",
    "decisions.md",
    "stack.md",
    "principles.md",
    "lessons.md",
    "attribution.md",
    "mesh.md",
    "plane.md",
    "issue-label-system.md",
}

#: Scaffold files routed to a specific subdir with a renamed destination.
#: Maps source filename -> (subdir, destination filename). Referenced by the copy loop
#: below (Step 3) AND by the `init --force` backup surface (`_force_overwrite_surface`),
#: so it lives at module level like the other SCAFFOLD maps instead of in `init_command`.
SCAFFOLD_TO_SUBDIR = {
    "plans-README.md": ("plans", "README.md"),
    "bugs-README.md": ("bugs", "README.md"),
}


def default_plane_block(*, enabled: bool = False, agent: str | None = None,
                        model: str | None = None) -> dict:
    """Build the canonical `plane:` config block.

    Single source of truth shared by `dkify init` and `dkify upgrade` so the two
    paths never drift. Ships dormant (`enabled=False`) by default; the dk-plane /
    dk-business / dk-bind commands self-gate until the user flips `enabled`, fills
    `.dk/plane-bindings.yaml`, and bootstraps the vendored client at `.dk/plane/`.
    """
    return {
        "enabled": enabled,
        "orchestrator": "_dk-orchestrate",
        "bindings_path": ".dk/plane-bindings.yaml",
        "map_path": ".dk/integrations/plane/map.yaml",
        "base_url": "https://api.plane.so/",
        "auth_mode": "api_key",
        "api_key_env": "PLANE_API_KEY",
        "client_path": ".dk/plane/plane-cli",
        "rate_limit_per_min": 60,
        "per_page": 100,
        "labels": {
            "ready": "dk:ready",
            "in_flight": "dk:in-flight",
            "review": "dk:review",
            "blocked": "dk:blocked",
            "delivered": "dk:delivered",
            "hold": "dk:hold",
        },
        "state_map": {
            "in_progress": "In Progress",
            "review": "In Review",
            "review_label_fallback": True,
        },
        "feature_maps_to": "epic",
        "stage_maps_to": "cycle",
        "profiles": {},
        "populate": {
            "default_manifest": ".dk/integrations/plane/example-populate.yaml",
        },
        "lifecycle": {
            "template": ".dk/templates/plane-lifecycle-template.yaml",
            "stages": ["Initiation", "Validation", "Delivery", "Handoff"],
        },
        "overview": {
            "content_dir": "_discovery/overview",
        },
        "driver": {"agent": agent, "model": model},
        "max_budget_usd": 10,
        "max_concurrent": 2,
        "distribute": "auto",
        "poll_interval_s": 300,
        "autonomy": "branch-pr",
    }


def _find_templates_dir() -> Path:
    """Find the templates directory, checking multiple locations.

    The explicit override is checked FIRST, and that ordering is load-bearing. It used to come
    second, behind the repo tree — which meant that inside this checkout (the only place the
    repo tree exists) `DK_TEMPLATES_DIR` was dead. Nothing could point the CLI at a mutated
    template tree, so no test could ask the one question that matters for `dkify upgrade`:
    "when a template changes, does the change reach an existing project?" A knob that is
    ignored exactly where it would be used is worse than no knob — it reads as supported.
    """
    # 1. Explicit override.
    override = os.environ.get("DK_TEMPLATES_DIR")
    if override and Path(override).is_dir():
        return Path(override)

    # 2. Relative to this file (development / editable install — repo tree wins over the wheel).
    #    Walk up rather than counting directories. The depth from this module to the repo root
    #    is not a stable fact: this file moved from `src/dk_cli/init.py` to
    #    `src/dkify/scaffold/init.py` in v1.0, and a hardcoded `.parent.parent.parent` silently
    #    resolved to `src/templates` — a directory that does not exist, so the override-less
    #    dev path fell through to the wheel copy and every template edit stopped reaching tests.
    #    The marker is `templates/commands`, which only the real tree has.
    for ancestor in Path(__file__).resolve().parents:
        candidate = ancestor / "templates"
        if (candidate / "commands").is_dir():
            return candidate

    # 3. Packaged data: templates ship inside the dkify package
    #    (see pyproject [tool.hatch.build.targets.wheel.force-include]).
    try:
        pkg_templates = Path(str(resources.files("dkify"))) / "templates"
        if pkg_templates.is_dir():
            return pkg_templates
    except (ModuleNotFoundError, TypeError):
        pass

    raise FileNotFoundError(
        "Cannot find dk templates directory. "
        "Set DK_TEMPLATES_DIR environment variable or reinstall dkify."
    )


# What a dk project must never stage. Each line is matched against the existing .gitignore
# before being appended, so this is safe to re-run and safe to grow.
#
# TWO LEAKS THIS LIST WAS WRITTEN TO CLOSE, both found by diffing a real deployment against
# what the generator actually emits:
#
#   1. NOTHING covered the nested pack layout. Every pack rule was `.dk-*/`-shaped, from back
#      when a pack was a sibling of `.dk/`. Packs have resolved from `.dk/packs/<slug>/` since
#      the layout moved (see `pack.pack_dir`), so a project on the current layout had its pack
#      `data/` and `secrets/` fully stageable — `git add -A` would take a Plaid access token,
#      a QBO refresh token and a pack's SQLite store in one go.
#   2. `secrets/` was absent for BOTH layouts. Not an oversight in the migration — it was never
#      there. `templates/packs/cf/secrets/` ships in the scaffold and is where the token file
#      lands, so this list was one `dkify init --packs cf` away from a committed credential
#      from the day packs were introduced.
#
# `.env.*` rather than just `.env.local`, because `.env.local` alone does not cover
# `.env.local.bak-20260810`, which is what an editor, a migration script or a careful human
# writes before touching a credentials file. It deliberately does not match `.envrc` — direnv
# files are commonly committed.
GITIGNORE_ENTRIES: list[str] = [
    "\n# DK - local state files",
    ".dk/debug-e2e-state.json",
    ".dk/debug-sweep-state.json",
    ".dk/debug-sweep-config.json",
    ".dk/specs/*/swarm-state.json",
    ".dk/specs/*/auto-decisions.json",
    ".dk/distributor/.venv/",
    ".dk/distributor/.mypy_cache/",
    ".dk/distributor/.pytest_cache/",
    ".dk/distributor/.ruff_cache/",
    ".dk/distributor/**/__pycache__/",
    # `.dk/telemetry/` — the exporter's local artifacts: the outbox queue
    # (`.dk/telemetry/outbox/`), the append-only sent journal (`sent.jsonl`) and the
    # per-run records. All are local-only and must never be staged (FR-015's sibling:
    # the *artifacts* are local-only, just like the credentials they never contain).
    ".dk/telemetry/",
    # The run ledger. Records are per-machine and per-invocation, transcripts hold
    # captured tool output, and the directory grows without bound — none of which belongs
    # in a diff. `.dk/runs/index.jsonl` is derived from the records, so it goes too.
    ".dk/runs/",
    # Per-repo sqlite store (WAL sidecars included). Schema is tracked under
    # `.dk/store/schema.sql`; the database itself is local state.
    ".dk/dkify.sqlite",
    ".dk/dkify.sqlite-wal",
    ".dk/dkify.sqlite-shm",
    # Machine-specific by construction: every entry is an ABSOLUTE recipe path, written
    # so the block can be pasted into ~/.config/goose/config.yaml verbatim. Committing it
    # means the next clone inherits another machine's paths — which is precisely the
    # DK001 finding ("N absolute path(s) point at a different checkout"), and `upgrade`
    # rewriting it then makes the tree dirty on that machine, so it ping-pongs forever.
    # Observed in dkify's own repo, holding /home/nick/... paths on a macOS checkout.
    ".goose/slash-commands.yaml",
    # Claude Code's `/loop` lock. Untracked, it fails dkd's clean-tree check before a walk.
    ".claude/scheduled_tasks.lock",
    "\n# DK - credentials. `.env.*` covers the backup shapes (.env.local.bak-<date>);",
    "# it does not match .envrc, which is commonly committed.",
    ".env",
    ".env.*",
    "\n# DK - the shared interpreter. Named explicitly: `python -m venv` happens to drop a",
    "# .gitignore containing `*` inside it, but `virtualenv` and older Pythons do not, and",
    "# a few hundred MB of site-packages would then be staged by the next `git add -A`.",
    ".dk/.venv/",
    "# setup-runtime.sh installs the project editable into that venv; setuptools then drops",
    "# <pkg>.egg-info/ in the tree, and an untracked one makes `dkify implement` refuse to start.",
    "*.egg-info/",
    ".dk/runtime-base/**/__pycache__/",
    ".dk/runtime-base/**/.venv/",
    "\n# DK - packs, nested layout (.dk/packs/<slug>/)",
    ".dk/packs/*/runtime/**/__pycache__/",
    ".dk/packs/*/runtime/**/.venv/",
    ".dk/packs/*/data/",
    ".dk/packs/*/secrets/",
    "\n# DK - packs, sibling layout (.dk-<slug>/). Kept for projects on the older layout,",
    "# and for half-migrated ones: a pack left behind by a partial move must not become",
    "# visible just because the rules that covered it were tidied away.",
    ".dk-*/runtime/**/__pycache__/",
    ".dk-*/runtime/**/.venv/",
    ".dk-*/data/",
    ".dk-*/secrets/",
]


def _record_initial_manifest(
    project_root: Path,
    config: dict,
    templates_dir: Path,
    agents: list[str],
    install_distributor: bool,
    extras: dict[str, list[str]] | None = None,
) -> None:
    """Hash everything the core plan owns and write `.dk/manifest.json`. Best-effort.

    `extras` is each agent's `scaffold_extras` output, recorded the way `upgrade` records it
    (`upgrade._record_extra`). Left out, a fresh goose project's first `upgrade --check`
    reported its own three goose files as pending writes (#297): true of the manifest, and
    noise to anyone who had just run `init`.

    Wrapped broadly on purpose: bookkeeping must never be the reason a scaffold fails. A
    project without a manifest still works — `upgrade` rebuilds it on the next run — so the
    worst case of a failure here is one deferred write, not a broken project.
    """
    try:
        from dkify import __version__
        from dkify.scaffold import manifest as mf
        from dkify.scaffold.artifacts import build_core_plan

        plan = build_core_plan(
            project_root,
            config,
            templates_dir,
            agents=agents,
            install_distributor=install_distributor,
        )
        # LOAD, don't create. `scaffold_pack` runs earlier in init and records the pack's own
        # rows; starting from a fresh Manifest here silently dropped every one of them, so
        # `dkify pack refresh` had no history for any pack file and could never refresh one.
        m = mf.load(project_root)
        if m.state in ("future", "corrupt"):
            return
        m.state = "ok"
        for art in plan:
            sha = mf.sha256_file(project_root / art.rel)
            if sha is None:
                continue
            m.entries[art.rel] = mf.Entry(
                sha256=None if art.volatile else sha,
                cls=art.kind,  # type: ignore[arg-type]
                source=art.source,
                owner=art.owner,
                agent=art.agent,
                version=__version__,
                volatile=art.volatile,
            )
        from dkify.scaffold.upgrade import _record_extra

        for agent_name, paths in (extras or {}).items():
            integration = INTEGRATIONS[agent_name]()
            volatile = integration.volatile_extras()
            for rel in paths:
                _record_extra(m, project_root, rel, agent=agent_name, volatile=rel in volatile)
        mf.save(project_root, m, dkify_version=__version__)
    except Exception:  # pragma: no cover — never fail an init over bookkeeping
        pass


def ensure_gitignore(project_root: Path) -> list[str]:
    """Append any missing `GITIGNORE_ENTRIES` to the project's .gitignore. Returns what it added.

    Idempotent, append-only, and never reorders or removes what is already there — a
    .gitignore is user-owned, and the one thing worse than a missing rule is a tool that
    drops the rule somebody added by hand.
    """
    gitignore = project_root / ".gitignore"
    existing = gitignore.read_text() if gitignore.exists() else ""
    # Match on whitespace-split TOKENS, not substrings. The old check was `entry not in text`,
    # which reports `.env` as already present the moment `.env.local` appears anywhere in the
    # file — a rule silently skipped because a longer rule contains it.
    present = set(existing.split())

    out: list[str] = []
    pending: list[str] = []  # comment/blank lines awaiting a rule that actually gets written
    added: list[str] = []
    for entry in GITIGNORE_ENTRIES:
        stripped = entry.strip()
        if not stripped or stripped.startswith("#"):
            pending.append(entry)
            continue
        if stripped in present:
            continue  # keep `pending` — the heading still belongs to the next missing rule
        out.extend(pending)
        pending.clear()
        out.append(entry)
        added.append(stripped)

    if not out:
        return []
    with open(gitignore, "a") as f:
        f.write("\n".join(out) + "\n")
    return added


#: Files `GITIGNORE_ENTRIES` ignores because every machine writes its own copy, which a
#: project scaffolded before the rule may already have committed. An ignore rule has no
#: effect on a tracked file, so such a project never converges: rehome rewrites the file
#: for this machine, the tree goes dirty, and committing it hands the next machine DK001
#: (#452). `.env.local` is not here: it is a secret, not a per-machine artifact, and DK022
#: already reports it with a "rotate what it held" remedy that untracking alone is not.
MACHINE_LOCAL_PATHS: tuple[str, ...] = (".goose/slash-commands.yaml",)


def tracked_machine_local(project_root: Path) -> list[str]:
    """The `MACHINE_LOCAL_PATHS` git is tracking here. Empty outside a git work tree."""
    if not shutil.which("git"):
        return []
    return [
        rel for rel in MACHINE_LOCAL_PATHS
        if subprocess.run(["git", "ls-files", "--error-unmatch", "--", rel],
                          cwd=project_root, capture_output=True, check=False).returncode == 0
    ]


def untrack_machine_local(project_root: Path) -> tuple[list[str], list[str]]:
    """`git rm --cached` each tracked `MACHINE_LOCAL_PATHS` file. Returns (untracked, failed).

    `--cached` only: the working-tree copy is this machine's and stays exactly where it is.
    The removal is staged, not committed — committing is the operator's call, and the
    upgrade summary tells them so. A path git refuses to untrack (e.g. staged content that
    differs from both HEAD and the file) is returned in `failed` with git's reason.
    """
    done: list[str] = []
    failed: list[str] = []
    for rel in tracked_machine_local(project_root):
        r = subprocess.run(["git", "rm", "--cached", "--quiet", "--", rel],
                           cwd=project_root, capture_output=True, text=True, check=False)
        if r.returncode == 0:
            done.append(rel)
        else:
            failed.append(f"{rel}: {(r.stderr or r.stdout).strip()}")
    return done, failed


#: Merge rules the scaffold appends to `.gitattributes` (see `ensure_gitattributes`).
#:
#: `blockers.md` is an append-only log, and two writers append to it concurrently: a task's
#: agent in its worktree, and the engine in the main tree (#305). Both append after the
#: same last line, so a plain three-way merge conflicts on every such pair — DK-OS-v3 had a
#: green task reported as "did not land" over exactly that. Git's built-in `union` driver
#: keeps both sides' lines, on a merge and on a rebase alike, which is what a log wants.
#:
#: `context.md` and `changelog.md` are the other two notes an agent appends to (#384). Every
#: lane of a swarm wave branches from the same tip and appends its note after the same last
#: line, so the second lane to merge conflicted on context.md on every parallel wave. The
#: engine's own writes to them are a marked section rewritten in place on the main branch
#: (`clarification.project_memory`), never concurrently with a lane, so union never meets
#: two versions of that section.
GITATTRIBUTES_ENTRIES: list[str] = [
    "\n# DK - append-only pipeline logs: keep both sides' lines on merge",
    ".dk/specs/*/memory/blockers.md merge=union",
    ".dk/specs/*/memory/context.md merge=union",
    ".dk/specs/*/memory/changelog.md merge=union",
]


def ensure_gitattributes(project_root: Path) -> list[str]:
    """Append any missing `GITATTRIBUTES_ENTRIES` to `.gitattributes`. Returns what it added.

    The `ensure_gitignore` contract: idempotent, append-only, never reorders or removes a
    line. Keyed on the PATTERN (the first token), not the whole line — attributes on a later
    line win, so if the user already says something about this pattern (`-merge`, a custom
    driver), appending ours would silently override theirs. Their line stands.
    """
    path = project_root / ".gitattributes"
    existing = path.read_text() if path.exists() else ""
    patterns = {line.split()[0] for line in existing.splitlines()
                if line.strip() and not line.lstrip().startswith("#")}
    # A header already written by an earlier run heads the rules it added then; a rule
    # added later under it must not repeat it (an upgrade from the blockers-only file).
    comments = {line.strip() for line in existing.splitlines() if line.lstrip().startswith("#")}

    out: list[str] = []
    pending: list[str] = []
    added: list[str] = []
    for entry in GITATTRIBUTES_ENTRIES:
        stripped = entry.strip()
        if not stripped or stripped.startswith("#"):
            if stripped not in comments:
                pending.append(entry)
            continue
        if stripped.split()[0] in patterns:
            continue
        out.extend(pending)
        pending.clear()
        out.append(entry)
        added.append(stripped)

    if not out:
        return []
    prefix = "\n" if existing and not existing.endswith("\n") else ""
    if not existing:
        out[0] = out[0].lstrip("\n")
    with open(path, "a") as f:
        f.write(prefix + "\n".join(out) + "\n")
    return added


def _read_template(templates_dir: Path, command_name: str) -> str:
    """Read a command template file."""
    template_path = templates_dir / "commands" / f"{command_name}.md"
    if not template_path.exists():
        raise FileNotFoundError(f"Template not found: {template_path}")
    return template_path.read_text()


#: Directory names never backed up by `init --force` — regenerated tool state, not project
#: content. `.venv`/caches mirror `manifest.TREE_IGNORE` plus the pytest/ruff caches; the
#: rest are dkify-maintained dirs a foreign `.dk/` could also carry.
_BACKUP_SKIP_PARTS = frozenset({
    ".upgrade-backup",
    ".venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
})
#: First-level names under `.dk/` that are machine-local state dkify regenerates and
#: gitignores (see `GITIGNORE_ENTRIES`) — the run ledger grows without bound and the
#: telemetry outbox is the exporter's own durable store; snapshotting either would copy
#: gigabytes of state no re-init ever destroys.
_BACKUP_SKIP_DK_ROOT = frozenset({"runs", "telemetry"})


def _is_backup_skipped(rel: str) -> bool:
    """Should a file under `.dk/` be left out of the `--force` snapshot entirely?

    True for cache/venv junk, dkify's own previous backups, dkify's bookkeeping
    (the manifest — rewritten by every init/upgrade, so its old bytes are stale by
    definition), and dkify-maintained machine state (the run ledger, the telemetry
    outbox). These are regenerated and gitignored by dkify's own rules, so listing them
    as "non-scaffold, backed up" would be noise — and for the ledger/outbox, gigabytes
    of pointless copying on every re-init.
    """
    if rel.endswith(".pyc") or rel == ".dk/manifest.json":
        return True
    parts = Path(rel).parts
    if any(p in _BACKUP_SKIP_PARTS for p in parts):
        return True
    return len(parts) > 1 and parts[0] == ".dk" and parts[1] in _BACKUP_SKIP_DK_ROOT


def _force_overwrite_surface(
    templates_dir: Path,
    *,
    profile: str,
    distributor_on: bool,
    plane_on: bool,
) -> tuple[set[str], tuple[str, ...]]:
    """Paths under `.dk/` that `init --force` replaces or deletes unconditionally.

    Returns ``(exact_rel_paths, dir_prefixes)`` — the destinations the copy loops and the
    vendored-tree rebuilds write to no matter what, expressed as exact file paths plus the
    two trees init re-vendors wholesale (`.dk/distributor/`, `.dk/plane/`), where ANY
    existing file is replaced. Files init only writes when missing (`.dk/models.yaml`,
    `.dk/pipelines/auto.yaml`, `.dk/debug-sweep-config.json`, `.dk/make/*`, pack installs)
    are deliberately absent: an existing one is left alone, so calling it "overwritten"
    would be a lie.

    Drives the "will be replaced by the scaffold" marker printed before the first write
    (FR-002). Kept in lockstep with the copy loops in `init_command` — same routing maps,
    same template scan — so the announcement cannot drift from what the run does.
    """
    dests: set[str] = {".dk/config.yaml"}

    from dkify.scaffold.artifacts import script_files

    for _src, rel, _executable in script_files(templates_dir):
        dests.add(rel)

    scaffold_src = templates_dir / "scaffold"
    if scaffold_src.is_dir():
        for sf in scaffold_src.iterdir():
            if not sf.is_file():
                continue
            # Same skip rules as the copy loop: distributor-scaffold files only land in
            # opted-in projects, and the plane assets route into their own branch.
            if sf.name in SCAFFOLD_TO_DK_ROOT and not distributor_on:
                continue
            if sf.name == DISTRIBUTOR_MEMORY_FILE and not distributor_on:
                continue
            if sf.name in PLANE_SCAFFOLD_ASSETS:
                if not plane_on:
                    continue
                if sf.name == "plane-lifecycle-template.yaml":
                    dests.add(".dk/templates/plane-lifecycle-template.yaml")
                else:  # example-populate.yaml
                    dests.add(".dk/integrations/plane/example-populate.yaml")
                continue
            if sf.name in SCAFFOLD_TO_TEMPLATES:
                dests.add(f".dk/templates/{sf.name}")
            elif sf.name in SCAFFOLD_TO_MEMORY:
                dests.add(f".dk/memory/{sf.name}")
            elif sf.name == DISTRIBUTOR_MEMORY_FILE:
                dests.add(".dk/memory/distributor.md")
            elif sf.name in SCAFFOLD_TO_DK_ROOT or sf.name in SCAFFOLD_TO_DK_ROOT_ALWAYS:
                dests.add(f".dk/{sf.name}")
            elif sf.name in SCAFFOLD_TO_SUBDIR:
                subdir, destname = SCAFFOLD_TO_SUBDIR[sf.name]
                dests.add(f".dk/{subdir}/{destname}")
            else:
                dests.add(f".dk/{sf.name}")

    # Brand asset + the debug config templates. The LIVING debug-sweep-config.json is a
    # bootstrap: written once when missing, never overwritten — its users edit it.
    dests.add(".dk/dk-blk.png")
    dests.add(".dk/debug-e2e-config.template.json")
    dests.add(".dk/debug-sweep-config.template.json")

    # The canonical command bodies + their reference bundle — init rewrites these every run.
    specs = commands.resolve(commands.load_catalog(templates_dir), profile, {})
    for spec in specs:
        dests.add(f".dk/commands/{spec.name}.md")
        for filename, _content in spec.reference:
            dests.add(f".dk/commands/{commands.REFERENCE_DIR}/{spec.name}/{filename}")

    prefixes: list[str] = []
    if distributor_on:
        prefixes.append(".dk/distributor/")
    if plane_on:
        prefixes.append(".dk/plane/")
    return dests, tuple(prefixes)


def _vendored_tree_owned(templates_dir: Path, tree: str, project_root: Path) -> bool:
    """Is one of the vendored trees on disk byte-identical to what this dkify ships?

    Used by the `--force` snapshot to keep re-inits over an own, untouched project quiet:
    a pristine tree is replaced by identical bytes, so backing it up would be ceremony.
    The moment the tree diverges — a template file edited, or an orphan added — the whole
    tree counts as user-owned again: `init --force` rmtree's it, so every file in it is at
    risk (SC-002). Same judgment the upgrade path encodes as `VendoredTreeDivergence`.
    """
    from dkify.packs import VENDORED_TREES, _tree_differs, vendored_orphans

    template_rel, dst_rel = VENDORED_TREES[tree]
    src = templates_dir / template_rel
    dst = project_root / dst_rel
    if not src.is_dir() or not dst.is_dir():
        return False
    return not _tree_differs(src, dst) and not vendored_orphans(tree, project_root, templates_dir)


def _backup_foreign_dk(
    project_root: Path,
    dk_dir: Path,
    templates_dir: Path,
    *,
    profile: str,
    distributor_on: bool,
    plane_on: bool,
) -> tuple[Path | None, list[str], list[str]]:
    """Snapshot every non-scaffold file under an existing `.dk/` before `init --force` writes.

    FR-002/SC-002 live here. The copies are made before the caller's first write, so no
    non-scaffold file can be replaced or deleted without a backup already on disk. The
    returned ``backed_up`` list is the FR-002 listing (project-root-relative paths), and
    ``overwritten`` is the subset of it that the scaffold will actually replace or delete.

    "Non-scaffold" means dkify cannot prove the file is its own output: no manifest row,
    a row whose recorded hash does not match the bytes on disk, or no manifest at all — a
    foreign `.dk/` therefore backs up everything, which is exactly the state SC-002 exists
    to contain. Two more proofs count as owned: a manifest row on an unmodified vendored
    tree (merkle), and a vendored tree that is byte-identical to the shipped template (so
    a diverged tree — a user's additions inside `.dk/distributor/` — is backed up whole
    before the re-vendor's rmtree deletes it).

    ``backup_dir`` follows the `upgrade --force` numbering contract: the first free `NNN`
    under `.dk/.upgrade-backup/`, with each file copied to the same project-relative path
    beneath it. Returns ``(None, [], [])`` when every existing file is provably dkify's
    (a re-init of an untouched project snapshots only the few unrecorded files — the
    config, the subdir READMEs — and nothing else).

    Machine-state dirs (venvs, caches, the run ledger, telemetry) are excluded via
    `_is_backup_skipped` — regenerated and gitignored, never project content.
    """
    from dkify.scaffold import manifest as mf

    m = mf.load(project_root)
    # Absent, corrupt or future manifests prove nothing: every file is user-owned.
    unmodified_trees: set[str] = set()
    if m.state == "ok":
        unmodified_trees = {
            rel.rstrip("/") + "/"
            for rel, e in m.entries.items()
            if e.tree and mf.is_unmodified(m, project_root, rel)
        }

    surface, prefixes = _force_overwrite_surface(
        templates_dir,
        profile=profile,
        distributor_on=distributor_on,
        plane_on=plane_on,
    )

    # A vendored tree that is byte-identical to the shipped template is dkify's own output
    # — the re-vendor replaces it with the same bytes. A divergent one is user-owned whole:
    # the rmtree that follows deletes everything under it, so every file needs a backup.
    pristine_trees: set[str] = set()
    for tree, prefix in (("distributor", ".dk/distributor/"), ("plane", ".dk/plane/")):
        if (distributor_on if tree == "distributor" else plane_on) and _vendored_tree_owned(
            templates_dir, tree, project_root
        ):
            pristine_trees.add(prefix)

    backed_up: list[str] = []
    overwritten: list[str] = []
    for path in sorted(dk_dir.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(project_root).as_posix()
        if _is_backup_skipped(rel):
            continue
        owned = rel in m.entries and mf.is_unmodified(m, project_root, rel)
        if owned or any(rel.startswith(p) for p in unmodified_trees):
            continue
        if any(rel.startswith(p) for p in pristine_trees):
            continue
        backed_up.append(rel)
        if rel in surface or any(rel.startswith(p) for p in prefixes):
            overwritten.append(rel)

    if not backed_up:
        return None, [], []

    n = 0
    while (dk_dir / ".upgrade-backup" / f"{n:03d}").exists():
        n += 1
    backup_dir = dk_dir / ".upgrade-backup" / f"{n:03d}"
    for rel in backed_up:
        dest = backup_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project_root / rel, dest)
    return backup_dir, backed_up, overwritten


def init_command(
    name: str = typer.Argument(help="Project name"),
    ai: str = typer.Option("claude", "--ai", "-a", help="AI agent(s), comma-separated: claude,codex,gemini,goose,opencode,qwen"),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing .dk/ directory"),
    no_git: bool = typer.Option(False, "--no-git", help="Skip git initialization"),
    branch_numbering: str = typer.Option("sequential", "--branch-numbering", help="Branch numbering: sequential or timestamp"),
    mesh_mode: str = typer.Option("off", "--mesh-mode", help="Mesh mode: off | on-local | on-git | on-http | on-sqlite | on-gh-default | on-gh-custom. Default is off; enable later with `dkify mesh init` + `dkify mesh enroll`."),
    mesh_tag: str = typer.Option("default", "--mesh-tag", help="Mesh tag (path-prefix scope for multi-team coordinator repos)"),
    mesh_remote: str = typer.Option("", "--mesh-remote", help="Git remote URL for on-gh-custom mode"),
    mesh_stale_days: int = typer.Option(7, "--mesh-stale-days", help="Days before a peer status is considered stale"),
    mesh_default_remote: str = typer.Option("", "--mesh-default-remote", help=f"Coordinator repo `on-gh-default` clones. Empty means the shipped one ({DEFAULT_GH_REMOTE})."),
    # Read-only is a FLAG, not a fifth mesh mode — `VALID_MESH_MODES` stays four long. It
    # composes with any mode: a project can be on-gh-default *and* silent. Making it a mode
    # would have forced every mode check in the codebase to grow an "…or the read-only variant"
    # arm, and enrolling would have had to guess which mode to switch back to.
    mesh_read_only: bool = typer.Option(False, "--mesh-read-only/--no-mesh-read-only", help="Read peer state but publish nothing until `dkify mesh enroll`."),
    mesh_handoff_expiry_days: int = typer.Option(DEFAULT_HANDOFF_EXPIRY_DAYS, "--mesh-handoff-expiry-days", help="Days of silence after which an open handoff is reported expired."),
    distributor: str = typer.Option("on", "--distributor", help="Distributor mode: off | on. Default is on; controls multi-model task dispatch."),
    distributor_session_start_hook: bool = typer.Option(True, "--distributor-session-start-hook/--no-distributor-session-start-hook", help="Inject the distributor brief into Claude SessionStart (default: on when distributor=on)."),
    plane: bool = typer.Option(False, "--plane/--no-plane", "--orchestrate/--no-orchestrate", help="Enable the Plane-to-dkify orchestrator (dk-plane/dk-business/dk-bind) and vendor the dkplane client + sync engine into .dk/plane/. Opt-in. Default off (block scaffolds dormant, client not installed)."),
    plane_agent: str = typer.Option(None, "--plane-agent", help="Explicit Plane delivery agent (required with --plane)."),
    plane_model: str = typer.Option(None, "--plane-model", help="Optional dkify model alias for the Plane driver."),
    jev: str = typer.Option("shadow", "--jev", help="TypeSafe Jev semantic gate (the last gate in .dk/gates.yaml): off (no API call) | shadow (log only; default) | enforce (block a confident fail). Change later with `dkify config set jev.mode`."),
    packs: str = typer.Option("", "--packs", "--work-types", help="Domain packs to install (comma-separated, e.g. gtm,cf,kw). Choose which types of work this project supports."),
    github_ci: bool = typer.Option(
        None,
        "--github-ci/--no-github-ci",
        help="Install .github/workflows/ci.yml (runs `make test` + a secret scan). Default: on when the build system was installed and the repo has no workflow of any name under .github/workflows/; --github-ci installs it beside existing ones.",
    ),
    attribution_mode: str = typer.Option(
        None,
        "--attribution",
        help="Commit/PR authorship rule: dkify (the Dkify author and trailer) | none (no rule; "
             "follow the repo's own policy). Default: dkify, or none when the repo already "
             "forbids co-author/tool trailers (AGENTS.md, CLAUDE.md, CONTRIBUTING*.md, "
             "commitlint, a workflow).",
    ),
    interactive: bool = typer.Option(None, "--interactive/--no-interactive", help="Walk the `dkify configure` steps (agents, execution, reviewer, gate preset, distributor, jev, mesh, plane, telemetry, CI) and packs (defaults to auto: TTY=yes, non-TTY=no)"),
    runtime: bool = typer.Option(
        None,
        "--runtime/--no-runtime",
        help="Build .dk/.venv, the interpreter the shipped gates resolve their tools through "
             "(runs .dk/scripts/bash/setup-runtime.sh; needs the network). Default: on, "
             "unless DKIFY_SKIP_RUNTIME_SETUP is set. A failed build is reported, never fatal.",
    ),
    profile: str = typer.Option(
        commands.DEFAULT_PROFILE,
        "--profile",
        help="Which command set to install: minimal (the SDD spine) | dev (the developer "
             "surface) | full (everything, including the commands that need a Plane "
             "workspace, a mesh coordinator, or a Grafana stack to do anything).",
    ),
):
    """Initialize a DK spec-driven development project."""
    from dkify import BANNER

    console.print(BANNER, style="bold cyan")

    project_root = Path.cwd()
    dk_dir = project_root / ".dk"

    # Parse AI agents
    agents = [a.strip().lower() for a in ai.split(",")]
    for agent in agents:
        if agent not in INTEGRATIONS:
            console.print(f"[red]Unknown agent: {agent}[/red]")
            console.print(f"Available: {', '.join(INTEGRATIONS.keys())}")
            raise typer.Exit(1)
    if plane and not plane_agent:
        console.print("[red]--plane requires --plane-agent; no delivery agent is inferred.[/red]")
        raise typer.Exit(1)
    if plane_agent and plane_agent not in agents:
        console.print("[red]--plane-agent must also be present in --ai.[/red]")
        raise typer.Exit(1)

    if profile not in commands.PROFILES:
        console.print(f"[red]Unknown profile: {profile}[/red]")
        console.print(f"Available: {', '.join(commands.PROFILES)}")
        raise typer.Exit(1)

    # Check existing .dk/
    if dk_dir.exists() and not force:
        console.print("[red].dk/ already exists. Use --force to overwrite.[/red]")
        raise typer.Exit(1)

    templates_dir = _find_templates_dir()

    # Parse + validate requested packs against the available pack registry.
    from dkify.packs import available_packs, ensure_env_example, scaffold_pack

    from dkify.scaffold.prompts import SelectionError, build_choices, parse_selection, render_choice_table

    pack_registry = available_packs(templates_dir)
    pack_choices = build_choices(pack_registry)
    selected_packs: list[str] = []
    if packs.strip():
        try:
            selected_packs = parse_selection(packs, pack_choices)
        except SelectionError as e:
            # Print the table rather than a bare "Unknown pack". Someone who mistyped a slug
            # needs to see the slugs, and this is the one moment we know we have their attention.
            console.print(f"[red]{e}[/red]\n")
            render_choice_table(pack_choices)
            raise typer.Exit(1)
        # Indices are meaningless from a flag — the numbering only exists in the interactive
        # table — and silently installing the wrong pack is worse than refusing.
        if any(tok.strip().isdigit() for tok in packs.replace(",", " ").split()):
            console.print(
                "[red]--packs takes pack names, not numbers.[/red] "
                "The numbering only exists in the interactive picker."
            )
            raise typer.Exit(1)
    console.print(f"Initializing [bold]{name}[/bold] with agents: [cyan]{', '.join(agents)}[/cyan]\n")

    # Resolve mesh settings (interactive prompt overrides flags when --interactive)
    if mesh_mode not in VALID_MESH_MODES:
        console.print(f"[red]Invalid --mesh-mode: {mesh_mode}. Must be one of {', '.join(VALID_MESH_MODES)}.[/red]")
        raise typer.Exit(1)
    if distributor not in VALID_DISTRIBUTOR_MODES:
        console.print(f"[red]Invalid --distributor: {distributor}. Must be one of {', '.join(VALID_DISTRIBUTOR_MODES)}.[/red]")
        raise typer.Exit(1)
    from dkify.config.registry import JEV_MODES

    if jev not in JEV_MODES:
        console.print(f"[red]Invalid --jev: {jev}. Must be one of {', '.join(JEV_MODES)}.[/red]")
        raise typer.Exit(1)

    # #434: whose authorship rule applies. Decided before anything is written, so the
    # detection reads the repo as it was, not as init is about to leave it.
    from dkify import attribution as attribution_rule
    from dkify.attribution_policy import detect_conflict
    from dkify.config import read_config

    # `init --force` over an existing scaffold keeps a choice already made: re-detecting
    # would silently flip a project somebody set by hand.
    kept = read_config(project_root).get("attribution") if dk_dir.exists() else None
    if attribution_mode is None and kept in attribution_rule.MODES:
        attribution_mode = kept
    if attribution_mode is None:
        conflict = detect_conflict(project_root)
        attribution_mode = "none" if conflict else attribution_rule.DEFAULT_MODE
        if conflict:
            console.print(
                f"[yellow]attribution: none — {conflict} forbids co-author/tool trailers, so "
                f"dkify adds no authorship rule. Pass --attribution dkify to use the Dkify "
                f"author and trailer anyway.[/yellow]",
                highlight=False, soft_wrap=True,
            )
    elif attribution_mode not in attribution_rule.MODES:
        console.print(f"[red]Invalid --attribution: {attribution_mode}. Must be one of "
                      f"{', '.join(attribution_rule.MODES)}.[/red]")
        raise typer.Exit(1)

    import sys
    if interactive is None:
        interactive = sys.stdin.isatty()

    # The interactive walk is `dkify configure`'s, step for step (`dkify.configure_steps`):
    # the defaults are this command's flags and the shipped templates, and the answers
    # become the scaffold. Keys whose files do not exist yet (gates.yaml, distributor.yaml)
    # are applied once they are written, through the same batch `configure` writes with.
    from dkify import configure_steps as steps
    from dkify.config.registry import DEFAULT_EXECUTION_MODE
    from dkify.jev import DEFAULT_JEV_ON_ERROR

    # The stack, read off disk BEFORE anything is written (#269): gates.yaml and the CI
    # workflow follow it, and the interactive walk offers its preset as the default.
    from dkify.scaffold.stack import detect_stack, preset_for, render_gates_yaml

    stack = detect_stack(project_root)
    gates_template = (templates_dir / "scaffold" / "gates.yaml").read_text()
    stack_gates = render_gates_yaml(gates_template, stack)

    execution_mode = DEFAULT_EXECUTION_MODE
    jev_on_error = DEFAULT_JEV_ON_ERROR
    telemetry_wanted = False
    scaffold_changes: list[tuple[str, str]] = []
    force_preset = False
    if interactive:
        shipped = steps.template_defaults(templates_dir)
        if stack.name != "python":
            rendered_rows = (yaml.safe_load(stack_gates) or {}).get("gates") or []
            shipped["_gate_rows"] = rendered_rows
            shipped["gates.preset"] = preset_for(stack)
        defaults = {
            "ai": agents,
            "profile": profile,
            "branch_numbering": branch_numbering,
            "execution.mode": execution_mode,
            **{k: v for k, v in shipped.items() if not k.startswith("_")},
            "distributor.mode": distributor,
            "jev.mode": jev,
            "jev.on_error": jev_on_error,
            "mesh.mode": mesh_mode,
            "mesh.tag": mesh_tag,
            "mesh.remote": mesh_remote or None,
            "plane.enabled": plane,
            "plane.driver.agent": plane_agent,
            "telemetry.enabled": False,
            # What init does unasked: the workflow lands unless one exists already.
            "github_ci": github_ci if github_ci is not None
            else steps.ci_default(project_root),
            "packs": selected_packs,
        }
        walk = steps.Walk(
            values=dict(defaults),
            prompter=steps.TyperPrompter(),
            mode="init",
            gate_rows=shipped["_gate_rows"],
            known_agents=tuple(INTEGRATIONS),
            distributor_file=True,
            mesh_default_remote=mesh_default_remote or None,
            pack_choices=pack_choices if pack_registry else [],
        )
        answers = steps.walk(walk, steps.INIT_STEPS)
        agents = list(answers["ai"])
        profile = answers["profile"]
        branch_numbering = answers["branch_numbering"]
        execution_mode = answers["execution.mode"]
        distributor = answers["distributor.mode"]
        jev = answers["jev.mode"]
        jev_on_error = answers.get("jev.on_error", jev_on_error)
        mesh_mode = answers["mesh.mode"]
        mesh_tag = answers.get("mesh.tag") or mesh_tag
        mesh_remote = answers.get("mesh.remote") or mesh_remote
        plane = answers["plane.enabled"]
        plane_agent = answers.get("plane.driver.agent") if plane else plane_agent
        telemetry_wanted = bool(answers["telemetry.enabled"])
        if answers["github_ci"] != defaults["github_ci"]:
            github_ci = answers["github_ci"]
        selected_packs = list(answers.get("packs") or [])
        scaffold_changes = [
            (key, steps.as_text(key, answers[key]))
            for key in steps.SCAFFOLD_FILE_KEYS
            if key in answers and answers[key] != defaults.get(key)
            and (distributor == "on" or not key.startswith("distributor."))
        ]
        force_preset = walk.force_preset
        if plane and plane_agent not in agents:
            console.print("[red]The Plane delivery agent must also be one of the agents.[/red]")
            raise typer.Exit(1)

    if mesh_mode == "on-gh-custom" and not mesh_remote:
        console.print("[red]--mesh-remote URL is required for on-gh-custom[/red]")
        raise typer.Exit(1)

    # --force over an existing .dk/ is the one init can destroy work with: it replaces the
    # managed surface and re-vendors the distributor/plane trees wholesale. Snapshot every
    # non-scaffold file FIRST — the backup must exist before anything is replaced (SC-002) —
    # and say what will be overwritten before writing anything (FR-002). Runs after the
    # interactive prompts on purpose: the surface depends on the final distributor/plane
    # settings, and the listing must not be stale by the time the writes land.
    if force and dk_dir.exists():
        backup_dir, backed_up, overwritten = _backup_foreign_dk(
            project_root,
            dk_dir,
            templates_dir,
            profile=profile,
            distributor_on=distributor == "on",
            plane_on=plane,
        )
        if backup_dir is not None:
            overwritten_set = set(overwritten)
            backup_rel = backup_dir.relative_to(project_root).as_posix()
            console.print(
                f"\n[yellow]Existing .dk/ has {len(backed_up)} non-scaffold file(s). "
                f"Backing them up to [cyan]{backup_rel}/[/cyan] before writing:[/yellow]"
            )
            for rel in backed_up:
                if rel in overwritten_set:
                    console.print(f"    [red]![/red] {rel}  [dim](will be replaced)[/dim]")
                else:
                    console.print(f"    [dim]·[/dim] {rel}")

    # Step 1: Create .dk/ scaffold
    console.print("[dim]Creating .dk/ scaffold...[/dim]")
    for subdir in ["memory", "specs", "plans", "bugs", "scripts/bash", "templates"]:
        (dk_dir / subdir).mkdir(parents=True, exist_ok=True)

    # Step 1b: `.dk/packs/` — the one line that makes NESTED the default for new projects.
    #
    # `pack.pack_dir()` resolves nested when `.dk/packs/` exists and falls back to the legacy
    # sibling `.dk-<slug>/` otherwise. On a fresh project that directory never existed, so the
    # fallback fired every single time and every new project was born on the legacy layout —
    # while the `.gitignore` rules lead with the nested paths, `dk_runtime.config.find_pack_root`
    # is tested against nested, and the ported pack suites had to be written layout-agnostic to
    # cope with the contradiction.
    #
    # The fix is here rather than in `pack_dir()` deliberately. `pack_dir()`'s rule — "a
    # project's layout is a fact already written on disk" — is correct and existing projects
    # depend on it; flipping its fallback would relocate the packs of every project that has one
    # in `.dk-<slug>/`. Creating the directory states the fact for a NEW project and leaves the
    # rule alone.
    #
    # NOT created when a legacy pack is already on disk. This path also runs under
    # `init --force` over an existing project, and a project with `.dk-cf/` has already stated
    # its layout. Creating `.dk/packs/` there would send the NEXT `pack add` nested while the
    # installed packs stayed siblings — a half-migrated project, which is the state `pack_dir()`
    # rule 2 refuses to guess about.
    #
    # `.gitkeep` because git does not track empty directories. Without it the marker is a purely
    # local fact: clone the repo and `.dk/packs/` is gone, so the first `pack add` in the clone
    # lands in `.dk-<slug>/` and the two checkouts of one project disagree about their layout.
    # The glob is deliberately broad — any `.dk-*` directory, not just a slug this dkify happens
    # to ship — and it errs on the safe side of the two ways it can be wrong. A stray `.dk-foo`
    # keeping a project on the legacy layout is an off default that still works and is undone by
    # `mkdir .dk/packs`; missing a real legacy pack produces the half-migrated project.
    legacy_packs = [d for d in project_root.glob(".dk-*") if d.is_dir()]
    if not legacy_packs:
        packs_dir = dk_dir / "packs"
        packs_dir.mkdir(parents=True, exist_ok=True)
        gitkeep = packs_dir / ".gitkeep"
        if not gitkeep.exists():
            gitkeep.write_text("")

    # Write config
    distributor_on = distributor == "on"
    from dkify import __version__

    config = {
        "name": name,
        "ai": agents,
        # The version that BUILT this scaffold, not a literal. It was hardcoded "0.1.0", so
        # every project ever created claimed to be pre-mesh — and `upgrade` compares this key
        # against `__version__` to decide whether the config changed, which meant every single
        # upgrade run reported a config write it did not need to make.
        "version": __version__,
        "branch_numbering": branch_numbering,
        # dkify | none (#434): whether dkify's author/trailer rule applies here at all.
        "attribution": attribution_mode,
        # Which command set this project installs. Recorded explicitly, like the mesh keys
        # below: a profile that only exists as a default inside a `.get()` is one nobody
        # discovers and nobody can change. `profile_overrides` is the escape hatch that stops
        # the profile becoming a straitjacket — `{add: [dk-mesh], remove: [dk-debug]}` — and
        # it is recorded so `upgrade` respects it instead of reverting to the bare profile.
        "profile": profile,
        "profile_overrides": {"add": [], "remove": []},
        "packs": [],
        # Every key `mesh_config()` reads is written here, including the three it would have
        # defaulted anyway. Not redundancy — `.dk/config.yaml` is the file people edit, and a
        # key that only exists inside a `.get()` call is a key nobody discovers. Writing them
        # changes no behaviour: each value below is the default `mesh_config()` applies.
        "mesh": {
            "mode": mesh_mode,
            "tag": mesh_tag,
            "remote": mesh_remote or None,
            # `None`, not the literal URL: null means "whatever this dkify ships", so a project
            # scaffolded today keeps tracking the shipped remote if it ever moves. Pinning the
            # string here would freeze every new project to today's URL forever.
            "default_remote": mesh_default_remote or None,
            "read_only": mesh_read_only,
            "stale_days": mesh_stale_days,
            "handoff_expiry_days": mesh_handoff_expiry_days,
            "session_start_hook": False,
        },
        "distributor": {
            "mode": distributor,
            "session_start_hook": distributor_on and distributor_session_start_hook,
            "config_path": ".dk/distributor.yaml",
            "prices_path": ".dk/prices.yaml",
            "telemetry_dir": ".dk/telemetry",
            "venv_path": ".dk/distributor/.venv",
        },
        "plane": default_plane_block(enabled=plane, agent=plane_agent, model=plane_model),
        # Written in full, defaults included, so every Jev option is visible in the file
        # people edit. `upgrade` backfills the same keys (`dkify.jev.ensure_jev_block`).
        # Written at its schema default, like every block below, so the option is visible
        # in the file people edit. `upgrade` backfills it on older projects.
        # Escalation is ON for a new project (`upgrade` backfills OFF into an existing one,
        # so nobody's spend changes under them): a task that fails for a model reason gets
        # one retry on the next alias of its kind's chain. See `init_execution_block`.
        "execution": init_execution_block(execution_mode),
        "jev": {**default_jev_block(jev), "on_error": jev_on_error},
        "telemetry": default_telemetry_block(),
        "store": default_store_block(),
    }
    config_path = dk_dir / "config.yaml"
    with open(config_path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)

    from dkify.store.db import init_store

    init_store(project_root, config)
    console.print("[dim]Initialized .dk/dkify.sqlite[/dim]")

    # Step 2: Copy shell scripts
    console.print("[dim]Installing scripts...[/dim]")
    # `.sh` into .dk/scripts/bash/; each subdirectory (e.g. scripts/typesafe/) mirrored
    # whole into .dk/scripts/<sub>/ so feature script bundles land intact.
    from dkify.scaffold.artifacts import script_files

    for script, rel, executable in script_files(templates_dir):
        dest = project_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(script, dest)
        if executable:
            dest.chmod(dest.stat().st_mode | stat.S_IEXEC)

    # Step 3: Copy scaffold files (templates, debug config template)
    console.print("[dim]Installing scaffold files...[/dim]")
    scaffold_src = templates_dir / "scaffold"
    from dkify.scaffold.artifacts import MODE_RENDERED_MEMORY

    if scaffold_src.is_dir():
        for scaffold_file in scaffold_src.iterdir():
            if scaffold_file.is_file():
                # Distributor scaffold files only land in opted-in projects.
                if scaffold_file.name in SCAFFOLD_TO_DK_ROOT and not distributor_on:
                    continue
                if scaffold_file.name == DISTRIBUTOR_MEMORY_FILE and not distributor_on:
                    continue
                # Plane assets are routed to Plane-specific subdirs in the plane
                # branch below (only when enabled); never via the generic loop.
                if scaffold_file.name in PLANE_SCAFFOLD_ASSETS:
                    continue

                if scaffold_file.name in SCAFFOLD_TO_TEMPLATES:
                    dest = dk_dir / "templates" / scaffold_file.name
                elif scaffold_file.name in SCAFFOLD_TO_MEMORY:
                    dest = dk_dir / "memory" / scaffold_file.name
                elif scaffold_file.name == DISTRIBUTOR_MEMORY_FILE:
                    dest = dk_dir / "memory" / "distributor.md"
                elif scaffold_file.name in SCAFFOLD_TO_DK_ROOT:
                    dest = dk_dir / scaffold_file.name
                elif scaffold_file.name in SCAFFOLD_TO_DK_ROOT_ALWAYS:
                    dest = dk_dir / scaffold_file.name
                elif scaffold_file.name in SCAFFOLD_TO_SUBDIR:
                    subdir, destname = SCAFFOLD_TO_SUBDIR[scaffold_file.name]
                    dest = dk_dir / subdir / destname
                else:
                    dest = dk_dir / scaffold_file.name
                shutil.copy2(scaffold_file, dest)
                # The same render the upgrade plan uses (`MODE_RENDERED_MEMORY`), so the
                # manifest records what upgrade would write and `none` is never undone.
                if dest.parent.name == "memory" and scaffold_file.name in MODE_RENDERED_MEMORY:
                    render = MODE_RENDERED_MEMORY[scaffold_file.name]
                    dest.write_bytes(render(scaffold_file.read_bytes(), attribution_mode))

    # Distributor runtime: vendor the entire scaffold-distributor/ tree as
    # <project>/.dk/distributor/ (Python sub-package with src/dkd/, pyproject,
    # tests, scripts). Skipped if --distributor=off.
    if distributor_on:
        dist_src = templates_dir / SCAFFOLD_DISTRIBUTOR_DIR
        dist_dst = dk_dir / "distributor"
        if dist_src.is_dir():
            console.print("[dim]Vendoring distributor runtime (.dk/distributor/)...[/dim]")
            # copytree fails if dest exists; only init runs this path so safe.
            if dist_dst.exists():
                shutil.rmtree(dist_dst)
            shutil.copytree(dist_src, dist_dst, ignore=shutil.ignore_patterns(
                "__pycache__", ".venv", ".mypy_cache", ".pytest_cache", ".ruff_cache", "*.pyc"
            ))
            (dk_dir / "telemetry" / "runs").mkdir(parents=True, exist_ok=True)

    # Plane orchestrator: vendor the entire scaffold-orchestrate/ tree as
    # <project>/.dk/plane/ (the dkplane package — Plane REST client + sync engine,
    # with plane-cli launcher, pyproject, tests). Also seed the link-table dir and
    # the Plane-specific scaffold assets (lifecycle template + example manifest).
    # Skipped unless --plane.
    if plane:
        plane_src = templates_dir / SCAFFOLD_ORCHESTRATE_DIR
        plane_dst = dk_dir / "plane"
        if plane_src.is_dir():
            console.print("[dim]Vendoring Plane client (.dk/plane/)...[/dim]")
            if plane_dst.exists():
                shutil.rmtree(plane_dst)
            shutil.copytree(plane_src, plane_dst, ignore=shutil.ignore_patterns(
                "__pycache__", ".venv", ".mypy_cache", ".pytest_cache", ".ruff_cache", "*.pyc"
            ))
            # Link table lives under .dk/integrations/plane/; seed the dir + manifest.
            integ_dir = dk_dir / "integrations" / "plane"
            integ_dir.mkdir(parents=True, exist_ok=True)
            manifest_src = scaffold_src / "example-populate.yaml"
            if manifest_src.is_file():
                shutil.copy2(manifest_src, integ_dir / "example-populate.yaml")
            # Delivery lifecycle template lives under .dk/templates/.
            lifecycle_src = scaffold_src / "plane-lifecycle-template.yaml"
            if lifecycle_src.is_file():
                shutil.copy2(lifecycle_src, dk_dir / "templates" / "plane-lifecycle-template.yaml")

    # gates.yaml for the detected stack (#269). Python is the template as copied above; any
    # other stack gets its own gates active and the Python rows commented out, and an
    # unknown one gets none active — a gate whose tool is not installed exits 127 forever.
    if stack.name != "python":
        (dk_dir / "gates.yaml").write_text(stack_gates)
    console.print(
        f"[dim]Stack: {stack.label}"
        + (f" ({stack.evidence})" if stack.evidence else " — no language gates activated")
        + "[/dim]"
    )

    # The walk's answers for gates.yaml and distributor.yaml, now that both exist. The
    # same batch `dkify configure` writes with, so a value one accepts the other does.
    if scaffold_changes:
        from dkify.config import batch

        try:
            batch.apply(project_root, scaffold_changes, force=force_preset)
        except batch.BatchError as exc:
            console.print(
                f"[yellow]Could not apply {exc.key}: {exc.cause}[/yellow]\n"
                "  [dim]The scaffold keeps the shipped value; change it with `dkify configure`.[/dim]",
                soft_wrap=True,
            )

    # Brand asset — Dkify avatar/logo, agent-agnostic copy at .dk/dk-blk.png
    asset_src = templates_dir / "assets" / "dk-blk.png"
    if asset_src.exists():
        shutil.copy2(asset_src, dk_dir / "dk-blk.png")

    debug_template_src = templates_dir / "debug-e2e-config.template.json"
    if debug_template_src.exists():
        shutil.copy2(debug_template_src, dk_dir / "debug-e2e-config.template.json")

    sweep_template_src = templates_dir / "debug-sweep-config.template.json"
    if sweep_template_src.exists():
        # Copy the committed reference template
        shutil.copy2(sweep_template_src, dk_dir / "debug-sweep-config.template.json")
        # Also bootstrap the working config (gitignored) from the template so
        # /dk-sweep can run without a manual copy step. Users edit this file
        # to fill in their Grafana URL, datasource UIDs, and service list.
        sweep_config_dst = dk_dir / "debug-sweep-config.json"
        if not sweep_config_dst.exists():
            shutil.copy2(sweep_template_src, sweep_config_dst)

    # Step 4: Generate agent command files.
    #
    # The catalog is resolved ONCE, here, and every agent renders the same set. Before v1.0
    # the set was a hardcoded list of tuples in this module and the only copy of a body was
    # whatever had already been rendered into some agent's directory — so there was nothing
    # agent-neutral for `dk-auto` to delegate to, and it inlined five other command bodies
    # instead. `.dk/commands/` is that missing neutral copy.
    console.print("[dim]Generating commands for each agent...[/dim]")
    files_created = []

    specs = commands.resolve(commands.load_catalog(templates_dir), profile, {})

    # The model alias map. Written from `agents.models.DEFAULT_MODELS` rather than copied
    # from a template file, so there is one copy of the defaults rather than two that can
    # drift. SEEDED in the artifact plan, so `upgrade` installs it on an older project and
    # never overwrites a retuned one.
    from dkify.agents.models import MODELS_REL, render_models_yaml

    models_path = project_root / MODELS_REL
    if not models_path.exists():
        models_path.parent.mkdir(parents=True, exist_ok=True)
        models_path.write_text(render_models_yaml())
        files_created.append(MODELS_REL)

    pipeline_src = templates_dir / "scaffold" / "pipelines" / "auto.yaml"
    pipeline_dst = project_root / ".dk" / "pipelines" / "auto.yaml"
    if pipeline_src.exists() and not pipeline_dst.exists():
        pipeline_dst.parent.mkdir(parents=True, exist_ok=True)
        pipeline_dst.write_text(pipeline_src.read_text())
        files_created.append(".dk/pipelines/auto.yaml")

    canonical_dir = project_root / ".dk" / "commands"
    canonical_dir.mkdir(parents=True, exist_ok=True)
    for spec in specs:
        dest = canonical_dir / f"{spec.name}.md"
        dest.write_text((templates_dir / "commands" / f"{spec.name}.md").read_text())
        files_created.append(str(dest.relative_to(project_root)))

        # The reference bundle a long command's spine points at. One copy, agent-neutral,
        # at the path every agent's rendered spine names identically.
        for filename, content in spec.reference:
            ref_dest = canonical_dir / commands.REFERENCE_DIR / spec.name / filename
            ref_dest.parent.mkdir(parents=True, exist_ok=True)
            ref_dest.write_text(content)
            files_created.append(str(ref_dest.relative_to(project_root)))

    extras_by_agent: dict[str, list[str]] = {}
    for agent_name in agents:
        integration_cls = INTEGRATIONS[agent_name]
        integration = integration_cls()

        for spec in specs:
            rendered = integration.render_installed_command(spec.name, spec.summary, spec.body)
            cmd_path = integration.command_path(project_root, spec.name)
            cmd_path.parent.mkdir(parents=True, exist_ok=True)
            cmd_path.write_text(rendered)
            files_created.append(str(cmd_path.relative_to(project_root)))

        # Step 5: dk capabilities that are not `dk.*` pipeline commands but belong to every
        # agent all the same. `lessons-learned` shipped as `.claude/skills/lessons-learned/` and
        # nowhere else, so five of six agents had no route to `.dk/memory/lessons.md` — a dk
        # file, governed by a dk rule, reachable only from Claude. Rendered through the same
        # `render_command` path as everything else, it lands in each agent's native shape.
        from dkify.agents.base import SHARED_SKILLS

        for skill_name, skill_description, skill_body in SHARED_SKILLS:
            skill_path = integration.command_path(project_root, skill_name)
            skill_path.parent.mkdir(parents=True, exist_ok=True)
            skill_path.write_text(
                integration.render_command(skill_name, skill_description, skill_body)
            )
            files_created.append(str(skill_path.relative_to(project_root)))

        # Step 5b: Generate agent-specific extras (hooks, settings, goose's /dk-status recipe)
        extras = integration.scaffold_extras(project_root)
        files_created.extend(extras)
        # Claude's extras are plan artifacts (settings.json merges), recorded with the plan;
        # everyone else's are recorded as `upgrade` records them.
        if agent_name != "claude":
            extras_by_agent[agent_name] = list(extras)

    # Step 5c: Register dkify's own MCP server with every agent that has an MCP surface.
    # Merge-aware, so this never clobbers a server the project already declared. Without
    # it the server ships and no agent knows it exists — which is how `read-stage-status.sh`
    # ended up with no callers.
    from dkify.mcp import register as register_core_mcp

    files_created.extend(register_core_mcp(project_root, agents))

    # Step 5d: Scaffold selected domain packs.
    if selected_packs:
        from dkify.scaffold.prompts import install_plan, render_install_plan

        # State the cost before writing: which services must be up, which env vars land in
        # .env.example, which agent configs get an MCP server, and the follow-up commands.
        # All of that used to be discovered afterwards, one `dkify check` warning at a time.
        render_install_plan(
            install_plan(
                [pack_registry[p] for p in selected_packs if p in pack_registry],
                project_root=project_root,
                project_name=name,
                agents=agents,
            )
        )
    for pack_name in selected_packs:
        files_created.extend(scaffold_pack(project_root, pack_name, agents, templates_dir))

    # A 2.x `AGENTS.md -> CLAUDE.md` link holding only dkify's block becomes a real file first
    # (`context.repair_agents_link`); any other symlinked context file is never written through.
    from dkify.scaffold.context import repair_agents_link

    repair_agents_link(project_root, agents)

    # Step 5d2: the context files — AGENTS.md / GEMINI.md / QWEN.md / .goosehints (#299: no
    # CLAUDE.md; Claude Code reads AGENTS.md).
    #
    # AFTER the packs, deliberately. The generated block lists each installed pack's commands,
    # read from the `pack.yaml` the pack was installed with; written before step 5d there is no
    # pack on disk to read, and a fresh project's context file would describe a project without
    # packs — which is precisely the staleness this block was built to end, reintroduced by
    # ordering.
    #
    # `refresh_context` is marker-aware, so this is also the right call on a `--force` re-init
    # over an existing project: the block is replaced, and any prose the project wrote around it
    # survives. The previous code wrote the whole file, so a re-init silently discarded it.
    for agent_name in agents:
        integration = INTEGRATIONS[agent_name]()
        from dkify.scaffold.context import refresh_context

        refresh_context(
            project_root,
            integration,
            project_name=name,
            agents=agents,
            packs=selected_packs,
            config=config,
        )
        files_created.append(
            str(integration.context_file_path(project_root).relative_to(project_root))
        )

    # And the canonical copy, for a project whose agents all have files of their own.
    from dkify.scaffold.context import (
        CANONICAL_CONTEXT_REL,
        refresh_canonical_context,
    )

    if refresh_canonical_context(
        project_root,
        project_name=name,
        agents=agents,
        packs=selected_packs,
        config=config,
    ):
        files_created.append(CANONICAL_CONTEXT_REL)

    # #299: CLAUDE.md is the thin `@AGENTS.md` pointer (AGENTS.md is the one complete file).
    # A CLAUDE.md already in the repo keeps its notes; a symlinked one is left alone.
    from dkify.scaffold.context import reconcile_claude_md

    if reconcile_claude_md(project_root, agents):
        files_created.append("CLAUDE.md")

    # Step 5e: Ensure the committed `.env.example` template exists (each pack's required vars were
    # appended above; this guarantees the header + a template even when no packs were selected).
    env_example = ensure_env_example(project_root)
    files_created.append(str(env_example.relative_to(project_root)))
    # Jev's key, while Jev is on: the gate is the last one in every project's gates.yaml.
    from dkify.jev import ensure_jev_env_example

    ensure_jev_env_example(project_root, config)

    # Step 6: Git init
    if not no_git:
        git_dir = project_root / ".git"
        if not git_dir.exists():
            console.print("[dim]Initializing git repository...[/dim]")
            subprocess.run(["git", "init"], cwd=project_root, capture_output=True)

    # Step 5f: the build system. After the packs, so each one can register itself.
    from dkify.scaffold import makefiles

    files_created.extend(makefiles.install(project_root, templates_dir, project_name=name))
    for pack_name in selected_packs:
        registered = makefiles.install_pack(project_root, pack_registry[pack_name]["slug"], pack_registry[pack_name])
        if registered:
            files_created.append(registered)

    # Step 5g: the CI workflow. Opt-out rather than opt-in, but only when there is something
    # for it to run: a workflow that lands and immediately fails because `make test` does not
    # exist is worse than no workflow. Never overwrites an existing one — someone else's CI is
    # not ours to replace.
    #
    # "An existing one" means ANY workflow, not just a file at `ci.yml` (#433): a repo whose
    # CI is `cicd.yml` gets one line saying so, and `--github-ci` is the explicit opt-in.
    want_ci = github_ci
    if want_ci is None:
        theirs = steps.existing_workflows(project_root)
        want_ci = (project_root / ".dk" / "make" / "common.mk").exists() and not theirs
        if theirs:
            console.print(f"[yellow]{steps.ci_skipped_line(theirs)}[/yellow]",
                          highlight=False, soft_wrap=True)
    if want_ci:
        installed_ci = steps.install_github_ci(project_root, templates_dir)
        if installed_ci:
            files_created.append(installed_ci)

    # Step 6a: record what we just wrote, so the project is born with a manifest.
    #
    # `upgrade` can rebuild this on its first run (everything is byte-identical to the
    # templates, so it records and stays quiet), but relying on that means a fresh project has
    # nothing to commit until someone happens to upgrade it — and the manifest is meant to be
    # committed, so that every clone starts from the same record of what dkify wrote.
    #
    # Recorded from what is ON DISK rather than from a second render: the files were written
    # moments ago by the code above, and hashing the artefact is the only way to be sure the
    # record matches the bytes rather than matching a re-render that might differ.
    _record_initial_manifest(
        project_root, config, templates_dir, agents, distributor_on, extras=extras_by_agent
    )

    # Step 6b: the ignore rules — OUTSIDE the `--no-git` guard, deliberately.
    #
    # These used to be written only when we ran `git init` ourselves. But `--no-git` does not
    # mean "not a git repo" — it means "do not initialise one", which is exactly what you pass
    # when scaffolding into a repository that already exists. That project then got no ignore
    # rules at all, and the rules below are the ones keeping Plaid tokens, QBO tokens and pack
    # databases out of a commit. Writing an ignore file into a non-git directory is inert;
    # withholding one from a git directory is a credential leak.
    ensure_gitignore(project_root)
    # Merge rules ride with the ignore rules, for the same reason: a `--no-git` scaffold
    # into an existing repository is exactly where the engine's worktrees merge back.
    ensure_gitattributes(project_root)

    # Step 6c: the gate interpreter. LAST, deliberately: setup-runtime.sh installs the pack
    # runtimes and the vendored distributor written above, and `.dk/.venv/` must already be
    # in .gitignore before it exists. Never fatal — see `runtime_setup`.
    from dkify.scaffold import runtime_setup

    if runtime_setup.runtime_wanted(runtime):
        console.print("[dim]Building the runtime venv (.dk/.venv)...[/dim]")
        runtime_result = runtime_setup.build_runtime(project_root)
    else:
        runtime_result = runtime_setup.RuntimeSetup("skipped", "--no-runtime")

    # Summary
    console.print()
    table = Table(title="DK Project Initialized", show_lines=False)
    table.add_column("Property", style="bold")
    table.add_column("Value")
    table.add_row("Project", name)
    table.add_row("Agents", ", ".join(agents))
    table.add_row("Config", str(config_path.relative_to(project_root)))
    table.add_row("Commands", f"{len(specs)} per agent ({len(specs) * len(agents)} total)")
    table.add_row("Profile", profile)
    table.add_row("Branch Numbering", branch_numbering)
    table.add_row("Mesh", mesh_mode)
    table.add_row("Distributor", distributor)
    table.add_row("Execution", execution_mode)
    table.add_row("Jev", jev)
    table.add_row("Plane", "on" if plane else "off (dormant)")
    table.add_row("Packs", ", ".join(selected_packs) if selected_packs else "(none)")
    table.add_row("Runtime", runtime_setup.RUNTIME_ROW[runtime_result.status])
    console.print(table)
    runtime_setup.report(runtime_result, console)

    # Only when a pack actually declares a service. The unconditional version told someone who
    # installed cf and pitch — neither of which touches Postgres — to start Docker and
    # provision databases that nothing would ever connect to. Advice that does not apply is how
    # a "next steps" block stops being read.
    needs_services = [
        pack_registry[p]["slug"]
        for p in selected_packs
        if (pack_registry[p].get("requires") or {}).get("services")
    ]
    if needs_services:
        console.print(
            "\n[dim]Start shared services + provision each pack's database:[/dim]"
            "\n  [cyan]dkify services up[/cyan]"
        )
        for slug in needs_services:
            console.print(f"  [cyan]dkify services provision {name} {slug}[/cyan]")

    if telemetry_wanted:
        console.print(
            "\n[dim]Telemetry stays off until you consent, with the payload in front of you:[/dim]"
            "\n  [cyan]dkify telemetry enable[/cyan]  [dim](after your first run)[/dim]"
        )

    if distributor_on:
        console.print(
            "\n[dim]Distributor enabled. Bootstrap the runtime with:[/dim]"
            "\n  [cyan]bash .dk/scripts/bash/distributor-bootstrap.sh[/cyan]"
        )

    console.print(f"\n[dim]Created {len(files_created)} files.[/dim]")
    console.print("\n[bold green]Next steps:[/bold green]")
    console.print("  1. Run [cyan]/dk-constitution[/cyan] to establish project conventions")
    console.print("  2. Run [cyan]/dk-specify[/cyan] to create your first feature spec")
    console.print("  3. Or run [cyan]/dk-auto <brief.md>[/cyan] for autonomous pipeline\n")
