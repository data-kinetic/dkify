# Contract: Security

Collected rules so they are not scattered across API notes.

---

## Trust boundary (v1 local)

`dkify serve` binds `127.0.0.1`. The OS user is the principal.
No API key for loopback.

Carbon **plugin registry** (`/orgs/:orgId/plugins`) is an org-scoped
blob+metadata store. Same Clerk/org/RLS rules. It is not an
execution plane in v1.

When (if) Carbon proxies `/v1/runs`:

- Clerk bearer
- `orgId` on the path or token
- RLS on any new tenant table (Carbon already gates this)
- no raw URLs in stored run summaries (same as ingest)

Do not invent a third auth pile.

---

## Authority

| Allowed on a run request | Forbidden (ignored + named) |
|---|---|
| pack, command, arguments, resume | extra MCP servers |
| timeout, budget | extra env map |
| agent (agentic commands only) | `tools` / `include` |
| source, schedule_id | widening `consumes` |

Narrowing (caller asks for a shorter timeout) is safe.  
Widening (caller attaches HubSpot) is escalation.

---

## Secrets

- Never under `.dk/` in committed files
- Never in plugin zip
- Never in catalog JSON
- Never in artifact listings
- `missing_secrets` is names only
- argv must not contain token values (`harnesses.py` / Claude
  `$(dkify auth token)` lesson)
- Export secret-scan is a hard fail

---

## Process isolation

v1 does **not** create per-session OS users (HarnessRouter CE).
The pack process is the project user.

Isolation is:

- per-pack database role
- gitignored `data/`
- no write to another pack’s tree except via that pack’s export
  command

A hostile pack runtime is in-process with the project. That is why
**community** registrations default to `runtime_policy: skills_only`
and never land in `templates/packs`. `execute` for community
requires an org promote + audit (see plugin-registry.md).

First-party `shared` templates remain `execute`. Private org
uploads may `execute` after the secret scan. An unvetted public
marketplace is still out of scope; the **visibility class** is not.

---

## Agentic stages

`kind: agentic` may shell `claude` / configured agent.

`ci` already strips `ANTHROPIC_API_KEY` when the Max CLI is present
so a metered key does not steal the session. The run API must not
undo that by injecting a key the pack stripped. Inherit env; do not
“helpfully” add `ANTHROPIC_API_KEY` from `~/.dk/credentials.json`
unless the pack command asks.

Schedules default `allow_agentic: false`.

---

## Cancellation

Cancel sends SIGTERM to the process group. Do not leave a billed
agent running because HTTP returned. On worker restart, do not
replay agentic jobs (copy execution-store interrupted rule).

---

## Telemetry

Pack runs, if exported, use the existing `dk.run.v1` whitelist.
Paths, transcripts, gate tails, remotes-as-URLs still do not leave
the machine.
