# Research: 827-tag-catalog

Each entry: the question, the decision, why, and what it beat. Entries marked **S1** are answered by the Stage 1
probes before the code that relies on them is written; the plan is built so that either answer keeps every rule
safe (an unanswered attribution rule only means a rule runs its real command).

## R1 — One catalog file or one file per id

**Decision**: keep the one packaged `share/data/tags.toml` and its reader; add `major` and `params`.
**Rationale**: `tags.catalog()` already reads only packaged data ("what `tag add` copies is what this version
tested"), so an entry's meaning is fixed by the build and a proof can bind to the build. A per-id reader and a
`[stack.*]` selector cost about 40 core lines for no consumer-visible gain.
**Alternatives**: `share/tags/<ID>.toml` per entry with `[stack.*]` sections (the dk-alchemy-v3 contract's proposed
shape) — proposed as departures (1) and (2) in `contracts/dkav3-deviations.md`; +40 lines if refused.

## R2 — Placeholder syntax

**Decision**: `{{name}}`, substituted only in `command`, `file_exists`, scope globs and `proven_by` items; two
built-ins `{{python}}` and `{{dkify_data}}`.
**Rationale**: regex quantifiers (`{3,8}`) and shell (`${VAR}`, `{ …; }`) use single braces; grep patterns are never
substituted, so a pattern can never be changed by a parameter.
**Alternatives**: `{name}` (collides with regex and shell); `$name` (collides with shell); Jinja (a dependency).

## R3 — JUnit attribution and suite-level errors (**S1**, T003)

**Question**: which attribute ties a testcase to its source file, and how is an `afterAll` / teardown failure
surfaced, in pytest 9.1.1 (this repository's lock; `junit_family` default `xunit2` and `xunit1`) and vitest 5.0.5
(dk-os's lock; the `junit` reporter with and without `addFileAttribute`)?
**Known before the probe**: pytest's `xunit2` is documented to omit `file` and `line`; `classname` is the dotted
module path plus class. vitest's JUnit reporter names each testsuite by its file path and can add a `file`
attribute. Neither runner's afterAll / module-teardown surfacing is verified.
**Decision**: the verifier's attribution rules are exactly those the probe shows are needed (`contracts/proof-
envelope.md` §Attribution lists the candidates); the probe's XML becomes `tests/fixtures/junit/` and the S4 tests run
on it. If vitest cannot surface an afterAll failure, its reports are treated as unable to prove suite-level health
(rules run their real command) and dk-os keeps its interim script for those tags (design §9).
**Alternatives**: Vitest JSON reporter (dk-os's interim format) — N5: JUnit only.

## R4 — `RUNNER_TEMP` lifetime (**S1**, T004/T005)

**Question**: is `$RUNNER_TEMP` empty at the start of every job and gone after it, on GitHub-hosted runners and on
the self-hosted pool?
**Known**: GitHub documents per-job cleaning of the runner temp directory. On the self-hosted pool each job runs in a
fresh just-in-time runner container started with `docker run --rm`, whose `_work` directory (which holds
`_work/_temp`) is a tmpfs (`.github/runners/dk-runner.sh:67-72`; `.dk/ground/tag-catalog.md`). So the property holds
by construction from source reading; it has not been observed in a run.
**Decision**: rely on it, and keep the verifier independent of it anyway: run, job, runner and attempt are all bound,
so a leftover file from another job is rejected. T004 records the source evidence; T005 (held for Philipp's go-ahead
to push a probe branch) observes six sequential jobs listing `$RUNNER_TEMP` at start.
**Alternatives**: store proofs in the workspace (a PR's tree could ship one); in an artifact (crosses jobs, D067).

## R5 — Tree identity

**Decision**: copy the real index to a temporary `GIT_INDEX_FILE`, `git add -A`, `git write-tree`; None when
`git ls-files -v` shows an assume-unchanged (`h`) or skip-worktree (`S`) entry.
**Rationale**: covers tracked edits and untracked non-ignored files, reuses stat data so only changed files are
hashed, and never touches the real index. Flags that hide changes from git make the id meaningless, so they refuse.
**Alternatives**: `git stash create` (misses untracked files); hashing files in Python (slow, re-implements git).

## R6 — A deleted or renamed path forces a full run

**Decision**: add "any changed path was deleted or renamed" to the force-full conditions (not in the design's list).
**Rationale**: `changed_files` drops paths that no longer exist, so a deletion contributes nothing to scope; a
narrowed run would skip the very rule (for example a `proven_by` rule whose test file was deleted) that should fail.
dk-alchemy-v3's selection contract makes the same choice for deleted or renamed modules. Every doubt falls back to
more checking.
**Alternatives**: treat the old path as changed (scopes would match a path that no longer exists, but rules read
files, so the deletion is still invisible to most of them).

## R7 — Where the parameters of a fixture live

**Decision**: one `share/data/tag-tests/<ID>/params.toml` beside `control/` and `violation/`, used by both.
**Rationale**: the fixture tree, not the parameters, must make the difference; one file cannot differ between the
two. It sits outside the copied trees, so it never appears in the temporary repository the self-test checks.
**Alternatives**: a `params.toml` inside each fixture directory (two files that could drift; copied into the tree).

## R8 — NOENV's check shape

**Decision**: a grep for any non-empty line, scoped to `**/.env`, `**/.env.local`, `**/.env.*.local`, over
non-ignored files.
**Rationale**: the self-test copies fixtures into a fresh repository without `git add`, so the seed's
`git ls-files .env .env.local` could never fail on a fixture; `tags.all_files` lists tracked files and untracked
non-ignored ones, so a tracked `.env` and one about to be tracked both fail, and an ignored local `.env` passes.
**Alternatives**: the seed's command verbatim (unprovable by fixture); `file_exists` (fails every developer's ignored
`.env`).

## R9 — TYPED moves to Stage 2

**Decision**: Stage 2 redefines TYPED@1 as the first parameterised entry, with its fixtures, `params.toml` and the
constitution template's C-08 note.
**Rationale**: Stage 2 needs one real parameterised entry to prove parameters end to end, and TYPED is the entry
whose meaning changes. Doing it there means `constitution apply C-08` never points at a missing or half-defined
entry between stage merges. Its Python fixture (`src/util.py`) is replaced by a marker file, saving a few core lines.
**Alternatives**: redefine TYPED in Stage 3 with the other entries (an intermediate main where TYPED@1 means the
annotation grep, or does not exist).

## R10 — Catalog batches cannot run in parallel lanes

**Decision**: Stage 3's three entry batches run one after another; Stage 3 as a whole runs beside Stage 4.
**Rationale**: every batch edits `share/data/tags.toml`, and two rows declaring the same file never share a wave.
Stage 3 (`tags.toml`, `tag-tests/`, `share/data/checks/`, the dictionary tests) and Stage 4 (`proof.py`,
`tags.run_rule`, `cli.py`, the schema, proof tests) share no file, so they can be built in two worktrees from the
Stage 2 merge (plan.md, Rollout).
**Alternatives**: split `tags.toml` per batch (a multi-file reader, against R1); one big row (a 6–8 hour row).

## R11 — Cost of reading the catalog on every edit

**Question**: the per-edit hook resolves references and checks collisions, so it reads the catalog on every edit.
**Decision**: `lru_cache` the parsed catalog per process and measure in T002 (hook p95 with 27 entries, against
`HOOK_P95_MS = 80`). The hook prints no collision warning.
**Alternatives**: skip resolution per edit (references would not run per edit; worse).

## R12 — Core line cost and the ask (**S1**, T002/T006)

**Known**: `CORE_LINES` 18,350; `src/dkify` 18,324 on 75c944f1 (26 free). The architecture pass estimates ≈ 248
lines (range 215–295): resolve 40, `run_rule` hook/built-ins/seconds 10, self-test/list/add/`--param`/
`changed_files(base)`/cache 16, `proof.py` 105, `check --changed`/mode/selftest-first/empty PASS/seconds 33,
config/cli/constitution 4, packaged parsers 30, `.py` fixtures ≤ 10. This plan adds the deleted/renamed condition
(+2) and `constitution apply --param` (+3), and removes TYPED's Python fixtures (≈ −4): ≈ 250. The friction
re-baseline (824–826, 743 and the trim PR) leaves about 40 free, so the raise is "measured catalog lines − 40":
≈ 18,560 at 250, **≈ 18,610 at the 300-line ceiling**.
**Decision**: T002 prototypes the pieces in a scratch worktree and measures each; T006 writes one combined ask with
the measured number plus about 30 lines of slack, and the two trims Nick may take instead (`check --trace` move −53,
the pnpm-12 hint −29). T007 applies his ruling. Nothing in Stages 2–6 lands over the ruled cap.

## R13 — Pinning the shipped workflow templates

**Decision**: pin every `uses:` in `github-ci.yml`, `platform-compat.yml` and `platform-pin-update.yml` by commit with
the version in a comment, and prove it by running ACTPIN@1 over them.
**Rationale**: a consumer adopting ACTPIN@1 would otherwise fail on the workflows dkify renders into it. This is the
pinning half of dkify#859.
**Alternatives**: pin only `github-ci.yml` (the other two then fail ACTPIN in every consumer that renders them).

## R14 — `proof run` output

**Decision**: `proc.run(argv, stdout=None, stderr=None)` so the wrapped test's output streams into the CI log.
**Rationale**: wrapping a test step must not hide its output or change its exit code.
