"""dkify init — Initialize a DK project."""

import os
import re
import shutil
import subprocess
from pathlib import Path

from dkify.template_paths import find_templates_dir as _find_templates_dir

import typer

from dkify import commands
from dkify.agents import INTEGRATIONS

# Public compatibility surface used by configure and its tests.
from dkify.config.registry import (
    MESH_MODES as VALID_MESH_MODES,  # noqa: F401 - configure imports this surface
)
from dkify.mesh import DEFAULT_GH_REMOTE, DEFAULT_HANDOFF_EXPIRY_DAYS

from dkify.output import console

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


#: The one negation in `GITIGNORE_ENTRIES`: `.env.*` also matches the committed template.
ENV_EXAMPLE_RULE = "!.env.example"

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
#
# It does match `.env.example`, the value-free template this scaffold writes and means to be
# committed, so `!.env.example` comes straight after it (DKOSPLAT-98). Without it every
# project ignored its own template, and each fresh clone reported `+ .env.example` as drift.
# `ensure_gitignore` holds that one rule back while `.env.example` sets a value: un-ignoring
# it then would make the values stageable (`env_example_held_values`).
GITIGNORE_ENTRIES: list[str] = [
    "\n# DK - local state files",
    ".dk/debug-e2e-state.json",
    ".dk/debug-sweep-state.json",
    ".dk/debug-sweep-config.json",
    ".dk/specs/*/swarm-state.json",
    ".dk/specs/*/auto-decisions.json",
    # `.dk/telemetry/` — the exporter's local artifacts: the outbox queue
    # (`.dk/telemetry/outbox/`), the append-only sent journal (`sent.jsonl`) and the
    # per-run records. All are local-only and must never be staged (FR-015's sibling:
    # the *artifacts* are local-only, just like the credentials they never contain).
    ".dk/.upgrade-backup/",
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
    "\n# .env.example is the committed, value-free template (values go in .env.local).",
    ENV_EXAMPLE_RULE,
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
    install_mesh: bool = False,
    install_plane: bool = False,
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
            install_mesh=install_mesh,
            install_plane=install_plane,
        )
        # LOAD, don't create. `scaffold_pack` runs earlier in init and records the pack's own
        # rows; starting from a fresh Manifest here silently dropped every one of them, so
        # `dkify pack refresh` had no history for any pack file and could never refresh one.
        m = mf.load(project_root)
        if m.state in ("future", "corrupt", "invalid"):
            return
        m.state = "ok"
        from dkify.scaffold.refresh import record_existing
        for art in plan:
            record_existing(m, art, project_root, __version__)
        from dkify.scaffold.upgrade import _record_extra

        for agent_name, paths in (extras or {}).items():
            integration = INTEGRATIONS[agent_name]()
            volatile = integration.volatile_extras()
            for rel in paths:
                _record_extra(m, project_root, rel, agent=agent_name, volatile=rel in volatile)
        mf.save(project_root, m, dkify_version=__version__)
    except Exception:  # noqa: BLE001, S110  # pragma: no cover — bookkeeping is best-effort
        pass


def retire_distributor_gitignore(project_root: Path, dry: bool) -> bool:
    """Remove only exact legacy rules after distributor retirement succeeds."""
    from dkify.scaffold.safe_paths import safe_project_path

    target = project_root / ".gitignore"
    if not safe_project_path(project_root, target):
        raise OSError("unsafe .gitignore path")
    if not target.exists():
        return False
    current = target.read_bytes()
    legacy = {b".dk/distributor/.venv/", b".dk/distributor/.mypy_cache/",
              b".dk/distributor/.pytest_cache/", b".dk/distributor/.ruff_cache/",
              b".dk/distributor/**/__pycache__/"}
    retained = b"".join(line for line in current.splitlines(keepends=True)
                        if line.rstrip(b"\r\n") not in legacy)
    if current == retained:
        return False
    if not dry:
        target.write_bytes(retained)
    return True


def ensure_gitignore(project_root: Path, *, unignore_env_example: bool = True) -> list[str]:
    """Append missing rules, preserving existing patterns, comments and ordering.

    `unignore_env_example=False` holds back `!.env.example` (and its comment line), which is
    what a project whose `.env.example` sets a value gets: see `may_unignore_env_example`.
    """
    gitignore = project_root / ".gitignore"
    existing = gitignore.read_text() if gitignore.exists() else ""
    # Match on whitespace-split TOKENS, not substrings. The old check was `entry not in text`,
    # which reports `.env` as already present the moment `.env.local` appears anywhere in the
    # file — a rule silently skipped because a longer rule contains it.
    present = set(existing.split())
    # A heading the file already carries is not written again above a rule added under it
    # later; that left a second copy of a section's heading, or one with no rules, at the end.
    comments = {line.strip() for line in existing.splitlines() if line.lstrip().startswith("#")}

    out: list[str] = []
    pending: list[str] = []  # comment/blank lines awaiting a rule that actually gets written
    added: list[str] = []
    for entry in GITIGNORE_ENTRIES:
        stripped = entry.strip()
        if not stripped or stripped.startswith("#"):
            if stripped not in comments:
                pending.append(entry)
            continue
        if stripped in present:
            continue  # keep `pending` — the heading still belongs to the next missing rule
        if stripped == ENV_EXAMPLE_RULE and not unignore_env_example:
            # Its comment and section heading must not drift onto the next section's rule.
            pending.clear()
            continue
        out.extend(pending)
        pending.clear()
        out.append(entry)
        added.append(stripped)

    if not out:
        return added
    with open(gitignore, "a") as f:
        f.write("\n".join(out) + "\n")
    return added


# `KEY=value` or `export KEY=value`. An inline comment needs whitespace before its `#`, as in
# dotenv; `KEY=#x` is the value `#x`.
_ENV_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=(.*)$")
_ENV_INLINE_COMMENT = re.compile(r"\s+#.*$")


def env_example_held_values(project_root: Path) -> list[str]:
    """What in `.env.example` holds a value: `NAME (line N)` per variable, in file order.

    Empty when the file is absent or value-free (`KEY=`, `KEY=""`, `KEY= # note`, comment
    lines). A file dkify cannot read as text, or a link, is reported as one finding rather
    than assumed empty: the answer gates whether the file becomes stageable, so an unknown
    counts as held. Names and line numbers only, never a value. [NOLOG]
    """
    path = project_root / ".env.example"
    if path.is_symlink():
        return [".env.example itself (a symbolic link, so dkify cannot check what it holds)"]
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return [".env.example itself (not readable as UTF-8 text)"]
    held = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        match = _ENV_ASSIGNMENT.match(line)
        if not match:
            continue
        value = _ENV_INLINE_COMMENT.sub("", match.group(2)).strip()
        if value in ("", '""', "''"):
            continue
        held.append(f"{match.group(1)} (line {number})")
    return held


def _env_example_rule_present(project_root: Path) -> bool:
    gitignore = project_root / ".gitignore"
    try:
        return gitignore.is_file() and ENV_EXAMPLE_RULE in gitignore.read_text().split()
    except (OSError, UnicodeDecodeError):
        return False


def may_unignore_env_example(project_root: Path) -> bool:
    """Whether the `.gitignore` contribution carries `!.env.example` for this project.

    Yes when `.env.example` is value-free, and yes when `.gitignore` already has the rule:
    the file is un-ignored then whatever it holds, and dropping the rule from the
    contribution would only move its hash, which `upgrade --check` reads as drift.
    """
    return _env_example_rule_present(project_root) or not env_example_held_values(project_root)


def env_example_refusal(project_root: Path) -> str | None:
    """The warning for a `.env.example` that `ensure_gitignore` keeps ignored, or None.

    None when there is nothing to refuse (`may_unignore_env_example`). Never quotes a
    value. [NOLOG]
    """
    if may_unignore_env_example(project_root):
        return None
    held = env_example_held_values(project_root)
    return (
        ".env.example holds values, so dkify left it gitignored.\n"
        "  dkify un-ignores .env.example, the committed and value-free template, by adding\n"
        f"  `{ENV_EXAMPLE_RULE}` to .gitignore. This one sets {len(held)} value(s): "
        + ", ".join(held) + ".\n"
        "  Un-ignored, `git add -A` would commit them. To clear them:\n"
        "    1. keep each value in .env.local (gitignored), e.g. `cp .env.example .env.local`\n"
        "    2. empty it in .env.example and keep the name: `NAME=`\n"
        "    3. run `dkify upgrade` again; it un-ignores the file once no value is left"
    )


def warn_env_example_refusal(project_root: Path) -> None:
    """Print `env_example_refusal` loudly when there is one (init and upgrade, --check too)."""
    message = env_example_refusal(project_root)
    if message:
        console.print("\n[bold red]WARNING:[/bold red] ", end="")
        console.print(message, markup=False, highlight=False, soft_wrap=True)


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
    mesh_on: bool = False,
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
        if not mesh_on and rel in {".dk/scripts/bash/mesh-git-sync.sh", ".dk/scripts/bash/mesh-status-brief.sh"}:
            continue
        if not plane_on and rel == ".dk/scripts/bash/plane-bootstrap.sh":
            continue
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
            if sf.name == "github-ci.yml":
                continue
            if sf.name == "mesh.md" and not mesh_on:
                continue
            if sf.name == "plane.md" and not plane_on:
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

    # The canonical command bodies + their reference bundle — init rewrites these every run.
    specs = commands.resolve(commands.load_catalog(templates_dir), profile, {})
    for spec in specs:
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
    mesh_on: bool = False,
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
        mesh_on=mesh_on,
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
    ai: str = typer.Option("claude", "--ai", "-a", help="AI agent(s), comma-separated: claude,codex,goose"),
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
    return run_init(
        name=name, ai=ai, force=force, no_git=no_git,
        branch_numbering=branch_numbering, mesh_mode=mesh_mode, mesh_tag=mesh_tag,
        mesh_remote=mesh_remote, mesh_stale_days=mesh_stale_days,
        mesh_default_remote=mesh_default_remote, mesh_read_only=mesh_read_only,
        mesh_handoff_expiry_days=mesh_handoff_expiry_days, distributor=distributor,
        distributor_session_start_hook=distributor_session_start_hook, plane=plane,
        plane_agent=plane_agent, plane_model=plane_model, jev=jev, packs=packs,
        github_ci=github_ci, attribution_mode=attribution_mode, interactive=interactive,
        runtime=runtime, profile=profile,
    )


def run_init(**flags) -> None:
    """Run the ordered init phases with explicit, already-parsed CLI flags."""
    from dkify.scaffold.init_steps import INIT_STEPS, InitCtx

    ctx = InitCtx(**flags)
    from dkify.scaffold.refresh import IncompleteSetupError

    try:
        for step in INIT_STEPS:
            step.run(ctx)
    except IncompleteSetupError as exc:
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(1) from exc
