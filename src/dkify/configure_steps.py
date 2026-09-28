"""The configure walk: one set of step functions for `dkify configure` and `init --interactive`.

WHY ONE SET. `init --interactive` used to ask about the mesh, the distributor, Jev and
packs, with prompts written inline in `init_command`; nothing asked about execution, the
reviewer, the gate preset or the distributor's routing. A second copy of those prompts in
`dkify configure` would drift from the first the day somebody edited either. So both
commands run the functions below, in `CONFIGURE_STEPS` order, and differ only in where the
defaults come from and what happens to the answers:

    init       defaults = the flags and the shipped templates; answers become the scaffold
    configure  defaults = the project's current values (the same resolution as
               `config get`); answers that differ are written through `config/batch.py`

A STEP ONLY ASKS. Each takes a `Walk` and updates `walk.values`, keyed by the same keys
`dkify config set` and `dkify configure --non-interactive` take (`jev.mode`,
`gates.preset`, `distributor.policy.max_parallel`), plus `github_ci` and — for init —
`packs`. It writes nothing. The caller compares the answers with the defaults it passed in,
so accepting every default changes nothing.

`gates.preset` is the one step that may confirm: a swap that would remove or rewrite a gate
asks first, and a yes is the interactive `--force` (`walk.force_preset`).
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import typer

from dkify.output import console


class Prompter(Protocol):
    def ask(self, label: str, default: str) -> str: ...
    def confirm(self, label: str, default: bool) -> bool: ...
    def say(self, text: str) -> None: ...


class TyperPrompter:
    """The terminal: `typer.prompt`/`typer.confirm`, and the module console for prose."""

    def ask(self, label: str, default: str) -> str:
        return str(typer.prompt(label, default=default, show_default=True))

    def confirm(self, label: str, default: bool) -> bool:
        return bool(typer.confirm(label, default=default))

    def say(self, text: str) -> None:
        console.print(text, soft_wrap=True)


@dataclass
class Walk:
    #: key -> value. Seeded with the defaults; each step replaces what it asks about.
    values: dict[str, Any]
    prompter: Prompter
    #: "init" (building a scaffold) or "configure" (changing a project).
    mode: str
    #: The `gates:` rows the preset step compares against (template or project).
    gate_rows: list = field(default_factory=list)
    #: Agent ids a reviewer or Plane driver may name.
    known_agents: tuple[str, ...] = ()
    #: Whether a distributor.yaml exists (configure) or will (init with distributor on).
    distributor_file: bool = False
    #: `init --mesh-default-remote`, for the mesh prompt's description.
    mesh_default_remote: str | None = None
    #: Set by the preset step when the user confirmed a destructive swap.
    force_preset: bool = False
    #: Pack choices (init only).
    pack_choices: list = field(default_factory=list)


# ---------- prompt helpers ----------


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return str(value)


def _choose(w: Walk, label: str, choices: tuple[str, ...], current: Any) -> str:
    """Ask until the answer is one of `choices`. The default is the current value."""
    default = _text(current) if _text(current) else choices[0]
    while True:
        answer = w.prompter.ask(label, default).strip()
        if answer in choices:
            return answer
        w.prompter.say(f"[red]{answer!r} is not one of {', '.join(choices)}.[/red]")


def _number(w: Walk, label: str, current: Any, convert: Callable[[str], Any],
            check: Callable[[Any], str | None]) -> Any:
    default = _text(current)
    while True:
        answer = w.prompter.ask(label, default).strip()
        if answer == default:
            return current
        try:
            value = convert(answer)
        except ValueError:
            w.prompter.say(f"[red]{answer!r} is not a number.[/red]")
            continue
        problem = check(value)
        if problem is None:
            return value
        w.prompter.say(f"[red]{problem}[/red]")


def _yes(w: Walk, label: str, current: Any) -> bool:
    return w.prompter.confirm(label, bool(current))


def _heading(w: Walk, title: str, detail: str) -> None:
    w.prompter.say(f"\n[bold]{title}[/bold] [dim]({detail})[/dim]")


# ---------- the steps, in CONFIGURE_STEPS order ----------


def step_agents(w: Walk) -> None:
    """1. Agents and profile (and branch numbering, which the inventory groups with them)."""
    from dkify import commands

    _heading(w, "Agents and profile", "which agents get a command surface, and which commands")
    raw_current = w.values.get("ai")
    current = list(raw_current) if isinstance(raw_current, list) else []
    while True:
        answer = w.prompter.ask("agents (comma-separated)", ",".join(current)).strip()
        agents = [a.strip().lower() for a in answer.split(",") if a.strip()]
        unknown = [a for a in agents if a not in w.known_agents]
        if agents and not unknown:
            break
        w.prompter.say(
            f"[red]Unknown agent: {', '.join(unknown) or '(none given)'}.[/red] "
            f"Available: {', '.join(w.known_agents)}"
        )
    w.values["ai"] = current if agents == current else agents
    w.values["profile"] = _choose(w, "profile (minimal | dev | full)", tuple(commands.PROFILES),
                                  w.values.get("profile"))
    w.values["branch_numbering"] = _choose(
        w, "branch numbering (sequential | timestamp)", ("sequential", "timestamp"),
        w.values.get("branch_numbering"),
    )


def step_execution(w: Walk) -> None:
    """2. Execution mode."""
    from dkify.config.registry import EXECUTION_MODES

    _heading(w, "Execution", "how a phase runs")
    w.prompter.say(
        "  [dim]headless[/dim]     — spawn the agent CLI per phase (default; works everywhere)\n"
        "  [dim]interactive[/dim]  — run the phase in the calling agent's own session"
    )
    w.values["execution.mode"] = _choose(w, "execution mode", EXECUTION_MODES,
                                         w.values.get("execution.mode"))


def step_reviewer(w: Walk) -> None:
    """3. The reviewer pass (gates.yaml `reviewer:`)."""
    _heading(w, "Reviewer", "a second agent reviews each task's diff after the gates pass")
    enabled = _yes(w, "enable the reviewer", w.values.get("gates.reviewer.enabled"))
    w.values["gates.reviewer.enabled"] = enabled
    if not enabled:
        return
    current = w.values.get("gates.reviewer.agent")
    while True:
        answer = w.prompter.ask(
            "reviewer agent (blank: a different agent from the implementer)", _text(current)
        ).strip()
        if not answer or answer in w.known_agents:
            break
        w.prompter.say(f"[red]Unknown agent: {answer}.[/red] Available: {', '.join(w.known_agents)}")
    w.values["gates.reviewer.agent"] = answer or current


def step_gate_preset(w: Walk) -> None:
    """4. Gate preset. Confirms before a swap that removes or rewrites a gate."""
    from dkify.pipeline.gate_presets import PRESET_NAMES, current_preset, removals

    _heading(w, "Gate preset", "the language gates in .dk/gates.yaml; `jev` and your own gates stay")
    current = w.values.get("gates.preset") or current_preset(w.gate_rows)
    choices = PRESET_NAMES if current in PRESET_NAMES else (current, *PRESET_NAMES)
    if current not in PRESET_NAMES:
        w.prompter.say(f"  [dim]{current}: the file holds a mix; keep it to leave gates.yaml alone[/dim]")
    answer = _choose(w, f"gate preset ({' | '.join(choices)})", choices, current)
    if answer != current:
        dropped = removals(w.gate_rows, answer)
        if dropped and not w.prompter.confirm(
            f"switching to {answer} replaces {', '.join(dropped)} (and their comments). Continue?",
            False,
        ):
            answer = current
        elif dropped:
            w.force_preset = True
    w.values["gates.preset"] = answer


def step_distributor(w: Walk) -> None:
    """5. The distributor: on/off, then routing mode, budget and parallelism."""
    from dkify.distributor import VALID_ROUTING_MODES

    _heading(w, "Multi-model distributor",
             "dkd — routes tasks across models, gated with lint+type+test+review")
    w.prompter.say(
        "  [dim]on[/dim]   — vendor .dk/distributor/ runtime + config (recommended)\n"
        "  [dim]off[/dim]  — skip; enable later with `dkify upgrade --distributor on`"
    )
    before = w.values.get("distributor.mode")
    mode = _choose(w, "distributor mode", ("on", "off"), before)
    w.values["distributor.mode"] = mode
    # Routing lives in distributor.yaml. At init it is written when the distributor is on;
    # in a project it must already exist — turning the distributor on is `upgrade`'s job.
    if mode != "on" or not (w.distributor_file or w.mode == "init"):
        return
    w.values["distributor.routing.mode"] = _choose(
        w, f"routing mode ({' | '.join(VALID_ROUTING_MODES)})", VALID_ROUTING_MODES,
        w.values.get("distributor.routing.mode"),
    )
    w.values["distributor.policy.budget_usd_per_run"] = _number(
        w, "budget per run (USD)", w.values.get("distributor.policy.budget_usd_per_run"),
        lambda t: int(t) if t.isdigit() else float(t),
        lambda v: None if v > 0 else "the budget must be greater than 0",
    )
    w.values["distributor.policy.max_parallel"] = _number(
        w, "max parallel tasks", w.values.get("distributor.policy.max_parallel"), int,
        lambda v: None if v >= 1 else "max parallel must be at least 1",
    )


def step_jev(w: Walk) -> None:
    """6. Jev."""
    from dkify.config.registry import JEV_MODES, JEV_ON_ERROR

    _heading(w, "Jev semantic gate",
             "TypeSafe Jev via OpenRouter — the last gate; a negative filter, never an approver")
    w.prompter.say(
        "  [dim]off[/dim]      — no API call; the gate exits 0 at once\n"
        "  [dim]shadow[/dim]   — log verdicts only, never block (default)\n"
        "  [dim]enforce[/dim]  — block a task Jev confidently fails"
    )
    mode = _choose(w, "jev mode", JEV_MODES, w.values.get("jev.mode"))
    w.values["jev.mode"] = mode
    if mode != "off":
        w.values["jev.on_error"] = _choose(
            w, "when Jev cannot be reached (open: pass | block: fail)", JEV_ON_ERROR,
            w.values.get("jev.on_error"),
        )


def step_mesh(w: Walk) -> None:
    """7. The cross-project mesh."""
    from dkify.mesh import DEFAULT_GH_REMOTE
    from dkify.scaffold.init import VALID_MESH_MODES

    _heading(w, "Cross-project mesh",
             "dk-mesh — coordinates status/handoffs/decisions across DK repos")
    # The configured default remote, not one organisation's repository: `mesh.default_remote`
    # is data, and a prompt quoting a literal goes stale the day the shipped default moves.
    effective = w.mesh_default_remote or DEFAULT_GH_REMOTE
    default_remote_line = (
        f"  [dim]on-gh-default[/dim]  — clone of the configured default remote "
        f"(shipped: {DEFAULT_GH_REMOTE})"
        if effective == DEFAULT_GH_REMOTE
        else f"  [dim]on-gh-default[/dim]  — clone of the configured default remote "
        f"({effective}; shipped: {DEFAULT_GH_REMOTE})"
    )
    w.prompter.say(
        "  [dim]off[/dim]            — disable the mesh (default; enable later)\n"
        "  [dim]on-local[/dim]       — ~/.dk-mesh/ on this machine only\n"
        "  [dim]on-sqlite[/dim]     — this checkout's .dk/dkify.sqlite (Tailscale-queryable)\n"
        "  [dim]on-git[/dim]         — clone of a shared git remote (alias: on-gh-*)\n"
        "  [dim]on-http[/dim]        — Carbon hosted mesh\n"
        f"{default_remote_line}\n"
        "  [dim]on-gh-custom[/dim]   — clone of a custom git remote"
    )
    mode = _choose(w, "mesh mode", VALID_MESH_MODES, w.values.get("mesh.mode"))
    w.values["mesh.mode"] = mode
    if mode == "off":
        return
    current_tag = w.values.get("mesh.tag")
    tag = w.prompter.ask("mesh tag (path-prefix scope)", _text(current_tag) or "default").strip()
    # Enter on the offered "default" keeps an unset tag unset (it means the same thing).
    w.values["mesh.tag"] = current_tag if (not current_tag and tag == "default") else tag
    if mode == "on-gh-custom" and not w.values.get("mesh.remote"):
        # Required, as init always asked it: a custom-remote mesh with no remote is a mesh
        # that can never clone. Ask until there is one.
        remote = ""
        while not remote:
            remote = w.prompter.ask("git remote URL", "").strip()
            if not remote:
                w.prompter.say("[red]on-gh-custom needs a git remote URL.[/red]")
        w.values["mesh.remote"] = remote


def step_plane(w: Walk) -> None:
    """8. The Plane orchestrator."""
    _heading(w, "Plane orchestrator", "dk-plane/dk-business/dk-bind; vendors the dkplane client")
    enabled = _yes(w, "enable Plane", w.values.get("plane.enabled"))
    w.values["plane.enabled"] = enabled
    if not enabled:
        return
    agents = tuple(w.values.get("ai") or ()) or w.known_agents
    current = w.values.get("plane.driver.agent")
    w.values["plane.driver.agent"] = _choose(
        w, f"Plane delivery agent ({' | '.join(agents)})", agents,
        current if current in agents else agents[0],
    )


def step_telemetry(w: Walk) -> None:
    """9. Telemetry. Consent is typed, in `dkify telemetry enable`; this only asks."""
    _heading(w, "Telemetry", "run telemetry to the control plane; off until you consent")
    w.values["telemetry.enabled"] = _yes(w, "enable telemetry", w.values.get("telemetry.enabled"))


def step_github_ci(w: Walk) -> None:
    """10. The GitHub CI workflow (`.github/workflows/ci.yml`)."""
    _heading(w, "GitHub CI", ".github/workflows/ci.yml — runs `make test` and a secret scan")
    w.values["github_ci"] = _yes(w, "install the GitHub CI workflow", w.values.get("github_ci"))


def step_packs(w: Walk) -> None:
    """(init) Domain packs — `dkify pack add` retrofits them later."""
    from dkify.scaffold.prompts import PromptAborted, select_many

    if not w.pack_choices or w.values.get("packs"):
        return
    try:
        w.values["packs"] = select_many(w.pack_choices)
    except PromptAborted:
        # Not fatal: everything else is resolved, and packs retrofit cleanly afterwards.
        w.prompter.say("[dim]No packs selected — add them later with [cyan]dkify pack add[/cyan].[/dim]")
        w.values["packs"] = []


#: The walk `dkify configure` runs, in the order the brief lists the groups.
CONFIGURE_STEPS: tuple[Callable[[Walk], None], ...] = (
    step_agents,
    step_execution,
    step_reviewer,
    step_gate_preset,
    step_distributor,
    step_jev,
    step_mesh,
    step_plane,
    step_telemetry,
    step_github_ci,
)

#: `init --interactive`: the same steps, then packs, which only init installs.
INIT_STEPS: tuple[Callable[[Walk], None], ...] = (*CONFIGURE_STEPS, step_packs)


def walk(w: Walk, steps: tuple[Callable[[Walk], None], ...]) -> dict[str, Any]:
    for step in steps:
        step(w)
    return w.values


# ---------- defaults and answers ----------

#: Keys whose files exist only once the scaffold is written: init applies them afterwards,
#: through the same batch `configure` uses.
SCAFFOLD_FILE_KEYS: tuple[str, ...] = (
    "gates.reviewer.enabled",
    "gates.reviewer.agent",
    "gates.preset",
    "distributor.routing.mode",
    "distributor.policy.budget_usd_per_run",
    "distributor.policy.max_parallel",
)


def as_text(key: str, value: Any) -> str:
    """An answer as `config set` text. JSON is YAML, and it quotes `off` so YAML 1.1 cannot
    read it back as a boolean. A preset is a name, never YAML (`none` is not null)."""
    import json

    if key == "gates.preset":
        return str(value)
    return json.dumps(value)


def template_defaults(templates_dir: Path) -> dict[str, Any]:
    """The values a fresh scaffold's gates.yaml and distributor.yaml carry."""
    from dkify.config.resolve import _parse
    from dkify.pipeline.gate_presets import current_preset

    def read(name: str) -> dict:
        path = templates_dir / "scaffold" / name
        return _parse(path) if path.is_file() else {}

    gates, dist = read("gates.yaml"), read("distributor.yaml")
    rows = gates.get("gates") if isinstance(gates.get("gates"), list) else []
    reviewer = gates.get("reviewer") if isinstance(gates.get("reviewer"), dict) else {}
    routing = dist.get("routing") if isinstance(dist.get("routing"), dict) else {}
    policy = dist.get("policy") if isinstance(dist.get("policy"), dict) else {}
    return {
        "_gate_rows": rows,
        "gates.reviewer.enabled": bool(reviewer.get("enabled", False)),
        "gates.reviewer.agent": reviewer.get("agent"),
        "gates.preset": current_preset(rows),
        "distributor.routing.mode": routing.get("mode", "static"),
        "distributor.policy.budget_usd_per_run": policy.get("budget_usd_per_run"),
        "distributor.policy.max_parallel": policy.get("max_parallel"),
    }


# ---------- the GitHub CI workflow, installed the one way init installs it ----------

CI_REL = ".github/workflows/ci.yml"


def github_ci_installed(project_root: Path) -> bool:
    return (project_root / CI_REL).is_file()


def existing_workflows(project_root: Path) -> list[str]:
    """Every GitHub Actions workflow already in the repo (`*.yml` / `*.yaml`), by name,
    except dkify's own `ci.yml`.

    The question init asks before adding `ci.yml` (#433) is "does this repo have CI?", not
    "does it have a file at dkify's path?". A repo whose CI is `cicd.yml` has CI, and a
    second, generic workflow beside it duplicates its checks under conventions it never
    chose. Any workflow counts: telling a CI workflow from a release or labeller one
    would be a guess, and the cost of a wrong guess is the duplicate this exists to stop.
    """
    wf = Path(project_root) / ".github" / "workflows"
    if not wf.is_dir():
        return []
    return sorted(p.name for p in wf.iterdir()
                  if p.is_file() and p.suffix in (".yml", ".yaml") and not _dkify_ci(p))


def _dkify_ci(path: Path) -> bool:
    """dkify's own `ci.yml` (every shipped version runs `.dk/` scripts) is not the repo's CI.

    Left out of `existing_workflows` so `init --force` never reports "already has ci.yml"
    about the file dkify itself wrote; `install_github_ci` never overwrites it either way.
    """
    if path.name != Path(CI_REL).name:
        return False
    try:
        return ".dk/" in path.read_text()
    except (OSError, UnicodeDecodeError):
        return False


def ci_default(project_root: Path) -> bool:
    """What init does about `ci.yml` unasked: install it only into a repo with no workflow."""
    return not existing_workflows(project_root)


def ci_skipped_line(workflows: list[str]) -> str:
    """The one line init prints when it leaves the repo's own CI alone."""
    return (f"GitHub CI: not adding {CI_REL} — this repo already has "
            f"{', '.join(workflows)}. Pass --github-ci to install dkify's workflow beside it.")


def install_github_ci(project_root: Path, templates_dir: Path, *, restore_missing: bool = False) -> str | None:
    """Write the shipped workflow, rendered for this project. Never overwrites an existing
    one — someone else's CI is not ours to replace. Returns the path written, or None.

    Rendered, not copied (#269, #417): it gains a job running the detected stack's own
    checks, and reaches dkify's make targets without the repo's Makefile when that Makefile
    is not dkify's. See `dkify.scaffold.stack.render_ci`."""
    from dkify.scaffold.stack import render_ci

    src = templates_dir / "scaffold" / "github-ci.yml"
    dst = project_root / CI_REL
    if not src.exists() or dst.exists():
        return None
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.refresh import Artifact, IncompleteSetupError, Status, apply
    art = Artifact(CI_REL, "seeded", lambda: render_ci(src.read_text(), project_root).encode(),
                   "templates/scaffold/github-ci.yml")
    m = mf.load(project_root)
    mf.require_writable(m)
    # A configure answer of yes supersedes an earlier deletion. Automatic init
    # and upgrade retain the ordinary seeded-file tombstone policy.
    if restore_missing:
        m.entries.pop(CI_REL, None)
        if CI_REL in m.tombstones:
            m.tombstones.remove(CI_REL)
    report = apply([art], m, project_root, dkify_version=__version__)
    if report.of(Status.BLOCKED):
        raise IncompleteSetupError((o.artifact.rel for o in report.of(Status.BLOCKED)),
                                   retry="the setup command")
    mf.save(project_root, m, dkify_version=__version__)
    return CI_REL if report.wrote_anything else None
