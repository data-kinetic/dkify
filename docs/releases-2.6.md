# dkify 2.6.0

Built from the `release/2.x` branch, which starts at tag v2.5.1. **2.6.0 is the last 2.x release.** It contains fixes only: no default changes, and nothing changes on any wire contract (the local ledger gains two outcomes, below, which every export path sends as `cancelled`). Development continues on main, which becomes 3.0.

Every change below is a backport of a fix already merged on main, except for two 2.x-only fixes, which are marked as such. Some fixes on main depend on 3.0 work. Those were ported by hand, and each commit on `release/2.x` records what was carried and what was left out.

## Changes since 2.5.1

### Safety and data loss

- A rollback saves the attempt first. Before any rollback, the engine commits the task's work to `refs/dkify/attempts/<run_id>/<task>` through a temporary index. HEAD, the branch and the index do not move, protected paths are never included, and the D022 size limits apply. `dkify implement recover` lists and adopts a saved attempt, so a gate that fails for an environmental reason no longer destroys finished work. (#334)
- Gates, git hooks and agent shells no longer inherit the dkify engine's import paths. Under `dkify distributor run`, the engine's `sys.path` (stdlib included) leaked into every child through `PYTHONPATH`, so a project venv on another Python crashed with `SRE module mismatch`, and a same-version gate could import the engine's copy of a library. The engine's entries are now removed from `PYTHONPATH` and `MYPYPATH` for gates, the engine's own git calls, headless agent CLIs, and the vendored dkd's gates, `run_bash`, git calls and bench checks. The user's own entries are kept. The engine no longer exports the interpreter's stdlib at all. (2.x port of #294)
- `create-new-feature.sh` stops before writing anything when it can neither create nor switch to the feature branch (for example, because that branch is checked out in another worktree). It used to write the spec onto whatever branch was checked out. The new `--no-branch` flag keeps the spec on the current branch on purpose, and `/dk-specify` documents both. (#339)
- The vendored dkd serialises git worktree administration across a parallel wave's threads, so concurrent `worktree add`/`remove` no longer fail with `failed to read .git/worktrees/<id>/commondir`. (2.x port of #315)
- A squash-merged branch is recognised as merged by fleet health checks. Empty `git cherry` output no longer counts as merged. (#215)

### Implement

- A task's latest ledger record decides whether it has landed. Before this fix, a task with any deferred or blocked record counted as landed for good, and no command brought it back. (#331)
  - `dkify implement run --task T --rerun` re-attempts a deferred or blocked task. `--task T` alone on such a task now exits 2 and names `--rerun`; it used to skip the task silently.
  - `dkify implement recover --discard T --reason "<why>"` records a `discarded` outcome once the retained work is really gone. It is safe to retry, and it never re-opens a task that has a newer record. It also removes the task's saved attempt ref.
- `--keep-going` no longer launches a task whose `[needs:]` dependency did not land. The skipped task is recorded as `dependency_unmet`, which is neither landed nor held, so a plain resume picks it up once the dependency lands. The summary lists the skips, the retry order and the resume command. (#336)
- `dkify implement recover --adopt-commit` accepts a task id from the recover table, as well as a commit sha, and gives a clear error for anything else. (#318, partial)
- Every success status counts as success. A phase that reports `done_with_findings` no longer fails the pipeline at `dk-tasks`, and a resumed pipeline can be certified. (#228)
- `dkify swarm` really runs a wave's tasks in parallel, up to `--max-workers`. It used to run them one at a time. (#228)
- `--json` output is never styled. It stays valid JSON when `FORCE_COLOR` is set, and `graph waves --json` no longer loses its brackets. (#227)

### Upgrade and config

- `dkify upgrade --check` exits non-zero when a vendored-tree refresh or a settings merge is pending. It used to print "Up to date" and exit 0. CI that runs `upgrade --check` will fail once after installing 2.6.0, until `dkify upgrade` runs. That is the intended behaviour. (#298, partial)
- A project scaffolded before 2.5.1, whose `.dk/pipelines/auto.yaml` still names phases `dk.specify` and so on, delivers the brief to `dkify auto` again. It used to hand the specify phase an empty brief while every phase reported `done`. (2.x-only; tests from #199)
- The dotted command rename is finished: phase reconciliation accepts `dk.auto`, and the goose header says `/dk-*`. (#212)
- A command is routed the same way in either spelling (`dk.plan` or `dk-plan`). (#178)
- A blank answer to the packs question means none, so an interactive `init` that accepts every default finishes. (#328)
- `.claude/scheduled_tasks.lock` (Claude Code's `/loop` lock) is in the scaffold `.gitignore`, and `upgrade` adds it to existing projects, so it no longer fails dkd's clean-tree check. (#306, partial)
- Goose's config is read from `~/.config/goose` on macOS. (#251)
- `create-new-feature.sh` numbers features in base 10 past 007. (#289)

### Other

- **`install.sh` requires uv.** On 2.5.1 it ran the system `python3`, which fails on macOS, where the system Python is 3.9. It now refuses to run without `uv` and runs its installer under `uv run --python 3.12`. The error message links to the uv install guide. The test suite also runs on macOS. (#173)
- `dkify doctor` reports DK048 (warn level): the shared `.dk/.venv` is behind the project's declared dependencies. `stamp-build` guards its interpreter. (#175)
- Telemetry repository identity uses the repository's real `remote.origin.url` and ignores the reader's `url.*.insteadOf` rewrites. A user with such rewrites will see their `remote_hash` change once. (#214)
- `schemas/dk.run.v2.json` is defined. Two shipped schemas already referenced it. The v2 projection is built for the version it is validated against. The emitted bytes are unchanged, and v1 is unchanged. (#182)
- The ARC file limit no longer truncates the shared bytecode cache. (#204)
- Tool caches are not build inputs. (#174)
- The engine suite runs in parallel under pytest-xdist in CI. `pytest-xdist` joins the `dev` extra. (#316)

## New local ledger outcomes

2.6.0 adds two outcomes to the local `dk.run.v1` ledger:

| Outcome | Written by | Meaning |
|---|---|---|
| `discarded` | `dkify implement recover --discard T --reason "<why>"` | The task's retained work is gone on purpose. The task is not landed. |
| `dependency_unmet` | `dkify implement run --keep-going` | The task was skipped because a `[needs:]` dependency did not land. A plain resume retries it. |

Both are local only. The local `dk.run.v1` ledger schema gains the two values; every export path — fleet sync and telemetry — sends them as `cancelled`, so the certified wire contract does not change.

## New flags and behaviour, at a glance

- `dkify implement run --task T --rerun` (#331)
- `dkify implement recover --discard T --reason "<why>"` (#331, #334)
- Saved attempt refs under `refs/dkify/attempts/<run_id>/<task>`. `recover` adopts them, and `recover --discard` deletes them. (#334)
- `create-new-feature.sh --no-branch` (#339)
- `install.sh` requires uv (#173)
- `dkify upgrade --check` exits non-zero while an upgrade is pending (#298)

## Not in 2.6.0

Everything else merged on main after v2.5.1 is 3.0 work, or depends on it. That includes the typed config registry and `dkify config`, interactive mode, the default model roster, the gate engine and `.dk/.venv` runtime changes, and the rest of #294 (the agent-shell install sandbox and the greenfield `src/` path). Those changes ship in 3.0, from main.

## Release and adoption

The package version is 2.6.0. `python scripts/build-release.py` builds it from a clean tree. A `v2.6.0` tag runs the package-release workflow, which builds the wheel, tests that exact wheel and uploads it as a workflow artifact. The workflow publishes a GitHub release automatically only for `rc` tags, so the stable 2.6.0 GitHub release is a separate, manual step. No PyPI publication is authorized. After installing, run `dkify upgrade` in each project: it refreshes the vendored dkd (the #315 and #294 fixes), the updated scripts and commands, and the `.gitignore` rule. An existing distributor venv keeps its old `dkify-engine.pth` (which also lists the engine's standard library) until `dkify distributor bootstrap --force` rewrites it; that is harmless on the same Python, and the rewrite is only needed after changing Python versions.
