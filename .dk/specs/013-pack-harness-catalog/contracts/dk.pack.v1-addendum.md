# Contract: `dk.pack.v1` addendum

Additive fields for the pack harness catalog. Authoritative validation
stays in `dkify.packs.validate` (hand-rolled, `additionalProperties`
false). This document is what that module must grow to accept.

Unknown keys remain errors. A misspelling must name the nearest valid
key — same rule as today.

---

## Compatibility

- Existing shipped `pack.yaml` files remain valid if they omit every
  addendum field.
- First-wave packs (`ci`, `cap`, `ops`) fill the addendum as part of
  FR-015 so the catalog is honest, not defaulted.
- Installed older manifests: `doctor` warns (new codes, suggested
  DK020+); they stay usable. Catalog marks defaulted fields
  `inferred: true`.

---

## Command object (extended)

Allowed keys become:

```
name, description, profiles,
kind, network, resumable, idempotent, schedule, verb
```

### `kind`

| Value | Meaning | Typical verbs |
|---|---|---|
| `setup` | Idempotent provision / schema / venv | `*.setup` |
| `deterministic` | No agent; network none or allowlist | `ci.run`, `cap.run` |
| `agentic` | May shell an agent CLI | `ci.enrich`, `ci.deck` |
| `export` | Write the read model or a handoff file | `ci.materialize`, `ops.facts` |
| `serve` | Long-running / dashboard provision | `ci.dashboard` |

### `network`

| Value | Meaning |
|---|---|
| `none` | Offline. Fixture/DAG. |
| `allowlist` | Only hosts in pack config `read_allowlist` (or equivalent) |
| `open` | Unrestricted. Rare. Requires an explicit pack principle. |

### `resumable`

True only if the runtime documents a resume flag or a session token
(`ci run --resume`). The API does not invent resume.

### `schedule`

`none` — must not be cron'd (e.g. `ci.target` interactive).  
`manual` — allowed ad hoc, not suggested for cron.  
`cron` — safe for `dkify schedule` (deterministic or export).

### `verb`

Override when the command name is not `<slug>.<verb>` with a single
dot-separated verb. Default: `name.split(".", 1)[1]`.  
`ci.target` stays `target`; arguments carry `add "…"`.

---

## Pack-level addendum

New top-level keys (add to `TOP_LEVEL` in `validate.py`):

```
read_model, domain
```

### `domain`

Optional. Short label for grouping the catalog. Suggested vocabulary:
`intelligence`, `growth`, `finance`, `records`, `knowledge`,
`materials`, `transport`. Not an enum in v1 (do not fail closed on a
new label). Max 32 chars, lowercase/hyphen.

### `read_model`

```yaml
read_model:
  kind: facts | http | artifacts | tables
  readiness: <namespaced command>
  paths: [<string>]
  http:
    - { path: /companies, description: "…" }
  snapshot: live | any
```

Allowed keys: `kind`, `readiness`, `paths`, `http`, `snapshot`.  
`kind` required if `read_model` is present.  
`http[].path` must start with `/`.  
`readiness` must be a command on **this** pack, namespaced.

A pack that others `consumes` **must** declare `read_model`.  
`doctor` / catalog build: `pitch` consumes `gtm` ⇒ `gtm.read_model`
required (error on shipped templates; warning on installed history).

---

## Worked addendum fragments

### `ci` (excerpt)

```yaml
domain: intelligence
commands:
  - { name: ci.setup,       kind: setup,         network: none,      resumable: false, idempotent: true,  schedule: manual }
  - { name: ci.run,         kind: deterministic, network: none,      resumable: true,  idempotent: false, schedule: cron }
  - { name: ci.acquire,     kind: deterministic, network: allowlist, resumable: true,  idempotent: false, schedule: manual }
  - { name: ci.enrich,      kind: agentic,       network: allowlist, resumable: true,  idempotent: false, schedule: none }
  - { name: ci.materialize, kind: export,        network: none,      resumable: false, idempotent: true,  schedule: cron }
  - { name: ci.deck,        kind: agentic,       network: allowlist, resumable: false, idempotent: false, schedule: manual }
  - { name: ci.export,      kind: export,        network: none,      resumable: false, idempotent: true,  schedule: manual }
  - { name: ci.verify,      kind: deterministic, network: none,      resumable: false, idempotent: true,  schedule: manual }
read_model:
  kind: http
  readiness: ci.materialize
  snapshot: live
  paths:
    - data/run/analysis/companies.json
    - data/run/analysis/targets.json
    - data/run/analysis/buyers.json
  http:
    - { path: /companies, description: "Cited company universe" }
    - { path: /targets, description: "Cliff drugs in the live snapshot" }
    - { path: /buyers, description: "Named buyers" }
```

### `cap` (excerpt)

```yaml
domain: finance
commands:
  - { name: cap.setup,     kind: setup,         network: none, resumable: false, idempotent: true,  schedule: manual }
  - { name: cap.run,       kind: deterministic, network: none, resumable: false, idempotent: true,  schedule: manual }
  - { name: cap.reconcile, kind: deterministic, network: none, resumable: false, idempotent: true,  schedule: manual }
# read_model omitted — nothing consumes cap yet
```

### `ops` (excerpt)

```yaml
domain: records
commands:
  - { name: ops.setup,    kind: setup,         network: none, resumable: false, idempotent: true, schedule: manual }
  - { name: ops.facts,    kind: export,        network: none, resumable: false, idempotent: true, schedule: cron }
read_model:
  kind: facts
  readiness: ops.facts
  snapshot: any
  paths:
    - .dk/packs/ops/facts.json
```

### `gtm` (excerpt — FR-016)

```yaml
requires:
  consumes: [ci]          # add; today the connector is undeclared
read_model:
  kind: facts
  readiness: gtm.validate
  paths:
    - .dk-gtm/facts.json
```

---

## Validation rules the module must add

1. If `kind` present, it is one of the five enums.
2. If `kind: agentic` and `network: none`, error — agentic implies
   network or an explicit documented local-only agent (none today).
3. If `schedule: cron` and `kind: agentic`, allowed in the manifest
   but `/v1/schedules` still requires `allow_agentic` (runtime check).
4. `read_model.readiness` must match a `commands[].name` on the same pack.
5. A shipped template that appears in another pack’s `consumes` must
   declare `read_model` (release defect).
6. `verb`, if present, is `[a-z][a-z0-9-]*`.

---

## Schema export

`dkify.schemas.pack_schema()` must gain the new properties so
`schemas/dk.pack.v1.json` cannot drift from `validate.py`. Same
`build_all` / `drift` path as today.
