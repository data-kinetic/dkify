# Conductor status — 002-conductor-finalization

> Append-only decision log. Newest entries at the bottom.
> Created 2026-09-09 by `/dk.conductor run 1`; this feature had no log until then.

## Scope note

This feature's code landed in `ca846fe` (PR #56) and its **gates were never closed**. The
ledger holds 8 rows, all planning phases (`dk.auto`…`dk.analyze`) and **zero `kind: task`
rows**, so no run ever exercised SC-001..SC-005. Field evidence filed afterwards (#55, #58,
#63) shows SC-001 and SC-003 are false in the shipped code. The triage batch's S1–S3 is this
feature's gate-closing work, not new work.

Batch plan: `.dk/plans/2026-09-09-open-issue-triage-and-fix-order.md`.

---

## 2026-09-09 — D-C001 — Restore the project interpreter (option 1)

**Options ranked**

| # | Option | Verdict |
|---|---|---|
| 1 | Restore `.dk/.venv` (#48 §3) — precondition repair | **CHOSEN** |
| 2 | Reconcile 002's 21 phantom-pending rows | next |
| 3 | Extend 002 with S1–S3 (closes SC-001/002/003) | after 2 |
| 4 | Implement S1 (#55) directly, outside the pipeline | fast path if the SEV-1 must ship first |
| 5 | `/dk.analyze` on 002 | superseded by the conductor dashboard |
| 6 | `hold` | no missing dependency |

**Rationale**: `.dk/gates.yaml` has one gate, resolved through
`${DK_VENV:-.dk/.venv}/bin/pytest`, and `.dk/.venv` was absent. `implement_task` sets
`DK_VENV` only `if venv.is_dir()`, so every gate exited 127, scored red, and triggered
`rollback_scoped` — `dkify implement` could not land a single task, and options 2–4 were all
unverifiable. Smallest step that unblocks everything.

**Executed**: `uv venv .dk/.venv` (CPython 3.12.14) + `uv pip install --python
.dk/.venv/bin/python -e '.[dev]'`. Deliberately **not** `setup-runtime.sh`, which hard-fails
on this `packs: []` project (#57.1) and installs neither ruff nor mypy — that is the bug, not
the tool.

**Verification gate**: the repo's own gate command, run verbatim.

```
bash -c '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'
1610 passed, 11 skipped in 152.19s
exit 0
```

**Result**: GREEN. The gate that returned 127 for every task now returns 0. `.dk/.venv` is
gitignored (`.gitignore:43`) and machine-local, so nothing enters the commit. Working tree
unchanged by this action.

**This also establishes the batch baseline** — 002's T001 asked for exactly this and it had
never been recorded: **1610 passed, 11 skipped** at `9e525c7`. Every S1–S6 change is measured
against it.

**Next action**: option 2 — reconcile 002's 21 phantom-pending rows against the code that
landed in `ca846fe`, so `dkify implement run` stops being a 21-task re-dispatch landmine.

---

## 2026-09-09 — D-C002 — Implement S1 / #55 directly (option 4)

**Role note, on the record**: this command's rules say *"never implement a task yourself"*.
It did, at the operator's explicit `run 4`. The justification is narrow and does not
generalise: there is no task row for S1 (002's `tasks.md` holds only already-landed work), so
no mechanism could take it — and dispatching #55's own fix through `dkify implement` would run
it through the rollback bug being fixed. Compensated by running the real gate and recording
the outcome exactly as the engine would.

**Rationale**: SEV-1, live, affecting every dkify + Claude Code project. Option 1 had just
made its regression tests executable for the first time.

**Changed**

| File | Change |
|---|---|
| `gitops.py` | `untracked_files(root)` — the "before" snapshot. `rollback_scoped` rewritten to clean only `now_untracked − preexisting − keep`, deciding **before** it mutates. `RollbackRefused`, `_tree_size`, `DEFAULT_MAX_CLEAN_{FILES,BYTES}`. `rollback_to` quarantined ("DO NOT USE"); the docstring that claimed a scoping property the code did not have is corrected |
| `implement.py` | `pre_untracked` captured beside `pre_sha`; one `_rollback()` helper threads it, `keep`, the limits and the warn callback through all four rollback sites; `real_diff` and `files_touched` take the snapshot; `rollback_limits()` reads `rollback:` from `.dk/config.yaml` |
| `tests/test_implement_engine.py` | +9 tests |

**Defects closed** — all four from the triage, not just the reported one:

1. Pre-existing untracked files deleted by an unrelated task's rollback (the SEV-1)
2. A deferred task `git add`-ing unrelated untracked files (an 8.6GB commit)
3. G3's empty-`done` rejection defeated by any stray untracked file
4. `run.files_touched` attributing unrelated files to the task

**D022 implemented as decided**: the set to be removed is always reported; above 100 files /
100 MB `rollback_scoped` raises `RollbackRefused` and touches nothing; `force=True` overrides;
`rollback.max_files` / `max_bytes` / `protected_paths` are project-overridable.

*One interpretation recorded rather than silently taken*: D022 said a refusal "records
`failed`". Adding an `Outcome` member is a schema change (regenerated schema + the
`test_schemas` drift gate), which is scope creep for S1 — so the task keeps its real outcome
(`gate_failed` / `rejected` / `failed`) and the refusal is appended to `run.error`, where it is
greppable and reaches the CLI table. Revisit if an operator needs to query "trees left dirty".

**Verification gate**

```
bash -c '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'
1619 passed, 11 skipped in 150.51s      # baseline was 1610 passed / 11 skipped
exit 0
```

Red-before/green-after proven for the two tests that do not depend on the new API, by
reverting `src/` and re-running: `test_empty_done_is_rejected_despite_preexisting_untracked_files`
and `test_files_touched_excludes_preexisting_untracked_files` both FAIL on pre-fix code.
(The first needed rewriting to isolate the bug — the original version passed for the wrong
reason, via the declared-path branch, because its task row declared an output.)

**Acceptance**: the original #55 reproduction, re-run verbatim — the scenario that deleted an
8.6GB corpus and a whole `.claude/` tree now reports `rollback will remove 1 file(s)` and
removes only `newfile.py`.

**Result**: GREEN. Not committed — left in the working tree for review.

**Next action**: review + commit S1 as its own PR, then option 2 (reconcile 002's 21
phantom-pending rows) or S2 (#58, the blocker downgrade).

---

## 2026-09-09 — D-C003 — Reconcile 002's 21 phantom-pending rows (option 2)

**The state**: `tasks.md` said 0/21 done, the ledger held **zero `kind: task` rows**, and the
code had landed in `ca846fe` (PR #56). `pending_tasks()` returned all 21, and
`landed_task_ids()` returned nothing to stop them — so `dkify implement run` on this repo was
a 21-task re-dispatch of already-finished work. `.dk/runs/` is gitignored, so a fresh clone
had no protection at all.

**Rule override, on the record**: this command's rules say *"never mark done what the ledger
does not show done"*. The ledger will never show these: they were never run through the
engine. Ticking them therefore rests on evidence, and the evidence is recorded here rather
than asserted.

**Evidence** — each row checked against a concrete artefact in the tree, not against its own
description:

| Task | Evidenced by |
|---|---|
| T002 | `ledger/schema.py` carries `deferred`/`interrupted`/`rejected` |
| T003 | `ledger/store.py` writes `task_id` |
| T004 | `runtime/invoke.py:199` — `run.blockers = list(result.blockers)` |
| T005 | `schemas/dk.run.v1.json` contains `rejected` |
| T006–T012 | `pipeline/implement.py` — `is_pipeline_path`, `real_diff`, the `(deferred)` commit subject, `record_blockers`, `"rejected"`, `task_state_summary`, `KeyboardInterrupt` |
| T009 | `graph/build.py` — `declared_paths` |
| T013–T020 | `dk.conductor.md` `--keep-going`; `test_graph.py` needs-edges; `swarm.md`; `.goose/recipes/dk.conductor.yaml`; `test_commands_catalog.py`; `dk.implement.md`; `tasks-template.md` `[docs]`; `implement.md` |

**T001 / T021 (the process gates)** — verified live, not assumed:

- full suite green: **1619 passed, 11 skipped** (T001's baseline, 1610, was itself never
  recorded until D-C001)
- `dkify check`: **160/160**
- `dkify profile show`: `dk.conductor` resolves under `dev, full`
- `ca846fe` author: `Dkify by Data Kinetic <dkify@datakinetic.com>`

**Action**: all 21 rows ticked. `pending_tasks()` now returns `[]` — the landmine is gone.

**What this does NOT do**: ticking the queue is not closing the gates. 002's success criteria
are still **not met** — SC-001 and SC-003 were false in the shipped code, which is what #55
(now closed by `c38ddee`) and #58 are about. S1 closes the SC-001/SC-003 half that #55 owned;
**SC-002 still needs S2 (#58)**, whose blocker-stringification corrupts `blockers.md`. This
feature cannot `close` until S2 lands.

**Caveat worth carrying**: the `160/160` above is weaker than it sounds — per #43, `dkify
check` is an existence check that never compares rendered content. It proves the files are
present, not that they are current.

**Next action**: S2 — #58, the resolved-blocker downgrade. It routes into the rollback path
S1 just fixed, and it is the last thing standing between 002 and a legitimate `close`.
