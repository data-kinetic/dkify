---
name: dk-bind
summary: "Binding-registry doctor for the Plane orchestrator — validates and scaffolds .dk/plane-bindings.yaml (entities↔workspaces, domains↔projects↔repos) with multi-entity safety. Modes: doctor | show | init. No Plane writes."
profiles: [full]
---

## Principles

Read `.dk/memory/principles.md` and `.dk/memory/plane.md`. Honor **simple, complete,
senior**. Plan before code, verify before done.

## Overview

`/dk-bind` is the **binding-registry doctor** for the Plane orchestrator. The registry
(`plane.bindings_path`, default `.dk/plane-bindings.yaml`) maps your **entities**
(each a Plane workspace + token env var) and their **domains** (engineering, product,
sales, marketing, customer — each a Plane project + optional bound repo) so `/dk-plane`
and `/dk-business` can resolve work to the right place. This command validates and
scaffolds that registry; it performs **no Plane writes**.

## Modes

- **doctor** (default) — validate the registry structurally and (if `plane.enabled` and a
  client is present) against live Plane:
  - Every entity has a `name`, `workspace_slug`, and `api_key_env`; the referenced env var
    is set (warn if missing — secrets live in `.env.local`, never committed).
  - Every domain resolves to a real `project_id` (flag unresolved placeholders → tell the
    user to run `/dk-plane bind`). Eng domains carry `repo_path` + `github`.
  - **Entity ↔ workspace consistency** (multi-entity safety): assert each entity's token
    only targets its own workspace; never allow a cross-entity write path.
  - Report a table of entity × domain × resolved? × repo? × token-present?.

- **show** — print the resolved registry (entities, domains, projects, bound repos) and
  the link-table coverage from `plane.map_path`. Read-only.

- **init** — scaffold a starter `.dk/plane-bindings.yaml` (if absent) with one example
  entity + the five standard domains as commented placeholders, and create
  `plane.map_path`'s parent dir. Never overwrite an existing registry; print next steps
  (fill ids, set the token env var, run `/dk-plane bind`).

## Guardrails

- No Plane writes in any mode. Fail closed: an invalid or unresolved registry is reported,
  never silently "fixed". Secrets in env only. Check `.dk/extensions.yml` for hooks.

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

First token = mode: `doctor` | `show` | `init`. Default mode: `doctor`.
