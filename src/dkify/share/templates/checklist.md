# Pre-merge checklist: <feature title>

**Feature**: `<NNN-short-name>`   **Generated**: <YYYY-MM-DD>   **Branch**: `<branch>`

Every item is specific and verifiable: it names the requirement, file, test or command that proves it. Tick an item only with the evidence beside it.

## Requirements

- [ ] FR-001 <requirement> — proven by `<test or check>`
- [ ] SC-001 <success criterion> — measured by `<how>`

## User stories

- [ ] US1 acceptance scenarios pass — `<test or manual step>`

## Tasks and gates

- [ ] Every task in `tasks.md` is ticked or deferred with a reason (`dkify tasks`)
- [ ] `dkify check` passes (gates, tags, graph)
- [ ] No active blockers in `memory/blockers.md`

## Quality

- [ ] <project-specific item from the principles or active tags>

## Deployment

- [ ] <migration reversible / env vars documented / flag configured — or "N/A: <why>">

## Evidence

| Item | Evidence |
|---|---|
| <item> | <command output, test name, link> |
