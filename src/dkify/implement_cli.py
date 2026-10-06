"""`dkify implement` and `dkify swarm` — the gated task engines."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.markup import escape
from rich.table import Table

from dkify.config import execution_mode
from dkify.ledger import Ledger
from dkify.pipeline import gitops
from dkify.pipeline.gates import GATES_REL, load_gates
from dkify.pipeline.gates import timed_out as gates_timed_out
from dkify.pipeline.implement import (
    AWAITING_MERGE,
    has_task_list,
    DEPENDENCY_UNMET,
    HELD_OUTCOMES,
    LANDED_OUTCOMES,
    implement_feature,
    latest_task_outcomes,
    pending_tasks,
    task_view,
)
from dkify.pipeline.swarm import DEFAULT_MAX_WORKERS, plan_waves, run_swarm
from dkify.model_flags import (
    ESCALATE_TO_HELP,
    FORCE_HELP,
    MODEL_HELP,
    NO_ESCALATE_HELP,
    ModelFlags,
    resolve_flags,
)

implement_app = typer.Typer(help="Execute tasks with verification gates.", no_args_is_help=True)
swarm_app = typer.Typer(help="Execute tasks in parallel worktrees.", no_args_is_help=True)
from dkify.output import console
from dkify import output

_MARK = {"done": "[green]✓[/green]", "merged": "[green]✓[/green]",
         "gate_failed": "[yellow]⊘[/yellow]", "gate_unavailable": "[yellow]![/yellow]",
         "reviewer_unavailable": "[yellow]![/yellow]",
         "reviewer_rejected": "[red]⊘[/red]",
         "conflict": "[yellow]≠[/yellow]",
         "failed": "[red]✗[/red]", "skipped": "[dim]·[/dim]",
         "rejected": "[red]∅[/red]", "deferred": "[cyan]⏸[/cyan]",
         "dependency_unmet": "[dim]↷[/dim]"}


#: A gate that ran out its `timeout_s` (#364): it ran and did not finish, which is
#: neither a red check (⊘) nor a gate that could not run (!).
_TIMEOUT_MARK = "[yellow]⏱[/yellow]"


def _model_flags(force_model, model, escalate_to, no_escalate) -> ModelFlags:
    """#414's model flags, validated, with their warnings printed (see `model_flags`)."""
    return resolve_flags(
        force_model=force_model, model=model, escalate_to=escalate_to,
        no_escalate=no_escalate,
        warn=lambda text: console.print(f"[yellow]warning:[/yellow] {escape(text)}",
                                        highlight=False, soft_wrap=True))


def _mark(outcome) -> str:
    if outcome.status == "gate_failed" and any(gates_timed_out(g) for g in getattr(outcome, "gates", None) or []):
        return _TIMEOUT_MARK
    return _MARK.get(outcome.status, "?")


def _root() -> Path:
    root = Path.cwd()
    if not (root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    return root


def _feature(root: Path, override: str | None) -> str:
    """The feature to work on.

    Resolved from the branch, then from a single unambiguous spec dir. NOT from
    `ls -td … | head -1`, which is what `check-prerequisites.sh` falls back to and which
    silently targets whichever directory was touched most recently.
    """
    if override:
        return override
    from dkify.pipeline import gitops

    branch = gitops.current_branch(root) or ""
    name = branch.removeprefix("feature/")
    if name and (root / ".dk" / "specs" / name).is_dir():
        return name
    dirs = sorted(p.name for p in (root / ".dk" / "specs").glob("*/") if (p / "tasks.md").exists())
    if len(dirs) == 1:
        return dirs[0]
    console.print(
        "[red]Cannot tell which feature to work on.[/red]\n"
        f"  branch is {branch or '(none)'}; candidates: {', '.join(dirs) or 'none'}\n"
        "  pass --feature <dir>"
    )
    raise typer.Exit(1)


def _interactive_agent(root: Path, override: str | None) -> str:
    """Which agent an interactive run is recorded against (#233).

    Interactive mode spawns nothing, so `--agent` is a LABEL — but the ledger, `advise` and
    the leaderboard all read it. It used to default to `claude`, which recorded every codex,
    cursor and gemini session as Claude. Resolved the way `_feature` is, and for the same
    reason: an explicit value, then the one unambiguous answer, then a refusal — never a
    silent guess. Each agent's rendered `/dk-implement` passes its own `--agent`, so the
    refusal is reached only by a human typing the command, or by a surface rendered before
    this change.
    """
    from dkify.agents import INTEGRATIONS
    from dkify.config import read_config

    if override:
        if override not in INTEGRATIONS:
            console.print(f"[red]Unknown agent {override!r}.[/red] "
                          f"Known: {', '.join(sorted(INTEGRATIONS))}")
            raise typer.Exit(1)
        return override
    configured = [a for a in (read_config(root).get("ai") or []) if a in INTEGRATIONS]
    if len(configured) == 1:
        return configured[0]
    console.print(
        "[red]Cannot tell which agent is running this task.[/red]\n"
        f"  this project configures: {', '.join(configured) or 'none'}\n"
        "  pass --agent <key>. If this came from /dk-implement, run `dkify upgrade` — the\n"
        "  rendered command passes its own agent."
    )
    raise typer.Exit(1)


def _warn_if_ungated(root: Path) -> None:
    if not load_gates(root):
        console.print(
            f"[yellow]No gates configured[/yellow] ({GATES_REL} is absent or empty).\n"
            "  Tasks will be committed without verification. Add gates for this project's\n"
            "  toolchain — a gate that cannot fail is not a gate.\n"
        )


def _refuse_held_tasks(root: Path, feature: str, task_ids: list[str] | None) -> None:
    """M1: an explicit `--task` on a held row (or one behind it) refuses, and says why.

    It used to be silently dropped — `pending_tasks` filters held rows — so the run
    reported nothing pending with no hint that `/dk-stage` had parked the task.
    """
    if not task_ids:
        return
    from dkify.graph.fingerprint import parse_rows, refusal_for
    path = root / ".dk" / "specs" / feature / "tasks.md"
    if not path.is_file():
        return
    rows = parse_rows(path.read_text())
    reasons = [r for r in (refusal_for(rows, t) for t in task_ids) if r]
    if reasons:
        for reason in reasons:
            console.print(f"[red]error:[/red] {escape(reason)}")
        raise typer.Exit(2)


def _check_named_tasks(root: Path, feature: str, task_ids: list[str] | None,
                       rerun: bool) -> None:
    """#256/#268: a task named with `--task` is never skipped silently.

    Deferred or blocked (the agent's decision, per the ledger's latest record): refuse
    and name `--rerun`. Done: it is still skipped, since re-running landed work is out of
    scope, but with a warning a person will see.
    """
    if rerun and not task_ids:
        console.print("[red]error:[/red] --rerun re-attempts the tasks you name; "
                      "pass them with --task <id>. A plain run never re-opens a deferral.")
        raise typer.Exit(2)
    if not task_ids:
        return
    latest = latest_task_outcomes(root, feature)
    unmerged = [t for t in task_ids if latest.get(t) == AWAITING_MERGE]
    if unmerged:
        for tid in unmerged:
            console.print(f"[red]error:[/red] {tid} is done in a swarm lane that has not "
                          "merged; re-running it would redo that work. Merge it, or adopt or "
                          "discard it with `dkify implement recover <swarm run>`.")
        raise typer.Exit(2)
    held = [(t, latest[t]) for t in task_ids if latest.get(t) in HELD_OUTCOMES]
    if held and not rerun:
        for tid, outcome in held:
            console.print(
                f"[red]error:[/red] {tid} is {outcome} (the ledger's latest record), and a "
                f"plain run skips it. To re-attempt it: "
                f"dkify implement run --task {tid} --rerun")
        raise typer.Exit(2)
    for tid in task_ids:
        outcome = latest.get(tid)
        if outcome in LANDED_OUTCOMES and outcome not in HELD_OUTCOMES:
            console.print(
                f"[yellow]warning:[/yellow] {tid} already landed (ledger: {outcome}); "
                f"skipping it. Re-running landed work is not supported.")


def _refuse_unmet_dependencies(root: Path, feature: str, task_ids: list[str] | None,
                               rerun: bool) -> None:
    """#335: `--task T` whose declared `[needs:]` dependency has not landed refuses before
    anything is dispatched, names the dependency and why, and prints what to run instead.

    It used to launch T unchecked (the #252 guard ran only under --keep-going), so the
    agent worked on a HEAD without the code it depends on. A dependency named in the same
    command counts: the batch runs it first, and the engine re-checks as it goes. A
    deferred or blocked dependency has not landed, whatever `--rerun` does for itself.
    """
    if not task_ids:
        return
    from dkify.pipeline.implement import dependency_remedy, named_task_unmet
    latest = latest_task_outcomes(root, feature)
    named = set(task_ids)
    # A named dependency the batch will skip (landed-held without --rerun) cannot satisfy
    # anything; `_check_named_tasks` has already refused that case.
    satisfied = {t for t in named if not (latest.get(t) in HELD_OUTCOMES and not rerun)}
    refused = False
    for tid in task_ids:
        if latest.get(tid) in LANDED_OUTCOMES and not (rerun and latest.get(tid) in HELD_OUTCOMES):
            continue  # skipped anyway, with its own warning
        unmet = named_task_unmet(root, feature, tid, satisfied=satisfied - {tid})
        if not unmet:
            continue
        refused = True
        first, *rest = dependency_remedy(tid, unmet)
        console.print(f"[red]error:[/red] {escape(first)}")
        for line in rest:
            console.print(f"  {line}", soft_wrap=True, markup=False, highlight=False)
    if refused:
        raise typer.Exit(2)


def _print_not_runnable(view) -> None:
    """The open rows a plain run will not dispatch, and why: the agent's deferrals and
    blocks (with the `--rerun` hint) and the rows waiting on them."""
    held = {tid: o for tid, o in view.landed.items() if o in HELD_OUTCOMES}
    if held:
        console.print("  Skipped by a plain run (the agent's call, per the ledger): "
                      + ", ".join(f"{tid} {outcome}" for tid, outcome in held.items()))
        console.print("  Re-attempt one: [bold]dkify implement run --task <id> --rerun[/bold]")
    awaiting = [tid for tid, o in view.landed.items() if o == AWAITING_MERGE]
    if awaiting:
        console.print("  Done in a swarm lane, not merged yet (not re-run): "
                      + ", ".join(awaiting)
                      + " — merge it, or `dkify implement recover <swarm run>`")
    if view.waiting:
        console.print("  Waiting on work that has not landed: " + "; ".join(
            f"{tid} needs " + ", ".join(f"{d} ({why})" for d, why in deps)
            for tid, deps in view.waiting.items()))
    if held or view.waiting or awaiting:
        console.print()


def _print_untouched_declared(rows) -> None:
    """#435: a row that landed with some declared outputs unchanged, one warning line each."""
    from dkify.pipeline.retry_policy import declared_outputs

    for task_id, paths in rows:
        if paths:
            console.print(f"  [yellow]warning:[/yellow] "
                          f"{escape(declared_outputs().warning(task_id, paths))}",
                          soft_wrap=True, highlight=False)


def _print_dependency_skips(outcomes, *, flags: list[str]) -> None:
    """#252: the tasks `--keep-going` did not launch, why, the order to retry in, and the
    command that resumes. A resume dispatches a skipped task once its dependencies land.

    `flags` starts with the agent and feature and carries the original run's options. Each
    command is printed on its own line with `soft_wrap`, so it survives copy-paste at any
    width. A plain resume never re-attempts a deferred or blocked dependency (G5), so that
    one is named with `--task <id> --rerun` first.
    """
    skips = [o for o in outcomes if o.status == DEPENDENCY_UNMET]
    if not skips:
        return
    console.print(f"\n[yellow]{len(skips)} task(s) not launched[/yellow]: a declared "
                  "dependency did not land.")
    for o in skips:
        console.print(f"  {o.task_id}  {escape(o.detail)}")
    skipped = {o.task_id for o in skips}
    first: dict[str, str] = {}
    for o in skips:
        for dep, why in o.waiting_on:
            if dep not in skipped:
                first.setdefault(dep, why)
    if first:
        console.print(f"  Retry order: {', '.join(first)}, then "
                      f"{', '.join(o.task_id for o in skips)}.")
    held = [dep for dep, why in first.items() if why in HELD_OUTCOMES]
    base = ["dkify implement run", *flags[:2]]
    options = flags[2:]
    if held:
        console.print(f"  {', '.join(held)} {'is' if len(held) == 1 else 'are'} "
                      f"{'/'.join(sorted({first[d] for d in held}))}; a plain run never "
                      "re-attempts that. First:")
        console.print(" ".join([*base, *(f"--task {d}" for d in held), "--rerun",
                                *(o for o in options if not o.startswith("--task"))]),
                      soft_wrap=True, markup=False, highlight=False)
        console.print("  Then resume with:")
    else:
        lands = f"{next(iter(first))} lands" if len(first) == 1 else "they land"
        console.print(f"  Once {lands}, resume with:")
    console.print(" ".join([*base, *options, "--keep-going"]),
                  soft_wrap=True, markup=False, highlight=False)


@implement_app.command("run")
def cmd_implement(
    feature: str = typer.Option(None, "--feature", "-f"),
    task: list[str] = typer.Option(None, "--task", "-t", help="Only these task ids. Repeatable."),
    agent: str = typer.Option(..., "--agent", help="Agent adapter to launch (required)."),
    force_model: str = typer.Option(None, "--force-model", help=FORCE_HELP),
    escalate_to: str = typer.Option(None, "--escalate-to", help=ESCALATE_TO_HELP),
    no_escalate: bool = typer.Option(False, "--no-escalate", help=NO_ESCALATE_HELP),
    model: str = typer.Option(None, "--model", "-m", help=MODEL_HELP, hidden=True),
    budget: float = typer.Option(None, "--budget"),
    reviewer: str = typer.Option(None, "--reviewer", help="Opt in using a configured headless agent."),
    allow_self_review: bool = typer.Option(False, "--allow-self-review"),
    no_review: bool = typer.Option(False, "--no-review", help="Disable the optional reviewer for this run."),
    keep_going: bool = typer.Option(False, "--keep-going", help="Do not stop at the first failure."),
    stage: bool = typer.Option(False, "--stage", help="Only the current stage's tasks, per stage-status.md."),
    rerun: bool = typer.Option(False, "--rerun",
        help="Re-attempt the --task ids even though the ledger says deferred or blocked. "
             "Recorded as your request."),
    force_headless: bool = typer.Option(False, "--headless",
        help="Spawn an agent per task even when execution.mode is interactive."),
) -> None:
    """Run each pending task through: pre-sha → agent → gates → commit, or roll back.

    Work that fails its gates is REMOVED, not left in the tree with a tick beside it in
    tasks.md — which is what happened before, because the old command's verification was
    "run available validation, if configured" with no consequence attached.
    """
    root = _root()
    name = _feature(root, feature)
    flags = _model_flags(force_model, model, escalate_to, no_escalate)
    _refuse_held_tasks(root, name, task)
    _check_named_tasks(root, name, task, rerun)
    _refuse_unmet_dependencies(root, name, task, rerun)

    # `run` is the HEADLESS transport: it spawns the configured agent CLI per task. In a
    # project set to interactive that is almost never what was wanted — measured on a real
    # feature, headless was 419s/task against 76s interactive — and the old behaviour was to
    # do it silently, so the cost showed up as "dkify is slow" rather than as a wrong verb.
    # Refuse, name the alternative, and leave an explicit override for the case where headless
    # really is the point (an unattended batch, a non-Claude agent).
    if execution_mode(root) == "interactive" and not force_headless:
        console.print("[yellow]execution.mode is `interactive`.[/yellow] "
                      "`implement run` spawns an agent per task, which is the slow path here.")
        console.print("  Interactive loop:  [bold]dkify implement next[/bold] -> do the work -> "
                      "[bold]dkify implement verify[/bold]")
        console.print("  Parallel, unattended: [bold]dkify swarm run --stage[/bold]")
        console.print("  Force this anyway:  [bold]--headless[/bold]")
        raise typer.Exit(2)
    _warn_if_ungated(root)

    remaining = pending_tasks(root, name)
    if not remaining:
        if has_task_list(root, name):
            console.print(f"[dim]No pending tasks in {name}.[/dim]")
        else:
            console.print(f"[yellow]{name} has no tasks.md[/yellow] — nothing was "
                          f"broken down yet. Run [bold]/dk-tasks[/bold].")
        return

    skipped: list[str] = []
    waiting: dict[str, list[tuple[str, str]]] = {}
    try:
        from dkify.runtime.local_context import read_context
        selected_agent = agent
        context = read_context(root, selected_agent)
        _rid, outcomes = implement_feature(
            root, agent=selected_agent, feature=name, only=list(task) if task else None,
            run_context=context,
            reviewer=reviewer, allow_self_review=allow_self_review, no_review=no_review,
            model=flags.force_model, escalate_to=flags.escalate_to,
            no_escalate=flags.no_escalate,
            budget_usd=budget, stop_on_failure=not keep_going, stage_scoped=stage,
            on_task=lambda t, s: console.print(f"  [dim]{s:12}[/dim] {t}")
            if s in ("start", DEPENDENCY_UNMET) else None,
            skipped=skipped, waiting=waiting,
            **({"rerun": list(task)} if rerun else {}),
        )
    except KeyboardInterrupt:
        # G5: the batch was stopped between tasks. The parent record is `interrupted`
        # (finalized in implement_feature); say plainly that the same command resumes it
        # and landed tasks are skipped — a resume reads like a resume, not a retry.
        console.print("\n[yellow]Batch interrupted.[/yellow]")
        console.print(
            "  Run the same command to resume; completed tasks are skipped "
            "(the ledger is the record, tick or no tick)."
        )
        raise typer.Exit(130)
    except RuntimeError as exc:
        # #57.5 pre-flight: raised before any dispatch when commit identity is missing,
        # so nothing was spent and nothing was rolled back — print the remedy.
        console.print(f"\n[red]{exc}[/red]")
        raise typer.Exit(1)

    # Not attempted, not recorded, not a failure (#427 review): each waits on a dependency
    # a plain run will not land. One line each, so the reason is never silent.
    for tid, deps in waiting.items():
        console.print(f"  waiting: {tid} needs "
                      + ", ".join(f"{d} ({why})" for d, why in deps), markup=False)
    if skipped:
        latest = latest_task_outcomes(root, name)
        console.print(f"  {len(skipped)} task(s) skipped, per the ledger: "
                      + ", ".join(f"{t} ({latest.get(t, 'landed')})" for t in skipped))
        if any(latest.get(t) in HELD_OUTCOMES for t in skipped):
            console.print("  Re-attempt a deferred or blocked one with "
                          "[bold]--task <id> --rerun[/bold].")
    console.print()
    table = Table(show_header=True, header_style="dim")
    table.add_column("", width=2)
    table.add_column("task")
    table.add_column("commit", style="dim")
    table.add_column("note", style="dim")
    for o in outcomes:
        table.add_row(_mark(o), o.task_id, (o.commit_sha or "")[:8], o.detail)
    console.print(table)
    _print_untouched_declared((o.task_id, o.untouched_declared) for o in outcomes
                              if o.status == "done")

    _print_dependency_skips(outcomes, flags=[
        f"--agent {agent}", f"--feature {name}",
        *(f"--task {t}" for t in task or ()),
        *(["--stage"] if stage else []),
        *flags.argv(),
        *([f"--budget {budget}"] if budget is not None else []),
        *([f"--reviewer {reviewer}"] if reviewer else []),
        *(["--allow-self-review"] if allow_self_review else []),
        *(["--no-review"] if no_review else []),
        *(["--headless"] if force_headless else []),
    ])
    failed = [o for o in outcomes if o.status != "done"]
    if failed:
        n_unavail = sum(1 for o in outcomes if o.status == "gate_unavailable")
        if n_unavail:
            console.print(
                f"\n[yellow]{len(failed)} task(s) did not land — {n_unavail} stopped "
                f"because a gate could not run.[/yellow]  Unjudged work is preserved; "
                f"fix the gate's tool and re-run.\n"
            )
        else:
            console.print(f"\n[yellow]{len(failed)} task(s) did not land.[/yellow]  "
                          f"See each outcome above; unavailable checks and deferred work are preserved.\n")
        raise typer.Exit(1)
    console.print(f"\n  {len(outcomes)} task(s) committed.\n")


@implement_app.command("status")
def cmd_implement_status(feature: str = typer.Option(None, "--feature", "-f")) -> None:
    """Pending tasks, and what the ledger says about recent attempts."""
    root = _root()
    name = _feature(root, feature)
    # The same split `implement run` applies (#256), so the two cannot disagree.
    if not has_task_list(root, name):
        console.print(f"\n  [bold]{name}[/bold] — [yellow]no tasks.md[/yellow] "
                      f"(run [bold]/dk-tasks[/bold])\n")
        console.print("  There is no task list for this feature — which is not the same "
                      "as an empty one.\n")
        return
    view = task_view(root, name)
    console.print(f"\n  [bold]{name}[/bold] — {len(view.runnable)} pending task(s)\n")
    _print_not_runnable(view)
    done = [tid for tid, outcome in view.landed.items()
            if outcome not in HELD_OUTCOMES and outcome != AWAITING_MERGE]
    if done:
        console.print(f"  Landed per the ledger, not yet ticked: {', '.join(done)}\n")

    ledger = Ledger(root)
    recent = [r for r in ledger.index() if r.get("kind") in ("task", "worker")][-10:]
    if recent:
        table = Table(show_header=True, header_style="dim")
        table.add_column("run", style="dim")
        table.add_column("task")
        table.add_column("outcome")
        # #414: which lane each attempt ran on, and why (override / escalation / marker /
        # routing / default).
        table.add_column("lane")
        table.add_column("source", style="dim")
        warned = []
        for row in recent:
            record = ledger.load(row.get("run_id", "")) or {}
            table.add_row(row.get("run_id", "")[:32], row.get("task_id") or "",
                          row.get("outcome", ""), record.get("model_alias") or "",
                          record.get("model_source") or "")
            if row.get("outcome") == "done":
                warned.append((row.get("task_id") or "",
                               (record.get("result") or {}).get("untouched_declared")))
        console.print(table)
        _print_untouched_declared(warned)
    console.print()


def _remove_retained(root: Path, task_id: str, worktree: Path | None, branch: str | None,
                     ref: str | None = None) -> tuple[bool, list[str]]:
    """Remove a task's retained worktree, branch and saved-attempt ref, or exit 1 saying
    what is left.

    Retryable (#256): a worktree, branch or ref that is already gone counts as removed,
    which is where every discard made before the ledger learned about discards now stands.
    `git worktree remove` reports nothing we check, so the path is checked afterwards; a
    locked worktree survives it, and its branch cannot be deleted while checked out there.
    The ref goes last, so a discard that stops early still leaves the saved attempt (#259).
    An in-place task has no worktree or branch, only the ref.

    Returns `(removed_anything, already_gone)`; the caller decides what to say.
    """
    already = []
    removed = False
    left: list[str] = []
    if worktree is not None:
        if worktree.exists():
            gitops.worktree_remove(root, worktree, force=True)
            removed = True
        else:
            already.append(f"worktree {worktree}")
        gitops.worktree_prune(root)
        if worktree.exists():
            left.append(f"worktree {worktree} — if it is locked: git worktree unlock {worktree}")
    if branch and not left:
        if gitops.branch_exists(root, branch):
            try:
                gitops.branch_delete(root, branch)
                removed = True
            except gitops.GitError as exc:
                left.append(f"branch {branch} — {exc}")
        else:
            already.append(f"branch {branch}")
    if ref and not left:
        if gitops.ref_exists(root, ref):
            try:
                gitops.ref_delete(root, ref)
                removed = True
            except gitops.GitError as exc:
                left.append(f"saved attempt {ref} — {exc}")
        else:
            already.append(f"saved attempt {ref}")
    if left:
        console.print(f"[red]Could not discard {task_id}; still present:[/red]")
        for item in left:
            console.print(f"  {escape(item)}")
        console.print("  Nothing was recorded. Clear it, then re-run the same command.")
        raise typer.Exit(1)
    return removed, already


def _record_adoption(root: Path, record: dict, parent: dict, commit: str, run_id: str) -> None:
    """An adopted commit LANDS the task (#427 review): append a `done` record naming the
    adopted commit, and tick its row, so the ledger's latest record — what `status`,
    dependency checks and resume read — agrees with the branch. Without it an adopted
    dependency stayed "not landed" and everything that `[needs:]` it stayed refused."""
    from dkify import attribution
    from dkify.ledger import Run, make_run_id, utc_now
    from dkify.pipeline.implement import mark_done, operator

    feature = record.get("feature") or parent.get("feature")
    task_id = str(record["task_id"])
    if not feature:
        return
    now = utc_now()
    landed = gitops.head_sha(root)
    Ledger(root).save(Run(
        run_id=make_run_id("dk-implement"), command="dk-implement", kind="task",
        parent_run_id=run_id, feature=feature, task_id=task_id, started_at=now,
        ended_at=now, outcome="done", commit_sha=landed,
        result={"adopted": {"actor": operator(), "at": now.isoformat(), "commit": commit,
                            "from_run": record.get("run_id"),
                            "previous_outcome": record.get("outcome")}},
    ), export=False)
    tasks_md = f".dk/specs/{feature}/tasks.md"
    if mark_done(root, feature, task_id, source="manual", actor=operator()):
        try:
            gitops.commit(root, f"{task_id}: tick adopted\n\n{attribution.trailer(root)}\n",
                          author=attribution.identity(root), paths=[tasks_md])
        except gitops.GitError as exc:
            console.print(f"  [yellow]ticked {task_id} but could not commit tasks.md:[/yellow] "
                          f"{escape(str(exc))}")
    console.print(f"  {task_id} recorded as landed (done, {landed[:8] if landed else '?'})")


def _saved_attempt(root: Path, record: dict | None) -> dict:
    """A record's `result.recovery`: where its work was retained, and the attempt the
    engine saved before a rollback (#259). Empty when there is none.

    An older vendored dkd replaced `result.recovery` with its branch and worktree, which
    orphaned the saved ref. The ref's name is fixed by run id and task, so it is looked
    up when the record does not name it.
    """
    result = (record or {}).get("result") or {}
    recovery = dict((result.get("recovery") or {}) if isinstance(result, dict) else {})
    if record and not recovery.get("ref") and record.get("run_id") and record.get("task_id"):
        ref = f"refs/dkify/attempts/{record['run_id']}/{record['task_id']}"
        found = gitops.refs_under(root, f"refs/dkify/attempts/{record['run_id']}/")
        if ref in found:
            recovery.update(ref=ref, commit=recovery.get("commit") or found[ref])
    return recovery


def _already_merged(root: Path, record: dict) -> bool:
    """A lane or task that already LANDED; its branch may still exist, but there is
    nothing left to recover (#427 review). `done` with a commit in HEAD's history, or —
    swarm's no-commit landing (#310: an approved done with nothing to commit) — `done`
    with no commit whose row is ticked on the target or whose latest task record is done.
    """
    if record.get("outcome") != "done":
        return False
    sha = record.get("commit_sha")
    if sha:
        return gitops.is_ancestor(root, sha)
    feature, task_id = record.get("feature"), record.get("task_id")
    if not (feature and task_id):
        return False
    from dkify.graph.fingerprint import parse_rows
    tasks_md = root / ".dk" / "specs" / str(feature) / "tasks.md"
    try:
        ticked = any(r.task_id == task_id and r.done for r in parse_rows(tasks_md.read_text()))
    except OSError:
        ticked = False
    return ticked or latest_task_outcomes(root, str(feature)).get(str(task_id)) == "done"


def _still_retained(root: Path, record: dict, recovery: dict) -> bool:
    """True while the record's work still exists: its worktree, its retained branch, or its
    saved-attempt ref. Discarded work is neither listed nor adopted, even while git still
    has its commit — a discard removes all three. A worktree can go on its own (`git
    worktree remove`, a cleared `.dk/runs/`) while the branch holding the commit stays."""
    if _already_merged(root, record):
        return False
    worktree = record.get("worktree")
    if worktree and Path(worktree).exists():
        return True
    if recovery.get("branch") and gitops.branch_exists(root, recovery["branch"]):
        return True
    return bool(recovery.get("ref")) and gitops.ref_exists(root, recovery["ref"])


@implement_app.command("recover")
def cmd_implement_recover(
    run_id: str = typer.Argument(..., help="An implement or swarm run, or one task's run."),
    adopt_commit: list[str] = typer.Option(
        None, "--adopt-commit", help="Task id from the table (its commit), or a commit sha."),
    adopt_file: list[str] = typer.Option(None, "--adopt-file", help="TASK_ID:path"),
    discard: list[str] = typer.Option(None, "--discard", help="Task id to explicitly discard."),
    reason: str = typer.Option(
        None, "--reason", help="Why the work is discarded. Recorded in the ledger with your user name."),
) -> None:
    """Inspect retained task worktrees; selectively adopt or explicitly discard work."""
    import shutil
    from dkify.pipeline.implement import (
        DISCARDED, latest_task_run_id, operator, record_discard,
    )
    root = _root()
    ledger = Ledger(root)
    parent = ledger.load(run_id)
    # #362: a swarm run is accepted too. Its lanes are `worker` records whose parent is the
    # swarm run, each naming its retained worktree, branch and saved attempt, so the
    # swarm id resolves to them exactly as an implement batch id resolves to its tasks.
    if parent is None or parent.get("command") not in (
            "dk-implement", "dk.implement", "dk-swarm", "dk.swarm"):
        console.print(f"[red]No implement or swarm run {run_id}.[/red]")
        raise typer.Exit(1)
    # DKOSPLAT-102: a batch killed outright (SIGKILL, power) never ran its own interrupt
    # path. What it had registered and not recorded becomes its children here.
    from dkify.pipeline.implement import record_unrecorded
    record_unrecorded(root, run_id, only_dead=True,
                      reason="the run ended before the attempt was recorded")
    records = [ledger.load(row["run_id"]) or row for row in ledger.children(run_id)]
    if parent.get("kind") in ("task", "worker"):
        # A single task run (a `dkd run --parallel` worktree task, a swarm worker) is its
        # own recovery unit: its record carries the retained worktree and branch, or the
        # attempt the engine saved before a rollback (#259).
        records.insert(0, parent)
    # A `discarded` record is a child of this run too, and it retains nothing: listed
    # here it would shadow the attempt it discarded, and a retried discard would fail.
    # The lookup keeps discarded attempts so a retried `--discard` stays safe; listing
    # and `--adopt-commit` offer only work that still exists (`_still_retained`).
    by_task = {str(record.get("task_id")): record for record in records
               if record.get("task_id") and record.get("outcome") != DISCARDED}
    discarded = {str(record.get("task_id")) for record in records
                 if record.get("outcome") == DISCARDED}
    mutated = False
    for value in adopt_commit or []:
        # The table lists task ids, so a user passes one: resolve it to that task's
        # commit. Anything else must name a real commit — never a raw git traceback.
        record = by_task.get(value)
        if record and _already_merged(root, record):
            console.print(f"[red]{value} from this run already landed "
                          f"({str(record.get('commit_sha'))[:8]} is in HEAD); there is nothing "
                          "to adopt.[/red]")
            raise typer.Exit(1)
        if record and not _still_retained(root, record, _saved_attempt(root, record)):
            why = ("was discarded" if value in discarded
                   else "was never launched (a declared dependency had not landed)"
                   if record.get("outcome") == DEPENDENCY_UNMET
                   else "is gone (no retained worktree and no saved attempt)")
            console.print(f"[red]{value}'s retained work from this run {why}; "
                          "there is nothing to adopt.[/red]")
            raise typer.Exit(1)
        # A task that did not land has no commit of its own; the attempt the engine saved
        # before rolling it back stands in for it (#259).
        commit = str(record.get("commit_sha") or _saved_attempt(root, record).get("commit")
                     or "") if record else value
        if record and not commit:
            console.print(f"[red]{value} has no commit to adopt; use --adopt-file "
                          f"{value}:<path> for its retained work.[/red]")
            raise typer.Exit(1)
        if not gitops.is_commit(root, commit):
            console.print(f"[red]--adopt-commit {value!r} is not a task in this run or a "
                          f"commit — pass a task id from the table or a commit sha.[/red]")
            raise typer.Exit(1)
        try:
            gitops.cherry_pick(root, commit)
        except gitops.GitError as exc:
            console.print(f"[red]Could not adopt {value} ({commit[:8]}):[/red] {escape(str(exc))}\n"
                          "  The cherry-pick was aborted; the branch is as it was. Adopt the "
                          "files you need with --adopt-file instead.")
            raise typer.Exit(1)
        label = f"{value} ({commit[:8]})" if record else commit
        console.print(f"[green]adopted commit[/green] {label}")
        if record and record.get("task_id"):
            _record_adoption(root, record, parent, commit, run_id)
        mutated = True
    for selection in adopt_file or []:
        task_id, sep, rel = selection.partition(":")
        record = by_task.get(task_id)
        if not sep or not record or not record.get("worktree"):
            console.print(f"[red]Invalid --adopt-file {selection!r}; expected TASK_ID:path.[/red]")
            raise typer.Exit(1)
        source_root = Path(record["worktree"]).resolve()
        source = (source_root / rel).resolve()
        if source_root not in source.parents or not source.is_file():
            console.print(f"[red]Retained file is absent or unsafe: {selection}.[/red]")
            raise typer.Exit(1)
        destination = root / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        console.print(f"[green]adopted file[/green] {task_id}:{rel}")
        mutated = True
    for task_id in discard or []:
        record = by_task.get(task_id)
        if record and _already_merged(root, record):
            # Landed work is not "retained": discarding it would delete the branch of a
            # lane that is already on the target (Bugbot, #427).
            console.print(f"{task_id} from this run already landed; nothing to discard")
            continue
        recovery = _saved_attempt(root, record)
        retained = bool(record and record.get("worktree") and recovery.get("branch"))
        if not record or not (retained or recovery.get("ref")):
            console.print(f"[red]No retained worktree or saved attempt for {task_id}.[/red]")
            raise typer.Exit(1)
        removed, already = _remove_retained(
            root, task_id,
            Path(record["worktree"]) if retained else None,
            recovery.get("branch") if retained else None,
            recovery.get("ref"))
        what = recovery.get("branch") if retained else recovery.get("ref")
        mutated = True
        feature = record.get("feature") or parent.get("feature")
        # Worker (swarm lane) records decide task state too (#427 round 6), so a discard
        # of a lane's latest record moves the ledger exactly as a task record's does.
        moves_ledger = (bool(feature)
                        and latest_task_run_id(root, feature, task_id) == record.get("run_id"))
        if not removed and (task_id in discarded or not moves_ledger):
            # A retry after a completed discard: nothing was left to remove, and either the
            # discard is recorded or this run's record never decided the task's state.
            console.print(f"{task_id} was already discarded; nothing left to remove")
            continue
        if already:
            console.print(f"  [dim]{task_id}: already removed: {escape(', '.join(already))}[/dim]")
        if feature and latest_task_run_id(root, feature, task_id) != record.get("run_id"):
            # Latest-wins makes a discard the task's state. This run's record is no longer
            # the latest (the task was re-run since), so its leftovers are cleaned up but
            # the ledger is left alone — otherwise a later landing would be re-opened.
            console.print(f"[yellow]discarded[/yellow] {task_id}'s retained work from this run "
                          f"({what}); the task has a newer ledger record, so its "
                          "state is unchanged")
            continue
        # #256: the ledger must say so too. Without this record the task's latest
        # outcome stayed `deferred`, it counted as landed, and nothing brought it back.
        # Written only once the retained work is really gone.
        record_discard(
            root, record.get("feature") or parent.get("feature"), task_id,
            actor=operator(),
            reason=(reason or "").strip() or "retained work discarded with `dkify implement recover --discard`",
            parent_run_id=run_id, previous_outcome=record.get("outcome"),
            branch=recovery.get("branch"),
            worktree=str(record["worktree"]) if record.get("worktree") else None,
            ref=recovery.get("ref"),
        )
        console.print(f"[yellow]discarded[/yellow] {task_id} ({what}); "
                      "the ledger now reads it as pending")
    if not mutated:
        table = Table(show_header=True, header_style="dim")
        table.add_column("task")
        table.add_column("outcome")
        table.add_column("commit")
        table.add_column("retained worktree")
        for task_id, record in by_task.items():
            recovery = _saved_attempt(root, record)
            if not _still_retained(root, record, recovery):
                continue
            saved = recovery.get("commit") if recovery.get("ref") else None
            if record.get("worktree") or saved:
                commit = record.get("commit_sha") or (f"{saved[:12]} (saved)" if saved else "—")
                table.add_row(task_id, str(record.get("outcome")), str(commit),
                              str(record.get("worktree") or "— (in place)"))
        console.print(table)


@swarm_app.command("plan")
def cmd_swarm_plan(
    feature: str = typer.Option(None, "--feature", "-f"),
    max_workers: int = typer.Option(DEFAULT_MAX_WORKERS, "--max-workers"),
    stage: bool = typer.Option(False, "--stage", help="Only the current stage's tasks."),
) -> None:
    """The waves, from the graph. Spends nothing."""
    root = _root()
    name = _feature(root, feature)
    try:
        waves = plan_waves(root, feature=name, max_workers=max_workers, stage_scoped=stage)
    except RuntimeError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    if not waves:
        console.print("[dim]Nothing to schedule.[/dim]")
        return
    for i, wave in enumerate(waves, 1):
        console.print(f"  wave {i}:  {', '.join(wave)}")
    console.print(f"\n  [dim]{sum(len(w) for w in waves)} task(s) in {len(waves)} wave(s)[/dim]\n")


@swarm_app.command("run")
def cmd_swarm(
    feature: str = typer.Option(None, "--feature", "-f"),
    agent: str = typer.Option(..., "--agent", help="Agent adapter to launch (required)."),
    force_model: str = typer.Option(None, "--force-model", help=FORCE_HELP),
    escalate_to: str = typer.Option(None, "--escalate-to", help=ESCALATE_TO_HELP),
    no_escalate: bool = typer.Option(False, "--no-escalate", help=NO_ESCALATE_HELP),
    model: str = typer.Option(None, "--model", "-m", help=MODEL_HELP, hidden=True),
    budget: float = typer.Option(None, "--budget"),
    reviewer: str = typer.Option(None, "--reviewer", help="Opt in using a configured headless agent."),
    allow_self_review: bool = typer.Option(False, "--allow-self-review"),
    no_review: bool = typer.Option(False, "--no-review", help="Disable the optional reviewer for this run."),
    max_workers: int = typer.Option(DEFAULT_MAX_WORKERS, "--max-workers"),
    stage: bool = typer.Option(False, "--stage", help="Only the current stage's tasks."),
) -> None:
    """Run each wave in isolated worktrees and merge the results back.

    Your uncommitted work is STASHED, not committed. The previous command force-committed
    it without asking; a named stash is recoverable by hand even if this process dies.
    """
    root = _root()
    name = _feature(root, feature)
    flags = _model_flags(force_model, model, escalate_to, no_escalate)
    _warn_if_ungated(root)

    try:
        swarm_id, waves = run_swarm(
            root, agent=agent, feature=name, max_workers=max_workers,
            model=flags.force_model, escalate_to=flags.escalate_to,
            no_escalate=flags.no_escalate, budget_usd=budget, stage_scoped=stage,
            reviewer=reviewer, allow_self_review=allow_self_review, no_review=no_review,
            on_event=lambda kind, msg: console.print(f"  [dim]{kind:6}[/dim] {msg}"),
        )
    except RuntimeError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)

    console.print()
    table = Table(show_header=True, header_style="dim")
    table.add_column("wave", justify="right")
    table.add_column("task")
    table.add_column("", width=2)
    table.add_column("note", style="dim")
    for wave in waves:
        for w in wave.workers:
            table.add_row(str(wave.index), w.task_id, _MARK.get(w.status, "?"), w.detail)
    console.print(table)
    # #362: `recover` needs a run id, and the summary never printed one. Printed outside
    # the table, one per line, so no terminal width can wrap an id mid-copy. The swarm id
    # resolves to every lane; a lane's own run id to that lane.
    console.print(f"  swarm run: {swarm_id}", soft_wrap=True, markup=False, highlight=False)
    for wave in waves:
        for w in wave.workers:
            if w.run_id:
                console.print(f"  {w.task_id} run: {w.run_id}",
                              soft_wrap=True, markup=False, highlight=False)
    if any(w.status not in ("done", "merged") for wave in waves for w in wave.workers):
        console.print(f"  Retained work: dkify implement recover {swarm_id}",
                      soft_wrap=True, markup=False, highlight=False)

    conflicts = [p for w in waves for p in w.conflicts]
    if conflicts:
        console.print(
            f"\n[yellow]{len(conflicts)} conflicted path(s) — merge aborted, nothing "
            f"was auto-resolved:[/yellow]"
        )
        for path in sorted(set(conflicts)):
            console.print(f"    {path}")
        console.print()
        raise typer.Exit(1)
    if any(not wave.ok for wave in waves):
        console.print("[yellow]Some tasks did not merge; retained worktrees are listed above.[/yellow]")
        raise typer.Exit(1)
    console.print()


@implement_app.command("begin")
def cmd_begin(
    task: str = typer.Option(..., "--task", "-t", help="The task id to open."),
    feature: str = typer.Option(None, "--feature", "-f"),
    agent: str = typer.Option(None, "--agent", help="The agent doing the work. Defaults to the project's only configured agent."),
    parent_run_id: str = typer.Option(None, "--parent-run-id"),
) -> None:
    """Open a task for INTERACTIVE execution: snapshot the tree, then hand it to the caller.

    Call this BEFORE writing anything. The snapshot is what makes a failed gate able to roll
    the work back — see `dkify.pipeline.interactive` for why doing it afterwards cannot work.
    """
    from dkify.pipeline.interactive import begin_task, InteractiveError

    root = _root()
    feature = _feature(root, feature)
    agent = _interactive_agent(root, agent)
    try:
        opened = begin_task(root, feature=feature, task_id=task, agent=agent,
                            parent_run_id=parent_run_id)
    except InteractiveError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"[green]opened[/green] {opened.task_id}  run [cyan]{opened.run_id}[/cyan]")
    console.print(f"  {opened.description}")
    console.print(
        f"\n  Do the work now, in this session, and leave it UNCOMMITTED.\n"
        f"  Then: [bold]dkify implement verify --run {opened.run_id}[/bold]"
    )


@implement_app.command("verify")
def cmd_verify(
    run: str = typer.Option(None, "--run",
        help="Run id. Omit to resolve the one open interactive run."),
    artifact: list[str] = typer.Option(None, "--artifact", "-a",
        help="Evidence path. Repeatable. REQUIRED for an [intent:verify] task."),
    note: str = typer.Option(None, "--note", help="One line: what this task established."),
    reviewer: str = typer.Option(None, "--reviewer"),
    allow_self_review: bool = typer.Option(False, "--allow-self-review"),
    no_review: bool = typer.Option(False, "--no-review"),
) -> None:
    """Gate the work the caller just did, then commit it or roll it back.

    This is the headless path from the snapshot onwards: same gates, same rollback limits,
    same commit trailer, same ledger row, same tasks.md tick.
    """
    from dkify.pipeline.interactive import verify_task, InteractiveError
    from dkify.pipeline.refinement import RefinementRequired

    root = _root()
    if not run:
        # Resolve rather than demand. An id copied between two commands is a step that exists
        # only because the tool would not look, and the common case is exactly one open run.
        from dkify.pipeline.interactive import open_runs

        candidates = open_runs(root)
        if not candidates:
            console.print("[red]no open interactive run — `dkify implement next` first[/red]")
            raise typer.Exit(1)
        if len(candidates) > 1:
            console.print("[red]more than one open run; name it with --run:[/red]")
            for state in candidates:
                console.print(f"  {state['task_id']}  {state['run_id']}")
            raise typer.Exit(1)
        run = candidates[0]["run_id"]
    try:
        outcome = verify_task(root, run_id=run,
                              artifacts=list(artifact or []), note=note, reviewer=reviewer,
                              allow_self_review=allow_self_review, no_review=no_review)
    except InteractiveError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    except RefinementRequired as exc:
        # Reached when the task is no longer a pending row — usually because it already
        # completed under a different run, which is exactly the shape an abandoned `begin`
        # leaves behind. A traceback here told the operator nothing and offered no way out.
        output.error(exc, console=console)
        console.print(f"  If this run was abandoned: [bold]dkify implement abandon --run {run}[/bold]")
        raise typer.Exit(1)
    colour = {"done": "green", "deferred": "yellow"}.get(outcome.status, "red")
    console.print(f"[{colour}]{outcome.status}[/{colour}] {outcome.task_id}"
                  + (f"  {outcome.commit_sha[:9]}" if outcome.commit_sha else ""))
    if outcome.detail:
        console.print(f"  {outcome.detail}")
    if outcome.status != "done":
        raise typer.Exit(1)


@implement_app.command("advise")
def cmd_advise(
    feature: str = typer.Option(None, "--feature", "-f"),
    stage: bool = typer.Option(True, "--stage/--all", help="Current stage only (default)."),
    max_workers: int = typer.Option(DEFAULT_MAX_WORKERS, "--max-workers"),
    unattended: bool = typer.Option(False, "--unattended",
        help="No session to occupy — never recommend interactive."),
) -> None:
    """Which executor should run each wave: swarm, implement, or interactive.

    Deterministic rules, each stating its reason, calibrated from THIS project's observed
    task durations rather than a hardcoded constant. Nothing here calls a model.
    """
    from dkify.config import execution_mode
    from dkify.pipeline.advise import advise_waves, observed_rates

    root = _root()
    name = _feature(root, feature)
    try:
        waves = plan_waves(root, feature=name, max_workers=max_workers, stage_scoped=stage)
    except RuntimeError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    if not waves:
        console.print("[dim]No pending waves.[/dim]")
        return

    rates = observed_rates(root)
    mode = execution_mode(root)
    advice = advise_waves(waves, rates=rates, mode=mode,
                          max_workers=max_workers, unattended=unattended)

    table = Table(show_header=True, header_style="bold")
    table.add_column("wave", justify="right")
    table.add_column("n", justify="right")
    table.add_column("run with")
    table.add_column("est")
    table.add_column("because")
    colour = {"swarm": "cyan", "interactive": "green", "implement": "yellow"}
    for a in advice:
        table.add_row(str(a.wave), str(len(a.tasks)),
                      f"[{colour[a.executor]}]{a.executor}[/{colour[a.executor]}]",
                      f"{a.est_seconds / 60:.0f}m" if a.est_seconds else "—",
                      a.reason)
    console.print(table)
    total = sum(a.est_seconds or 0 for a in advice)
    console.print(f"  mode: [bold]{mode}[/bold] · rates: {rates.source()}")
    console.print(f"  estimated total: [bold]{total / 60:.0f} min[/bold] across {len(advice)} wave(s)")
    console.print(f"\n  Next: [bold]{advice[0].command}[/bold]")


@implement_app.command("next")
def cmd_next(
    feature: str = typer.Option(None, "--feature", "-f"),
    stage: bool = typer.Option(True, "--stage/--all"),
    agent: str = typer.Option(None, "--agent", help="The agent doing the work. Defaults to the project's only configured agent."),
) -> None:
    """Open the NEXT pending task for interactive execution. No ids to look up.

    `implement run` strings tasks together headlessly, spawning an agent per task. Interactive
    cannot do that in one process — the caller IS the agent, and a CLI cannot hand control back
    mid-loop. So the loop is: `next`, do the work, `verify`, repeat. This exists so neither
    half needs an id copied out of the previous command's output.
    """
    from dkify.pipeline.interactive import begin_task, next_pending, open_runs, InteractiveError

    root = _root()
    name = _feature(root, feature)
    agent = _interactive_agent(root, agent)

    already = open_runs(root, name)
    if already:
        state = already[0]
        console.print(f"[yellow]{state['task_id']} is already open[/yellow] "
                      f"(run [cyan]{state['run_id']}[/cyan]).")
        console.print(f"  Finish it: [bold]dkify implement verify[/bold]")
        raise typer.Exit(1)

    task = next_pending(root, name, stage_scoped=stage)
    # #330: deferred, blocked and waiting tasks are shown as such, never offered as next work.
    view = task_view(root, name, stage_scoped=stage)
    _print_not_runnable(view)
    if task is None:
        if has_task_list(root, name) and stage and view.out_of_stage:
            console.print(f"[dim]No runnable task in the current stage of {name}; "
                          f"{', '.join(view.out_of_stage)} are in later stages. Close the "
                          "stage with [bold]/dk-stage[/bold], or pass --all.[/dim]")
        elif has_task_list(root, name):
            console.print(f"[dim]No pending tasks in {name}"
                          f"{' for the current stage' if stage else ''}.[/dim]")
        else:
            console.print(f"[yellow]{name} has no tasks.md[/yellow] — nothing was "
                          f"broken down yet. Run [bold]/dk-tasks[/bold].")
        return
    try:
        opened = begin_task(root, feature=name, task_id=task, agent=agent)
    except InteractiveError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"[green]opened[/green] {opened.task_id}  run [cyan]{opened.run_id}[/cyan]")
    console.print(f"  {opened.description}")
    console.print("\n  Do the work now, in this session, and leave it UNCOMMITTED.")
    console.print("  Then: [bold]dkify implement verify[/bold]")


@implement_app.command("abandon")
def cmd_abandon(
    run: str = typer.Option(None, "--run", help="Run id. Omit to abandon the one open run."),
    reason: str = typer.Option(None, "--reason"),
) -> None:
    """Close an open interactive run without gating it. Leaves the working tree alone.

    For a `begin` that will never be verified — the caller changed their mind, the session
    died, or begin was called twice and the first id was lost. Without this, that run stays
    `running` forever and `implement next` refuses to open anything.
    """
    from dkify.pipeline.interactive import abandon_task, open_runs, InteractiveError

    root = _root()
    if not run:
        candidates = open_runs(root)
        if not candidates:
            console.print("[dim]No open interactive run.[/dim]")
            return
        if len(candidates) > 1:
            console.print("[red]more than one open run; name it with --run:[/red]")
            for state in candidates:
                console.print(f"  {state['task_id']}  {state['run_id']}")
            raise typer.Exit(1)
        run = candidates[0]["run_id"]
    try:
        state = abandon_task(root, run, reason=reason)
    except InteractiveError as exc:
        output.error(exc, console=console)
        raise typer.Exit(1)
    console.print(f"[yellow]abandoned[/yellow] {state['task_id']}  ({run})")
    console.print("  The working tree was not touched — inspect or discard it yourself.")
