# Feature: Config and State Authority

One typed, validated configuration layer for `.dk/`, and one answer to the
question "who owns the truth about a task."

**Implementation home:** dkify
**Date:** 2026-09-19
**Depends on:** nothing
**Blocks:** [010-runtime-split](../010-runtime-split/), and the pack harness
catalog kit (currently `hydrogen/.dk/specs/001-pack-harness-catalog`)

---

## Summary

`.dk/` holds sixteen configuration files. One of them has a reader module; the
rest are loaded ad hoc by 31 callers, each carrying its own idea of what a
missing or malformed key means. Nothing declares what a value *is*, so nothing
can check one. On 2026-09-19 a command rename broke `/dk-auto` in a real
project and both `dkify check` and `dkify doctor` passed clean.

Separately, task state lives in committed markdown and run state lives in
git-ignored SQLite, joined by a batch reprojection with two call sites. The two
disagree as a matter of course, and every agent that reads one and writes the
other loses track.

This feature adds a config layer that knows the *type* of a value, and moves
task execution state into a single authority with a rendered markdown
projection. It does not change the v1 wire contract and does not add a runtime
dependency.

---

## User Scenarios & Testing

### US-1: A renamed command cannot silently break a pipeline (P1)

**As a** maintainer shipping a rename,
**I want** every config field that names a command to be checked against the
installed catalog,
**so that** a stale project file fails loudly at load instead of degrading a
pipeline into wrong arguments.

```gherkin
Given .dk/pipelines/auto.yaml declares "command: dk.specify"
And the installed catalog exposes "dk-specify"
When any dkify command loads that file
Then the value is normalized to "dk-specify"
And a deprecation warning names the file, the line, and the new spelling

Given .dk/pipelines/auto.yaml declares "command: dk-speciffy"
When any dkify command loads that file
Then the load fails with the file, the line, and the closest valid command
And no phase is executed
```

```gherkin
Given a project whose .dk/pipelines/auto.yaml names an unknown command
When I run `dkify doctor`
Then it reports the finding and the remedy
And it does not report "0 to fix"
```

### US-2: Find out where a value came from (P1)

**As an** operator debugging a run that used the wrong model,
**I want** to ask where a resolved value came from,
**so that** I do not grep sixteen files and guess at precedence.

```gherkin
When I run `dkify config explain distributor.gates_path`
Then the output shows the resolved value
And the layer it came from (packaged default | .dk file | env | flag)
And the absolute path and line of the file that won
```

### US-3: Config that does nothing says so (P2)

**As a** user reading `.dk/extensions.yml`,
**I want** documented keys to be implemented or absent,
**so that** I do not configure a hook that never fires.

```gherkin
Given a config file declares a key with no reader in the codebase
When the schema registry is validated in CI
Then the build fails naming the orphan key
```

### US-4: Task state has one authority (P1)

**As an** agent resuming half-finished work,
**I want** one place that knows whether T014 is done,
**so that** ticking a box and recording a run cannot disagree.

```gherkin
Given T014 is unticked in tasks.md and has no run in the ledger
When an implement run completes T014 successfully
Then work_items records T014 done with its run_id in the same transaction
And tasks.md is re-rendered with T014 ticked
And no separate `dkify store ingest` is required for status to be correct

Given a human ticks T014 in tasks.md by hand
When the next dkify command loads that feature
Then the tick is detected as an input event against the stored content hash
And recorded as an operator verdict with actor and timestamp
And status reports T014 done with source "manual"
```

### US-5: Drift is reported, never silently resolved (P1)

```gherkin
Given tasks.md marks T014 done and the ledger has no successful run for T014
When I run `dkify store status`
Then it reports the disagreement, both sides, and the remedy
And exits non-zero
And it does not overwrite either side
```

---

## Requirements

### Config layer

- **FR-001** A schema registry declares, for every `.dk` config file: its path,
  its **scope** (`project` for `.dk/…`, `machine` for `~/.dk/…`), its owner
  module, its schema, and the type of every field.
- **FR-002** Field types include at minimum `command-id`, `path`, `agent-id`,
  `model-alias`, `duration`, `bool`, `enum`. `command-id` resolves against the
  installed command catalog.
- **FR-003** `additionalProperties: false` on every schema. An unknown key is an
  error, not silence. This matches the existing manifest posture.
- **FR-004** One resolver with declared precedence:
  packaged default < `~/.dk/<file>` < `.dk/<file>` < `DK_*` environment < CLI flag.
  **Project scope beats machine scope** where the same key is declared in both.
  A machine file is shared by every repo on the box, so it is the right place
  for "how this machine is set up" and the wrong place to win an argument about
  one project. No keys overlap today; the rule exists so the first overlap is
  decided here rather than by whoever writes that loader.
- **FR-005** `dkify config get|set|validate|explain`. `explain` names the
  winning layer, file and line.
- **FR-006** Loading a `command-id` applies `normalize_command()` and warns on a
  legacy dotted value. It does not silently accept an unresolvable one.
- **FR-007** `dkify doctor` gains a check per FR-002: every typed field in every
  installed config file resolves. The auto.yaml case of 2026-09-19 must fail it.
- **FR-008** No new runtime dependency. Validation is hand-rolled, consistent
  with `packs/validate.py`.

### Dead config

- **FR-009** `.dk/extensions.yml` is either implemented (a hook runner that
  honours `hooks.after_<phase>`) or removed from the scaffold. It must not ship
  documenting a capability with no reader.
- **FR-010** `tags.yaml` `applies_to` is either enforced in `tags/check.py` or
  removed from the model.
- **FR-011** CI fails on a schema key with no reader (US-3).

### State authority

- **FR-012** `tasks.md` is authority for task **definition**: id, description,
  dependencies, `[model:alias]` marker, stage membership.
- **FR-013** SQLite `work_items` is authority for task **execution state**:
  tick, outcome, run_id, error, actor, source.
- **FR-014** Every transition that completes, blocks or rolls back a task writes
  `work_items` and re-renders `tasks.md` in the same operation. `ingest_work()`
  stops being the only join.
- **FR-015** A `tasks.md` content hash is stored per feature. A hand edit is
  detected against it and recorded as an operator verdict with actor and
  timestamp, reusing the `reconcile_phase` audit posture already in
  `pipeline/auto.py:55`.
- **FR-016** `dkify store status` reports drift with both sides and a remedy,
  exits non-zero, and never auto-resolves.
- **FR-017** Re-rendering `tasks.md` preserves every byte outside the checkbox
  mark. The existing `_TASK_LINE` capture groups (`lead`/`mark`/`mid`/`id`) are
  sufficient and must be reused.

### Non-goals

- **NG-001** Changing the v1 wire contract. `dk.run.sync.v1` and
  `dk.execution.v1` keep dotted ids via `to_v1_command()`.
- **NG-002** Moving spec prose out of markdown. Specs, plans and memory stay
  human-authored files; only the *execution state* of a task moves.
- **NG-003** A config UI, a remote config service, or per-org config.
- **NG-004** Merging the sixteen files into one. Fewer files is not the goal;
  one loader with declared types is.

---

## Success criteria

- The 2026-09-19 reproduction fails loudly: a dotted `auto.yaml` is either
  normalized with a warning or rejected, and `dkify doctor` reports it.
- `dkify config explain` answers the "where did that come from" question for
  every typed field.
- After an implement run, `dkify implement status` is correct with no
  intervening `dkify store ingest`.
- A hand-ticked box and a ledger run never disagree silently.
