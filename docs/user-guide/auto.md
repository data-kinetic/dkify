# Auto: the autonomous pipeline

`dkify auto` runs the whole spec pipeline — **specify → clarify → plan → tasks → graph →
analyze** — as a series of *real headless invocations of the real commands*, with a ledger
record on both sides of every phase boundary.

```bash
dkify auto run brief.md             # a file path, or a description
dkify auto run "build a billing UI" # inline brief
dkify auto run --dry-run            # show the phases, spend nothing
dkify auto run --agent claude --model impl-mid --budget 10
dkify auto status <run_id>          # what it did, phase by phase
dkify auto resume <run_id>          # continue from the first incomplete phase
dkify auto show                     # the declared pipeline
```

## Why it is shaped this way

`/dk.auto` used to be a **12KB prompt with copies of `/dk.specify`, `/dk.clarify`,
`/dk.plan`, `/dk.tasks` and `/dk.analyze` inlined into it**. Three things followed from
that shape, none fixable by editing the prompt:

1. A fix to `dk.plan.md` never reached the command, because it was reading its own stale
   copy rather than the canonical body.
2. There was no point at which a run *returned* from a phase — so there was nothing to
   checkpoint and nothing to resume.
3. The audit trail lived in memory and was written "at the very end", so a session that
   died at phase four had produced four phases of artifacts **and no record of having done
   so**.

Now each phase is a process boundary: the phase is a real invocation with a ledger id, and
a die mid-run leaves a queryable trail from which `resume` continues.

## The pipeline declaration

The phases are declared in **`.dk/pipelines/auto.yaml`**, not in the command file — edit
the yaml to add a phase, change an `on_fail`, or reorder. `dkify auto show` prints the
current declaration. The scaffolded default:

```yaml
version: 1
phases:
  - command: dk.specify
    on_fail: abort
    guard: feature_absent     # skip when the run already established a feature
    idempotent: false
  - command: dk.clarify
    on_fail: continue
  - command: dk.plan
    on_fail: retry
    max_retries: 1
  - command: dk.tasks
    on_fail: abort
```

`on_fail` values:

| | |
|---|---|
| `abort` | stop the run (the default for anything later phases depend on) |
| `continue` | record it and go on |
| `retry` | try again up to `max_retries`, then apply the fallback (the `on_fail` key above it resolves to `abort`) |

`guard: feature_absent` is what stops a **resume** from re-running `/dk.specify`: that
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
[template](../../templates/commands/dk.auto.md): the agent starts the run, reads the phase
table it reports, and acts on what failed. The rules in the command body are worth
restating, because they are the discipline that keeps the ledger honest:

- **Never re-implement a phase inline.** If `/dk.plan` needs to change, change
  `.dk/commands/dk.plan.md`. That is the whole reason the command no longer carries a copy.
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

Goose headless invocations supply a nonempty parameter when a command has no
arguments. Installed recipes still provide tools and result-file reporting:
a global harness update does not silently replace repository recipes. Inspect
`dkify upgrade --check` and review the scaffold upgrade if an older recipe lacks
its reporting block. A missing result may also indicate interruption or agent
failure; it cannot be diagnosed from the empty-prompt symptom alone.

A resume continues from the **first phase that has no successful record**. It does **not**
re-run `/dk.specify` — the phase's `idempotent: false` plus its `guard: feature_absent`
is checked against the ledger, so the numbered feature directory and branch are created
once, not per attempt. (The template's "## User Input" section sits *last* on purpose:
a model's prompt cache is a prefix cache, and putting the one volatile thing at position
zero used to make the whole body uncacheable.)

## When to hand off

When the run completes, the pipeline operator hands off: `/dk.stage init` for a large task
list, `/dk.implement` for a small one. The artifacts — spec, plan, tasks, graph — are all
in `.dk/specs/<feature>/` and the graph is rebuilt, ready for `graph waves` and
[`swarm`](swarm.md).