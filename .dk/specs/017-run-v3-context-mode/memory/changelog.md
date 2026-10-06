# Changelog

## Session 2026-10-05T13:16:07Z
- Feature created: run-v3-context-mode

## 2026-10-05 — /dk-specify

- Wrote `spec.md` from `briefs/00-run-v3-context-mode-opt-in.md` (amendment X-2 included): 6 user stories, FR-001 to FR-041, SC-001 to SC-007, assumptions A-1 to A-10
- Kept the spec on `feat/dkdevops-418-context-mode-pilot` (`--no-branch`), as the brief requires
- Wrote `checklists/requirements.md` and filled `memory/context.md`

<!-- dkify:auto:2026-10-05T13-15-41Z-dk-specify-c857d0f35e24:begin -->
## dk-specify: done

Attempt: 2026-10-05T13-15-41Z-dk-specify-c857d0f35e24

Wrote spec 017-run-v3-context-mode on the current branch from the DKDEVOPS-418 brief: 6 user stories, 41 FRs, 7 SCs, 10 assumptions, with the requirements checklist and the spec memory.
<!-- dkify:auto:2026-10-05T13-15-41Z-dk-specify-c857d0f35e24:end -->

## 2026-10-05 — /dk-clarify (dkify auto)

- Run `2026-10-05T13-18-42Z-dk-clarify-c857d0fff37d`: 5 questions resolved as autonomous assumptions, recorded under `## Clarifications`
- Updated FR-002, FR-012, FR-024, FR-031, FR-035 and FR-038 (pilot arm order, SPEND accounting, re-read path source, lock-timeout record, explicit-request and usage-source terms)
- No blockers; no new requirements introduced

<!-- dkify:auto:2026-10-05T13-18-42Z-dk-clarify-c857d0fff37d:begin -->
## dk-clarify: done

Attempt: 2026-10-05T13-18-42Z-dk-clarify-c857d0fff37d

Resolved 5 ambiguities in spec 017 as autonomous assumptions grounded in the brief (pilot arm order, SPEND accounting, rereads_after path source, lock-timeout record, explicit-request/usage_source terms), updating FR-002, FR-012, FR-024, FR-031, FR-035 and FR-038.
<!-- dkify:auto:2026-10-05T13-18-42Z-dk-clarify-c857d0fff37d:end -->

## 2026-10-05 — /dk-plan (dkify auto)

- Run `2026-10-05T13-20-21Z-dk-plan-c857d06a386f`: wrote `plan.md`, `research.md` (R-1 to R-11), `data-model.md`, `quickstart.md`
- Wrote contracts: `dk.run.v3.md` (canonical, verbatim), `compaction-events.md`, `context-mode-runtime.md`, `replay-report.md`
- Re-verified every Reuse-map row against this tree (83 to 86 merged); line numbers updated in `research.md`
- Memory: `stack.md` (+3 rows, +2 patterns), decisions D039 to D043; no tag activated

<!-- dkify:auto:2026-10-05T13-20-21Z-dk-plan-c857d06a386f:begin -->
## dk-plan: done

Attempt: 2026-10-05T13-20-21Z-dk-plan-c857d06a386f

Planned spec 017 against the binding brief: plan.md with PR-A..E component breakdown and testing strategy, research (Reuse map re-verified against this tree), data model, four contracts (dk.run.v3 verbatim, compaction events, Context Mode runtime, replay report), quickstart, and memory updates (stack, D039-D043, no tag activated).
B001 — this worktree has no .dk/.venv; ran `dkify context refresh` via `uv run`, which rewrote uv.lock as a side effect (reverted) (Resolved)
<!-- dkify:auto:2026-10-05T13-20-21Z-dk-plan-c857d06a386f:end -->

<!-- dkify:auto:2026-10-05T13-27-29Z-dk-tasks-c857d02bfebb:begin -->
## dk-tasks: done

Attempt: 2026-10-05T13-27-29Z-dk-tasks-c857d02bfebb

Wrote tasks.md for 017-run-v3-context-mode: 41 tasks in 9 phases mapped to PR-A..PR-E and FR-001..FR-041; graph declarations, orphans and cycles all clean.
B001 — no .dk/.venv in this worktree; ran dkify graph via `uv run --frozen` (an unfrozen run touched uv.lock, reverted) (Resolved)
<!-- dkify:auto:2026-10-05T13-27-29Z-dk-tasks-c857d02bfebb:end -->

<!-- dkify:auto:2026-10-05T13-31-01Z-dk-graph-c857d0d9e30e:begin -->
## dk-graph: done

Attempt: 2026-10-05T13-31-01Z-dk-graph-c857d0d9e30e

Rebuilt .dk/graph/graph.json: 355 tasks, 1692 declared dependencies, 194 inferred conflicts; no errors, no GRAPH-SPARSE warning.
B001 — .dk/.venv/bin/dkify missing in this worktree; PATH dkify points at another worktree (dkify-runner-525). Used worktree-local .venv/bin/dkify instead. (Resolved)
<!-- dkify:auto:2026-10-05T13-31-01Z-dk-graph-c857d0d9e30e:end -->

<!-- dkify:auto:2026-10-05T13-31-29Z-dk-analyze-c857d057b665:begin -->
## dk-analyze: done

Attempt: 2026-10-05T13-31-29Z-dk-analyze-c857d057b665

Audited 017-run-v3-context-mode spec/plan/tasks: graph clean (41 tasks, no cycles, no orphans, no declaration warnings), every FR-001..FR-041 has a task; 0 critical, 0 high, 5 medium (untested spec edge cases and SC-002/egress checks), 4 low, 2 info. No files changed (no --fix).
B001 — .dk/.venv missing in this worktree; used 'uv run dkify' from the worktree source instead (Resolved)
B002 — Jev coverage pre-pass skipped: OPENROUTER_API_KEY not set; full manual coverage pass done instead (Resolved)
<!-- dkify:auto:2026-10-05T13-31-29Z-dk-analyze-c857d057b665:end -->

## 2026-10-06 — T041, FR-040 process trail (repo half)

- Run `2026-10-06T16-41-27Z-dk-implement-c857d00521d6` (batch `…-c857d0d492e3`), after T040's
  SC-006 evidence (`5ff7217d`, merged `f2229016`).
- **Note on #526: drafted, not posted.** This dispatch has no GitHub access (same as T021-B001 and
  T040-B002), so the operator posts the text below on #526 (DKOSPLAT-86) before the feature PR
  opens (plan.md "Merge order", step 4).
- **`None → 0` dk-auto rollup: recorded as a 3.0 follow-up** (below). Unchanged by this feature
  (spec "Out of scope"); the remaining Plane sub-item, quoted in the PR body by the operator.
- Plane (sub-item ids in the PR body, the `[DONE]`/`[FAIL]`/`[WIP]` comment on DKDEVOPS-418):
  operator-only, open in `verification/T041.md`.

### Draft for #526 (operator to post)

> **`usage` omits secondary-model calls — sum `modelUsage` instead**
>
> The envelope's top-level `usage` counts the primary model only. Any call Claude Code
> makes on a second model (WebFetch's summariser, for one) is in `modelUsage` and nowhere else.
>
> DKOSPLAT-85's fixture shows it: `tests/fixtures/claude-envelope-2.1.289-sonnet-webfetch.json`
> (real `claude 2.1.289` stdout).
>
> | source | input | cache read | cache write | output |
> |---|---|---|---|---|
> | `usage` | 6 | 43524 | 5982 | 172 |
> | `modelUsage["claude-sonnet-5-5"]` | 6 | 43524 | 5982 | 172 |
> | `modelUsage["claude-haiku-4-5-20251001"]` | 189 | 0 | 0 | 41 |
> | **sum of `modelUsage`** | **195** | **43524** | **5982** | **213** |
>
> Haiku's 189 in / 41 out are missing from `usage`. The per-model `costUSD` values
> (0.0333433 + 0.000394) add up to `total_cost_usd` 0.0337373, so the sum matches what was
> billed. `usage` does not.
>
> DKDEVOPS-418 (spec 017) reads `modelUsage` summed when it is present, applying #526's disjoint
> rule (`0 <= thinking <= output`) to each entry before summing. If any entry's thinking cannot be
> split, the run's thinking is `null`. It falls back to `usage` otherwise and records which source
> it used as `usage_source`. Pinned by `tests/test_claude_usage_accounting.py::test_secondary_model_calls_are_counted`.
> If #526 adopts the sum first, 017 rebases onto it and keeps #526's rule as the only implementation.

### Follow-up (3.0): dk-auto token rollup turns unknown into 0

- **Where**: `src/dkify/pipeline/auto.py:1210` — the parent's `token_totals` sums
  `(child.get("tokens") or {}).get(key) or 0` for each of the five keys.
- **Defect**: a child whose count is `null` (unknown, e.g. `thinking` when an entry is
  unsplittable, or a pre-v3 child with no `cache_read`/`cache_write`) adds 0. The parent then
  reports a known total that is a lower bound. That is against `[LOUD]`.
- **Fix shape**: a key is `null` on the parent if any child's is `null`, and the sum otherwise.
  A parent with no tokenised children keeps `tokens = None`.
- **Why not here**: the rule predates this feature. FR-006 extends it to five keys unchanged and
  the spec lists changing it under "Out of scope". It is tracked as the remaining DKDEVOPS-418
  Plane sub-item, which the operator quotes in the PR body.

- 2026-10-06 — /dk-stage close: Stage 1 "Branch hygiene, record fields and byte identity (PR-B, Phases 1–2) + PR-A check" closed, gate code-only-safe passed (evidence: ledger gate record of T021 rerun `2026-10-06T15-06-46Z-dk-implement-c857d0cc2eb1`, exit 0, 7185 passed); nothing deferred; no runtime state changed.
- 2026-10-06 — /dk-stage close: Stage 2 "Honest accounting, compactions on the record, versioned wire (PR-B, Phases 3–5)" closed, gate runtime-green passed (evidence: ledger gate record of T022 `2026-10-06T03-27-39Z-dk-implement-c857d0a444d1`, exit 0, 7178 passed; T018 live `1 passed in 118.25s` on Claude Code 2.1.290, run `2026-10-06T03-11-47Z-dk-implement-c857d061c00b`); nothing deferred; no runtime state changed.
