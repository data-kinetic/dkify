"""dkify check — Validate DK project setup."""

import shutil
from pathlib import Path

import typer
import yaml
from rich.markup import escape
from rich.table import Table

from dkify.agents import INTEGRATIONS
from dkify.scaffold.init import _find_templates_dir
from dkify.agents.base import SHARED_SKILLS
from dkify.config import read_config, resolve_profile

from dkify.output import console


def _skill_syntax_issue(path: Path) -> str | None:
    """Validate portable Agent Skills fields independently of template freshness."""
    if path.name != "SKILL.md":
        return None
    from dkify.commands import strip_frontmatter, CatalogError
    try:
        frontmatter, _ = strip_frontmatter(path.read_text())
    except CatalogError as exc:
        return str(exc)
    name = frontmatter.get("name")
    description = frontmatter.get("description")
    if not isinstance(name, str) or not name.strip():
        return "frontmatter requires a non-empty name"
    if name != path.parent.name:
        return f"frontmatter name {name!r} must match directory {path.parent.name!r}"
    if not isinstance(description, str) or not description.strip():
        return "frontmatter requires a non-empty description"
    return None


def _installed_manifest(pack_path: Path) -> dict | None:
    """The `pack.yaml` a pack was installed with, if it carries one.

    Packs installed before the CLI started writing their manifest out have none, hence the
    None return and the caller's fallback to the template registry.
    """
    manifest_path = pack_path / "pack.yaml"
    if not manifest_path.exists():
        return None
    try:
        return yaml.safe_load(manifest_path.read_text()) or None
    except yaml.YAMLError:
        return None


def _print_updates_report(project_root: Path) -> None:
    """Offline report of files behind the current dkify templates.

    Reuses the same manifest + `refresh.apply(..., mode=CHECK)` machinery that `doctor`
    uses, so this can never disagree with what `dkify upgrade` would actually change. No
    network — pure comparison of the manifest's recorded source vs the rendered template.
    """
    from dkify import __version__
    from dkify.config import resolve_profile
    from dkify.scaffold.manifest import load as load_manifest
    from dkify.scaffold.refresh import Mode, Status, apply

    m = load_manifest(project_root)
    if m.state in ("future", "corrupt", "invalid"):
        console.print(
            f"[yellow]updates: manifest is {m.state}; cannot compare against current templates.[/yellow]"
        )
        return

    templates_dir = _find_templates_dir()
    # T027: strict — a config that will not parse is a finding, not a default.
    config = read_config(project_root, strict=True)
    _profile, _overrides = resolve_profile(config)
    ai = config.get("ai", [])
    if isinstance(ai, str):
        ai = [ai]
    from dkify.scaffold.artifacts import build_core_plan

    plan = build_core_plan(
        project_root, config, templates_dir, agents=ai,
        install_distributor=(config.get("distributor") or {}).get("mode") == "on",
        install_mesh=(config.get("mesh") or {}).get("mode", "off") != "off",
        install_plane=bool((config.get("plane") or {}).get("enabled")),
    )
    report = apply(plan, m, project_root, mode=Mode.CHECK, dkify_version=__version__)

    behind = report.of(Status.UPDATE)
    missing = report.of(Status.ADD)
    conflicts = report.of(Status.CONFLICT)

    console.print(f"[bold]Updates available vs current dkify[/bold]  (your dkify {__version__})")
    console.print(
        f"  [yellow]{len(behind)} file(s) behind[/yellow] · "
        f"[yellow]{len(missing)} missing[/yellow] · "
        f"[red]{len(conflicts)} conflict(s)[/red]\n"
    )
    for label, group in (("behind", behind), ("missing", missing), ("conflict", conflicts)):
        if not group:
            continue
        console.print(f"  [bold]{label}:[/bold]")
        for o in group[:15]:
            console.print(f"    - {o.artifact.rel}")
        if len(group) > 15:
            console.print(f"    … and {len(group) - 15} more")
    if not (behind or missing or conflicts):
        console.print("  [green]Up to date — nothing to upgrade.[/green]")


def check_command(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed check results"),
    updates: bool = typer.Option(False, "--updates", help="Report files behind the current dkify templates (offline; no network)."),
    debug_config: bool = typer.Option(False, "--debug-config", help="Seed missing end-to-end and sweep debug configs from packaged templates."),
):
    """Validate the DK project setup and agent command files."""
    project_root = Path.cwd()
    dk_dir = project_root / ".dk"

    if not dk_dir.exists():
        console.print("[red]No .dk/ directory found. Run 'dkify init <name>' first.[/red]")
        raise typer.Exit(1)

    config_path = dk_dir / "config.yaml"
    if not config_path.exists():
        console.print("[red].dk/config.yaml not found.[/red]")
        raise typer.Exit(1)

    if debug_config:
        for name in ("debug-e2e-config", "debug-sweep-config"):
            destination = dk_dir / f"{name}.json"
            source = _find_templates_dir() / f"{name}.template.json"
            if destination.is_symlink():
                console.print(f"[red].dk/{name}.json is a symlink; leaving it unchanged.[/red]")
                raise typer.Exit(1)
            if not destination.exists():
                destination.write_bytes(source.read_bytes())
                console.print(f"[green]Seeded .dk/{name}.json[/green]")

    with open(config_path) as f:
        config = yaml.safe_load(f)

    project_name = config.get("name", "unknown")
    agents = config.get("ai", [])
    if isinstance(agents, str):
        agents = [agents]

    console.print(f"[bold]Checking DK project:[/bold] {project_name}\n")

    issues = []
    checks_passed = 0
    checks_total = 0

    # Check .dk/ subdirectories
    for subdir in ["memory", "specs", "scripts/bash", "templates"]:
        checks_total += 1
        path = dk_dir / subdir
        if path.is_dir():
            checks_passed += 1
            if verbose:
                console.print(f"  [green]OK[/green] .dk/{subdir}/")
        else:
            issues.append(f".dk/{subdir}/ missing")
            if verbose:
                console.print(f"  [red]MISSING[/red] .dk/{subdir}/")

    # Check scripts
    for script in ["create-new-feature.sh", "check-prerequisites.sh", "setup-plan.sh", "update-agent-context.sh"]:
        checks_total += 1
        path = dk_dir / "scripts" / "bash" / script
        if path.is_file():
            checks_passed += 1
            if verbose:
                console.print(f"  [green]OK[/green] .dk/scripts/bash/{script}")
        else:
            issues.append(f".dk/scripts/bash/{script} missing")
            if verbose:
                console.print(f"  [red]MISSING[/red] .dk/scripts/bash/{script}")

    # Conductor wiring (dev/full projects): the decision-log seed must ship so a fresh
    # feature dir can be cold-started by `/dk-conductor resume`. The seed is write-once —
    # presence is the check (a written log must never be reported missing, and must never
    # be overwritten by re-running the feature script).
    checks_total += 1
    _conductor_seed = dk_dir / "scripts" / "bash" / "create-new-feature.sh"
    if _conductor_seed.is_file() and "conductor-status.md" in _conductor_seed.read_text():
        checks_passed += 1
        if verbose:
            console.print("  [green]OK[/green] conductor-status seed in create-new-feature.sh")
    else:
        issues.append("create-new-feature.sh does not seed conductor-status.md (run dkify upgrade)")
        if verbose:
            console.print("  [red]MISSING[/red] conductor-status seed (run `dkify upgrade`)")

    # Check scaffold files
    for scaffold_file in [
        "templates/spec-template.md",
        "templates/plan-template.md",
        "templates/tasks-template.md",
        "templates/constitution-template.md",
        "templates/checklist-template.md",
        "templates/agent-file-template.md",
        "memory/tags.md",
        "memory/decisions.md",
        "memory/stack.md",
        # `extensions.yml` was here once and is not coming back (T033, then T040).
        #
        # It documented `hooks.after_<phase>` and nothing parsed it, so checking
        # for its presence is how `check` reported 120/120 over a project whose
        # hook capability was fiction — a check that was true and meant nothing,
        # which is worse than not checking, because it manufactures confidence in
        # exactly the thing that is missing. T033 took it off this list; T040
        # deleted the file. The note stays so nobody re-adds it as an oversight.
        #
        # Whether the file is implemented or deleted is D111/FR-009, decided in
        # Phase 4 (T040). This removes the false assurance now rather than
        # carrying it until then.
    ]:
        checks_total += 1
        path = dk_dir / scaffold_file
        if path.is_file():
            checks_passed += 1
            if verbose:
                console.print(f"  [green]OK[/green] .dk/{scaffold_file}")
        else:
            issues.append(f".dk/{scaffold_file} missing")
            if verbose:
                console.print(f"  [red]MISSING[/red] .dk/{scaffold_file}")

    # Check agent command files
    # What this project is SUPPOSED to have, which is its profile's set — not the whole
    # catalog. A `dev` install is missing `dk-plane` on purpose; reporting that as a defect
    # would make `check` cry wolf on every developer machine.
    from dkify import commands
    from dkify.config import resolve_profile

    _profile, _overrides = resolve_profile(config)
    try:
        expected_specs = commands.resolve(
            commands.load_catalog(_find_templates_dir()), _profile, _overrides,
            project_root=project_root,
        )
    except Exception as exc:  # a broken catalog is reportable, not fatal
        issues.append(f"command catalog unreadable: {exc}")
        expected_specs = ()

    for agent_name in agents:
        if agent_name not in INTEGRATIONS:
            issues.append(f"Unknown agent: {agent_name}")
            continue

        integration = INTEGRATIONS[agent_name]()

        for spec in expected_specs:
            cmd_name = spec.name
            checks_total += 1
            cmd_path = integration.command_path(project_root, cmd_name)
            if cmd_path.is_file():
                syntax_issue = _skill_syntax_issue(cmd_path)
                if syntax_issue:
                    issues.append(f"{cmd_path.relative_to(project_root)} INVALID — {syntax_issue}")
                    if verbose:
                        console.print(f"  [red]INVALID[/red] {cmd_path.relative_to(project_root)}")
                    continue
                # #43: `check` used to be an EXISTENCE check — a SKILL.md from three
                # versions ago passed identically to a current one (the 91/91 mystery).
                # The expected body is rendered and compared byte-for-byte; STALE fails
                # the exit code, per D024 (a warning that does not fail is what let six
                # commands diverge unnoticed). The remedy is `dkify upgrade` — `--adopt`
                # would bless the stale bytes as canonical.
                expected = integration.render_installed_command(spec.name, spec.summary, spec.body)
                if cmd_path.read_text() == expected:
                    checks_passed += 1
                    if verbose:
                        console.print(f"  [green]OK[/green] {cmd_path.relative_to(project_root)}")
                else:
                    issues.append(
                        f"{cmd_path.relative_to(project_root)} STALE — differs from the "
                        f"rendered command body; run `dkify upgrade`"
                    )
                    if verbose:
                        console.print(f"  [yellow]STALE[/yellow] {cmd_path.relative_to(project_root)}")
            else:
                issues.append(f"{cmd_path.relative_to(project_root)} missing")
                if verbose:
                    console.print(f"  [red]MISSING[/red] {cmd_path.relative_to(project_root)}")

        # Shared dk capabilities that are not `dk.*` commands — `lessons-learned`. Checked in
        # the same loop because they are rendered by the same path, and because their whole
        # defect was being invisible outside Claude: a check that only looks at the catalog would
        # not have noticed five agents missing them either.
        for skill_name, _, _ in SHARED_SKILLS:
            checks_total += 1
            skill_path = integration.command_path(project_root, skill_name)
            if skill_path.is_file():
                checks_passed += 1
                if verbose:
                    console.print(f"  [green]OK[/green] {skill_path.relative_to(project_root)}")
            else:
                issues.append(f"{skill_path.relative_to(project_root)} missing")
                if verbose:
                    console.print(f"  [red]MISSING[/red] {skill_path.relative_to(project_root)}")

        # Check context file
        checks_total += 1
        ctx_path = integration.context_file_path(project_root)
        if ctx_path.is_file():
            checks_passed += 1
            if verbose:
                console.print(f"  [green]OK[/green] {ctx_path.relative_to(project_root)}")
        else:
            issues.append(f"{ctx_path.relative_to(project_root)} missing")

    # Context files: is the generated block spliceable?
    #
    # A file carrying one marker of the pair cannot be regenerated — `context.splice` refuses,
    # because writing there would truncate everything below the opening marker. That refusal is
    # silent from `upgrade`'s side (it leaves the file alone and moves on, rather than aborting
    # the run), so this is where the operator finds out. Reported once per PATH: codex and
    # opencode share AGENTS.md, and the same warning twice reads like two problems.
    from dkify.scaffold.context import ContextBlockError, splice

    seen_context: set[Path] = set()
    for agent_name in agents:
        if agent_name not in INTEGRATIONS:
            continue
        ctx_path = INTEGRATIONS[agent_name]().context_file_path(project_root)
        if ctx_path in seen_context or not ctx_path.is_file():
            continue
        seen_context.add(ctx_path)
        try:
            splice(ctx_path.read_text(), "")
        except ContextBlockError as e:
            issues.append(f"{ctx_path.relative_to(project_root)}: {e}")
            console.print(f"  [red]BROKEN[/red] {ctx_path.relative_to(project_root)} — {e}")

    # Agent CLIs — reported, NOT scored.
    #
    # This used to increment `checks_total` for an outcome its own message calls optional, so a
    # laptop without the goose binary showed "58/59 checks passed" on a project with nothing
    # wrong with it. A ratio that drops for a non-failure teaches people the ratio means
    # nothing. The binary name now comes from the integration (`cli_binary`) rather than a
    # hand-maintained map in this file that had already lost `opencode`.
    console.print()
    for agent_name in agents:
        if agent_name not in INTEGRATIONS:
            continue
        tool_name = INTEGRATIONS[agent_name]().cli_binary
        if shutil.which(tool_name):
            console.print(f"  [green]FOUND[/green]   {tool_name} CLI")
        else:
            console.print(f"  [yellow]NOT FOUND[/yellow] {tool_name} CLI (optional — commands will still be generated)")

    # Jev needs OPENROUTER_API_KEY — the same key the distributor's OpenRouter roster needs.
    # Decided once, up front, so the two consumers share ONE line when both want it
    # (below) instead of warning twice about a single variable. Only when Jev would
    # actually run: mode off never calls the API, and a gates.yaml with no Jev gate
    # (`has_jev_gate` False) never runs the script at all.
    from dkify.jev import JEV_CONSUMER, JEV_ENV_VAR, has_jev_gate, jev_key_missing, jev_settings

    jev_needs_key = jev_key_missing(project_root, config) and has_jev_gate(project_root) is not False
    jev_key_reported = False

    # Distributor check (non-fatal — warnings only)
    distributor_cfg = (config.get("distributor") or {})
    distributor_mode = distributor_cfg.get("mode", "off")
    if distributor_mode == "on":
        from dkify.distributor import (
            configured_aliases,
            configured_providers,
            missing_env_vars,
            optional_env_vars,
        )

        console.print()
        dist_yaml = dk_dir / "distributor.yaml"
        if not dist_yaml.exists():
            console.print("  [yellow]WARN[/yellow]  distributor.mode='on' but .dk/distributor.yaml missing")
            console.print("        [dim]run `dkify upgrade --distributor=on` to install[/dim]")
        else:
            try:
                providers = configured_providers(project_root)
                aliases = configured_aliases(project_root)
                missing = missing_env_vars(project_root)
                venv = dk_dir / "distributor" / ".venv"
                if not providers:
                    console.print("  [yellow]WARN[/yellow]  distributor.yaml: no providers configured")
                if not aliases:
                    console.print("  [yellow]WARN[/yellow]  distributor.yaml: no models configured")
                for env_var in missing:
                    if env_var == JEV_ENV_VAR and jev_needs_key:
                        console.print(
                            f"  [yellow]WARN[/yellow]  env var unset: {env_var} "
                            f"(needed by the distributor and {JEV_CONSUMER})",
                            soft_wrap=True,
                        )
                        jev_key_reported = True
                        continue
                    console.print(f"  [yellow]WARN[/yellow]  env var unset: {env_var}")
                for env_var in optional_env_vars(project_root):
                    console.print(f"  [dim]INFO[/dim]  {env_var}: optional, not configured")
                if not venv.exists():
                    console.print("  [yellow]WARN[/yellow]  central distributor runtime not ready; run dkify distributor bootstrap")
                    console.print("        [dim]run `bash .dk/scripts/bash/distributor-bootstrap.sh`[/dim]")
                if providers and aliases and not missing and venv.exists():
                    console.print(
                        f"  [green]OK[/green]    distributor — {len(aliases)} aliases across {len(providers)} providers"
                    )
            except Exception as e:  # noqa: BLE001 — non-fatal diagnostic
                console.print(f"  [yellow]WARN[/yellow]  distributor.yaml unreadable: {e}")

    from dkify.jev import DIRECT_GATE_HINT, runs_dk_jev_directly

    if runs_dk_jev_directly(project_root):
        console.print()
        console.print(f"  [yellow]WARN[/yellow]  {DIRECT_GATE_HINT}", soft_wrap=True, highlight=False)

    if jev_needs_key and not jev_key_reported:
        console.print()
        console.print(
            f"  [yellow]WARN[/yellow]  env var unset: {JEV_ENV_VAR} (needed by {JEV_CONSUMER}, "
            f"jev.mode={jev_settings(config)['mode']}) — the gate fails open without it",
            soft_wrap=True,
        )
        console.print(
            "        [dim]set it in .env.local, or `dkify config set jev.mode off`[/dim]"
        )

    # Mesh check (non-fatal — warnings only)
    mesh_cfg = (config.get("mesh") or {})
    mesh_mode = mesh_cfg.get("mode", "off")
    if mesh_mode != "off":
        # THROUGH THE BACKEND, NOT THE 0.6.x HELPERS. `list_projects` dated a status by the
        # status FILE'S mtime, and on `on-git` the mesh is a clone — git stamps every file at
        # checkout time, so the first `check` on a new machine called every peer stale at once
        # and the one place that should have said "you are not connected to anything" instead
        # said "everyone stopped working". Staleness is now read off record content
        # (`records.is_stale`), which is the same answer on every machine.
        #
        # `digest()` is one call for the whole summary. `check` deliberately does NOT expand
        # the ages here: that costs a read per project and the detail already has two homes —
        # `dkify doctor` (DK042, with ages) and `dkify mesh status --tag <tag>`.
        from dkify.mesh import mesh_root
        from dkify.mesh.backends import MeshError, resolve_backend

        tag = mesh_cfg.get("tag", "default")
        console.print()
        try:
            backend = resolve_backend(
                config, mesh_root=mesh_root(), project=project_name, project_root=project_root
            )
            health = backend.health()
        except MeshError as e:
            backend, health = None, str(e)

        if backend is None or health != "ok":
            console.print(f"  [yellow]WARN[/yellow]  mesh.mode='{mesh_mode}' — {health}")
            console.print("        [dim]run `dkify mesh init` to create it[/dim]")
        else:
            try:
                digest = backend.digest(
                    tag,
                    project=project_name,
                    stale_days=int(mesh_cfg.get("stale_days", 7)),
                    expiry_days=int(mesh_cfg.get("handoff_expiry_days", 30)),
                )
            except MeshError as e:
                console.print(f"  [yellow]WARN[/yellow]  mesh\\[{tag}] unreadable: {e}")
            else:
                if digest.stale_read:
                    console.print(f"  [yellow]WARN[/yellow]  mesh\\[{tag}] answered from cache — {digest.stale_read}")
                for name in digest.stale_projects:
                    console.print(f"  [yellow]STALE[/yellow] mesh/{tag}/{name} — no update in {mesh_cfg.get('stale_days', 7)}d")
                if digest.handoffs_to_me:
                    console.print(
                        f"  [yellow]OPEN[/yellow]  {digest.handoffs_to_me} handoff(s) addressed to {project_name}"
                    )
                    console.print(f"        [dim]dkify mesh status --tag {tag}[/dim]")
                for slug, title in digest.recent_decisions:
                    console.print(f"  DECISION mesh/{tag}/{slug}: {title}", markup=False)
                if not digest.stale_projects and not digest.handoffs_to_me:
                    console.print(f"  [green]OK[/green]    mesh\\[{tag}] — no stale statuses or open handoffs")

    # Who actually RECEIVES the session brief (non-fatal — reporting only).
    #
    # `mesh.session_start_hook` / `distributor.session_start_hook` were reported as flags, and a
    # flag is not a delivery. Both inject a script into `.claude/settings.json` and nothing else,
    # so on a `--ai goose,codex` project the flag was true, this command said "configured", and
    # no agent ever saw a line of the brief. Name the agents instead of the flag.
    if mesh_cfg.get("session_start_hook") or distributor_cfg.get("session_start_hook"):
        console.print()
        for agent_name in agents:
            if agent_name not in INTEGRATIONS:
                continue
            if agent_name == "claude":
                hooked = (project_root / ".claude" / "settings.json").is_file()
                if hooked:
                    console.print("  [green]OK[/green]    brief — claude (SessionStart hook)")
                else:
                    console.print(
                        "  [yellow]WARN[/yellow]  brief — claude: hook enabled but "
                        ".claude/settings.json missing"
                    )
            elif agent_name == "goose":
                recipe = project_root / ".goose" / "recipes" / "dk-status.yaml"
                if recipe.is_file():
                    console.print("  [green]OK[/green]    brief — goose (`/dk-status` recipe)")
                else:
                    console.print(
                        "  [yellow]WARN[/yellow]  brief — goose: no .goose/recipes/dk-status.yaml"
                        " (run `dkify upgrade`)"
                    )
            else:
                console.print(
                    f"  [dim]note[/dim]  brief — {agent_name}: no session-hook surface; the "
                    "generated context block tells it to run the status commands itself"
                )

    # Packs check (non-fatal — warnings only): per-pack dir, required env, services.
    installed_packs = config.get("packs") or []
    if installed_packs:
        from dkify.scaffold.env import env_set, read_env_local
        from dkify.packs import available_packs, pack_dir as resolve_pack_dir
        from dkify.services import read_state

        # Resolve env from process + the project's .env.local (shared with `dkify doctor`).
        env_local = read_env_local(project_root)

        def _env_set(var: str) -> bool:
            return env_set(var, env_local)

        registry = available_packs()
        svc_state = read_state()
        provisioned = svc_state.get("provisioned") or {}
        console.print()
        for slug in installed_packs:
            # Resolve through the same function `pack add`/`pack remove` use, rather than
            # spelling one layout here. This was `project_root / f".dk-{slug}"`, which knows
            # only the sibling layout — so every project on the nested `.dk/packs/<slug>/`
            # layout was told all of its packs were missing. A check that reports a false
            # failure on a correct project is a check people learn to scroll past.
            try:
                pack_path = resolve_pack_dir(project_root, slug)
            except RuntimeError as e:
                # Both layouts present. `pack_dir` refuses to guess, and neither should this.
                console.print(f"  [yellow]WARN[/yellow]  pack '{slug}': {e}")
                continue
            if not pack_path.is_dir():
                console.print(
                    f"  [yellow]WARN[/yellow]  pack '{slug}' in config but "
                    f"{pack_path.relative_to(project_root)}/ missing"
                )
                continue
            # Prefer the manifest the pack was INSTALLED with; fall back to the template
            # registry. A project may carry a pack this CLI no longer ships, and reporting
            # "no requirements" for it would read as "nothing to configure".
            manifest = _installed_manifest(pack_path) or registry.get(slug) or {}
            requires = manifest.get("requires") or {}
            missing_env = [v for v in (requires.get("env") or []) if not _env_set(v)]
            for var in missing_env:
                console.print(f"  [yellow]WARN[/yellow]  pack '{slug}': env var unset: {var}")
            if missing_env:
                console.print(
                    "        [dim]set them in .env.local (`cp .env.example .env.local`)[/dim]"
                )
            if "postgres" in (requires.get("services") or []):
                key = f"{project_name}/{slug}"
                if key not in provisioned:
                    console.print(
                        f"  [yellow]WARN[/yellow]  pack '{slug}': database not provisioned"
                    )
                    console.print(
                        f"        [dim]run `dkify services provision {project_name} {slug}`[/dim]"
                    )
            if not missing_env:
                console.print(f"  [green]OK[/green]    pack '{slug}' installed")

    # Gate preflight — DK-OS PR 4 Task 6, the DK-OS-v3 ruling, tightened in fix round 1.
    # `dkify init` now builds `.dk/.venv` by default, but a project can still be missing it:
    # `--no-runtime`, `DKIFY_SKIP_RUNTIME_SETUP`, or a build that failed offline. Every
    # shipped gate that is BOUND to `.dk/.venv` — references it directly, or runs through
    # `gate-changed.sh` (which has no PATH fallback of its own: see
    # `templates/scripts/gate-changed.sh`) — would report `gate_unavailable` on the very
    # first task if its tool cannot be confirmed there. That is a FAIL here, not a WARN,
    # because it blocks every dispatch until fixed.
    #
    # Uses `gates.venv_findings`, NOT `gates.preflight` — round 1 caught two bugs from
    # matching preflight's PROSE instead of using a structured check: (1) preflight allows a
    # PATH fallback once the venv dir exists but a tool inside it doesn't, so an empty
    # `.dk/.venv` printed "OK gates resolve" here; (2) preflight's OWN venv-bound
    # classification missed `gate-changed.sh` commands (the ruff/mypy shape), so those gates
    # fell through to that PATH fallback even with no venv at all. `venv_findings` never
    # falls back to PATH for a venv-bound gate — a same-named tool elsewhere on PATH is not
    # the tool the gate's own command will actually invoke.
    #
    # Counted in checks_total/checks_passed (unlike the CLI-probe/distributor sections
    # above, which are reported but not scored) specifically so "N/N checks passed" can
    # never sit directly above a FAIL — that mismatch was itself part of the bug.
    console.print()
    checks_total += 1
    try:
        from dkify.pipeline.gates import GateConfigError, load_gates, venv_findings as gate_venv_findings

        gates = load_gates(project_root)
        findings = gate_venv_findings(gates, project_root)
        for finding in findings:
            issues.append(f"gate {finding.message}")
            console.print(f"  [red]FAIL[/red]   gate {escape(finding.message)}")
        if not findings:
            checks_passed += 1
            if gates:
                console.print("  [green]OK[/green]    gates resolve")
    except GateConfigError as exc:
        # FAIL, not WARN: every dispatch (implement, swarm, dkd) refuses on this file, so a
        # `check` that warned and then said "all good" was reporting a project nothing can run.
        issues.append(f".dk/gates.yaml invalid: {exc}")
        console.print(f"  [red]FAIL[/red]   .dk/gates.yaml: {escape(str(exc))}")
    except Exception as exc:  # noqa: BLE001 — a broken preflight must FAIL loudly, never crash `check`
        issues.append(f"gate preflight: {exc}")
        console.print(f"  [red]FAIL[/red]   gate preflight: {escape(str(exc))}")

    # Updates report (offline): what's behind the current dkify templates, and how many.
    if updates:
        _print_updates_report(project_root)

    # Summary. D024: any structural issue FAILS the exit code — the existence-only check
    # that stayed green with six divergent commands is exactly what this is meant to kill.
    console.print()
    if issues:
        console.print(f"[yellow]{checks_passed}/{checks_total} checks passed[/yellow]")
        console.print("\n[red]Issues found:[/red]")
        for issue in issues:
            # Issues carry raw text (exception messages, paths); never let Rich parse it.
            console.print(f"  - {escape(issue)}")
        console.print("\n[dim]Run 'dkify upgrade' to refresh generated files; "
                      "'dkify doctor' diagnoses the rest.[/dim]")
        raise typer.Exit(1)
    else:
        console.print(f"[green]{checks_passed}/{checks_total} checks passed — all good![/green]")
