# Pack refactoring principles

Normative rules for changing an existing pack so it works as a catalog
harness. A pack that violates these after migration is unfinished, even
if `pack.yaml` parses.

These sit beside dkify’s “simple · complete · senior” bar and each
pack’s own `memory/principles.md` (cited-or-GAP, no invented legal
records, …). Domain principles stay in the pack. **Platform**
principles live here so eight packs do not invent eight styles.

Locked product decisions: [memory/decisions.md](memory/decisions.md).  
Author checklist for *new* packs: [examples/new-harness-checklist.md](examples/new-harness-checklist.md).  
Wave order and per-pack work: [migration.md](migration.md).

---

## P1 — One manifest, three projections

`pack.yaml` is the only source of truth for what the pack is.

Skills, the Agent Plugin, and `/v1/catalog` are **projections**. Do not
hand-author `plugin.json`, a second command list in bootstrap, or an
OpenAPI file that names verbs `pack.yaml` does not.

When you add a verb: add it to `pack.yaml`, add `commands/<slug>.<verb>.md`,
add `runtime` dispatch. If you do two of those three, stop.

---

## P2 — Names are the API

- Slug equals directory name.
- Every command is `<slug>.<verb>`.
- `verb` is what `python -m <runtime.package>` receives.
- `python -m <package> <verb> --help` and `/<slug>.<verb>` and
  `POST /v1/runs {command:"<slug>.<verb>"}` are the same job.

Do not add a parallel CLI (`ci-run`, `run_ci.py`, `scripts/run.sh`)
that the catalog cannot name. If a helper script remains, it is an
implementation detail of the verb, not a public entry.

---

## P3 — Five jobs, whatever the names

Every migrated pack exposes these jobs (names may differ):

| Job | `kind` | Must |
|---|---|---|
| setup | `setup` | Idempotent. Shared `.dk/.venv`. Provision via `dkify services`, not Compose. |
| core | `deterministic` (or documented agentic) | The work. Resumable only if the runtime already has a flag. |
| gate | `deterministic` | Fails closed. Does not write the live read model. |
| publish | `export` | **Only** command that writes the shared read model. |
| egress | `export` or `serve` | Handoff (JSON, dashboard, CRM). Optional if publish *is* the handoff. |

A pack missing setup or gate after migration is not done. A pack with
two commands that both write the live snapshot has failed P3.

---

## P4 — Kind and network are honest

Mark the command as it **actually** behaves, not as you wish it
behaved.

| If the verb… | Then `kind` / `network` |
|---|---|
| Shells `claude` / an agent CLI | `agentic` + `allowlist` or `open` |
| Hits the network without an agent | `deterministic` + `allowlist` |
| Is fixture/file/DB local | `deterministic` + `none` |
| Writes facts/snapshot/boards | `export` or `serve` |
| Mixes det + agentic in one verb | `agentic` and `schedule: none` (conservative) |

Never leave addendum fields inferred on a shipped template. Inferred
defaults make `ci.enrich` look safe to cron (I-003).

`kind: agentic` + `network: none` is a validation error. Do not
“fix” it by lying about network.

---

## P5 — Shared process, isolated data

- Postgres and Metabase stay machine-global (`dkify services`).
- Database identity is `<project>/<pack>`. Never share a schema with
  another pack. Never start a pack-local Compose file.
- One interpreter: `.dk/.venv`. Delete any `runtime/.venv`.
- Pack-local state lives in `.dk/packs/<slug>/data` (gitignored) and
  `outputs/`.
- Draft/fixture runs never clobber `read_model.snapshot: live`.

If you need a new daemon, first try `requires.services` and a
provisioned role. A new long-running port is `kind: serve` on the
pack, not a sibling docker-compose.

---

## P6 — Consume only through `read_model`

Pack A reads pack B only if:

1. `A.requires.consumes` contains `B`
2. `B` declares `read_model`
3. A reads only `read_model.paths` or `read_model.http`
4. The command that needs B sets `consumes_required` honestly
   (`true` unless the verb already degrades)

Forbidden after migration:

- `from other_pack.internal import …`
- `SELECT` against another pack’s database
- Undeclared HTTP scrape (`gtm.targets` → CI today is the defect)
- Parsing another pack’s `state.json`

Transports (HubSpot, Gmail) are `requires.mcp` + the `connectors`
pack, not `consumes`.

---

## P7 — Authority does not widen

A skill, plugin, or `POST /v1/runs` may pass arguments and a resume
token. It may not attach extra MCP servers or env.

`requires.env` / `requires.mcp` / `requires.services` are the maximum
the verb may use. Optional secrets stay listed (names only) and the
runtime degrades — they are not omitted from the manifest so the
plugin can pretend they do not exist.

Plugin export lists `missing_secrets` as names. Values never ship.

---

## P8 — Skills describe the verb, not a second runtime

`commands/<slug>.<verb>.md` stays the skill body:

- Overview, process pointer, output contract
- `$ARGUMENTS` last (prefix cache)
- Tells the model to call `python -m <package> <verb>` or
  `POST /v1/runs`, not to reconstruct the DAG
- No secrets, no absolute machine paths

Do not edit `.claude/commands/` or Codex `SKILL.md` as source.
Those are generated. After migration, a pack PR that only changes
an agent wrapper is rejected.

---

## P9 — Setup is boring and identical

Every `*.setup` does some subset of:

1. `bash .dk/scripts/bash/setup-runtime.sh` (shared venv)
2. `dkify services up` / `provision <project> <slug>` if
   `requires.services` is non-empty
3. `python -m <package> setup` (schema, seed, prerequisite print)

No second venv. No “install docker-compose for this pack.”  
Setup is `idempotent: true`. Re-running it is the recovery path.

---

## P10 — Schedule is an annotation, not a new loop

`schedule: cron` only on verbs that are safe unattended
(deterministic or export, `network: none` or a locked allowlist).

`schedule: none` on interactive, agentic, or mixed verbs
(`ci.target`, `ci.enrich`, `cf.link`).

A nightly pipeline is several schedules (or one pack verb that
already chains). Do not add a pack-local cron, launchd plist, or
Airflow DAG.

---

## P11 — Fail closed, degrade in the verb

- Manifest typos fail validation (shipped templates: error).
- Missing consumee / unready read model: API `412` when
  `consumes_required: true`.
- Domain honesty (GAP, reconcile-cannot-verify) stays **inside**
  the verb. The catalog does not re-implement cited-or-GAP.
- Soft consume (`cap.run` without `cf`) is a command-level flag,
  not an `if slug == "cap"` in the server (I-008).

---

## P12 — Standalone repos export packs

`dk-customer-intelligence` (and any future twin repo) is an
upstream, not the install unit. After a change there:

1. Export the pack tree into `templates/packs/<slug>`
2. Pass the pack-ready checklist
3. Only then bump the catalog

Do not grow a private FastAPI in the standalone repo and point
`read_model.http` at an undocumented port as the long-term path.

---

## P13 — Refactor in waves, same rubric every time

Do not “improve” all eight packs in one PR. Each wave:

1. Fill addendum (honest kinds)
2. Align `__main__.py` verbs to command names
3. Declare `read_model` / `consumes` if applicable
4. Remove pack-local venv / compose / ghost entrypoints
5. Point bootstrap at catalog + `/v1/runs`
6. Pass [checklists/pack-ready.md](checklists/pack-ready.md)

A pack that is not in the current wave keeps working with inferred
defaults and a doctor warning. It is not runnable-as-scheduled
until the wave lands.

---

## What a consistent refactor looks like (diff shape)

Every pack PR in a migration wave should be recognizable:

```
templates/packs/<slug>/pack.yaml          # addendum + consumes/read_model
templates/packs/<slug>/bootstrap.md       # Catalog / API section
templates/packs/<slug>/commands/*.md      # verb = runtime; $ARGUMENTS last
templates/packs/<slug>/runtime/<slug>/__main__.py
templates/packs/<slug>/.gitignore         # data/, .venv never committed
# no plugin.json
# no docker-compose.yml
# no runtime/.venv
```

If the diff is a new web framework, the refactor went off the
principles.

---

## P14 — Visibility and store are declared at register time

A plugin is **shared**, **private**, or **community**. Those words
are who may see it, not how it shares Postgres.

- First-party templates register `shared` + `trust: first_party`.
- Project/org overlays and uploads register `private`.
- Third-party zips register `community`, qualified slug,
  `skills_only` until an org promote.

The same registration record is stored in **dkify** and/or the
**app API**. Do not invent a second visibility enum for Carbon.
Do not register plugins on the telemetry ingest route.

Export ≠ register. After `GET /v1/packs/{slug}/plugin`, call
`POST /v1/plugins` (and `--store api` if the org should see it).
