# `/dk-stage` — the modes in full

Read the one you are running. The spine shown by `dkify commands show dk-stage` says which mode does what; this says how each is carried out, step by step.

### `init` — group phases into stages and write the initial stage-status.md

**Input**: optional `--replan` flag, optional `--note "<reason>"`.

**Refuses** to overwrite an existing `stage-status.md` unless `--replan` is set. On `--replan`, see the `replan` mode below — `init --replan` is an alias.

**Steps**:

1. Read `tasks.md` fully. Extract:
   - All phase headers (`## Phase N — <title>`)
   - Tasks under each phase, including `[P]` parallel markers and `[USN]` user-story labels
   - The "Dependencies & Execution Order" section if present

2. Read `plan.md` to understand the user stories (US-1..US-N), their priorities, and any "blocked on" annotations.

3. Propose a stage grouping. Default heuristics, in priority order:
   - **Phase 1 (Setup) + Phase 2 (Foundational)** always become **Stage 1**. No exceptions.
   - **Any phase marked "blocked on hardware" or "blocked on external procurement"** becomes its own stage with emoji ⛔ and a placeholder "Entry gate: unblocked when <reason>".
   - **User stories with shared foundational code** (same adapters, same CRDs, same auth layer) bundle into one stage.
   - **User stories with explicit "Operator sign-off required"** on critical tasks get split — the code-safe part goes in Stage N, the operator-sign-off tasks defer to Stage N+1 with `exit-gate-type: code-only-safe` on Stage N.
   - **Cross-cutting hardening (Phase 12) and Polish (Phase 13)** become the final two stages.
   - Aim for 4-7 stages total. More is too granular; fewer makes individual PRs too large to review.

4. For each proposed stage, write:
   - **Title** — short, imperative (e.g., "Foundational scaffolding + auth").
   - **Entry gate** — one condition. Usually "Stage N-1 merged + post-merge validation passed". Stage 1's entry gate is "feature branch created and tasks.md generated".
   - **Exit gate type** — `runtime-green` (tests passing end-to-end with real config) or `code-only-safe` (tests passing in isolation; runtime config deferred via 503 fallback or similar). Default `runtime-green` unless the task list obviously ships code-without-config.
   - **Exit gate** — one condition. Usually "<exit-gate-type> + PR merged + stage-status.md updated".
   - **Task range** — a comma-separated list of task IDs or ranges that `/dk-implement <task-range>` accepts (e.g., `T010-T017,T050-T056`).
   - **Delegated via** — `/dk-implement` for sequential stages, `/dk-swarm` for stages with `[P]` parallel tasks spanning multiple user stories.

5. Write `FEATURE_DIR/stage-status.md` using the exact template at `.dk/templates/stage-status-template.md`. Preserve section order — the "Next action" line at the bottom is mandatory and is the cold-resume contract.

6. Print a summary: how many stages, which stage is the current pointer (always Stage 1 after `init`), and the literal "Next action" line.

7. Run any `after_stage_init` hooks in `.dk/extensions.yml` if present.

### `status` — print dashboard + next action

Default mode. Read `stage-status.md`, print:
- The dashboard line (`Stage 1 ✅  Stage 2 ⏳  ...`)
- The current stage block (title, entry gate, exit gate, task list, deferred list)
- The "Next action" line verbatim

### `next` — print delegation brief for the current stage

Read `stage-status.md`. For the current stage pointer, print:
- Stage title, entry gate, exit gate type, exit gate, task range
- The literal delegation command: `Run /dk-implement <task-range>` or `Run /dk-swarm`
- Any deferred tasks that are still `⏸` in this stage, with their reasons

Does NOT execute anything. Does NOT modify any file.

### `exec` — emit delegation brief (explicit action)

Same output as `next`, but framed as "here is the command to run now". Optional `--parallel` flag switches the brief from `/dk-implement` to `/dk-swarm`.

Important: you are **not** calling the sibling skill as a subroutine. You are printing the exact string the user should run next. The stage-awareness patches in `/dk-implement` and `/dk-swarm` handle the inbound reporting automatically when they see `stage-status.md`.

### `defer <TID> "<reason>"` — move a task out of the current stage

**Required args**: task ID (one or a range like `T104-T106`), and a reason.

**Reason must start with one of**:
- `hardware-block:` — waiting on procurement or physical infra
- `operator-sign-off:` — needs a human to approve a blast-radius decision
- `dependent-task:` — blocked by a task in a later stage
- `scope-split:` — moved to a different feature entirely
- `risk-defer:` — intentionally delayed to reduce blast radius of current stage

**Steps**:

1. Read `stage-status.md` and locate the task in the current stage.

2. Move the task from the task list to the "**Deferred from Stage N**" section. Format:
   ```
   - ⏸ T043 — reason-tag: <full reason> — natural reschedule: <when + what unblocks it>
   ```

3. If the reason is `operator-sign-off:`, create a stub at `FEATURE_DIR/verification/<TID>.md`:
   ```markdown
   # Verification: <TID>

   **Task**: <task description from tasks.md>
   **Deferred reason**: operator-sign-off — <reason text>
   **Preconditions**:
   - [ ] <list any preconditions from the task's body>

   **Signed-off-by**: <empty — fill in name + date when approved>
   ```
   Append `— preconditions doc: verification/<TID>.md` to the deferred bullet.

4. Edit `tasks.md` to annotate the task line with the defer marker:
   ```
   - [ ] ⏸ T043 (deferred — operator-sign-off) ...original task text...
   ```
   Do NOT mark it `[x]` — it is not complete.

5. Update `stage-status.md` footer `Last updated by` timestamp.

6. If deferring this task makes the current stage impossible to complete, print a warning and suggest `replan`. Otherwise the stage can still close.

### `close [--pr N | --sha S] [--no-evidence]` — finalize the current stage

**Required before you run this**: the user must have merged the stage's PR (or explicitly confirmed the stage ships as code-only-safe).

A ✅ is a claim. The `**Closed by**:` line is the proof: the commit that closed the stage and
the CI run that judged it, which `dkify feature verify` checks against the default branch.
`close` records the proof first and writes the claim only if recording succeeded.

**Steps**:

1. Read `stage-status.md`. Verify every task in the current stage's task range is either `✅` or `⏸`. If any are still `⏳` or `⛔`, refuse and tell the user to `defer` them first.

2. Verify the exit gate. Ask the user one direct question:
   - For `runtime-green`: "Are all tests green and is the PR merged? (y/n)"
   - For `code-only-safe`: "Is the code safe to ship with the documented fallback, and is the PR merged? (y/n)"
   Refuse to proceed on `n`.

3. Record the closing evidence. `--sha S` names the closing commit directly (`HEAD` and short
   SHAs are fine); otherwise the PR is `--pr N`, else the number in the stage's `**PR**:` line.
   With none of the three, ask the user for the merged PR. Then run exactly one of:

   ```bash
   dkify feature evidence <feature> --stage <N> --pr <PR>
   dkify feature evidence <feature> --stage <N> --sha <S>
   dkify feature evidence <feature> --stage <N> --sha <S> --ci-url <U> --ci-conclusion <C>   # no gh: recorded as source: manual
   ```

   The command writes the stage's one `**Closed by**:` line and nothing else:

   ```markdown
   **Closed by**: <40-hex sha> · CI <run url> · <conclusion> · recorded <RFC 3339 UTC>[ · source: manual|actions]
   ```

   - **Exit 0** — recorded, `unchanged`, or `replaced: <old line>` on stderr. Continue.
   - **Non-zero** — stop here. Do **not** write ✅, do not ask the remaining questions, and
     print the command's message verbatim: it names the remedy (`gh auth login`, the PR is not
     merged, CI is still running, no run for that SHA). Exit 1 means stage N is not in the file.
   - **`--no-evidence`** — skip this step and carry on. The ✅ is then a claim with nothing
     behind it: `dkify feature verify` reports the stage `claimed`, and `--strict` fails on it.
     Say so in the summary, and record the evidence later with the same command once it exists.

   Never write, edit or paraphrase a `**Closed by**:` line yourself. A line the parser cannot
   read is no evidence at all, and a hand-written one is exactly the keystroke this replaces.

4. Ask for new D-numbered decisions that emerged this stage. If the user gives any, append to `.dk/memory/decisions.md` in the existing format (read the file first, compute the next D-number). Never rewrite prior entries.

5. Ask for cumulative production-state rows: "What new runtime state landed this stage? (one row per change: what / where / reversal, or 'none')". Append to the "Cumulative production state" table. If the user says "none", explicitly write a row like "| no runtime state changed | — | — |" — the empty-by-decision row is load-bearing for rollback reasoning.

6. Mark the current stage `✅` in the dashboard — only when step 3 exited 0 or `--no-evidence` was given. Tick its title. Advance the "Current stage pointer" to the next `⏳` or `⛔` stage. If none, set `Pipeline state: done`.

7. Update the "Next action" line to point at the new current stage (or to "Feature complete. Consider closing the branch." if done).

8. Update `Last updated by` timestamp.

9. Append one line to `<FEATURE_DIR>/memory/changelog.md` — the date, the stage number and
   title, the gate it passed, and any task deferred out of it. Read the file first: it is
   append-only and the existing entries are the record of how the feature got here.

   `/dk-specify` creates this file and nothing ever read it or added to it, which made it
   a log with one entry written at the only moment nothing had happened yet. A stage close
   is the event worth recording: it is the point at which work is agreed to be done.

10. Print a summary, the stage's `**Closed by**:` line (or "no evidence — `--no-evidence`"),
    and the new "Next action" line. Include the last three changelog entries — a stage close
    is the natural moment to see the shape of the feature so far.

### `replan` — regenerate remaining stages

Used when discovery invalidates the original grouping.

**Args**: `--note "<reason for replan>"` (required).

**Steps**:

1. Read `stage-status.md`. Preserve all `✅` stages exactly — their entry/exit gates, task lists, and cumulative prod rows are immutable.

2. For all `⏳` / `⏸` / `⛔` stages, discard their grouping but preserve the tasks that are already deferred (`⏸`) along with their reasons.

3. Re-run the stage-grouping heuristics from `init` against the remaining tasks in `tasks.md` that are not in any `✅` stage and not in the deferred bucket.

4. Surface any orphaned tasks (tasks in `tasks.md` that the new grouping cannot place) as explicit warnings.

5. Append a `## Replan history` section near the end of `stage-status.md` if not present, and add an entry:
   ```
   - <ISO-date>: <reason from --note>
   ```

6. Update `Last updated by` and the "Next action" line.

**Do not** modify `✅` stages, even to re-number them. Closed stages are immutable. If a closed stage's work turns out to be wrong, that's a post-merge bug (fix on a separate `fix/*` branch, not here).

### `resume` — cold-start a dead session

Use this when returning to a feature after the session that was executing it died.

**Steps**:

1. Read `stage-status.md`. Verify it has a "Next action" line. If it doesn't, refuse and tell the user to run `/dk-stage status --repair`.

2. Identify the first `⏳` stage (the current pointer).

3. Read `tasks.md` and diff the stage's task range against `[x]`-marked tasks. Any `[x]` tasks inside the range are already done; only the remaining `[ ]` tasks need execution.

4. Print:
   - The "Next action" line verbatim
   - A delegation brief for the remaining tasks only (not the whole stage range)
   - Any deferred tasks in this stage (they stay deferred — don't resurrect them)

5. Do not modify any file. Resume is read-only.

