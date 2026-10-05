"""Ordered init phases, sharing core artifacts with upgrade. [NOLOG]"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import typer
import yaml
from rich.table import Table

from dkify import commands
from dkify import configure_steps as steps
from dkify.agents import INTEGRATIONS
from dkify.config import (
    default_store_block,
    default_telemetry_block,
    init_execution_block,
)
from dkify.config.registry import DEFAULT_EXECUTION_MODE
from dkify.config.registry import MESH_MODES as VALID_MESH_MODES
from dkify.jev import DEFAULT_JEV_ON_ERROR, default_jev_block
from dkify.packs import ensure_env_example, scaffold_pack
from dkify.scaffold import runtime_setup
from dkify.scaffold.init import (
    DISTRIBUTOR_MEMORY_FILE,
    PLANE_SCAFFOLD_ASSETS,
    SCAFFOLD_DISTRIBUTOR_DIR,
    SCAFFOLD_ORCHESTRATE_DIR,
    SCAFFOLD_TO_DK_ROOT,
    SCAFFOLD_TO_DK_ROOT_ALWAYS,
    SCAFFOLD_TO_MEMORY,
    SCAFFOLD_TO_SUBDIR,
    SCAFFOLD_TO_TEMPLATES,
    VALID_DISTRIBUTOR_MODES,
    _backup_foreign_dk,
    _record_initial_manifest,
    console,
    default_plane_block,
    ensure_gitattributes,
    ensure_gitignore,
)
from dkify.scaffold.stack import preset_for


@dataclass
class InitCtx:
    name: str
    ai: str
    force: bool
    no_git: bool
    branch_numbering: str
    mesh_mode: str
    mesh_tag: str
    mesh_remote: str
    mesh_stale_days: int
    mesh_default_remote: str
    mesh_read_only: bool
    mesh_handoff_expiry_days: int
    distributor: str
    distributor_session_start_hook: bool
    plane: bool
    plane_agent: str | None
    plane_model: str | None
    jev: str
    packs: str
    github_ci: bool | None
    attribution_mode: str | None
    interactive: bool | None
    runtime: bool | None
    profile: str
    project_root: Path = field(init=False)
    dk_dir: Path = field(init=False)
    agents: list[str] = field(init=False)
    templates_dir: Path = field(init=False)
    pack_registry: dict[str, Any] = field(init=False)
    pack_choices: list[Any] = field(init=False)
    selected_packs: list[str] = field(init=False)
    stack: Any = field(init=False)
    stack_gates: str = field(init=False)
    execution_mode: str = field(init=False)
    jev_on_error: str = field(init=False)
    telemetry_wanted: bool = field(init=False)
    scaffold_changes: list[tuple[str, str]] = field(init=False)
    force_preset: bool = field(init=False)
    distributor_on: bool = field(init=False)
    config: dict[str, Any] = field(init=False)
    config_path: Path = field(init=False)
    files_created: list[str] = field(init=False)
    specs: list[Any] = field(init=False)
    extras_by_agent: dict[str, list[str]] = field(init=False)
    runtime_result: Any = field(init=False)
    scaffold_src: Path = field(init=False)
    core_artifacts: list[Any] = field(init=False)
    init_manifest: Any = field(init=False)
    fresh_commands: bool = field(init=False)
    #: Spec 015: the app render plan, and the agents and packs it was checked against.
    app_plan: list[Any] = field(default_factory=list, init=False)
    app_inputs: tuple = field(default=(), init=False)
    app_handover: dict = field(default_factory=dict, init=False)
    app_backup_dir: Path | None = field(default=None, init=False)


def _apply_core(ctx: InitCtx, artifacts: list[Any]):
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.refresh import IncompleteSetupError, Mode, Status, apply

    # Pack installation may have added receipts since the preceding init phase.
    ctx.init_manifest = mf.load(ctx.project_root)
    report = apply(artifacts, ctx.init_manifest, ctx.project_root, mode=Mode.INIT,
                   dkify_version=__version__)
    mf.save(ctx.project_root, ctx.init_manifest, dkify_version=__version__)
    blocked = report.of(Status.BLOCKED)
    if blocked:
        raise IncompleteSetupError((o.artifact.rel for o in blocked),
                                   retry="the same dkify init command with --force")
    return report


def parse_flags(ctx: InitCtx) -> None:
    from dkify import BANNER

    console.print(BANNER, style="bold cyan")
    ctx.project_root = Path.cwd()
    ctx.dk_dir = ctx.project_root / ".dk"
    ctx.fresh_commands = not ctx.dk_dir.exists()
    ctx.agents = [a.strip().lower() for a in ctx.ai.split(",")]
    for agent in ctx.agents:
        if agent not in INTEGRATIONS:
            console.print(f"[red]Unknown agent: {agent}[/red]")
            console.print(f"Available: {', '.join(INTEGRATIONS.keys())}")
            raise typer.Exit(1)
    if ctx.plane and (not ctx.plane_agent):
        console.print(
            "[red]--plane requires --plane-agent; no delivery agent is inferred.[/red]"
        )
        raise typer.Exit(1)
    if ctx.plane_agent and ctx.plane_agent not in ctx.agents:
        console.print("[red]--plane-agent must also be present in --ai.[/red]")
        raise typer.Exit(1)
    if ctx.profile not in commands.PROFILES:
        console.print(f"[red]Unknown profile: {ctx.profile}[/red]")
        console.print(f"Available: {', '.join(commands.PROFILES)}")
        raise typer.Exit(1)


def existing_dk(ctx: InitCtx) -> None:
    if ctx.dk_dir.exists() and (not ctx.force):
        console.print("[red].dk/ already exists. Use --force to overwrite.[/red]")
        raise typer.Exit(1)
    if ctx.dk_dir.exists():
        # `--force` over a manifest no writer may act on (`future`, or an untrusted
        # `sources` row) refuses here, before the first script, store or backup is written.
        from dkify.scaffold import manifest as mf

        mf.require_writable(mf.load(ctx.project_root))
    # Resolve through the module at call time. A test or embedding caller may
    # change the template finder before this step first imports; capturing it
    # here would retain that temporary override for the process lifetime.
    from dkify.scaffold import init as init_module

    ctx.templates_dir = init_module._find_templates_dir()


def resolve_packs(ctx: InitCtx) -> None:
    from dkify.packs import available_packs
    from dkify.scaffold.prompts import (
        SelectionError,
        build_choices,
        parse_selection,
        render_choice_table,
    )

    ctx.pack_registry = available_packs(ctx.templates_dir)
    ctx.pack_choices = build_choices(ctx.pack_registry)
    ctx.selected_packs: list[str] = []
    if ctx.packs.strip():
        try:
            ctx.selected_packs = parse_selection(ctx.packs, ctx.pack_choices)
        except SelectionError as e:
            console.print(f"[red]{e}[/red]\n")
            render_choice_table(ctx.pack_choices)
            raise typer.Exit(1)
        if any(tok.strip().isdigit() for tok in ctx.packs.replace(",", " ").split()):
            console.print(
                "[red]--packs takes pack names, not numbers.[/red] The numbering only exists in the interactive picker."
            )
            raise typer.Exit(1)
    console.print(
        f"Initializing [bold]{ctx.name}[/bold] with agents: [cyan]{', '.join(ctx.agents)}[/cyan]\n"
    )


def app_harnesses(ctx: InitCtx, *, warn: bool = True) -> None:
    """Spec 015: validate, plan and check every harness before `write_config` writes.

    The same block as upgrade's `app_harnesses` step. Packs selected on this run are not
    in `.dk/config.yaml` yet, so they are registered here too. Any error exits 1 with
    every error printed, before init writes anything (FR-020).
    """
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.upgrade_steps import app_harness_gate

    packs = {slug: ctx.pack_registry[slug] for slug in ctx.selected_packs
             if slug in ctx.pack_registry}
    gate = app_harness_gate(ctx.project_root, ctx.templates_dir, ctx.agents,
                            mf.load(ctx.project_root), extra_packs=packs, warn=warn)
    ctx.app_plan = gate.plan
    ctx.app_handover = gate.handover
    ctx.app_inputs = (tuple(ctx.agents), tuple(ctx.selected_packs))


def _apply_app(ctx: InitCtx, artifacts: list[Any]) -> list[str]:
    """Write app renders through the refresh table, never `Mode.INIT`; return what was written.

    Init replaces its own generated surface, but an app render path is not init's to
    claim: a file there that dkify did not record for this owner is `untracked`
    (clarification Q2) and an edited recorded render is `local` or `conflict`. Those are
    kept and reported; `--force` replaces them only after a backup under
    `.dk/.upgrade-backup/`, as upgrade does.
    """
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.refresh import IncompleteSetupError, Mode, Status, apply
    from dkify.scaffold.upgrade_steps import record_handover

    ctx.init_manifest = mf.load(ctx.project_root)
    backup_dir = None
    if ctx.force:
        if ctx.app_backup_dir is None:
            # One backup folder per init run, however many agents it renders for.
            n = 0
            while (ctx.project_root / ".dk" / ".upgrade-backup" / f"{n:03d}").exists():
                n += 1
            ctx.app_backup_dir = ctx.project_root / ".dk" / ".upgrade-backup" / f"{n:03d}"
        backup_dir = ctx.app_backup_dir
    report = apply(artifacts, ctx.init_manifest, ctx.project_root, mode=Mode.UPGRADE,
                   force=ctx.force, backup_dir=backup_dir, dkify_version=__version__)
    record_handover(ctx.init_manifest, report, ctx.app_handover, __version__)
    mf.save(ctx.project_root, ctx.init_manifest, dkify_version=__version__)
    blocked = report.of(Status.BLOCKED)
    if blocked:
        raise IncompleteSetupError((o.artifact.rel for o in blocked),
                                   retry="the same dkify init command with --force")
    for o in report.of(Status.CONFLICT, Status.UNTRACKED, Status.LOCAL):
        rel = o.artifact.rel
        if o.note == "forced":
            saved = backup_dir.relative_to(ctx.project_root) / rel
            console.print(f"[yellow]{rel}: replaced a file dkify did not write; "
                          f"the old bytes are in {saved}[/yellow]", highlight=False)
        elif o.status is Status.LOCAL:
            # `--force` keeps a hand-edited render too, so it is not offered as the fix.
            console.print(f"[yellow]{rel}: kept — the recorded {o.artifact.owner} render "
                          "was edited by hand; delete it and rerun `dkify upgrade` to get "
                          "the render back[/yellow]", highlight=False, soft_wrap=True)
        else:
            console.print(f"[yellow]{rel}: kept — this file is not the recorded "
                          f"{o.artifact.owner} render, so it was left as it is; "
                          "`dkify upgrade --force` replaces it after a backup[/yellow]",
                          highlight=False, soft_wrap=True)
    written = (Status.ADD, Status.UPDATE, Status.CONFLICT, Status.UNTRACKED)
    return [o.artifact.rel for o in report.outcomes
            if o.status in written and (o.status in (Status.ADD, Status.UPDATE)
                                        or o.note == "forced")]


def resolve_mesh(ctx: InitCtx) -> None:
    if ctx.mesh_mode not in VALID_MESH_MODES:
        console.print(
            f"[red]Invalid --mesh-mode: {ctx.mesh_mode}. Must be one of {', '.join(VALID_MESH_MODES)}.[/red]"
        )
        raise typer.Exit(1)
    if ctx.distributor not in VALID_DISTRIBUTOR_MODES:
        console.print(
            f"[red]Invalid --distributor: {ctx.distributor}. Must be one of {', '.join(VALID_DISTRIBUTOR_MODES)}.[/red]"
        )
        raise typer.Exit(1)
    from dkify.config.registry import JEV_MODES

    if ctx.jev not in JEV_MODES:
        console.print(
            f"[red]Invalid --jev: {ctx.jev}. Must be one of {', '.join(JEV_MODES)}.[/red]"
        )
        raise typer.Exit(1)
    from dkify import attribution as attribution_rule
    from dkify.attribution_policy import detect_conflict
    from dkify.config import read_config

    kept = (
        read_config(ctx.project_root).get("attribution")
        if ctx.dk_dir.exists()
        else None
    )
    if ctx.attribution_mode is None and kept in attribution_rule.MODES:
        ctx.attribution_mode = kept
    if ctx.attribution_mode is None:
        conflict = detect_conflict(ctx.project_root)
        ctx.attribution_mode = "none" if conflict else attribution_rule.DEFAULT_MODE
        if conflict:
            console.print(
                f"[yellow]attribution: none — {conflict} forbids co-author/tool trailers, so dkify adds no authorship rule. Pass --attribution dkify to use the Dkify author and trailer anyway.[/yellow]",
                highlight=False,
                soft_wrap=True,
            )
    elif ctx.attribution_mode not in attribution_rule.MODES:
        console.print(
            f"[red]Invalid --attribution: {ctx.attribution_mode}. Must be one of {', '.join(attribution_rule.MODES)}.[/red]"
        )
        raise typer.Exit(1)
    import sys

    if ctx.interactive is None:
        ctx.interactive = sys.stdin.isatty()


def detect_stack(ctx: InitCtx) -> None:
    from dkify.scaffold.stack import detect_stack, render_gates_yaml

    ctx.stack = detect_stack(ctx.project_root)
    gates_template = (ctx.templates_dir / "scaffold" / "gates.yaml").read_text()
    ctx.stack_gates = render_gates_yaml(gates_template, ctx.stack)


def interactive_walk(ctx: InitCtx) -> None:
    ctx.execution_mode = DEFAULT_EXECUTION_MODE
    ctx.jev_on_error = DEFAULT_JEV_ON_ERROR
    ctx.telemetry_wanted = False
    ctx.scaffold_changes: list[tuple[str, str]] = []
    ctx.force_preset = False
    if ctx.interactive:
        shipped = steps.template_defaults(ctx.templates_dir)
        if ctx.stack.name != "python":
            rendered_rows = (yaml.safe_load(ctx.stack_gates) or {}).get("gates") or []
            shipped["_gate_rows"] = rendered_rows
            shipped["gates.preset"] = preset_for(ctx.stack)
        defaults = {
            "ai": ctx.agents,
            "profile": ctx.profile,
            "branch_numbering": ctx.branch_numbering,
            "execution.mode": ctx.execution_mode,
            **{k: v for k, v in shipped.items() if not k.startswith("_")},
            "distributor.mode": ctx.distributor,
            "jev.mode": ctx.jev,
            "jev.on_error": ctx.jev_on_error,
            "mesh.mode": ctx.mesh_mode,
            "mesh.tag": ctx.mesh_tag,
            "mesh.remote": ctx.mesh_remote or None,
            "plane.enabled": ctx.plane,
            "plane.driver.agent": ctx.plane_agent,
            "telemetry.enabled": False,
            "github_ci": ctx.github_ci
            if ctx.github_ci is not None
            else steps.ci_default(ctx.project_root),
            "packs": ctx.selected_packs,
        }
        walk = steps.Walk(
            values=dict(defaults),
            prompter=steps.TyperPrompter(),
            mode="init",
            gate_rows=shipped["_gate_rows"],
            known_agents=tuple(INTEGRATIONS),
            distributor_file=True,
            mesh_default_remote=ctx.mesh_default_remote or None,
            pack_choices=ctx.pack_choices if ctx.pack_registry else [],
        )
        answers = steps.walk(walk, steps.INIT_STEPS)
        ctx.agents = list(answers["ai"])
        ctx.profile = answers["profile"]
        ctx.branch_numbering = answers["branch_numbering"]
        ctx.execution_mode = answers["execution.mode"]
        ctx.distributor = answers["distributor.mode"]
        ctx.jev = answers["jev.mode"]
        ctx.jev_on_error = answers.get("jev.on_error", ctx.jev_on_error)
        ctx.mesh_mode = answers["mesh.mode"]
        ctx.mesh_tag = answers.get("mesh.tag") or ctx.mesh_tag
        ctx.mesh_remote = answers.get("mesh.remote") or ctx.mesh_remote
        ctx.plane = answers["plane.enabled"]
        ctx.plane_agent = (
            answers.get("plane.driver.agent") if ctx.plane else ctx.plane_agent
        )
        ctx.telemetry_wanted = bool(answers["telemetry.enabled"])
        if answers["github_ci"] != defaults["github_ci"]:
            ctx.github_ci = answers["github_ci"]
        ctx.selected_packs = list(answers.get("packs") or [])
        ctx.scaffold_changes = [
            (key, steps.as_text(key, answers[key]))
            for key in steps.SCAFFOLD_FILE_KEYS
            if key in answers
            and answers[key] != defaults.get(key)
            and (ctx.distributor == "on" or not key.startswith("distributor."))
        ]
        ctx.force_preset = walk.force_preset
        if ctx.plane and ctx.plane_agent not in ctx.agents:
            console.print(
                "[red]The Plane delivery agent must also be one of the agents.[/red]"
            )
            raise typer.Exit(1)
    if ctx.mesh_mode == "on-gh-custom" and (not ctx.mesh_remote):
        console.print("[red]--mesh-remote URL is required for on-gh-custom[/red]")
        raise typer.Exit(1)
    if ctx.app_inputs and ctx.app_inputs != (tuple(ctx.agents), tuple(ctx.selected_packs)):
        # The walk changed the agents or packs the app plan was checked against. Check
        # again, still before `write_config` writes anything. The override warnings were
        # printed the first time.
        app_harnesses(ctx, warn=False)


def write_config(ctx: InitCtx) -> None:
    if ctx.force and ctx.dk_dir.exists():
        backup_dir, backed_up, overwritten = _backup_foreign_dk(
            ctx.project_root,
            ctx.dk_dir,
            ctx.templates_dir,
            profile=ctx.profile,
            distributor_on=ctx.distributor == "on",
            plane_on=ctx.plane,
            mesh_on=ctx.mesh_mode != "off",
        )
        if backup_dir is not None:
            overwritten_set = set(overwritten)
            backup_rel = backup_dir.relative_to(ctx.project_root).as_posix()
            console.print(
                f"\n[yellow]Existing .dk/ has {len(backed_up)} non-scaffold file(s). Backing them up to [cyan]{backup_rel}/[/cyan] before writing:[/yellow]"
            )
            for rel in backed_up:
                if rel in overwritten_set:
                    console.print(
                        f"    [red]![/red] {rel}  [dim](will be replaced)[/dim]"
                    )
                else:
                    console.print(f"    [dim]·[/dim] {rel}")
    console.print("[dim]Creating .dk/ scaffold...[/dim]")
    for subdir in ["memory", "specs", "plans", "bugs", "scripts/bash", "templates"]:
        (ctx.dk_dir / subdir).mkdir(parents=True, exist_ok=True)
    if not any(p.is_dir() for p in ctx.project_root.glob(".dk-*")):
        (ctx.dk_dir / "packs").mkdir(parents=True, exist_ok=True)
    ctx.distributor_on = ctx.distributor == "on"
    from dkify import __version__

    ctx.config = {
        "name": ctx.name,
        "ai": ctx.agents,
        "version": __version__,
        "branch_numbering": ctx.branch_numbering,
        "attribution": ctx.attribution_mode,
        "profile": ctx.profile,
        "profile_overrides": {"add": [], "remove": []},
        "packs": [],
        "mesh": {
            "mode": ctx.mesh_mode,
            "tag": ctx.mesh_tag,
            "remote": ctx.mesh_remote or None,
            "default_remote": ctx.mesh_default_remote or None,
            "read_only": ctx.mesh_read_only,
            "stale_days": ctx.mesh_stale_days,
            "handoff_expiry_days": ctx.mesh_handoff_expiry_days,
            "session_start_hook": False,
        },
        "distributor": {
            "mode": ctx.distributor,
            "session_start_hook": ctx.distributor_on
            and ctx.distributor_session_start_hook,
            "config_path": ".dk/distributor.yaml",
            "prices_path": ".dk/prices.yaml",
            "telemetry_dir": ".dk/telemetry",
        },
        "plane": default_plane_block(
            enabled=ctx.plane, agent=ctx.plane_agent, model=ctx.plane_model
        ),
        "execution": init_execution_block(ctx.execution_mode),
        "jev": {**default_jev_block(ctx.jev), "on_error": ctx.jev_on_error},
        "telemetry": default_telemetry_block(),
        "store": default_store_block(),
    }
    ctx.config_path = ctx.dk_dir / "config.yaml"
    with open(ctx.config_path, "w") as f:
        yaml.dump(ctx.config, f, default_flow_style=False, sort_keys=False)
    from dkify.store.db import init_store

    init_store(ctx.project_root, ctx.config, copy_schema=False)
    console.print("[dim]Initialized .dk/dkify.sqlite[/dim]")


def core_plan(ctx: InitCtx) -> None:
    from dkify.scaffold.artifacts import build_core_plan
    from dkify.scaffold.manifest import load

    ctx.core_artifacts = build_core_plan(
        ctx.project_root,
        ctx.config,
        ctx.templates_dir,
        agents=ctx.agents,
        install_distributor=ctx.distributor_on,
        install_mesh=ctx.mesh_mode != "off",
        install_plane=ctx.plane,
    )
    if ctx.stack.name != "python":
        from dataclasses import replace
        from dkify.config.sparse_migrate import convert
        stack_seed = convert("gates", ctx.project_root / ".dk/gates.yaml", ctx.stack_gates, pristine=False)
        ctx.core_artifacts = [replace(a, render=lambda: stack_seed.encode())
                              if a.rel == ".dk/gates.yaml" else a for a in ctx.core_artifacts]
    ctx.init_manifest = load(ctx.project_root)
    console.print("[dim]Installing scripts...[/dim]")
    early = [
        art
        for art in ctx.core_artifacts
        if art.rel.startswith(
            (
                ".dk/scripts/",
                ".dk/memory/",
                ".dk/templates/",
            )
        )
        or art.rel
        in {
            ".dk/plane-bindings.yaml",
            ".dk/gates.yaml",
            ".dk/tags.yaml",
            ".dk/distributor.yaml",
            ".dk/prices.yaml",
        }
    ]
    _apply_core(ctx, early)
    console.print("[dim]Installing scaffold files...[/dim]")
    ctx.scaffold_src = ctx.templates_dir / "scaffold"


def vendored_trees(ctx: InitCtx) -> None:
    if ctx.distributor_on:
        (ctx.dk_dir / "telemetry" / "runs").mkdir(parents=True, exist_ok=True)
    if ctx.plane:
        plane_src = ctx.templates_dir / SCAFFOLD_ORCHESTRATE_DIR
        plane_dst = ctx.dk_dir / "plane"
        if plane_src.is_dir():
            console.print("[dim]Vendoring Plane client (.dk/plane/)...[/dim]")
            if plane_dst.exists():
                shutil.rmtree(plane_dst)
            shutil.copytree(
                plane_src,
                plane_dst,
                ignore=shutil.ignore_patterns(
                    "__pycache__",
                    ".venv",
                    ".mypy_cache",
                    ".pytest_cache",
                    ".ruff_cache",
                    "*.pyc",
                ),
            )


def stack_answers(ctx: InitCtx) -> None:
    console.print(
        f"[dim]Stack: {ctx.stack.label}"
        + (
            f" ({ctx.stack.evidence})"
            if ctx.stack.evidence
            else " — no language gates activated"
        )
        + "[/dim]"
    )
    if ctx.scaffold_changes:
        from dkify.config import batch

        try:
            batch.apply(ctx.project_root, ctx.scaffold_changes, force=ctx.force_preset)
        except batch.BatchError as exc:
            console.print(
                f"[yellow]Could not apply {exc.key}: {exc.cause}[/yellow]\n  [dim]The scaffold keeps the shipped value; change it with `dkify configure`.[/dim]",
                soft_wrap=True,
            )


def agent_surfaces(ctx: InitCtx) -> None:
    console.print("[dim]Generating commands for each agent...[/dim]")
    ctx.files_created = []
    ctx.specs = commands.resolve(
        commands.load_catalog(ctx.templates_dir), ctx.profile, {}
    )
    from dkify.agents.base import SHARED_SKILLS
    from dkify.scaffold.refresh import Status

    seeds = [
        art
        for art in ctx.core_artifacts
        if art.rel
        in {
            ".dk/models.yaml",
            ".dk/pipelines/auto.yaml",
        }
    ]
    for outcome in _apply_core(ctx, seeds).outcomes:
        if outcome.status is Status.ADD:
            ctx.files_created.append(outcome.artifact.rel)
    canonical = [
        art for art in ctx.core_artifacts if art.rel.startswith(".dk/commands/")
    ]
    _apply_core(ctx, canonical)
    ctx.files_created.extend(art.rel for art in canonical)
    ctx.extras_by_agent: dict[str, list[str]] = {}
    for agent_name in ctx.agents:
        integration_cls = INTEGRATIONS[agent_name]
        integration = integration_cls()
        command_paths = {
            integration.command_path(ctx.project_root, name)
            .relative_to(ctx.project_root)
            .as_posix()
            for name in [
                *(spec.name for spec in ctx.specs),
                *(skill_name for skill_name, _, _ in SHARED_SKILLS),
            ]
        }
        agent_plan = [art for art in ctx.core_artifacts if art.rel in command_paths]
        _apply_core(ctx, agent_plan)
        ctx.files_created.extend(art.rel for art in agent_plan)
        # App renders (spec 015) go with this agent's commands, before its extras, so
        # goose's slash-commands block lists them as upgrade's does.
        app_plan = [art for art in ctx.app_plan if art.agent == agent_name]
        if app_plan:
            ctx.files_created.extend(_apply_app(ctx, app_plan))
        if agent_name == "claude":
            extras_plan = [a for a in ctx.core_artifacts if a.agent == "claude" and
                           (a.rel.startswith(".claude/hooks/") or a.rel == ".claude/settings.json")]
            _apply_core(ctx, extras_plan)
            extras = [a.rel for a in extras_plan]
        else:
            extras = integration.scaffold_extras(ctx.project_root)
        ctx.files_created.extend(extras)
        if agent_name != "claude":
            ctx.extras_by_agent[agent_name] = list(extras)
            from dkify import __version__
            from dkify.scaffold import manifest as mf
            from dkify.scaffold.upgrade_steps import _record_extra

            ctx.init_manifest = mf.load(ctx.project_root)
            volatile = integration.volatile_extras()
            for rel in extras:
                _record_extra(ctx.init_manifest, ctx.project_root, rel,
                              agent=agent_name, volatile=rel in volatile)
            mf.save(ctx.project_root, ctx.init_manifest, dkify_version=__version__)


def mcp(ctx: InitCtx) -> None:
    _apply_core(ctx, [a for a in ctx.core_artifacts if a.source.startswith("dkify.mcp:")])


def packs(ctx: InitCtx) -> None:
    if ctx.selected_packs:
        from dkify.scaffold.prompts import install_plan, render_install_plan

        render_install_plan(
            install_plan(
                [
                    ctx.pack_registry[p]
                    for p in ctx.selected_packs
                    if p in ctx.pack_registry
                ],
                project_root=ctx.project_root,
                project_name=ctx.name,
                agents=ctx.agents,
            )
        )
    for pack_name in ctx.selected_packs:
        ctx.files_created.extend(
            scaffold_pack(ctx.project_root, pack_name, ctx.agents, ctx.templates_dir)
        )


def context_files(ctx: InitCtx) -> None:
    from dkify.scaffold.context import repair_agents_link

    repair_agents_link(ctx.project_root, ctx.agents)
    from dkify.config import read_config
    from dkify.scaffold.artifacts import build_core_plan

    # Pack manifests are available only now. Rebuild the merge closures after packs so
    # the generated blocks name the installed pack commands and preserve user prose.
    config = read_config(ctx.project_root)
    context_plan = build_core_plan(
        ctx.project_root,
        config,
        ctx.templates_dir,
        agents=ctx.agents,
        install_distributor=ctx.distributor_on,
        install_mesh=ctx.mesh_mode != "off",
        install_plane=ctx.plane,
    )
    context = [
        art
        for art in context_plan
        if art.source == "dkify.scaffold.context:render_generated_block"
    ]
    from dkify.scaffold.refresh import Status

    context_report = _apply_core(ctx, context)
    for agent_name in ctx.agents:
        integration = INTEGRATIONS[agent_name]()
        ctx.files_created.append(
            str(
                integration.context_file_path(ctx.project_root).relative_to(
                    ctx.project_root
                )
            )
        )
    if any(
        o.artifact.rel == "AGENTS.md" and o.status is Status.MERGED
        for o in context_report.outcomes
    ):
        ctx.files_created.append("AGENTS.md")
    pointer = [
        art
        for art in context_plan
        if art.source == "dkify.scaffold.context:CLAUDE_POINTER_BLOCK"
    ]
    if pointer:
        report = _apply_core(ctx, pointer)
        if any(o.status is Status.MERGED for o in report.outcomes):
            ctx.files_created.append("CLAUDE.md")


def env_example(ctx: InitCtx) -> None:
    from dkify.scaffold.owned import env_artifact
    from dkify.config import read_config
    _apply_core(ctx, [env_artifact(ctx.project_root, read_config(ctx.project_root))])


def git_init(ctx: InitCtx) -> None:
    if not ctx.no_git:
        git_dir = ctx.project_root / ".git"
        if not git_dir.exists():
            console.print("[dim]Initializing git repository...[/dim]")
            subprocess.run(
                ["git", "init"], cwd=ctx.project_root, capture_output=True, check=False
            )


def build_system(ctx: InitCtx) -> None:
    from dkify.scaffold import makefiles

    _apply_core(ctx, [a for a in ctx.core_artifacts if a.rel.startswith(".dk/make/") or a.rel == "Makefile"])
    for pack_name in ctx.selected_packs:
        registered = makefiles.install_pack(
            ctx.project_root,
            ctx.pack_registry[pack_name]["slug"],
            ctx.pack_registry[pack_name],
        )
        if registered:
            ctx.files_created.append(registered)


def github_ci(ctx: InitCtx) -> None:
    want_ci = ctx.github_ci
    if want_ci is None:
        theirs = steps.existing_workflows(ctx.project_root)
        want_ci = (ctx.project_root / ".dk" / "make" / "common.mk").exists() and (
            not theirs
        )
        if theirs:
            console.print(
                f"[yellow]{steps.ci_skipped_line(theirs)}[/yellow]",
                highlight=False,
                soft_wrap=True,
            )
    if want_ci:
        installed_ci = steps.install_github_ci(ctx.project_root, ctx.templates_dir)
        if installed_ci:
            ctx.files_created.append(installed_ci)


def record_manifest(ctx: InitCtx) -> None:
    # Complete the remaining owned files, then persist safe write receipts before snapshots.
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    pending = [a for a in ctx.core_artifacts if a.rel not in ctx.init_manifest.entries and not a.rel.startswith(".dk/commands/")]
    _apply_core(ctx, pending)
    existing = mf.load(ctx.project_root)
    from dkify.command_bodies import MIGRATION
    # Existing legacy bodies require Task 11 preservation, including init --force.
    if ctx.fresh_commands:
        existing.migrations = sorted(set(existing.migrations) | {MIGRATION})
    existing.entries.update(ctx.init_manifest.entries)
    existing.tombstones = sorted(set(existing.tombstones) | set(ctx.init_manifest.tombstones))
    mf.save(ctx.project_root, existing, dkify_version=__version__)
    from dkify.config import read_config
    _record_initial_manifest(
        ctx.project_root,
        read_config(ctx.project_root),
        ctx.templates_dir,
        ctx.agents,
        ctx.distributor_on,
        install_mesh=ctx.mesh_mode != "off",
        install_plane=ctx.plane,
        extras=ctx.extras_by_agent,
    )


def gitignore(ctx: InitCtx) -> None:
    # The shared plan writes the rules before the initial manifest. All that is left is to
    # say, loudly, when it held `!.env.example` back from a template that sets values
    # (DKOSPLAT-98) — `init` into an existing repo can meet one. Names only. [NOLOG]
    from dkify.scaffold.init import warn_env_example_refusal

    warn_env_example_refusal(ctx.project_root)


def runtime(ctx: InitCtx) -> None:
    from dkify.scaffold import runtime_setup

    if runtime_setup.runtime_wanted(ctx.runtime):
        console.print("[dim]Building the runtime venv (.dk/.venv)...[/dim]")
        ctx.runtime_result = runtime_setup.build_runtime(ctx.project_root)
    else:
        ctx.runtime_result = runtime_setup.RuntimeSetup("skipped", "--no-runtime")


def summary(ctx: InitCtx) -> None:
    console.print()
    table = Table(title="DK Project Initialized", show_lines=False)
    table.add_column("Property", style="bold")
    table.add_column("Value")
    table.add_row("Project", ctx.name)
    table.add_row("Agents", ", ".join(ctx.agents))
    table.add_row("Config", str(ctx.config_path.relative_to(ctx.project_root)))
    table.add_row(
        "Commands",
        f"{len(ctx.specs)} per agent ({len(ctx.specs) * len(ctx.agents)} total)",
    )
    table.add_row("Profile", ctx.profile)
    table.add_row("Branch Numbering", ctx.branch_numbering)
    table.add_row("Mesh", ctx.mesh_mode)
    table.add_row("Distributor", ctx.distributor)
    table.add_row("Execution", ctx.execution_mode)
    table.add_row("Jev", ctx.jev)
    table.add_row("Plane", "on" if ctx.plane else "off (dormant)")
    table.add_row(
        "Packs", ", ".join(ctx.selected_packs) if ctx.selected_packs else "(none)"
    )
    table.add_row("Runtime", runtime_setup.RUNTIME_ROW[ctx.runtime_result.status])
    console.print(table)
    runtime_setup.report(ctx.runtime_result, console)
    needs_services = [
        ctx.pack_registry[p]["slug"]
        for p in ctx.selected_packs
        if (ctx.pack_registry[p].get("requires") or {}).get("services")
    ]
    if needs_services:
        console.print(
            "\n[dim]Start shared services + provision each pack's database:[/dim]\n  [cyan]dkify services up[/cyan]"
        )
        for slug in needs_services:
            console.print(f"  [cyan]dkify services provision {ctx.name} {slug}[/cyan]")
    if ctx.telemetry_wanted:
        console.print(
            "\n[dim]Telemetry stays off until you consent, with the payload in front of you:[/dim]\n  [cyan]dkify telemetry enable[/cyan]  [dim](after your first run)[/dim]"
        )
    if ctx.distributor_on:
        console.print(
            "\n[dim]Distributor enabled. Bootstrap the runtime with:[/dim]\n  [cyan]bash .dk/scripts/bash/distributor-bootstrap.sh[/cyan]"
        )
    console.print(f"\n[dim]Created {len(ctx.files_created)} files.[/dim]")
    console.print("\n[bold green]Next steps:[/bold green]")
    console.print(
        "  1. Run [cyan]/dk-constitution[/cyan] to establish project conventions"
    )
    console.print("  2. Run [cyan]/dk-specify[/cyan] to create your first feature spec")
    console.print(
        "  3. Or run [cyan]/dk-auto <brief.md>[/cyan] for autonomous pipeline\n"
    )


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable[[InitCtx], None]


INIT_STEPS: tuple[Step, ...] = (
    Step("parse_flags", parse_flags),
    Step("existing_dk", existing_dk),
    Step("resolve_packs", resolve_packs),
    Step("app_harnesses", app_harnesses),
    Step("resolve_mesh", resolve_mesh),
    Step("detect_stack", detect_stack),
    Step("interactive_walk", interactive_walk),
    Step("write_config", write_config),
    Step("core_plan", core_plan),
    Step("vendored_trees", vendored_trees),
    Step("stack_answers", stack_answers),
    Step("agent_surfaces", agent_surfaces),
    Step("mcp", mcp),
    Step("packs", packs),
    Step("context_files", context_files),
    Step("env_example", env_example),
    Step("git_init", git_init),
    Step("build_system", build_system),
    Step("github_ci", github_ci),
    Step("record_manifest", record_manifest),
    Step("gitignore", gitignore),
    Step("runtime", runtime),
    Step("summary", summary),
)
