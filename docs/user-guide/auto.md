# Auto: the autonomous pipeline

`dkify auto` runs the whole spec pipeline — **specify → clarify → plan → tasks → graph →
analyze** — as a series of *real headless invocations of the real commands*, with a ledger
record on both sides of every phase boundary.

```bash
dkify auto run brief.md             # a file path, or a description
dkify auto run "build a billing UI" # inline brief
dkify auto run --dry-run            # show the phases, spend nothing
dkify auto run "brief" --ask        # a person answers clarify's questions (decisions: human)
dkify auto run --agent claude --model impl-mid --budget 10
dkify auto status <run_id>          # what it did, phase by phase
dkify auto resume <run_id>          # continue from the first incomplete phase
dkify auto adopt <run_id> --feature .dk/specs/<dir> --reason '<why>'   # keep a feature an interrupted specify left
dkify auto show                     # the declared pipeline
```

`auto run` and `auto resume` print a line as each phase starts and another as it
finishes (`done  dk-plan  <run_id>  $0.4100  <model>`), then the phase table with a
spend column and the total spend. Off a terminal (CI, `| tee`, a background agent) the
output is rendered 240 wide unless `COLUMNS` is set, and run ids, phases and outcomes
are never truncated at any width (a table too wide for `COLUMNS` overflows it rather
than eliding them), so the ids `reconcile` and `adopt` need can be read back from the log.

## Why it is shaped this way

`/dk-auto` used to be a **12KB prompt with copies of `/dk-specify`, `/dk-clarify`,
`/dk-plan`, `/dk-tasks` and `/dk-analyze` inlined into it**. Three things followed from
that shape, none fixable by editing the prompt:

1. A fix to `dk-plan.md` never reached the command, because it was reading its own stale
   copy rather than the canonical body.
2. There was no point at which a run *returned* from a phase — so there was nothing to
   checkpoint and nothing to resume.
3. The audit trail lived in memory and was written "at the very end", so a session that
   died at phase four had produced four phases of artifacts **and no record of having done
   so**.

Now each phase is a process boundary: the phase is a real invocation with a ledger id, and
a die mid-run leaves a queryable trail from which `resume` continues.

### Checkpoint commits

After each phase that succeeds, `auto` commits what it produced, so a later task's
rollback can never erase the plan: `dk-auto: checkpoint <phase> artifacts`, with the
pipeline and phase run ids in the body. It stages the phase's own artifact (spec.md, plan.md,
tasks.md, or `.dk/graph/graph.json` for the graph phase) whether or not the agent
reported it, the other files the phase reported inside its feature directory (feature
memory included), and `.dk/tags.yaml` — never a reported directory's contents and never a
reported path elsewhere, so your uncommitted `src/` work or a note under `.dk/plans/`
stays out of it. The author is the project's attribution identity; the committer is
yours, or the attribution identity when git has none configured (a CI runner), so a
checkpoint never fails for want of one. `auto reconcile --outcome done` and `auto adopt`
checkpoint the artifacts they verified the same way. A checkpoint that cannot commit
(a refusing hook, say) prints a one-line warning and does not fail the phase.

## The pipeline declaration

The phases are declared in **`.dk/pipelines/auto.yaml`**, not in the command file — edit
the yaml to add a phase, change an `on_fail`, or reorder. `dkify auto show` prints the
current declaration. The scaffolded default:

```yaml
version: 1
phases:
  - command: dk-specify
    on_fail: abort
    guard: feature_absent     # skip when the run already established a feature
    idempotent: false
  - command: dk-clarify
    on_fail: continue
  - command: dk-plan
    on_fail: retry
    max_retries: 1
  - command: dk-tasks
    on_fail: abort
```

`on_fail` values:

| | |
|---|---|
| `abort` | stop the run (the default for anything later phases depend on) |
| `continue` | record it and go on |
| `retry` | try again up to `max_retries`, then apply the fallback (the `on_fail` key above it resolves to `abort`) |

### `loop_until: no_high`

dk-analyze must report `payload.findings`, a `dk.findings.v1` list
(`schemas/dk.findings.v1.json`); `[]` means no findings. The phase passes when no
`critical`/`high` finding remains, including findings from external analysers dropped at
`.dk/specs/<feature>/findings/<tool>.json` as `{schema: "dk.findings.v1", source,
findings}`. A missing or malformed report never passes: it re-runs with `--fix`, and after
`max_loops` the phase is `blocked` with the reason. If a `--fix` pass changed tasks.md
after the graph phase, the final certification rebuilds `.dk/graph/graph.json` and
commits it with the other pipeline artifacts, so the run never ends on a stale graph.
A locally modified `dk-analyze.md` without the "Findings report" section will block
here until `dkify upgrade` refreshes it or the section is added.

An external findings document (Jev, TypeSafe, or your own tool) stays in force until its
tool rewrites it or you delete the file — it is never cleared automatically. Findings may
**block** a loop; they never **approve** one: an empty or all-low findings list is not an
approval, and findings never skip `dk-analyze` itself or replace a human/reviewer
approval step.

`guard: feature_absent` is what stops a **resume** from re-running `/dk-specify`: that
phase creates a numbered feature directory and a branch, and its `guard` is checked
against the ledger. The old prompt's answer to "run this exactly once" was a comment;
the ledger makes it a fact.

## Budget

`--budget <usd>` is a ceiling for the whole run. dkify enforces it itself — pre-flight
against accumulated ledger spend, with a timeout as the hard stop — because only claude
among the agent CLIs has a native `--max-budget-usd` (see [agents.md](../tech/agents.md), "Budget
cannot be delegated"). On agents without a native cap, the flag is advisory by
construction and `dkify doctor` (`DK025`) says where.

`budget_halt` and `turn_halt` are first-class ledger outcomes — a run that stops itself is
recorded as having done so, and `resume` treats the halted phase as incomplete.

## Phases as invocations

`dkify auto run` is a *pipeline operator* command in the agent
[template](../../templates/commands/dk-auto.md): the agent starts the run, reads the phase
table it reports, and acts on what failed. The rules in the command body are worth
restating, because they are the discipline that keeps the ledger honest:

- **Never re-implement a phase inline.** If `/dk-plan` needs to change, change
  `.dk/commands/dk-plan.md`. That is the whole reason the command no longer carries a copy.
- **Never run `create-new-feature.sh` yourself.** It increments the feature number and
  cuts a branch unconditionally; `dkify auto` guards it.
- **Never report a phase as done that the table says failed.** The ledger is the record.
- **Report a `blocked` phase as blocked**, not as a failure — a command that stopped and
  said why has done something more useful than one that produced a partial result.

## Resume

```bash
dkify auto status <run_id>      # first, to see what's incomplete
dkify auto resume <run_id>
```

A run is walked by one process at a time. `auto run` and `auto resume` hold an
exclusive lock on `.dk/runs/<run_id>/pipeline.lock` (it records the pid and host) until
the pipeline closes, and the kernel releases it when that process dies, however it
dies. So `auto status` can tell the two cases apart: while the lock is held it shows
the open phase as `running`, names the process, and offers no resume; once nothing
holds it, a phase with no end is `interrupted` and the resume hint is printed.
`auto resume` of a run that is still live is refused, and so is a second resume while
the first is going, so a dead pipeline is resumed exactly once. `auto status` asks the
kernel whether the lock is held (a brief non-blocking probe); the recorded pid and host
only name the holder, so a stale record can never make a dead run look live. One
pipeline walk runs per working tree: `run`, `resume`, `reconcile` and `adopt` each take
`.dk/runs/auto.lock` exclusively before reading the ledger and hold it throughout, so a
second one is refused while any is going, because specify cuts a feature number and
switches branch. Use a separate `git worktree` for a second pipeline. If a refusal ever
names a run you know is dead, a process that inherited the lock still holds it; `lsof`
on the named lock file shows which. The header's feature is
read from the phases, so it appears as soon as specify has recorded one.

New runs retain the original brief in a private local
`.dk/runs/<run_id>/pipeline-input.json` before the first child starts. Resume
restores it; the brief is not added to result summaries or telemetry. A brief
file remains a file reference, so preserve that file while the run is resumable.
For an older run with no retained input, `--brief <original brief or file>` can
supply it explicitly.

A missing result is **not completion**. If specify left an unacknowledged branch
or feature directory, resume refuses to create another feature or advance to
planning. This also applies to older attempts whose original boundary is unknown;
`--brief` does not override that protection. Preserve the existing branch, stub,
transcript and result evidence for reconciliation. Do not fabricate a successful
`result.json` to bypass the guard. Blocked runs exit nonzero.

If that feature directory is the one you want, write or finish its `spec.md`, then
adopt it:

```bash
dkify auto adopt <run_id> --feature .dk/specs/<dir> --reason 'specify was interrupted; spec written by hand'
dkify auto resume <run_id> --agent <agent>
```

`adopt` checks that the directory is directly under `.dk/specs/`, is not a symlink,
and contains `spec.md`. If any check fails, including a typo in the name, nothing is adopted. It records the feature on
the run, then marks each phase whose artifact is already in the directory as done, in
pipeline order. Each record carries your user name, the reason and the artifact's sha256.
It stops at the first phase whose artifact is missing, and resume continues from there.
`spec.md` counts for clarify only when it has a `## Clarifications` section and clarify
has no open boundary. Graph is never adopted, because `graph.json` lives in `.dk/graph/`.
The output names each adopted phase with the artifact that justified it, so an adopt
that walked past the feature into plan or tasks says so.

`auto status` tells the two operator verdicts apart in its `reported` column:
`adopted` for a phase `adopt` recorded, `reconciled` for one `auto reconcile` overrode
(with the agent's own report alongside, when it made one). The ledger records the
action and your reason on the attempt, and an adopted attempt that an agent really
started keeps its facts rather than being described as one where no agent ran.

Goose headless invocations supply a nonempty parameter when a command has no
arguments. Installed recipes still provide tools and result-file reporting:
a global harness update does not silently replace repository recipes. Inspect
`dkify upgrade --check` and review the scaffold upgrade if an older recipe lacks
its reporting block. A missing result may also indicate interruption or agent
failure; it cannot be diagnosed from the empty-prompt symptom alone.

A resume continues from the **first phase that has no successful record**. It does **not**
re-run `/dk-specify` — the phase's `idempotent: false` plus its `guard: feature_absent`
is checked against the ledger, so the numbered feature directory and branch are created
once, not per attempt. (The template's "## User Input" section sits *last* on purpose:
a model's prompt cache is a prefix cache, and putting the one volatile thing at position
zero used to make the whole body uncacheable.)

## When to hand off

When the run completes, the pipeline operator hands off: `/dk-stage init` for a large task
list, `/dk-implement` for a small one. The artifacts — spec, plan, tasks, graph — are all
in `.dk/specs/<feature>/` and the graph is rebuilt, ready for `graph waves` and
[`swarm`](swarm.md).

### Goose model selection and diagnostics

Goose 1.50 managed calls preserve an explicit `--model` alias from `.dk/models.yaml`.
For a project default, add this block to `.dk/config.yaml` (use a model available
in your provider account; the example reflects the reported OpenRouter setup):

```yaml
goose:
  provider: openrouter
  model: openai/gpt-5.6-luna
```

Or define an alias such as `project-model` under `models` in `.dk/models.yaml` with
`goose: {provider: openrouter, model: openai/gpt-5.6-luna}` and pass
`dkify auto run "brief" --model project-model`. Explicit aliases win over the
project default. Without either, dkify reads `GOOSE_PROVIDER` / `GOOSE_MODEL`, then
the active Goose configuration (structured provider entries before legacy flat
keys). A model changed only inside an interactive session must be exported or
configured explicitly if that session does not expose it to child processes.
No GPT-4o fallback is selected. Missing provider/model refuses execution.

`dkify agents plan goose dk-clarify` previews the resolved choice without creating
a run. Managed run JSON records `model_id` and `result.agent_runtime`, including
provider, selection source and the unique native Goose `session_name`. Inspect that
session through Goose's session tools; dkify retains the pointer and usage counters,
not a duplicate of secret-bearing tool output. Missing usage stays unknown.
Generated recipe changes reach an existing checkout through a reviewed scaffold
upgrade; updating only the installed wheel does not replace local recipe files.

### A blocked clarification is a durable boundary

`auto run` and `auto status` print the blocking summary and questions. The parent
ledger retains them and the harness projects them into the current feature's
specification and memory without deleting unrelated notes.

`auto` explicitly authorizes ordinary design assumptions. It records recommended
choices as autonomous assumptions, not user answers. Credentials, external facts
and required approvals still stop the pipeline. `on_fail: continue` applies to
failed phases; `blocked` always stops at the unresolved boundary.

To supply an answer to a retained clarification:

```bash
dkify auto resume <pipeline-run-id> --answer 'Use a different agent as reviewer'
```

The answer is private local pipeline input. It is retained with its original
blocked run ID for recovery evidence, but is not automatically reused on a later
attempt. The resumed phase must update this feature's specification and report
which blocked run it resolved. Zero resolved questions, old copied clarification
sessions, and unchanged specifications cannot close an existing boundary. The
parent verifies the change before recording completion; an interrupted validation
is retried conservatively. Preserve the original run and feature artifacts.

A clarify attempt that never finished (no `ended_at`, no result: the process was
killed, or is still running) asked nobody anything, so it is not a boundary; resume
simply runs clarify again. To clear a boundary by hand, reconcile it, naming an older
attempt with `--attempt` when the one to clear is not the latest:

```bash
dkify auto reconcile <pipeline-run-id> --phase dk-clarify --outcome done \
  --reason 'answered in the spec by hand' [--attempt <clarify-run-id>]
```

A clarify attempt reconciled to `done` closes every boundary recorded before it.

### A person answering clarify: `decisions: human`

By default (`decisions: auto`) clarify answers its own questions as above. To have a
person answer them instead, set it for the project, for the clarify phase, or for one
run; the most specific wins:

```yaml
# .dk/config.yaml
decisions: human
```

```yaml
# .dk/pipelines/auto.yaml
  - command: dk-clarify
    on_fail: continue
    decisions: human
```

```bash
dkify auto run "brief" --agent claude --ask      # or --no-ask; kept for later resumes
dkify auto resume <run_id> --agent claude --no-ask   # change it from here on
```

In `human` mode clarify gets dk-clarify's own Interactive mode (`dkify_mode:
interactive`): it never picks an option itself, and every answer is recorded as a
user answer, never as an autonomous assumption. `dkify auto` runs each phase headless,
where nobody can be asked, so clarify writes its questions into the spec as pending and
stops at a `blocked` boundary on purpose; answer with `dkify auto resume <run_id>
--answer '…'`, one boundary at a time. Only `dk-clarify` asks questions, so `decisions`
on any other phase in `auto.yaml` is refused when the pipeline loads. Each clarify attempt records the mode it ran
under in `result.decisions`. This is a separate axis from `execution.mode`, which says
*where* a phase runs, not who answers it.

These fixes require a harness containing the changes and a reviewed scaffold
upgrade for canonical command improvements. Installing a wheel alone does not
replace an existing checkout's command files.

### Goose slash delegation happens before dkify starts

Use `dkify auto run` for deterministic harness invocation. In Goose 1.50,
`delegate` can explicitly select a model before the recipe reaches dkify; those
arguments outrank recipe model settings and parent-session inheritance. dkify's
per-phase configuration cannot retroactively change that outer session.

To explicitly pin native Goose subagents as well, set both variables when starting
Goose (substitute a provider/model your account supports):

```bash
GOOSE_SUBAGENT_PROVIDER=openrouter \
GOOSE_SUBAGENT_MODEL=openai/gpt-5.6-luna goose session
```

This is an explicit override for native Goose delegation, separate from dkify's
project configuration. Existing Goose settings or explicit choices are not silently
rewritten. See the pinned [Goose delegate precedence](https://github.com/block/goose/blob/v1.50.0/crates/goose/src/agents/platform_extensions/summon.rs#L1718).
