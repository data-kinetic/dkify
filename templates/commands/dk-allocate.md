---
name: dk-allocate
summary: "Classify each row of an unmarked tasks.md (kind/complexity/risk) against the configurable rule table and write the recommended `[model:<lane>]` and its `[fallback:<lane>]` for each into a routing sidecar, never into tasks.md itself. Idempotent; never overwrites an existing `[model:]` marker's row."
profiles: [dev, full]
---

## Principles

Read `.dk/memory/principles.md` before acting. Honor `simple, complete, senior`. Allocator output must obey `[CHEAP]` (bulk kinds start cheap; escalation only climbs) and `[FAMLY]` (reviewer-different-family) downstream.

## Overview

You are an **allocator driver**. Your job is to invoke `dkify distributor allocate` so unmarked rows in a `tasks.md` get a classified model **lane** (`fast`, `docs`, `mid`, `premium`), and every row gets a **fallback lane**. Allocate never edits `tasks.md`: it writes both to a routing sidecar (`<tasks-stem>.routing.json`, next to the tasks file) that `dkify distributor run` (dkd) and `dkify implement` / `swarm` (the engine) both read. Nobody, including the classifier, writes `[model:]` or `[fallback:]` markers into `tasks.md` — those are still hand-authored or written by `/dk-tasks`.

A lane is mapped once, per backend, in `.dk/models.yaml`, so the same allocation means the same capability whichever path runs the row. A row's lane is its **first attempt's model** on both paths. Its fallback is where escalation goes first when that attempt fails for a model reason — then one rung up the kind's `escalation_chain`, never down.

## Prerequisites

- `.dk/distributor.yaml` must exist with an `allocator:` block.
- The distributor venv must be bootstrapped (see `dk-distribute`).

## Process

1. Verify dkd is reachable:
   ```sh
   dkify distributor status
   ```

2. Inspect what would be written (no file writes):
   ```sh
   dkify distributor allocate --feature <name> --dry-run
   ```
   Or pass an explicit tasks file: `--tasks .dk/specs/<feature>/tasks.md`.

3. Apply (idempotent — re-running is a no-op for already-marked rows):
   ```sh
   dkify distributor allocate --feature <name>
   ```

4. Inspect the resulting routing sidecar (`<tasks-stem>.routing.json`) and confirm the recommendations match the heuristic table in `.dk/distributor.yaml > allocator.rules`. Its `fallbacks` map holds every row's fallback lane — marked rows included. `tasks.md` itself is unchanged.

5. To overwrite existing markers (rare, intentional re-allocation), edit the file and remove the markers manually, then re-run allocate.

## Hard rules

- **Existing `[model:...]` markers are sacred.** The allocator never overwrites them. It still writes the row's fallback, unless the row names its own `[fallback:<lane>]`.
- **The fallback is used only where escalation is on** — always on dkd; on the engine when `execution.escalate` is `on` (or `--escalate-to` is given).
- **The fallback is one rung up, never down.** A matched rule's `fallback:` when it names one above the row's lane; otherwise the next entry above the row's lane on `escalation_chain.<kind>` (for the row's effective kind — a confident Jev kind included); otherwise the next lane up. A `premium` row has no fallback.
- **Tasks below `allocator.min_description_chars` (default 8) are refused** — too short to classify; needs a human marker.
- **Tasks below `allocator.fallback_chars` (default 20) without a kind verb, and tasks no rule matches, get their kind route** (`routes.by_task_kind[kind]`) — so allocating never routes a task below where it would go unallocated.
- **Kinds: the author, then Jev, then the regex.** Before the rule table, rows without an explicit `[kind:]` (or `[docs]`, `[intent:verify]`) are sent to TypeSafe Jev in one call, through `python3 .dk/scripts/typesafe/jev_run.py kinds`. A Jev kind is used only at confidence 0.8 or higher. Otherwise the row keeps dkd's regex kind. The routing sidecar's `kinds` map records each row's source: `marker`, `jev` or `regex`. If Jev is off or unavailable (no key, no uv, a timeout), allocation uses the regex and prints one note. It never fails because of Jev.
- **Classification is deterministic.** Re-running produces a byte-identical result. Jev's answers are saved in `.dk/specs/<feature>/kinds.jev.json` and reused while `tasks.md` is unchanged.

## Reference

- Rule table: `.dk/distributor.yaml > allocator.rules` (`{alias: <lane>, fallback: <lane>, when: {...}}`; `fallback` is optional)
- Lanes: `.dk/models.yaml` (one row per lane; its `dkd` column is dkd's registry). Pre-3.0 names (`sonnet`, `opus`, `flash`, `impl-mid`, …) are read as their lane.
- Defaults: `allocator.min_description_chars`, `allocator.fallback_chars`
- Cross-references the same registry as `dkify distributor run` and `dkify distributor route`

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).
