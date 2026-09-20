# Example: UHP → dkify pack mapping

A side-by-side so an implementer can steal the shape without importing the
protocol. This is **not** a conformance claim.

## Objects

| UHP `2026-09-12` | dkify pack catalog | Notes |
|---|---|---|
| Server (`GET /v1/uhp`) | `GET /v1/catalog` metadata block | Versions, capabilities (`runs`, `plugins`, `schedules`) |
| Harness object | Pack projection | Slug, commands, requires, read_model |
| `metadata.harness_id` | `pack` + `command` | Two fields. A pack has many verbs. |
| Task / Response | Run (`dk.run.v1` + pack fields) | Job, not completion |
| Session | `session.resume` opaque token | Pack-defined meaning |
| Plugin package | Generated Agent Plugins 1.0.0 | Same format, different source |
| Derived `skills` / `mcpServers` | Derived from `commands/` + `requires.mcp` | Package is source of truth |
| Files / artifacts | `outputs/` + declared `files.data` | Hash + path, no secret files |
| `disabledTools` | not in v1 | Would be a pack-level allow-list later |
| Share URL | out of scope | Decks are files, not session shares |

## Task states

| UHP | Pack run `status` | Pack run `outcome` (existing ledger) |
|---|---|---|
| `in_progress` | `queued` / `running` | (open) |
| `completed` | `finished` | `done` / `pass` |
| `failed` | `finished` | `failed` / `model_error` / `gate_failed` |
| `incomplete` | `finished` | `budget_halt` / `turn_halt` / `timeout` |
| `cancelled` | `finished` | `cancelled` |

Keep the ledger outcome vocabulary. Map to UHP-like `status` only on the
HTTP envelope so we do not fork `dk.run.v1`.

## Request narrowing

UHP: `tools` / `include` are reserved and ignored.

Pack catalog: a run body may contain `arguments`, `resume`, `agent` (which
runtime executes an *agentic* command), `timeout_s`, `budget_usd`.

A run body may **not** contain extra `mcp`, `env`, or `consumes`. If a
client sends them, the server names them in `ignored_fields` and does not
apply them. If a future version wants to accept them, that is an explicit
spec change, not a silent widening.

## Plugin export

| Agent Plugins / UHP | Pack export |
|---|---|
| `plugin.json` | derived: name=slug, version=pack version |
| `skills/<cmd>/SKILL.md` | `commands/<cmd>.md` (neutral body, no agent wrapper) |
| `mcp.json` | `requires.mcp` + `requires.mcp_servers` |
| `${PLUGIN_ROOT}` | pack directory |
| `${PLUGIN_DATA}` | `.dk/packs/<slug>/data` |
| omitted credentials | list `requires.env` names in `plugin.json` `missing_secrets` |

## What we deliberately drop from UHP v1

- OpenAI Responses wire compatibility (`POST /v1/responses`)
- Session share links
- Conformance suite / `UHP-Version` header
- Hosted sandbox users
- `previous_response_id` chat continuation (packs resume via their own state)

A later phase may add Responses compatibility if a product already speaks
it. It is not required to run `python -m ci run`.
