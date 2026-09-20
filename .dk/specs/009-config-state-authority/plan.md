# Implementation Plan — Config and State Authority

**Date:** 2026-09-19
**Spec:** [spec.md](spec.md)
**Research:** [research.md](research.md)
**Implementation home:** dkify

## Summary

Turn `dkify.config` from a 105-line reader of one file into a small typed
registry over all of them, then move task execution state out of markdown
checkboxes and into `work_items`, leaving the checkbox as a rendered
projection.

**Technical approach:** a declarative schema registry beside `config.py`; one
resolver; a `command-id` type wired to `commands.available()`; a doctor check
generated from the registry; then a write-through path in
`pipeline/implement.py` and `pipeline/swarm.py` that replaces the
`ingest_work()` batch join.

## Technical context

| Dimension | Value |
|---|---|
| Language | Python >= 3.11 |
| New runtime deps | **none** |
| Touches | `config/` (was `config.py`), `doctor.py`, `check.py`, `store/work.py`, `store/db.py`, `pipeline/implement.py`, `pipeline/swarm.py`, `pipeline/auto.py`, `tags/`, `scaffold/` |
| Storage | existing `.dk/*.yaml`, existing `.dk/dkify.sqlite` |
| Tests | pytest; fixture project reproducing the 2026-09-19 `auto.yaml` break. See **Baseline** below before reading a local failure as yours |
| Migration | in-place, idempotent, no user action required |

## Constitution

Honour dkify principles: simple, complete, senior. Fail closed on manifests. No
speculative layer — every field type in the registry exists because a real
field needs it. One interpreter. Secrets never under `.dk/`.

## Phases

### Phase 0 — Reproduce and pin the defect (half day)

**Landed in #199.** T001-T003.

- Fixture overlay with `.dk/pipelines/auto.yaml` naming dotted commands —
  `tests/fixtures/dotted_auto/`, applied by `tests/fixtures/__init__.py:overlay()`.
- T002 — the brief reaches specify. Before Phase 1 it did not: `load_pipeline`
  stored `command:` verbatim, so `phase.command == "dk-specify"` was False and
  specify was handed `feature or ""`. (The line was `pipeline/auto.py:358` on
  `b6662c8`; Phase 1 moved it. Locate it by the comparison, not the number.)
- T003 — `dkify doctor` reports the finding. It still says `0 to fix`; the check
  is Phase 3's (T032), so these stay red until then.

**Gate:** four red tests describing the observed 2026-09-19 behaviour — one for
T002, three for T003 (the structured finding, the user-visible `0 to fix`
output, and the legacy-dotted warning case of US-1).

**How they are red.** Each carries `xfail(strict=True)` rather than being left
plainly failing, so the suite gate stays green while the reproduction still
fails on arrival (`pytest --runxfail` prints the real assertions). `strict`
makes the suite go **red on XPASS**, so the marker cannot outlive the defect:
the phase that fixes one of these removes its marker in the same commit, and
forgetting to is a CI failure rather than a silent loss.

### Phase 1 — Schema registry and resolver (2-3 days)

**Landed in #202.** T010-T017.

- `config/registry.py`: one declaration per `.dk` config file — path, owner
  module, schema, field types.
- `config/types.py`: `command-id`, `path`, `agent-id`, `model-alias`,
  `duration`, `bool`, `enum`.
- `config/resolve.py`: the four-layer precedence of D103, and provenance
  capture (layer, file, line) for `explain`.
- `command-id` calls `normalize_command()` and warns on a dotted legacy value.
- Keep `read_config()` as a thin compatibility shim so the 22 existing importers
  keep working unchanged.

Plus the two additions `.dk/plans/2026-09-20-009-first-sequencing-and-execution.md`
makes to this phase, both of which landed:

- `scope: project | machine` on every registry entry, extending FR-004's
  precedence to `default < machine < file < env < flag`. Project beats machine
  where they overlap; today nothing overlaps, so the rule exists to decide the
  first case rather than leave it to whoever writes that loader.
- `config/versioning.py`: a version gate that degrades in one direction —
  migrate a lower version forward through a declared chain, refuse a higher one.
  `namespace.py` was the first instance and is fixed.

And one thing deliberately **not** done: D-A (SQLite vs JSONL for
machine-global append-only records) is Phase 5's. `ConfigFile.record` names the
three record types that will need it and carries no authority, so Phase 5 has
the list without Phase 1 having voted.

**Gate:** **T002** green and its `xfail` marker removed. Every existing config
test still passes.

Not *all* of Phase 0: T003's three tests assert a `doctor` check that Phase 3
(T032) builds, so they stay red through Phases 1 and 2 by design — `tasks.md`
places their fix at **T034**, and that is the finer-grained authority. An
earlier draft of this gate read "Phase 0 tests green", which no amount of
Phase 1 work could satisfy.

### Phase 2 — Migrate the 31 ad-hoc loaders (2-3 days)

- Replace direct `yaml.safe_load` on a `.dk` path with a registry read.
- `load_pipeline` in `pipeline/auto.py` still reads its own file, but the
  **command field is already typed** — Phase 1 (T013) routed it through
  `CommandId`, which is what made T002 green. What is left there is moving the
  *file read* onto `dkify.config.resolve.load`, and deleting the hand-rolled
  `on_fail` / `max_retries` / `guard` validation that `AUTO_SCHEMA` now
  duplicates. Do not re-fix the normalization; it is done.
  (`tests/test_config_resolve.py:test_a_dotted_auto_yaml_loads_through_the_registry_with_a_deprecation`
  already asserts the registry path works, so this migration is a deletion
  rather than a discovery.)
- **The work surface is the untyped list.** Thirteen entries are registered with
  `schema=None`, pinned by `UNTYPED` in `tests/test_config_registry.py`. Each
  one is typed by the tranche that migrates its loader — that test is the
  progress bar, and it can only shrink.
- Modules whose `yaml.safe_load` targets something other than a `.dk` config
  file (agent config, pack manifests) are out of scope and stay.

**Gate:** no direct `yaml.safe_load` of a registered `.dk` path outside
`config/`. Enforced by a test that greps the tree.

### Phase 3 — `dkify config` and the doctor check (1-2 days)

- `dkify config get|set|validate|explain`.
- `doctor` check generated from the registry: every typed field resolves.
- `check.py` stops asserting mere existence of `extensions.yml`.

**Gate:** T003's three tests go green (T034) and their `xfail` markers come
off. They already name the shape: finding code **DK006**, reserved in Phase 0
and documented in `tests/test_doctor_config.py`.

Note the two cases are *different findings*, which the original one-line gate
blurred: an **unresolvable** id (`dk-speciffy`) is an `error` with the closest
match and a non-zero exit, while a **legacy dotted** id resolves and is a
`warn` naming the file and the new spelling (FR-006, US-1). The dotted fixture
alone does not fail `doctor`; it must not be silent either.

### Phase 4 — Dead config (1 day)

- `extensions.yml`: implement `hooks.after_<phase>` against the existing
  pipeline phase boundaries, or remove from `scaffold/artifacts.py:46` and the
  seeded set. Decide in the PR; do not carry.
- `tags.yaml applies_to`: enforce or delete. NOTE, corrected during Phase 4: this
  says `tags/check.py`, and it could never have been enforced there. `applies_to`
  is a field of `Budget`; `check.py` runs `Tag.enforce` checks and never reads a
  budget. It is enforced in `TagFile.budget()`, which all five consumers go through.
- CI check: a registry key with no reader fails the build.

**Gate:** no schema key without a reader.

### Phase 5 — State authority (3-4 days)

- `work_items` gains `actor`, `source` (`run` | `manual` | `reconcile`) and
  `line_sha`; a new `task_files` table carries the per-feature `tasks_sha`.
  NOTE, corrected at the start of Phase 5: this bullet used to put a "per-feature
  `tasks_sha` row" on `work_items`, which disagrees with T050 and with T055's
  "file sha vs `task_files.tasks_sha`, located by `line_sha`". A per-FEATURE fact
  does not belong on a per-ITEM row; tasks.md has the coherent shape and is what
  is built.
- Write-through in `pipeline/implement.py` and `pipeline/swarm.py`: the
  transition that completes, blocks or rolls back a task writes `work_items`
  and re-renders the checkbox together.
- Re-render reuses `_TASK_LINE`'s existing capture groups, preserving every
  byte outside `mark` (FR-017).
- Hand-edit detection: compare `tasks.md` hash to `tasks_sha` on load; a
  difference in a `mark` position becomes an operator verdict recorded with
  actor and timestamp, following `reconcile_phase` in `pipeline/auto.py` (line 55 on `b6662c8`, 57 today —
  find it by name).
- `dkify store status`: drift report, both sides, remedy, non-zero exit.
- `ingest_work()` is retained as a repair tool only, documented as such.

**Gate:** after an implement run, `dkify implement status` is correct with no
intervening `dkify store ingest`. A hand tick and a ledger run never disagree
silently.

### Phase 6 — Migration and docs (1 day)

- `dkify upgrade` normalizes dotted `command-id` fields in project-owned config
  and reports each rewrite. This is the migration the 2.5.1 rename omitted.
- `docs/tech/config.md`: the registry, the precedence, the field types.
- `docs/unified-runtime.md`: correct the authority statement to D106.

**Gate:** upgrading a 2.4-era project rewrites its `auto.yaml` and says so.

## Baseline

`.dk/.venv/bin/python -m pytest -q` on `main` at `a523ae9` (Phase 0 + Phase 1
landed), Linux, bytecode pre-warmed:

**2693 passed / 28 skipped / 3 xfailed**, plus 2 failures that are
environmental and not yours:

| failure | cause |
|---|---|
| `test_repo_remote_read_is_read_only` | asserts a `git@github.com:` origin; fails on an HTTPS clone |
| `test_parent_observes_budget_halt_from_real_direct_child` | needs `openai` from the `[runtime]` extra |

The 3 xfails are T003's, and they are supposed to be there until Phase 3.

**On a checkout predating #204, pre-warm the bytecode cache.** The suite used
to poison its own cache: `dkify.execution.limited` set `RLIMIT_FSIZE` on its
children, which then wrote truncated `.pyc` into the *shared* venv, and 7
unrelated tests failed with `EOFError: marshal data too short` — 9 failures
where there are 2. Fixed in **#204** (#201): the worker now runs with `-B` and
`PYTHONDONTWRITEBYTECODE`, so a cold run is clean and no pre-warm is needed.

Before that commit, or if truncated `.pyc` are already on disk from an older
run, clear them once:

```sh
find . -name __pycache__ -type d -prune -exec rm -rf {} +
```

Do **not** reach for `PYTHONDONTWRITEBYTECODE=1` on the whole suite as a
workaround — it propagates to every child and breaks 28 other tests. CI was
never affected, so **CI remains the authority** when a local run disagrees.

> An earlier revision of
> `.dk/plans/2026-09-20-009-first-sequencing-and-execution.md` recorded the
> baseline as *2599 passed / 52 skipped*. That was taken on macOS, where
> `requires_delegated_execution` skips the subreaper tests — which is both why
> the skip count differs and why that machine never hit the truncation above.
> It was never reachable on Linux or CI.

## Risks

| Risk | Mitigation |
|---|---|
| The compatibility shim hides a migration that never finishes | Phase 2 gate is a tree-wide grep test, not a convention |
| Re-rendering `tasks.md` mangles a hand-formatted file | FR-017 + byte-preservation test on a fixture with unusual spacing |
| Hand-edit detection fires on an unrelated edit to the same file | Hash per task line, not per file, for the verdict path |
| Scope creeps into moving spec prose into SQLite | D112, NG-002 |

## Out of scope

Everything in NG-001..004. The runner split is [010](../010-runtime-split/).
The pack catalog is the hydrogen kit.
