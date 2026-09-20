# Contract: Catalog API

**Schema:** `dk.catalog.v1`  
**Auth (v1 local):** none on loopback; process owner is the trust boundary  
**Auth (later remote):** Clerk bearer + org, same as mesh — not defined here  
**Base:** `http://127.0.0.1:<port>/v1`

Capability discovery is the catalog document itself. There is no separate
`/v1/uhp` in v1.

---

## `GET /v1/catalog`

**Purpose:** list available and installed packs.

**Query:**

| Param | Default | Meaning |
|---|---|---|
| `installed` | omitted | `true` — only installed; `false` — only available-not-installed |
| `runnable` | omitted | `true` — only runnable |
| `visibility` | omitted | `shared` `private` `community` |

**Response 200:**

```json
{
  "schema": "dk.catalog.v1",
  "generated_at": "2026-09-14T07:07:00-05:00",
  "capabilities": {
    "runs": true,
    "plugins": true,
    "schedules": false,
    "stream": false,
    "registry": false
  },
  "packs": [
    {
      "id": "dk.pack.ci",
      "slug": "ci",
      "name": "ci",
      "version": "1.0.0",
      "summary": "Pharma patent-cliff customer intelligence",
      "domain": "intelligence",
      "visibility": "shared",
      "store": "dkify",
      "mirrors": ["api"],
      "trust": "first_party",
      "runtime_policy": "execute",
      "plugin_id": "plg_01J…",
      "installed": true,
      "runnable": true,
      "setup_state": "passed",
      "requires": {
        "services": ["postgres", "metabase"],
        "env": ["SEC_USER_AGENT", "CI_DB_PASSWORD"],
        "mcp": ["hubspot"],
        "consumes": []
      },
      "read_model": {
        "kind": "http",
        "readiness": "ci.materialize",
        "snapshot": "live",
        "paths": [
          "data/run/analysis/companies.json",
          "data/run/analysis/targets.json",
          "data/run/analysis/buyers.json"
        ],
        "http": [
          { "path": "/companies", "description": "Cited company universe" },
          { "path": "/targets", "description": "Cliff drugs in the live snapshot" },
          { "path": "/buyers", "description": "Named buyers" }
        ]
      },
      "commands": [
        {
          "name": "ci.run",
          "verb": "run",
          "kind": "deterministic",
          "network": "none",
          "resumable": true,
          "idempotent": false,
          "schedule": "cron",
          "description": "Run the gated deterministic DAG",
          "inferred": false
        }
      ],
      "plugin": { "available": true }
    }
  ]
}
```

`capabilities.schedules` / `stream` start `false` (FR-009 is P2; SSE is
phase 3). Clients treat a missing capability key as unsupported.

`inferred: true` on a command means addendum fields were defaulted
(see pack addendum). First-wave packs must ship `inferred: false`.

---

## `GET /v1/catalog/{slug}`

One `CatalogPack` object, same shape as an element of `packs`.

| Status | Code | When |
|---|---|---|
| 200 | — | found (installed or merely available) |
| 404 | `pack_not_found` | unknown slug |

---

## Error envelope

```json
{
  "schema": "dk.error.v1",
  "code": "pack_not_found",
  "message": "No pack 'foo'. Available: cap, ci, ops",
  "details": {}
}
```

---

## Invariants

- Network-free. No provider calls, no DB required to build the catalog.
- Command names in the response equal `pack.yaml` command names exactly.
- A pack with invalid installed manifest appears with
  `runnable: false` and `details.manifest_errors` (doctor codes), never
  as a silent empty command list.
- Does not include agent runtimes (Claude, Goose). Those stay
  `dkify.agents`.
