---
name: dk-plane
summary: "Plane-to-dkify delivery orchestrator — the PM hub. Resolves an entity/domain/work-item to a bound Plane project + local repo, drives a durable Plane REST client for all Plane I/O, spawns headless dkify delivery agents (branch + PR, never merge), and reconciles .dk artifacts two-way. Modes: bind | pull | populate | link | run | sweep | watch | status | reconcile. Opt-in (plane.enabled); canonical client ships with the _dk-orchestrate scaffold."
profiles: [full]
---

## Principles

Read `.dk/memory/principles.md` before acting. Honor **simple, complete, senior**.
Plan before code, verify before done. The Plane cheat-sheet is `.dk/memory/plane.md`.

## Overview

You are the **Plane → dkify delivery orchestrator** — the PM hub that resolves an
entity/domain/work-item to a bound Plane project + local repo, drives a Plane REST
client for all Plane I/O, spawns headless dkify delivery agents (branch + PR, never
merge), and reconciles `.dk` artifacts (feature→Epic, stage→Work Item under the Epic,
tasks.md row→Work Item under its stage) two-way.

**The I/O model.** Plane has no first-class dk MCP write surface; the vendored Python
Plane client (`plane.client_path`, default `.dk/plane/plane-cli`) owns ALL Plane REST
I/O — auth, pagination, rate limits, retries, the idempotent link table, and the write
gate. You invoke it; you never call a Plane HTTP endpoint yourself. You own the MCP I/O
for the services we DO have (GitHub for PR-driven delivery); cross-service business
adapters live in `/dk-business`.

**Opt-in — ships dormant.** If `.dk/config.yaml` has no `plane:` block or
`plane.enabled` is not `true`, STOP and tell the user to enable it:

1. Set `plane.enabled: true` in `.dk/config.yaml` (or re-run `dkify upgrade --plane=on`,
   which flips it and vendors the client).
2. Fill real ids in `.dk/plane-bindings.yaml` (or run `/dk-plane bind` to resolve them).
3. `export PLANE_API_KEY=…` in the environment (never commit).
4. Bootstrap the vendored client venv: `bash .dk/scripts/bash/plane-bootstrap.sh`.
   The client lives at `plane.client_path` (`.dk/plane/`) and exposes
   `bind · pull · populate · seed · enrich · overview · lifecycle · move · handover ·
   hydrate · scaffold · push · sync · status · reconcile · link · ref · schema · doctor`
   (all `--json` + `--dry-run`).
5. Sanity-check: `.dk/plane/plane-cli doctor --json --workspace <slug> --project <id>
   --stage-maps-to <plane.stage_maps_to>`.

### Hard constraints (do not violate)

- **Writes are GATED until confirmed.** The client refuses create/patch until
  `plane-cli bind --confirm-writes` has verified the endpoints against live Plane. Until
  then only `pull`/`status`/`schema`/`doctor` are trusted.
- **Read the work-item type schema before any write** — field names/allowed values are
  runtime-defined.
- **POST is create-once** — the client records the `plane_id` in `plane.map_path`
  immediately, then PATCHes. Labels / custom-property options are seed-once. States are
  read-only (set to an existing state; fall back to the `dk:review` label when "In
  Review" is absent — `plane.state_map.review_label_fallback` — and to the
  `dk:verifying` label when "Verifying" is absent).
- **dkify never writes Done.** A merged PR moves its item to **Verifying**; only the
  validator (DKOSPLAT-57) moves work to a state in Plane's completed group. The client
  refuses any such write (`DoneStateRefused`, nothing sent), and a manifest or plan
  asking for Done fails its dry run. An item already in Done is the validator's: `push`
  and `reconcile --merged` leave its state and labels alone and report it as "already
  Done (validator-owned); state left alone".
- **Autonomy = branch-pr**: delivery agents implement + commit only; PR creation is the
  only state write; **never merge, never push from the agent**.
- Resolution **fails closed**: unresolved entity/domain/project ⇒ no spawn, no write —
  comment + apply `plane.labels.blocked`. `plane.labels.hold` is an absolute deny.

## The stage model

A feature is an **Epic**. Each stage in its `stage-status.md` is a **Work Item**
parented to that Epic (`stage:<feature>/<n>`, named `<feature> · Stage <n> — <title>`),
and each `tasks.md` row is a Work Item parented to its stage's item. A closed stage and
a ticked task are **Verifying**, never Done. `plane.stage_maps_to` is `work_item`; the
client's doctor reports any other value, including the retired `cycle`, as an error,
and `dkify upgrade` migrates the old unedited default.

Cycles are a planning tool, not a stage: the client emits one only when
`plane.cycles` declares it, and assigns no work item to it.

`plane.stage_items` decides who creates stage items: `create` (default) lets `push`
create one per unlinked stage; `link-only` updates only linked items and creates none,
not even the epic, and reports each unlinked stage or epic as `unmapped`, with the
`plane-cli link` command to run (`report.unmapped_remedy`). Adopt a hand-seeded item for a stage with
`plane-cli link stage:<feature>/<n> <PROJECT>-<seq>`, and one for the feature's epic
with `plane-cli link specs/<feature>/ <PROJECT>-<seq>`.

Several stages may share one item (link each of them to it). `push` plans that item
once and never renames it; it is Verifying only when every stage sharing it is closed,
Todo only while none has started, and In Progress otherwise. Any other sharing (a stage
onto a task's or the epic's item) is refused.

`plane.task_items` decides whether tasks get items: `create` (default) gives each
`tasks.md` row a work item under its stage's item; `none` plans no task items, tasks
stay in `tasks.md`, and each stage item carries their progress (a ticked task puts its
stage In Progress).

## Load configuration

1. Read the `plane:` block of `.dk/config.yaml` (base_url, api_key_env, labels,
   state_map, stage_maps_to, stage_items, task_items, cycles, driver.agent, driver.model,
   max_budget_usd, max_concurrent, distribute, poll_interval_s, client_path, map_path).
   If `plane.enabled` is not true, stop.
2. Read `plane.bindings_path` (default `.dk/plane-bindings.yaml`). Parse the
   `entities[]` → each `{name, workspace_slug, domains{}}`, each domain →
   `{project, project_id, repo_path?, github?, knowledge[]?, services{}}`.
3. Confirm the client is bootstrapped; sanity-check with `plane-cli doctor --json
   --stage-maps-to <plane.stage_maps_to>`. An error finding stops every mode.

## Modes

- **bind** — resolve `workspace_slug` + `project_id` per entity/domain, record the
  binding, read the runtime schema into the link table, probe the gated write endpoint;
  set `writes_confirmed` only with `--confirm-writes`. Write resolved ids back to the
  bindings file.
- **pull** (lowest-risk entry) — read-only drift report (`would_create`, `would_update`,
  `conflicts`, `remote_only`). Make no Plane writes.
- **populate `<domain>`** — mirror a bound repo's features/stages/tasks into the domain's
  Plane project as Epics, stage Work Items under them and task Work Items under those
  (`plane-cli push --stage-items <plane.stage_items> --task-items <plane.task_items>`;
  pass the same two flags to `pull` and `reconcile`). Strictly idempotent (keyed by
  the link table, never by title). `--dry-run` first; stop if writes are gated.
  Generic, manifest-driven population (Cloud or self-hosted Community) runs via
  `plane-cli populate --profile <name> --manifest <path>` — every object is stamped
  `external_source="dkplane"` + a stable `external_id`, so re-running is a no-op.
  Bootstrap a manifest from a repo with `plane-cli scaffold --repo <path> --out <m>.yaml`
  (read-only; review before applying). A starter manifest ships at
  `.dk/integrations/plane/example-populate.yaml`.
- **link `<stage:<feature>/<n> | specs/<feature>/> <PROJECT>-<seq>`** — adopt an
  existing Plane work item as a stage's item or as the feature's epic (`plane-cli
  link`), so `push` updates it instead of creating one. Required for every stage when
  `plane.stage_items` is `link-only`, and so is the epic. Several stages may be linked
  to the same item.
- **overview `[client]`** — populate a project's Overview properly: set lead/cover/icon +
  a plaintext `description` and upsert the brief **Page** + **Milestones** via
  `plane-cli overview` (idempotent by `external_id`). The Overview rich-text body is
  **not** API-writable — the CLI writes paste-ready content to
  `plane.overview.content_dir` (`_discovery/overview/<slug>.md`) for a browser fill.
- **lifecycle `[client] [--stage <name>]`** — scaffold the delivery lifecycle
  (Initiation → Validation → Delivery → Handoff) via `plane-cli lifecycle`: four
  Milestone gates + an Epic and checklist Work Items per stage, all idempotent. Stages
  live in `plane.lifecycle.template` (`.dk/templates/plane-lifecycle-template.yaml`).
- **run `<work-item-id>`** — deliver one item end-to-end: claim-guard → set in-progress
  → write a brief into the bound repo's `.dk/specs/_inbox/<id>.md` → spawn a headless
  delivery agent in the bound repo (`driver.agent`, `driver.model`, `max_budget_usd`) → monitor →
  open a PR (GitHub MCP / `gh`) titled `[<ref>] <conventional subject>` — take the
  title from `plane-cli ref <work-item-id> --subject "<subject>"` (`pr_title`; `ref` is
  `<PROJECT>-<sequence_id>`) → set state to review + link the PR. Never set Done.
- **sweep `[filter]`** — list the domain's `plane.labels.ready` items (excluding
  `hold`/`in_flight`), run the **run** flow per item up to `max_concurrent`. `--once`
  does one pass.
- **watch** — instruct the user to run the client's watcher (polls every
  `poll_interval_s`; floor 60s — there are no Plane webhooks).
- **status** (default) — read-only digest: per-domain link coverage, unmapped tasks,
  conflicts, last-sync ages; enrich eng domains with GitHub PR states. Cross-domain table.
- **reconcile** — for each `in_flight` item, check its linked PR: merged → pass it to
  `plane-cli reconcile --merged <item> --in-flight-label <plane.labels.in_flight>`
  (repeatable), which moves it to **Verifying** and drops `in_flight`; stale →
  `blocked` + comment. Heal the link table (`--prune`). Never Done — that is the
  validator's move.

## Guardrails (every mode)

- `--dry-run` mutates nothing (no Plane/MCP writes, no git, no spawn).
- Fail closed on unresolved bindings; `plane.labels.hold` is an absolute deny.
- Writes stay gated until `bind --confirm-writes`. Idempotent: re-running run/populate/sync
  is a no-op once mapped. Never merge / push from agents. Never write Done. Secrets in
  env only.
- Check `.dk/extensions.yml` for hooks before/after, like other dk skills.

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
First token = mode: `bind` | `pull` | `populate` | `overview` | `lifecycle` | `run` |
`sweep` | `watch` | `status` | `reconcile` | `link`. Any mode accepts `--dry-run` (read-only:
resolve + print, mutate nothing). Default mode if none given: `status`. The vendored
client also exposes the population/management verbs `seed`, `enrich`, `move`,
`handover`, `hydrate`, and `scaffold` (run `.dk/plane/plane-cli <verb> --help`).
