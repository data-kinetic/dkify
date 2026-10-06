# SC-006 green on the PR head — 017-run-v3-context-mode `[FROZN]` `[NOLOG]` `[NOHRN]`

**Task**: T040 (2026-10-06). **Head**: `883ce866` (`dkify: merge 017-run-v3-context-mode/T044`).
**Base**: `origin/release/3.0` at `d61991ae` (the local ref: `git fetch origin release/3.0` had no
access from this worktree, so the base is the last fetched one; it is also the merge base).

The worker ran items (2)–(5) on that head. It did not run the suite: one Bash call is capped
at 600 s and the suite takes ~925 s at 3 xdist workers.

## (1) Full suite — the gate record of the last task landed before this one (T044)

Read from the ledger (`.dk/dkify.sqlite`, `runs` ⋈ `gates`). `stdout_tail` is not a ledger
column, so the `N passed` line comes from the same run's `run.json` `gates[]`.

| field | value |
|---|---|
| run id | `2026-10-06T16-01-47Z-dk-implement-c857d02b310e` (parent `2026-10-06T16-01-46Z-dk-implement-c857d06ad5ec`) |
| task / outcome | T044 / `done`, commit `a9246ff6` |
| gate | `pytest` |
| `command` | `env -u VIRTUAL_ENV COLUMNS=80 uv run --quiet --extra dev --with-editable 'templates/scaffold-distributor[dev]' python -m pytest tests -q -p no:cacheprovider -n auto --dist worksteal < /dev/null` |
| `exit_code` | `0` |
| `elapsed_ms` | `927241` |
| `stdout_tail`, last line | `7198 passed, 61 skipped, 6 warnings in 925.21s (0:15:25)` |

The gated tree is the head's code: `git diff --stat a9246ff6 883ce866` is one line in
`memory/blockers.md` and nothing else.

**T040's own gate** re-proves the suite on the PR head, the tree carrying `green.md`. T040
cannot quote it, because the gate runs after the worker exits. The operator quotes that record
(`.dk/runs/<T040 run id>/run.json` `gates[]`) in the PR body.

## (2) Schema drift

```
$ uv run … python -m dkify.schemas --check
[schemas] OK — 26 schemas match the source.
exit=0
```

## (3) Frozen schemas

```
$ python3 .dk/scripts/check-frozen-schemas.py
exit=0

$ git diff --stat origin/release/3.0...HEAD -- .dk/scripts/check-frozen-schemas.py \
    schemas/dk.execution.v2.json schemas/dk.run.sync.v2.json schemas/dk.run.v2.json schemas/dk.routing.v1.json
(empty)
```

`PINNED` and the four frozen schemas are untouched. What the PR does change under `schemas/` is
`schemas/dk.run.v3.json` (new, +365) and `schemas/dk.run.v1.json` (+49), the additive
regeneration of plan B3 (T006, `5e88ce23`). Neither is pinned.

## (4) Tag checks

```
$ uv run … dkify tag check
│ ✓  │ [NOLOG] │ grep    │        │
│ ✓  │ [FROZN] │ command │        │
│ ✓  │ [NOHRN] │ command │        │
exit=0
```

## (5) No ELv2 package data in the wheel

```
$ uv build --wheel --out-dir $TMP
Successfully built …/dkify-3.0.0rc4-py3-none-any.whl
$ python3 -c '<list the zip; filter context_mode/, context-mode, package-lock.json>'
entries: 979
context_mode/ | context-mode | package-lock.json entries: []
```

Every entry with "context" in its name predates this feature: `dkify/context_cli.py`,
`dkify/runtime/local_context.py`, `dkify/scaffold/context.py`,
`dkify/templates/packs/ci/runtime/ci/context.py`,
`dkify/templates/scaffold/spec-context-template.md`,
`dkify/templates/scripts/update-agent-context.sh`. `git grep -n context_mode -- src` is empty
(exit 1).

## Beyond the task row: CI's hygiene job, run locally

SC-006 also names CI's secret-shape hygiene job (`.github/workflows/ci.yml`, `hygiene`). The
worker ran its three steps on the head, with the job's own patterns and exclusions:

```
$ git grep -nE '(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY)' -- . <the job's 4 exclusions>
exit=1   (no match)
$ git ls-files --error-unmatch .env.local
exit=1   (not tracked)
$ git grep -nE '(/Users/|/home/)[a-z]' -- templates/ <the job's 2 exclusions>
exit=1   (no match)
```

## Not covered here: the wheel-mode suite

SC-006 also names the wheel-mode suite: CI's `wheel-build`, then `wheel · py3.12 · N/6`, the
whole suite against the installed wheel. That is a second full-suite run, so the worker cannot
run it. It runs on the PR, and the operator confirms it green in the PR's checks.
