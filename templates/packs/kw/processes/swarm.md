# Process: Swarm

> Populate all tracks in parallel. Backs `/kw.swarm`. Modeled on `dk-swarm`,
> but tracks are independent documents (no shared schema), so coordination is light.

## When to use
The full first build, or any time more than one track needs refreshing.

## Steps

1. **Prereqs** — run `scripts/bash/check-prerequisites.sh`. Ensure discovery has
   run (`memory/sources.md` populated) so workers share the same source data.
2. **Wave 0 (shared, direct)** — run any shared seed step once (e.g.
   `copy-data.sh` to seed datasets, and `/kw.design` so the design layer is
   current). Doing this once avoids workers racing on the same copy.
3. **Wave 1 (parallel)** — launch one worker per track in `config.yaml: tracks`,
   each following `processes/populate.md` for **its track only**. Tracks write to
   disjoint folders, so there are no merge conflicts.
   (In the Claude harness, use the `Agent` tool / a `Workflow` `parallel()` with
   one agent per track.)
4. **Wave 2 (gate, direct)** — run `/kw.validate` for all tracks; fix any FAIL;
   re-run.

## Output
All tracks populated and validated in one pass.

## Rules
- Discovery (read-only MCP) runs **before** the swarm, not inside each worker —
  keeps source data consistent and avoids duplicate searches.
- Each worker owns exactly one track folder; never write across tracks.
