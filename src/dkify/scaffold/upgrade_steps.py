"""Ordered, behavior-preserving upgrade phases. [NOLOG]"""


from __future__ import annotations

import copy
import json
import shutil
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
import yaml

from dkify.agents import INTEGRATIONS
from dkify.config import (
    default_execution_block,
    default_store_block,
    default_telemetry_block,
    read_config,
    write_config,
)
from dkify.distributor import DEFAULT_DISTRIBUTOR_BLOCK, VESTIGIAL_DISTRIBUTOR_KEYS
from dkify.jev import ensure_jev_block, migrate_legacy_jev_yaml
from dkify.mesh import DEFAULT_HANDOFF_EXPIRY_DAYS
from dkify.scaffold import makefiles

if TYPE_CHECKING:
    from dkify.scaffold.refresh import Artifact
from dkify.scaffold.init import (
    DISTRIBUTOR_MEMORY_FILE,
    SCAFFOLD_TO_DK_ROOT,
    SCAFFOLD_TO_MEMORY,
    SCAFFOLD_TO_TEMPLATES,
    VALID_DISTRIBUTOR_MODES,
    VALID_MESH_MODES,
    _find_templates_dir,
    _read_template,
    default_plane_block,
)

from dkify.output import console


def _merge_settings_json(existing: dict, new: dict) -> tuple[dict, int]:
    """Deep-merge `new` into `existing`, adding only missing entries.

    Returns (merged, additions_count). Entries are matched by their `matcher` field under
    each hook category (PreToolUse, SessionStart, etc.), and within a matching entry the
    `hooks` array is merged by command.

    That second half is the fix for a hook that shares a matcher with one already there.
    Matching on the matcher ALONE skipped the whole entry, so `cross-repo-edit.sh` — which
    rides the same `Edit|Write` entry as `plan-before-edit.sh`, because one blocks an
    unplanned edit and the other warns that the edit leaves the project — could reach a
    fresh `init` and never reach an upgrade. Plan 6.2's first hard trigger was dead in every
    existing project, with the script sitting on disk unwired.

    The conservatism it replaces was the right instinct aimed one level too high: what must
    not be clobbered is a hook a human added, not the entry it happens to live in. So a
    command already present is left exactly as it is, nothing is removed or reordered, and
    only commands dkify ships and the file lacks are appended. The one removal: a command
    dkify ships that appears more than once under an event keeps its first copy (earlier
    upgrades wired `session-name.sh` twice). The count covers additions and removals.
    """
    result = copy.deepcopy(existing) if existing else {}
    hooks_old = result.setdefault("hooks", {})
    hooks_new = new.get("hooks", {})
    added = 0
    for category, entries_new in hooks_new.items():
        entries_old = hooks_old.setdefault(category, [])
        # Upgrades before #298 appended a shipped command to a second same-matcher group, so
        # existing projects run it twice. Drop repeat copies of commands dkify ships (first
        # wins); a hook the user added, duplicated or not, is theirs and stays.
        shipped = {
            h.get("command")
            for e in entries_new if isinstance(e, dict)
            for h in e.get("hooks", []) if isinstance(h, dict)
        }
        seen: set = set()
        for e in entries_old:
            if not (isinstance(e, dict) and isinstance(e.get("hooks"), list)):
                continue
            kept = []
            for h in e["hooks"]:
                command = h.get("command") if isinstance(h, dict) else None
                if command in shipped and command in seen:
                    added += 1
                    continue
                seen.add(command)
                kept.append(h)
            e["hooks"] = kept
        by_matcher = {e.get("matcher"): e for e in entries_old if isinstance(e, dict)}
        # Present anywhere under this event, not just in the entry `by_matcher` picked: two
        # `.*` SessionStart groups (dkify's and the distributor brief) kept only the last,
        # so `session-name.sh` was appended to it again and ran twice.
        present = {
            h.get("command")
            for e in entries_old if isinstance(e, dict) and isinstance(e.get("hooks"), list)
            for h in e["hooks"] if isinstance(h, dict)
        }
        for entry in entries_new:
            missing = [
                h for h in entry.get("hooks", [])
                if isinstance(h, dict) and h.get("command") not in present
            ]
            if not missing:
                continue
            current = by_matcher.get(entry.get("matcher"))
            if current is None:
                entries_old.append({**copy.deepcopy(entry), "hooks": copy.deepcopy(missing)})
                by_matcher[entry.get("matcher")] = entries_old[-1]
                present.update(h.get("command") for h in missing)
                added += 1
                continue
            commands = current.setdefault("hooks", [])
            if not isinstance(commands, list):
                continue
            for hook in missing:
                if hook.get("command") not in present:
                    commands.append(copy.deepcopy(hook))
                    present.add(hook.get("command"))
                    added += 1
    return result, added


#: The `mesh:` block a project should have. Values are the ones `mesh.mesh_config()` applies
#: when a key is absent, so backfilling any of them is a no-op at runtime — the point is that
#: the key becomes visible in the file people edit.
#:
#: `default_remote: None` is deliberate and safe: null means "use whatever remote this dkify
#: ships" (`mesh_config()` reads it as `m.get("default_remote") or DEFAULT_GH_REMOTE`), so an
#: upgraded project keeps following the shipped coordinator instead of being frozen to the URL
#: that happened to be current on the day it was upgraded.
DEFAULT_MESH_BLOCK: dict = {
    "mode": "off",
    "tag": "default",
    "remote": None,
    "default_remote": None,
    "read_only": False,
    "stale_days": 7,
    "handoff_expiry_days": DEFAULT_HANDOFF_EXPIRY_DAYS,
    "session_start_hook": False,
}


def _ensure_mesh_block(config: dict) -> bool:
    """Add a default `mesh:` block, or backfill missing keys into an existing one.

    Return True if changed.

    Backfill, not replace. An existing block's values are the project's — `mode: on-gh-custom`
    with a `remote` set is a decision somebody made and an upgrade that reset it to `off` would
    silently unenrol them from the mesh. Only keys absent from the block are written, which is
    the same rule `_ensure_plane_block` follows for the same reason.

    Before this, the function returned early whenever a `mesh:` block existed at all — so every
    project scaffolded before `default_remote` / `read_only` / `handoff_expiry_days` were added
    could never learn those keys exist. They worked (`mesh_config()` defaults all three), but
    the only way to discover them was to read the source of `dkify`.
    """
    block = config.get("mesh")
    if isinstance(block, dict):
        changed = False
        for key, value in DEFAULT_MESH_BLOCK.items():
            if key not in block:
                block[key] = value
                changed = True
        return changed
    config["mesh"] = dict(DEFAULT_MESH_BLOCK)
    return True


def _preview_extras(
    m: mf.Manifest,
    project_root: Path,
    integration,
    pending: dict[str, bytes],
) -> list[tuple[str, str]]:
    """What `scaffold_extras` WOULD write, as `(rel, added|updated|skipped)`, writing nothing.

    #297. `--check` used to skip the extras loop entirely, because `scaffold_extras` writes.
    So on a goose project `--check` reported one pending file while the real upgrade then
    added three more, and the CI gate this command is meant to be could exit 0 with writes
    pending.

    The method is run for real, against a scratch root holding a copy of what it reads
    (`integration.extras_inputs()`) plus `pending` — the plan's own writes for this agent,
    which the real run lands before its extras (goose globs its recipes to build the
    slash-command block). Each output is then classified exactly as `_record_extra` would
    classify it after the real write, so the two cannot disagree about the count.
    """
    import tempfile

    from dkify.scaffold import manifest as mf

    volatile = integration.volatile_extras()
    with tempfile.TemporaryDirectory(prefix="dkify-extras-") as tmp:
        scratch = Path(tmp)
        for rel in integration.extras_inputs():
            src = project_root / rel
            dst = scratch / rel
            if src.is_dir():
                shutil.copytree(src, dst, symlinks=True)
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        for rel, payload in pending.items():
            dst = scratch / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(payload)

        out: list[tuple[str, str]] = []
        for rel in integration.scaffold_extras(scratch):
            written = scratch / rel
            if not written.is_file():
                continue
            previous = m.entries.get(rel)
            if previous is None:
                outcome = "added"
            elif rel in volatile or previous.sha256 == mf.sha256_file(written):
                outcome = "skipped"
            else:
                outcome = "updated"
            out.append((rel, outcome))
        return out


def _record_extra(
    m: mf.Manifest,
    project_root: Path,
    rel: str,
    *,
    agent: str,
    volatile: bool,
) -> str:
    """Manifest-track one `scaffold_extras` output. Returns added|updated|skipped.

    WHY THIS EXISTS (010 T123 / 009 T081). These files were written on every upgrade
    and recorded nowhere, which produced three symptoms from one cause:

      1. `upgrade` appended each one to `added` unconditionally, so a no-op run
         reported `added: 3` forever. A count that is always wrong is a count people
         stop reading, and it was the loudest thing in the output.
      2. `reconcile_dropped` only reconciles entries the manifest knows, so these
         could never be pruned — `.goose/recipes/dk-status.yaml` stays after the
         recipe stops being generated, and `scaffold_extras` globs that directory to
         build the slash-command block, so an orphan re-registers as a live command.
      3. Nothing could tell a file the user had edited from one dkify wrote, because
         there was no recorded hash to compare against.

    Tracking them fixes all three, and the classification is what makes the count
    honest: a file identical to what we last wrote is `skipped`, not `added`.

    `volatile` entries are recorded and never hash-compared — see `volatile_extras`.
    """
    # BOTH IMPORTED LOCALLY, like every other use in this module. `mf` and
    # `__version__` are not module-level names here, and assuming they were cost
    # three separate NameErrors on the one code path that reaches this helper.
    from dkify import __version__
    from dkify.scaffold import manifest as mf

    path = project_root / rel
    if not path.is_file():
        return "skipped"

    digest = mf.sha256_file(path)
    previous = m.entries.get(rel)
    if previous is None:
        outcome = "added"
    elif volatile or previous.sha256 == digest:
        # A volatile file is "as we left it" by definition — its bytes are a function
        # of where the checkout lives, so a difference says nothing about whether
        # anybody touched it.
        outcome = "skipped"
    else:
        outcome = "updated"

    from dkify.scaffold.refresh import Artifact, _record
    # Supported extras are entirely generated. Historical co-owned paths must never
    # gain whole-file proof even if an old caller supplies one as a generated extra.
    coowned = rel in {"opencode.json", ".mcp.json", ".codex/config.toml",
                      ".goose/extensions.yaml", ".gemini/settings.json", ".qwen/settings.json"}
    if coowned:
        mf.record(m, rel, mf.Entry(sha256=None, cls="merge", source=f"{agent}:scaffold_extras",
                                  agent=agent, version=__version__))
    else:
        _record(m, Artifact(rel, "generated", path.read_bytes, f"{agent}:scaffold_extras",
                            agent=agent, volatile=volatile), digest, __version__)
    return outcome


def _ensure_distributor_block(config: dict, *, mode: str = "off") -> bool:
    """Add a `distributor:` block to the config if missing. Return True if changed.

    Also strips the keys the block no longer declares. That is not tidying: once a key
    stops being declared, `additionalProperties: false` (D104) makes it an ERROR rather
    than something ignored, so every project that ever ran `init` would start failing
    `dkify config validate` over two values dkify itself wrote. Removing a key from a
    schema and removing it from the files on disk are one change, not two.
    """
    if "distributor" in config and isinstance(config["distributor"], dict):
        block = config["distributor"]
        changed = False
        for key in VESTIGIAL_DISTRIBUTOR_KEYS:
            if key in block:
                del block[key]
                changed = True
        # Update mode if caller requested an override
        if mode != "off" and block.get("mode") != mode:
            block["mode"] = mode
            block["session_start_hook"] = mode == "on"
            return True
        return changed
    block = dict(DEFAULT_DISTRIBUTOR_BLOCK)
    block["mode"] = mode
    block["session_start_hook"] = mode == "on"
    config["distributor"] = block
    return True


def _ensure_telemetry_block(config: dict) -> bool:
    """Add a default `telemetry:` block, or backfill missing keys into an existing one.

    Return True if changed.

    Backfill, not replace — the same rule `_ensure_mesh_block` and `_ensure_plane_block`
    follow, for the same reason: a block that exists holds decisions somebody made.
    `enabled: true` with an `org_id` is consent, and an upgrade that reset those to the
    defaults would silently unconsent a project while looking like nothing happened. Only
    keys absent from the block are written — at the top level and inside the `otlp` /
    `events` sinks — so the consent gate always finds the per-sink `enabled` key it reads.
    """
    default = default_telemetry_block()
    block = config.get("telemetry")
    if isinstance(block, dict):
        changed = False
        for key, value in default.items():
            if key not in block:
                block[key] = value
                changed = True
            elif isinstance(value, dict) and isinstance(block[key], dict):
                for sub_key, sub_value in value.items():
                    if sub_key not in block[key]:
                        block[key][sub_key] = sub_value
                        changed = True
        return changed
    config["telemetry"] = default
    return True


def _ensure_execution_block(config: dict) -> bool:
    """Add the `execution:` block at its default, or backfill missing keys into it.

    Backfill, not replace: `mode: interactive` or `escalate: on` is a decision somebody
    made. Written so each option is visible in the file (brief item 5); the readers
    already default them. `escalate` is backfilled OFF — an upgrade must not start
    re-running failed tasks on a pricier model in a project that never asked for it (a new
    project gets `on` from `init`). `dkify config set execution.escalate on` turns it on;
    the backfilled `escalation_chain` is what it climbs.
    """
    default = default_execution_block()
    block = config.get("execution")
    if isinstance(block, dict):
        missing = {k: v for k, v in default.items() if k not in block}
        block.update(missing)
        return bool(missing)
    if block is not None:
        return False  # not a mapping: `config validate` reports it; upgrade does not guess
    config["execution"] = default
    return True


def _migrate_legacy_goose_max_turns(config: dict) -> str | None:
    """Move a pre-3.0 `goose.max_turns` to `execution.goose.max_turns` (#453). Returns a
    one-line `old -> new` description of the change, or None.

    Older scaffolds wrote `goose.max_turns` (usually `null`) and nothing read it. A positive
    int is moved unless `execution.goose.max_turns` is already set, in which case that one
    wins and the legacy key is dropped; a `null` is dropped. Any other value is left where it
    is — moving it would only relocate a `config validate` failure. An `execution.goose`
    that is `null` or not a mapping is replaced by one holding the moved value.
    """
    goose = config.get("goose")
    if not isinstance(goose, dict) or "max_turns" not in goose:
        return None
    raw = goose["max_turns"]
    if raw is None:
        del goose["max_turns"]
        return "goose.max_turns: null -> dropped (it was never read)"
    if type(raw) is not int or raw < 1:
        return None
    execution = config.get("execution")
    if execution is not None and not isinstance(execution, dict):
        return None
    execution = config.setdefault("execution", {})
    target = execution.get("goose")
    if not isinstance(target, dict):
        # A `null` (or any non-mapping, which `config validate` already rejects) is replaced
        # by assignment, as `_ensure_execution_block` does for `execution` itself;
        # `setdefault` would keep the null and the membership test below would raise.
        target = execution["goose"] = {}
    del goose["max_turns"]
    if "max_turns" in target:
        return f"goose.max_turns: {raw} -> dropped (execution.goose.max_turns is already set)"
    target["max_turns"] = raw
    return f"goose.max_turns: {raw} -> execution.goose.max_turns"


def _ensure_store_block(config: dict) -> bool:
    """Add or backfill the `store:` block. Merge-not-clobber nested maps."""
    default = default_store_block()
    block = config.get("store")
    if isinstance(block, dict):
        changed = False
        for key, value in default.items():
            if key not in block:
                block[key] = value
                changed = True
            elif isinstance(value, dict) and isinstance(block.get(key), dict):
                for sub_key, sub_value in value.items():
                    if sub_key not in block[key]:
                        block[key][sub_key] = sub_value
                        changed = True
                    elif isinstance(sub_value, dict) and isinstance(block[key].get(sub_key), dict):
                        for k3, v3 in sub_value.items():
                            if k3 not in block[key][sub_key]:
                                block[key][sub_key][k3] = v3
                                changed = True
        return changed
    config["store"] = default
    return True


def _ensure_plane_block(
    config: dict, *, enable: bool = False, agent: str | None = None,
    model: str | None = None, notes: list[tuple[str, str]] | None = None,
) -> bool:
    """Add or backfill the `plane:` block. Return True if changed.

    Plane is opt-in: the block lands dormant so the dk-plane / dk-business /
    dk-bind commands scaffold for every agent but self-gate until the user flips
    `plane.enabled`, fills `.dk/plane-bindings.yaml`, and bootstraps the vendored
    client at `.dk/plane/`. When `enable=True` (i.e. `dkify upgrade --plane=on`),
    flip `enabled` on.

    For an existing block, backfill any missing top-level keys from the canonical
    default so older projects gain the richer schema (rate limits, profiles,
    populate/lifecycle/overview) without clobbering user-set values.

    Nested mappings (`labels`, `state_map`, …) are backfilled one level down the same
    way, so an existing block gains `labels.verifying` and `state_map.verifying`.

    `stage_maps_to: cycle` was the default before stages became work items (030 FR-018)
    and was the only value ever written, so it is migrated to `work_item`; any other
    value that is not `work_item` is left alone and warned about. Both are appended to
    `notes` as `(kind, message)` with kind `migrated` or `warning`, for the caller to print.

    Also migrates a legacy `linear:` block away (the Linear MCP orchestrator was
    retired in favor of Plane).
    """
    changed = False
    if "linear" in config:
        del config["linear"]
        changed = True
    default = default_plane_block(enabled=enable)
    block = config.get("plane")
    if isinstance(block, dict):
        legacy_spawn = block.pop("spawn_cmd", None)
        if legacy_spawn is not None:
            inferred = str(legacy_spawn).strip().split(maxsplit=1)[0] or None
            legacy_model = block.pop("model", None)
            block.setdefault("driver", {
                "agent": inferred if block.get("enabled") else None,
                "model": legacy_model if block.get("enabled") else None,
            })
            changed = True
        for key, value in default.items():
            if key not in block:
                block[key] = value
                changed = True
            elif isinstance(value, dict) and isinstance(block[key], dict):
                for sub_key, sub_value in value.items():
                    if sub_key not in block[key]:
                        block[key][sub_key] = sub_value
                        changed = True
        stage_maps_to = block.get("stage_maps_to")
        if stage_maps_to == "cycle":
            block["stage_maps_to"] = "work_item"
            changed = True
            if notes is not None:
                notes.append(("migrated", (
                    "plane.stage_maps_to: cycle -> work_item "
                    "(stages are work items under the feature's epic)")))
        elif stage_maps_to != "work_item" and notes is not None:
            notes.append(("warning", (
                f"plane.stage_maps_to: {stage_maps_to!r} is not "
                "supported — the only value is `work_item`; left unchanged")))
        if agent is not None:
            driver = block.setdefault("driver", {"agent": None, "model": None})
            if driver.get("agent") != agent or driver.get("model") != model:
                driver.update(agent=agent, model=model)
                changed = True
        if enable and not block.get("enabled"):
            block["enabled"] = True
            changed = True
        return changed
    config["plane"] = default
    return True


def _gates_nag_applies(path: Path, project_root: Path) -> bool:
    """Whether "dkify ships an updated gates.yaml — compare with the template" is honest here.

    The template is the PYTHON stack's file (#269). A TS, Go or unknown-stack project was
    given its own stack's render at `init`, so pointing it at the Python template on every
    upgrade is noise that sends it the wrong way. Such a file matches its stack's render, or
    was edited on purpose; either way there is nothing to compare. The stack hint
    (`stack.preset_hint`) is what speaks to a real mismatch.
    """
    from dkify.scaffold.stack import detect_stack, render_gates_yaml

    stack = detect_stack(project_root)
    if stack.name != "python":
        return False
    try:
        template = (_find_templates_dir() / "scaffold" / "gates.yaml").read_text()
        return path.read_text() != render_gates_yaml(template, stack)
    except OSError:
        return False


def _seed_update_pointer(art: Artifact, templates_dir: Path) -> str | None:
    """Where to point someone at dkify's newer version of a kept seed, or `None` to say
    nothing rather than point somewhere wrong.

    File-backed seeds (`distributor.yaml`, `prices.yaml`) are copied byte for byte from a
    template (`_file_artifact`'s `source` is `templates/<rel-to-templates-dir>`), so the
    useful pointer is the INSTALLED template path — the same `templates_dir` this very run
    resolved via `_find_templates_dir()` — not a repo-relative guess (`templates/scaffold/
    distributor.yaml`) that is simply wrong once dkify is installed from a wheel rather than
    run from a checkout.

    `.dk/models.yaml` is rendered from `dkify.agents.models.DEFAULT_MODELS` (`source` is the
    Python symbol `dkify.agents.models:DEFAULT_MODELS`, not a template path), and no command
    renders, prints, or diffs it today — `dkify models …` is the OpenRouter catalog
    scorecard, an unrelated feature. Naming a command that does not exist would be worse than
    naming nothing, so this returns `None` for it.
    """
    if art.source.startswith("templates/"):
        return str(templates_dir / art.source[len("templates/") :])
    return None


def _print_app_untracked(outcome) -> None:
    """A hand-made file where a harness renders, or where a pending pack rename renders: never
    adopted, never a pre-manifest file (`refresh.apply`'s `never_adopt`)."""
    console.print(
        f"\n[yellow]?[/yellow] {outcome.artifact.rel}: a file dkify did not write sits where "
        f"{outcome.artifact.owner} renders: move it aside and rerun `dkify upgrade`, or "
        "`dkify upgrade --force` to replace it (backed up first).",
        highlight=False, soft_wrap=True,
    )


def _adopt_summary(report, added: list[str], extras_updated: list[str], blocked: list[str],
                   *, verbose: bool) -> None:
    """What `--adopt` did — wrote the manifest — and what it left for `dkify upgrade` (#287).

    Every other entry in `added` is a legacy path previewed under `dry`, not a write.
    """
    wrote = [p for p in added if p == ".dk/manifest.json"]
    pending = [o.artifact.rel for o in report.outcomes if o.note == "pending"]
    pending += [p for p in added if p != ".dk/manifest.json"] + list(extras_updated)
    adopted = [o for o in report.outcomes if o.note == "adopted"]

    console.print("\n[bold]Adopt summary[/bold]  [dim](only .dk/manifest.json is written)[/dim]")
    console.print(f"  [dim]adopted[/dim]:   {len(adopted)}  [dim](on disk with no record; recorded, left as they are)[/dim]")
    console.print(f"  [cyan]pending[/cyan]:   {len(pending)}  [dim](adds and updates for `dkify upgrade`)[/dim]")
    if verbose:
        for rel in pending:
            console.print(f"    [cyan]>[/cyan] {rel}")
    for o in report.outcomes:
        if o.note == "not adopted":
            _print_app_untracked(o)
    for reason in blocked:
        console.print(f"\n[yellow]Blocked:[/yellow] {reason}")
    if wrote:
        console.print("\n[green]Manifest written.[/green] Commit .dk/manifest.json, then run "
                      "[cyan]dkify upgrade[/cyan]" + (" to apply the pending changes." if pending else "."))
    else:
        console.print("\n[green]Manifest already current.[/green]")




from dataclasses import dataclass, field
from collections.abc import Callable
from dkify.scaffold import manifest as mf
from dkify.scaffold.refresh import Artifact, Orphan, Report
from dkify.config.lane_migrate import LaneMigration
from dkify import __version__


@dataclass(frozen=True)
class PackRename:
    """A pack render at its dotted command path (`cap.setup`), and its dashed successor.

    `action` is `removed` when the dotted file is still what dkify wrote (or is gone), so
    it and its row go; `kept` when it was edited, so it and its row stay (FR-034).
    """

    old: str
    new: str
    action: str
    owner: str = ""


@dataclass
class UpgradeCtx:
    project_root: Path
    verbose: bool = False
    distributor: str = ""
    plane: str = ""
    plane_agent: str | None = None
    plane_model: str | None = None
    check_only: bool = False
    force: bool = False
    adopt: bool = False
    show_diff: bool = False
    refresh_packs: bool = False
    no_rehome: bool = False
    fix_hint: str = "dkify upgrade"
    dry: bool = False
    stopped: bool = False
    config: dict = field(default_factory=dict)
    agents: list[str] = field(default_factory=list)
    templates_dir: Path | None = None
    manifest: mf.Manifest | None = None
    effective_distributor_mode: str = "off"
    install_distributor: bool = False
    install_plane: bool = False
    core_plan: list[Artifact] = field(default_factory=list)
    pack_plan: list[Artifact] = field(default_factory=list)
    backup_dir: Path | None = None
    report: Report | None = None
    dropped: list[Orphan] = field(default_factory=list)
    held_for_dkd: str | None = None
    lanes_done: LaneMigration | None = None
    jev_migrated: list[str] | None = None
    pin_blocked: bool = False
    target_version: str = ""
    command_projection: dict[str, str] | None = None
    command_migration_ready: bool = False
    migrated_commands: list = field(default_factory=list)
    config_changed: bool = False
    target_config_changed: bool = False
    clear_disabled_reviewer: bool = False
    sparse_sources: dict = field(default_factory=dict)
    added: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    extras_updated: list[str] = field(default_factory=list)
    #: Spec 015: the app render plan, the command registry it was checked against, and the
    #: `app:` owners to reconcile although they plan no files (FR-019).
    app_plan: list[Artifact] = field(default_factory=list)
    registry: Any = None
    vanished: frozenset[str] = frozenset()
    handover: dict = field(default_factory=dict)
    #: Spec 015 FR-034: each dotted pack render and what `upgrade` does with it, and the
    #: pack command plans that write the dashed renders when `--packs` is not given.
    pack_renames: list[PackRename] = field(default_factory=list)
    pack_rename_plan: list[Artifact] = field(default_factory=list)

    @classmethod
    def from_flags(cls, root: Path, **flags) -> "UpgradeCtx":
        ctx = cls(project_root=root, **flags)
        ctx.dry = ctx.check_only or ctx.adopt
        return ctx

    def install_if_missing(self, dest: Path, src: Path, *, executable: bool = False) -> None:
        project_root, dry = self.project_root, self.dry
        added, skipped = self.added, self.skipped
        if dest.exists():
            skipped.append(str(dest.relative_to(project_root)))
            return
        if dry:
            # `--check` is a promise that running it changes nothing. These legacy paths
            # (distributor + plane vendoring, per-agent extras) are not manifest-governed yet,
            # so the guard has to be here rather than in `refresh.apply`.
            added.append(str(dest.relative_to(project_root)))
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        if executable:
            dest.chmod(dest.stat().st_mode | stat.S_IEXEC)
        added.append(str(dest.relative_to(project_root)))

    def vendor_guarded(self, tree: str) -> None:
        """Re-vendor one of `pack.VENDORED_TREES`, reporting a divergence instead of raising.

        WHY THIS EXISTS AT ALL. `.dk/distributor/` was `if src.is_dir() and not dst.exists()` —
        install-if-absent, never refreshed — while `.dk/plane/` was re-vendored every run and
        `.dk/runtime-base/` was re-vendored behind an orphan guard. Three vendored trees, three
        different policies, and the one that was frozen is the largest: a provider layer talking
        to three paid APIs, the router, the gates and the price table. A provider fix or a
        pricing correction shipped in dkify reached no existing project at all — every project
        ran whatever version it was born at, and nothing anywhere said so.

        CAUGHT, NOT PROPAGATED, for the reason the runtime-base call below already records:
        divergence is a real and expected state for a project that added something under a
        vendored tree and has not upstreamed it. Uncaught, one such tree would end the whole
        upgrade in a traceback and the project could not pick up any of the other changes until
        it was resolved. It is one finding among many; report it, name the fix, let the rest land.
        """
        project_root, templates_dir = self.project_root, self.templates_dir
        dry, force, backup_dir = self.dry, self.force, self.backup_dir
        added, skipped, blocked = self.added, self.skipped, self.blocked
        from dkify.packs import (
            VENDORED_TREES,
            VendoredTreeDivergence,
            vendor_tree,
            vendored_divergence_message,
            vendored_orphans,
            vendored_retired,
            _retired_edited,
        )

        from dkify.packs import _tree_differs

        template_rel, dst_rel = VENDORED_TREES[tree]
        src = templates_dir / template_rel
        if not src.is_dir():
            return
        dst = project_root / dst_rel
        existed = dst.exists()
        edited_retired = _retired_edited(tree, src, dst) if existed else []
        try:
            if dry:
                # `--check` promises to write nothing, and the vendor writes. Computing the
                # orphans and the diff only reads, so both are still reported.
                orphans = vendored_orphans(tree, project_root, templates_dir)
                if orphans:
                    raise VendoredTreeDivergence(
                        vendored_divergence_message(tree, project_root, orphans)
                    )
                changed = (
                    not existed
                    or _tree_differs(src, dst)
                    or bool(vendored_retired(tree, project_root, templates_dir))
                )
            else:
                orphans = vendored_orphans(tree, project_root, templates_dir)
                if orphans and force and backup_dir is not None:
                    # `--force` means what its help says: overwrite, having backed up. The
                    # files the refresh would delete are copied to the backup first, then
                    # removed, and the tree vendors normally — its venv left standing.
                    for rel in orphans:
                        target = dst / rel
                        if target.is_file() and not target.is_symlink():
                            saved = backup_dir / dst_rel / rel
                            saved.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(target, saved)
                            target.unlink()
                changed = vendor_tree(tree, project_root, templates_dir, backup_dir=backup_dir)
        except VendoredTreeDivergence as e:
            blocked.append(str(e))
            return
        # Reported only when it moved. An unconditional "(refreshed)" line is what stops the
        # summary ever reading `Already up to date` on a distributor-enabled project, and a
        # summary that always has an entry in it is one people stop reading.
        if not changed:
            skipped.append(dst_rel)
        else:
            added.append(f"{dst_rel}/ (refreshed)" if existed else dst_rel)
            for rel in edited_retired:
                action = "would back up" if dry else "backed up"
                added.append(f"{dst_rel}/{rel} (edited retired file: {action})")
                console.print(f"[yellow]{dst_rel}/{rel}: edited retired file {action} before refresh[/yellow]", highlight=False)


def preflight(ctx: UpgradeCtx) -> None:
    check_only = ctx.check_only
    force = ctx.force
    adopt = ctx.adopt
    distributor = ctx.distributor
    plane = ctx.plane
    plane_agent = ctx.plane_agent
    config = ctx.config
    agents = ctx.agents
    effective_distributor_mode = ctx.effective_distributor_mode
    install_distributor = ctx.install_distributor
    install_plane = ctx.install_plane
    templates_dir = ctx.templates_dir
    dry = ctx.dry
    added, skipped = ctx.added, ctx.skipped
    extras_updated, blocked = ctx.extras_updated, ctx.blocked
    # Two flag pairs that cannot both be honoured. Rejected rather than silently resolved,
    # because either resolution is a defensible guess and guessing about `--force` is how a
    # tool overwrites something the operator was only asking about.
    if check_only and force:
        console.print("[red]--check and --force contradict each other: one writes nothing, the other overwrites.[/red]")
        raise typer.Exit(1)
    if adopt and force:
        console.print("[red]--adopt and --force contradict each other: adopt exists to avoid overwriting.[/red]")
        raise typer.Exit(1)

    project_root = ctx.project_root
    dk_dir = project_root / ".dk"
    if not dk_dir.exists():
        console.print("[red]No .dk/ directory found. Run `dkify init <name>` first.[/red]")
        raise typer.Exit(1)

    from dkify.pin import PinRefusal, upgrade_version
    try:
        ctx.target_version = upgrade_version(project_root)
    except PinRefusal as exc:
        console.print(str(exc), markup=False)
        raise typer.Exit(1) from None

    config_path = dk_dir / "config.yaml"
    if config_path.is_symlink():
        console.print(".dk/config.yaml is a symlink; upgrade its owner instead.")
        raise typer.Exit(1)
    if not config_path.exists():
        # A `.dk/` with no `config.yaml` predates dkify's config file altogether — the
        # "rocksteady" shape: a repo that carries a `.dk/` directory and a root `CLAUDE.md`
        # but never had a config seeded, so there is nothing here to merge into.
        _contents = sorted(f"{p.name}/" if p.is_dir() else p.name for p in dk_dir.iterdir())
        if check_only:
            # `--check` promises to write nothing, and the adopt seed below writes. Report the
            # drift and let CI decide, exactly like every other `--check` drift path.
            console.print(
                f"[red].dk/config.yaml not found ({', '.join(_contents) or 'empty'})[/red] — "
                "[cyan]dkify upgrade --adopt[/cyan] would seed a minimal config + manifest."
            )
            raise typer.Exit(1)
        if not adopt:
            # FR-001: without `--adopt`, exit non-zero with a diagnosis that names the files
            # `.dk/` actually contains and the next command. Never route this state to
            # `init --force` — that overwrites, and the whole point of adopt is that it does not.
            console.print(
                f"[red].dk/config.yaml not found.[/red]\n"
                f"  `.dk/` currently contains: {', '.join(_contents) or '(nothing)'}\n"
                f"  This is a dkify project that predates `.dk/config.yaml`; there is no config to upgrade.\n"
                f"  Next step:\n"
                f"    [cyan]dkify upgrade --adopt[/cyan]   — seeds a minimal config + manifest, writes nothing else\n"
                f"    [cyan]dkify init --force[/cyan]        — fresh scaffold (backs up non-scaffold files first)"
            )
            raise typer.Exit(1)

        # `--adopt` over a config-less `.dk/`: seed a minimal config + manifest and stop.
        # Deliberately SEEDS, not merges — the normal path below adds mesh/distributor/plane/
        # packs blocks, rewrites .gitignore and rehomes paths, none of which is "minimal" and
        # none of which belongs in a first touch of a repo that predates config.yaml. The
        # seeded project is not born invalid: `name`, `ai`, `version` is a config
        # `read_config`/`doctor`/later `upgrade` all understand, and the manifest is valid.
        _seed = {"name": project_root.name, "ai": ["claude"], "version": __version__}
        config_path.write_text(yaml.dump(_seed, default_flow_style=False, sort_keys=False))
        mf.save(project_root, mf.load(project_root), dkify_version=__version__)
        console.print(
            "\n[bold]Adopted a config-less .dk/[/bold]\n"
            "  Seeded [cyan].dk/config.yaml[/cyan] (minimal: name, ai, version) and "
            "[cyan].dk/manifest.json[/cyan]. Nothing else was written.\n"
            "  Run [cyan]dkify upgrade --adopt[/cyan] once more to record the scaffold, then "
            "commit .dk/manifest.json."
        )
        ctx.stopped = True
        return

    config = read_config(project_root)  # T027
    agents = config.get("ai", ["claude"])
    if isinstance(agents, str):
        agents = [agents]
    if not isinstance(agents, list) or not agents or any(not isinstance(a, str) for a in agents):
        console.print("[red].dk/config.yaml:ai must be a nonempty list of supported agents.[/red]")
        raise typer.Exit(1)
    retired = {"cursor", "gemini", "opencode", "qwen"}
    unknown = [a for a in agents if a not in INTEGRATIONS and a not in retired]
    if unknown:
        console.print(f"[red].dk/config.yaml:ai has unknown agent(s): {', '.join(unknown)}.[/red]")
        raise typer.Exit(1)
    supported = list(dict.fromkeys(a for a in agents if a in INTEGRATIONS))
    if not supported:
        console.print("[red].dk/config.yaml:ai has no supported agent. Select claude, codex, or goose with `dkify config set ai '[claude,codex,goose]'` or `dkify configure --non-interactive 'ai=[claude,codex,goose]'`, then rerun upgrade.[/red]")
        raise typer.Exit(1)
    if supported != agents:
        if config_path.is_symlink():
            console.print("[red].dk/config.yaml is a symlink; select supported ai targets in its owner before upgrade.[/red]")
            raise typer.Exit(1)
        config["ai"] = supported
        agents = supported
        ctx.target_config_changed = True
        ctx.added.append(".dk/config.yaml:ai (retired targets removed)")
        console.print(f"[cyan]{'would migrate' if ctx.dry else 'migrating'} .dk/config.yaml:ai to {', '.join(supported)}[/cyan]")

    if distributor and distributor not in VALID_DISTRIBUTOR_MODES:
        console.print(f"[red]Invalid --distributor: {distributor}. Must be one of {', '.join(VALID_DISTRIBUTOR_MODES)}.[/red]")
        raise typer.Exit(1)

    # Resolve the effective distributor mode for THIS upgrade run:
    # - If user passed --distributor on/off, use it (and persist to config later).
    # - Otherwise read the existing block.
    if distributor:
        effective_distributor_mode = distributor
    else:
        effective_distributor_mode = (config.get("distributor") or {}).get("mode") or "off"
    install_distributor = effective_distributor_mode == "on"

    # Resolve the effective Plane mode for THIS run (mirrors the distributor flow):
    # explicit --plane wins, else fall back to the existing plane.enabled flag.
    if plane and plane not in VALID_DISTRIBUTOR_MODES:
        console.print(f"[red]Invalid --plane: {plane}. Must be one of {', '.join(VALID_DISTRIBUTOR_MODES)}.[/red]")
        raise typer.Exit(1)
    if plane:
        install_plane = plane == "on"
    else:
        install_plane = bool((config.get("plane") or {}).get("enabled"))
    plane_block = config.get("plane") or {}
    configured_plane_agent = (plane_block.get("driver") or {}).get("agent")
    if not install_plane and configured_plane_agent in retired:
        console.print("[yellow].dk/config.yaml:plane.driver.agent is an inert retired target; select a supported --plane-agent before enabling Plane.[/yellow]")
    if install_plane and (plane_agent or configured_plane_agent) not in INTEGRATIONS:
        console.print("[red].dk/config.yaml:plane.driver.agent requires an explicit supported --plane-agent in the ai list.[/red]")
        raise typer.Exit(1)
    if install_plane and not (plane_agent or configured_plane_agent):
        legacy = " Legacy plane.spawn_cmd cannot be used for dispatch." if plane_block.get("spawn_cmd") else ""
        console.print(
            "[red]Enabling Plane requires --plane-agent (or plane.driver.agent)."
            f"{legacy}[/red]"
        )
        raise typer.Exit(1)
    if plane_agent and plane_agent not in agents:
        console.print("[red]--plane-agent must also be present in the project's ai list.[/red]")
        raise typer.Exit(1)

    # These fields select execution targets, unlike model/provider names. An
    # enabled reviewer or routing candidate needs an operator choice, not a
    # guessed replacement. An inert disabled reviewer can be cleared safely.
    gates_path = dk_dir / "gates.yaml"
    if gates_path.is_file():
        try:
            from dkify.config.resolve import read_raw

            gates = read_raw(".dk/gates.yaml", project_root) or {}
        except (ValueError, yaml.YAMLError):
            gates = None  # Existing config diagnostics own malformed YAML.
        reviewer = gates.get("reviewer") if isinstance(gates, dict) else None
        if isinstance(reviewer, dict) and reviewer.get("agent") in retired:
            if gates_path.is_symlink():
                console.print("[red].dk/gates.yaml is a symlink with a retired reviewer; edit its owner before upgrade.[/red]")
                raise typer.Exit(1)
            if reviewer.get("enabled"):
                console.print("[red].dk/gates.yaml:reviewer.agent selects a retired target. Set a supported reviewer with `dkify config set gates.reviewer.agent <agent>`, or clear it with `dkify config set gates.reviewer.agent null` and explicitly disable review.[/red]")
                raise typer.Exit(1)
            ctx.clear_disabled_reviewer = True
            ctx.added.append(".dk/gates.yaml:reviewer.agent (disabled retired target cleared)")
            console.print(f"[cyan]{'would clear' if ctx.dry else 'clearing'} .dk/gates.yaml:reviewer.agent (disabled retired target)[/cyan]")
    routing_path = dk_dir / "routing.yaml"
    if routing_path.is_file():
        try:
            from dkify.config.resolve import read_raw

            routing = read_raw(".dk/routing.yaml", project_root) or {}
        except (ValueError, yaml.YAMLError):
            routing = None  # Do not turn an existing malformed policy into a traceback.
        if isinstance(routing, dict):
            stale = [f"candidates[{i}].agent" for i, row in enumerate(routing.get("candidates") or [])
                     if isinstance(row, dict) and row.get("agent") in retired]
            reviewer = routing.get("reviewer") or {}
            if isinstance(reviewer, dict) and reviewer.get("agent") in retired:
                stale.append("reviewer.agent")
            if stale:
                console.print(f"[red].dk/routing.yaml has retired target selections at {', '.join(stale)}. Explicitly remove or replace those rows before upgrade.[/red]")
                raise typer.Exit(1)

    templates_dir = _find_templates_dir()
    # `--adopt` writes `.dk/manifest.json` and nothing else (#287), so every legacy write path
    # below that `--check` already guards is guarded for it too. `check_only` alone still
    # decides the summary wording and the exit code.
    dry = ctx.dry
    manifest_obj = mf.load(project_root)
    if manifest_obj.state == "future":
        console.print(
            f"[red].dk/manifest.json was written by a newer dkify (schema {manifest_obj.schema}; "
            f"this build understands {mf.SCHEMA_VERSION}).[/red]\n"
            "  Refusing to interpret it — upgrading dkify is the fix: [cyan]pip install -U dkify[/cyan]"
        )
        raise typer.Exit(1)
    if manifest_obj.state == "invalid":
        console.print(mf.refusal(manifest_obj), style="red", markup=False, soft_wrap=True)
        raise typer.Exit(1)
    if manifest_obj.state == "corrupt":
        console.print(
            "[yellow].dk/manifest.json is unreadable; treating every file as yours for this run.[/yellow]\n"
            "  Nothing will be overwritten. [cyan]dkify upgrade --adopt[/cyan] rebuilds it."
        )
    ctx.config = config
    ctx.agents = agents
    ctx.effective_distributor_mode = effective_distributor_mode
    ctx.install_distributor = install_distributor
    ctx.install_plane = install_plane
    ctx.templates_dir = templates_dir
    ctx.manifest = manifest_obj


#: Amendment A003, stated with every collision refusal so the user can see why a name
#: that is not an exact duplicate is still refused.
NAMESPACE_OVERLAP_RULE = (
    "Command namespaces may not overlap on a dash prefix, in either order: a harness "
    "`ci-tools` is refused while pack `ci` is installed, exactly as a pack `ci` would be "
    "refused while harness `ci-tools` exists, and harnesses `data` and `data-set` cannot "
    "coexist (spec 015 amendment A003)."
)


@dataclass(frozen=True)
class AppHarnessGate:
    """What the `app_harnesses` step hands on once every harness has passed."""

    plan: list
    registry: Any
    vanished: frozenset[str]
    #: Pristine rows of a vanished `app:` owner at a path a successor harness now renders:
    #: rel -> the successor's artifact. The row is handed over, never counted as a collision.
    handover: dict = field(default_factory=dict)


def refuse_app_errors(errors: list[str], *, namespace: bool) -> None:
    """Print every error, then refuse the whole run before it writes anything (FR-020).

    `namespace` adds amendment A003's rule, for a refusal the registry made; a path
    collision is not a namespace overlap and does not get it.
    """
    console.print(f"[red]harness/: {len(errors)} error(s); refusing before any write.[/red]")
    for error in errors:
        console.print(f"  {error}", markup=False, highlight=False, soft_wrap=True)
    if namespace:
        console.print(NAMESPACE_OVERLAP_RULE, markup=False, highlight=False, soft_wrap=True)
    raise typer.Exit(1)


def app_harness_gate(project_root: Path, templates_dir: Path, agents: list[str],
                     manifest: mf.Manifest, *, extra_packs: dict[str, dict] | None = None,
                     other_paths: dict[str, str] | None = None, warn: bool = True,
                     ) -> AppHarnessGate:
    """Assess every harness (`app_harness.assess`) and refuse on any error.

    Shared by init and upgrade (T009, T010). It only reads. Any error of any harness
    refuses the whole run with every error printed (FR-020), under `--check` too, and
    before the caller writes anything. The registry decides every namespace refusal
    (`collisions(..., harnesses=...)` trial-registers each harness on a copy of it), so no
    harness the registry refuses can reach the plan that is applied.

    `extra_packs`, `other_paths` and the handover of a vanished owner's pristine rows are
    `assess`'s. `warn=False` skips the override warnings (a re-check that already printed
    them).

    `vanished` counts a harness whose `harness.yaml` is gone. An empty `harness/<name>/`
    (an un-checked-out submodule, say) is therefore removed, and its pristine renders
    are pruned like any other removed harness's (FR-019).
    """
    from dkify.app_harness import assess, override_warnings

    found = assess(project_root, templates_dir, agents, manifest,
                   extra_packs=extra_packs, other_paths=other_paths)
    if found.registry is None:
        # No harness and no app rows: nothing to plan, and nothing printed (SC-006).
        return AppHarnessGate([], None, frozenset())
    errors = found.errors()
    if errors:
        refuse_app_errors(errors, namespace=found.namespace)
    if warn:
        for rel in override_warnings(project_root, found.harnesses):
            console.print(
                f"[yellow]warning: {rel} is ignored: app commands have no override layer; "
                "the render comes from the harness SKILL.md (FR-012)[/yellow]",
                highlight=False, soft_wrap=True,
            )
    # Only a harness whose harness.yaml is gone is reconciled with no files. A harness
    # with zero skills is invalid and has already refused the run above; it never prunes
    # (spec 015 amendment A004).
    return AppHarnessGate(found.plan, found.registry, found.vanished, found.handover)


def handover_notes(manifest: mf.Manifest, handover: dict) -> list[str]:
    """One line per row a successor harness will take over from a removed owner."""
    return [f"{rel} (manifest row {manifest.entries[rel].owner} -> {art.owner})"
            for rel, art in sorted(handover.items()) if rel in manifest.entries]


def record_handover(manifest: mf.Manifest, report: Report, handover: dict,
                    version: str) -> None:
    """Move a handed-over row to its successor once the file is known to be its render.

    Nothing is moved before `apply` runs, so no manifest save in between (`commands`,
    `--adopt`) can persist a row whose `source_sha256` describes a source the bytes did
    not come from. A render `apply` wrote was already recorded under the successor. What
    is left is a render whose bytes were already exactly the successor's (up to date):
    it is recorded here, with the hash it has.
    """
    from dkify.scaffold.refresh import Status, _record

    for o in report.of(Status.UPTODATE, Status.CONVERGED):
        art = handover.get(o.artifact.rel)
        entry = manifest.entries.get(o.artifact.rel)
        if art is not None and entry is not None and entry.owner != art.owner:
            _record(manifest, art, entry.sha256, version)


def _shipped_pack(registry: dict[str, dict], slug: str) -> dict | None:
    """The manifest this wheel ships for an installed pack slug, or None."""
    return registry.get(slug) or next(
        (m for m in registry.values() if m.get("slug") == slug), None
    )


def _pack_plan(ctx: UpgradeCtx) -> tuple[list, list[str]]:
    """The installed packs' refresh plan (`--packs`), and a message per pack it lacks."""
    from dkify.packs import available_packs
    from dkify.scaffold.artifacts import build_pack_plan

    plan: list = []
    blocked: list[str] = []
    registry = available_packs(ctx.templates_dir)
    for slug in ctx.config.get("packs") or []:
        entry = _shipped_pack(registry, slug)
        if entry is None:
            blocked.append(
                f"pack '{slug}' is installed but this dkify ships no template for it, "
                f"so its files cannot be refreshed. Its own .dk/packs/{slug}/pack.yaml still "
                f"describes it for `dkify check`."
            )
            continue
        plan.extend(build_pack_plan(ctx.project_root, slug, entry, ctx.templates_dir,
                                    agents=ctx.agents))
    return plan, blocked


def app_harnesses(ctx: UpgradeCtx) -> None:
    """Spec 015: block on any harness error before the first write (`commands`).

    Under `--packs` the pack plan's paths are checked here too: a pack plan is a pure
    function of the templates, so it is known now, before any step writes.
    """
    other = None
    if ctx.refresh_packs and (ctx.project_root / "harness").is_dir():
        other = {a.rel: a.owner for a in _pack_plan(ctx)[0]}
    gate = app_harness_gate(ctx.project_root, ctx.templates_dir, ctx.agents, ctx.manifest,
                            other_paths=other)
    ctx.app_plan = gate.plan
    ctx.registry = gate.registry
    ctx.vanished = gate.vanished
    if gate.handover and not ctx.adopt:
        # `--adopt` records what is on disk and writes no render, so it hands nothing
        # over: the row stays with its old owner until an upgrade writes the file.
        ctx.handover = gate.handover
        for note in handover_notes(ctx.manifest, gate.handover):
            ctx.added.append(note)
            console.print(f"{'would hand over' if ctx.dry else 'handing over'} {note}",
                          markup=False, highlight=False)


def pack_command_ids(ctx: UpgradeCtx) -> None:
    """Spec 015 FR-034: move an installed pack's dotted command renders to dashed IDs.

    Decided per manifest row, whatever `--packs` says: a generated row owned by
    `pack:<slug>` at the render path of one of the pack's legacy dotted IDs
    (`.claude/skills/cap.setup/SKILL.md`, `.goose/recipes/cap.setup.yaml`) is a rename.
    A pristine one (or one already gone) is scheduled for removal with its row; an edited
    one is reported and kept with its row. Nothing is written here.

    The dashed renders come from the ordinary pack plan. Without `--packs` only the pack's
    command surface and its installed `pack.yaml` are planned, so a bare upgrade renames
    exactly as `upgrade --packs` does, and the context block names the dashed IDs. With
    those files planned, `reconcile_dropped` removes the pristine dotted renders by the
    rule it applies to every generated render, so it removes exactly what is scheduled.

    A pack this wheel ships no template for is left alone: its dashed renders cannot be
    written, so its dotted ones are all it has.
    """
    from dkify.command_registry import pack_command_ids as _pack_ids
    from dkify.packs import available_packs
    from dkify.scaffold.artifacts import build_pack_plan

    root, manifest = ctx.project_root, ctx.manifest
    shipped = available_packs(ctx.templates_dir)
    for slug in ctx.config.get("packs") or []:
        pack = _shipped_pack(shipped, slug) if isinstance(slug, str) else None
        if pack is None:
            continue
        owner = f"pack:{slug}"
        _, aliases = _pack_ids(slug, pack)
        moves: dict[str, str] = {}
        for agent in ctx.agents:
            integration_cls = INTEGRATIONS.get(agent)
            if integration_cls is None:
                continue
            integration = integration_cls()
            for dotted, dashed in aliases.items():
                old = integration.command_path(root, dotted).relative_to(root).as_posix()
                entry = manifest.entries.get(old)
                if entry is not None and entry.owner == owner and entry.cls == "generated":
                    new = integration.command_path(root, dashed).relative_to(root).as_posix()
                    moves[old] = new
        if not moves:
            continue
        for old, new in sorted(moves.items()):
            on_disk = mf.sha256_file(root / old)
            pristine = on_disk is None or on_disk == manifest.entries[old].sha256
            ctx.pack_renames.append(PackRename(old, new, "removed" if pristine else "kept",
                                               owner))
        if not ctx.refresh_packs:
            # The installed `pack.yaml` rides along only while a removal is pending: once
            # only edited renders are left, re-planning it would conflict on every run if
            # it was edited too. Its prose and runtime wait for `--packs` (see `summary`).
            pending = any(r.action == "removed" for r in ctx.pack_renames
                          if r.old in moves)
            source = f"templates/packs/{pack.get('name', slug)}/pack.yaml"
            ctx.pack_rename_plan.extend(
                a for a in build_pack_plan(root, slug, pack, ctx.templates_dir,
                                           agents=ctx.agents)
                if a.agent is not None or (pending and a.source == source)
            )


def commands(ctx: UpgradeCtx) -> None:
    from dkify.scaffold.command_migration import plan_migration, apply_migration
    from dkify.command_bodies import MIGRATION
    plan = plan_migration(ctx.project_root, ctx.manifest, ctx.templates_dir)
    if plan.blocked:
        for reason in plan.blocked:
            console.print(reason, markup=False)
        # Refuse the batch before rendering or any body mutations, even under force.
        raise typer.Exit(1)
    ctx.command_projection = plan.projected
    for action in plan.actions:
        note = (f"{action.rel}: kept your edit as an override at {action.destination}; "
                "commit this override before hosted execution" if action.destination else
                f"{action.rel}: remove legacy command body")
        ctx.added.append(note)
        console.print(('would migrate ' if ctx.dry else 'migrate ') + note, markup=False)
    if MIGRATION not in ctx.manifest.migrations:
        ctx.added.append('command-bodies-v1 migration completion')
    if not ctx.dry:
        try:
            apply_migration(ctx.project_root, plan, ctx.manifest)
        except OSError as exc:
            console.print(f'Command migration blocked: {exc}', markup=False)
            raise typer.Exit(1) from exc
    ctx.command_migration_ready = True


def core_plan(ctx: UpgradeCtx) -> None:
    project_root = ctx.project_root
    config = ctx.config
    agents = ctx.agents
    templates_dir = ctx.templates_dir
    install_distributor = ctx.install_distributor
    install_plane = ctx.install_plane
    refresh_packs = ctx.refresh_packs
    force = ctx.force
    dry = ctx.dry
    added = ctx.added
    blocked = ctx.blocked
    manifest_obj = ctx.manifest
    from dkify.scaffold.artifacts import build_core_plan, build_pack_plan
    from dkify.scaffold.refresh import Status
    # The 2.x `AGENTS.md -> CLAUDE.md` link, when CLAUDE.md holds only dkify's block: made a
    # real file BEFORE planning, so AGENTS.md gets the block and CLAUDE.md the pointer.
    from dkify.scaffold.context import repair_agents_link

    if repair_agents_link(project_root, agents, dry=dry):
        added.append("AGENTS.md (symlink to CLAUDE.md replaced by a real file)")

    from copy import deepcopy
    render_config = deepcopy(config)
    _ensure_distributor_block(render_config, mode=ctx.effective_distributor_mode)
    core_plan = build_core_plan(
        project_root,
        render_config,
        templates_dir,
        agents=agents,
        install_distributor=install_distributor,
        install_mesh=(config.get("mesh") or {}).get("mode", "off") != "off",
        install_plane=install_plane,
        projected_bodies=ctx.command_projection,
    )

    # A bare upgrade plans only the command surface of a pack with a pending rename
    # (`pack_command_ids`); `--packs` plans every installed pack in full.
    pack_plan = list(ctx.pack_rename_plan)
    if refresh_packs:
        pack_plan, missing = _pack_plan(ctx)
        blocked.extend(missing)

    backup_dir = None
    if force:
        # A timestamp would be nicer, but the manifest is deliberately timestamp-free and a
        # counter keeps the directory greppable without importing clock state into the tests.
        n = 0
        while (project_root / ".dk" / ".upgrade-backup" / f"{n:03d}").exists():
            n += 1
        backup_dir = project_root / ".dk" / ".upgrade-backup" / f"{n:03d}"

    # #299: CLAUDE.md's dkify block becomes the `@AGENTS.md` pointer. Replacing what is
    # between the markers is the marker contract — but when the file no longer matches what
    # dkify recorded, somebody edited it, and they should hear that the block they edited
    # is being replaced. Everything outside the markers is kept either way.
    from dkify.scaffold.context import CLAUDE_MD_REL, claude_md_status

    if claude_md_status(project_root, agents) == "stale":
        entry = manifest_obj.entries.get(CLAUDE_MD_REL)
        on_disk = mf.sha256_file(project_root / CLAUDE_MD_REL)
        if entry is not None and entry.sha256 is not None and not entry.sha256.startswith("contrib:") and entry.sha256 != on_disk:
            verb = "would replace" if dry else "replacing"
            console.print(
                f"[yellow]CLAUDE.md: {verb} a hand-edited dkify block with the `@AGENTS.md` "
                "pointer.[/yellow] Text inside the dk:generated markers is dkify's; move "
                "anything you need outside them (your notes there are kept).",
                highlight=False, soft_wrap=True,
            )
    # Snapshot ORIGINAL ownership before lanes or seed refresh can change bytes.
    from dkify.config.registry import entry_for
    from dkify.config.sparse_migrate import NAMES, safe_path
    from dkify.scaffold.artifacts import REFRESH_UNTOUCHED_SEEDS
    from dataclasses import replace

    for name in NAMES:
        path = entry_for(f".dk/{name}.yaml").path(project_root)
        if not path.exists() and not path.is_symlink():
            continue  # Missing is meaningful, especially gates and dkd model rosters.
        if not safe_path(project_root, path):
            console.print(f"sparse config: skipped {path} (external or symlink source; read-only)", markup=False, soft_wrap=True)
            continue
        original = path.read_text(encoding="utf-8")
        rel = path.relative_to(project_root).as_posix()
        digest = mf.sha256_bytes(original.encode())
        entry = manifest_obj.entries.get(rel)
        pristine = bool(entry and entry.sha256 == digest and
                        digest in REFRESH_UNTOUCHED_SEEDS.get(rel, ()))
        ctx.sparse_sources[name] = (path, original, pristine)
    # Existing project payloads are migrated from their own bytes, never refreshed
    # or expanded by the old alias transform. Missing sources remain missing.
    protected = {f".dk/{name}.yaml" for name in NAMES}
    # Explicitly enabling a previously disabled distributor is a new install,
    # not recovery of a deleted seed. Only the default, absent price source is
    # eligible; existing/custom/symlink sources retain their ownership semantics.
    price_path = entry_for(".dk/prices.yaml").path(project_root)
    if (ctx.distributor == "on" and (ctx.config.get("distributor") or {}).get("mode") != "on"
            and price_path == project_root / ".dk/prices.yaml"
            and not price_path.exists() and not price_path.is_symlink()):
        protected.remove(".dk/prices.yaml")
    core_plan = [replace(a, refresh_untouched=False) if a.rel == ".dk/distributor.yaml" else a
                 for a in core_plan if a.rel not in protected]
    if ctx.app_plan:
        # App renders ride with the core plan whatever `--packs` says (FR-010), so an app
        # owner is never mistaken for an omitted one. Their paths were checked against this
        # pack plan in `app_harnesses`, before any step wrote.
        core_plan = [*core_plan, *ctx.app_plan]
    ctx.core_plan = core_plan
    ctx.pack_plan = pack_plan
    ctx.backup_dir = backup_dir


def lane_migration(ctx: UpgradeCtx) -> None:
    project_root = ctx.project_root
    templates_dir = ctx.templates_dir
    install_distributor = ctx.install_distributor
    dry = ctx.dry
    force = ctx.force
    config = ctx.config
    added = ctx.added
    core_plan = ctx.core_plan
    manifest_obj = ctx.manifest
    from dkify.scaffold.refresh import Status
    # Project payloads were excluded from seed refresh above. Project their original
    # lane renames/transplants first, then validate sparse conversion before either
    # migration writes. The projected texts are identical under CHECK and apply.
    from rich.markup import escape as _escape

    from dkify.config.lane_migrate import LANE_FILES, migrate_lanes
    from dkify.scaffold.refresh import classify as _classify

    # The installed package is the runtime authority; legacy code is retired below.
    # No lane migration may re-vendor or consult that obsolete tree.
    held_for_dkd = None

    pending: dict[str, bytes] = {}
    for art in core_plan:
        if art.rel in LANE_FILES:
            status, proposed = _classify(art, manifest_obj, project_root)
            if proposed is not None and (status in (Status.ADD, Status.UPDATE) or (
                    force and status in (Status.CONFLICT, Status.UNTRACKED))):
                pending[art.rel] = proposed
    from dkify.config.registry import entry_for
    from dkify.config.sparse_migrate import safe_path
    selected_price = entry_for(".dk/prices.yaml").path(project_root)
    prices_rel = (selected_price.relative_to(project_root).as_posix()
                  if safe_path(project_root, selected_price) else None)
    skip = {rel for rel in LANE_FILES if (project_root / rel).exists()
            and not safe_path(project_root, project_root / rel)}
    lanes_done = migrate_lanes(project_root, config, apply=False, pending=pending,
                               hold_distributor=bool(held_for_dkd),
                               prices_rel=prices_rel, skip=skip)
    added.extend(lanes_done.files)
    ctx.core_plan = core_plan
    ctx.held_for_dkd = held_for_dkd
    ctx.lanes_done = lanes_done


def sparse_config(ctx: UpgradeCtx) -> None:
    """Validate all projected documents before publishing lane and format writes."""
    from dkify.config.sparse_migrate import convert, counts, publish, removed_comments, safe_path

    if ctx.adopt:
        return
    writes = dict(ctx.lanes_done.texts)
    for name, (path, original, pristine) in ctx.sparse_sources.items():
        rel = path.relative_to(ctx.project_root).as_posix()
        projected = writes.get(rel, original)
        try:
            candidate = convert(name, path, projected, pristine=pristine and projected == original)
        except (ValueError, OSError, yaml.YAMLError) as exc:
            ctx.blocked.append(f"sparse config {rel}: {exc}")
            continue
        if candidate != projected:
            count, overrides, inheritance = counts(projected, candidate)
            if inheritance == "none":
                message = f"{'would migrate' if ctx.dry else 'migrated'} {rel} to explicit replacement ({count} keys)"
            else:
                message = f"{'would reduce' if ctx.dry else 'reduced'} {rel}: {count} keys → {overrides} overrides ({inheritance})"
            dropped_comments = removed_comments(projected, candidate)
            if dropped_comments:
                message += f"; removed {dropped_comments} comment line(s) on removed keys"
            # These sources already exist, including ones projected by lane migration.
            # Count each path once as an update, never as a newly created file.
            if rel in ctx.added:
                ctx.added.remove(rel)
            ctx.extras_updated.append(rel)
            console.print(message, markup=False)
            writes[rel] = candidate
    # Unsafe custom sources never reach here; also guard every earlier lane write.
    for rel in writes:
        path = ctx.project_root / rel
        if not safe_path(ctx.project_root, path):
            ctx.blocked.append(f"lane migration {rel}: unsafe source; retained")
    if ctx.blocked or ctx.dry:
        return
    for rel, text in writes.items():
        publish(ctx.project_root / rel, text)


def apply_plan(ctx: UpgradeCtx) -> None:
    project_root = ctx.project_root
    core_plan = ctx.core_plan
    pack_plan = ctx.pack_plan
    manifest_obj = ctx.manifest
    check_only = ctx.check_only
    force = ctx.force
    adopt = ctx.adopt
    show_diff = ctx.show_diff
    backup_dir = ctx.backup_dir
    added = ctx.added
    skipped = ctx.skipped
    templates_dir = ctx.templates_dir
    from dkify.scaffold.refresh import apply, Mode, Status
    from dkify.jev import JEV_ENV_VAR, jev_settings

    jev_key_pending = False
    if jev_settings(ctx.config)["mode"] != "off":
        env_path = project_root / ".env.example"
        # This read only controls a diagnostic. Let refresh.apply issue its
        # controlled BLOCKED result for linked or unreadable targets.
        if not env_path.is_symlink():
            try:
                env_before = env_path.read_text() if env_path.is_file() else ""
            except (OSError, UnicodeDecodeError):
                env_before = None
            if env_before is not None:
                jev_key_pending = not any(
                    line.startswith(f"{JEV_ENV_VAR}=") for line in env_before.splitlines()
                )
    report = apply(
        [*core_plan, *pack_plan],
        manifest_obj,
        project_root,
        mode=Mode.CHECK if check_only else Mode.UPGRADE,
        force=force,
        adopt=adopt,
        want_diff=show_diff,
        dkify_version=__version__,
        backup_dir=backup_dir,
        never_adopt=frozenset(r.new for r in ctx.pack_renames),
    )
    _block_unwritten_renames(ctx, report)
    if ctx.handover and not check_only and not adopt:
        record_handover(manifest_obj, report, ctx.handover, __version__)
    for o in report.of(Status.BLOCKED):
        ctx.blocked.append(f"{o.artifact.rel}: preserved unsafe or invalid merge target")
    for o in report.of(Status.ADD, Status.MERGED, Status.RECORDED):
        if o.note != "pending":
            added.append(o.artifact.rel + (" (manifest bookkeeping)" if o.status is Status.RECORDED else ""))
        if o.artifact.rel == ".env.example" and jev_key_pending and o.status in (Status.ADD, Status.MERGED):
            console.print(f"[cyan]{'would add' if check_only else 'added'} {JEV_ENV_VAR}=[/cyan] to .env.example")
    for o in report.of(Status.UPTODATE, Status.SEEDED_PRESENT, Status.LOCAL, Status.CONVERGED):
        skipped.append(o.artifact.rel)

    # A seed that opted into refresh (`artifacts.REFRESH_UNTOUCHED_SEEDS`) but was left alone
    # anyway — edited, or its recorded hash is not provably dkify's — used to be indistinguishable
    # from every other untouched, unremarkable seed lumped into `skipped` above. That hid a real
    # update from the one person who could act on it: told only "unchanged", never that dkify
    # ships something newer. Reported here instead, and only when there is something to say — the
    # newer render actually differs from what's on disk. An edited copy that already matches the
    # current template gets no line, and neither does a seed that never opted in. Never suggests
    # deleting the file: deleting a seed tombstones it, and that is not what "compare this" means.
    for o in report.of(Status.SEEDED_PRESENT):
        if not o.artifact.refresh_untouched:
            continue
        seed_path = project_root / o.artifact.rel
        if not seed_path.exists():
            continue
        if o.artifact.rel == ".dk/gates.yaml" and not _gates_nag_applies(seed_path, project_root):
            continue
        if o.artifact.render() != seed_path.read_bytes():
            # "edited" would be a lie here: this also fires for a seed nobody ever touched
            # (its recorded hash just isn't independently known to be dkify's), so the
            # wording stays neutral about why the seed wasn't refreshed. `_seed_update_
            # pointer` returns `None` when there is nowhere honest to point (see its
            # docstring — no command renders `.dk/models.yaml`), in which case the line
            # says only that an update exists, without a broken or invented pointer.
            pointer = _seed_update_pointer(o.artifact, templates_dir)
            suffix = f" — compare with {pointer}" if pointer else ""
            console.print(
                f"  [dim]kept your {o.artifact.rel}; dkify ships an updated one{suffix}[/dim]"
            )
    ctx.report = report


def _block_unwritten_renames(ctx: UpgradeCtx, report: Report) -> None:
    """A rename whose dashed render was not written is blocked, not done (FR-034).

    Something that is not dkify's render sits at the dashed path (a hand-made file with no
    row and no `--force`, or a link). Removing the pristine dotted render would leave the
    command with no render at all, so it is kept this run and the path is reported.
    """
    from dataclasses import replace as _replace

    from dkify.scaffold.refresh import Status

    stuck = {o.artifact.rel for o in report.outcomes
             if o.status is Status.BLOCKED
             or (o.status is Status.UNTRACKED and not ctx.force)}
    for i, r in enumerate(ctx.pack_renames):
        if r.action == "removed" and r.new in stuck:
            ctx.pack_renames[i] = _replace(r, action="blocked")
            ctx.blocked.append(f"{r.new}: dkify cannot write this render while a file it did "
                               f"not write sits there, so {r.old} is kept; move the file "
                               "aside and rerun `dkify upgrade`")


def reconcile_dropped(ctx: UpgradeCtx) -> None:
    project_root = ctx.project_root
    agents = ctx.agents
    core_plan = ctx.core_plan
    pack_plan = ctx.pack_plan
    manifest_obj = ctx.manifest
    dry = ctx.dry
    from dkify.scaffold.artifacts import RETIRED_SEEDED, RETIRED_GENERATED
    from dkify.scaffold.refresh import reconcile_dropped, Mode
    # Commands that dropped out of the plan because the profile changed. Same rule as every
    # other write here: removed only if the file still is what dkify wrote, reported and left
    # alone if it was edited. Scoped to the command surface — a broader sweep would also
    # catch files that dropped out for reasons with their own handling.
    from dkify.agents import INTEGRATIONS as _INTEGRATIONS

    command_prefixes = tuple(
        sorted(
            {".dk/commands/reference/"}
            | {
                str(_INTEGRATIONS[a]().command_dir(project_root).relative_to(project_root)) + "/"
                for a in agents
                if a in _INTEGRATIONS
            }
        )
    )
    plane_assets = {
        ".dk/templates/plane-lifecycle-template.yaml",
        ".dk/integrations/plane/example-populate.yaml",
    }
    retired = RETIRED_SEEDED + tuple(
        rel for rel in RETIRED_GENERATED
        if not (ctx.install_plane and rel in plane_assets)
    )
    dropped = reconcile_dropped(
        [*core_plan, *pack_plan],
        manifest_obj,
        project_root,
        prefixes=command_prefixes,
        retired=retired,
        mode=Mode.CHECK if dry else Mode.UPGRADE,
        reconcile_owners=ctx.vanished,
        keep=frozenset(r.old for r in ctx.pack_renames if r.action == "blocked"),
    )
    # A dotted pack render left the plan because it was renamed, not because it left the
    # profile: `summary` reports it under its rename (FR-034), so it is not listed twice.
    renamed = {r.old for r in ctx.pack_renames}
    ctx.dropped = [o for o in dropped if o.rel not in renamed]


def retire_agent_targets(ctx: UpgradeCtx) -> None:
    """Remove only provably generated surfaces of the four retired targets."""
    from dkify.scaffold.retire_targets import retire

    removed, kept = retire(ctx.project_root, ctx.manifest, dry=ctx.dry)
    for rel in removed:
        ctx.added.append(f"{rel} (retired target)")
        console.print(f"[cyan]{'would retire' if ctx.dry else 'retired'} {rel}[/cyan]", highlight=False)
    for rel in kept:
        console.print(f"[yellow]kept local retired-target file: {rel}[/yellow]", highlight=False)


def distributor(ctx: UpgradeCtx) -> None:
    if ctx.install_distributor and not ctx.dry:
        (ctx.project_root / ".dk/telemetry/runs").mkdir(parents=True, exist_ok=True)


def retire_distributor(ctx: UpgradeCtx) -> None:
    """Retire all legacy runtime entries regardless of the feature's enabled state."""
    from dkify.packs import RETIRED_VENDORED_FILES
    from dkify.scaffold.retirement import retire_tree
    from dkify.scaffold.makefiles import retire_vendored_suite

    # A configured price source is live project data even inside an obsolete
    # runtime tree. Moving it to a backup would silently change effective prices.
    from dkify.config.registry import entry_for

    selected = entry_for(".dk/prices.yaml").path(ctx.project_root)
    retired = ctx.project_root / ".dk/distributor"
    if (selected.is_relative_to(retired) or selected.resolve().is_relative_to(retired.resolve())) and (selected.exists() or selected.is_symlink()):
        reason = (f"selected prices source {selected} is inside .dk/distributor/; retained. "
                  "Move the price file outside that retired runtime directory and update "
                  "distributor.prices_path before upgrading.")
        ctx.blocked.append(reason)
        console.print(reason, markup=False, soft_wrap=True)
        return
    rel = ".dk/distributor"
    register = dict(RETIRED_VENDORED_FILES["distributor"])
    for path, entry in ctx.manifest.entries.items():
        if path.startswith(rel + "/") and not entry.tree:
            key = path[len(rel) + 1:]
            register[key] = frozenset(register.get(key, ())) | {entry.sha256}
    exists = (ctx.project_root / rel).exists() or (ctx.project_root / rel).is_symlink()
    result = retire_tree(ctx.project_root, rel, register, ctx.dry)
    ctx.blocked.extend(result.kept)
    if exists:
        verb = "would retire" if ctx.dry else ("retirement incomplete for" if result.kept else "retired")
        backup_label = "planned backups" if result.kept else "backed up"
        message = f"{verb} {rel}/ ({len(result.deleted) + len(result.backed_up)} files, {len(result.backed_up)} {backup_label})"
        console.print(message, markup=False, highlight=False)
        ctx.added.append(message)
        for path, saved in result.backed_up.items():
            label = "planned backup (may be unpublished): " if result.kept else ""
            console.print(f"  {label}{path} → {saved}", markup=False, highlight=False)
        if result.kept and result.backup_slot:
            console.print(f"  retained backup slot: {result.backup_slot} (may contain .pending staging)",
                          markup=False, highlight=False)
    if result.kept:
        return
    from dkify.scaffold.init import retire_distributor_gitignore
    try:
        if retire_distributor_gitignore(ctx.project_root, ctx.dry):
            ctx.added.append(".gitignore (retired distributor cache rules)")
    except OSError as exc:
        ctx.blocked.append(f".gitignore: {exc}")

    for path in list(ctx.manifest.entries):
        if path == rel or path.startswith(rel + "/"):
            if not ctx.dry:
                ctx.manifest.entries.pop(path)
            ctx.added.append(f"{path} (retired manifest entry)")

    rel = ".dk/make/distributor.mk"
    action = retire_vendored_suite(ctx.project_root, "distributor", ctx.dry)
    if action == "kept unsafe path":
        ctx.blocked.append(f"{rel}: unsafe symlink; kept")
    elif action:
        ctx.added.append(f"{rel} ({action})")
    entry = ctx.manifest.entries.get(rel)
    if entry is not None:
        if not ctx.dry:
            ctx.manifest.entries.pop(rel, None)
            if rel not in ctx.manifest.tombstones:
                ctx.manifest.tombstones.append(rel)
        if action is None:
            ctx.added.append(f"{rel} (manifest bookkeeping)")


def plane(ctx: UpgradeCtx) -> None:
    install_plane = ctx.install_plane
    project_root = ctx.project_root
    dry = ctx.dry
    added = ctx.added
    scaffold_src = ctx.templates_dir / "scaffold"
    dk_dir = ctx.project_root / ".dk"
    # 3b. Plane orchestrator (only if --plane=on was passed OR plane was already
    # enabled in config). Vendors the dkplane client + sync engine and the
    # Plane-specific scaffold assets. Re-vendors the package tree idempotently so
    # an upgrade refreshes the client; user data (bindings, manifest) is never
    # clobbered.
    if install_plane:
        # Same guard as the distributor, and it had the same two hazards — worse, in fact,
        # because this one ran on every upgrade rather than never:
        #
        #   1. `rmtree(plane_dst)` then `copytree`, with no orphan check. Anything a project
        #      added under `.dk/plane/` and had not upstreamed went silently, which is exactly
        #      the B001 mechanism `RuntimeBaseDivergence` was written for, one directory over.
        #   2. `plane-bootstrap.sh` builds `.dk/plane/.venv`, INSIDE the tree being rmtree'd.
        #      So `dkify upgrade` un-bootstrapped the Plane client every time it ran, and the
        #      symptom — `plane: command not found`, days later — points at anything but the
        #      upgrade that caused it. `vendor_tree` no longer deletes the destination on the
        #      unforced path, so the venv survives.
        ctx.vendor_guarded("plane")
        # 18 test modules, previously unrun. See the distributor registration above.


def agent_extras(ctx: UpgradeCtx) -> None:
    templates_dir = ctx.templates_dir
    agents = ctx.agents
    dry = ctx.dry
    report = ctx.report
    project_root = ctx.project_root
    manifest_obj = ctx.manifest
    added = ctx.added
    extras_updated = ctx.extras_updated
    skipped = ctx.skipped
    from dkify.scaffold.refresh import Status
    # Steps 4-7 (debug templates, brand asset, every agent's command surface, and Claude's
    # hook/skill/settings) now come from `build_core_plan` above — see the plan-driven block.
    # What remains here is per-agent extras that are not single files, and the brand asset's
    # second home under .claude/.
    for agent_name in agents:
        if agent_name not in INTEGRATIONS:
            console.print(f"[yellow]Unknown agent '{agent_name}' in config; skipping.[/yellow]")
            continue
        # Claude is excluded: its extras are in the plan, where settings.json gets merge
        # handling. `scaffold_extras()` would clobber the user's entries.
        if agent_name != "claude" and dry:
            # Previewed, not skipped (#297): `--check` is the CI gate, and extras the real
            # run would write are drift like any other pending write.
            integration = INTEGRATIONS[agent_name]()
            pending: dict[str, bytes] = {}
            for o in report.of(Status.ADD, Status.UPDATE, Status.MERGED):
                if o.artifact.agent != agent_name:
                    continue
                target = project_root / o.artifact.rel
                if o.artifact.kind == "merge" and o.artifact.merge is not None:
                    pending[o.artifact.rel] = o.artifact.merge(
                        target.read_bytes() if target.exists() else None
                    )
                else:
                    pending[o.artifact.rel] = o.artifact.render()
            for rel, outcome in _preview_extras(manifest_obj, project_root, integration, pending):
                {"added": added, "updated": extras_updated, "skipped": skipped}[outcome].append(rel)
        elif agent_name != "claude":
            integration = INTEGRATIONS[agent_name]()
            volatile = integration.volatile_extras()
            for path in integration.scaffold_extras(project_root):
                outcome = _record_extra(
                    manifest_obj, project_root, path,
                    agent=agent_name, volatile=path in volatile,
                )
                # Its OWN accumulator: `updated` is not bound until the plan report is
                # built, hundreds of lines below, and reaching for it here is a
                # NameError that only fires on the agent path that reaches this loop.
                {"added": added, "updated": extras_updated, "skipped": skipped}[outcome].append(path)



def packs(ctx: UpgradeCtx) -> None:
    config = ctx.config
    dry = ctx.dry
    project_root = ctx.project_root
    templates_dir = ctx.templates_dir
    added = ctx.added
    skipped = ctx.skipped
    blocked = ctx.blocked
    # 7c. Packs: ensure the `packs:` key exists and refresh the CLI-managed
    # shared runtime base (safe to overwrite — it is generated code, not user
    # content). Pack memory/processes are NOT touched here; re-run
    # `dkify pack add <name>` to refresh a pack's templates.
    installed_packs = list(config.get("packs") or [])
    if installed_packs:
        from dkify.packs import (
            RuntimeBaseDivergence,
            divergence_message,
            runtime_base_orphans,
            vendor_runtime_base,
        )

        # Caught, not propagated. `vendor_runtime_base` raises when the project's runtime-base
        # holds files this template does not — which is a real, expected state for any project
        # that added a connector and has not upstreamed it yet. Uncaught, it ended the whole
        # upgrade in a traceback, so a project in that state could not pick up ANY of the other
        # changes above until it was resolved. It is one finding among many; report it, name the
        # fix, and let the rest of the upgrade land.
        try:
            # Probed even under --check (it only reads to compute orphans), but the vendor
            # itself writes and must not run when we promised to write nothing.
            if dry:
                orphans = runtime_base_orphans(project_root, templates_dir)
                if orphans:
                    raise RuntimeBaseDivergence(divergence_message(project_root, orphans))
            else:
                # Reported only when it moved, for the reason `_vendor_guarded` records: an
                # unconditional "(refreshed)" line means the summary never reads clean, and a
                # summary that always has an entry is one people stop reading.
                if vendor_runtime_base(project_root, templates_dir):
                    added.append(".dk/runtime-base/ (refreshed)")
                else:
                    skipped.append(".dk/runtime-base")
        except RuntimeBaseDivergence as e:
            blocked.append(str(e))


def config_blocks(ctx: UpgradeCtx) -> None:
    config = ctx.config
    lanes_done = ctx.lanes_done
    effective_distributor_mode = ctx.effective_distributor_mode
    install_plane = ctx.install_plane
    plane_agent = ctx.plane_agent
    plane_model = ctx.plane_model
    project_root = ctx.project_root
    dry = ctx.dry
    templates_dir = ctx.templates_dir
    installed_packs = list(config.get("packs") or [])
    # 8. Merge missing `mesh:` block + bump version
    config_changed = lanes_done.config_changed or ctx.target_config_changed  # #414: escalation chains renamed above
    if "packs" not in config:
        config["packs"] = installed_packs
        config_changed = True
    # #434. Backfilled as `dkify` — what a project without the key was already doing — and
    # never re-detected: upgrade does not flip an existing project's authorship rule.
    if "attribution" not in config:
        config["attribution"] = "dkify"
        config_changed = True
    if _ensure_mesh_block(config):
        config_changed = True

    if _ensure_distributor_block(config, mode=effective_distributor_mode):
        config_changed = True

    plane_notes: list[tuple[str, str]] = []
    if _ensure_plane_block(
        config, enable=install_plane, agent=plane_agent, model=plane_model,
        notes=plane_notes,
    ):
        config_changed = True
    for kind, note in plane_notes:
        if kind == "migrated":
            console.print(f"[cyan]{'would migrate' if dry else 'migrated'}[/cyan] {note}",
                          highlight=False, soft_wrap=True)
        else:
            console.print(f"[yellow]warning[/yellow] {note}", highlight=False, soft_wrap=True)

    if _ensure_execution_block(config):
        config_changed = True
    goose_moved = _migrate_legacy_goose_max_turns(config)
    if goose_moved:
        config_changed = True
        console.print(f"[cyan]{'would migrate' if dry else 'migrated'}[/cyan] {goose_moved}",
                      highlight=False, soft_wrap=True)

    if ensure_jev_block(config):
        config_changed = True
    # The prototype's interim `.dk/jev.yaml`, folded in where config.yaml made no choice.
    # The file stays (it is the project's); the note below says it is no longer read.
    jev_migrated = migrate_legacy_jev_yaml(project_root, config)
    if jev_migrated:
        config_changed = True

    if _ensure_telemetry_block(config):
        config_changed = True

    if _ensure_store_block(config):
        config_changed = True

    # Validate mesh.mode if present
    mode = (config.get("mesh") or {}).get("mode")
    if mode and mode not in VALID_MESH_MODES:
        console.print(f"[yellow]mesh.mode '{mode}' is invalid; leaving as-is but flagging.[/yellow]")

    # Validate distributor.mode if present
    dist_mode = (config.get("distributor") or {}).get("mode")
    if dist_mode and dist_mode not in VALID_DISTRIBUTOR_MODES:
        console.print(f"[yellow]distributor.mode '{dist_mode}' is invalid; leaving as-is but flagging.[/yellow]")
    ctx.config_changed = config_changed
    ctx.jev_migrated = jev_migrated


def pin(ctx: UpgradeCtx) -> None:
    """Publish the version only after required migrations and state writes succeeded."""
    from dkify.scaffold.refresh import Status

    if ctx.adopt:
        return
    pending = [outcome for outcome in ctx.report.of(Status.CONFLICT, Status.UNTRACKED, Status.BLOCKED)
               if outcome.note != "forced"]
    if ctx.blocked or ctx.report.blocked or ctx.held_for_dkd or pending:
        old = ctx.config.get("version")
        if old != ctx.target_version:
            console.print(f"pending version: {old or '(missing)'} → {ctx.target_version} (not applied)", markup=False)
        console.print("Version pin retained: required migrations remain blocked; resolve the reported conflicts and rerun dkify upgrade.")
        ctx.pin_blocked = True
        return
    if ctx.command_migration_ready and not ctx.dry:
        from dkify.command_bodies import MIGRATION
        if MIGRATION not in ctx.manifest.migrations:
            ctx.manifest.migrations.append(MIGRATION)
            mf.save(ctx.project_root, ctx.manifest, dkify_version=__version__)
    old = ctx.config.get("version")
    if old != ctx.target_version:
        console.print(f"version: {old or '(missing)'} → {ctx.target_version}", markup=False)
        ctx.config_changed = True
        if not ctx.dry:
            # Re-read after command-id migration; do not overwrite its config edits.
            config = read_config(ctx.project_root)
            config["version"] = ctx.target_version
            write_config(ctx.project_root, config)
            ctx.config = config


def command_ids(ctx: UpgradeCtx) -> None:
    from dkify.config.migrate import normalize_command_ids

    ctx.migrated_commands = normalize_command_ids(ctx.project_root, apply=not ctx.dry)
    if ctx.migrated_commands:
        ctx.added.append("project config command ids (normalized)")


def principles(ctx: UpgradeCtx) -> None:
    project_root = ctx.project_root
    templates_dir = ctx.templates_dir
    dry = ctx.dry
    added = ctx.added
    # Principles §6 used to restate the attribution rule; it now points at attribution.md
    # (#434). Only a §6 dkify shipped is swapped — see `attribution.migrate_principles`.
    from dkify import attribution as attribution_rule

    swapped, edited = attribution_rule.migrate_principles(
        project_root, templates_dir / "scaffold" / "principles.md", dry=dry)
    if swapped:
        added.append(".dk/memory/principles.md (Attribution now points at attribution.md)")
    if edited:
        console.print(f"[yellow]{edited}[/yellow]", highlight=False, soft_wrap=True)


def env_example(ctx: UpgradeCtx) -> None:
    pass  # The shared core contribution previews and applies environment additions.


def untrack_machine_local(ctx: UpgradeCtx) -> None:
    check_only = ctx.check_only
    adopt = ctx.adopt
    project_root = ctx.project_root
    added = ctx.added
    from rich.markup import escape as _escape
    # #452. A machine-local file committed before its `.gitignore` rule existed stays
    # tracked, and the rule `ensure_gitignore` adds below cannot reach it: rehome rewrites
    # it for this machine, the tree goes dirty, and committing it gives the next machine
    # DK001. Untracked from the index only — the file on disk is this machine's and stays.
    # In `added`, so `--check` counts it as drift like any other pending write.
    from dkify.scaffold.init import tracked_machine_local, untrack_machine_local

    if check_only:
        for rel in tracked_machine_local(project_root):
            added.append(f"{rel} (would untrack)")
            console.print(f"[cyan]would untrack {rel}[/cyan] (machine-local, but tracked "
                          "by git: `git rm --cached`, the file stays on disk)",
                          highlight=False, soft_wrap=True)
    elif not adopt:
        untracked_now, untrack_failed = untrack_machine_local(project_root)
        for rel in untracked_now:
            added.append(f"{rel} (untracked)")
            console.print(f"[cyan]untracked {rel}[/cyan] (machine-local: `git rm --cached`, "
                          "the file stays on disk — commit the removal)",
                          highlight=False, soft_wrap=True)
        for line in untrack_failed:
            ctx.blocked.append("machine-local index migration: " + line)
            console.print(f"[yellow]could not untrack {_escape(line)}[/yellow] — run "
                          "`git rm --cached` on it yourself", highlight=False, soft_wrap=True)


def lane_report(ctx: UpgradeCtx) -> None:
    lanes_done = ctx.lanes_done
    dry = ctx.dry
    held_for_dkd = ctx.held_for_dkd
    from rich.markup import escape as _escape
    # #414's lane migration ran before the template refresh (above); report it here.
    if lanes_done.changes:
        console.print(f"[cyan]{'would rename' if dry else 'renamed'} "
                      f"{len(lanes_done.changes)} pre-3.0 model name(s) to lanes[/cyan]")
        for line in lanes_done.changes:
            console.print(f"    [dim]{_escape(line)}[/dim]", highlight=False, soft_wrap=True)
    for note in lanes_done.notes:
        console.print(f"[yellow]lanes:[/yellow] {_escape(note)}", highlight=False,
                      soft_wrap=True)
    if held_for_dkd:
        console.print(
            f"[yellow]lanes:[/yellow] {'would keep' if dry else 'kept'} .dk/distributor.yaml "
            "and .dk/prices.yaml in their pre-3.0 shape (their `models:` and old names): "
            f"{_escape(held_for_dkd)} The dkd there cannot read .dk/models.yaml's lanes; "
            "once it is refreshed, `dkify upgrade` migrates these too.",
            highlight=False, soft_wrap=True)


def commit_state(ctx: UpgradeCtx) -> None:
    adopt = ctx.adopt
    check_only = ctx.check_only
    project_root = ctx.project_root
    manifest_obj = ctx.manifest
    config_changed = ctx.config_changed
    config = ctx.config
    added = ctx.added
    no_rehome = ctx.no_rehome
    # `--check` writes NOTHING: not the files, not the config, not the manifest. Anything less
    # and it stops being usable in CI, where the whole value is that running it changes nothing.
    # `--adopt` writes the manifest and only the manifest (#287).
    if adopt and not check_only:
        if mf.save(project_root, manifest_obj, dkify_version=__version__):
            added.append(".dk/manifest.json")
    elif not check_only:
        if ctx.clear_disabled_reviewer:
            from dkify.config.yaml_write import write_yaml

            gates_path = project_root / ".dk/gates.yaml"
            original = gates_path.read_text()
            from dkify.config.resolve import read_raw

            gates = read_raw(".dk/gates.yaml", project_root)
            gates["reviewer"]["agent"] = None
            write_yaml(gates_path, gates, original=original)
        if config_changed:
            # The comment-preserving writer `config set` uses (#321): a plain `yaml.dump`
            # here dropped every comment in the file and could reorder its keys, on every
            # upgrade that backfilled a block.
            write_config(project_root, config)
            added.append(".dk/config.yaml (merged)")

        from dkify.store.db import db_path, init_store

        store_path = db_path(project_root, config)
        existed = store_path.exists()
        init_store(project_root, config, copy_schema=False)
        if not existed:
            added.append(".dk/dkify.sqlite")

        # Repair absolute paths left behind by a clone or a move. Runs automatically because
        # the symptom otherwise appears far from the cause: goose says "recipe not found", which
        # reads as a missing recipe rather than a wrong root.
        if not no_rehome:
            from dkify.scaffold.rehome import rehome as _rehome

            for rel in _rehome(project_root):
                added.append(f"{rel} (rehomed)")

        if mf.save(project_root, manifest_obj, dkify_version=__version__):
            added.append(".dk/manifest.json")


def summary(ctx: UpgradeCtx) -> None:
    adopt = ctx.adopt
    check_only = ctx.check_only
    report = ctx.report
    added = ctx.added
    extras_updated = ctx.extras_updated
    blocked = ctx.blocked
    verbose = ctx.verbose
    skipped = ctx.skipped
    dropped = ctx.dropped
    project_root = ctx.project_root
    dry = ctx.dry
    show_diff = ctx.show_diff
    jev_migrated = ctx.jev_migrated
    backup_dir = ctx.backup_dir
    no_rehome = ctx.no_rehome
    config_changed = ctx.config_changed
    fix_hint = ctx.fix_hint
    force = ctx.force
    from dkify.scaffold.refresh import Status
    if adopt and not check_only:
        _adopt_summary(report, added, extras_updated, blocked, verbose=verbose)
        return

    updated = report.of(Status.UPDATE)
    updated_paths = {o.artifact.rel for o in updated} | set(extras_updated)
    forced_conflicts = [o for o in report.of(Status.CONFLICT) if o.note == "forced"]
    conflicts = [o for o in report.of(Status.CONFLICT) if o.note != "forced"]
    untracked = report.of(Status.UNTRACKED)
    local = [o for o in report.of(Status.LOCAL) if o.note == "adopted"]

    console.print("\n[bold]Upgrade summary[/bold]" + ("  [dim](--check: nothing written)[/dim]" if check_only else ""))
    console.print(f"  [green]added[/green]:     {len(added)}")
    console.print(f"  [cyan]updated[/cyan]:   {len(updated_paths)}")
    console.print(f"  [dim]unchanged[/dim]: {len(skipped)}")
    if forced_conflicts:
        console.print(f"  [cyan]replaced conflicts (backed up)[/cyan]: {len(forced_conflicts)}")
    if conflicts:
        console.print(f"  [yellow]conflicts[/yellow]: {len(conflicts)}")
    if untracked:
        console.print(f"  [yellow]untracked[/yellow]: {len(untracked)}")
    if blocked:
        console.print(f"  [yellow]blocked[/yellow]:   {len(blocked)}")
    if local:
        console.print(f"  [dim]adopted[/dim]:   {len(local)}")
    # T070. The migration the 2.5.1 rename omitted: every project that wrote a
    # `dk.specify` before the rename still has one, and `CommandId` normalizes it on
    # every read while reporting a deprecation nobody acts on. Reported per rewrite
    # rather than as a count, because "3 config values migrated" is not something an
    # operator can check, and this edits files they wrote by hand.
    migrated = ctx.migrated_commands
    if migrated:
        verb = "would rewrite" if dry else "rewrote"
        console.print(f"  [cyan]{verb}[/cyan]:  {len(migrated)} retired command id(s)")
        for rewrite in migrated:
            console.print(f"      [dim]{rewrite.describe()}[/dim]")

    removed = [o for o in dropped if o.action == "removed"]
    kept = [o for o in dropped if o.action == "kept"]
    if removed:
        console.print(f"  [yellow]removed[/yellow]:   {len(removed)}  [dim](left this profile)[/dim]")
        for o in removed:
            console.print(f"      [dim]{o.rel}[/dim]", highlight=False)
    if kept:
        console.print(f"  [yellow]orphans[/yellow]:   {len(kept)}  [dim](left this profile but edited — kept)[/dim]")
        for o in kept:
            console.print(f"      [dim]{o.rel}[/dim]")
    # Spec 015 FR-034: every dotted pack render, renamed or kept, by path.
    renames = [r for r in ctx.pack_renames if r.action == "removed"]
    kept_renames = [r for r in ctx.pack_renames if r.action == "kept"]
    if renames:
        console.print(f"  [cyan]{'would rename' if dry else 'renamed'}[/cyan]:  {len(renames)}  "
                      "[dim](dotted pack command IDs -> dashed)[/dim]")
        for r in renames:
            console.print(f"      {r.old} -> {r.new}", style="dim", markup=False,
                          highlight=False, soft_wrap=True)
    if kept_renames:
        console.print(f"  [yellow]kept dotted[/yellow]: {len(kept_renames)}  "
                      "[dim](edited by hand; the dashed render is written beside it)[/dim]")
        for r in kept_renames:
            console.print(f"      {r.old} (edited; the dashed render is {r.new})",
                          style="dim", markup=False, highlight=False, soft_wrap=True)
        console.print("      Move your edits into the dashed render, then delete the dotted "
                      "file: the next `dkify upgrade` drops its row.",
                      style="dim", markup=False, highlight=False, soft_wrap=True)
    if renames and not ctx.refresh_packs:
        slugs = ", ".join(sorted({r.owner.split(":", 1)[1] for r in renames}))
        console.print(f"  Run `dkify upgrade --packs` to refresh the pack's own files too "
                      f"({slugs}: docs, processes, runtime): they still name the dotted "
                      "command IDs.", markup=False, highlight=False, soft_wrap=True)
    # Spec 015 US-2: a hand-edited app render is kept and said so. Its SKILL.md is the
    # source of truth, so the edit is worth naming; it is still not drift (Q1). Scoped to
    # `app:` owners, so core and pack output is unchanged (SC-006).
    edited_app = [o for o in report.of(Status.LOCAL)
                  if o.note != "adopted" and o.artifact.owner.startswith("app:")]
    if edited_app:
        console.print(f"  [yellow]locally modified[/yellow]: {len(edited_app)}  "
                      "[dim](app renders edited by hand — kept)[/dim]")
        for o in edited_app:
            console.print(f"      [dim]{o.artifact.rel}[/dim]", highlight=False)

    if check_only or verbose:
        for p in added:
            console.print(f"    [green]+[/green] {p}")
        for o in updated:
            console.print(f"    [cyan]~[/cyan] {o.artifact.rel}")
        for p in sorted(set(extras_updated) - {o.artifact.rel for o in updated}):
            console.print(f"    [cyan]~[/cyan] {p}")
        for p in (skipped if verbose else []):
            console.print(f"    [dim]·[/dim] {p}")

    # A hand-made file where a harness or a pack command renders is not a pre-manifest
    # dkify file, and `--adopt` never records one (refresh.apply), so it gets its own
    # advice (spec 015 Q2, FR-034).
    pending_targets = {r.new for r in ctx.pack_renames}

    def _never_adopted(o) -> bool:
        return o.artifact.owner.startswith("app:") or o.artifact.rel in pending_targets

    app_untracked = [] if force else [o for o in untracked if _never_adopted(o)]
    if app_untracked:
        untracked = [o for o in untracked if not _never_adopted(o)]
    for o in app_untracked:
        _print_app_untracked(o)

    if untracked:
        # UNDER `--force` THESE WERE WRITTEN. `refresh.apply` writes an UNTRACKED artifact
        # when force is set, so the "nothing was written, run --adopt" wording below was a
        # flat contradiction of what had just happened — printed immediately above the line
        # naming the backup directory it had just filled.
        if force:
            console.print(
                "\n[yellow]Replaced, with no prior record[/yellow] — this project predates "
                "`.dk/manifest.json`, so dkify could not tell its own output from your edits "
                "and `--force` said to take dkify's:"
            )
        else:
            console.print(
                "\n[yellow]No record of these files[/yellow] — this project predates "
                "`.dk/manifest.json`, so dkify cannot tell its own output from your edits:"
            )
        for o in untracked[:20]:
            console.print(f"    [yellow]?[/yellow] {o.artifact.rel}")
        if len(untracked) > 20:
            console.print(f"    [dim]… and {len(untracked) - 20} more[/dim]")
        if force:
            console.print(
                "  Every one of them is in [cyan].dk/.upgrade-backup/[/cyan], and "
                "`git diff` shows the rest."
            )
        else:
            console.print(
                "  Run [cyan]dkify upgrade --adopt[/cyan] once, then commit .dk/manifest.json. "
                "It writes only .dk/manifest.json: it records what dkify would have written, so "
                "your edits stay yours and the next template change is reported instead of "
                "applied. The pending adds and updates land on the `dkify upgrade` after it."
            )

    if conflicts:
        console.print(
            "\n[yellow]Both you and the template changed these[/yellow] — nothing was written:"
        )
        for o in conflicts:
            console.print(f"    [yellow]![/yellow] {o.artifact.rel}")
            if o.diff:
                console.print(o.diff, highlight=False, markup=False)
        if not show_diff:
            console.print("  See what differs: [cyan]dkify upgrade --check --diff[/cyan]")
        console.print(
            "  Take the template's version: [cyan]dkify upgrade --force[/cyan] "
            "(your copies are saved under .dk/.upgrade-backup/ first)"
        )

    for reason in blocked:
        console.print(f"\n[yellow]Blocked:[/yellow] {reason}")

    # DK-OS PR 4: `.dk/gates.yaml` is the one gate definition. distributor.yaml is the
    # project's own file (SEEDED), so a leftover `gates:` block is reported, never rewritten,
    # on --check as well — and does not change --check's exit code: it is inert, not drift.
    from dkify.distributor import LEGACY_GATES_WARNING, has_legacy_gates

    if has_legacy_gates(project_root):
        # Under --check a pristine distributor.yaml is listed as `~` updated: the real upgrade
        # replaces it with the template, block and all. "Move any gate ... delete the block"
        # would be wrong advice for a file dkify is about to rewrite itself.
        if check_only and any(o.artifact.rel == ".dk/distributor.yaml" for o in updated):
            console.print(
                "\n[yellow]Deprecated:[/yellow] .dk/distributor.yaml `gates:` is deprecated "
                "and ignored — `dkify upgrade` will replace this file (dropping the block).",
                highlight=False,
            )
        else:
            console.print(
                f"\n[yellow]Deprecated:[/yellow] {LEGACY_GATES_WARNING}", highlight=False
            )

    # M4: gates need a venv that is absent — a one-line hint, printed on `--check` as well
    # as a real upgrade (it only reads). Bookkeeping-style: never worth failing the upgrade
    # over, so any exception here (including an invalid gates.yaml) is swallowed and the
    # hint is simply not shown.
    try:
        import os

        from dkify.pipeline import gates as gates_mod

        gate_specs = gates_mod.load_gates(project_root)
        if gates_mod.venv_findings(gate_specs, project_root):
            venv_path = gates_mod.gate_venv_dir(project_root, os.environ) if os.environ.get("DK_VENV") else ".dk/.venv"
            console.print(
                f"\n[yellow]gates need {venv_path}, which is missing or incomplete[/yellow] — "
                f"run `{gates_mod.SETUP_RUNTIME_REMEDY}`",
                highlight=False,
            )
    except Exception:
        pass

    # Jev. `.dk/gates.yaml` is the project's file, so the gate is never added to it here —
    # but a project with no gate running Jev should hear, once, what to add. `None` (no
    # file, or one `load_gates` rejects) says nothing rather than guess.
    try:
        from dkify.jev import (
            DIRECT_GATE_HINT,
            LEGACY_JEV_YAML_REL,
            MIGRATED_NOTE,
            has_jev_gate,
            missing_gate_hint,
            runs_dk_jev_directly,
        )

        if jev_migrated:
            if check_only:
                console.print(
                    f"\n[cyan]would migrate {LEGACY_JEV_YAML_REL} into config.yaml `jev:`[/cyan] "
                    f"({', '.join(jev_migrated)})",
                    highlight=False, soft_wrap=True,
                )
            else:
                console.print(f"\n[yellow]{MIGRATED_NOTE}[/yellow]", highlight=False, soft_wrap=True)
        elif jev_migrated is not None:
            console.print(
                f"\n[yellow]{LEGACY_JEV_YAML_REL} is no longer read[/yellow] — "
                "config.yaml `jev:` holds the Jev settings; delete it",
                highlight=False, soft_wrap=True,
            )
        # Under --check a pristine gates.yaml is listed as `~` updated: the real upgrade
        # replaces it with the template, jev gate and all, so the hint would be wrong advice.
        gates_refresh_pending = check_only and any(
            o.artifact.rel == ".dk/gates.yaml" for o in updated
        )
        if not gates_refresh_pending and has_jev_gate(project_root) is False:
            console.print(f"\n[yellow]{missing_gate_hint()}[/yellow]", highlight=False, soft_wrap=True)
        if not gates_refresh_pending and runs_dk_jev_directly(project_root):
            console.print(f"\n[yellow]{DIRECT_GATE_HINT}[/yellow]", highlight=False, soft_wrap=True)
    except Exception:  # noqa: BLE001 — a hint is never worth failing an upgrade over
        pass

    # #269: gates.yaml running another stack's gates. The file is the project's, so this is a
    # hint (on --check too, and never drift), not a rewrite.
    try:
        from dkify.scaffold.stack import preset_hint

        hint = preset_hint(project_root)
        if hint:
            console.print(f"\n[yellow]{hint}[/yellow]", highlight=False, soft_wrap=True)
    except Exception:  # noqa: BLE001 — a hint is never worth failing an upgrade over
        pass

    if backup_dir is not None and backup_dir.exists():
        console.print(f"\n[dim]Overwritten files backed up to {backup_dir.relative_to(project_root)}/[/dim]")

    stale_paths = []
    if check_only and not no_rehome:
        from dkify.scaffold.rehome import scan as _scan_stale

        stale_paths = _scan_stale(project_root)
        if stale_paths:
            console.print(
                "\n[yellow]Absolute paths pointing at another checkout[/yellow] "
                "— these break as soon as the repo is cloned or moved:"
            )
            for s_ in stale_paths[:10]:
                console.print(f"    [yellow]→[/yellow] {s_.rel} [dim]({s_.locator})[/dim]")
            console.print("  Fix: [cyan]dkify upgrade[/cyan] (rehomes automatically)")

    if check_only:
        # Non-zero when there is anything to do, so this is usable as a CI gate.
        # `added` is the summary list: vendored-tree refreshes and `_install_if_missing`
        # land here without going through `report.has_drift` (#285). `extras_updated`
        # is the same for scaffold_extras whose recorded hash moved.
        if (ctx.pin_blocked or report.has_drift or blocked or config_changed or stale_paths or added or removed
                or extras_updated or renames):
            console.print(f"\n[yellow]Drift found.[/yellow] Run `{fix_hint}` to apply.")
            raise typer.Exit(1)
        console.print("\n[green]Up to date.[/green]")
        return

    if ctx.pin_blocked:
        console.print("\n[yellow]Upgrade incomplete; version pin retained.[/yellow]")
        raise typer.Exit(1)
    if added or updated_paths:
        console.print("\n[green]Upgrade complete.[/green]")
    else:
        console.print("\n[green]Already up to date.[/green]")


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable[[UpgradeCtx], None]


UPGRADE_STEPS: tuple[Step, ...] = (
    Step("preflight", preflight),
    Step("app_harnesses", app_harnesses),
    Step("pack_command_ids", pack_command_ids),
    Step("commands", commands),
    Step("retire_distributor", retire_distributor),
    Step("core_plan", core_plan),
    Step("lane_migration", lane_migration),
    Step("sparse_config", sparse_config),
    Step("apply_plan", apply_plan),
    Step("reconcile_dropped", reconcile_dropped),
    Step("retire_agent_targets", retire_agent_targets),
    Step("distributor", distributor),
    Step("plane", plane),
    Step("agent_extras", agent_extras),
    Step("packs", packs),
    Step("config_blocks", config_blocks),
    Step("principles", principles),
    Step("env_example", env_example),
    Step("untrack_machine_local", untrack_machine_local),
    Step("lane_report", lane_report),
    Step("commit_state", commit_state),
    Step("command_ids", command_ids),
    Step("pin", pin),
    Step("summary", summary),
)
