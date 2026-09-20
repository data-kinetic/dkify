# Example: shared / private / community registrations

How the three visibilities look for the same product, stored in
dkify and/or the app API.

---

## Shared — first-party `ci`

Every Data Kinetic project and the hosted app should see customer
intelligence.

| Field | Value |
|---|---|
| visibility | `shared` |
| store | `dkify` + mirror `api` |
| origin | `template` |
| trust | `first_party` |
| runtime_policy | `execute` |
| slug | `ci` (bare; reserved) |

**dkify:** `templates/packs/ci` auto-registered on catalog build.  
**API:** `dkify plugin publish --store api --visibility shared`
after export; org members see it in the app plugin list.  
**Run:** `POST /v1/runs` `{pack: "ci", command: "ci.run"}`.

A second org on Carbon has its **own** shared install (same slug,
different `orgId`, possibly same digest). `shared` is not
world-public.

---

## Private — customer overlay on `ci`

Stryker (example) needs extra skills and a tighter allowlist. They
must not publish that to other orgs or to community.

| Field | Value |
|---|---|
| visibility | `private` |
| store | `dkify` (project) and/or `api` (org) |
| origin | `overlay` |
| trust | `org` |
| runtime_policy | `execute` |
| slug | `ci` (overlay on shared) |
| qualified | `dk.plugin.private.<orgId>.ci` on the API |

**dkify:** `.dk/packs/ci` is already the project copy — register it
as private overlay; digest differs from the template.  
**API:** upload the export zip to
`POST /orgs/:orgId/plugins` with `visibility: private`.  
**Narrowing:** overlay may remove a command or drop an MCP. It may
not add `requires.env` the shared pack did not list.

A wholly new private harness (not an overlay), e.g. `loe-watch`:

| slug | `loe-watch` (bare allowed: not a reserved first-party slug) |
| visibility | `private` |
| origin | `upload` or `project` |

---

## Community — `acme.loe-watch`

Acme publishes a skill pack other orgs may install.

| Field | Value |
|---|---|
| visibility | `community` |
| store | `api` pointer + optional `dkify` pull into `~/.dk/registry/community/acme/loe-watch/…` |
| origin | `url` or `upload` |
| trust | `community` |
| runtime_policy | `skills_only` |
| slug | `acme.loe-watch` (qualified; `loe-watch` alone rejected if they asked for community + bare and we require publisher prefix) |

**Install:** org saves the pointer + digest. Skills appear in the
agent. `POST /v1/runs` `{pack: "acme.loe-watch", command: "…"}`
→ `412 runtime_policy_denied`.

**Use:** skills instruct the model to call **shared** `ci.export` /
`ci.gaps` with arguments, or to stay in-chat. That is UHP’s “plugin
into a harness,” not “community is a new runner.”

**Promote (org):** reviewer runs `POST …/promote` with
`runtime_policy: execute` only after reading the zip and the
digest. Audit row required. Still `trust: community` unless they
also copy it to `visibility: private` as an org-owned fork
(`promoted_from` set).

---

## Dual-home sequence

```
# 1. First-party pack on the laptop
dkify catalog                          # ci appears, visibility=shared, store=dkify

# 2. Publish to the app so the org UI can list it
dkify plugin publish --slug ci --store api --visibility shared

# 3. Another machine
dkify plugin pull --store api --slug ci
# writes ~/.dk/registry/shared/ci/<ver>/ + pin in .dk/registry.json

# 4. Private customer overlay
dkify plugin register --slug ci --visibility private --origin overlay
dkify plugin publish --slug ci --visibility private --store api

# 5. Community (later)
# upload zip with qualified slug; policy skills_only; no templates/ write
```

Hosted `/v1/runs` on Carbon is **not** required for this sequence.
The app stores the registry; dkify still executes.

---

## What not to do

| Wrong | Right |
|---|---|
| Community slug `ci` | `acme.ci-extra`; `ci` reserved |
| Store community zip in `templates/packs` | `~/.dk/registry/community/…` |
| Default-execute community runtime | `skills_only` until promote |
| Register on Carbon `/harness/runs` | `/orgs/:orgId/plugins` |
| Different visibility words in dkify vs API | same enum, both stores |
| Private plugin `consumes` from another org | impossible; org-scoped |
| Community `consumes` a private plugin | `plugin_consume_visibility` |
