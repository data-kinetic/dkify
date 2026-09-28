# Quickstart — 030-dkv3-fortnight

For a developer (or agent) picking up one stage of this feature cold.

## 1. Set up

```bash
cd dkify
uv venv .dk/.venv && uv pip install --python .dk/.venv/bin/python -e ".[dev]" \
    -e "templates/scaffold-distributor[dev]"
.dk/.venv/bin/pytest -q -x           # baseline: must be green before you start
.dk/.venv/bin/dkify --version        # dogfood this binary, not a PATH one
```

Stage 1 also needs the vendored Plane client's test dependencies:

```bash
uv pip install --python .dk/.venv/bin/python -e "templates/scaffold-orchestrate[dev]"
.dk/.venv/bin/pytest templates/scaffold-orchestrate/tests -q
```

## 2. Pick the stage

Read, in order:

1. `spec.md` — the stage's user stories and FRs.
2. `plan.md` — the stage's component list, files and exit gate.
3. The brief section cited by the stage: `briefs/00-dkv3-dkify.md` §DKOSPLAT-n. The reuse map
   there is binding (`[NODUP]`).
4. The owning file named in the plan's *Requirement homes* table. The exit-gate line goes
   there.
5. Lessons L014, L025, L033, L034, L036 and L038 in the nk kit (`~/.dk/nk/memory/lessons.md`),
   and this repo's `.dk/memory/lessons.md`. In particular, read "A probe's silence is not a
   pass" (2026-09-27).

Branch: `feat/030-s<N>-<slug>` off `origin/main`, one branch per stage, and one PR titled
`[DKOSPLAT-n] <conventional subject> — <owning id>`.

Once Stage 3 is on `main`, export the feature, or run tasks under `dkify implement`, which
exports it for you:

```bash
export DK_FEATURE=030-dkv3-fortnight
```

## 3. Red first

Every stage starts by writing its planted-violation test and running it against `origin/main`
to capture the failure you will quote in the PR (`[PROOF]`, SC-001):

```bash
git stash -u && git checkout origin/main -- src templates    # or use a scratch worktree
.dk/.venv/bin/pytest tests/<the new test>.py -q               # expect FAIL; quote it
git checkout - -- src templates && git stash pop
```

Use a worktree (`git worktree add /tmp/030-red origin/main`) rather than the checkout trick
when the test file imports new symbols.

## 4. Build, then regenerate

After changing any source that `dkify upgrade` renders (`templates/commands/*.md`,
`agents/claude.py` hooks, `scaffold/context.py`, `templates/scaffold/*`), regenerate and never
hand-merge:

```bash
.dk/.venv/bin/dkify upgrade
.dk/.venv/bin/dkify upgrade --check          # must say up to date (FR-007)
python -m dkify.schemas                      # when a schema builder changed
python3 .dk/scripts/check-frozen-schemas.py  # must exit 0 in every stage
.dk/.venv/bin/dkify tag check --severity error
```

## 5. Exit gate

1. Write the stage's exit-gate line into its owning file (plan, *Requirement homes*).
2. Run the stage's probe exactly as written there, and quote it.
3. Run the new gate against your own branch (L025). For example: Stage 3's hook on your own
   edits, `dkify attribution check --range origin/main..HEAD` for Stage 5, and `dkify feature
   verify --strict` on this repo for Stage 2.
4. Append one entry to `docs/releases-3.0.md` before the 3.0.0 tag, or to the next release's
   notes after it. Never bump the version.
5. Leave any human-held or cross-repo half as an unchecked box.

## 6. Close the stage (Stage 2 onward)

```bash
.dk/.venv/bin/dkify feature evidence 030-dkv3-fortnight --stage <N> --pr <PR#>
.dk/.venv/bin/dkify feature verify 030-dkv3-fortnight --strict
```

Then `/dk-stage close`. It refuses to write ✅ when evidence recording failed.
