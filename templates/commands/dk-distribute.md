---
name: dk-distribute
summary: "Multi-model task dispatcher — invokes `dkify distributor run` to route tasks.md rows to LLM sub-agents (OpenRouter by default; NVIDIA / OpenAI opt-in) with verification gates (lint/type/test) + LLM-as-judge reviewer + auto-commit on green. Honors `[model:<lane>]` markers and `[fallback:<lane>]` retries; falls back to route table."
profiles: [dev, full]
---

## Principles

Read `.dk/memory/principles.md` and `.dk/memory/distributor.md` before acting. All output must honor the project's principles: **simple, complete, senior**. The dispatcher's commit identity and trailer block are non-negotiable.

## Overview

You are a **dispatcher driver**. Your job is to invoke `dkd` so individual `tasks.md` rows are executed by the routed model with full verification (gates + LLM-as-judge reviewer) and auto-commit on green. You do **not** edit code yourself; the model named by each task's `[model:<lane>]` marker (or by route fallback) does.

## Prerequisites

- `.dk/distributor.yaml` must exist (run `dkify upgrade --distributor=on` if not).
- The distributor venv must be bootstrapped: `bash .dk/scripts/bash/distributor-bootstrap.sh`.
- Provider env vars must be set in `.env.local`: `OPENROUTER_API_KEY` is required (every
  default lane routes through it). `NVIDIA_API_KEY` / `OPENAI_API_KEY` only matter if
  you enable those opt-in provider blocks in `.dk/distributor.yaml`.

## Process

1. Verify `dkd` is reachable:
   ```sh
   dkify distributor status
   ```
   If venv is not bootstrapped, run the bootstrap script first.

2. Inspect routing without API calls (sanity check):
   ```sh
   dkify distributor route --task <task_id_or_description>
   ```

3. Probe provider catalogs (optional, recommended on first run):
   ```sh
   dkify distributor sync-models
   ```

4. Dispatch:
   - **Single task**: `dkify distributor run --task <task_id>` — auto-commits on green gate + approved review.
   - **Whole feature**: `dkify distributor run --feature <name> --parallel <n>` — walks tasks.md, fans each wave of up to `<n>` tasks (capped by `policy.max_parallel`) out into ephemeral worktrees, fast-forward-merges back under a serialization lock, halts cleanly on first failure. Without `--parallel` every task runs one at a time.
   - Add `--dry-run` to preview routing without API calls or file writes.
   - Models are **lanes** — `fast`, `docs`, `mid`, `premium` (and `judge` for the reviewer) —
     mapped once in `.dk/models.yaml` (its `dkd` column is this registry). A row's
     `[model:<lane>]` is its first model; a failure retries on its `[fallback:<lane>]` first,
     then one rung up `escalation_chain.<kind>`, never down. Pre-3.0 names (`sonnet`,
     `opus`, `flash`) still resolve.
   - `--force-model <lane>` runs every task on that lane, pinned (no escalation) — it
     overrides the allocation, and says so. `--escalate-to <lane>` sends stuck tasks to that
     lane instead of their fallback/chain. `--no-escalate` gives one attempt per task.
     `--model` is the deprecated spelling of `--force-model`.

5. Aggregate telemetry into a leaderboard:
   ```sh
   dkify distributor report
   ```

## Hard rules (enforced by `dkd`, but call them out)

- The dispatcher **never** pushes to a remote (`[NOPSH]`).
- Commit messages **never** contain a model alias / id (`[NOMDL]`).
- Reviewer's `family:*` tag must differ from the implementer's (`[FAMLY]`); pass `--allow-self-review` only for benchmark cases.
- `--allow-self-review` is a **`dkd`** flag. `dkify implement` has no reviewer and no such flag (data-kinetic/dkify#62); do not steer operators there.
- Working tree must be clean before `dkd run` (override with `--allow-dirty` rarely).
- Auto-commit takes its author and trailer from `.dk/memory/attribution.md` (none at all under `attribution: none`).

## When to invoke `dkd` vs. doing the work yourself

Use `dkd` when:
- The task has a `[model:<alias>]` marker — the human author has explicitly chosen the implementer.
- A feature has many independent `[P]` tasks and price/throughput matter.
- You want the gate + reviewer pass to be enforced automatically.

Do the work in-session when:
- The task is meta about `dkd` itself.
- The change is one or two lines and routing overhead would dwarf the work.
- API keys are unavailable.

## Reference

- CLI subcommands: `dkify distributor --help`
- Model registry: `.dk/distributor.yaml`
- Telemetry: `.dk/telemetry/runs/<run_id>.json`
- Active tags: see `.dk/memory/tags.md` "Distributor preset" block.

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
