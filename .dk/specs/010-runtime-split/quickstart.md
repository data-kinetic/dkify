# Quickstart — 010-runtime-split

## Read this first

The first draft of this spec proposed building a headless runner. **It already
exists.** The draft was written against a checkout 34 commits behind dkify and
381 behind Carbon. After pulling, four findings did not survive — see
[memory/context.md](memory/context.md) "Corrections".

What is real:

- `python -m dkify.execution` with `prepare` / `run` / `serve`.
- `deploy/dkify/Dockerfile` — per-commit image, GHCR, pinned by 40-char sha,
  sealed CLI plus wheel depot, build-provenance assertions.
- Three Carbon placement providers (`arc`, `e2b`, `local`) all driving it.
- Carbon's API **already uses `dk-`**: `dk.execution.v2`'s command enum is
  `["dk-clarify", …]` and `run-queue.service.ts:491` emits v2.

## The one thing to understand

**The mismatch is inside dkify, not between dkify and Carbon.**

```python
# execution/contract.py:46-53 — a correct dashed request, converted backwards
if request["schema"] == SCHEMA_V2:
    candidate["schema"]  = SCHEMA                       # v2 -> v1
    candidate["command"] = legacy_name(candidate["command"])   # dk-plan -> dk.plan
...
if candidate.get("command") not in COMMANDS:            # {"dk.specify", ...}
```

Meanwhile `commands.py:54 canonical_name()` says dashed is canonical everywhere
else in the package. The executor is the one module running against the grain.

**Fix:** dashed `COMMANDS`, generated from the catalog; upgrade v1 instead of
downgrading v2; `to_v1_command()` only where a v1 artefact is emitted. The v1
schema, `dk.run.sync.v1` and the entire Carbon repo are untouched.

## See it for yourself

```sh
cd ~/Code/dkify
sed -n '31p;46,53p;79p' src/dkify/execution/contract.py
python3 -c "import json;print(json.load(open('schemas/dk.execution.v2.json'))['properties']['command'])"
# -> {'enum': ['dk-clarify', 'dk-implement', 'dk-plan', 'dk-specify', 'dk-tasks']}

cd ~/Code/carbon
git show origin/main:packages/carbon-core/runs/command-normalization.fixtures.json | head -3
```

## Read in this order

1. [memory/context.md](memory/context.md) — corrections, then what is verified
2. [memory/decisions.md](memory/decisions.md) — D201-D210, and **A-INV**
3. [spec.md](spec.md) / [plan.md](plan.md) / [tasks.md](tasks.md)
4. [contracts/runner.md](contracts/runner.md), [contracts/surfaces.md](contracts/surfaces.md)

## Do not start before

[009](../009-config-state-authority/) Phase 5. A headless run's result comes
home through the ledger, not git.
