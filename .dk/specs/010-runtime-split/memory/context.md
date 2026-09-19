# Context — 010-runtime-split

**Opened:** 2026-09-19
**Revised:** 2026-09-19, after pulling `main` to `697bf60` (was written against a
2.2.0rc3 checkout; see "Corrections" below — most of the original finding was
already fixed upstream).
**Repo:** dkify (implementation home; Carbon is a consumer)
**Depends on:** [009-config-state-authority](../../009-config-state-authority/)

## Why this exists

The ask was: "split the local agent-friendly file harness from the packaged
dkify function, so the packaged version is designed to run headless in E2B or
ARC, and the `.dk` and linked skills populated in the repo can be optimised for
speed."

**The runner half of that split is already built.** What remains is a much
smaller feature than the original draft of this spec assumed.

## Corrections to the first draft (2026-09-19)

The first draft was written against `~/Code/dkify` at `bf272cb` (2.2.0rc3) and
`~/Code/carbon` at `3ca8e94` (2026-09-10). Both were badly stale — dkify by 34
commits, Carbon by 381. After pulling, four findings did not survive:

| Draft claim | Reality on `main` |
|---|---|
| `arc-provider.ts` is a 100-line stub | **145 lines, implemented** — real `POST`/`DELETE` against `/executions/{internalRunId}/{attempt}` with Bearer auth |
| `e2b-provider.ts` shells out to `goose run` | **It runs the dkify worker**: `python -m dkify.execution prepare … && python -m dkify.execution run …`, against a pinned `/opt/dkify/runner-pin` |
| There is no execution image | **`deploy/dkify/Dockerfile` exists** — built per commit by `.github/workflows/build-runner.yaml`, published to GHCR pinned by 40-char sha, carrying both a sealed CLI and a wheel depot, with build-provenance assertions |
| Carbon's `contracts/openapi.json` omits `/harness` | **126 paths, harness included.** Already fixed |

The draft's D201 ("`dkify.execution` is the runner") and D202 ("Carbon keeps
placement, loses execution semantics") were not proposals. They are **already
the architecture**, and the file header of `e2b-provider.ts` says so:

> `// [NOLOG] E2B executes the same pinned dkify worker as local and ARC.`

They are retained as decisions to *preserve*, not to implement.

## What is actually verified on `main` @ 697bf60

### The one live gap in the runner

```python
# src/dkify/execution/contract.py:31
COMMANDS = {"dk.specify", "dk.clarify", "dk.plan", "dk.tasks", "dk.implement"}
```

**Five of twenty-three commands**, as a literal set, while `contract.py:8-9`
already carries both `dk.execution.v1` and `dk.execution.v2` and `:46` handles
the v2 downgrade path. The executor's plumbing is version-aware and its
allow-list is hand-maintained. This is the hydrogen pack-catalog kit's I-002,
and it is the only thing standing between the existing runner and every command.

### Three placement providers already converge on it

`packages/sandbox/` on Carbon `main`: `arc-provider.ts`, `e2b-provider.ts`,
`local-provider.ts`, `runner-provider.ts` (245 lines), plus
`execution-session.ts`, `execution-validation.ts`, `execution-credentials.ts`
and a vendored `contracts/` carrying `dk.execution.{v1,v2}`,
`dk.execution.result.{v1,v2}`, `dk.execution.event.{v1,v2}` and `generated.ts`.

This makes the "no third run surface" decision **stronger** than when it was
drafted: three providers and two schema versions already agree on one executor.
Adding `/v1/runs` now would fork a convergence that has already happened.

### The project-side findings, which do survive

Measured in `~/hydrogen` on 2026-09-19 and unaffected by the pull, because they
are about what a *project* carries rather than what the package ships:

| Measure | Value |
|---|---|
| `.dk` on disk | **124 MB** |
| of which `.dk/.venv` | **123 MB** |
| `.dk` actually committed | 670 KB / 123 files |
| Canonical command bodies `.dk/commands/*.md` | 101 KB |
| Same bodies rendered per agent | **x4** (`.claude`, `.cursor`, `.codex`, `.goose`) |
| e.g. `dk-plan` across all surfaces | 4 copies, 29 KB |
| Always-on agent context (23 skill descriptions) | 5.5 KB |

Context load is roughly 3k tokens and is **not** the bottleneck.

Note the image already handles the venv question correctly and by design — the
Dockerfile is explicit that it is "both a runnable CLI and a wheel depot", so a
consumer installs the pinned bits into its own venv rather than receiving one.
`DK_VENV` is named there as "a make knob, `.dk/make/common.mk:38`". The seam is
intact and must not be regressed.

### One hook that gates nothing

`.claude/hooks/plan-before-edit.sh` is a PreToolUse hook on `Edit|Write` that
tests whether *any* `.dk/specs/*/plan.md` exists anywhere in the project. Once a
single feature has a plan it passes for every edit forever. dkify's own
`tag-check.sh:7` says so: "`/dk-specify` creates one on day one, after which it
passes forever."

### Small defects found in passing (verified on `main`)

- `pipeline/auto.py:65` — `parent.get("command") not in ("dk-auto", "dk-auto")`.
  Duplicated tuple element; one was evidently meant to be legacy `"dk.auto"`.
  `reconcile_phase` cannot address a pre-rename run.
- `agents/goose.py:459` — `sorted(recipes_dir.glob("*.yaml"))` registers **any**
  file in `.goose/recipes/` as a slash command. A stale `dk.status.yaml`
  survived the 2.5.1 rename in a live project and kept `/dk.status` registered.
  `.goose/slash-commands.yaml` is not manifest-tracked, so `upgrade` cannot
  prune it.
- `agents/goose.py:18, 440, 469` — docstrings and the emitted header still say
  `/dk.*`.

## Constraints carried from dkify

- The image is pinned by 40-char sha, never a moving tag (DA-15). Anything this
  spec adds honours that.
- The v1 wire contract is frozen; `dk.execution.v2` is the current envelope and
  `contract.py:46` downgrades to v1.
- Credentials never enter the execution ledger.
- No new runtime dependency without a stated trade.
