# Migration path — existing packs → catalog harnesses

How to refactor the eight shipped packs **consistently**. Platform
work (validate.py, `/v1/catalog`, `/v1/runs`) is [plan.md](plan.md).
This file is the pack-side path: waves, compatibility, and a
worksheet per slug.

Principles that every wave obeys: [principles.md](principles.md).  
Done when: [checklists/pack-ready.md](checklists/pack-ready.md).

---

## Compatibility contract

| Surface | During migration | After a pack’s wave |
|---|---|---|
| Slash skills `/ci.run` | keep working | keep working; body may say “prefer `/v1/runs`” |
| `python -m ci run` | keep working | **is** the run API argv |
| Installed old `pack.yaml` (no addendum) | valid; doctor warning; catalog `inferred: true` | still valid until `dkify upgrade` rewrites |
| Shipped `templates/packs/*/pack.yaml` | wave 0 may omit addendum | wave N **must** include addendum (release defect if not) |
| Carbon ingest | unchanged | unchanged |
| Private pack HTTP (`localhost:8000`) | tolerated as artifact fallback | named in `read_model` **or** deleted (no ghost ports) |
| `runtime/.venv` | doctor finding | removed in that pack’s wave |
| Hand-edited `.claude/commands/` | still generated on upgrade | not source; upgrade overwrites generated wrappers |

`dkify upgrade` on a project:

1. Rewrites generated command wrappers from pack `commands/*.md`
2. Merges addendum into installed `pack.yaml` **only if** the
   installed file has no conflicting extra keys (fail closed and
   print a diff otherwise)
3. Does not delete `data/` or `outputs/`
4. Does not re-provision databases

Operators keep running old skills the whole time. The catalog is
additive. A pack is not “broken” because it has not been in a wave;
it is `inferred: true` and must not be scheduled.

---

## Wave plan

```
Wave 0  platform (dkify)     validate addendum, catalog, runs
Wave 1  poles + exemplar     cap, ops, ci
Wave 2  consume graph        gtm, pitch, cf
Wave 3  transports + kw      connectors, kw
Wave 4  leftovers / twins    standalone repo export, I-005 serve
Wave 5  registry             shared/private/community + api store (after wave 1 addenda)
```

Do not start wave 2 until wave 1 three packs pass pack-ready and
SC-001…SC-004. Do not enable `capabilities.schedules` until wave 1
addenda are honest (I-003).

Why this order:

- `cap` proves zero-service runs (SC-002)
- `ops` proves export + schedule identity (SC-006)
- `ci` proves resume, shared DB, agentic vs det, read_model
- `gtm`/`pitch`/`cf` are the consume graph hanging off those
- `connectors` is transport, not a data harness
- `kw` is skill-only until it grows `runtime.package`

---

## Wave 0 — platform (dkify, not a pack)

Owned by [plan.md](plan.md) phases 1–3. Pack authors wait.

**Must land before wave 1 PRs merge:**

- Addendum keys accepted by `validate.py`
- `consumes_required` on commands
- Catalog marks `inferred`
- Doctor codes (below)
- `POST /v1/runs` for a fixture pack

Pack PRs that only edit `pack.yaml` comments may land earlier.
Pack PRs that claim `schedule: cron` must not merge before wave 0
understands `kind`.

---

## Doctor codes (proposed)

| Code | When | Severity |
|---|---|---|
| DK020 | installed `pack.yaml` missing command `kind` | warning |
| DK021 | shipped template missing command `kind` | error (CI) |
| DK022 | `consumes` target has no `read_model` | error on templates; warning installed |
| DK023 | `runtime/.venv` exists | warning; error in that pack’s wave CI |
| DK024 | pack-local `docker-compose.yml` | error on templates |
| DK025 | command name has no matching `__main__` verb | error if `runtime.package` set |
| DK026 | ghost entrypoint (docs name a verb not in `pack.yaml`) | warning |
| DK027 | `kind: agentic` + `schedule: cron` without note | warning |
| DK028 | skill/command md missing `$ARGUMENTS` trailer | warning |

Use these in the wave PR description (“closes DK025 for cap”).

---

## Standard refactor steps (every pack)

Do these in order. Do not skip to domain cleanup.

1. **Inventory** — list commands, actual network/agent behavior,
   what writes the live snapshot, who consumes you, whom you consume.
2. **Addendum** — fill `kind` / `network` / `resumable` / `idempotent`
   / `schedule` / `domain` / `read_model` / `consumes_required`.
3. **Verb table** — `__main__.py` keys equal command verbs. Add
   aliases only if you document them as deprecated for one release.
4. **Setup** — route through shared venv + `dkify services`; delete
   pack-local venv/compose.
5. **Publish boundary** — one export verb writes the read model.
6. **Consume declarations** — add `consumes` / stop private imports.
7. **Skills** — command md calls the verb; `$ARGUMENTS` last.
8. **Bootstrap** — “Catalog / API” section; remove ghost ports.
9. **Pack-ready checklist** in the PR.
10. **Upgrade note** — one paragraph in pack `memory/decisions.md`
    (D-number local to the pack) recording the wave.

Domain rewrites (new stages, new citation rules) are a **different
PR**. Migration PRs that “also fix the model” will not be reviewable
against this rubric.

---

## Wave 1 — `cap`, `ops`, `ci`

### `cap` (first; cheapest)

| Item | Target |
|---|---|
| domain | `finance` |
| read_model | omit (nothing consumes cap) |
| consumes | `cf` already; `consumes_required: false` on setup/scenarios/run; reconcile stays degrade-in-verb (I-008) |
| venv/compose | none expected |
| ghost | none |

Command addendum:

| Command | kind | network | resumable | idempotent | schedule |
|---|---|---|---|---|---|
| `cap.setup` | setup | none | no | yes | manual |
| `cap.scenarios` | deterministic | none | no | yes | manual |
| `cap.run` | deterministic | none | no | yes | manual |
| `cap.reconcile` | deterministic | none | no | yes | manual |

**Proof:** `POST /v1/runs` `cap.run baseline` without Docker.

**Do not:** invent a facts file “for the catalog.”

---

### `ops`

| Item | Target |
|---|---|
| domain | `records` |
| read_model | `kind: facts`, readiness `ops.facts`, path `.dk/packs/ops/facts.json` |
| consumes | none |
| five jobs | setup, core=`ops.entities` (and siblings), gate=none today → **add `ops.verify` or document `ops.renewals` as the gate** |

Command addendum (core verbs are all deterministic / none / manual
except facts):

| Command | kind | schedule | notes |
|---|---|---|---|
| `ops.setup` | setup | manual | |
| `ops.entities` | deterministic | manual | |
| `ops.insurance` | deterministic | manual | |
| `ops.vendors` | deterministic | manual | |
| `ops.renewals` | deterministic | cron | notice window; safe unattended |
| `ops.facts` | export | cron | publish job |

**Gap:** no dedicated `verify`. Wave 1 options (pick one, record in
pack decisions):

- A. Add `ops.verify` that lint-checks ledger headers + required
  columns (preferred; small).
- B. Declare `ops.renewals` as the gate in bootstrap and leave
  pack-ready “gate” ticked with a pointer.

**Do not:** move CSVs off git; they are the source.

---

### `ci` (exemplar; last in the wave)

| Item | Target |
|---|---|
| domain | `intelligence` |
| read_model | http + artifacts; readiness `ci.materialize`; `snapshot: live` |
| consumes | none (others consume ci) |
| I-005 | resolve `ci serve` — add `ci.serve` **or** delete the mention and document artifact fallback |

Command addendum: see [contracts/dk.pack.v1-addendum.md](contracts/dk.pack.v1-addendum.md)
worked fragment. Extra verbs:

| Command | kind | network | resumable | schedule |
|---|---|---|---|---|
| `ci.discover` | deterministic | allowlist | no | manual |
| `ci.acquire` | deterministic | allowlist | yes | manual |
| `ci.target` | agentic | allowlist | no | none |
| `ci.gaps` | deterministic | none | no | manual |
| `ci.sync` | export | allowlist | no | manual |
| `ci.dashboard` | serve | none | no | manual |

**Must:**

- Shared venv only (P9)
- `ci.materialize` is the only live-snapshot writer
- Fixture runs cannot satisfy `read_model.snapshot: live`
- Skills say run the verb / `/v1/runs`, not “rebuild the DAG in chat”
- `__main__.py` `selftest` stays a verb; **add** `ci.selftest` to
  `pack.yaml` if it remains public (today it is CLI-only — either
  promote or keep undocumented; do not leave DK026)

**Do not:** rewrite cited-or-GAP, restage the DAG, or stand up a
permanent FastAPI as the “real” API. `/v1/runs` is the job API;
`read_model.http` may appear later as `ci.serve`.

**Standalone repo:** after the pack wave, export
`dk-customer-intelligence` → `templates/packs/ci` (D012). Drift is
I-013; not a wave 1 blocker if the pack is canonical.

---

## Wave 2 — consume graph

Start only when `ci.read_model` exists (wave 1).

### `gtm`

| Item | Target |
|---|---|
| domain | `growth` |
| consumes | **add `ci`** (I-001); HubSpot stays `mcp` |
| read_model | `kind: facts`, readiness `gtm.validate`, path `.dk-gtm/facts.json` (pitch already depends on this — do not rename) |
| `gtm.targets` | `consumes_required: false` until artifacts-or-HTTP exist; still declare the consume. Document degrade to `config.yaml` forecast assumptions (today’s behavior). |
| `gtm.publish` | the export job (DB). `gtm.validate` is the gate and must **not** publish |

Draft addendum:

| Command | kind | network | schedule |
|---|---|---|---|
| `gtm.setup` | setup | none | manual |
| `gtm.crm` | deterministic | allowlist | manual |
| `gtm.targets` | deterministic | allowlist | manual |
| `gtm.model` | deterministic | none | cron |
| `gtm.forecast` | deterministic | none | cron |
| `gtm.scenarios` | deterministic | none | manual |
| `gtm.unitecon` | deterministic | none | manual |
| `gtm.usefunds` | deterministic | none | manual |
| `gtm.valuation` | deterministic | none | manual |
| `gtm.round` | deterministic | none | manual |
| `gtm.memo` | agentic *or* deterministic | none if templated | manual — **mark honestly after reading the runtime** |
| `gtm.publish` | export | none | cron |
| `gtm.dashboard` | serve | none | manual |
| `gtm.validate` | deterministic | none | manual |

**Honesty task:** open `runtime/gtm` and set `gtm.memo` kind from
code, not from this table. If it shells an agent, it is agentic.

**Do not:** rename `.dk-gtm/facts.json`.

---

### `pitch`

Already `consumes: [gtm]`. Wave 2 is addendum + enforce readiness.

| Command | kind | consumes_required |
|---|---|---|
| `pitch.*` (deck, exec, …) | deterministic (unless a verb shells an agent — check) | **true** |
| `pitch.all` | deterministic | true |
| `pitch.validate` | deterministic | true |

Add `pitch.setup` if missing (P3). If setup is “nothing,” a no-op
`setup` that checks `gtm` facts exist is still the right verb.

`read_model`: omit unless something consumes pitch later.

**Proof:** `POST /v1/runs` `pitch.deck` without gtm → 412
`consumes_missing` / `read_model_unready` (SC-005).

---

### `cf`

| Item | Target |
|---|---|
| domain | `finance` |
| read_model | declare for `cap` (even if cap degrades): e.g. readiness `cf.validate`, paths to the local store summary the reconcile already reads |
| env | Plaid keys already listed |
| `cf.link` | `schedule: none` (interactive OAuth) |
| `cf.sync` | `network: allowlist`, `schedule: cron` once idempotent is confirmed |
| token file | stays gitignored; plugin `missing_secrets` includes Plaid names |

Do not move `cf` onto shared Postgres in this wave. Isolation is
already a local store — keep it (P5 does not require Postgres).

---

## Wave 3 — transports and skill-only

### `connectors`

| Item | Target |
|---|---|
| domain | `transport` |
| commands | `connectors.setup` only — `kind: setup` |
| read_model | omit (not data) |
| consumes | **none**. Other packs do not `consumes: [connectors]`. They `requires.mcp` and import `dk_runtime` / the connectors package |
| runnable | yes (setup only) |

**Must:** no pack grows a private HubSpot/gog subprocess in waves
1–2. If you find one during wave 1/2, file it and fix in that pack
or wait for this wave — do not copy the client.

---

### `kw`

| Item | Target |
|---|---|
| domain | `knowledge` |
| runtime.package | **absent** today → catalog `runnable: false` |
| wave 3 choice | A: add a `kw` module and verbs; B: document skill-only and add `kw.setup` as a no-op runtime so setup can still be a job |

Pick A or B in the PR; do not leave “catalog is broken” (I-006).

`kw.comms` / `kw.discover` are network + MCP (`gmail`, `gdrive`).
If A, those commands are `agentic` or `deterministic`+`allowlist`
from code, `schedule: none` for comms.

`kw.validate` is the gate. `kw.populate` is core. Publish is the
populated docs themselves — declare `read_model.kind: artifacts` if
anything will consume them; otherwise omit.

---

## Wave 4 — twins and leftovers

- Export check: standalone `dk-customer-intelligence` vs
  `templates/packs/ci` (I-013)
- `ci.serve` if deferred in wave 1
- Fill addendum on any pack that landed after this spec
- Enable `capabilities.schedules` only after wave 1 addenda **and**
  schedule tick exist (plan phase 5)

---

## Per-pack status (research date 2026-09-14)

| Pack | Wave | Addendum | read_model | consumes declared | runtime | Ghost / notes |
|---|---|---|---|---|---|---|
| cap | 1 | no | n/a | `cf` (soft) | `cap` | — |
| ops | 1 | no | missing | none | `ops` | no verify verb |
| ci | 1 | no | missing (connector de-facto) | none | `ci` | `ci serve` undocumented |
| gtm | 2 | no | missing (facts exist) | **ci undeclared** | `gtm` | I-001 |
| pitch | 2 | no | n/a | `gtm` | `pitch` | no setup |
| cf | 2 | no | missing | none | `cf` | interactive `link` |
| connectors | 3 | no | n/a | n/a | `connectors` | transport |
| kw | 3 | no | n/a | none | **{}** | I-006 |

Update this table in the migration PR when a wave lands.

---

## Dual-run period

For one dkify minor version after wave 1:

- Skills remain the human path
- `/v1/runs` is the machine path
- Both argv the same module
- Telemetry `command` field is the namespaced verb either way
- Schedules (when enabled) **only** call `/v1/runs`, never a raw
  crontab `python -m` line the operator invented — if they must
  cron before `schedule tick` exists, the crontab calls
  `dkify run <slug>.<verb>` (thin CLI wrapper over the same
  dispatch), not a one-off shell

Deprecate nothing in wave 1. After wave 3, doctor may warn on
crontabs that shell `python -m` directly (optional).

---

## Installed projects

Projects that already have `.dk/packs/ci` (copied at init):

1. `dkify upgrade` refreshes generated wrappers + offers a pack.yaml
   merge
2. If the operator edited `pack.yaml`, upgrade prints the addendum
   fragment and exits non-zero until they apply or `--adopt-pack-manifest`
3. `data/` and live snapshots stay
4. `doctor` lists DK020 until addendum is present

Do not silently overwrite an operator-edited command `kind`.

---

## Review bar for a migration PR

Reviewers check principles, not taste:

1. Diff shape matches P13
2. Pack-ready checklist is in the PR body and ticked
3. No domain rewrite unless called out
4. No `plugin.json` added
5. No new Compose / venv
6. Command kinds match code (open `__main__.py` and the verb module)
7. Consume graph updated if this pack is a consumee

If two packs in the same wave are coupled (`gtm`+`ci`), `ci`
read_model must land in wave 1 **before** `gtm`’s consume PR in
wave 2. Do not combine them to “save a merge.”

---

## Suggested commit / PR titles

```
pack(cap): catalog addendum and verb alignment (wave 1)
pack(ops): facts read_model and verify (wave 1)
pack(ci): harness addendum, live read_model, drop ghost serve (wave 1)
pack(gtm): declare consumes ci; facts read_model (wave 2)
pack(pitch): enforce gtm readiness; add setup (wave 2)
pack(cf): addendum and read_model for cap (wave 2)
pack(connectors): setup-only catalog entry (wave 3)
pack(kw): skill-only documentation or runtime module (wave 3)
```

One pack per PR. `ci` may be two PRs (addendum vs `serve`) if the
serve decision is sticky.
