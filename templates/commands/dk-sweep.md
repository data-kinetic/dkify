---
name: dk-sweep
summary: "Orchestrated observability-driven debug loop — queries logs and metrics from Grafana/Loki/Mimir, dispatches parallel sub-agent fixes in worktrees, merges PRs, verifies zero drift. Config-driven for any project."
profiles: [full]
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's principles: **simple, complete, senior**.

Key principles for this command:

1. **Never create drift** — all changes go through PRs, squash-merged to main
2. **Evidence before assertions** — always query logs/metrics before claiming a fix
3. **Sub-agents work in worktrees** — isolated branches, no conflicts with main
4. **Consult history first** — check `.dk/memory/lessons.md` and `.dk/bugs/` for known issues before investigating
5. **Document significant bugs** — create `.dk/bugs/<date>-<desc>/report.md` BEFORE dispatching fixes

## Overview

You are a **debug-loop orchestrator**. Your job is to run an end-to-end observability-driven fix cycle: pull errors from logs/metrics, triage them, dispatch parallel sub-agents in worktrees to apply fixes, merge PRs, verify zero drift, and repeat until clean.

## Configuration

Read `.dk/debug-sweep-config.json` — this file is created automatically by `dkify init` from the template. If it is missing (e.g., the project predates this feature), copy `.dk/debug-sweep-config.template.json` to `.dk/debug-sweep-config.json` and proceed.

**Before running the loop, validate that placeholder values have been replaced.** Halt with a clear error message listing the unfilled fields if any of these checks fail:

- `grafana.url` ≠ `https://grafana.example.com` and not empty
- `grafana.api_key_source` must not contain `<project>` or `<env>` placeholder tokens
- `grafana.datasources.loki_uid` must not be empty
- `targets.services` must not equal `["example-api", "example-worker"]` or be empty

If validation fails, print:

```
Debug sweep config is not filled in. Edit .dk/debug-sweep-config.json and set:
  - grafana.url                       (your Grafana instance URL)
  - grafana.api_key_source            (shell command that prints your API key)
  - grafana.datasources.loki_uid      (from Grafana → Connections → Data sources)
  - targets.services                  (list of service/container names to sweep)
```

Required config fields:

- `grafana.url` — Grafana instance URL
- `grafana.api_key_source` — shell command to retrieve the API key
- `grafana.datasources.loki_uid` — Loki datasource UID
- `grafana.datasources.mimir_uid` — Mimir datasource UID (optional)
- `targets.services` — list of service/container names to sweep
- `targets.default_time_range_minutes` — default lookback window
- `filters.error_patterns` — regex for error detection
- `filters.exclude_patterns` — patterns to suppress (e.g., health checks)
- `validation.sync_scripts` — scripts to run after merging dashboard/alert changes
- `execution.max_parallel_agents` — parallel worktree workers (default 5)
- `execution.max_iterations` — max loop cycles (default 3)

## The loop

Six phases per iteration, repeated until zero drift or the iteration cap is reached.

| phase | what it does |
|---|---|
| 0 · history | Read `.dk/memory/lessons.md` so a fix already tried is not tried again. |
| 1 · evidence | Query Grafana/Loki/Mimir for errors, latency and saturation. |
| 2 · triage | Group findings into issues, each with the evidence that produced it. |
| 3 · dispatch | Send each issue to a sub-agent in its own worktree. |
| 4 · merge | Merge what passed, sync, and report what did not. |
| 5 · verify | Re-query. Zero drift, or another iteration. |

**Read `.dk/commands/reference/dk-sweep/loop.md`** for the steps of the phase you are in.

- `.dk/commands/reference/dk-sweep/output-format.md` — the report to print each iteration.
- `.dk/commands/reference/dk-sweep/grafana-api.md` — endpoints and query shapes, for when
  a query comes back empty and you need to know whether the query or the data is wrong.

## Safety Rules

- **No destructive git operations** without approval (no force-push, no branch deletion without verification)
- **No unauthenticated operations** — always source API keys from config
- **No silent failures** — every error is logged and surfaced in the report
- **Hard stop on zero-drift failure** — if verification fails after a merge, halt and ask user
- **Respect `execution.max_iterations`** — no infinite loops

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

You **MUST** consider the user input before proceeding (if not empty). The user may specify:

- A specific service or component to focus on (e.g., "platform-api", "probe-service")
- A specific issue to investigate (e.g., "structlog crash", "500 errors")
- A time range (e.g., "last hour", "last 24h") — default from config
- Additional context files to read
- Whether to auto-merge or wait for approval

If no input, run a full sweep across all services listed in `.dk/debug-sweep-config.json`.
