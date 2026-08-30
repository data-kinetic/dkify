---
name: dk.business
summary: "Cross-service adapter layer for the Plane PM hub — owns the MCP I/O for HubSpot/GitHub/Google/Slack and projects their state into Plane. Modes: sync crm | sync eng | sync comms | sync marketing | notify | react | sync all | status. Opt-in (plane.enabled + integrations.enabled)."
profiles: [full]
---

## Principles

Read `.dk/memory/principles.md` and `.dk/memory/plane.md`. Honor **simple, complete,
senior**. Plan before code, verify before done.

## Overview

`/dk.business` is the **cross-service adapter layer** that feeds business context into
the Plane PM hub. Where `/dk.plane` owns Plane I/O and engineering delivery, this command
owns the **MCP I/O for the services we have** — HubSpot (CRM), GitHub (eng linkage),
Google (Gmail/Calendar/Drive), and Slack — and projects their state into Plane via the
same durable client (`plane.client_path`).

**Opt-in — ships dormant.** Requires `plane.enabled: true` AND
`integrations.enabled: true` in `.dk/config.yaml`, plus the specific
`integrations.<service>.enabled` flag for each adapter you run. If a required block is
off, stop and tell the user which flag to flip. Each service's auth is delegated to its
MCP server (or `gh`); this command never stores service credentials.

**Writes stay gated.** Until `/dk.plane bind --confirm-writes` has confirmed the Plane
write endpoints, all `sync *` flows run in **report / dry-run** mode only — surface what
*would* change, write nothing to Plane.

## Modes

- **sync crm** — pull the configured HubSpot pipeline (deals/contacts) read-only via the
  HubSpot MCP, map each deal to a Plane Work Item in the sales domain's project
  (idempotent, link-table keyed), and report drift. Honor
  `integrations.hubspot.sync_direction` (default `pull`).
- **sync eng** — reconcile GitHub PRs/issues for bound eng domains into Plane work-item
  links + states (delegates the heavy lifting to `/dk.plane reconcile`).
- **sync comms** — summarize relevant Gmail / Calendar activity (read-only) for a contact
  or domain and attach it as Plane comments / links. Cite thread / event ids; never send
  mail.
- **sync marketing** — project marketing-source signals (campaigns, content) into the
  marketing domain's project as tracking items.
- **notify** — post a digest / gate update to the configured Slack channel
  (`integrations.slack.notify`). **react** — add the configured reaction only
  (`integrations.slack.react`); no message send unless `notify` is on.
- **sync all** — run every enabled adapter in sequence; finish with a `status` rollup.
- **status** (default) — read-only: which adapters are enabled, last-sync ages, and the
  current write-gate state.

## Guardrails

- `--dry-run` and the write-gate both mutate nothing. Read-only by default for every
  external service. Idempotent (link-table keyed). Secrets in env / delegated MCP auth
  only. Fail closed on unresolved bindings. Check `.dk/extensions.yml` for hooks.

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

First token = mode: `sync crm` | `sync eng` | `sync comms` | `sync marketing` |
`notify` | `react` | `sync all` | `status`. Every mode accepts `--dry-run` (read-only).
Default mode: `status`.
