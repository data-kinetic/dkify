"""dkd CLI entry point. Subcommands: route, run, gate, review, bench, report.

Phase 3 ships `route` and `route --list-models`. Other subcommands ship in later phases.
"""

from __future__ import annotations

import signal
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import UTC
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape as _escape_markup
from rich.table import Table

from dkd import __version__
from dkd.agent.scheduler import Wave, plan_waves
from dkd.config import DistributorConfig
from dkd.declared_outputs import warning as _untouched_warning
from dkd.dotenv import load_env_local
from dkd.git.rollback import working_tree_clean
from dkd.git.worktree import (
    create_worktree,
    discard_worktree,
    ledger_ids,
    merge_back,
    preserve_rejected,
    prune_orphan_task_worktrees,
    remove_worktree,
    worktree_has_changes,
)
from dkd.registry import RegistryError
from dkd.router import RouteDecision, resolve, resolve_for_project, resolve_reviewer
from dkd.tasks import Task, load_tasks_md

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="dkd — multi-model task distributor",
)
route_app = typer.Typer(no_args_is_help=True, help="Routing inspection (no API calls).")
app.add_typer(route_app, name="route")

console = Console()
err_console = Console(stderr=True)


def _print_untouched_declared(res: ExecuteResult) -> None:
    """#435: a `done` row that left some declared outputs unchanged gets a warning line."""
    if res.outcome == "done" and res.run.untouched_declared:
        line = _untouched_warning(res.run.task_id, res.run.untouched_declared)
        console.print(f"    [yellow]warning:[/yellow] {_escape_markup(line)}",
                      soft_wrap=True, highlight=False)


def _repo_root() -> Path:
    """Find repo root by walking up to the first .dk/ directory."""
    here = Path.cwd().resolve()
    for parent in [here, *here.parents]:
        if (parent / ".dk").is_dir():
            return parent
    raise FileNotFoundError("could not locate .dk/ from cwd; run from inside a dk repo")


def _find_tasks_file(repo_root: Path, feature: str | None) -> tuple[Path, str]:
    specs = repo_root / ".dk" / "specs"
    if feature:
        f = specs / feature / "tasks.md"
        if not f.is_file():
            raise FileNotFoundError(f"no tasks.md at {f}")
        return f, feature
    candidates = sorted(specs.glob("*/tasks.md"))
    if not candidates:
        raise FileNotFoundError(f"no tasks.md found under {specs}/*/")
    if len(candidates) > 1:
        names = ", ".join(c.parent.name for c in candidates)
        raise RuntimeError(f"multiple features found ({names}); pass --feature to disambiguate")
    return candidates[0], candidates[0].parent.name


def _load_config_and_env(repo_root: Path) -> DistributorConfig:
    load_env_local(repo_root / ".env.local")
    config = DistributorConfig.load(repo_root / ".dk" / "distributor.yaml")
    for warning in config.load_warnings:
        # stderr, so `--json` output on stdout stays parseable. The warning text itself
        # can contain literal `[kind:<kind>]` / `[model:<alias>]` remediation examples;
        # escape it so Rich prints those literally instead of reading them as markup.
        err_console.print(f"[yellow]warn:[/yellow] {_escape_markup(warning)}")
    return config


def _emit_json(payload: object) -> None:
    console.print_json(data=payload)


@app.callback(invoke_without_command=True)
def _root(
    version: Annotated[
        bool, typer.Option("--version", help="Print version and exit.")
    ] = False,
) -> None:
    if version:
        console.print(f"dkd {__version__}")
        raise typer.Exit(0)


@route_app.callback(invoke_without_command=True)
def _route_callback(
    ctx: typer.Context,
    task_id: Annotated[str | None, typer.Argument()] = None,
    feature: Annotated[str | None, typer.Option("--feature", "-f")] = None,
    explain: Annotated[bool, typer.Option("--explain")] = False,
    json_out: Annotated[bool, typer.Option("--json")] = False,
    list_models: Annotated[bool, typer.Option("--list-models")] = False,
    allow_self_review: Annotated[bool, typer.Option("--allow-self-review")] = False,
) -> None:
    """`dkd route <task_id>` shows the resolved alias; `--list-models` probes catalogs."""
    if ctx.invoked_subcommand:
        return  # subcommand will run instead

    repo_root = _repo_root()
    config = _load_config_and_env(repo_root)

    if list_models:
        _cmd_list_models(config, json_out=json_out)
        return

    if task_id is None:
        console.print(
            "[red]error:[/red] either pass a task id (e.g. T012) or --list-models"
        )
        raise typer.Exit(2)

    _cmd_route_task(
        repo_root,
        config,
        task_id=task_id,
        feature=feature,
        explain=explain,
        json_out=json_out,
        allow_self_review=allow_self_review,
    )


def _cmd_route_task(
    repo_root: Path,
    config: DistributorConfig,
    *,
    task_id: str,
    feature: str | None,
    explain: bool,
    json_out: bool,
    allow_self_review: bool,
) -> None:
    budget = None
    if not dry_run:
        from dkd.budget import Budget
        from dkd.score import load_default_prices
        budget = Budget(config.policy.budget_usd_per_run, load_default_prices(repo_root))
    tasks_path, resolved_feature = _find_tasks_file(repo_root, feature)
    tasks = load_tasks_md(tasks_path, feature=resolved_feature)
    matches = [t for t in tasks if t.task_id == task_id]
    if not matches:
        try:
            target_n = int(task_id[1:])
            close = ", ".join(
                t.task_id
                for t in tasks
                if t.task_id[0] == "T"
                and t.task_id[1:].isdigit()
                and abs(int(t.task_id[1:]) - target_n) <= 5
            ) or "(none)"
        except (ValueError, IndexError):
            close = "(none)"
        console.print(
            f"[red]error:[/red] task {task_id!r} not found in {tasks_path}. "
            f"nearby ids: {close}"
        )
        raise typer.Exit(2)
    task = matches[0]

    try:
        impl = resolve_for_project(task, config, repo_root)
    except RegistryError as e:
        # RegistryError text can itself contain `[...]`-shaped markers (e.g. [FAMLY]);
        # escape before printing so Rich shows it literally.
        console.print(f"[red]routing error:[/red] {_escape_markup(str(e))}")
        raise typer.Exit(2) from e

    reviewer: RouteDecision | None = None
    reviewer_error: str | None = None
    try:
        reviewer = resolve_reviewer(task, impl, config, allow_self_review=allow_self_review)
    except RegistryError as e:
        reviewer_error = str(e)

    impl_alias = config.registry.get(impl.alias)
    payload: dict[str, object] = {
        "task_id": task.task_id,
        "feature": task.feature,
        "phase_label": task.phase_label,
        "kind": task.kind,
        "implementer": {
            "alias": impl.alias,
            "id": impl_alias.id,
            "provider": impl_alias.provider,
            "predicate": impl.predicate,
            "matched_value": impl.matched_value,
            "explanation": impl.explanation,
            "chosen_alias_came_from": impl.chosen_alias_came_from,
        },
    }
    if reviewer is not None:
        rev_alias = config.registry.get(reviewer.alias)
        payload["reviewer"] = {
            "alias": reviewer.alias,
            "id": rev_alias.id,
            "provider": rev_alias.provider,
            "predicate": reviewer.predicate,
            "matched_value": reviewer.matched_value,
            "explanation": reviewer.explanation,
        }
    elif reviewer_error:
        payload["reviewer_error"] = reviewer_error

    if json_out:
        _emit_json(payload)
        return

    console.print(
        f"[bold]{task.task_id}[/bold]  ({_escape_markup(task.phase_label)})\n"
        f"  implementer: [cyan]{impl.alias}[/cyan] → "
        f"{impl_alias.id} (provider: {impl_alias.provider})"
    )
    if explain:
        # Explanations can contain `[model:alias]`-shaped text (e.g. the marker
        # predicate's own explanation); escape it so Rich prints it literally
        # instead of reading it as markup and swallowing it.
        console.print(f"    via {_escape_markup(impl.explanation)}")
    if reviewer is not None:
        rev_alias = config.registry.get(reviewer.alias)
        console.print(
            f"  reviewer:    [magenta]{reviewer.alias}[/magenta] → "
            f"{rev_alias.id} (provider: {rev_alias.provider})"
        )
        if explain:
            console.print(f"    via {_escape_markup(reviewer.explanation)}")
    elif reviewer_error:
        # Same class: `resolve_reviewer`'s own errors read "[reviewer:<alias>] marker" and
        # `assert_cross_family`'s read "[FAMLY] reviewer ..." — escape before printing.
        console.print(f"  [yellow]reviewer:[/yellow] (skipped — {_escape_markup(reviewer_error)})")


def _cmd_list_models(config: DistributorConfig, *, json_out: bool) -> None:
    """Probe each provider's /v1/models and report OK / NOT_FOUND per alias."""
    from dkd.providers import nvidia as nvidia_provider, openai as openai_provider, openrouter as openrouter_provider
    by_provider: dict[str, list[str]] = {}
    for alias in config.registry.aliases():
        m = config.registry.get(alias)
        by_provider.setdefault(m.provider, []).append(alias)

    results: list[dict[str, object]] = []
    any_missing = False

    def _probe(provider_name: str) -> tuple[str, list[str] | str]:
        provider = config.registry.provider(provider_name)
        try:
            if provider_name == "nvidia":
                client = nvidia_provider.make_client(provider)
                ids = nvidia_provider.list_models(client)
            elif provider_name == "openrouter":
                client = openrouter_provider.make_client(provider)
                ids = openrouter_provider.list_models(client)
            else:
                client = openai_provider.make_client(provider)
                ids = openai_provider.list_models(client)
            return provider_name, ids
        except Exception as e:
            return provider_name, f"ERROR: {e}"

    with ThreadPoolExecutor(max_workers=min(4, len(by_provider) or 1)) as ex:
        futs = {ex.submit(_probe, p): p for p in by_provider}
        catalog: dict[str, list[str] | str] = {}
        for fut in as_completed(futs):
            name, val = fut.result()
            catalog[name] = val

    for provider_name, aliases in by_provider.items():
        cat = catalog.get(provider_name)
        for alias in aliases:
            m = config.registry.get(alias)
            if cat is None or isinstance(cat, str):
                status = "UNVERIFIED"
                detail = cat or "no result"
                any_missing = True
            elif m.id in cat:
                status = "OK"
                detail = ""
            else:
                status = "NOT_FOUND"
                detail = f"{m.id} not in /v1/models"
                any_missing = True
            results.append(
                {
                    "alias": alias,
                    "provider": provider_name,
                    "id": m.id,
                    "status": status,
                    "detail": detail,
                }
            )

    if json_out:
        _emit_json(results)
    else:
        table = Table(title="dkd route --list-models")
        table.add_column("alias")
        table.add_column("provider")
        table.add_column("id")
        table.add_column("status")
        table.add_column("detail", overflow="fold")
        for r in results:
            colour = {"OK": "green", "NOT_FOUND": "red", "UNVERIFIED": "yellow"}[
                str(r["status"])
            ]
            table.add_row(
                str(r["alias"]),
                str(r["provider"]),
                str(r["id"]),
                f"[{colour}]{r['status']}[/{colour}]",
                str(r["detail"]),
            )
        console.print(table)

    if any_missing:
        raise typer.Exit(1)


@app.command("run")
def cmd_run(
    task_id: Annotated[
        str | None,
        typer.Argument(help="Task id (e.g. T012). Omit with --feature."),
    ] = None,
    feature: Annotated[
        str | None,
        typer.Option("--feature", "-f", help="Walk all tasks in this feature."),
    ] = None,
    parallel: Annotated[
        int,
        typer.Option("--parallel", help="Max [P] tasks in flight when --feature is set."),
    ] = 1,
    force_model: Annotated[
        str | None,
        typer.Option("--force-model", help="Every task on this lane, pinned (no escalation); "
                     "overrides the allocation."),
    ] = None,
    escalate_to: Annotated[
        str | None,
        typer.Option("--escalate-to", help="Stuck tasks retry on this lane instead of their "
                     "[fallback:] lane or the kind's chain."),
    ] = None,
    no_escalate: Annotated[
        bool, typer.Option("--no-escalate", help="One attempt per task for this run."),
    ] = False,
    model_override: Annotated[
        str | None, typer.Option("--model", hidden=True, help="Deprecated: --force-model."),
    ] = None,
    no_commit: Annotated[bool, typer.Option("--no-commit")] = False,
    allow_dirty: Annotated[bool, typer.Option("--allow-dirty")] = False,
    allow_self_review: Annotated[bool, typer.Option("--allow-self-review")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    plan_first: Annotated[
        bool,
        typer.Option("--plan-first", help="Premium planner assigns [model:] then workers run."),
    ] = False,
) -> None:
    """Execute one task or walk a feature."""
    repo_root = _repo_root()
    config = _load_config_and_env(repo_root)

    # #414: `--model` is the deprecated spelling of `--force-model`.
    if model_override:
        err_console.print("[yellow]warning:[/yellow] --model is deprecated and will be "
                          "removed: use --force-model (the same behaviour — every task on "
                          "that lane, pinned).")
        from dkd.lanes import canonical as _lane

        if force_model and _lane(force_model) != _lane(model_override):
            console.print("[red]error:[/red] --model and --force-model disagree; pass one.")
            raise typer.Exit(2)
        force_model = force_model or model_override
    if force_model and (escalate_to or no_escalate):
        console.print("[red]error:[/red] --force-model already pins every task (no "
                      "escalation); drop --escalate-to / --no-escalate.")
        raise typer.Exit(2)
    if escalate_to and no_escalate:
        console.print("[red]error:[/red] --escalate-to and --no-escalate contradict each "
                      "other; pass one.")
        raise typer.Exit(2)
    force_flag = "--force-model" if not model_override else "--model (now --force-model)"
    for flag, lane in ((force_flag, force_model), ("--escalate-to", escalate_to)):
        if not lane:
            continue
        # Validated once, before anything runs — including the `--plan-first` planner, which
        # is a premium call: an unknown lane is a usage error, not a failure to discover
        # after the planner or the first task of a wave has already spent money.
        try:
            config.registry.get(lane)
        except RegistryError as exc:
            console.print(f"[red]error:[/red] {flag}: {_escape_markup(str(exc))}")
            raise typer.Exit(2) from exc
    model_override = config.registry.get(force_model).alias if force_model else None
    if model_override:
        console.print(
            f"[yellow]warning:[/yellow] --force-model {_escape_markup(model_override)} "
            "overrides the allocation: every task runs on it, ignoring \\[model:] markers, "
            "/dk-allocate's lanes"
            + (" and the planner's per-task recommendations" if plan_first else "")
            + ", and no task escalates."
        )
    # Passed only when set: a caller (or test) that replaced `run_with_escalation` with its
    # own function keeps working with the pre-3.0 keywords.
    esc_kwargs: dict = {}
    if model_override:
        esc_kwargs["pinned"] = True
    if escalate_to:
        esc_kwargs["escalate_to"] = config.registry.get(escalate_to).alias
    if no_escalate:
        esc_kwargs["escalate"] = False

    if not allow_dirty and not working_tree_clean(repo_root):
        console.print(
            "[red]error:[/red] working tree has uncommitted changes. "
            "Stash them or pass --allow-dirty."
        )
        raise typer.Exit(2)

    budget = None
    if not dry_run:
        from dkd.budget import Budget
        from dkd.score import load_default_prices
        budget = Budget(config.policy.budget_usd_per_run, load_default_prices(repo_root))
    tasks_path, resolved_feature = _find_tasks_file(repo_root, feature)
    if not dry_run:
        from dkify.pipeline.refinement import require_refinement
        require_refinement(repo_root, resolved_feature)
    classifications = []
    if plan_first and not dry_run:
        from dkd.planner import plan_first as do_plan

        classifications, source = do_plan(
            tasks_path, config, feature=resolved_feature, repo_root=repo_root, budget=budget, persist=False
        )
        console.print(
            f"[dim]plan-first ({source}): {sum(1 for c in classifications if _persists(c))} markers[/dim]"
        )
    tasks = load_tasks_md(tasks_path, feature=resolved_feature)
    if classifications:
        recommendations = {c.task_id: c.proposed_alias for c in classifications}
        tasks = [replace(t, model_recommendation=recommendations.get(t.task_id, t.model_recommendation))
                 for t in tasks]

    if model_override:
        # Every task, not only the single-task path: a feature walk used to drop it silently.
        tasks = [_replace_marker(t, model_override) for t in tasks]

    if task_id is None:
        if not feature:
            console.print(
                "[red]error:[/red] either pass a task id or --feature <name>"
            )
            raise typer.Exit(2)
        _walk_feature(
            repo_root=repo_root,
            config=config,
            feature=resolved_feature,
            tasks=tasks,
            parallel=parallel,
            allow_self_review=allow_self_review,
            no_commit=no_commit,
            dry_run=dry_run,
            budget=budget,
            esc_kwargs=esc_kwargs,
        )
        return

    matches = [t for t in tasks if t.task_id == task_id]
    if not matches:
        console.print(f"[red]error:[/red] task {task_id!r} not found in {tasks_path}.")
        raise typer.Exit(2)
    task = matches[0]
    from dkd.tasks import refusal as held_refusal_for
    refusal = held_refusal_for(tasks, task_id)
    if refusal:
        # `/dk-stage` parked it on purpose — the row itself, or a row it waits on through
        # `[needs:]` or phase order; an explicit id is not a reason to overrule that.
        console.print(f"[red]error:[/red] {_escape_markup(refusal)}")
        raise typer.Exit(2)
    if not dry_run and (task_id in _reconcile_landed(repo_root, resolved_feature) or task.done):
        console.print(f"  [green]✓[/green] {task.task_id} already landed; nothing to do.")
        return
    own = _latest_task_outcomes(repo_root, resolved_feature,
                                ticked={t.task_id for t in tasks if t.done}).get(task_id)
    if own == "awaiting_merge":
        # Bugbot (#427 round 7): a fresh attempt from HEAD would collide with the lane's
        # finished work, which is waiting to merge. Refused, as `implement run --task` is.
        console.print(f"[red]error:[/red] {task_id} is done in a swarm lane that has not "
                      "merged; re-running it would redo that work. Merge the lane, or adopt "
                      f"or discard it: dkify implement recover <swarm run> --adopt-commit "
                      f"{task_id}", soft_wrap=True)
        raise typer.Exit(2)
    unmet = _unmet_dependencies(repo_root, resolved_feature, task_id, tasks)
    if unmet:
        # #335: `dkd run T002` used to launch T002 while T001, which it needs, had not
        # landed, so the agent worked on a HEAD without the code it depends on. Same
        # check, same words as `dkify implement run --task`.
        first, *rest = unmet
        console.print(f"[red]error:[/red] {_escape_markup(first)}")
        for line in rest:
            console.print(f"  {line}", soft_wrap=True, markup=False, highlight=False)
        raise typer.Exit(2)

    impl = resolve_for_project(task, config, repo_root)
    reviewer_decision = resolve_reviewer(
        task, impl, config, allow_self_review=allow_self_review
    )
    console.print(
        f"  [cyan]{task.task_id}[/cyan]  implementer=[cyan]{impl.alias}[/cyan] "
        f"reviewer=[magenta]{reviewer_decision.alias}[/magenta]"
    )

    if dry_run:
        console.print("[yellow](dry-run)[/yellow] no API calls, no file writes.")
        return

    runs_dir = repo_root / ".dk" / "telemetry" / "runs"
    from dkify.pipeline.gates import GateConfigError

    from dkd.escalation import run_with_escalation

    setup = _load_worktree_setup(repo_root)
    if setup is not None and _inplace_setup(repo_root, setup, task=task,
                                            feature=resolved_feature,
                                            runs_dir=runs_dir) is not None:
        if not no_commit:
            _commit_inplace_blockers(repo_root, resolved_feature, task.task_id)
        raise typer.Exit(1)

    try:
        esc = run_with_escalation(
            task=task,
            config=config,
            repo_root=repo_root,
            runs_dir=runs_dir,
            feature=resolved_feature,
            allow_self_review=allow_self_review,
            do_commit=not no_commit,
            principles_path=repo_root / ".dk" / "memory" / "principles.md",
            budget=budget,
            **esc_kwargs,
        )
    except GateConfigError as exc:
        console.print(f"[red]error:[/red] {_escape_markup(str(exc))}")
        raise typer.Exit(2) from exc
    if not no_commit:
        _commit_inplace_blockers(repo_root, resolved_feature, task.task_id)
    n_attempts = len(esc.attempts)
    if esc.final.outcome == "done":
        suffix = f" (after {n_attempts} attempts)" if n_attempts > 1 else ""
        console.print(
            f"[green]✓[/green] {esc.final.run_id} done{suffix}. "
            f"commit={esc.final.commit_sha or '(skipped)'}"
        )
        _print_untouched_declared(esc.final)
    else:
        if esc.exhausted:
            console.print(
                f"[red]✗[/red] escalation exhausted after {n_attempts} attempts; "
                f"final outcome={esc.final.outcome}"
            )
            if esc.stopped_reason:
                console.print(f"    {_escape_markup(esc.stopped_reason)}")
        else:
            console.print(f"[red]✗[/red] {esc.final.run_id} {esc.final.outcome}")
        raise typer.Exit(1)


try:
    # THE engine's bookkeeping lock, so a merge-back or a blockers commit here and a
    # blockers append in another task's thread (`record_blockers`) never interleave.
    from dkify.pipeline.implement import BOOKKEEPING_LOCK as _MERGE_LOCK
except ImportError:  # dkd without dkify: nothing appends bookkeeping in-process
    _MERGE_LOCK = threading.RLock()


def _tasks_md_dirty(repo_root: Path, feature: str) -> bool:
    """Does tasks.md carry uncommitted changes (possible under `--allow-dirty`)?"""
    from dkd.git.worktree import _run as _git

    rel = f".dk/specs/{feature}/tasks.md"
    return bool(_git(["git", "status", "--porcelain", "--", rel], cwd=repo_root).stdout.strip())


def _latest_task_outcomes(repo_root: Path, feature: str, ticked: set[str] | None = None,
                          ) -> dict[str, str]:
    """Each task's latest ledger outcome, latest record wins — `task` and swarm `worker`
    records alike (dkify #427 round 6). dkify's own reading when it is importable;
    otherwise, stdlib only, the ledger's JSON-lines index (`.dk/runs/index.jsonl`), so a
    vendored dkd with no dkify installed reads the same state. A worker `done` whose work
    has not reached HEAD (its commit is not an ancestor, or, with no commit, its row is not
    ticked) reads `awaiting_merge`, as dkify's does."""
    if not (Path(repo_root) / ".dk").is_dir():
        return {}  # no project store: read nothing, and never create one (a dry run)
    try:
        from dkify.pipeline.implement import latest_task_outcomes
        return latest_task_outcomes(repo_root, feature)
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 — a store dkify cannot read: fall back to the archive
        pass
    import json

    runs = Path(repo_root) / ".dk" / "runs"
    index = runs / "index.jsonl"
    rows: list[dict] = []
    try:
        lines = index.read_text(encoding="utf-8").splitlines() if index.is_file() else []
    except OSError:
        lines = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    latest: dict[str, dict] = {}
    for row in rows:
        if row.get("kind") in ("task", "worker") and row.get("feature") == feature \
                and row.get("task_id"):
            latest[str(row["task_id"])] = row
    out: dict[str, str] = {}
    candidates: dict[str, tuple[str | None, str | None]] = {}
    for tid, row in latest.items():
        outcome = str(row.get("outcome") or "no_result")
        out[tid] = outcome
        if row.get("kind") != "worker" or outcome != "done" or tid in (ticked or set()):
            continue  # a ticked row is landed: no git call (dkify #427 round 7)
        try:
            record = json.loads((runs / str(row.get("run_id")) / "run.json")
                                .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
        candidates[tid] = (record.get("commit_sha"),
                           (record.get("result") or {}).get("base_sha"))
    merged = _merged_commits(repo_root, {sha: base for sha, base in candidates.values()
                                         if sha})
    for tid, (sha, _base) in candidates.items():
        if not (sha and sha in merged):
            out[tid] = "awaiting_merge"
    return out


def _merged_commits(repo_root: Path, candidates: dict[str, str | None]) -> set[str]:
    """Mirrors `dkify.pipeline.implement.merged_commits`, stdlib only: which candidate
    lane commits (sha → the lane's base sha, or None) are in HEAD's history — exact, in a
    bounded number of git calls: one `merge-base --is-ancestor` each for up to 4; else
    `git merge-base --octopus <bases…>` and ONE `git rev-list HEAD --not <that common
    ancestor>` when every base is known, or ONE plain `git rev-list HEAD`. No date filter. If the batched rev-list fails, per-row `merge-base`;
    a git failure there raises, never reads as "not merged"."""
    import subprocess

    from dkd.envscrub import project_env

    def exact(sha: str) -> bool:
        proc = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                              cwd=repo_root, capture_output=True, text=True,
                              env=project_env())
        if proc.returncode in (0, 1):
            return proc.returncode == 0
        raise RuntimeError(f"cannot tell whether swarm lane commit {sha[:12]} is merged: "
                           f"git merge-base --is-ancestor exited {proc.returncode}: "
                           f"{(proc.stderr or proc.stdout).strip()}")

    shas = [sha for sha in candidates if sha]
    if not shas:
        return set()
    if len(shas) > 4:
        bases = sorted({candidates[sha] for sha in shas if candidates[sha]})
        args = ["git", "rev-list", "HEAD"]
        if bases and all(candidates[sha] for sha in shas):
            # Only the common ancestor of ALL bases: a later wave's base contains the
            # earlier waves' lanes (dkify #427 round 9).
            common = subprocess.run(["git", "merge-base", "--octopus", *bases],
                                    cwd=repo_root, capture_output=True, text=True,
                                    env=project_env())
            floor = common.stdout.strip() if common.returncode == 0 else ""
            if floor:
                args += ["--not", floor]
        proc = subprocess.run(args, cwd=repo_root, capture_output=True, text=True,
                              env=project_env())
        if proc.returncode == 0:
            history = set(proc.stdout.split())
            return {sha for sha in shas if sha in history}
    return {sha for sha in shas if exact(sha)}


def _unmet_dependencies(repo_root: Path, feature: str, task_id: str, tasks) -> list[str]:
    """The refusal lines for a single-task run whose declared `[needs:]` dependencies have
    not landed (dkify #335), or []. Standalone: dkd's own parse of the rows and the
    ledger's recorded outcomes — no dkify import — with dkify's reading: a ticked row or a
    latest record of `done` has landed; a deferred or blocked one has not."""
    from dkd.tasks import unmet_dependencies

    by_id = {t.task_id: t for t in tasks}
    if not (task_id in by_id and by_id[task_id].needs):
        return []
    latest = _latest_task_outcomes(repo_root, feature,
                                   ticked={t.task_id for t in tasks if t.done})
    landed = {tid for tid, outcome in latest.items() if outcome == "done"}
    unmet = unmet_dependencies(tasks, task_id, landed=landed, latest=latest)
    if not unmet:
        return []
    deps = ", ".join(f"{dep} ({why})" for dep, why in unmet)
    lines = [f"{task_id} needs {deps}, which has not landed; its worktree would be cut "
             "from a HEAD without that work."]
    for dep, why in unmet:
        if why == "awaiting_merge":
            # Running it is the refused command: its lane finished and waits to merge.
            lines.append(f"Merge {dep}'s swarm lane, or adopt it: dkify implement recover "
                         f"<swarm run> --adopt-commit {dep}")
            continue
        lines.append(f"Land it first: dkify implement run --task {dep} --rerun"
                     if why in ("deferred", "blocked") else f"Land it first: dkd run {dep}")
    lines.append("If its work is already on this branch: `dkify implement recover <run> "
                 "--adopt-commit <task>` records it, or tick its row in tasks.md.")
    return lines


def _reconcile_landed(repo_root: Path, feature: str) -> list[str]:
    """Tick rows whose work already landed, before anything is planned.

    A hard crash (SIGKILL, power) between a wave's merge-backs and its bookkeeping
    commit leaves merged tasks unticked, and the next walk would dispatch them again on
    top of their own work. For every unticked row whose LATEST ledger run is `done` with
    a `commit_sha` that is an ancestor of HEAD, the row is ticked in MAIN in one
    pathspec-only commit. Returns the ticked ids. A dirty tasks.md is left alone, as the
    serial path refuses to tick one.
    """
    try:
        from dkify import attribution
        from dkify.ledger import Ledger
        from dkify.pipeline import gitops
        from dkify.pipeline.implement import mark_done, pending_tasks
    except ImportError:
        return []
    from dkd.git.worktree import _run as _git

    pending = {tid for tid, _row in pending_tasks(repo_root, feature)}
    if not pending:
        return []
    ledger = Ledger(repo_root)
    latest: dict[str, dict] = {}
    for row in ledger.index():  # ordered oldest -> newest
        tid = str(row.get("task_id") or "")
        if (row.get("feature") == feature and tid in pending
                and row.get("kind") in ("task", "worker")):
            latest[tid] = row
    landed = []
    for tid, row in sorted(latest.items()):
        if row.get("outcome") != "done":
            continue
        sha = (ledger.load(row["run_id"]) or {}).get("commit_sha")
        if sha and _git(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                        cwd=repo_root).returncode == 0:
            landed.append(tid)
    if not landed:
        return []
    if _tasks_md_dirty(repo_root, feature):
        err_console.print(
            f"[yellow]warn:[/yellow] {', '.join(landed)} already landed but tasks.md has "
            "uncommitted changes; not ticking them. Commit or discard tasks.md and re-run.")
        return []
    from dkify.graph import build_graph, load_graph, save_graph, staleness

    graph = load_graph(repo_root)
    fresh = graph is not None and not staleness(repo_root, graph)
    for tid in landed:
        mark_done(repo_root, feature, tid)
    paths = [f".dk/specs/{feature}/tasks.md"]
    if fresh:
        # The plan is read from the graph, which a tick makes stale: rebuild it so the
        # reconciled rows drop out of the waves, and commit it too if it is tracked.
        written = save_graph(repo_root, build_graph(repo_root))
        rel = written.relative_to(repo_root).as_posix()
        if _git(["git", "ls-files", "--error-unmatch", rel], cwd=repo_root).returncode == 0:
            paths.append(rel)
    try:
        gitops.commit(
            repo_root,
            f"dkd: {feature} reconcile landed tasks ({', '.join(landed)})\n\n"
            + attribution.trailer(repo_root),
            author=attribution.identity(repo_root),
            paths=paths,
        )
    except gitops.GitError as exc:
        err_console.print(f"[yellow]warn:[/yellow] could not commit reconciled ticks: "
                          f"{_escape_markup(str(exc))}")
    console.print(f"  [dim]reconciled already-landed task(s): {', '.join(landed)}[/dim]")
    return landed


def _commit_wave_bookkeeping(
    repo_root: Path, feature: str, merged: list[str], *, tick: bool = True
) -> None:
    """Once per wave, AFTER its merge-backs: tick the merged rows and commit them with the
    blockers the wave recorded, in ONE pathspec-only commit in MAIN. Call under
    `_MERGE_LOCK`.

    Ticks happen here, not inside the task commits: every task of a wave branches from
    the same tip, so adjacent ticks conflicted under any merge or rebase. Blockers land in
    main's blockers.md during the wave (never a worktree); committing them here keeps main
    clean for the next `dkd run` and lets the next wave, which branches from the committed
    tip, see them. `--only` + pathspec leaves any unrelated staged change of the user's
    staged and out of the commit.
    """
    try:
        from dkify import attribution
        from dkify.pipeline import gitops
        from dkify.pipeline.implement import mark_done
    except ImportError:
        return
    tasks_md = f".dk/specs/{feature}/tasks.md"
    memory = f".dk/specs/{feature}/memory/blockers.md"
    if tick:
        for task_id in merged:
            mark_done(repo_root, feature, task_id)
    elif merged:
        # tasks.md was dirty when the wave began: the serial path refuses to tick into a
        # user-edited tasks.md, and so does this. The next walk's reconciliation ticks
        # these once tasks.md is committed or discarded.
        err_console.print(
            f"[yellow]warn:[/yellow] tasks.md had uncommitted changes; not ticking "
            f"{', '.join(merged)}. Their work is merged; re-run after committing tasks.md.")
    paths = [p for p in ((tasks_md,) if tick else ()) + (memory,) if (repo_root / p).exists()]
    if not paths:
        return
    what = ", ".join(merged) if merged else "no merges"
    try:
        gitops.commit(
            repo_root,
            f"dkd: {feature} wave bookkeeping ({what})\n\n" + attribution.trailer(repo_root),
            author=attribution.identity(repo_root),
            paths=paths,
        )
    except gitops.GitError as exc:
        err_console.print(f"[yellow]warn:[/yellow] could not commit wave bookkeeping: "
                          f"{_escape_markup(str(exc))}")


def _walk_feature(
    *,
    repo_root: Path,
    config: DistributorConfig,
    feature: str,
    tasks: list[Task],
    parallel: int,
    allow_self_review: bool,
    no_commit: bool,
    dry_run: bool,
    budget=None,
    esc_kwargs: dict | None = None,
) -> None:
    """Walk tasks.md respecting phase order and [P] markers.

    Sequential tasks run in-place; parallel waves spawn one git worktree per
    task, fan out across a thread pool, then fast-forward-merge back to the
    parent branch under a serialization lock.
    """
    capped = min(parallel, config.policy.max_parallel)
    if capped < parallel:
        console.print(
            f"[yellow]warn:[/yellow] --parallel={parallel} > policy.max_parallel="
            f"{config.policy.max_parallel}; capping at {capped}"
        )
    from dkify.pipeline.swarm import plan_waves as graph_waves
    if not dry_run:
        # A hard kill (SIGKILL, power) between a wave's `create_worktree` and its own
        # cleanup leaves a `dkd/wt/*` worktree registered with no one left to finish it
        # (DK-OS-v3's T020) — swept before anything else at walk start, while nothing of
        # THIS process's own is registered yet, so anything found here predates it.
        prune_orphan_task_worktrees(repo_root)
        # Already-landed work (a crash between merge-back and bookkeeping) is ticked
        # BEFORE the graph is asked for waves, so it is never dispatched again.
        _reconcile_landed(repo_root, feature)
    by_id = {t.task_id: t for t in tasks}
    try:
        planned = graph_waves(repo_root, feature=feature, max_workers=capped)
    except RuntimeError as exc:
        # `plan_waves` raises for a stale graph, no graph, a cycle, or an invalid graph —
        # all operator-actionable, none a reason to dump a Rich traceback (DK-OS item 19).
        console.print(f"[red]error:[/red] {_escape_markup(str(exc))}")
        raise typer.Exit(1)
    unknown = sorted({i for ids in planned for i in ids if i not in by_id})
    if unknown:
        # The graph is planned by the dkify ENGINE; the rows by THIS vendored parser. An
        # engine newer than this copy of dkd plans rows it never produced (⏳ and
        # indented rows, say). Indexing `by_id` with one was a raw KeyError (#300).
        console.print(
            f"[red]error:[/red] the graph plans {_escape_markup(', '.join(unknown))}, which "
            "this vendored dkd does not read in tasks.md — it is older than the dkify "
            "engine. Run `dkify upgrade` to update it, then retry."
        )
        raise typer.Exit(1)
    waves = [Wave(phase_label=by_id[ids[0]].phase_label,
                  tasks=tuple(by_id[i] for i in ids), parallel=len(ids) > 1)
             for ids in planned]
    runs_dir = repo_root / ".dk" / "telemetry" / "runs"
    principles = repo_root / ".dk" / "memory" / "principles.md"

    if dry_run:
        for w in waves:
            kind = "PAR" if w.parallel else "SEQ"
            ids = ", ".join(t.task_id for t in w.tasks)
            console.print(f"  {kind}  {_escape_markup(w.phase_label)}  → {ids}")
        return

    halted = False
    setup = _load_worktree_setup(repo_root)
    for wave in waves:
        if halted:
            break
        if not wave.parallel:
            t = wave.tasks[0]
            if setup is not None:
                # #424: in place, the setup runs ONCE per walk, before its first in-place
                # task — the checkout, and what the setup built in it, persist between them.
                failed = _inplace_setup(repo_root, setup, task=t, feature=feature,
                                        runs_dir=runs_dir)
                setup = None
                if failed is not None:
                    if not no_commit:
                        _commit_inplace_blockers(repo_root, feature, t.task_id)
                    console.print(f"[red]wave halted on {t.task_id}: {failed.outcome}[/red]")
                    halted = True
                    break
            res = _run_one_inplace(
                t,
                repo_root=repo_root,
                config=config,
                feature=feature,
                runs_dir=runs_dir,
                principles=principles,
                allow_self_review=allow_self_review,
                no_commit=no_commit,
                budget=budget,
                **({"esc_kwargs": esc_kwargs} if esc_kwargs else {}),
            )
            if res.outcome != "done":
                console.print(f"[red]wave halted on {t.task_id}: {res.outcome}[/red]")
                halted = True
        else:
            results = _run_wave_parallel(
                wave,
                repo_root=repo_root,
                config=config,
                feature=feature,
                runs_dir=runs_dir,
                principles=principles,
                allow_self_review=allow_self_review,
                no_commit=no_commit,
                budget=budget,
                **({"esc_kwargs": esc_kwargs} if esc_kwargs else {}),
            )
            if any(r.outcome != "done" for r in results):
                halted = True
                bad = [r for r in results if r.outcome != "done"]
                console.print(
                    "[red]wave halted on:"
                    + "; ".join(f"{r.run.task_id}={r.outcome}" for r in bad)
                    + "[/red]"
                )

    msg = "[green]feature walk complete[/green]" if not halted else "[red]feature walk halted[/red]"
    console.print(msg)
    if halted:
        raise typer.Exit(1)


def _commit_inplace_blockers(repo_root: Path, feature: str, task_id: str) -> None:
    """After an in-place run (`dkd run --task`, a sequential wave), commit the blockers it
    recorded in main, pathspec-only, like the wave path does. Without this a rejection left
    blockers.md modified and the next walk refused with "working tree has uncommitted
    changes". A no-op when blockers.md is unchanged or dkify isn't importable."""
    try:
        from dkify import attribution
        from dkify.pipeline import gitops
    except ImportError:
        return
    memory = f".dk/specs/{feature}/memory/blockers.md"
    if not (repo_root / memory).exists():
        return
    from dkd.git.worktree import _run as _git

    with _MERGE_LOCK:
        if not _git(["git", "status", "--porcelain", "--", memory], cwd=repo_root).stdout.strip():
            return
        try:
            gitops.commit(
                repo_root,
                f"dkd: {feature} blockers ({task_id})\n\n" + attribution.trailer(repo_root),
                author=attribution.identity(repo_root),
                paths=[memory],
            )
        except Exception as exc:  # bookkeeping must never fail the run it describes
            err_console.print(f"[yellow]warn:[/yellow] could not commit {memory}: "
                              f"{_escape_markup(str(exc))}")


def _load_worktree_setup(repo_root: Path):
    """`execution.worktree_setup` from `.dk/config.yaml` (#424), or None when it is not
    set. Only a MISSING file means no setup: one that cannot be read or parsed, or is not
    a mapping, is a usage error like a malformed value, refused before anything runs —
    skipping the setup silently would fail the gates as if the task were at fault."""
    import yaml

    from dkd.worktree_setup import settings

    path = repo_root / ".dk" / "config.yaml"

    def refuse(problem: str, exc: Exception | None = None):
        console.print(f"[red]error:[/red] .dk/config.yaml: {_escape_markup(problem)}")
        raise typer.Exit(2) from exc

    if not path.exists():
        return None
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        refuse(f"cannot be read, so execution.worktree_setup is unknown: {exc}", exc)
    if raw is not None and not isinstance(raw, dict):
        refuse(f"must be a mapping, got {type(raw).__name__}")
    try:
        return settings((raw or {}).get("execution"))
    except ValueError as exc:
        refuse(str(exc), exc)


def _run_worktree_setup(where: Path, setup, *, runs_dir: Path, log_id: str, task_id: str,
                        in_place: bool = False):
    """Run the setup in `where` with the scrubbed project env, logged to `log_id`'s
    transcript. `in_place`: `where` is the user's own checkout, restored if the setup
    fails. Standalone: nothing on this path imports dkify."""
    from dkd.envscrub import project_env
    from dkd.telemetry.recorder import open_recorder
    from dkd.worktree_setup import run_setup

    result = run_setup(where, setup, env=project_env(), in_place=in_place)
    with open_recorder(runs_dir, log_id) as rec:
        rec.event("worktree_setup", task_id=task_id, worktree=str(where), **result.event())
    return result


def _setup_failed(repo_root: Path, result, *, task: Task, feature: str, runs_dir: Path,
                  log_id: str, where: Path, branch: str | None) -> tuple[ExecuteResult, str | None]:
    """A failed worktree setup as the task's ENVIRONMENT failure (#424, the #405 path): a
    `worktree_setup` blocker, no agent, no escalation. Returns the result the wave reports
    (`failed`, never retried) and the dkify ledger row that records it, when the engine
    is importable to write one."""
    from dkd.agent.executor import ExecuteResult
    from dkd import retry_policy
    from dkd.telemetry.schema import ModelRef, Run, TokenUsage, utc_now

    env = retry_policy.worktree_setup_failure(
        result.reason or "the worktree setup failed",
        result.output if result.failed_command else "")
    blocker = env.blocker(task.task_id)
    ledger_id = None
    try:
        from dkify.pipeline.worktree_setup import record_failure
    except ImportError:
        record_failure = None
    if record_failure is not None:
        ledger_id = record_failure(repo_root, result, agent="dkd", feature=feature,
                                   task_id=task.task_id, parent_run_id=None, worktree=where,
                                   branch=branch, kind="task").run_id
    now = utc_now()
    run = Run(run_id=ledger_id or log_id, task_id=task.task_id, feature=feature,
              model=ModelRef(alias="", id="", provider=""), started_at=now, ended_at=now,
              turns=0, tool_calls=[], tokens=TokenUsage(), files_touched=[], gates=[],
              outcome="failed", task_kind=task.kind, error=blocker)  # type: ignore[arg-type]
    from dkd.telemetry.recorder import open_recorder
    with open_recorder(runs_dir, run.run_id) as rec:
        rec.write_summary(run)
    console.print(f"    [red]{task.task_id}[/red] {_escape_markup(blocker)}")
    decision = RouteDecision(task_id=task.task_id, alias="", predicate="worktree_setup",  # type: ignore[arg-type]
                             matched_value=None,
                             explanation="the worktree setup failed; no model ran")
    return ExecuteResult(run_id=run.run_id, run=run, outcome="failed",  # type: ignore[arg-type]
                         commit_sha=None, impl_decision=decision,
                         reviewer_decision=decision), ledger_id


def _inplace_setup(repo_root: Path, setup, *, task: Task, feature: str,
                   runs_dir: Path) -> ExecuteResult | None:
    """Run the setup in the checkout itself, before an in-place run's first task. None
    when it succeeded; else the environment failure, recorded against `task`."""
    from dkd.telemetry.schema import make_run_id

    log_id = make_run_id(task.task_id, "setup")
    prepared = _run_worktree_setup(repo_root, setup, runs_dir=runs_dir, log_id=log_id,
                                   task_id=task.task_id, in_place=True)
    if prepared.ok:
        return None
    res, _ledger_id = _setup_failed(repo_root, prepared, task=task, feature=feature,
                                    runs_dir=runs_dir, log_id=log_id, where=repo_root,
                                    branch=None)
    return res


def _run_one_inplace(
    task: Task,
    *,
    repo_root: Path,
    config: DistributorConfig,
    feature: str,
    runs_dir: Path,
    principles: Path,
    allow_self_review: bool,
    no_commit: bool,
    budget=None,
    esc_kwargs: dict | None = None,
) -> ExecuteResult:
    from dkd.escalation import run_with_escalation
    # Lazy AND import-error-tolerant: `run_with_escalation` is `dkd.escalation`'s own
    # module attribute, easily monkeypatched in a test that never touches dkify (see
    # test_escalation_moves_up.py) — this must not turn "dkify isn't installed" into a
    # hard failure for a caller who was never going to need it either.
    try:
        from dkify.pipeline.gates import GateConfigError
    except ImportError:
        GateConfigError = ()  # type: ignore[assignment]  # matches nothing; see above

    try:
        esc = run_with_escalation(
            task=task,
            config=config,
            repo_root=repo_root,
            runs_dir=runs_dir,
            feature=feature,
            allow_self_review=allow_self_review,
            do_commit=not no_commit,
            principles_path=principles,
            budget=budget,
            **(esc_kwargs or {}),
        )
    except GateConfigError as exc:
        console.print(f"[red]error:[/red] {_escape_markup(str(exc))}")
        raise typer.Exit(2) from exc
    res = esc.final
    if not no_commit:
        _commit_inplace_blockers(repo_root, feature, task.task_id)
    sigil = "[green]✓[/green]" if res.outcome == "done" else "[red]✗[/red]"
    console.print(f"  {sigil} {task.task_id} {res.outcome}  {res.commit_sha or ''}")
    _print_untouched_declared(res)
    if esc.exhausted and esc.stopped_reason:
        console.print(f"    {_escape_markup(esc.stopped_reason)}")
    return res


def _stop_agents() -> None:
    """Stop every agent the engine is running for this process's worker threads.

    dkify #349 fix round 1: `run_headless` starts each agent CLI in its own session, so
    the terminal's Ctrl-C reaches only this process, and only its main thread. Without
    this, a worker's agent runs to completion while the pool's shutdown-wait blocks on it.
    The registry lives in the engine (`dkify.runtime.agent_process`), the same module
    `run_headless` spawns through, so every agent dkd starts that way is in it. Absent
    engine (a test that never reaches real execution): nothing to stop.
    """
    try:
        from dkify.runtime.agent_process import terminate_all
    except ImportError:
        return
    terminate_all()


def _allow_agents() -> None:
    """Undo `_stop_agents`' refusal of new agents once the wave has unwound."""
    try:
        from dkify.runtime.agent_process import release
    except ImportError:
        return
    release()


def _run_wave_parallel(
    wave: Wave,
    *,
    repo_root: Path,
    config: DistributorConfig,
    feature: str,
    runs_dir: Path,
    principles: Path,
    allow_self_review: bool,
    no_commit: bool,
    budget=None,
    cancel: threading.Event | None = None,
    esc_kwargs: dict | None = None,
) -> list[ExecuteResult]:
    """Per-task git worktree + parallel execution + serialized merge-back."""
    from dkd.telemetry.schema import make_run_id

    def _preserve(wt, run_id: str, *, ledger_id: str | None = None,
                  task_id: str | None = None) -> None:
        """Commit the attempt onto its branch, keep the worktree valid, and point the
        main ledger at it (see `preserve_rejected`, `record_retained`). `ledger_id` is
        the ledger row to point, when it differs from `run_id` (the directory key)."""
        from dkd.agent.executor import record_retained

        kept = preserve_rejected(repo_root, wt, run_id)
        record_retained(repo_root, ledger_id or run_id, worktree=kept, branch=wt.branch,
                        task_id=task_id)
        console.print(f"    [dim]work preserved: {_escape_markup(str(kept))} "
                      f"({_escape_markup(wt.branch)})[/dim]")

    def _abandon(wt, run_id: str) -> None:
        """The wave was interrupted before this task could merge (dkify #312 fix round
        2): a worker thread never gets its OWN KeyboardInterrupt — only the main thread
        does — so it has no way to notice a Ctrl-C except by checking `cancel` itself,
        which it must do before ever touching `_MERGE_LOCK` for a real merge. Triage
        exactly like a rejected attempt: preserve real work (`preserve_rejected`, via
        `_preserve`), or discard an empty one (`discard_worktree`) along with its
        throwaway branch. Must be called under `_MERGE_LOCK`."""
        if worktree_has_changes(wt):
            _preserve(wt, run_id)
        else:
            discard_worktree(repo_root, wt)
            console.print(
                f"    [dim]interrupted, no changes: discarded {_escape_markup(wt.branch)}"
                "[/dim]"
            )

    merged: list[str] = []  # appended under _MERGE_LOCK

    # Set from the main thread the MOMENT a Ctrl-C interrupts it (see the `except
    # KeyboardInterrupt` wrapping the `as_completed` loop below, still INSIDE the thread
    # pool's `with`). A worker whose agent is still running when that happens is never
    # itself interrupted — only the main thread receives SIGINT — so instead of racing a
    # merge against a wave that is already tearing down, each worker checks this itself,
    # right before its own merge-back, and backs off to `_abandon` if it is set. Setting
    # it here — before the pool's own shutdown-wait, not after — is what makes a SINGLE
    # Ctrl-C enough: every worker still running at that point will see it set by the time
    # it reaches its own check, because the pool's `__exit__` waits for all of them before
    # this function can go on to anything else (round 2 set this too late, only after that
    # wait already returned — see the OUTER `except KeyboardInterrupt` below, kept as a
    # backstop for an interrupt landing during the wait itself rather than the loop).
    # Injectable so a test can flip it deterministically instead of racing a real signal.
    cancel = cancel if cancel is not None else threading.Event()
    tick = not _tasks_md_dirty(repo_root, feature)
    setup = _load_worktree_setup(repo_root)

    def _per_task(task: Task) -> ExecuteResult:
        # A placeholder for the branch and directory: the executor makes its own run id
        # and records it in the worktree's admin dir (`record_worktree_run_id`).
        run_id = make_run_id(task.task_id, "wt")
        wt = create_worktree(repo_root, run_id=run_id, task_id=task.task_id)
        try:
            if setup is not None:
                # #424: the project's gitignored build outputs, before the agent starts.
                # Logged under the worktree's own id (its branch is `dkd/wt/<run_id>`).
                prepared = _run_worktree_setup(wt.path, setup, runs_dir=runs_dir,
                                               log_id=run_id, task_id=task.task_id)
                if not prepared.ok:
                    res, ledger_id = _setup_failed(
                        repo_root, prepared, task=task, feature=feature, runs_dir=runs_dir,
                        log_id=run_id, where=wt.path, branch=wt.branch)
                    _preserve(wt, run_id, ledger_id=ledger_id, task_id=task.task_id)
                    return res
            from dkd.escalation import run_with_escalation
            esc = run_with_escalation(
                task=task,
                config=config,
                repo_root=wt.path,
                runs_dir=runs_dir,
                feature=feature,
                allow_self_review=allow_self_review,
                do_commit=not no_commit,
                principles_path=principles,
                budget=budget,
                gate_root=repo_root,
                **(esc_kwargs or {}),
            )
            res = esc.final
            if esc.exhausted and esc.stopped_reason:
                console.print(f"    {task.task_id} {_escape_markup(esc.stopped_reason)}")
            if res.outcome == "done" and res.commit_sha:
                # Serialize merges so commits land in completion order. Rebase in the
                # task's worktree, then fast-forward main (see merge_back).
                with _MERGE_LOCK:
                    if cancel.is_set():
                        _abandon(wt, res.run_id)
                        return res
                    try:
                        from dkd.agent.executor import ExecuteResult, clear_retained, rewrite_commit_sha
                        landed = merge_back(
                            repo_root, wt, owned=(f".dk/specs/{feature}/tasks.md",))
                        remove_worktree(repo_root, wt, force=True)
                        clear_retained(repo_root, res.run_id)
                        if landed and landed != res.commit_sha:
                            rewrite_commit_sha(repo_root, runs_dir, res.run_id, landed)
                            res = replace(res, commit_sha=landed,
                                          run=replace(res.run, commit_sha=landed))
                        merged.append(task.task_id)
                    except RuntimeError as exc:
                        console.print(f"    [red]{task.task_id} merge-back:[/red] "
                                      f"{_escape_markup(str(exc))}")
                        # Conflict on merge — preserve worktree for forensics.
                        _preserve(wt, res.run_id)
                        # Demote to "conflict" so the wave halt path catches it.
                        return ExecuteResult(
                            run_id=res.run_id,
                            run=res.run,
                            outcome="conflict",
                            commit_sha=None,
                            impl_decision=res.impl_decision,
                            reviewer_decision=res.reviewer_decision,
                        )
            elif (res.outcome == "done" and not res.commit_sha and not no_commit
                  and config.policy.auto_commit):
                # An approved `done` the engine had nothing to commit for: a row already
                # satisfied (dkify #310) or an `[intent:verify]` row. Lanes never tick, so
                # there is nothing to merge back; the verdict is the landing. Tick it with
                # the wave's merged rows and drop the empty worktree.
                with _MERGE_LOCK:
                    if cancel.is_set():
                        _abandon(wt, res.run_id)
                        return res
                    from dkd.agent.executor import clear_retained
                    remove_worktree(repo_root, wt, force=True)
                    clear_retained(repo_root, res.run_id)
                    merged.append(task.task_id)
            else:
                # Preserve deferred, failed and uncommitted work for recovery.
                _preserve(wt, res.run_id)
            return res
        except Exception:
            # The placeholder names no ledger row; the executor's real run id does, or
            # — if it never got that far — the task id, which `recover` can list.
            key, ledger_id, task_id = ledger_ids(wt.path, run_id)
            _preserve(wt, key, ledger_id=ledger_id, task_id=task_id or task.task_id)
            raise

    # Same import-error tolerance as `_run_one_inplace`: `_per_task` calls
    # `dkd.escalation.run_with_escalation`, which a test can monkeypatch away from dkify
    # entirely (see test_escalation_moves_up.py) — importing dkify here unconditionally
    # would demand it of a caller who was never going to reach real execution.
    try:
        from dkify.pipeline.gates import GateConfigError
    except ImportError:
        GateConfigError = ()  # type: ignore[assignment]  # matches nothing; see above

    results: list[ExecuteResult] = []
    drained = False
    try:
        ex = ThreadPoolExecutor(max_workers=len(wave.tasks))
        try:
            futs = {ex.submit(_per_task, t): t for t in wave.tasks}
            try:
                for fut in as_completed(futs):
                    try:
                        res = fut.result()
                    except GateConfigError as exc:
                        console.print(f"[red]error:[/red] {_escape_markup(str(exc))}")
                        raise typer.Exit(2) from exc
                    sigil = "[green]✓[/green]" if res.outcome == "done" else "[red]✗[/red]"
                    console.print(
                        f"  {sigil} {res.run.task_id} {res.outcome} (worktree)  "
                        f"{res.commit_sha or ''}"
                    )
                    _print_untouched_declared(res)
                    results.append(res)
            except KeyboardInterrupt:
                # Set NOW, still inside the pool's `with` and before its shutdown-wait —
                # see `cancel` above for why that ordering is what makes one Ctrl-C
                # enough. `pending` excludes whatever `results` already collected.
                cancel.set()
                pending = sum(1 for f in futs if not f.done())
                console.print(
                    f"[yellow]interrupted:[/yellow] stopping {pending} in-flight "
                    "task(s)' agents; each then abandons…"
                )
                _stop_agents()
                raise  # does not swallow the interrupt
        finally:
            # A second Ctrl-C that aborts this wait escapes before `drained` is set, so the
            # start-block below stays up: a worker still queued or escalating cannot start
            # an agent the stop refused (#349, Bugbot).
            ex.shutdown(wait=True)
            drained = True
    except KeyboardInterrupt:
        # Backstop for an interrupt landing during the pool's OWN shutdown-wait (a
        # SECOND Ctrl-C, after the loop above already set `cancel` and re-raised) rather
        # than while genuinely waiting on `as_completed` — harmless to set twice.
        cancel.set()
        _stop_agents()
        raise
    finally:
        if drained:
            _allow_agents()
        # ALWAYS, for whatever merged: after every merge-back of the wave and before the
        # next wave — including when a task raised, a GateConfigError became Exit(2), or
        # Ctrl-C arrived (the pool's exit waits for running tasks first). A hard crash is
        # covered by `prune_orphan_task_worktrees`/`_reconcile_landed` at the next walk's
        # start.
        #
        # This flush is itself interruptible — the ThreadPoolExecutor's own shutdown wait
        # can be cut short by a SECOND Ctrl-C, which is exactly how #312 happened: one
        # SIGINT for dkd, one forwarded through the process group, the second landing here
        # mid-commit and leaving a merged task unticked. So the main thread ignores SIGINT
        # for the whole flush — before printing anything, so the message itself can't be
        # cut off either — and restores the previous handler afterwards, whatever happens
        # inside. Worker threads never touch signal handlers (only the main thread may),
        # hence the guard. The message only makes sense once `cancel` says this wave was
        # actually interrupted; printing it after every ordinary wave would cry wolf.
        on_main_thread = threading.current_thread() is threading.main_thread()
        prev_handler = None
        if on_main_thread:
            prev_handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
            if cancel.is_set():
                console.print(
                    "[dim]finishing bookkeeping… (Ctrl-C again after this completes)[/dim]"
                )
        try:
            with _MERGE_LOCK:
                _commit_wave_bookkeeping(repo_root, feature, merged, tick=tick)
        finally:
            if on_main_thread:
                signal.signal(signal.SIGINT, prev_handler)
    return results


def _replace_marker(task: Task, alias: str) -> Task:
    """Return a copy of `task` with `model_marker=alias`. `replace`, not a hand-listed
    `Task(...)` rebuild, so fields added to Task later (model_recommendation, kind_source)
    survive the copy — see `dkd.escalation._replace_marker`, the same fix for the same bug."""
    return replace(task, model_marker=alias)


def _persists(c) -> bool:
    """Whether allocate writes this row to tasks.routing.json (`Classification.persisted`):
    a rule match, or a Jev kind the regex would not reproduce. A bare kind-route fallback is
    not — the router reaches it through routes.by_task_kind — so it is never shown as "write"."""
    return bool(c.would_modify and getattr(c, "persisted", getattr(c, "from_rule", True)))


@app.command("allocate")
def cmd_allocate(
    feature: Annotated[str, typer.Argument(help="Feature dir name under .dk/specs/")],
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Refresh recommendations; explicit model pins stay unchanged"),
    ] = False,
    json_out: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Classify tasks and write tasks.routing.json recommendations (idempotent)."""
    from dkd.allocator import allocate_feature

    repo_root = _repo_root()
    config = _load_config_and_env(repo_root)
    tasks_path = repo_root / ".dk" / "specs" / feature / "tasks.md"
    if not tasks_path.is_file():
        console.print(f"[red]error:[/red] no tasks.md at {tasks_path}")
        raise typer.Exit(2)

    notes: list[str] = []
    classifications, modified = allocate_feature(
        tasks_path, config, feature=feature, force=force, dry_run=dry_run,
        repo_root=repo_root, notes=notes,
    )

    if json_out:
        payload = {
            "feature": feature,
            "proposals": [
                {
                    "task_id": c.task_id,
                    "kind": c.kind,
                    "kind_source": c.kind_source,
                    "kind_confidence": c.kind_confidence,
                    "complexity": c.complexity,
                    "risk": c.risk,
                    "proposed_alias": c.proposed_alias,
                    "fallback": getattr(c, "fallback", None),
                    "reason": c.reason,
                    "would_modify": _persists(c),
                    "existing_marker": c.existing_marker,
                }
                for c in classifications
            ],
            "summary": {
                "total": len(classifications),
                "would_modify": sum(1 for c in classifications if _persists(c)),
                "preserved": sum(1 for c in classifications if c.existing_marker is not None),
                "skipped_unclassifiable": sum(
                    1 for c in classifications if c.proposed_alias is None
                ),
            },
            "notes": notes,
        }
        _emit_json(payload)
        if not dry_run and modified == 0 and not force:
            return
        return

    table = Table(title=f"dkd allocate {feature}{' (dry-run)' if dry_run else ''}")
    table.add_column("task")
    table.add_column("kind")
    table.add_column("cplx")
    table.add_column("risk")
    table.add_column("propose")
    table.add_column("fallback")
    table.add_column("reason", overflow="fold")
    for c in classifications:
        if _persists(c):
            sigil = "[yellow]write[/yellow]"
        elif c.would_modify:
            sigil = "[dim]by kind[/dim]"  # routed via routes.by_task_kind; nothing persisted
        else:
            sigil = "[dim]keep[/dim]"
        if c.proposed_alias is None:
            sigil = "[red]skip[/red]"
        kind = c.kind if c.kind_source == "regex" else f"{c.kind} ({c.kind_source})"
        table.add_row(
            c.task_id,
            kind,
            c.complexity,
            c.risk,
            f"{c.proposed_alias or '—'} {sigil}",
            getattr(c, "fallback", None) or "—",
            c.reason,
        )
    console.print(table)
    for note in notes:
        console.print(f"[dim]{_escape_markup(note)}[/dim]")
    if dry_run:
        console.print("[yellow](dry-run)[/yellow] no file changes")
    else:
        console.print(f"[green]wrote {modified} recommendations[/green]")


@app.command("bench")
def cmd_bench(
    suite_path: Annotated[
        Path | None,
        typer.Option("--suite-path", help="Override path to bench cases dir."),
    ] = None,
    suite_kind: Annotated[
        str, typer.Option("--suite", help="`quick` (first 2 cases) or `full`.")
    ] = "full",
    models: Annotated[
        str | None,
        typer.Option("--models", help="Comma-separated alias list. Default: implementers."),
    ] = None,
) -> None:
    """Run the bench suite for each requested model and emit matrix.md / matrix.json."""
    from datetime import datetime

    from dkd.bench.matrix import write_matrix
    from dkd.bench.runner import run_case
    from dkd.bench.suite import load_suite

    repo_root = _repo_root()
    config = _load_config_and_env(repo_root)
    budget = None
    if not dry_run:
        from dkd.budget import Budget
        from dkd.score import load_default_prices
        budget = Budget(config.policy.budget_usd_per_run, load_default_prices(repo_root))
    suite_dir = suite_path or (repo_root / ".dk" / "bench" / "cases")
    cases = load_suite(suite_dir)
    if suite_kind == "quick":
        cases = cases[:2]
    if not cases:
        console.print(f"[red]error:[/red] no bench cases found under {suite_dir}")
        raise typer.Exit(2)

    if models:
        alias_list = [m.strip() for m in models.split(",") if m.strip()]
    else:
        alias_list = [
            a
            for a in config.registry.aliases()
            if "review" not in config.registry.get(a).tags
            and "judge" not in config.registry.get(a).tags
        ]
    for a in alias_list:
        config.registry.get(a)  # validate
    model_objs = [config.registry.get(a) for a in alias_list]

    ts = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    bench_root = repo_root / ".dk" / "telemetry" / "bench" / ts
    runs_subdir = bench_root / "transcripts"
    cells = []
    total = len(cases) * len(model_objs)
    i = 0
    for m in model_objs:
        for c in cases:
            i += 1
            console.print(f"  [{i}/{total}] {m.alias} x {c.id} ...")
            cell = run_case(
                case=c,
                model=m,
                config=config,
                bench_root=bench_root,
                runs_subdir=runs_subdir,
                budget=budget,
            )
            console.print(f"        → {cell.outcome} ({cell.latency_s:.1f}s)")
            cells.append(cell)

    md_path, json_path = write_matrix(bench_root, cells)
    console.print(f"[green]wrote[/green] {_escape_markup(str(md_path))}")
    console.print(f"[green]wrote[/green] {_escape_markup(str(json_path))}")


@app.command("score")
def cmd_score(
    by: Annotated[
        str,
        typer.Option("--by", help="alias | kind | both (groups output)"),
    ] = "both",
    since: Annotated[
        str | None,
        typer.Option("--since", help="ISO date or datetime; older runs ignored"),
    ] = None,
    json_out: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Per-(alias, kind) leaderboard consumed by hybrid routing."""
    from datetime import datetime

    from dkd.score import build_table, load_default_prices

    repo_root = _repo_root()
    _config_and_env = _load_config_and_env(repo_root)  # validates yaml loads cleanly
    runs_dir = repo_root / ".dk" / "telemetry" / "runs"
    specs_dir = repo_root / ".dk" / "specs"

    cutoff = None
    if since:
        try:
            cutoff = datetime.fromisoformat(since)
        except ValueError:
            console.print(f"[red]error:[/red] could not parse --since={since!r}")
            raise typer.Exit(2) from None

    prices = load_default_prices(repo_root)
    table = build_table(runs_dir, specs_dir, since=cutoff, prices=prices)
    rows = sorted(table.values(), key=lambda r: (r.alias, r.kind))

    if json_out:
        payload = [
            {
                "alias": r.alias,
                "kind": r.kind,
                "n": r.n,
                "pass_rate": round(r.pass_rate, 4),
                "mean_cost_usd": (
                    round(r.mean_cost_usd, 6) if r.mean_cost_usd is not None else None
                ),
                "mean_latency_s": round(r.mean_latency_s, 2),
                "mean_review_score": (
                    round(r.mean_review_score, 2)
                    if r.mean_review_score is not None
                    else None
                ),
                "last_seen_at": r.last_seen_at,
            }
            for r in rows
        ]
        _emit_json(payload)
        return

    if not rows:
        console.print("[yellow]no telemetry yet — run some tasks first[/yellow]")
        return

    table_view = Table(title=f"dkd score (--by {by})")
    table_view.add_column("alias")
    table_view.add_column("kind")
    table_view.add_column("n", justify="right")
    table_view.add_column("pass", justify="right")
    table_view.add_column("mean_lat (s)", justify="right")
    table_view.add_column("$ mean", justify="right")
    table_view.add_column("rev", justify="right")
    for r in rows:
        cost = f"${r.mean_cost_usd:.4f}" if r.mean_cost_usd is not None else "—"
        rev = f"{r.mean_review_score:.2f}" if r.mean_review_score is not None else "—"
        table_view.add_row(
            f"`{r.alias}`",
            r.kind,
            str(r.n),
            f"{r.pass_rate * 100:.0f}%",
            f"{r.mean_latency_s:.1f}",
            cost,
            rev,
        )
    console.print(table_view)


@app.command("report")
def cmd_report(
    feature: Annotated[str | None, typer.Option("--feature", "-f")] = None,
    since: Annotated[
        str | None,
        typer.Option("--since", help="ISO date or datetime; runs ended before are dropped."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Override output path; default .dk/telemetry/leaderboard.md"),
    ] = None,
) -> None:
    """Aggregate .dk/telemetry/runs/*.json into a markdown leaderboard."""
    from datetime import datetime

    from dkd.score import load_default_prices
    from dkd.telemetry.report import write_leaderboard

    repo_root = _repo_root()
    config = _load_config_and_env(repo_root)
    runs_dir = repo_root / ".dk" / "telemetry" / "runs"
    out_path = out or (repo_root / ".dk" / "telemetry" / "leaderboard.md")
    # The same table the executor costs runs with: `.dk/prices.yaml`, falling back to the
    # vendored `.dk/distributor/prices.yaml`, which ships as an empty stub. Reading only the
    # stub left every `$ est` cell blank.
    prices = load_default_prices(repo_root)

    cutoff = None
    if since:
        try:
            cutoff = datetime.fromisoformat(since)
        except ValueError:
            console.print(f"[red]error:[/red] could not parse --since={since!r} as ISO datetime.")
            raise typer.Exit(2) from None

    if feature is not None:
        # Currently the recorder doesn't shard by feature; prefix-filter by reading.
        # This is left as a future refinement; for now we report across all features.
        console.print(
            "[yellow]note:[/yellow] --feature filter not yet honored in v1; "
            "reporting across all features."
        )

    known = set(config.registry.aliases())
    written = write_leaderboard(
        runs_dir,
        out_path,
        prices=prices,
        known_aliases=known,
        since=cutoff,
    )
    console.print(f"[green]wrote[/green] {_escape_markup(str(written))}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()


# `dkd gate`, `dkd review`, `dkd bench`, `dkd report` are added in later phases.
