# Work intents and feature plans

Standalone work briefs live in `.dk/intents/NNN-descriptive-slug.md`, for example `001-public-readiness.md`. The numeric prefix is a positive decimal padded to at least three digits. Use a meaningful lowercase kebab name; keep dates and versions inside the document. Feature implementation plans remain `.dk/specs/<feature>/plan.md` and are written with `/dk-plan`.

Use the template printed by `dkify path templates/intent.md`. Before creating a brief, inspect IDs in the working tree and known local/remote branch trees (`git for-each-ref`, then `git ls-tree -r --name-only <ref> -- .dk/intents`). Fetch current refs when available and report unavailable refs. Choose highest known ID +1, starting at 001; never overwrite a file. Recheck against the target before merge. If parallel work chose the same ID, renumber the unmerged intent and its references; merged IDs stay stable.

```yaml
---
id: "001"
title: "Prepare a public repository"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "draft"
owner: "Maintainer or team"
---
```

`version` is the document revision, separate from the tool/release version. Keep `created` fixed; update `updated` and the document version when revising scope. Status is `draft`, `ready`, `in-progress`, `complete`, `deferred`, or `imported` for migrated work whose completion has not been reverified. Optional metadata includes repository, baseline, feature, sources and legacy path.

Pass the actual path to `/dk-auto .dk/intents/001-public-readiness.md` (in Codex, `$dk-auto`). The agent records the source path/version in feature memory and derives the feature spec, plan and tasks, preserving the brief.

Number allocation and metadata are authoring conventions; there is no new numbering command, distributed lock or runtime metadata validator. The branch guard recognizes numbered names for current-branch work; unrelated intents already on main, README, malformed names and deleted documents do not count. Existing `.dk/plans/*.md` remains supported for older consumers. New authoring uses intents. Declared intents commit with task work; undeclared scratch intents remain outside the task.

## Retired working inputs

Root `briefs/` and `_research/` were removed from the current tree at the owner's request. Historical feature specs/checkpoints keep their original source paths; retrieve those inputs from baseline `e8fa348e79eab9cd6c6adf31071e58a026b08289` as described in [the development guide](development.md#historical-inputs). Future work briefs belong in numbered intents. Local agent/editor/diagram outputs are ignored; packaged agent templates remain tool source. This cleanup does not erase Git history or provide public-visibility clearance.
