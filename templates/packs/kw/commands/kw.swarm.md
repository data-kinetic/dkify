
## Principles

Read `.dk/packs/kw/memory/principles.md`. **Simple, complete, senior.** Discovery
(read-only MCP) runs once up front so all workers share consistent source data.

## Overview

Parallel orchestrator for the populate stage. Because each track owns a disjoint
folder, workers never conflict — no worktrees or merges needed (unlike code).

## Process

Follow `.dk/packs/kw/processes/swarm.md`. In short:

1. **Prereqs** — `bash .dk/packs/kw/scripts/bash/check-prerequisites.sh`. Ensure
   `/kw.discover` has run (sources recorded). If not, run it first.
2. **Wave 0 (shared)** — run any shared seed once: `copy-data.sh` for datasets
   and `/kw.design` so the design layer is current.
3. **Wave 1 (parallel)** — launch one worker per track via the `Agent` tool
   (or a `Workflow` with `parallel()`), each following
   `.dk/packs/kw/processes/populate.md` for its **single track**. Tracks write to
   disjoint folders, so there are no merge conflicts.
4. **Wave 2 (gate)** — run `/kw.validate` for all tracks; fix FAILs; re-run until PASS.

## Output

```
Swarm complete:
  <track>: <files>   <track>: <files>
  Validation: <track> PASS/FAIL · <track> PASS/FAIL
```

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input

```text
$ARGUMENTS
```

Ignored (always all tracks in `config.yaml: tracks`).
