# Plane orchestration — cheat-sheet

> Quick reference for the `/dk-plane`, `/dk-business`, `/dk-bind` skill family.
> Plane is the **central PM hub** that drives delivery across your domains
> (engineering, product, sales, marketing, customer). Ships **dormant**.

## What it is

A Plane → dkify orchestrator. A durable Python Plane client (`plane.client_path`, default
`.dk/plane/plane-cli`) is the **canonical writer** — it owns idempotency, dry-run, the
link table, rate limits, and the write gate. The skills orchestrate it and own the MCP
I/O for the services we *do* have (HubSpot / GitHub / Google / Slack). The canonical
client + helper scripts ship with the **`_dk-orchestrate`** scaffold (`plane.orchestrator`);
adopt that repo's `.dk/plane/` + `.dk/scripts/plane/`, or vendor your own client exposing
the same verbs.

## Opt-in (ships dormant)

1. `.dk/config.yaml` → `plane.enabled: true` (and `integrations.enabled: true` for the
   `/dk-business` adapters; flip each `integrations.<svc>.enabled`).
2. Fill real ids in `.dk/plane-bindings.yaml` (or run `/dk-plane bind` to resolve them).
3. `export PLANE_API_KEY=…` (env only — never committed). Per-entity tokens override via
   each entity's `api_key_env`.
4. Provide the client at `plane.client_path` and bootstrap its venv.
5. `plane-cli doctor --json --workspace <slug> --project <id> --stage-maps-to <plane.stage_maps_to>`.

## Skills & modes

| Skill | Purpose | Modes |
|-------|---------|-------|
| `/dk-plane` | PM hub: bind, sync `.dk` artifacts ⇄ Plane, deliver work items | bind · pull · populate · link · run · sweep · watch · status · reconcile |
| `/dk-business` | Cross-service adapters → Plane | sync crm · sync eng · sync comms · sync marketing · notify · react · sync all · status |
| `/dk-bind` | Validate / scaffold the binding registry | doctor · show · init |

Every mode accepts `--dry-run` (read-only). Default mode = `status` / `doctor`.

## How `.dk` maps to Plane

| `.dk` | Plane |
|-------|-------|
| a feature (`.dk/specs/<feature>/`) | Epic |
| a stage in `stage-status.md` | Work Item under the Epic — `<feature> · Stage <n> — <title>` |
| a `tasks.md` row | Work Item under its stage's item (unless `plane.task_items: none`) |

- `plane.stage_maps_to: work_item` — `plane-cli doctor` reports anything else (the
  retired `cycle` included) as an error; `dkify upgrade` migrates the old default.
- `plane.stage_items: create | link-only` — whether `push` may create stage items.
  `link-only` creates nothing, not even the epic: `push` refuses (exit 7, nothing
  written) while a ref is unlinked, and names the `plane-cli link` command to run.
  `plane-cli` reads both settings from `.dk/config.yaml`; its flags only override.
  Adopt a hand-seeded item with `plane-cli link stage:<feature>/<n> <PROJECT>-<seq>`
  (or `link specs/<feature>/ …` for the epic). Several stages may share one item: it is
  planned once, never renamed, and Verifying only when every stage on it is closed.
- `plane.task_items: create | none` — whether each task gets its own work item. With
  `none`, tasks stay in `tasks.md` and each stage item carries their progress.
- Cycles are optional planning buckets, emitted only when `plane.cycles` declares them.

**States.** A PR is titled `[<ref>] <subject>` (`plane-cli ref <id> --subject …`, where
the ref is `<PROJECT>-<sequence_id>`). When it merges, `/dk-plane reconcile` moves the
item to **Verifying** (`plane-cli reconcile --merged <item>`, or the `dk:verifying` label
where that state is absent) and drops `dk:in-flight`. **Done is the validator's alone**:
the client refuses every write to a completed-group state, and nothing is sent. An item
already Done or Cancelled is left alone by `push` and `reconcile`, which report it.

## The writes gate (important)

The client **refuses create/patch** until `/dk-plane bind --confirm-writes` verifies the
endpoints against live Plane. Until then only read-only verbs (`pull`/`status`/`schema`/
`doctor`) are trusted, and `/dk-business` flows run report/dry-run only.

## Hard rules

- **Branch + PR, never merge** (autonomy = branch-pr). PR creation is the only state write.
- **Read schema before writing** (runtime-defined fields). POST is create-once (record the
  id in `plane.map_path`, then PATCH). Labels / options are seed-once; states are
  read-only (fall back to the `dk:review` label when "In Review" is absent).
- **Fail closed** on unresolved bindings; `dk:hold` is an absolute deny.
- **Multi-entity safety:** never cross-write between entities (`/dk-bind doctor` asserts
  entity ↔ workspace consistency).
- Secrets in env only; HubSpot / Google / Slack / GitHub auth delegated to their MCP servers.
