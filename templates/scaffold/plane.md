# Plane orchestration — cheat-sheet

> Quick reference for the `/dk-plane`, `/dk-business`, `/dk-bind` skill family.
> Plane is the **central PM hub** that drives delivery across your domains
> (engineering, product, sales, marketing, customer). Ships **dormant**.

## What it is

A Plane → dkify orchestrator. A durable Python Plane client (`plane.client_path`, default
`.dk/plane/plane-cli`) is the **canonical writer** — it owns idempotency, dry-run, the
link table, rate limits, and the write gate. The skills orchestrate it and own the MCP
I/O for the services we *do* have (HubSpot / GitHub / Google / Slack). The canonical
client ships with the **`_dk-orchestrate`** scaffold (`plane.orchestrator`), and
`dkify init --plane` vendors it into `.dk/plane/`; or point `plane.client_path` at your own
client exposing the same verbs.

## Opt-in (ships dormant)

1. `.dk/config.yaml` → `plane.enabled: true` (and `integrations.enabled: true` for the
   `/dk-business` adapters; flip each `integrations.<svc>.enabled`).
2. Fill real ids in `.dk/plane-bindings.yaml` (or run `/dk-plane bind` to resolve them).
3. `export PLANE_API_KEY=…` (env only — never committed). Per-entity tokens override via
   each entity's `api_key_env`.
4. Provide the client at `plane.client_path` and bootstrap its venv.
5. `plane-cli doctor --json --workspace <slug> --project <id>`.

## Skills & modes

| Skill | Purpose | Modes |
|-------|---------|-------|
| `/dk-plane` | PM hub: bind, sync `.dk` artifacts ⇄ Plane, deliver work items | bind · pull · populate · run · sweep · watch · status · reconcile |
| `/dk-business` | Cross-service adapters → Plane | sync crm · sync eng · sync comms · sync marketing · notify · react · sync all · status |
| `/dk-bind` | Validate / scaffold the binding registry | doctor · show · init |

Every mode accepts `--dry-run` (read-only). Default mode = `status` / `doctor`.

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
