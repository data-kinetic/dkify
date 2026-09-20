# Pack-ready checklist

Copy this section into the migration PR for **one** slug. Every pack
in every wave uses the same rubric. Tick only with evidence (test,
command, or file path).

**Pack:** `<slug>`  
**Wave:** 1 / 2 / 3 / 4  
**PR:**

## Manifest

- [ ] `slug` equals directory name
- [ ] Every `commands[].name` starts with `<slug>.`
- [ ] Every command has `kind`, `network`, `resumable`, `idempotent`, `schedule` (`inferred: false` in catalog)
- [ ] `kind: agentic` is never paired with `network: none`
- [ ] Mixed det+agentic verbs are `agentic` + `schedule: none`
- [ ] `runtime.package` set **or** pack is documented skill-only (`runnable: false`)
- [ ] `requires.{services,env,mcp,consumes}` is honest (empty lists, not lies)
- [ ] If any other shipped pack `consumes` this slug, `read_model` is present
- [ ] Soft consumes use `consumes_required: false` on the command, not a server special case
- [ ] `domain` set
- [ ] First-party template will register `visibility: shared` (not community)
- [ ] Project-only forks register `visibility: private` / `origin: overlay` if they keep a reserved slug

## Runtime

- [ ] `python -m <package> <verb>` exists for every command verb
- [ ] No `runtime/.venv`; setup uses `.dk/.venv` / `setup-runtime.sh`
- [ ] No pack-local `docker-compose.yml`
- [ ] Setup is idempotent
- [ ] Gate does not write the live read model
- [ ] Only `kind: export` (and setup schema apply) writes the shared read model
- [ ] Resume exists in the runtime **before** `resumable: true` is set
- [ ] Agentic verbs degrade without keys (GAP / explicit non-zero), they do not fabricate

## Consume / share

- [ ] No import of another pack’s internals
- [ ] No SQL against another pack’s database
- [ ] Transports go through `connectors` / `requires.mcp`
- [ ] Live snapshot is not clobbered by fixture/draft runs (if `snapshot: live`)

## Surfaces

- [ ] `commands/*.md` is the skill source; `$ARGUMENTS` last
- [ ] Bootstrap has a “Catalog / API” section (call via `/v1/runs`, not a private port)
- [ ] Ghost entrypoints removed or promoted to real commands (`ci serve` class)
- [ ] Plugin export (when the platform exists) secret-scan clean

## Proof

- [ ] `dkify catalog` (or fixture) lists this pack with the same command names
- [ ] `POST /v1/runs` (or `python -m`) setup → core → gate succeeds on the documented happy path
- [ ] A missing required consumee 412s / refuses before start
- [ ] Domain tests / selftest still pass

## Explicit non-goals for this PR

List what you did **not** change (domain DAG, cited-or-GAP, Plaid,
CSV ledgers, …). A migration PR that rewrites the domain is out of
scope unless the wave says so.
