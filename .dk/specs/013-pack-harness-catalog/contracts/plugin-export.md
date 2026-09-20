# Contract: Plugin export (Agent Plugins 1.0.0)

A pack **exports** a plugin. A human does not author `plugin.json` as
source of truth.

**Format:** Agent Plugins `1.0.0`  
**UHP relationship:** same package shape UHP 2026-09-12 binds; we do
not implement UHP plugin HTTP (`plugins` capability stays false unless
a later phase claims it)

---

## `GET /v1/packs/{slug}/plugin`

Returns an application/zip (or a directory listing in `dkify pack
export-plugin <slug>` for local use).

404 `pack_not_found`.  
409 `plugin_export_refused` if a secret-shaped file would be included.

---

## Package layout

```
<slug>/
  plugin.json
  mcp.json                 # omitted if requires.mcp is empty
  skills/
    <command>/
      SKILL.md             # neutral body from commands/<command>.md
  pack.yaml                # copy of the validated manifest (addendum included)
```

Do **not** include:

- `runtime/` Python (the host already has the pack installed)
- `data/`, `outputs/`, `.env*`, credentials
- per-agent wrappers (`.claude/`, `.goose/`, Codex SKILL chrome)
- `memory/` unless a future addendum marks a skill as needing it
  (v1: no — principles live in the command body by reference)

---

## `plugin.json`

```json
{
  "schema": "1.0.0",
  "name": "ci",
  "version": "1.0.0",
  "description": "Pharma patent-cliff customer intelligence",
  "missing_secrets": [
    "SEC_USER_AGENT",
    "CI_DB_PASSWORD",
    "ANTHROPIC_API_KEY"
  ],
  "dk": {
    "pack": "ci",
    "pack_schema": "dk.pack.v1",
    "catalog": "dk.catalog.v1"
  }
}
```

`dk` is a reverse-domain / vendor extension (Agent Plugins allows
product-specific namespaces). Portable hosts may ignore it.

`missing_secrets` is **names only**. Values never appear. If
`requires.env` is empty, the array is `[]` and the key is still
present (honest empty).

---

## `mcp.json`

Derived from `requires.mcp` and `requires.mcp_servers`.

```json
{
  "mcpServers": {
    "hubspot": {
      "type": "streamable-http",
      "url": "${HUBSPOT_MCP_URL}",
      "headers": {
        "Authorization": "Bearer ${HUBSPOT_TOKEN}"
      }
    }
  }
}
```

Placeholders, not values. If we cannot name a URL without a secret,
omit the server and list it under `missing_secrets` / a `skipped`
array on `plugin.json`:

```json
"skipped": [
  { "name": "hubspot", "reason": "no portable URL; configure via dkify connect" }
]
```

Stdio MCP is allowed only when the command is a known shared binary
from the `connectors` pack (`gog`, `hubspot` CLI). Do not emit
`npx mcp-remote … $TOKEN` — that is the `harnesses.py` foot-gun
(tokens visible in `ps`).

---

## `SKILL.md`

The **neutral** command body: `commands/<slug>.<verb>.md` after
stripping any agent-specific front matter the renderer would add.

Keep the existing `$ARGUMENTS` trailer at the **end** (prompt-cache
prefix rule already documented in those files).

The skill tells the model to prefer `POST /v1/runs` or
`python -m <package> <verb>` over reconstructing the DAG. It does not
inline secrets.

---

## Round trip

```
pack.yaml + commands/*.md
        → export plugin
        → host installs plugin (skills + mcp placeholders)
        → host calls POST /v1/runs
```

Export remains the first-party path: pack → zip. It does **not**
register the plugin. Call `POST /v1/plugins` (or
`dkify plugin register`) after export.

Import / register of a zip is specified in
[plugin-registry.md](plugin-registry.md): gated by visibility and
`runtime_policy`. Community zips default `skills_only` and do not
install `runtime/` into `.dk/.venv`.

---

## Secret scan (must fail the export)

Refuse (`plugin_export_refused`) if any included file matches:

- `sk-[A-Za-z0-9]{10,}`
- `Bearer [A-Za-z0-9._-]{12,}`
- `-----BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY-----`
- `password\s*[:=]\s*\S+` in yaml/json/env-looking lines

A false positive on documentation is acceptable; a false negative is
not. The scan is the last step of export.
