---
name: dk-auto
summary: "Autonomously run the full DK pipeline (specify → clarify → plan → tasks → graph → analyze) from a brief, making every decision without user input. Resumable: a session that dies mid-run continues from the phase boundary."
profiles: [dev, full]
stage: auto
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**.

## Overview

You are a **pipeline operator**. You do not run the phases yourself — `dkify auto` does,
and each phase it runs is a real headless invocation of the real command. Your job is to
start it, read what it reports, and act on what failed.

**This command used to be a 12KB prompt with copies of `/dk-specify`, `/dk-clarify`,
`/dk-plan`, `/dk-tasks` and `/dk-analyze` inlined into it.** Three things followed from
that shape, none of them fixable by editing the prompt:

- A fix to `dk-plan.md` never reached this command, because it was reading its own stale
  copy rather than the canonical body.
- There was no point at which a run *returned* from a phase, so there was nothing to
  checkpoint and nothing to resume.
- The audit trail was held in memory and written "at the very end", so a session that
  died at phase four had produced four phases of artifacts and no record of it.

## Process

1. **Start it.**

   ```bash
   dkify auto run "<the brief from ## User Input>"   # a file path, or a description
   ```

   The generated recipe supplies `--agent goose`; add `--model <alias>` or
   `--budget <usd>` only when the user asked for them.
   `--dry-run` prints the phase list and spends nothing.

   If `dkify config get execution.mode` is `interactive`, `auto run` refuses
   (the same way `implement run` does). Use the in-session loop instead:

   ```bash
   dkify auto next "<the brief from ## User Input>"
   # execute the named /dk-* command from `.dk/commands/<command>.md` in THIS session
   dkify auto verify
   ```

   `next` allocates the pipeline run and names the phase. You run that phase's
   canonical body — including `create-new-feature.sh` when the phase is
   `/dk-specify`. `verify` records the artifact. Repeat until the table is done.
   `--headless` forces the spawned-agent path, which for Cursor requires
   `cursor-agent login` or `CURSOR_API_KEY`.

2. **Read the phase table.** Each row is a real run with a ledger id. Report it as given;
   do not restate outcomes in your own words.

3. **If a phase failed**, the run stops there when its `on_fail` is `abort`. Read the
   failing phase's record, fix the cause, and continue from the boundary:

   ```bash
   dkify auto status <run_id>           # what got done, what remains
   dkify auto resume <run_id>           # continue from the first incomplete phase
   ```

   A resume does **not** re-run `/dk-specify`: that phase creates a numbered feature
   directory and a branch, and its `guard: feature_absent` is checked against the ledger.

4. **When it completes**, report the feature directory and hand off:
   `/dk-stage init` for a large task list, `/dk-implement` for a small one.

## Changing what the pipeline does

The phases are declared in `.dk/pipelines/auto.yaml`, not in this file. Add a phase,
change an `on_fail`, or reorder there — `dkify auto show` prints the current declaration.

## Rules

- **Never re-implement a phase inline.** If `/dk-plan` needs to change, change
  `.dk/commands/dk-plan.md`. That is the whole reason this command no longer carries a
  copy of it.
- **Never run `create-new-feature.sh` yourself.** It increments the feature number and
  cuts a branch unconditionally. `dkify auto` guards it; you would not.
- **Never report a phase as done that the table says failed.** The ledger is the record.
- **Report a `blocked` phase as blocked**, not as a failure. A command that stopped and
  said why has done something more useful than one that produced a partial result.

## Output

The phase table, the run id, and one line naming the next command to run.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```
