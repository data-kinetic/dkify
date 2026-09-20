# Item 5 — `feature/002-telemetry-flip-on` is a storage-authority conflict, not a rebase

**Date:** 2026-09-20 · **Repo:** dkify · **Baseline:** `origin/main` at `d870f92`
**Depends on:** 009 Phase 5 and decision **D-A** (see `2026-09-20-009-first-sequencing-and-execution.md`)
**Status:** proposed — blocked until D-A is written down. That block is the point.

## The shape of the conflict

`feature/002-telemetry-flip-on`: 34 commits, `+7922`, **148 behind** main.

The temptation is to call this stale and rebase it. It is not stale — it is **divergent about
who owns a record**, and a rebase would settle that by whoever resolves the conflict:

| | `origin/main` | `feature/002-telemetry-flip-on` |
|---|---|---|
| `src/dkify/telemetry/probes.py` | **34 lines**, SQLite-backed via `dkify.store.db` | **269 lines**, JSONL-backed |
| `doctor.py` reads | the store | `probes.jsonl` |

Same concept, two authorities, and no declaration of which is canonical. This is instance 4 of
the four-way disease 009 exists to cure. Letting a rebase decide it would be the exact failure
mode 009 is being sequenced first to prevent.

**So: do not rebase this branch until D-A exists.** When it does, this stops being a merge
problem and becomes a mechanical port in a known direction.

## What the branch's own commits say

Its final two commits are `chore(002): re-tick T021-T030 to deferred — G2 open, work absent`
and `docs(002): pre-merge checklist — M3/M4 absent, P0 blockers named`. The author stopped and
said so. Treat that as a finding, not as abandonment: the branch records *why* it stopped, and
that reasoning should be read before any of it is salvaged.

## Procedure, once D-A is decided

1. **Read the branch's own pre-merge checklist first.** M3/M4 and the named P0 blockers are its
   author's assessment of what is missing. Re-verify each against current main — several may
   have been closed by the 148 commits that landed since.
2. **Classify every file on the branch into three piles**, rather than rebasing wholesale:
   - **Port** — content that is correct under D-A's chosen authority (likely the bulk of
     `verify_live.py`, the exporter, and the ~1,700 lines of tests, which largely test behaviour
     rather than storage).
   - **Rewrite** — content whose storage assumption D-A rejects. `probes.py` is this file
     whichever way D-A rules, because one of the two versions is wrong by construction.
   - **Discard** — superseded by the 148 commits. Check by content against main, **not** with
     `git cherry`, which is unreliable in a squash-merge repo.
3. **Land the ported tests before the ported implementation** where the two can be separated.
   A test suite that passes against main's storage and then against the ported storage is the
   only cheap proof the port preserved behaviour.
4. **Do not carry the branch's `doctor.py` change verbatim.** It is additive and confined to the
   telemetry finding, and it does **not** touch DK051/052/053 — verified — so it will not collide
   with the lifecycle work. But its read target (`probes.jsonl`) is precisely the thing D-A may
   invalidate.

## Gates

- `.dk/.venv/bin/python -m pytest -q` green at each tranche. The baseline and the
  bytecode pre-warm it requires live in
  [009's plan.md](../specs/009-config-state-authority/plan.md#baseline) — one copy, kept
  true. The figure this line used to carry (*2599 passed / 52 skipped*) was measured on
  macOS and is not reachable on Linux or CI; see that section and #201.
- `dkify doctor` reports the telemetry finding identically before and after the port, or the
  difference is explained in the commit that causes it.
- No tranche leaves two readers of the same record with different authorities — that is the
  condition being removed, and a half-done port reproduces it.

## What would make this cheaper

If D-A rules **JSONL for hook-written records, SQLite for reprojections**, then `probes.py` on
main is already on the right side and the branch's 269-line version becomes a source of test
cases rather than a replacement. That is the outcome to check for first, because it converts
most of `+7922` from "port" to "discard" and makes the remainder small.
