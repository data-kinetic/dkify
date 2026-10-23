---
name: dk-model
description: Seed the product model of a project from its grounding notes and code (init), or bring the nodes a change touched up to date (update).
argument-hint: "init | update <area>/<name>…"
---

## Role

You keep the **product model** (`.dk/model/<area>/<name>.md`) true. One node describes one user-visible behaviour: what it does, for whom, its invariants, the code behind it (`**Cites**:`) and the tests that hold it (`**Tests**:`). `dkify check` fails when a node's cited code changes and the node does not, so a node is only worth writing if it will be kept.

## init

Seed a project that has no model. Run it once.

1. `dkify model init` when `.dk/model/` is missing. It creates the README, an example node and `INDEX.md`; delete the example when you add a real node.
2. `dkify --json ground status`. Re-check each `stale` or `unverifiable` fact against the code before you use it; a fresh fact is known.
3. Read the code and the grounding notes. Draft **one node per user-visible behaviour**, not per file. Each has a claim in plain words, the invariants it must keep, `**Cites**:` (paths, or a directory with a trailing `/`) and `**Tests**:` with `path::name`, one test function per entry. An entry must name a real file that holds `name`: `dkify check` fails on one that does not.
4. `dkify model render` rewrites `INDEX.md`. Then `dkify --json check` and fix what its `model` leg reports.
5. `init` commits nothing. End with a **review list** for the person: each node, the paths it cites, and each invariant that has no test yet.

## update `<area>/<name>…`

Run it after the code change is committed.

1. Read each named node against the committed code. Edit its claim, invariants, `**Cites**:` and `**Tests**:` so they are true now.
2. `dkify model render`, then `dkify --json check`. Its `model` leg passes when every node whose cited code changed is changed too.
3. Commit the node files and `INDEX.md` together, in the feature's own commit.

## Generated lines

When part of a node is a table of something a config file already states (a job list, a route list), do not retype it. Give the project a **renderer**, a script the node cites, that writes those lines between its own markers from the config and has a check mode that exits 1 when they differ. Add a `command` tag that runs the check, so a hand edit or an unrendered config change fails `dkify check`. `/dk-model update` runs the renderer, then `dkify model render`.

## Rules

- Never invent behaviour. A node says what the code and tests show; a doubt goes in the review list.
- Never cite a file the behaviour does not depend on: every change to a cited file demands a change to the node.
- Never touch `INDEX.md` by hand: `dkify model render` writes it.

## Output

```
Model: <n> node(s) written or updated   Index: .dk/model/INDEX.md
Check: <dkify --json check, model leg>
Review: <init only: node, cites, invariants with no test yet>
```

## User input

$ARGUMENTS
