# Feature: `dkify auto adopt`

Let an operator attach the feature directory that an interrupted `dk-specify` left
behind to its pipeline run, so `dkify auto resume` carries on from the first phase
whose artifact is missing and never cuts a second feature.

**Implementation home:** dkify
**Issue:** https://github.com/data-kinetic/dkify/issues/244 (including its correction comment)
**Date:** 2026-09-22

---

## Summary

A run was stopped during `dk-specify`, after `create-new-feature.sh` had already
created `.dk/specs/001-…`. The ledger recorded `no_result` and no feature. The
operator then wrote `spec.md` by hand, and every way forward was closed:

- `dkify auto reconcile <run> --phase dk-specify --outcome done` → `required spec.md is absent`
- `dkify auto reconcile <run> --phase dk-clarify …` → `run has no dk-clarify attempt`
- `dkify auto resume` → refuses: "Specify has unacknowledged prior work…"
  (`pipeline/auto.py:380-388`); it does not re-run specify.

Cause: the run's feature is only ever read back from a child record's
`payload.feature` or `files_touched` (`_feature_from`), and an interrupted attempt
has neither. `reconcile_phase` only accepts an artifact listed in the attempt's own
`files_touched`/`result.artifacts`, and needs an attempt to exist.

The fix: `dkify auto adopt <run> --feature <dir> --reason <text>` writes the feature
into the run's specify attempt (or an audited new `adopted` attempt), then records
`done` for each phase whose artifact is already in the feature directory, in pipeline
order, stopping at the first one that is missing. After that, `_feature_from` finds
the feature, the `feature_absent` guard skips specify, and `resume` carries on.

---

## User Scenarios & Testing

### US1: Adopt the feature an interrupted specify left behind (P1)

```gherkin
Given a dk-auto run whose dk-specify attempt ended no_result after creating .dk/specs/001-partial
And the operator has written .dk/specs/001-partial/spec.md by hand
When the operator runs `dkify auto adopt <run> --feature .dk/specs/001-partial --reason "<why>"`
Then the specify attempt records payload.feature = 001-partial and outcome done
And the record carries an audit entry with actor, timestamp, reason, artifact path and sha256
And `dkify auto resume <run>` starts at dk-clarify for 001-partial
And no second feature directory is created
```

### US2: The operator is told the way forward (P1)

```gherkin
Given a run whose specify left unacknowledged prior work
When the operator resumes it, or the run blocks in-flight on that specify
Then the message names `dkify auto adopt <run_id> --feature`
```

### US3: Mistakes adopt nothing (P1)

```gherkin
Given a typo in --feature, a symlinked directory, a path not directly under .dk/specs/,
      a directory without spec.md, an empty reason, an unknown run, or a run that already
      recorded a different feature
When the operator runs adopt
Then it fails with a specific message and nothing is written to the ledger
```

---

## Requirements

- **FR-001** `adopt_feature(project_root, run_id, feature_dir, *, reason, actor) -> list[str]`
  in `src/dkify/pipeline/auto.py` runs every check before it writes anything.
- **FR-002** The feature directory must be a real directory directly under `.dk/specs/`
  (bare name, relative path, trailing slash or absolute path all accepted), not a symlink,
  and must contain `spec.md`. A typo fails and creates nothing (Risk 2).
- **FR-003** It writes `result.payload.feature` into the run's latest `dk-specify` attempt,
  or a new audited attempt (`reported_outcome = "adopted"`) when none exists.
- **FR-004** It records `done` for each phase whose `_PHASE_ARTIFACT` exists in the feature
  directory, in pipeline order, stopping at the first missing one.
- **FR-005** Each adopted record carries an audit entry appended to `result.reconciliations`:
  `actor`, `at`, `reason`, `outcome`, `action: "adopt"`, `artifact`, `sha256`.
- **FR-006** Ledger writes go through `dkify.store.runs.upsert_payload` and
  `Ledger.repair_projections(apply=True)`, exactly like `reconcile_phase`. No new storage path.
- **FR-007** A run that already recorded a different feature is refused, naming it.
- **FR-008** Running adopt twice records nothing new and returns `[]`.
- **FR-009** CLI `dkify auto adopt <run_id> --feature <dir> --reason <text>`; actor is
  `getpass.getuser()`; exit 0 on success or nothing-new, 1 on `PipelineError`, 2 on a
  missing option.
- **FR-010** The resume "unacknowledged prior work" error and the in-run blocked specify
  detail both name `dkify auto adopt <run_id> --feature`.
- **FR-011** User docs (`docs/user-guide/auto.md`, `docs/user-guide/commands.md`) describe it.
- **FR-012** No new config key, no template change; default behaviour unchanged.

---

## Clarifications

Rulings made by the controller on the plan's open points (2026-09-22):

- **Q: When does spec.md count as clarify having run?** A: Only when `spec.md` has a
  `## Clarifications` section AND no clarify question/boundary is still open
  (`clarification.unresolved` returns nothing). spec.md is also specify's artifact, so
  existence alone never adopts clarify, and adopt never closes a blocked clarification.
- **Q: Is graph ever adopted?** A: No. `graph.json` lives in `.dk/graph/`, never in the
  feature directory, so adoption always stops before `dk-graph`; resume runs it.
- **Q: What does `auto status` show after adopt?** A: It shows "no feature recorded" until
  the next resume closes the parent and sets its `feature` column. Acceptable; not changed here.
- **Q: `adopt` command vs `reconcile --feature`?** A: A separate `adopt` command.
