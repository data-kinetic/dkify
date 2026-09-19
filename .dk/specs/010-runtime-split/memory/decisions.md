# Decisions — 010-runtime-split

Drafted 2026-09-19; **revised the same day** after pulling `main` to `697bf60`
and Carbon to `origin/main`. Four draft decisions turned out to describe work
already shipped; they are retained as invariants to preserve, marked *observed*.

| ID | Decision | Status |
|---|---|---|
| D201 | **`dkify.execution` is the single runner.** Carbon's providers are placement clients. | **observed** — already the architecture. `e2b-provider.ts` header: "E2B executes the same pinned dkify worker as local and ARC." Preserve; do not re-litigate. |
| D202 | Placement providers own where a job runs, credential delivery and streaming. They do not own admission, capacity or the result envelope. | **observed** — `arc`, `e2b` and `local` providers all drive `python -m dkify.execution`. Preserve. |
| D203 | `execution/contract.py` `COMMANDS` is **generated from the command catalog**, not a literal set. Not opened to arbitrary strings. | **locked, open** — still `{"dk.specify", …}`, five of twenty-three, at `contract.py:31`. |
| D204 | **`dk-` is the canonical command form on the wire; dotted is v1 legacy only.** `validate()` must *upgrade* v1 to the dashed canonical, not *downgrade* v2 to dotted. `to_v1_command()` survives only where a v1 response or a v1 telemetry record is emitted. | **locked, open** — see A-INV below. |
| D205 | The execution image is pinned by 40-char sha, carries a sealed CLI **and** a wheel depot, and asserts its own build provenance. | **observed** — `deploy/dkify/Dockerfile`, `.github/workflows/build-runner.yaml`, `/opt/dkify/runner-pin`. Preserve. |
| D206 | **No third run surface.** Pack verbs execute through `dkify.execution`, widened per D203. The hydrogen pack-catalog kit's D011 is amended: `/v1/catalog` survives as a read projection, `/v1/runs` does not. | locked |
| D207 | A per-agent render stays a full copy only where the agent CLI genuinely cannot resolve a pointer. Measure per agent; do not blanket-change. | locked |
| D208 | A headless run's outcome comes home through the result envelope and the ledger, never through git. This is why [009](../../009-config-state-authority/) is a hard prerequisite. | locked |
| D209 | `plan-before-edit.sh` becomes **feature-scoped** or is removed. A hook that passes unconditionally after day one is not a gate. | locked |
| D210 | Any new placement provider meets the `arc-worker.md` floor: atomic admission, 429/507/409, isolated `HOME`/tmp/XDG, watchdog, process-group termination, exclusive ledger ownership, non-inheritance of control secrets. | locked |
| ~~D211~~ | ~~Regenerate Carbon's `contracts/openapi.json` from the controllers.~~ | **withdrawn** — already done. `origin/main` has 126 paths including `/orgs/{orgId}/harness/{runs,scorecards}`. |

---

## A-INV — the inversion, stated precisely

This is the substance of D204 and the answer to "can we fix Carbon's API to use
the `dk-` format so we don't have to do the mismashing."

**Carbon already uses `dk-`.** Verified on `origin/main`:

- `schemas/dk.execution.v2.json` `properties.command.enum` is
  `["dk-clarify", "dk-implement", "dk-plan", "dk-specify", "dk-tasks"]`.
  The v1 schema's enum is the dotted set. **v2 is the dashed contract.**
- `apps/api/src/workers/run-queue.service.ts:491` emits `schema: 'dk.execution.v2'`.
- `packages/carbon-core/runs/commands.ts` exports `normalizeCommand` /
  `toV1Command` — a direct port of dkify's `command_names.py` — and
  `command-normalization.fixtures.json` pins `canonical: "dk-plan"`,
  `v1: "dk.plan"` for every input spelling.
- The only dotted command literals left in Carbon are one legacy test
  (`apps/api/__tests__/hosted-projection.test.ts:60`) and the **frozen**
  verification artifacts of the 2026-09-12 dkops pilot, which are historical
  records and correctly immutable.

**dkify is the side that converts backwards.** `execution/contract.py:46-53`:

```python
if request["schema"] == SCHEMA_V2:
    ...
    candidate["schema"] = SCHEMA                                  # v2 -> v1
    candidate["command"] = legacy_name(str(candidate.get("command", "")))
...
if candidate.get("command") not in COMMANDS:                      # dotted set
```

A correctly-dashed v2 request is downgraded to dotted purely so it can be
checked against a dotted allow-list — while `commands.py:54 canonical_name()`
says the canonical form everywhere else in dkify is dashed. The executor is the
one module whose internal canonical form runs against the grain of the package.

**The fix is one repo, not two.** Nothing in Carbon changes:

1. `COMMANDS` becomes the dashed canonical set, generated from the catalog (D203).
2. `validate()` **upgrades**: a v1 request is normalized to dashed and validated
   against the dashed schema; a v2 request is already canonical and needs no
   command rewrite.
3. `to_v1_command()` is called only where a v1 artefact is produced — the
   `dk.run.sync.v1` projection (`run_sync.py`) and any v1 response path.
4. The v1 schema, its dotted enum, and the frozen wire contract are untouched.

This deletes the mismatch rather than translating it, and it removes the reason
`.dk/pipelines/auto.yaml` and `execution/contract.py` disagreed about what a
command id looks like in the first place.
